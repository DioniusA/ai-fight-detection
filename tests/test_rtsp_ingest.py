import tempfile
import threading
import unittest
from pathlib import Path

import cv2
import numpy as np

from detector import read_frames_rgb
from rtsp_ingest import (
    Backoff,
    ClipCutter,
    Uploader,
    encode_mp4,
    fit_height,
    run,
    stream_fps,
)


def frame(value=0, h=48, w=64):
    return np.full((h, w, 3), value, dtype=np.uint8)


class FakeCapture:
    """Как cv2.VideoCapture: отдаёт заданные кадры, потом read() -> (False, None), как при обрыве потока."""

    def __init__(self, frames, fps=10.0, opened=True):
        self.frames = list(frames)
        self.fps = fps
        self.opened = opened
        self.released = False

    def isOpened(self):
        return self.opened

    def get(self, prop):
        return self.fps if prop == cv2.CAP_PROP_FPS else 0.0

    def read(self):
        if not self.frames:
            return False, None
        return True, self.frames.pop(0)

    def release(self):
        self.released = True


class CamerasExhausted(Exception):
    pass


def run_with(captures, clip_sec=1.0):
    """Прогнать run() по очереди подключений до попытки взять лишнее. -> (клипы, паузы между подключениями)."""
    pending = list(captures)
    clips, sleeps = [], []

    def open_capture():
        if not pending:
            raise CamerasExhausted
        return pending.pop(0)

    try:
        run(
            open_capture,
            submit=lambda frames, fps: clips.append((frames, fps)),
            clip_sec=clip_sec,
            sleep=sleeps.append,
        )
    except CamerasExhausted:
        pass
    return clips, sleeps


class ClipCutterTest(unittest.TestCase):
    def test_emits_clip_every_fps_times_clip_sec_frames(self):
        cutter = ClipCutter(fps=10, clip_sec=2.5)
        out = [cutter.add(frame(i)) for i in range(50)]
        clips = [c for c in out if c is not None]
        self.assertEqual(len(clips), 2)
        self.assertEqual([int(f[0, 0, 0]) for f in clips[1]], list(range(25, 50)))
        self.assertIsNotNone(out[24])
        self.assertIsNone(out[23])

    def test_fractional_size_is_rounded(self):
        self.assertEqual(ClipCutter(fps=29.97, clip_sec=2.5).size, 75)


class StreamFpsTest(unittest.TestCase):
    def test_bogus_fps_falls_back(self):
        for fps in (0.0, float("nan"), 90000.0, -1.0):
            self.assertEqual(stream_fps(fps), 25.0, fps)

    def test_real_fps_is_kept(self):
        self.assertEqual(stream_fps(15.0), 15.0)


class FitHeightTest(unittest.TestCase):
    def test_large_frame_is_downscaled_keeping_aspect(self):
        self.assertEqual(fit_height(frame(h=1080, w=1920)).shape, (480, 853, 3))

    def test_small_frame_is_untouched(self):
        small = frame(h=360, w=640)
        self.assertIs(fit_height(small), small)


class BackoffTest(unittest.TestCase):
    def test_doubles_up_to_max_and_resets(self):
        backoff = Backoff(start=1, maximum=8)
        self.assertEqual([backoff.next() for _ in range(6)], [1, 2, 4, 8, 8, 8])
        backoff.reset()
        self.assertEqual(backoff.next(), 1)


class RunTest(unittest.TestCase):
    def test_stream_is_cut_into_clips_with_stream_fps(self):
        cap = FakeCapture([frame(i) for i in range(25)], fps=10)
        clips, _ = run_with([cap])
        self.assertEqual([len(f) for f, _ in clips], [10, 10])
        self.assertEqual({fps for _, fps in clips}, {10})
        self.assertTrue(cap.released)

    def test_reconnects_after_stream_drop(self):
        first = FakeCapture([frame(1)] * 10, fps=10)
        second = FakeCapture([frame(2)] * 10, fps=10)
        clips, _ = run_with([first, second])
        self.assertEqual([int(f[0][0, 0, 0]) for f, _ in clips], [1, 2])
        self.assertTrue(first.released and second.released)

    def test_partial_clip_is_not_glued_across_reconnect(self):
        clips, _ = run_with(
            [FakeCapture([frame(1)] * 6, fps=10), FakeCapture([frame(2)] * 6, fps=10)]
        )
        self.assertEqual(clips, [])

    def test_backoff_grows_while_camera_is_down_and_resets_after_frames(self):
        down = [FakeCapture([], opened=False) for _ in range(3)]
        up = FakeCapture([frame()] * 3, fps=10)
        last = FakeCapture([], opened=False)
        _, sleeps = run_with([*down, up, last])
        # 3 неудачных открытия: 1, 2, 4; поток пошёл -> сброс, обрыв -> 1; снова не открылась -> 2
        self.assertEqual(sleeps, [1, 2, 4, 1, 2])

    def test_unopened_capture_is_released(self):
        cap = FakeCapture([], opened=False)
        run_with([cap])
        self.assertTrue(cap.released)


class UploaderTest(unittest.TestCase):
    def test_drops_new_clips_when_queue_is_full(self):
        uploader = Uploader(
            send=lambda frames, fps: {}, max_queued=2
        )  # поток не запущен — очередь не разгребается
        for i in range(5):
            uploader.submit([frame(i)], 10)
        self.assertEqual(uploader.dropped, 3)
        self.assertEqual(uploader.queue.qsize(), 2)

    def test_send_error_is_counted_and_worker_keeps_going(self):
        results = [
            ConnectionError("api недоступен"),
            {"incident": None, "fight_prob": 0.1},
        ]
        done = threading.Event()

        def send(frames, fps):
            result = results.pop(0)
            if not results:
                done.set()
            if isinstance(result, Exception):
                raise result
            return result

        uploader = Uploader(send).start()
        with self.assertLogs("rtsp_ingest", level="WARNING"):
            uploader.submit([frame()], 10)
            uploader.submit([frame()], 10)
            uploader.close()
        self.assertTrue(done.is_set())
        self.assertEqual((uploader.failed, uploader.sent), (1, 1))


class EncodeMp4Test(unittest.TestCase):
    def test_encoded_clip_is_readable_by_api_reader(self):
        frames = [frame(i * 10, h=96, w=128) for i in range(25)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clip.mp4"
            path.write_bytes(encode_mp4(frames, 10.0))
            decoded, fps = read_frames_rgb(path)
        self.assertEqual(len(decoded), 25)
        self.assertEqual(decoded[0].shape, (96, 128, 3))
        self.assertAlmostEqual(fps, 10.0, places=3)


if __name__ == "__main__":
    unittest.main()
