"""Дообучение X3D-S: старт с x3d_s_fight.pth, train = RWF-2000 train + Surveillance, отбор по F1 на RWF-2000 val.

Клип как в eval.py / detector.py: 13 кадров через frame_interval_for_fps(fps). На обучении начало клипа случайное,
аугментации — масштаб (короткая сторона 182..SCALE_MAX), случайный кроп 182 и горизонтальный флип.
Валидация — как в eval.py: все клипы видео, оценка confirm2, порог 0.5. Лучший чекпоинт по F1.
"""

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

from detector import (
    FIGHT_CLASS_IDX,
    MEAN,
    NUM_FRAMES,
    SPATIAL_SIZE,
    X3DFightDetector,
    clip_frame_indices,
    clip_start_indices,
    frame_interval_for_fps,
    preprocess_clip,
)
from eval import (
    DATASETS,
    DEFAULT_THRESHOLD,
    FPS_FALLBACK,
    binary_metrics,
    confirm_score,
    list_videos,
    read_frames_rgb,
    set_seed,
)

ROOT = Path(__file__).parent
SCALE_MAX = 228
TRAIN_SETS = {
    "RWF-2000 train": {
        "dir": ROOT / "data/raw/rwf2000_train",
        "labels": {"Fight": 1, "NonFight": 0},
    },
    "Surveillance": DATASETS["Surveillance"],
}
VAL_SET = DATASETS["RWF-2000 val"]
STD = 0.225


def target_for(label: int) -> int:
    """Метка датасета (1 = драка) -> индекс класса модели ([fight, noFight])."""
    return FIGHT_CLASS_IDX if label == 1 else 1 - FIGHT_CLASS_IDX


def read_clip_frames(path: Path, rng: np.random.Generator) -> list[np.ndarray]:
    """13 RGB-кадров клипа со случайным началом; читаем видео только до последнего нужного кадра."""
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or FPS_FALLBACK
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    interval = frame_interval_for_fps(fps)
    span = (NUM_FRAMES - 1) * interval + 1
    start = int(rng.integers(0, n - span + 1)) if n > span else 0
    wanted = clip_frame_indices(start, interval, max(n, 1))
    frames, last, i = {}, None, 0
    while i <= wanted[-1]:
        if i in wanted:
            ok, frame = cap.read()
            if not ok:
                break
            last = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            frames[i] = last
        elif not cap.grab():
            break
        i += 1
    cap.release()
    if last is None:
        raise RuntimeError(f"не прочитано ни одного кадра: {path}")
    # FRAME_COUNT у avi бывает больше реального — недостающие кадры заменяем последним прочитанным.
    return [frames.get(j, last) for j in wanted]


def augment_clip(frames: list[np.ndarray], rng: np.random.Generator) -> torch.Tensor:
    """Масштаб + случайный кроп SPATIAL_SIZE + флип, одинаково для всех кадров -> (C, T, H, W)."""
    h0, w0 = frames[0].shape[:2]
    short = int(rng.integers(SPATIAL_SIZE, SCALE_MAX + 1))
    if h0 <= w0:
        new_h, new_w = short, max(short, int(w0 * short / h0))
    else:
        new_w, new_h = short, max(short, int(h0 * short / w0))
    y = int(rng.integers(0, new_h - SPATIAL_SIZE + 1))
    x = int(rng.integers(0, new_w - SPATIAL_SIZE + 1))
    flip = rng.random() < 0.5
    out = []
    for f in frames:
        f = cv2.resize(f, (new_w, new_h))[y : y + SPATIAL_SIZE, x : x + SPATIAL_SIZE]
        if flip:
            f = f[:, ::-1]
        out.append((f.astype(np.float32) / 255.0 - MEAN) / STD)
    arr = np.stack(out).transpose(3, 0, 1, 2)
    return torch.from_numpy(np.ascontiguousarray(arr))


class TrainClips(Dataset):
    def __init__(self, videos: list[tuple[Path, int]], seed: int):
        self.videos = videos
        self.seed = seed
        self.epoch = 0

    def __len__(self) -> int:
        return len(self.videos)

    def __getitem__(self, idx: int):
        path, label = self.videos[idx]
        rng = np.random.default_rng([self.seed, self.epoch, idx])
        return augment_clip(read_clip_frames(path, rng), rng), target_for(label)


def load_val_clips(
    videos: list[tuple[Path, int]],
) -> list[tuple[torch.Tensor, torch.Tensor]]:
    """Клипы val как в eval.video_clips. Клипы перекрываются на 12/13 кадров, поэтому храним уникальные кадры
    в uint8 (C, F, H, W) и индексы клипов (N, T) в них — ~1.5 ГБ вместо ~7 ГБ."""
    out = []
    for n, (path, _) in enumerate(videos, 1):
        frames, fps = read_frames_rgb(path)
        interval = frame_interval_for_fps(fps)
        starts = clip_start_indices(len(frames), interval, window_step=interval)
        clip_idx = [clip_frame_indices(s, interval, len(frames)) for s in starts]
        unique = sorted({i for idx in clip_idx for i in idx})
        pos = {i: k for k, i in enumerate(unique)}
        # preprocess_clip = (u8/255 - mean)/std покадрово -> обратно в uint8 без потерь
        x = preprocess_clip([frames[i] for i in unique]) * STD + 0.45
        u8 = (x * 255.0).round().clamp(0, 255).to(torch.uint8)
        out.append((u8, torch.tensor([[pos[i] for i in idx] for idx in clip_idx])))
        if n % 100 == 0:
            print(f"  val кэш {n}/{len(videos)}", flush=True)
    return out


@torch.inference_mode()
def validate(model, val_clips, labels, device) -> dict[str, float]:
    """F1 и др. по видео: confirm2, порог 0.5, autocast как в X3DFightDetector.predict_batch."""
    model.eval()
    scores = []
    for u8, clip_idx in val_clips:
        frames = (u8.to(device).float() / 255.0 - 0.45) / STD  # (C, F, H, W)
        x = frames[:, clip_idx.to(device)].permute(1, 0, 2, 3, 4)  # (N, C, T, H, W)
        with torch.autocast("cuda"):
            logits = model(x)
        probs = torch.softmax(logits.float(), dim=1)[:, FIGHT_CLASS_IDX].cpu().tolist()
        scores.append(confirm_score(probs))
    return binary_metrics(np.array(labels), np.array(scores), DEFAULT_THRESHOLD)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--init", type=Path, default=ROOT / "data/weights/x3d_s_fight.pth"
    )
    parser.add_argument(
        "--out", type=Path, default=ROOT / "data/weights/x3d_s_fight_rwf.pth"
    )
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--wd", type=float, default=1e-4)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    set_seed(args.seed)
    torch.backends.cudnn.benchmark = (
        True  # обучение; детерминизм держим на сэмплинге данных
    )
    device = torch.device("cuda")
    model = X3DFightDetector(args.init, device).model

    train_videos = [v for ds in TRAIN_SETS.values() for v in list_videos(ds)]
    val_videos = list_videos(VAL_SET)
    val_names = {p.name for p, _ in val_videos}
    assert not val_names & {p.name for p, _ in train_videos}, "val попал в train"
    print(f"train {len(train_videos)} видео, val {len(val_videos)}", flush=True)

    t0 = time.time()
    val_clips = load_val_clips(val_videos)
    val_labels = [label for _, label in val_videos]
    print(f"val кэш готов за {time.time() - t0:.0f} с", flush=True)

    dataset = TrainClips(train_videos, args.seed)
    loader = DataLoader(
        dataset,
        batch_size=args.batch,
        shuffle=True,
        num_workers=args.workers,
        drop_last=True,
        pin_memory=True,
        persistent_workers=False,
        generator=torch.Generator().manual_seed(args.seed),
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.wd)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(
        optimizer, max_lr=args.lr, total_steps=args.epochs * len(loader), pct_start=0.1
    )
    loss_fn = torch.nn.CrossEntropyLoss()

    run_dir = ROOT / "runs" / f"train_{time.strftime('%Y%m%d_%H%M%S')}"
    run_dir.mkdir(parents=True)
    log = []
    m0 = validate(model, val_clips, val_labels, device)
    print(
        f"эпоха 0 (исходные веса): val F1 {m0['f1']:.3f} rec {m0['rec']:.3f}",
        flush=True,
    )
    log.append({"epoch": 0, **{f"val_{k}": v for k, v in m0.items()}})
    best_f1 = m0["f1"]

    for epoch in range(1, args.epochs + 1):
        dataset.epoch = epoch
        model.train()
        t0, losses, correct, seen = time.time(), [], 0, 0
        for x, y in loader:
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                logits = model(x)
            loss = loss_fn(logits.float(), y)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            scheduler.step()
            losses.append(loss.item())
            correct += int((logits.argmax(1) == y).sum())
            seen += len(y)
        m = validate(model, val_clips, val_labels, device)
        row = {
            "epoch": epoch,
            "train_loss": float(np.mean(losses)),
            "train_acc": correct / seen,
            "lr": scheduler.get_last_lr()[0],
            "sec": round(time.time() - t0),
            **{f"val_{k}": v for k, v in m.items()},
        }
        log.append(row)
        improved = m["f1"] > best_f1
        if improved:
            best_f1 = m["f1"]
            torch.save(
                {
                    "model_state_dict": model.state_dict(),
                    "epoch": epoch,
                    "val_f1_rwf_confirm2": m["f1"],
                    "classes": ["fight", "noFight"],
                    "init": args.init.name,
                    "seed": args.seed,
                },
                args.out,
            )
        print(
            f"эпоха {epoch}: loss {row['train_loss']:.4f} acc {row['train_acc']:.3f} | "
            f"val F1 {m['f1']:.3f} acc {m['acc']:.3f} prec {m['prec']:.3f} rec {m['rec']:.3f}"
            f"{' *' if improved else ''} ({row['sec']} с)",
            flush=True,
        )
        (run_dir / "log.json").write_text(
            json.dumps(
                {"args": {k: str(v) for k, v in vars(args).items()}, "epochs": log},
                indent=1,
            )
        )
    print(f"лучший val F1 {best_f1:.3f}; лог {run_dir.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
