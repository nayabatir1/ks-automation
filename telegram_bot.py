#!/usr/bin/env python3
"""Telegram remote for the bot: pause / resume, a reminder 5 min before a session starts, and jobs.toml edits.

Runs on its own (systemd user service ks-telegram), next to the every-minute runner. Settings in .env:
    TELEGRAM_TOKEN=123:abc    # from @BotFather
    TELEGRAM_CHAT_ID=12345    # only this chat is obeyed; leave it out once, send /start, and the bot tells you it

Commands: /status, /next, /pause [2h], /resume, /jobs, /on NAME, /off NAME, /set SECTION KEY VALUE, /show SECTION.
Only the standard library: long polling on the Bot API, no webhook, nothing to open on the router.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

import config
from core import pause
from core.loader import load_tasks
from core.schedule import utcnow
from core.state import State
from core.switches import SWITCHES_FILE
from core.timeparse import parse_duration
from run import HAND_PAUSE, _fmt_both, job_next

log = logging.getLogger("telegram")
TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
API = f"https://api.telegram.org/bot{TOKEN}/"
REMIND_BEFORE = timedelta(minutes=5)
SAME_SESSION = timedelta(minutes=1)  # jobs due this close to the first one start in the same session
POLL_SECONDS = 20  # long-poll wait; the reminder is checked between polls

COMMANDS = [
    ("status", "paused? and what runs next"),
    ("next", "the next jobs and when they run"),
    ("pause", "pause, e.g. /pause 2h (default 1h)"),
    ("resume", "end the pause now"),
    ("jobs", "which jobs are on / off"),
    ("on", "turn on a job or part: /on fountain, /on dailies.gems"),
    ("off", "turn off a job or part: /off voyage"),
    ("set", "change a value: /set farming queues 5"),
    ("show", "show a jobs.toml section: /show farming"),
]


# ------------------------------------------------------------------ Telegram API
def call(method: str, **params: object) -> dict:
    data = urllib.parse.urlencode({k: v if isinstance(v, str) else json.dumps(v) for k, v in params.items()})
    with urllib.request.urlopen(API + method, data.encode(), timeout=POLL_SECONDS + 15) as r:
        return json.loads(r.read())


def send(text: str, chat: str = "") -> None:
    try:
        call("sendMessage", chat_id=chat or CHAT_ID, text=text[:4000])
    except (urllib.error.URLError, OSError) as e:
        log.warning("send failed: %s", e)


# ------------------------------------------------------------------ what runs when
def upcoming() -> list[tuple[datetime, str]]:
    """Every enabled job's next run, soonest first (as `run.py --timeline`)."""
    now, state = utcnow(), State(config.STATE_FILE)
    items = []
    for name, t in load_tasks().items():
        if t.enabled:
            items += [(job_next(name, j, state, now), j.name) for j in t.job_list() if j.enabled]
    return sorted((i for i in items if i[0]), key=lambda i: i[0])


def next_session() -> tuple[datetime, list[str]] | None:
    """When the runner next opens the game and which jobs it runs then. A pause holds everything until it ends."""
    items = upcoming()
    if not items:
        return None
    p = pause.get()
    start = max(items[0][0], p["until"]) if p else items[0][0]
    start = max(start, utcnow())
    return start, [n for when, n in items if when <= start + SAME_SESSION]


def runner_busy() -> bool:
    """A session is running right now (run.py holds its lock)."""
    try:
        with open(config.LOCK_FILE, "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fh, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True


def left(when: datetime) -> str:
    mins = max(0, round((when - utcnow()).total_seconds() / 60))
    return "now" if mins == 0 else f"in {mins // 60}h{mins % 60:02d}m" if mins >= 60 else f"in {mins} min"


def status_text() -> str:
    p = pause.get()
    lines = [f"PAUSED until {_fmt_both(p['until'])} ({p['reason']})" if p else "Running (not paused)"]
    if runner_busy():
        lines.append("A session is running now.")
    s = next_session()
    if s:
        lines.append(f"Next session {left(s[0])}, {_fmt_both(s[0])}: {', '.join(s[1])}")
    return "\n".join(lines)


def next_text(count: int = 12) -> str:
    rows = [f"{_fmt_both(when)}  {left(when):>11}  {name}" for when, name in upcoming()[:count]]
    return "\n".join(rows) or "(nothing enabled)"


# ------------------------------------------------------------------ jobs.toml
def toml_value(text: str) -> object:
    """A value as TOML reads it (true / 5 / "x"); None when it isn't one."""
    try:
        return tomllib.loads(f"v = {text}")["v"]
    except tomllib.TOMLDecodeError:
        return None


def edit_toml(section: str, key: str, value: object) -> None:
    """Set `key = value` in [section] of jobs.toml, keeping the comments. Adds the key (or section) if missing.
    The new file must still parse, else nothing is written."""
    text = SWITCHES_FILE.read_text()
    lines = text.splitlines()
    new_val = (
        json.dumps(value) if isinstance(value, str) else str(value).lower() if isinstance(value, bool) else str(value)
    )
    head = re.compile(rf"^\s*\[{re.escape(section)}\]\s*(#.*)?$")
    start = next((i for i, ln in enumerate(lines) if head.match(ln)), None)
    if start is None:
        lines += ["", f"[{section}]", f"{key} = {new_val}"]
    else:
        end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\s*\[", lines[i])), len(lines))
        line_re = re.compile(rf"^(\s*{re.escape(key)}\s*=\s*)([^#]*?)(\s*#.*)?$")
        hit = next((i for i in range(start + 1, end) if line_re.match(lines[i])), None)
        if hit is None:
            last = max(
                (i for i in range(start + 1, end) if lines[i].strip() and not lines[i].lstrip().startswith("#")),
                default=start,
            )
            lines.insert(last + 1, f"{key} = {new_val}")
        else:
            m = line_re.match(lines[hit])
            assert m
            pad = " " * (len(m.group(2)) - len(new_val)) if m.group(3) else ""  # keep the comments lined up
            lines[hit] = f"{m.group(1)}{new_val}{pad}{m.group(3) or ''}"
    out = "\n".join(lines) + "\n"
    tomllib.loads(out)  # raises if the edit broke the file: nothing written
    tmp = SWITCHES_FILE.with_suffix(".tmp")
    tmp.write_text(out)
    tmp.replace(SWITCHES_FILE)


def get_section(section: str) -> dict | None:
    data: object = tomllib.loads(SWITCHES_FILE.read_text())
    for part in section.split("."):
        data = data.get(part) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else None


def known_jobs() -> set[str]:
    return {j.name for t in load_tasks().values() for j in t.job_list()}


def switch(arg: str, on: bool) -> str:
    """/on NAME, /off NAME: a job ([jobs]) or a part (job.part -> [parts.job])."""
    if not arg:
        return "Which one? e.g. /off voyage or /off dailies.gems"
    job, _, part = arg.partition(".")
    if job not in known_jobs():
        return f"No job called {job!r}. /jobs lists them."
    section, key = (f"parts.{job}", part) if part else ("jobs", job)
    if part and part not in (get_section(section) or {}):
        return f"{job} has no part {part!r} in jobs.toml. /show parts.{job} lists them."
    edit_toml(section, key, on)
    return f"{arg} is now {'ON' if on else 'OFF'} (counts from the next run)."


def set_value(args: list[str]) -> str:
    if len(args) < 3:
        return "Use: /set SECTION KEY VALUE, e.g. /set farming queues 5 or /set troops_training.quantity Barracks 1500"
    section, key, raw = args[0], args[1], " ".join(args[2:])
    if section not in {"settings", "jobs"} and section.split(".")[0] not in known_jobs() | {"parts"}:
        return f"No section [{section}] for a job. /show SECTION to look first."
    value = toml_value(raw)
    if value is None:
        return f"{raw!r} isn't a value: use a number, true / false, or text in quotes."
    old = (get_section(section) or {}).get(key)
    if old is not None and type(old) is not type(value):
        return f"[{section}] {key} is {old!r}; {raw!r} is a different kind of value, so nothing changed."
    edit_toml(section, key, value)
    return f"[{section}] {key} = {json.dumps(value) if isinstance(value, str) else value} (counts from the next run)."


def jobs_text() -> str:
    on = get_section("jobs") or {}
    return "\n".join(f"{'ON ' if on.get(n, True) else 'off'}  {n}" for n in sorted(known_jobs()))


def show_text(section: str) -> str:
    if not section:
        data = tomllib.loads(SWITCHES_FILE.read_text())
        names = [k for k, v in data.items() if isinstance(v, dict)]
        return "Sections: " + ", ".join(names) + "\nParts: " + ", ".join(f"parts.{k}" for k in data.get("parts", {}))
    table = get_section(section)
    if table is None:
        return f"No section [{section}]. /show lists them."
    return f"[{section}]\n" + "\n".join(f"{k} = {v}" for k, v in table.items() if not isinstance(v, dict))


# ------------------------------------------------------------------ commands
def handle(text: str) -> str:
    cmd, *args = text.strip().split()
    cmd = cmd.split("@")[0].lower().lstrip("/")
    arg = args[0] if args else ""
    if cmd in {"start", "help"}:
        return "Commands:\n" + "\n".join(f"/{c} - {d}" for c, d in COMMANDS)
    if cmd == "status":
        return status_text()
    if cmd == "next":
        return next_text()
    if cmd == "pause":
        duration = parse_duration(arg, two_part="hm") if arg else timedelta(minutes=config.DEFAULT_PAUSE_MINUTES)
        if not duration:
            return f"Can't read {arg!r}; use e.g. 2h, 90m, 1h30m"
        until = pause.pause_for(duration, HAND_PAUSE)
        busy = "\nA session is running: it stops after its current job." if runner_busy() else ""
        return f"Paused until {_fmt_both(until)}.{busy}"
    if cmd == "resume":
        return "Resumed: due jobs run within a minute." if pause.resume() else "Was not paused."
    if cmd == "jobs":
        return jobs_text()
    if cmd in {"on", "off"}:
        return switch(arg, cmd == "on")
    if cmd == "set":
        return set_value(args)
    if cmd == "show":
        return show_text(arg)
    return "Unknown command. /help lists them."


# ------------------------------------------------------------------ reminder
_reminded: datetime | None = None  # the session start a reminder was sent for


def remind() -> None:
    """5 min before the runner opens the game: say when and what, so you can /pause if you're playing.
    Once per session start; none while a session is running (its follow-up jobs belong to it)."""
    global _reminded
    if runner_busy():
        return
    s = next_session()
    if not s:
        return
    start, names = s
    wait = start - utcnow()
    if wait > REMIND_BEFORE or wait < timedelta(seconds=30):
        return
    key = start.replace(second=0, microsecond=0)
    if key == _reminded:
        return
    _reminded = key
    send(f"Bot starts {left(start)} ({_fmt_both(start)}): {', '.join(names)}\n/pause to hold it, e.g. /pause 1h")


# ------------------------------------------------------------------ main
def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    if not TOKEN:
        log.error("TELEGRAM_TOKEN is not set in .env")
        return 1
    if not CHAT_ID:
        log.warning("TELEGRAM_CHAT_ID is not set: send /start to the bot and it replies with your chat id")
    try:
        call("setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS])
    except (urllib.error.URLError, OSError) as e:
        log.warning("setMyCommands failed: %s", e)
    offset = 0
    while True:
        try:
            updates = call("getUpdates", offset=offset, timeout=POLL_SECONDS, allowed_updates=["message"])
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
            log.warning("poll failed: %s", e)
            time.sleep(10)
            continue
        for u in updates.get("result", []):
            offset = u["update_id"] + 1
            msg = u.get("message") or {}
            chat, text = str(msg.get("chat", {}).get("id", "")), msg.get("text", "")
            if not text.startswith("/"):
                continue
            if not CHAT_ID:
                log.warning("chat id %s sent /start; put TELEGRAM_CHAT_ID=%s in .env", chat, chat)
                send(f"Your chat id is {chat}. Put TELEGRAM_CHAT_ID={chat} in .env and restart ks-telegram.", chat)
                continue
            if chat != CHAT_ID:  # anyone else who finds the bot is ignored
                log.warning("ignored a message from chat %s", chat)
                continue
            log.info("command: %s", text)
            try:
                reply = handle(text)
            except Exception as e:  # a bad command must not stop the bot
                log.exception("command failed")
                reply = f"Failed: {e}"
            send(reply)
        if CHAT_ID:
            try:
                remind()
            except Exception:
                log.exception("reminder check failed")


if __name__ == "__main__":
    raise SystemExit(main())
