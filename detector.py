"""X3D-S детектор драки: загрузка весов, препроцессинг, инференс клипа.

По образцу ../aggression_detector/service_fight_detection/models/x3d_detector.py:
13 кадров, короткая сторона 182 px + центр-кроп, нормализация mean 0.45 / std 0.225, классы [fight, noFight].
"""

from pathlib import Path

import cv2
import numpy as np
import torch
from pytorchvideo.models.hub import x3d_s

NUM_FRAMES = 13
SPATIAL_SIZE = 182
# При обучении кадры брались через 6 при ~30 fps; при другом fps шаг пересчитывается.
TRAIN_FRAME_STRIDE = 6
TRAIN_FPS = 30.0
MEAN = np.array([0.45, 0.45, 0.45], dtype=np.float32)
STD = np.array([0.225, 0.225, 0.225], dtype=np.float32)
FIGHT_CLASS_IDX = 0
FPS_FALLBACK = 30.0  # если контейнер не отдаёт fps


def frame_interval_for_fps(fps: float) -> int:
    """Шаг между кадрами клипа в кадрах видео, чтобы клип покрывал то же время, что при обучении (~2.6 с)."""
    return max(1, round(TRAIN_FRAME_STRIDE * fps / TRAIN_FPS))


def clip_start_indices(
    num_frames: int, frame_interval: int, window_step: int
) -> list[int]:
    """Начала клипов скользящим окном. Видео короче одного клипа даёт один клип с начала."""
    span = (NUM_FRAMES - 1) * frame_interval + 1
    if num_frames <= span:
        return [0]
    return list(range(0, num_frames - span + 1, window_step))


def clip_frame_indices(start: int, frame_interval: int, num_frames: int) -> list[int]:
    """Индексы 13 кадров клипа; за концом видео — последний кадр (как паддинг в проде)."""
    return [min(start + i * frame_interval, num_frames - 1) for i in range(NUM_FRAMES)]


def preprocess_clip(frames_rgb: list[np.ndarray]) -> torch.Tensor:
    """13 RGB-кадров (H, W, 3) uint8 -> тензор (C, T, H, W) float32."""
    h0, w0 = frames_rgb[0].shape[:2]
    if h0 <= w0:
        new_h, new_w = SPATIAL_SIZE, int(w0 * SPATIAL_SIZE / h0)
    else:
        new_w, new_h = SPATIAL_SIZE, int(h0 * SPATIAL_SIZE / w0)
    cy = (new_h - SPATIAL_SIZE) // 2
    cx = (new_w - SPATIAL_SIZE) // 2
    out = []
    for frame in frames_rgb:
        f = cv2.resize(frame, (new_w, new_h))[
            cy : cy + SPATIAL_SIZE, cx : cx + SPATIAL_SIZE
        ]
        out.append((f.astype(np.float32) / 255.0 - MEAN) / STD)
    arr = np.stack(out).transpose(3, 0, 1, 2)  # (T, H, W, C) -> (C, T, H, W)
    return torch.from_numpy(np.ascontiguousarray(arr))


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


class X3DFightDetector:
    def __init__(self, weights_path: Path, device: torch.device):
        self.device = device
        model = x3d_s(pretrained=False)
        head = model.blocks[5]
        head.proj = torch.nn.Linear(head.proj.in_features, 2)
        head.activation = torch.nn.Identity()
        ckpt = torch.load(weights_path, map_location="cpu", weights_only=True)
        state_dict = ckpt.get("model_state_dict", ckpt)
        model.load_state_dict(state_dict, strict=True)
        self.model = model.to(device).eval()
        self.ckpt_meta = {k: v for k, v in ckpt.items() if k != "model_state_dict"}

    @torch.inference_mode()
    def predict_batch(self, clips: torch.Tensor) -> np.ndarray:
        """(B, C, T, H, W) -> вероятность драки (B,)."""
        with torch.autocast("cuda", enabled=self.device.type == "cuda"):
            logits = self.model(clips.to(self.device, non_blocking=True))
        return torch.softmax(logits.float(), dim=1)[:, FIGHT_CLASS_IDX].cpu().numpy()
