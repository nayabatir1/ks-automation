"""Kingshot job: pet hunts. Runs when the longest hunt is done, until the day's attempts are used; then at the reset.

World map -> paw button -> Pet Skill -> Beast Cage -> Adventure -> green "Claim All" (finished hunts) -> tap away the
rewards -> teal "Hunt All" (a pet to every free chest, one attempt each, even while other pets are still out) ->
read "Remaining attempts today: N" and the chest timers (3 h per hunt) -> Back twice to the world map.
Next run: when the longest timer ends (+ a minute), so every pet is back to claim and send again. No timers and no
attempts left: the daily reset (00:00 UTC), when the attempts are full again. (Built 2026-12-24.)
Ally Treasure (pet_adventure's parts, twice a day) also here when its box has a red dot: a claimed hunt can bring a
chest to share (My Shares), or chests to claim (Alliance Shares). Each only if that part is on in jobs.toml.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import config
from core import switches, vision
from core.schedule import utcnow
from core.task import job
from core.timeparse import parse_duration
from jobs.farming import to_world_map, white_text
from jobs.pet_adventure import GREEN, TEAL, ally_treasure, ally_treasure_dot, claim, my_shares, press
from regions import NAV_REGION, PET_BUTTON, PET_TITLE

if TYPE_CHECKING:
    from logging import Logger

    from core.phone import Phone
    from game import Kingshot

PAW_REGION = (0.8, 0.7, 1, 0.86)  # world map: the paw button (right side, above the mail) -> Pet Skill
BEAST_CAGE = (0.7, 0.85, 1, 0.93)  # Pet Skill: "Beast Cage" (bottom right, under the window)
ADVENTURE = (0.7, 0.92, 1, 1)  # Beast Cage: the "Adventure" button (bottom right)
ATTEMPTS = (0, 0.11, 1, 0.16)  # "Remaining attempts today: N" (under the title)
CHEST_MAP = (0, 0.2, 1, 0.88)  # the chests and their timer pills (they move; a low one's timer is at ~0.82)
TIMER = re.compile(r"\d:\d\d")
DONE_MARGIN = timedelta(minutes=1)  # after the longest timer, so the hunt is surely claimable
RESET = (0, 2)  # daily reset 00:00 UTC (+2 min): the attempts are full again


@job(priority=114)  # after pet_adventure (113) when both are due
def pet_hunt(app: Kingshot, phone: Phone, log: Logger) -> datetime | timedelta:
    open_pet_adventure(phone, log)
    if claim(phone, log, "Claim All", PET_BUTTON, GREEN):
        log.info("hunt rewards claimed")
    if press(phone, "Hunt All", PET_BUTTON, TEAL, timeout=4):  # it shows a moment after the claim
        time.sleep(2.5)
        log.info("hunt all: pets sent out")
    if ally_treasure_dot(phone):  # a chest to share (a claimed hunt brings one) or to claim
        log.info("ally treasure has a red dot")
        if switches.part_on("pet_adventure", "my_shares"):
            my_shares(app, phone, log)
        if switches.part_on("pet_adventure", "ally_treasure"):
            ally_treasure(app, phone, log)
    phone.forget_screen()
    img = phone.screen()
    attempts = read_attempts(img)
    timers = read_timers(img)
    close_pet_adventure(phone)

    log.info(
        "attempts left: %s; hunts out: %s",
        "?" if attempts is None else attempts,
        ", ".join(str(t) for t in timers) or "none",
    )
    if timers:  # come back when the last pet is home: claim, and send again while attempts are left
        return max(timers) + DONE_MARGIN
    if attempts == 0:
        log.info("no attempts left: back at the reset")
        return next_reset()
    log.info("no hunt out and attempts left (or unread): trying again in %d min", config.RETRY_MINUTES)
    return timedelta(minutes=config.RETRY_MINUTES)


def open_pet_adventure(phone: Phone, log: Logger) -> None:
    """World map -> paw button (right side) -> Pet Skill -> Beast Cage -> Adventure -> Pet Adventure. Not the side
    panel's Daily row: that one is hidden while every pet is out ("Hide after mission completion")."""
    to_world_map(phone)
    phone.tap(image="pet_paw", region=PAW_REGION, timeout=15)  # waits out a passing hint (e.g. Balanced Mode)
    phone.tap(text="Beast Cage", region=BEAST_CAGE, timeout=10)
    phone.tap(text="Adventure", region=ADVENTURE, timeout=20)  # the cage scene loads first
    phone.wait_for(text="Pet Adventure", region=PET_TITLE, timeout=10)
    time.sleep(1.5)
    log.info("pet adventure open")


def close_pet_adventure(phone: Phone) -> None:
    """Back twice: Pet Adventure -> Beast Cage -> world map."""
    phone.back()
    phone.wait_for(text="Adventure", region=ADVENTURE, timeout=10)
    phone.back()
    phone.wait_for(text="Town", region=NAV_REGION, timeout=10)


def read_attempts(img) -> int | None:
    """ "Remaining attempts today: N". OCR reads a 0 as the letter O now and then."""
    text = " ".join(line.text for line in vision.ocr_lines(img, ATTEMPTS))
    m = re.search(r"attempts\D*?:?\s*([\dOo]+)\b", text, re.IGNORECASE)
    return int(m.group(1).replace("O", "0").replace("o", "0")) if m else None


def read_timers(img) -> list[timedelta]:
    """Each chest's timer pill (white digits on the moving map): found with OCR, then read again as white text
    (plain OCR drops digits on the busy background)."""
    out = []
    for w in vision.ocr_words(img, CHEST_MAP, passes=("light",)):
        if not TIMER.search(w.text):
            continue
        x, y = w.center
        t = parse_duration(
            white_text(img, (max(0, x - 120), y - 28, min(img.shape[1], x + 120), y + 28), "0123456789:")
        )
        if t:
            out.append(t)
    return out


def next_reset() -> datetime:
    now = utcnow()
    reset = datetime(now.year, now.month, now.day, *RESET, tzinfo=UTC)
    return reset if reset > now else reset + timedelta(days=1)
