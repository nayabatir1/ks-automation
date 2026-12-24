#!/usr/bin/env python3
"""Telegram remote for the bot: pause / resume, reminders before jobs start, and editing jobs.toml with buttons.

Runs on its own (systemd user service ks-telegram), next to the every-minute runner. Settings in .env:
    TELEGRAM_TOKEN=123:abc    # from @BotFather
    TELEGRAM_CHAT_ID=12345    # only this chat is obeyed; leave it out once, send /start, and the bot tells you it

Commands: /status, /next, /pause [2h], /resume, /start (run a job or a part now), /edit (jobs, their parts and
settings, by buttons), /cancel, /help.
Only the standard library: long polling on the Bot API, no webhook, nothing to open on the router.
"""

from __future__ import annotations

import fcntl
import html
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta

import config
from core import pause
from core.labels import JOBS, PARTS, SETTINGS, label
from core.loader import load_tasks
from core.localtime import when
from core.schedule import utcnow
from core.state import State
from core.switches import SWITCHES_FILE
from core.timeparse import parse_duration
from run import HAND_PAUSE, RUNNING_FILE, job_next

log = logging.getLogger("telegram")
TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
API = f"https://api.telegram.org/bot{TOKEN}/"
REMIND_BEFORE = timedelta(minutes=5)
SAME_SESSION = timedelta(minutes=1)  # jobs due this close to the first one start in the same session
POLL_SECONDS = 20  # long-poll wait; the reminder is checked between polls

COMMANDS = [
    ("status", "Is the bot on, and what runs next"),
    ("next", "The next 3 jobs and their times"),
    ("pause", "Hold the bot, e.g. /pause 2h (1 h if no time given)"),
    ("resume", "Turn the bot back on now"),
    ("start", "Run a job or one of its parts now: pick with buttons, or /start dailies gems"),
    ("edit", "Jobs, parts and settings: pick with buttons, or /edit farming queues 5"),
    ("cancel", "Stop an /edit that's waiting for a number"),
    ("help", "What I can do"),
]


# ------------------------------------------------------------------ Telegram API
def call(method: str, **params: object) -> dict:
    data = urllib.parse.urlencode({k: v if isinstance(v, str) else json.dumps(v) for k, v in params.items()})
    with urllib.request.urlopen(API + method, data.encode(), timeout=POLL_SECONDS + 15) as r:
        return json.loads(r.read())


Buttons = list[tuple[str, str]]  # (label, callback data) — shown two per row


def keyboard(buttons: Buttons) -> dict:
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]}


def send(text: str, chat: str = "", buttons: Buttons | None = None) -> None:
    params: dict[str, object] = {"chat_id": chat or CHAT_ID, "text": text[:4000], "parse_mode": "HTML"}
    if buttons:
        params["reply_markup"] = keyboard(buttons)
    try:
        call("sendMessage", **params)
    except (urllib.error.URLError, OSError) as e:
        log.warning("send failed: %s", e)


def edit(chat: str, message_id: int, text: str, buttons: Buttons | None = None) -> None:
    """Replace a message's text and buttons (a tapped menu turns into the next step)."""
    try:
        call(
            "editMessageText",
            chat_id=chat,
            message_id=message_id,
            text=text[:4000],
            parse_mode="HTML",
            reply_markup=keyboard(buttons or []),
        )
    except (urllib.error.URLError, OSError) as e:
        log.warning("edit failed: %s", e)


# ------------------------------------------------------------------ what runs when
def upcoming() -> list[tuple[datetime, str]]:
    """Every enabled job's next run, soonest first (as `run.py --timeline`)."""
    now, state = utcnow(), State(config.STATE_FILE)
    items = []
    for name, t in load_tasks().items():
        if t.enabled:
            items += [(job_next(name, j, state, now), j.name) for j in t.job_list() if j.enabled]
    return sorted((i for i in items if i[0]), key=lambda i: i[0])


def next_session(skip: str = "") -> tuple[datetime, list[str]] | None:
    """When the runner next opens the game and which jobs it runs then. A pause holds everything until it ends.
    skip: the job running now (it still looks due until it ends)."""
    items = [i for i in upcoming() if i[1] != skip]
    if not items:
        return None
    p = pause.get()
    start = max(items[0][0], p["until"]) if p else items[0][0]
    start = max(start, utcnow())
    return start, [n for at, n in items if at <= start + SAME_SESSION]


def runner_busy() -> bool:
    """A session is running right now (run.py holds its lock)."""
    try:
        with open(config.LOCK_FILE, "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fh, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True


esc = html.escape  # anything typed or read from outside goes through this: messages are Telegram HTML


def at_html(dt: datetime) -> str:
    """The time with the local part in bold: "tomorrow <b>08:05</b> <i>(00:05 UTC)</i>"."""
    local, _, utc = when(dt).partition(" (")
    day, _, clock = local.rpartition(" ")
    return f"{day + ' ' if day else ''}<b>{clock}</b> <i>({utc}</i>"


def left(at: datetime) -> str:
    """ "now", "in 5 min", "in 2 h 05 min"."""
    mins = max(0, round((at - utcnow()).total_seconds() / 60))
    if mins == 0:
        return "now"
    return f"in {mins // 60} h {mins % 60:02d} min" if mins >= 60 else f"in {mins} min"


REASONS = {HAND_PAUSE: "you asked", "account logged in on another device": "you were logged in on another device"}


def status_text() -> str:
    p = pause.get()
    if p:
        lines = [
            f"🟡 <b>On hold</b> until {at_html(p['until'])}",
            f"<i>Because {REASONS.get(p['reason'], esc(p['reason']))}.</i>",
        ]
    else:
        lines = ["🟢 <b>The bot is on</b>"]
    running = ""
    if runner_busy():
        try:
            r = json.loads(RUNNING_FILE.read_text())
            running = r["job"]
            name = PARTS[r["job"]][r["part"]][0] if r["part"] in PARTS.get(r["job"], {}) else label(r["job"])
            mins = round((utcnow() - datetime.fromisoformat(r["since"])).total_seconds() / 60)
            since = (
                "just started"
                if mins < 1
                else f"for {mins} min"
                if mins < 60
                else f"for {mins // 60} h {mins % 60:02d} min"
            )
            lines.append(f"▶️ <b>{name}</b> is running · <i>{since}</i>")
        except (FileNotFoundError, ValueError, KeyError):
            lines.append("<i>The game is open; the next job is about to start.</i>")
    s = next_session(skip=running)
    if s:
        lines += ["", f"⏭ <b>Next</b> · {left(s[0])} · {at_html(s[0])}", *(f"• {label(n)}" for n in s[1])]
    return "\n".join(lines)


def next_text(count: int = 3) -> str:
    """The next jobs; those starting at the same minute share a line."""
    groups: list[tuple[datetime, list[str]]] = []
    for at, name in upcoming()[:count]:
        if groups and at - groups[-1][0] < timedelta(minutes=1):
            groups[-1][1].append(label(name))
        else:
            groups.append((at, [label(name)]))
    if not groups:
        return "<i>No jobs are on.</i>"
    rows = [f"<b>{', '.join(names)}</b>\n{at_html(at)} · <i>{left(at)}</i>" for at, names in groups]
    return "🗓 <b>Coming up</b>\n\n" + "\n\n".join(rows)


# ------------------------------------------------------------------ jobs.toml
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


def job_settings(job: str) -> list[tuple[str, str]]:
    """The (section, key) number settings of a job ("settings" = the general ones)."""
    return [(s, k) for s, k in SETTINGS if s.split(".")[0] == job]


def is_on(section: str, key: str) -> bool:
    return bool((get_section(section) or {}).get(key, True))


# ------------------------------------------------------------------ /edit: menus
Reply = str | tuple[str, Buttons]
_waiting: dict[str, tuple[str, str]] = {}  # chat -> (section, key) whose new value the next message is


def edit_menu() -> Reply:
    """Every job, with ✅ / ⛔, plus the general settings."""
    buttons = [
        (f"{'✅' if is_on('jobs', n) else '⛔'} {label(n)}", f"job:{n}") for n in sorted(known_jobs(), key=label)
    ]
    return "✏️ <b>Edit</b>\nWhich job do you want to change?", [*buttons, ("⚙️ General settings", "job:settings")]


def job_page(job: str, note: str = "") -> Reply:
    """A job: what it does, when it runs next, and buttons for everything it has (on / off, parts, numbers)."""
    head = f"{note}\n\n" if note else ""
    if job == "settings":
        lines, buttons = ["⚙️ <b>General settings</b>"], []
    else:
        on = is_on("jobs", job)
        title, about = JOBS.get(job, (label(job), ""))
        nxt = next((at for at, n in upcoming() if n == job), None)
        state = f"Next run: {at_html(nxt)}" if on and nxt else "On." if on else "<i>Off: it doesn't run.</i>"
        lines = [f"{'✅' if on else '⛔'} <b>{title}</b>", f"<blockquote>{about}</blockquote>", state]
        buttons = [("⛔ Turn off" if on else "✅ Turn on", f"tog:jobs:{job}")]
        parts = PARTS.get(job, {})
        if parts:
            lines.append("\n<b>Parts</b> <i>(tap to turn on or off)</i>")
            for key, (name, desc) in parts.items():
                mark = "✅" if is_on(f"parts.{job}", key) else "⛔"
                lines.append(f"{mark} <b>{name}</b>: {desc}")
                buttons.append((f"{mark} {name}", f"tog:parts.{job}:{key}"))
    settings = job_settings(job)
    if settings:
        lines.append("\n<b>Settings</b> <i>(tap to change)</i>")
        for section, key in settings:
            name, desc, _ = SETTINGS[(section, key)]
            value = (get_section(section) or {}).get(key)
            lines.append(f"🔢 <b>{name}: {value}</b>\n      <i>{desc}</i>")
            buttons.append((f"{name}: {value}", f"num:{section}:{key}"))
    return head + "\n".join(lines), [*buttons, ("« All jobs", "edit")]


def toggle(section: str, key: str) -> Reply:
    """Flip the job's or a part's switch, then show the job again with what changed on top."""
    job = section.removeprefix("parts.") if section.startswith("parts.") else key
    on = not is_on(section, key)
    edit_toml(section, key, on)
    name = PARTS.get(job, {}).get(key, (label(key), ""))[0] if section.startswith("parts.") else label(job)
    return job_page(job, note=f"{'✅' if on else '⛔'} <b>{name}</b> is now {'on' if on else 'off'}.")


def ask_number(chat: str, section: str, key: str) -> Reply:
    name, desc, low = SETTINGS[(section, key)]
    value = (get_section(section) or {}).get(key)
    _waiting[chat] = (section, key)
    job = section.split(".")[0]
    return (
        f"🔢 <b>{name}: {value}</b>\n<i>{desc}</i>\n\nSend the new number ({low} or more), or /cancel.",
        [("« Back", f"job:{job}")],
    )


def set_number(section: str, key: str, text: str) -> Reply:
    """The number typed after ask_number."""
    name, _, low = SETTINGS[(section, key)]
    job = section.split(".")[0]
    try:
        value = int(text)
    except ValueError:
        return f"<b>{esc(text)}</b> isn't a whole number. <i>Nothing changed.</i>", [("« Back", f"job:{job}")]
    if value < low:
        return f"<b>{name}</b> must be {low} or more. <i>Nothing changed.</i>", [("« Back", f"job:{job}")]
    old = (get_section(section) or {}).get(key)
    if old == value:
        return f"<b>{name}</b> is already {value}.", [("« Back", f"job:{job}")]
    edit_toml(section, key, value)
    return job_page(job, note=f"✏️ <b>{name}: {old} → {value}</b>\n<i>This counts from the next run.</i>")


def edit_typed(args: list[str]) -> Reply:
    """/edit JOB [PART on|off | SETTING number | on|off], e.g. /edit farming queues 5, /edit dailies gems off."""
    names = {n.lower(): n for n in known_jobs()} | {"settings": "settings", "general": "settings"}
    job = names.get(args[0].lower())
    if not job:
        return f"There's no job called <b>{esc(args[0])}</b>. Send /edit to pick one from the list."
    if len(args) == 1:
        return job_page(job)
    words = [a.lower() for a in args[1:]]
    if job != "settings" and words in (["on"], ["off"]):
        if is_on("jobs", job) == (words[0] == "on"):
            return f"<b>{label(job)}</b> is already {words[0]}."
        return toggle("jobs", job)[0].split("\n\n")[0]
    if len(words) != 2:
        return EDIT_HELP
    key, value = words
    parts = {k.lower(): k for k in PARTS.get(job, {})}
    if key in parts:
        if value not in {"on", "off"}:
            return f"Use on or off for a part, e.g. <code>/edit {job} {parts[key]} off</code>"
        if is_on(f"parts.{job}", parts[key]) == (value == "on"):
            return f"<b>{PARTS[job][parts[key]][0]}</b> is already {value}."
        return toggle(f"parts.{job}", parts[key])[0].split("\n\n")[0]
    settings = {k.lower(): (sec, k) for sec, k in job_settings(job)}
    if key in settings:
        reply = set_number(*settings[key], value)
        return reply if isinstance(reply, str) else reply[0].split("\n\n")[0]
    has = [*PARTS.get(job, {}), *(k for _, k in job_settings(job))]
    hint = f"It has: <code>{', '.join(has)}</code>" if has else "<i>It has no parts or settings, only on / off.</i>"
    return f"<b>{label(job)}</b> has no part or setting called <b>{esc(args[1])}</b>.\n{hint}"


EDIT_HELP = (
    "✏️ <b>Edit</b>\nSend /edit on its own to pick with buttons, or type it:\n\n"
    "<code>/edit farming</code>: show a job\n"
    "<code>/edit voyage off</code>: turn a job on or off\n"
    "<code>/edit dailies gems off</code>: turn a part on or off\n"
    "<code>/edit farming queues 5</code>: change a setting"
)


# ------------------------------------------------------------------ /start: run a job now
_starting: set[str] = set()  # "job" / "job.part" started from here and not finished yet


def start_menu() -> Reply:
    buttons = [(f"▶️ {label(n)}", f"run:{n}") for n in sorted(known_jobs(), key=label)]
    return "▶️ <b>Start</b>\nWhich job do you want to run now?", buttons


def parts_menu(job: str) -> Reply:
    """A job with parts: the whole job, or one part."""
    buttons = [("▶️ Whole job", f"run:{job}:")]
    buttons += [(f"▶️ {name}", f"run:{job}:{key}") for key, (name, _) in PARTS[job].items()]
    text = f"▶️ <b>{label(job)}</b>\nRun the whole job, or just one part?"
    return text, [*buttons, ("« All jobs", "start")]


def run_now(job: str, part: str = "") -> str:
    """Start `run.py --job JOB [--part PART] --wait` in the background. The runner sends ✅ / 🔴 when it ends."""
    name = PARTS[job][part][0] if part else label(job)
    key = f"{job}.{part}" if part else job
    p = pause.get()
    if p and p["reason"] != HAND_PAUSE:
        return (
            f"🟡 <b>{name}</b> can't start: {REASONS.get(p['reason'], esc(p['reason']))}.\n<i>Send /resume first.</i>"
        )
    if key in _starting:
        return f"<b>{name}</b> is already starting."
    _starting.add(key)
    cmd = [sys.executable, str(config.BASE_DIR / "run.py"), "--job", job, "--wait", *(["--part", part] if part else [])]

    def go() -> None:
        try:
            r = subprocess.run(cmd, cwd=config.BASE_DIR, capture_output=True, text=True, timeout=3 * 3600, check=False)
            out = r.stdout + r.stderr
            if r.returncode and f".{job}: start" not in out:  # it never got to the job (no phone, paused, ...)
                errors = [line.split("ERROR", 1)[1].strip() for line in out.splitlines() if "ERROR" in line]
                why = esc(errors[-1]) if errors else f"run.py stopped (exit code {r.returncode})."
                send(f"🔴 <b>{name}</b> didn't start\n{why}")
        except subprocess.TimeoutExpired:
            send(f"🔴 <b>{name}</b>\n<i>It was still waiting after 3 h and was given up.</i>")
        finally:
            _starting.discard(key)

    threading.Thread(target=go, daemon=True).start()
    if runner_busy():
        return f"▶️ <b>{name}</b> starts when the running job finishes.\n<i>I'll tell you when it's done.</i>"
    return f"▶️ <b>{name}</b> is starting.\n<i>I'll tell you when it's done.</i>"


def start_typed(args: list[str]) -> Reply:
    """/start JOB [PART], e.g. /start farming, /start dailies gems."""
    job = {n.lower(): n for n in known_jobs()}.get(args[0].lower())
    if not job:
        return f"There's no job called <b>{esc(args[0])}</b>. Send /start to pick one from the list."
    if len(args) == 1:
        return run_now(job)
    parts = {k.lower(): k for k in PARTS.get(job, {})}
    if len(args) == 2 and args[1].lower() in parts:
        return run_now(job, parts[args[1].lower()])
    hint = f"Its parts: <code>{', '.join(PARTS[job])}</code>" if job in PARTS else "<i>It has no parts.</i>"
    return f"<b>{label(job)}</b> has no part called <b>{esc(' '.join(args[1:]))}</b>.\n{hint}"


def on_button(chat: str, data: str) -> Reply:
    """A tapped button: its callback data -> the next step (shown in place of the menu)."""
    kind, _, rest = data.partition(":")
    if kind != "num":
        _waiting.pop(chat, None)
    if kind == "edit":
        return edit_menu()
    if kind == "start":
        return start_menu()
    if kind == "run":
        job, _, part = rest.partition(":")
        if job in known_jobs() and ":" not in rest and job in PARTS:
            return parts_menu(job)
        if job in known_jobs() and (not part or part in PARTS.get(job, {})):
            return run_now(job, part)
    if kind == "job" and (rest == "settings" or rest in known_jobs()):
        return job_page(rest)
    section, _, key = rest.rpartition(":")
    if kind == "tog" and section in {"jobs"} | {f"parts.{j}" for j in PARTS}:
        return toggle(section, key)
    if kind == "num" and (section, key) in SETTINGS:
        return ask_number(chat, section, key)
    return "<i>That button is out of date. Send the command again.</i>"


# ------------------------------------------------------------------ commands
def handle(text: str, chat: str = "") -> Reply:
    cmd, *args = text.strip().split()
    cmd = cmd.split("@")[0].lower().lstrip("/")
    arg = args[0] if args else ""
    _waiting.pop(chat, None)  # any command ends a value prompt
    if cmd == "cancel":
        return "<i>Cancelled. Nothing changed.</i>"
    if cmd == "start":
        return start_typed(args) if args else start_menu()
    if cmd == "help":
        return "🤖 <b>What I can do</b>\n\n" + "\n".join(f"/{c}\n<i>{esc(d)}</i>" for c, d in COMMANDS)
    if cmd == "status":
        return status_text()
    if cmd == "next":
        return next_text()
    if cmd == "pause":
        duration = parse_duration(arg, two_part="hm") if arg else timedelta(minutes=config.DEFAULT_PAUSE_MINUTES)
        if not duration:
            return f"I can't read <b>{esc(arg)}</b> as a time. Try <code>2h</code>, <code>90m</code> or <code>1h30m</code>."
        until = pause.pause_for(duration, HAND_PAUSE)
        busy = "\n<i>The job that's running now finishes first.</i>" if runner_busy() else ""
        return f"🟡 <b>On hold</b> until {at_html(until)}{busy}"
    if cmd == "resume":
        return (
            "🟢 <b>The bot is back on.</b>\n<i>Waiting jobs start within a minute.</i>"
            if pause.resume()
            else "🟢 The bot is already on."
        )
    if cmd == "edit":
        return edit_typed(args) if args else edit_menu()
    return "<i>I don't know that command.</i> Send /help to see what I can do."


# ------------------------------------------------------------------ reminder
REMINDED_FILE = config.BASE_DIR / "reminded.json"  # what was reminded already: a restart mustn't send it again


def load_reminded() -> dict[str, str]:
    """{"job@start-minute": start ISO} of the reminders already sent."""
    try:
        return json.loads(REMINDED_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def remind() -> None:
    """5 min before a job starts: one message with it and every job starting within 5 min after it (they run in
    the same session, one after another), so you can /pause if you're playing. Each job once per start time, also
    the ones that follow in a running session."""
    now = utcnow()
    p = pause.get()
    reminded = {k: v for k, v in load_reminded().items() if datetime.fromisoformat(v) > now - timedelta(hours=1)}
    todo = []
    for at, name in upcoming():
        start = max(at, p["until"]) if p else at  # a pause holds the job until it ends
        key = f"{name}@{start:%Y-%m-%dT%H:%M}"
        if start - now >= timedelta(seconds=30) and key not in reminded:
            todo.append((start, name, key))
    if not todo or todo[0][0] - now > REMIND_BEFORE:  # the soonest isn't 5 min away yet
        return
    first = todo[0][0]
    group = [(start, name, key) for start, name, key in todo if start - first <= REMIND_BEFORE]
    reminded.update({key: start.isoformat() for start, _, key in group})
    REMINDED_FILE.write_text(json.dumps(reminded))  # before sending: a crash mustn't make it send twice
    lines = [
        f"• <b>{label(name)}</b>"
        + ("" if at - first < timedelta(minutes=1) else f" <i>(+{round((at - first).total_seconds() / 60)} min)</i>")
        for at, name, _ in group
    ]
    send(
        f"⏰ <b>Starting {left(first)}</b> · {at_html(first)}\n\n"
        + "\n".join(lines)
        + "\n\n<i>Playing? Send /pause 1h to hold the bot.</i>"
    )


# ------------------------------------------------------------------ main
def reply_to(make: Callable[[], Reply]) -> None:
    """Send what make() returns (text, or text with buttons). A bad command must not stop the bot."""
    try:
        reply = make()
    except Exception as e:
        log.exception("command failed")
        reply = f"⚠️ Something went wrong: {esc(str(e))}"
    text, buttons = (reply, None) if isinstance(reply, str) else reply
    send(text, buttons=buttons)


def tapped(cq: dict) -> None:
    """A button was tapped: the menu message turns into the next step."""
    chat = str(cq.get("message", {}).get("chat", {}).get("id", ""))
    try:
        call("answerCallbackQuery", callback_query_id=cq["id"])  # stops the button's loading spinner
    except (urllib.error.URLError, OSError):
        pass
    if chat != CHAT_ID:
        log.warning("ignored a button from chat %s", chat)
        return
    log.info("button: %s", cq.get("data"))
    try:
        reply = on_button(chat, cq.get("data", ""))
    except Exception as e:
        log.exception("button failed")
        reply = f"⚠️ Something went wrong: {esc(str(e))}"
    text, buttons = (reply, None) if isinstance(reply, str) else reply
    edit(chat, cq["message"]["message_id"], text, buttons)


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
            updates = call(
                "getUpdates", offset=offset, timeout=POLL_SECONDS, allowed_updates=["message", "callback_query"]
            )
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
            log.warning("poll failed: %s", e)
            time.sleep(10)
            continue
        for u in updates.get("result", []):
            offset = u["update_id"] + 1
            if "callback_query" in u:
                tapped(u["callback_query"])
                continue
            msg = u.get("message") or {}
            chat, text = str(msg.get("chat", {}).get("id", "")), msg.get("text", "")
            if chat == CHAT_ID and chat in _waiting and text and not text.startswith("/"):  # the value asked for
                section, key = _waiting.pop(chat)
                value = text.strip()
                reply_to(lambda s=section, k=key, v=value: set_number(s, k, v))
                continue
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
            reply_to(lambda text=text, chat=chat: handle(text, chat))
        if CHAT_ID:
            try:
                remind()
            except Exception:
                log.exception("reminder check failed")


if __name__ == "__main__":
    raise SystemExit(main())
