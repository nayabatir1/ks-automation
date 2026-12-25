"""Telegram messages from the runner (a job failed, the game didn't open, the account is in use elsewhere).

Uses TELEGRAM_TOKEN and TELEGRAM_CHAT_ID from .env (see telegram_bot.py); without them it does nothing.
A message that can't be sent is only logged: it must never fail or slow down a job.
"""

import html
import json
import logging
import os
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

log = logging.getLogger("runner")


def send(text: str, photo: Path | None = None) -> None:
    """text is Telegram HTML (<b>, <i>, <blockquote>): put anything from outside through html.escape first.
    With photo: the picture with the text under it (a text too long for a caption comes as its own message)."""
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return
    api = f"https://api.telegram.org/bot{token}/"
    try:
        if photo and photo.exists():
            caption = text if len(text) <= 1024 else ""
            boundary = uuid.uuid4().hex
            fields = {"chat_id": chat, "caption": caption, "parse_mode": "HTML"}
            body = b"".join(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                for k, v in fields.items()
            )
            body += (
                f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="{photo.name}"\r\n'
                "Content-Type: image/jpeg\r\n\r\n"
            ).encode()
            body += photo.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
            req = urllib.request.Request(
                api + "sendPhoto", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"}
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                json.loads(r.read())
            if caption:
                return
        data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000], "parse_mode": "HTML"}).encode()
        with urllib.request.urlopen(api + "sendMessage", data, timeout=10) as r:
            json.loads(r.read())
    except Exception as e:  # noqa: BLE001 — no network, Telegram down, ...: the job goes on
        log.warning("Telegram message not sent: %s", e)


def reason(status: str, error: str | None) -> str:
    """The runner's error as a sentence (HTML-escaped): "ElementNotFound: x" -> "X." / a timeout -> "It took too
    long (240 s)."."""
    if status == "timeout":
        return f"It took too long ({(error or '').removeprefix('exceeded ')}) and was stopped."
    text = (error or "unknown error").split(": ", 1)[-1].strip()
    text = text[:1].upper() + text[1:]
    return html.escape(text if text.endswith((".", "!", "?", ")")) else text + ".")


def took(secs: float) -> str:
    """How long a job took: "45 s", "3 min 05 s"."""
    s = round(secs)
    return f"{s} s" if s < 60 else f"{s // 60} min {s % 60:02d} s"
