"""IP-камера по RTSP -> клипы 2.5 с -> POST /clips: тот же путь, что у телефона (IncidentGate, БД, MinIO, Telegram).

Поток читает OpenCV (FFmpeg внутри, RTSP по TCP). Кадры копятся в клип нужной длины по fps потока; готовый клип
кодируется в mp4 и уходит на API в отдельном потоке, чтобы чтение камеры не вставало. Если API не успевает, в
очереди держим не больше 3 клипов, новые выбрасываем (как в приложении). Камера пропала или поток оборвался —
переподключение с паузой 1, 2, 4 … 30 с; после первого прочитанного кадра пауза снова 1 с.
Запуск: python rtsp_ingest.py (RTSP_URL, CAMERA_ID, API_URL, CLIP_SEC из окружения, см. docker-compose.yml).
"""

import logging
import os
import queue
import tempfile
import threading
import time
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("rtsp_ingest")

CLIP_SEC = 2.5
FPS_FALLBACK = 25.0  # RTSP часто отдаёт 0 или 90000 вместо fps
MAX_HEIGHT = (
    480  # как ResolutionPreset.medium у телефона; модели всё равно нужно 182 px
)
MAX_QUEUED_CLIPS = 3
OPEN_TIMEOUT_MS = 10_000
READ_TIMEOUT_MS = 10_000
BACKOFF_MAX_S = 30.0
# Без этого OpenCV берёт RTSP по UDP: через NAT docker/WSL пакеты теряются, картинка сыплется.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")


def stream_fps(fps: float) -> float:
    return fps if 1 <= fps <= 120 else FPS_FALLBACK


def fit_height(frame: np.ndarray, max_height: int = MAX_HEIGHT) -> np.ndarray:
    h, w = frame.shape[:2]
    if h <= max_height:
        return frame
    return cv2.resize(frame, (round(w * max_height / h), max_height))


class ClipCutter:
    """Копит кадры подряд; каждые round(fps · clip_sec) кадров отдаёт готовый клип."""

    def __init__(self, fps: float, clip_sec: float = CLIP_SEC):
        self.size = max(1, round(fps * clip_sec))
        self.frames: list[np.ndarray] = []

    def add(self, frame: np.ndarray) -> list[np.ndarray] | None:
        self.frames.append(frame)
        if len(self.frames) < self.size:
            return None
        clip, self.frames = self.frames, []
        return clip


class Backoff:
    def __init__(self, start: float = 1.0, maximum: float = BACKOFF_MAX_S):
        self.start, self.maximum = start, maximum
        self.delay = start

    def next(self) -> float:
        delay = self.delay
        self.delay = min(self.delay * 2, self.maximum)
        return delay

    def reset(self) -> None:
        self.delay = self.start


def open_rtsp(url: str):
    return cv2.VideoCapture(
        url,
        cv2.CAP_FFMPEG,
        [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
            OPEN_TIMEOUT_MS,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC,
            READ_TIMEOUT_MS,
        ],
    )


def run(open_capture, submit, clip_sec=CLIP_SEC, sleep=time.sleep, stop=lambda: False):
    """Читать камеру, пока stop() не вернёт True. open_capture() -> объект с isOpened/get/read/release (как
    cv2.VideoCapture); submit(frames_bgr, fps) получает каждый готовый клип. Недописанный клип при обрыве
    выбрасывается: склеивать куски до и после обрыва нельзя, это разное время."""
    backoff = Backoff()
    while not stop():
        cap = open_capture()
        try:
            if not cap.isOpened():
                delay = backoff.next()
                log.warning("камера недоступна, повтор через %.0f с", delay)
                sleep(delay)
                continue
            fps = stream_fps(cap.get(cv2.CAP_PROP_FPS))
            cutter = ClipCutter(fps, clip_sec)
            connected = False
            while not stop():
                ok, frame = cap.read()
                if not ok:
                    break
                if not connected:
                    connected = True
                    backoff.reset()
                    log.info(
                        "камера подключена: %dx%d, %.1f fps",
                        frame.shape[1],
                        frame.shape[0],
                        fps,
                    )
                clip = cutter.add(fit_height(frame))
                if clip is not None:
                    submit(clip, fps)
        finally:
            cap.release()
        if stop():
            break
        delay = backoff.next()
        log.warning("поток оборвался, переподключение через %.0f с", delay)
        sleep(delay)


def encode_mp4(frames_bgr: list[np.ndarray], fps: float) -> bytes:
    h, w = frames_bgr[0].shape[:2]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "clip.mp4"
        writer = cv2.VideoWriter(
            str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h)
        )
        for frame in frames_bgr:
            writer.write(frame)
        writer.release()
        return path.read_bytes()


class Uploader:
    """Очередь клипов на API в отдельном потоке. send(frames, fps) -> ответ API (dict); его исключения
    логируются, поток живёт дальше."""

    def __init__(self, send, max_queued: int = MAX_QUEUED_CLIPS):
        self.send = send
        self.queue: queue.Queue = queue.Queue(maxsize=max_queued)
        self.sent = self.dropped = self.failed = 0
        self.thread = threading.Thread(target=self._work, daemon=True)

    def start(self) -> "Uploader":
        self.thread.start()
        return self

    def submit(self, frames, fps) -> None:
        try:
            self.queue.put_nowait((frames, fps))
        except queue.Full:
            self.dropped += 1
            log.warning("API не успевает, клип выброшен (всего %d)", self.dropped)

    def _work(self) -> None:
        while True:
            item = self.queue.get()
            if item is None:
                return
            self.process(*item)

    def process(self, frames, fps) -> None:
        try:
            result = self.send(frames, fps)
        # сеть, 5xx, кодирование: клип теряем, камеру читаем дальше
        except Exception as exc:  # noqa: BLE001
            self.failed += 1
            log.warning("клип не отправлен: %s", exc)
            return
        self.sent += 1
        if result.get("incident"):
            log.info(
                "инцидент %s, p=%.2f", result["incident"]["id"], result["fight_prob"]
            )

    def close(self) -> None:
        self.queue.put(None)
        self.thread.join()


def http_sender(api_url: str, camera_id: str, timeout_s: float = 30.0):
    import httpx

    client = httpx.Client(base_url=api_url, timeout=timeout_s)

    def send(frames, fps) -> dict:
        response = client.post(
            "/clips",
            files={"file": ("clip.mp4", encode_mp4(frames, fps), "video/mp4")},
            data={"camera_id": camera_id},
        )
        response.raise_for_status()
        return response.json()

    return send


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    env = os.environ
    url = env["RTSP_URL"]
    camera_id = env.get("CAMERA_ID", "cctv1")
    api_url = env.get("API_URL", "http://localhost:8010")
    uploader = Uploader(http_sender(api_url, camera_id)).start()
    # в лог — без логина и пароля из URL камеры
    log.info("камера %s: %s -> %s", camera_id, url.rsplit("@", 1)[-1], api_url)
    run(lambda: open_rtsp(url), uploader.submit, float(env.get("CLIP_SEC", CLIP_SEC)))


if __name__ == "__main__":
    main()
