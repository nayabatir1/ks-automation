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

log = logging.getLogger("runner")


def send(text: str) -> None:
    """text is Telegram HTML (<b>, <i>, <blockquote>): put anything from outside through html.escape first."""
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000], "parse_mode": "HTML"}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=10) as r:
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
