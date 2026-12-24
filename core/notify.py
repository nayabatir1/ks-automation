"""Telegram messages from the runner (job failed, account in use on another device).

Uses TELEGRAM_TOKEN and TELEGRAM_CHAT_ID from .env (see telegram_bot.py); without them it does nothing.
A message that can't be sent is only logged: it must never fail or slow down a job.
"""

import json
import logging
import os
import urllib.parse
import urllib.request

log = logging.getLogger("runner")


def send(text: str) -> None:
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000]}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=10) as r:
            json.loads(r.read())
    except Exception as e:  # noqa: BLE001 — no network, Telegram down, ...: the job goes on
        log.warning("Telegram message not sent: %s", e)
