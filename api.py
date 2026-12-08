"""Backend: POST /clips (клип 2–3 с с камеры) -> X3D-S -> подтверждение -> инцидент; GET /incidents.

Вероятность драки в клипе — максимум по окнам 13 кадров (окна как в eval.py; клип 2–3 с даёт 1–2 окна).
Инцидент — когда IncidentGate видит confirm_clips клипов камеры подряд >= порога; клип и кадр уходят в хранилище,
кадр с подписью — в Telegram (после ответа клиенту, ошибка Telegram запрос не ломает).
Запуск: uvicorn api:build_app --factory (настройки из переменных окружения, см. docker-compose.yml).
"""

import functools
import logging
import os
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np
from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Query, Response, UploadFile

from detector import (
    NUM_FRAMES,
    SPATIAL_SIZE,
    clip_frame_indices,
    clip_start_indices,
    frame_interval_for_fps,
    read_frames_rgb,
    video_clips,
)
from incident_gate import IncidentGate

log = logging.getLogger("api")

MAX_CLIP_BYTES = 50 * 1024 * 1024
VIDEO_EXTS = {".mp4", ".avi", ".mkv", ".mov", ".webm", ".3gp"}


def frame_jpeg(frames: list[np.ndarray], fps: float, window: int) -> bytes:
    """Средний кадр окна с максимальной вероятностью -> JPEG."""
    interval = frame_interval_for_fps(fps)
    start = clip_start_indices(len(frames), interval, window_step=interval)[window]
    idx = clip_frame_indices(start, interval, len(frames))[NUM_FRAMES // 2]
    ok, buf = cv2.imencode(
        ".jpg",
        cv2.cvtColor(frames[idx], cv2.COLOR_RGB2BGR),
        [cv2.IMWRITE_JPEG_QUALITY, 85],
    )
    if not ok:
        raise RuntimeError("не удалось закодировать кадр в JPEG")
    return buf.tobytes()


def read_upload(data: bytes, suffix: str) -> tuple[list[np.ndarray], float]:
    with tempfile.NamedTemporaryFile(suffix=suffix) as tmp:
        tmp.write(data)
        tmp.flush()
        try:
            return read_frames_rgb(Path(tmp.name))
        except RuntimeError as exc:
            raise HTTPException(422, "не удалось прочитать видео") from exc


def notify_safely(notify, incident: dict, frame: bytes, clip: bytes) -> None:
    try:
        notify(incident, frame, clip)
    except Exception:  # алерт — побочный канал: инцидент уже в БД, сбой Telegram только логируем
        log.exception("не удалось отправить алерт по инциденту %s", incident["id"])


def create_app(
    detector, gate: IncidentGate, incidents, storage, notify=None, clock=time.monotonic
) -> FastAPI:
    """detector.predict_batch(clips) -> вероятности; incidents.add/list; storage.put(key, data, content_type) и
    storage.get(key) -> bytes | None; notify(incident, frame_jpeg, clip) — алерт о новом инциденте (None — без
    алертов)."""
    app = FastAPI(title="AI Fight Detection")
    lock = threading.Lock()  # GPU и состояние гейта — по одному клипу за раз
    # Модель — в одном постоянном потоке: инференс CUDA из каждого нового потока оставляет ~0.5 МБ памяти навсегда,
    # а пул uvicorn потоки пересоздаёт (за 5 мин прогона api вырос на 500 МБ).
    gpu = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gpu")

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/clips")
    def post_clip(
        background: BackgroundTasks, file: UploadFile, camera_id: str = Form("phone")
    ):
        data = file.file.read(MAX_CLIP_BYTES + 1)
        if not data:
            raise HTTPException(422, "пустой файл")
        if len(data) > MAX_CLIP_BYTES:
            raise HTTPException(413, "клип больше 50 МБ")
        suffix = Path(file.filename or "").suffix.lower()
        suffix = suffix if suffix in VIDEO_EXTS else ".mp4"
        frames, fps = read_upload(data, suffix)
        clips = video_clips(frames, fps)

        with lock:
            probs = gpu.submit(detector.predict_batch, clips).result()
            window_probs = [float(p) for p in probs]
            fight_prob = max(window_probs)
            is_incident = gate.update(camera_id, fight_prob, clock())
            streak = gate.streak(camera_id)

        incident = None
        if is_incident:
            incident_id = str(uuid.uuid4())
            incident = {
                "id": incident_id,
                "camera_id": camera_id,
                "created_at": datetime.now(UTC),
                "fight_prob": fight_prob,
                "status": "new",
                "clip_key": f"clips/{incident_id}{suffix}",
                "frame_key": f"frames/{incident_id}.jpg",
            }
            frame = frame_jpeg(frames, fps, int(np.argmax(window_probs)))
            # Сбой MinIO или БД не должен терять драку: алерт уходит всё равно, cooldown остаётся (иначе при
            # лежащей БД алерт шёл бы на каждый клип). Без строки в БД кнопки в Telegram ответят «not found».
            try:
                storage.put(
                    incident["clip_key"],
                    data,
                    file.content_type or "application/octet-stream",
                )
                storage.put(incident["frame_key"], frame, "image/jpeg")
            except Exception:
                log.exception("клип и кадр инцидента %s не сохранены в хранилище", incident_id)
            try:
                incidents.add(incident)
            except Exception:
                log.exception("инцидент %s не записан в БД", incident_id)
            if notify:
                background.add_task(notify_safely, notify, incident, frame, data)

        return {
            "camera_id": camera_id,
            "fight_prob": fight_prob,
            "window_probs": window_probs,
            "streak": streak,
            "incident": incident,
        }

    @app.get("/incidents")
    def list_incidents(limit: int = Query(50, ge=1, le=500)):
        return incidents.list(limit)

    @app.get("/incidents/{incident_id}/frame")
    def incident_frame(incident_id: str):
        try:
            key = f"frames/{uuid.UUID(incident_id)}.jpg"
        except ValueError:
            raise HTTPException(404, "инцидент не найден") from None
        frame = storage.get(key)
        if frame is None:
            raise HTTPException(404, "инцидент не найден")
        return Response(frame, media_type="image/jpeg")

    return app


def build_app() -> FastAPI:
    import torch

    from detector import X3DFightDetector
    from storage import MinioStorage, PostgresIncidents

    env = os.environ
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    detector = X3DFightDetector(
        Path(env.get("WEIGHTS_PATH", "data/weights/x3d_s_fight_rwf.pth")), device
    )
    # Первый прогон на CUDA идёт ~8 с (инициализация cuDNN под размер батча): греем до приёма клипов, иначе это
    # время ждёт первый клип с камеры. Клип 2–3 с даёт 1–2 окна — батчи 1 и 2.
    for batch in (1, 2):
        detector.predict_batch(torch.zeros(batch, 3, NUM_FRAMES, SPATIAL_SIZE, SPATIAL_SIZE))
    print(f"детектор на {device}", flush=True)
    gate = IncidentGate(
        threshold=float(env.get("FIGHT_THRESHOLD", "0.5")),
        confirm_clips=int(env.get("FIGHT_CONFIRM_CLIPS", "2")),
        cooldown_sec=float(env.get("FIGHT_COOLDOWN_SEC", "30")),
    )
    incidents = PostgresIncidents(env["DATABASE_URL"])
    storage = MinioStorage(
        env["MINIO_ENDPOINT"],
        env["MINIO_ACCESS_KEY"],
        env["MINIO_SECRET_KEY"],
        env.get("MINIO_BUCKET", "incidents"),
    )
    notify = None
    if env.get("TELEGRAM_BOT_TOKEN") and env.get("TELEGRAM_CHAT_ID"):
        from telegram_bot import TelegramClient, send_incident

        notify = functools.partial(
            send_incident, TelegramClient(env["TELEGRAM_BOT_TOKEN"]), env["TELEGRAM_CHAT_ID"]
        )
    print(f"алерты в Telegram: {'вкл' if notify else 'выкл'}", flush=True)
    return create_app(detector, gate, incidents, storage, notify)
