"""E2E-метрики по видео через настоящий POST /clips: как приложение, режем видео на клипы 2.5 с (mp4) и шлём по
порядку; видео = драка, если по одному из его клипов API создал инцидент.

Сервер — тот же create_app из api.py (детектор X3D-S, IncidentGate с настройками прода), поднятый uvicorn на
localhost. БД, MinIO и Telegram заменены памятью: иначе прогон 400 видео завалил бы бота алертами и историю в
приложении. У каждого видео своя camera_id — серия и cooldown не переходят между видео.

Время до алерта (только верно найденные драки) = конец клипа, давшего инцидент (запись клипа в приложении), +
время запроса /clips (загрузка по localhost + декод + инференс). Отправка по Wi-Fi и доставка в Telegram не входят.
"""

import argparse
import json
import random
import socket
import tempfile
import threading
import time
from pathlib import Path

import cv2
import httpx
import numpy as np
import torch
import uvicorn

from api import create_app
from detector import X3DFightDetector, read_frames_rgb
from eval import DATASETS, binary_metrics, list_videos, set_seed
from incident_gate import IncidentGate

ROOT = Path(__file__).parent
CLIP_SEC = 2.5  # как в приложении (app/lib: запись 2.5 с)


def segment_ranges(
    num_frames: int, fps: float, clip_sec: float
) -> list[tuple[int, int]]:
    """Подряд идущие клипы [start, end) по clip_sec; хвост короче клипа отбрасывается (приложение шлёт только
    дописанные клипы). Видео короче клипа — один клип целиком."""
    size = max(1, round(clip_sec * fps))
    if num_frames < size:
        return [(0, num_frames)]
    return [(s, s + size) for s in range(0, num_frames - size + 1, size)]


def summarize(videos: list[dict]) -> dict:
    """videos: label, alert_clip (индекс клипа с инцидентом или None), clip_ends_sec, latencies_sec."""
    labels = np.array([v["label"] for v in videos])
    scores = np.array([1.0 if v["alert_clip"] is not None else 0.0 for v in videos])
    metrics = binary_metrics(labels, scores, 0.5)
    tp = [v for v in videos if v["label"] == 1 and v["alert_clip"] is not None]
    clip_end = np.array([v["clip_ends_sec"][v["alert_clip"]] for v in tp])
    request = np.array([v["latencies_sec"][v["alert_clip"]] for v in tp])
    all_lat = np.concatenate([v["latencies_sec"] for v in videos])

    def stats(x: np.ndarray) -> dict:
        if not len(x):
            return {"mean": None, "median": None, "p95": None, "max": None}
        return {
            "mean": float(np.mean(x)),
            "median": float(np.median(x)),
            "p95": float(np.percentile(x, 95)),
            "max": float(np.max(x)),
        }

    return {
        "n": len(videos),
        "tp": len(tp),
        "fp": int(np.sum((labels == 0) & (scores == 1))),
        **{k: v for k, v in metrics.items() if k != "thr"},
        "time_to_alert_sec": stats(clip_end + request),
        "alert_clip_end_sec": stats(clip_end),
        "request_sec": stats(all_lat),
        "alert_on_first_clip": float(np.mean([v["alert_clip"] == 0 for v in tp]))
        if tp
        else None,
    }


class MemIncidents:
    def __init__(self):
        self.rows = []

    def add(self, incident):
        self.rows.append(incident)

    def list(self, limit):
        return self.rows[-limit:][::-1]


class MemStorage:
    def put(self, key, data, content_type):
        pass

    def get(self, key):
        return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(app) -> tuple[uvicorn.Server, str]:
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True).start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        if server.started:
            return server, url
        time.sleep(0.1)
    raise RuntimeError("uvicorn не поднялся")


def encode_mp4(frames_rgb: list[np.ndarray], fps: float, path: Path) -> bytes:
    h, w = frames_rgb[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for f in frames_rgb:
        writer.write(cv2.cvtColor(f, cv2.COLOR_RGB2BGR))
    writer.release()
    return path.read_bytes()


def run_video(client: httpx.Client, path: Path, camera_id: str, tmp: Path) -> dict:
    frames, fps = read_frames_rgb(path)
    alert_clip, ends, latencies = None, [], []
    for k, (s, e) in enumerate(segment_ranges(len(frames), fps, CLIP_SEC)):
        data = encode_mp4(frames[s:e], fps, tmp / "clip.mp4")
        t0 = time.perf_counter()
        resp = client.post(
            "/clips",
            files={"file": ("clip.mp4", data, "video/mp4")},
            data={"camera_id": camera_id},
        )
        latencies.append(time.perf_counter() - t0)
        resp.raise_for_status()
        ends.append(e / fps)
        if resp.json()["incident"] and alert_clip is None:
            alert_clip = k
    return {"alert_clip": alert_clip, "clip_ends_sec": ends, "latencies_sec": latencies}


def fmt(x, unit=" с") -> str:
    return "—" if x is None else f"{x:.2f}{unit}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--weights", type=Path, default=ROOT / "data/weights/x3d_s_fight_rwf.pth"
    )
    parser.add_argument("--dataset", default="RWF-2000 val", choices=list(DATASETS))
    parser.add_argument(
        "--per-class", type=int, default=0, help="видео на класс (0 — все)"
    )
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--confirm-clips", type=int, default=1)
    parser.add_argument("--cooldown", type=float, default=30.0)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=ROOT / "runs/e2e_stage4.json")
    args = parser.parse_args()

    set_seed(args.seed)
    videos = list_videos(DATASETS[args.dataset])
    if args.per_class:
        rng = random.Random(args.seed)
        videos = [
            v
            for label in (1, 0)
            for v in sorted(
                rng.sample([v for v in videos if v[1] == label], args.per_class)
            )
        ]

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    detector = X3DFightDetector(args.weights, device)
    gpu = torch.cuda.get_device_name(0) if device.type == "cuda" else "cpu"
    gate = IncidentGate(args.threshold, args.confirm_clips, args.cooldown)
    server, url = start_server(create_app(detector, gate, MemIncidents(), MemStorage()))
    print(
        f"{args.dataset}: {len(videos)} видео, клип {CLIP_SEC} с, порог {args.threshold}, "
        f"confirm {args.confirm_clips}, веса {args.weights.name}, {gpu}, {url}",
        flush=True,
    )

    results = []
    with (
        httpx.Client(base_url=url, timeout=60) as client,
        tempfile.TemporaryDirectory() as tmp,
    ):
        client.post(  # прогрев CUDA, в метрики не идёт
            "/clips",
            files={
                "file": (
                    "w.mp4",
                    encode_mp4(
                        read_frames_rgb(videos[0][0])[0][:75], 30, Path(tmp) / "w.mp4"
                    ),
                )
            },
            data={"camera_id": "warmup"},
        )
        for n, (path, label) in enumerate(videos, 1):
            r = run_video(client, path, f"v{n}", Path(tmp))
            results.append({"path": str(path.relative_to(ROOT)), "label": label, **r})
            if n % 50 == 0:
                print(f"  {n}/{len(videos)}", flush=True)
    server.should_exit = True

    s = summarize(results)
    print()
    print(
        f"{'видео':>5} {'acc':>6} {'F1':>6} {'prec':>6} {'rec':>6} {'TP':>4} {'FP':>4}"
    )
    print(
        f"{s['n']:>5} {s['acc']:>6.3f} {s['f1']:>6.3f} {s['prec']:>6.3f} {s['rec']:>6.3f} {s['tp']:>4} {s['fp']:>4}"
    )
    print()
    print(f"{'':<40} {'mean':>7} {'median':>7} {'p95':>7} {'max':>7}")
    for name, key in (
        ("время до алерта (конец клипа + запрос)", "time_to_alert_sec"),
        ("  конец клипа с инцидентом", "alert_clip_end_sec"),
        ("запрос /clips (все клипы)", "request_sec"),
    ):
        st = s[key]
        print(
            f"{name:<40} "
            + " ".join(f"{fmt(st[k], ''):>7}" for k in ("mean", "median", "p95", "max"))
        )
    print(
        f"\nалерт на первом клипе: {fmt(s['alert_on_first_clip'], '')} найденных драк"
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            {
                "args": {k: str(v) for k, v in vars(args).items()},
                "summary": s,
                "videos": results,
            },
            ensure_ascii=False,
        )
    )
    print(f"по видео: {args.out}")


if __name__ == "__main__":
    main()
