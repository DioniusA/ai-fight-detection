import tempfile
import threading
import unittest
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from api import create_app
from incident_gate import IncidentGate


class FakeDetector:
    """Вероятность драки для всех окон клипа — из очереди, по одному значению на загрузку."""

    def __init__(self, probs):
        self.probs = list(probs)
        self.shapes = []

    def predict_batch(self, clips):
        self.shapes.append(tuple(clips.shape))
        return np.full(clips.shape[0], self.probs.pop(0), dtype=np.float32)


class MemoryIncidents:
    def __init__(self):
        self.rows = []

    def add(self, incident):
        self.rows.append(incident)

    def list(self, limit):
        return sorted(self.rows, key=lambda r: r["created_at"], reverse=True)[:limit]


class MemoryStorage:
    def __init__(self):
        self.objects = {}

    def put(self, key, data, content_type):
        self.objects[key] = (data, content_type)

    def get(self, key):
        obj = self.objects.get(key)
        return obj[0] if obj else None


def write_video(path: Path, num_frames: int = 80) -> bytes:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (64, 48))
    rng = np.random.default_rng(0)
    for _ in range(num_frames):
        writer.write(rng.integers(0, 255, (48, 64, 3), dtype=np.uint8))
    writer.release()
    return path.read_bytes()


class ClipsApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.video = write_video(Path(tmp) / "clip.avi")

    def make_client(self, probs, notify=None):
        self.detector = FakeDetector(probs)
        self.incidents = MemoryIncidents()
        self.storage = MemoryStorage()
        gate = IncidentGate(threshold=0.5, confirm_clips=2, cooldown_sec=30)
        app = create_app(self.detector, gate, self.incidents, self.storage, notify)
        return TestClient(app)

    def post_clip(self, client, camera_id="cam1", data=None):
        return client.post(
            "/clips",
            files={"file": ("clip.avi", data or self.video, "video/x-msvideo")},
            data={"camera_id": camera_id},
        )

    def test_two_fight_clips_create_incident(self):
        client = self.make_client([0.9, 0.8])
        first = self.post_clip(client)
        second = self.post_clip(client)
        self.assertEqual(first.status_code, 200)
        self.assertIsNone(first.json()["incident"])
        incident = second.json()["incident"]
        self.assertEqual(incident["camera_id"], "cam1")
        self.assertEqual(incident["status"], "new")
        self.assertAlmostEqual(incident["fight_prob"], 0.8, places=5)
        listed = client.get("/incidents").json()
        self.assertEqual([i["id"] for i in listed], [incident["id"]])

    def test_incident_stores_clip_and_jpeg_frame(self):
        client = self.make_client([0.9, 0.9])
        self.post_clip(client)
        incident = self.post_clip(client).json()["incident"]
        clip, _ = self.storage.objects[incident["clip_key"]]
        frame, frame_type = self.storage.objects[incident["frame_key"]]
        self.assertEqual(clip, self.video)
        self.assertEqual(frame_type, "image/jpeg")
        self.assertTrue(frame.startswith(b"\xff\xd8"))

    def test_clip_is_preprocessed_for_x3d(self):
        client = self.make_client([0.1])
        body = self.post_clip(client).json()
        self.assertEqual(self.detector.shapes[0][1:], (3, 13, 182, 182))
        self.assertAlmostEqual(body["fight_prob"], 0.1, places=5)

    def test_low_clip_between_fight_clips_gives_no_incident(self):
        client = self.make_client([0.9, 0.2, 0.9])
        for _ in range(3):
            self.assertIsNone(self.post_clip(client).json()["incident"])
        self.assertEqual(client.get("/incidents").json(), [])
        self.assertEqual(self.storage.objects, {})

    def test_cameras_do_not_confirm_each_other(self):
        client = self.make_client([0.9, 0.9])
        self.post_clip(client, camera_id="a")
        self.assertIsNone(self.post_clip(client, camera_id="b").json()["incident"])

    def test_unreadable_video_is_rejected(self):
        client = self.make_client([0.9])
        response = self.post_clip(client, data=b"not a video")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.detector.shapes, [])

    def test_incident_is_sent_to_notifier_with_stored_frame(self):
        sent = []
        client = self.make_client([0.9, 0.9], notify=lambda i, f, c: sent.append((i, f, c)))
        self.post_clip(client)
        self.assertEqual(sent, [])
        incident = self.post_clip(client).json()["incident"]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][0]["id"], incident["id"])
        self.assertEqual(sent[0][1], self.storage.objects[incident["frame_key"]][0])
        self.assertEqual(sent[0][2], self.video)

    def test_notifier_failure_does_not_break_request(self):
        def broken(incident, frame, clip):
            raise OSError("telegram недоступен")

        client = self.make_client([0.9, 0.9], notify=broken)
        self.post_clip(client)
        with self.assertLogs("api", level="ERROR"):
            response = self.post_clip(client)
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.json()["incident"])

    def test_db_outage_still_alerts_and_keeps_cooldown(self):
        """БД недоступна: драку не теряем (ответ 200 и алерт), а cooldown не даёт слать алерт на каждый клип."""

        class BrokenIncidents(MemoryIncidents):
            def add(self, incident):
                raise ConnectionError("db недоступна")

        sent = []
        self.make_client([0.9, 0.9])
        app = create_app(
            self.detector,
            IncidentGate(threshold=0.5, confirm_clips=1, cooldown_sec=30),
            BrokenIncidents(),
            self.storage,
            lambda i, f, c: sent.append(i["id"]),
        )
        client = TestClient(app)
        with self.assertLogs("api", level="ERROR"):
            first = self.post_clip(client)
        self.assertEqual(first.status_code, 200)
        self.assertIsNotNone(first.json()["incident"])
        self.assertEqual(sent, [first.json()["incident"]["id"]])
        second = self.post_clip(client)
        self.assertEqual(second.status_code, 200)
        self.assertIsNone(second.json()["incident"])
        self.assertEqual(len(sent), 1)

    def test_storage_outage_still_saves_incident_and_alerts(self):
        class BrokenStorage(MemoryStorage):
            def put(self, key, data, content_type):
                raise ConnectionError("minio недоступен")

        sent = []
        self.make_client([0.9])
        self.storage = BrokenStorage()
        app = create_app(
            self.detector,
            IncidentGate(threshold=0.5, confirm_clips=1, cooldown_sec=30),
            self.incidents,
            self.storage,
            lambda i, f, c: sent.append(i["id"]),
        )
        with self.assertLogs("api", level="ERROR"):
            response = self.post_clip(TestClient(app))
        self.assertEqual(response.status_code, 200)
        incident_id = response.json()["incident"]["id"]
        self.assertEqual([r["id"] for r in self.incidents.rows], [incident_id])
        self.assertEqual(sent, [incident_id])

    def test_empty_upload_is_rejected(self):
        client = self.make_client([0.9])
        response = client.post(
            "/clips", files={"file": ("clip.mp4", b"", "video/mp4")}, data={"camera_id": "cam1"}
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.detector.shapes, [])

    def test_truncated_video_is_rejected_or_scored_without_500(self):
        client = self.make_client([0.1])
        response = self.post_clip(client, data=self.video[: len(self.video) // 3])
        self.assertIn(response.status_code, (200, 422))

    def test_detector_always_runs_in_one_thread(self):
        """Инференс CUDA из каждого нового потока оставляет ~0.5 МБ памяти навсегда, а пул uvicorn потоки
        пересоздаёт: модель должна жить в одном потоке, откуда бы ни пришёл запрос."""
        threads = []

        class ThreadRecordingDetector(FakeDetector):
            def predict_batch(self, clips):
                threads.append(threading.get_ident())
                return super().predict_batch(clips)

        app = create_app(
            ThreadRecordingDetector([0.1] * 3),
            IncidentGate(threshold=0.5, confirm_clips=1, cooldown_sec=30),
            MemoryIncidents(),
            MemoryStorage(),
        )

        def post_from_own_client():
            with TestClient(app) as client:  # свой event loop и свой пул потоков
                self.assertEqual(self.post_clip(client).status_code, 200)

        for _ in range(3):
            caller = threading.Thread(target=post_from_own_client)
            caller.start()
            caller.join()
        self.assertEqual(len(threads), 3)
        self.assertEqual(len(set(threads)), 1)

    def test_incident_frame_is_served_as_jpeg(self):
        client = self.make_client([0.9, 0.9])
        self.post_clip(client)
        incident = self.post_clip(client).json()["incident"]
        response = client.get(f"/incidents/{incident['id']}/frame")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "image/jpeg")
        self.assertEqual(response.content, self.storage.objects[incident["frame_key"]][0])

    def test_frame_of_unknown_incident_is_404(self):
        client = self.make_client([])
        for incident_id in ("00000000-0000-0000-0000-000000000002", "../clips/x"):
            response = client.get(f"/incidents/{incident_id}/frame")
            self.assertEqual(response.status_code, 404, incident_id)


if __name__ == "__main__":
    unittest.main()
