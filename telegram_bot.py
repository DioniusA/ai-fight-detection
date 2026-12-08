"""Telegram-бот: алерт об инциденте (кадр + Confirm / False alarm) и обработка нажатий.

send_alert вызывает api.py сразу после записи инцидента. Нажатия ловит этот модуль как отдельный сервис
(long polling getUpdates): меняет incidents.status и дописывает решение в подпись сообщения, убирая кнопки.
Запуск сервиса: python telegram_bot.py (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DATABASE_URL из окружения).
Пока TELEGRAM_CHAT_ID не задан, бот пишет в лог chat_id всех входящих сообщений — так его и узнать.
"""

import json
import logging
import os
import time
import uuid
from datetime import timedelta, timezone

import httpx

log = logging.getLogger("telegram_bot")

ASTANA_TZ = timezone(timedelta(hours=5))
POLL_TIMEOUT_S = 30
RETRY_DELAY_S = 5
STATUS_LABELS = {"confirmed": "confirmed", "false_alarm": "false alarm"}
CALLBACK_ACTIONS = {"confirm": "confirmed", "false_alarm": "false_alarm"}


class TelegramClient:
    """Тонкая обёртка над Bot API: call("sendPhoto", files=..., chat_id=...) -> result."""

    def __init__(self, token: str, timeout_s: float = POLL_TIMEOUT_S + 10):
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.http = httpx.Client(timeout=timeout_s)

    def call(self, method: str, files: dict | None = None, **params):
        if files:
            # multipart: вложенные поля (reply_markup) — строкой JSON
            data = {
                k: v if isinstance(v, str | int) else json.dumps(v, ensure_ascii=False)
                for k, v in params.items()
            }
            response = self.http.post(
                f"{self.base_url}/{method}", data=data, files=files
            )
        else:
            response = self.http.post(f"{self.base_url}/{method}", json=params)
        body = response.json()
        if not body.get("ok"):
            raise RuntimeError(
                f"Telegram {method}: {body.get('description', response.status_code)}"
            )
        return body["result"]


def _json(value) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


def alert_caption(incident: dict) -> str:
    local_time = incident["created_at"].astimezone(ASTANA_TZ)
    return (
        "Fight detected\n"
        f"Camera: {incident['camera_id']}\n"
        f"Time: {local_time:%Y-%m-%d %H:%M:%S} (Astana, UTC+5)\n"
        f"p = {incident['fight_prob']:.2f}"
    )


def alert_keyboard(incident_id: str) -> dict:
    """callback_data — "<действие>:<uuid>" (≤ 64 байт)."""
    return {
        "inline_keyboard": [
            [
                {"text": "Confirm", "callback_data": f"confirm:{incident_id}"},
                {"text": "False alarm", "callback_data": f"false_alarm:{incident_id}"},
            ]
        ]
    }


def send_alert(client, chat_id: int | str, incident: dict, frame_jpeg: bytes) -> None:
    """Алерт кадром: подпись и кнопки."""
    client.call(
        "sendPhoto",
        files={"photo": (f"{incident['id']}.jpg", frame_jpeg, "image/jpeg")},
        chat_id=chat_id,
        caption=alert_caption(incident),
        reply_markup=alert_keyboard(incident["id"]),
    )


def send_incident(
    client, chat_id: int | str, incident: dict, frame_jpeg: bytes, clip: bytes
) -> None:
    """Клип mp4 (с телефона) — одним видео с подписью и кнопками: по ролику видно, драка ли это, по кадру — не
    всегда. Другие форматы Telegram показал бы файлом, а не видео, — для них алерт кадром."""
    if not incident["clip_key"].endswith(".mp4"):
        send_alert(client, chat_id, incident, frame_jpeg)
        return
    client.call(
        "sendVideo",
        files={"video": (f"{incident['id']}.mp4", clip, "video/mp4")},
        chat_id=chat_id,
        caption=alert_caption(incident),
        reply_markup=alert_keyboard(incident["id"]),
        supports_streaming=True,
    )


def parse_callback(data: str) -> tuple[str, str] | None:
    """ "confirm:<uuid>" -> ("confirmed", uuid); неизвестное действие или не uuid -> None."""
    action, _, incident_id = data.partition(":")
    if action not in CALLBACK_ACTIONS:
        return None
    try:
        return CALLBACK_ACTIONS[action], str(uuid.UUID(incident_id))
    except ValueError:
        return None


def handle_update(client, incidents, chat_id: int | str, update: dict) -> None:
    """Нажатие кнопки -> incidents.set_status + правка подписи; прочее не меняет статусы."""
    if "message" in update:
        log.info("сообщение из chat_id=%s", update["message"]["chat"]["id"])
        return
    callback = update.get("callback_query")
    if not callback:
        return

    message = callback.get("message") or {}
    parsed = parse_callback(callback.get("data", ""))
    from_our_chat = str(message.get("chat", {}).get("id")) == str(chat_id)
    if not parsed or not from_our_chat:
        client.call("answerCallbackQuery", callback_query_id=callback["id"])
        return

    status, incident_id = parsed
    if not incidents.set_status(incident_id, status):
        client.call(
            "answerCallbackQuery",
            callback_query_id=callback["id"],
            text="Incident not found",
        )
        return
    label = STATUS_LABELS[status]
    client.call(
        "editMessageCaption",
        chat_id=message["chat"]["id"],
        message_id=message["message_id"],
        caption=f"{message.get('caption', '')}\n\nStatus: {label}",
    )
    client.call("answerCallbackQuery", callback_query_id=callback["id"], text=label)
    log.info("инцидент %s -> %s", incident_id, status)


def poll(client, incidents, chat_id: int | str) -> None:
    offset = 0
    while True:
        try:
            updates = client.call(
                "getUpdates",
                offset=offset,
                timeout=POLL_TIMEOUT_S,
                allowed_updates=["message", "callback_query"],
            )
        except (httpx.HTTPError, RuntimeError, ValueError) as exc:  # ValueError — не JSON (502 от прокси и т.п.)
            log.warning("getUpdates: %s, повтор через %d с", exc, RETRY_DELAY_S)
            time.sleep(RETRY_DELAY_S)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            try:
                handle_update(client, incidents, chat_id, update)
            except Exception:  # сеть, БД: одно нажатие теряется, бот живёт; кнопки остаются, можно нажать снова
                log.exception("не удалось обработать update %s", update["update_id"])


def main() -> None:
    from storage import PostgresIncidents

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(
        logging.WARNING
    )  # иначе в лог уходит URL с токеном
    client = TelegramClient(os.environ["TELEGRAM_BOT_TOKEN"])
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not chat_id:
        log.warning("TELEGRAM_CHAT_ID не задан: напиши боту, chat_id появится в логе")
    poll(client, PostgresIncidents(os.environ["DATABASE_URL"]), chat_id)


if __name__ == "__main__":
    main()
