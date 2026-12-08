import unittest
import uuid
from datetime import UTC, datetime
from unittest.mock import patch

from telegram_bot import handle_update, poll, send_alert, send_incident

CHAT_ID = 42
INCIDENT_ID = str(uuid.UUID(int=1))


class FakeTelegram:
    """Записывает вызовы Bot API; ответ sendPhoto — сообщение с id 7."""

    def __init__(self):
        self.calls = []

    def call(self, method, files=None, **params):
        self.calls.append((method, params, files))
        return {"message_id": 7} if method == "sendPhoto" else True

    def methods(self):
        return [method for method, _, _ in self.calls]


class MemoryStatuses:
    def __init__(self, ids):
        self.status = {i: "new" for i in ids}

    def set_status(self, incident_id, status):
        if incident_id not in self.status:
            return False
        self.status[incident_id] = status
        return True


def make_incident(clip_ext=".avi"):
    return {
        "id": INCIDENT_ID,
        "camera_id": "phone",
        "created_at": datetime(2026, 12, 5, 9, 30, 15, tzinfo=UTC),
        "fight_prob": 0.9871,
        "status": "new",
        "clip_key": f"clips/{INCIDENT_ID}{clip_ext}",
        "frame_key": f"frames/{INCIDENT_ID}.jpg",
    }


def make_callback(data, chat_id=CHAT_ID):
    return {
        "update_id": 1,
        "callback_query": {
            "id": "cb1",
            "data": data,
            "message": {
                "message_id": 7,
                "chat": {"id": chat_id},
                "caption": "Fight detected",
            },
        },
    }


class SendAlertTest(unittest.TestCase):
    def setUp(self):
        self.tg = FakeTelegram()
        send_alert(self.tg, CHAT_ID, make_incident(), b"\xff\xd8jpeg")
        self.method, self.params, self.files = self.tg.calls[0]

    def test_sends_frame_as_photo_to_chat(self):
        self.assertEqual(self.method, "sendPhoto")
        self.assertEqual(self.params["chat_id"], CHAT_ID)
        self.assertEqual(self.files["photo"][1], b"\xff\xd8jpeg")

    def test_caption_has_camera_local_time_and_prob(self):
        caption = self.params["caption"]
        self.assertIn("phone", caption)
        self.assertIn("2026-12-05 14:30:15", caption)  # UTC+5, Астана
        self.assertIn("0.99", caption)

    def test_buttons_carry_incident_id(self):
        row = self.params["reply_markup"]["inline_keyboard"][0]
        self.assertEqual(
            [b["callback_data"] for b in row],
            [f"confirm:{INCIDENT_ID}", f"false_alarm:{INCIDENT_ID}"],
        )
        for button in row:
            self.assertLessEqual(len(button["callback_data"].encode()), 64)


class SendIncidentTest(unittest.TestCase):
    def test_mp4_clip_is_sent_as_single_video_alert(self):
        tg = FakeTelegram()
        send_incident(tg, CHAT_ID, make_incident(".mp4"), b"\xff\xd8jpeg", b"mp4data")
        self.assertEqual(tg.methods(), ["sendVideo"])
        _, params, files = tg.calls[0]
        self.assertEqual(params["chat_id"], CHAT_ID)
        self.assertEqual(files["video"][1], b"mp4data")
        self.assertIn("Fight detected", params["caption"])
        row = params["reply_markup"]["inline_keyboard"][0]
        self.assertEqual(row[0]["callback_data"], f"confirm:{INCIDENT_ID}")

    def test_non_mp4_clip_falls_back_to_photo_alert(self):
        tg = FakeTelegram()
        send_incident(tg, CHAT_ID, make_incident(".avi"), b"\xff\xd8jpeg", b"avidata")
        self.assertEqual(tg.methods(), ["sendPhoto"])
        self.assertEqual(tg.calls[0][2]["photo"][1], b"\xff\xd8jpeg")


class HandleCallbackTest(unittest.TestCase):
    def setUp(self):
        self.tg = FakeTelegram()
        self.incidents = MemoryStatuses([INCIDENT_ID])

    def handle(self, update):
        handle_update(self.tg, self.incidents, CHAT_ID, update)

    def test_confirm_sets_status_and_edits_message(self):
        self.handle(make_callback(f"confirm:{INCIDENT_ID}"))
        self.assertEqual(self.incidents.status[INCIDENT_ID], "confirmed")
        self.assertEqual(
            self.tg.methods(), ["editMessageCaption", "answerCallbackQuery"]
        )
        _, edit, _ = self.tg.calls[0]
        self.assertEqual((edit["chat_id"], edit["message_id"]), (CHAT_ID, 7))
        self.assertTrue(edit["caption"].startswith("Fight detected"))
        self.assertIn("Status: confirmed", edit["caption"])
        self.assertNotIn("reply_markup", edit)  # кнопки убираются

    def test_false_alarm_sets_status(self):
        self.handle(make_callback(f"false_alarm:{INCIDENT_ID}"))
        self.assertEqual(self.incidents.status[INCIDENT_ID], "false_alarm")
        self.assertIn("Status: false alarm", self.tg.calls[0][1]["caption"])

    def test_unknown_incident_only_answers(self):
        self.handle(make_callback(f"confirm:{uuid.UUID(int=2)}"))
        self.assertEqual(self.tg.methods(), ["answerCallbackQuery"])
        self.assertIn("not found", self.tg.calls[0][1]["text"])

    def test_malformed_data_is_ignored(self):
        for data in ("confirm:not-a-uuid", f"delete:{INCIDENT_ID}", "garbage"):
            self.handle(make_callback(data))
        self.assertEqual(self.incidents.status[INCIDENT_ID], "new")
        self.assertEqual(self.tg.methods(), ["answerCallbackQuery"] * 3)

    def test_callback_from_other_chat_is_ignored(self):
        self.handle(make_callback(f"confirm:{INCIDENT_ID}", chat_id=999))
        self.assertEqual(self.incidents.status[INCIDENT_ID], "new")
        self.assertEqual(self.tg.methods(), ["answerCallbackQuery"])

    def test_plain_message_does_not_change_status(self):
        self.handle({"update_id": 2, "message": {"chat": {"id": 5}, "text": "/start"}})
        self.assertEqual(self.incidents.status[INCIDENT_ID], "new")



class StopPolling(BaseException):
    pass


class PollingTelegram(FakeTelegram):
    """getUpdates отдаёт пачки по очереди (исключение — бросает), когда пачки кончились — останавливает poll."""

    def __init__(self, batches):
        super().__init__()
        self.batches = list(batches)

    def call(self, method, files=None, **params):
        if method != "getUpdates":
            return super().call(method, files, **params)
        if not self.batches:
            raise StopPolling
        batch = self.batches.pop(0)
        if isinstance(batch, Exception):
            raise batch
        return batch


class PollTest(unittest.TestCase):
    def poll(self, client, incidents):
        with patch("telegram_bot.time.sleep"), self.assertRaises(StopPolling):
            poll(client, incidents, CHAT_ID)

    def test_db_error_on_click_does_not_stop_polling(self):
        class BrokenStatuses(MemoryStatuses):
            def set_status(self, incident_id, status):
                raise ConnectionError("db недоступна")

        later = {**make_callback(f"confirm:{INCIDENT_ID}"), "update_id": 2}
        client = PollingTelegram([[make_callback(f"confirm:{INCIDENT_ID}")], [later]])
        with self.assertLogs("telegram_bot", level="ERROR") as logs:
            self.poll(client, BrokenStatuses([INCIDENT_ID]))
        self.assertEqual(len([r for r in logs.records if r.levelname == "ERROR"]), 2)

    def test_bad_telegram_response_is_retried(self):
        statuses = MemoryStatuses([INCIDENT_ID])
        client = PollingTelegram([ValueError("не JSON"), [make_callback(f"confirm:{INCIDENT_ID}")]])
        with self.assertLogs("telegram_bot", level="WARNING"):
            self.poll(client, statuses)
        self.assertEqual(statuses.status[INCIDENT_ID], "confirmed")


if __name__ == "__main__":
    unittest.main()
