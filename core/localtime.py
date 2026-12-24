"""Local time = the phone's time zone (it travels with you), shown next to UTC (the game's clock and reset).

Read from the phone (`getprop persist.sys.timezone`) at most every REFRESH, kept in phone_tz.txt so a missing or
asleep phone still has a zone. Nothing read yet: the PC's own zone.
"""

import subprocess
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import config

CACHE = config.BASE_DIR / "phone_tz.txt"
REFRESH = 600  # s between reads from the phone


def _read_phone() -> str | None:
    cmd = ["adb"] + (["-s", config.DEVICE_SERIAL] if config.DEVICE_SERIAL else [])
    try:
        r = subprocess.run(
            [*cmd, "shell", "getprop", "persist.sys.timezone"], capture_output=True, timeout=5, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    name = r.stdout.decode(errors="replace").strip()
    return name if r.returncode == 0 and "/" in name else None


def local_tz():
    """The phone's zone (re-read every REFRESH s), else the last one read, else the PC's."""
    try:
        fresh = time.time() - CACHE.stat().st_mtime < REFRESH
        name = CACHE.read_text().strip()
    except OSError:
        fresh, name = False, ""
    if not fresh:
        read = _read_phone()
        if read:
            name = read
            CACHE.write_text(name)
        elif name:
            CACHE.touch()  # phone away: keep the last zone, try again after REFRESH
    try:
        return ZoneInfo(name) if name else datetime.now().astimezone().tzinfo
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now().astimezone().tzinfo


def when(dt: datetime) -> str:
    """For messages: "22:36 (14:36 UTC)", with "tomorrow" or the date in front when it isn't today (local)."""
    local = dt.astimezone(local_tz())
    days = (local.date() - datetime.now(local.tzinfo).date()).days
    day = "" if days == 0 else "tomorrow " if days == 1 else f"{local:%b} {local.day}, "
    return f"{day}{local:%H:%M} ({dt.astimezone(UTC):%H:%M} UTC)"


def job_name(name: str) -> str:
    """The job's plain name: pet_adventure -> Ally Treasure (core/labels.py)."""
    from core.labels import label

    return label(name)
