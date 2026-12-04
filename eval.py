"""Оценка X3D-S на val RWF-2000 и Fight Detection Surveillance.

Клипы по видео как в проде: 13 кадров через frame_interval (6 при 30 fps), окно сдвигается на frame_interval.
Оценка видео — как подтверждение в проде (FIGHT_CONFIRM_CLIPS=2): max по соседним парам клипов от min(p_i, p_i+1);
видео из одного клипа — его вероятность. Для сравнения печатается и max по клипам.
"""

import argparse
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import torch

from detector import (
    X3DFightDetector,
    clip_frame_indices,
    clip_start_indices,
    frame_interval_for_fps,
    preprocess_clip,
)

ROOT = Path(__file__).parent
DEFAULT_THRESHOLD = 0.5
CONFIRM_CLIPS = 2
LATENCY_WARMUP_CLIPS = 10
LATENCY_MEASURE_CLIPS = 100
FPS_FALLBACK = 30.0  # если контейнер не отдаёт fps
VIDEO_EXTS = {".mp4", ".avi", ".mkv", ".mov"}

# Метки по папкам: имя папки -> 1 (драка) / 0 (нет).
DATASETS = {
    "RWF-2000 val": {
        "dir": ROOT / "data/raw/rwf2000_val",
        "labels": {"Fight": 1, "NonFight": 0},
    },
    "Surveillance": {
        "dir": ROOT / "data/raw/surv/dataset",
        "labels": {"fight": 1, "noFight": 0},
    },
}


@dataclass
class VideoResult:
    path: str
    label: int
    clip_probs: list[float]


def confirm_score(clip_probs: list[float], confirm_clips: int = CONFIRM_CLIPS) -> float:
    """Лучший уровень, при котором confirm_clips подряд клипов выше порога (score >= thr <=> событие в проде)."""
    if len(clip_probs) < confirm_clips:
        return min(clip_probs)
    return max(
        min(clip_probs[i : i + confirm_clips])
        for i in range(len(clip_probs) - confirm_clips + 1)
    )


def binary_metrics(
    labels: np.ndarray, scores: np.ndarray, threshold: float
) -> dict[str, float]:
    pred = scores >= threshold
    tp = int(np.sum(pred & (labels == 1)))
    fp = int(np.sum(pred & (labels == 0)))
    fn = int(np.sum(~pred & (labels == 1)))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    accuracy = float(np.mean(pred == (labels == 1)))
    return {
        "thr": threshold,
        "acc": accuracy,
        "f1": f1,
        "prec": precision,
        "rec": recall,
    }


def best_threshold(labels: np.ndarray, scores: np.ndarray) -> dict[str, float]:
    """Порог с максимальным F1 (подобран на той же выборке — оценка оптимистичная)."""
    candidates = np.unique(np.concatenate([scores, [DEFAULT_THRESHOLD]]))
    return max(
        (binary_metrics(labels, scores, float(t)) for t in candidates),
        key=lambda m: (m["f1"], m["acc"]),
    )


def read_frames_rgb(path: Path) -> tuple[list[np.ndarray], float]:
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or FPS_FALLBACK
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    cap.release()
    if not frames:
        raise RuntimeError(f"не прочитано ни одного кадра: {path}")
    return frames, fps


def video_clips(frames: list[np.ndarray], fps: float) -> torch.Tensor:
    """Все клипы видео -> (N, C, T, H, W)."""
    interval = frame_interval_for_fps(fps)
    starts = clip_start_indices(len(frames), interval, window_step=interval)
    clips = [
        preprocess_clip(
            [frames[i] for i in clip_frame_indices(s, interval, len(frames))]
        )
        for s in starts
    ]
    return torch.stack(clips)


def list_videos(dataset: dict) -> list[tuple[Path, int]]:
    videos = []
    for folder, label in dataset["labels"].items():
        files = sorted(
            p
            for p in (dataset["dir"] / folder).iterdir()
            if p.suffix.lower() in VIDEO_EXTS
        )
        if not files:
            raise FileNotFoundError(f"нет видео в {dataset['dir'] / folder}")
        videos += [(p, label) for p in files]
    return videos


def evaluate_dataset(detector: X3DFightDetector, dataset: dict) -> list[VideoResult]:
    results = []
    videos = list_videos(dataset)
    for n, (path, label) in enumerate(videos, 1):
        frames, fps = read_frames_rgb(path)
        probs = detector.predict_batch(video_clips(frames, fps))
        results.append(
            VideoResult(
                str(path.relative_to(ROOT)), label, [round(float(p), 5) for p in probs]
            )
        )
        if n % 50 == 0:
            print(f"  {n}/{len(videos)}", flush=True)
    return results


def measure_latency_ms(
    detector: X3DFightDetector, sample_video: Path
) -> dict[str, float]:
    """Латентность одного клипа (batch 1): препроцессинг 13 кадров + forward, с синхронизацией GPU."""
    frames, fps = read_frames_rgb(sample_video)
    interval = frame_interval_for_fps(fps)
    clip_frames = [frames[i] for i in clip_frame_indices(0, interval, len(frames))]
    times_ms = []
    for k in range(LATENCY_WARMUP_CLIPS + LATENCY_MEASURE_CLIPS):
        if detector.device.type == "cuda":
            torch.cuda.synchronize()
        t0 = time.perf_counter()
        detector.predict_batch(preprocess_clip(clip_frames).unsqueeze(0))
        if detector.device.type == "cuda":
            torch.cuda.synchronize()
        if k >= LATENCY_WARMUP_CLIPS:
            times_ms.append((time.perf_counter() - t0) * 1000)
    return {
        "mean_ms": float(np.mean(times_ms)),
        "p95_ms": float(np.percentile(times_ms, 95)),
    }


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True


def print_table(rows: list[dict]) -> None:
    header = f"{'датасет':<14} {'видео':>5} {'оценка':<8} {'порог':>6} {'acc':>6} {'F1':>6} {'prec':>6} {'rec':>6}"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(
            f"{r['dataset']:<14} {r['n']:>5} {r['agg']:<8} {r['thr']:>6.3f} "
            f"{r['acc']:>6.3f} {r['f1']:>6.3f} {r['prec']:>6.3f} {r['rec']:>6.3f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--weights", type=Path, default=ROOT / "data/weights/x3d_s_fight.pth"
    )
    parser.add_argument("--out", type=Path, default=ROOT / "runs/eval_stage0.json")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    set_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    detector = X3DFightDetector(args.weights, device)
    gpu = torch.cuda.get_device_name(0) if device.type == "cuda" else "cpu"
    print(
        f"веса {args.weights.name} {detector.ckpt_meta}, устройство {gpu}, seed {args.seed}"
    )

    rows, per_video = [], {}
    for name, dataset in DATASETS.items():
        print(f"{name}: инференс", flush=True)
        results = evaluate_dataset(detector, dataset)
        per_video[name] = [r.__dict__ for r in results]
        labels = np.array([r.label for r in results])
        for agg, score_fn in (("confirm2", confirm_score), ("max", max)):
            scores = np.array([score_fn(r.clip_probs) for r in results])
            for metrics in (
                binary_metrics(labels, scores, DEFAULT_THRESHOLD),
                best_threshold(labels, scores),
            ):
                rows.append({"dataset": name, "n": len(results), "agg": agg, **metrics})

    latency = measure_latency_ms(
        detector, Path(ROOT / per_video["RWF-2000 val"][0]["path"])
    )
    print()
    print_table(rows)
    print(
        f"\nлатентность клипа (batch 1, препроцессинг + forward, {gpu}): "
        f"mean {latency['mean_ms']:.1f} мс, p95 {latency['p95_ms']:.1f} мс"
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            {"metrics": rows, "latency": latency, "videos": per_video},
            ensure_ascii=False,
        )
    )
    print(f"по видео: {args.out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
