"""Kingshot job: arena. Daily at 23:55 UTC. Parts: pan_extra_intel_mission, then arena.
Test one part: run.py --job arena --part pan_extra_intel_mission

Starts on the city screen or world map (bottom menu visible, no pop-up) — game.py's on_open/before_job
open the game and close all pop-ups first; after_job backs out to where it started.
"""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING

import cv2
import numpy as np
import pytesseract

from core import vision
from core.schedule import At
from core.task import job, run_parts
from jobs.farming import to_world_map
from jobs.online_rewards import find_daily_row, open_daily_tab
from regions import (
    ARENA_CHALLENGE,
    ARENA_MY_RANK,
    ARENA_MY_ROW,
    COMPASS_BUTTON,
    DAILY_CHALLENGES,
    FREE_REFRESH,
    INTEL_HERO,
    INTEL_REFRESH,
    NAV_REGION,
)
from town import go_to_building

if TYPE_CHECKING:
    from logging import Logger

    from core.phone import Phone
    from core.vision import Image
    from game import Kingshot


@job(schedule=At("23:55", tz="UTC"))
def arena(app: Kingshot, phone: Phone, log: Logger):
    run_parts(app, phone, log, {"pan_extra_intel_mission": pan_extra_intel_mission, "arena": fight_arena})


def pan_extra_intel_mission(app: Kingshot, phone: Phone, log: Logger):
    """World map -> compass button (Q4, right) -> Intel Mission: tap the hero portrait (top left) when it's there,
    which brings new missions. Then close Intel Mission and go to the town view."""
    to_world_map(phone)  # taps World again if the first tap is ignored
    app.tap_on_main(phone, log, image="compass_button", region=COMPASS_BUTTON)
    phone.wait_for(text="Refreshes In", region=INTEL_REFRESH, timeout=20)  # the mission map takes a while to load
    log.info("intel mission open")
    if phone.exists(image="intel_hero", region=INTEL_HERO):
        phone.tap(image="intel_hero", region=INTEL_HERO)
        log.info("intel mission: tapped the hero")
        time.sleep(1.5)
    else:
        log.info("intel mission: no hero to tap")
    phone.back()
    phone.wait_for(text="Town", region=NAV_REGION, timeout=10)
    phone.tap(text="Town", region=NAV_REGION)
    phone.wait_for(text="World", region=NAV_REGION, timeout=15)  # the town is shown where it was left


def arena_in_side_panel(app: Kingshot, phone: Phone, log: Logger) -> vision.Match | None:
    """World map -> side panel -> Daily tab -> the "Arena" row ("Challenge attempts: 5/5"), found by reading as the
    list scrolls (done items drop off, so it moves). None if it's not in the list."""
    open_daily_tab(app, phone, log)
    row = find_daily_row(phone, "Arena")
    log.info("side panel: Arena row %s", f"at {row.center}" if row else "not found")
    return row


def fight_arena(app: Kingshot, phone: Phone, log: Logger):
    # 1. town view with a known position (relaunches the game if needed)
    view = app.town_from_launch(phone, log)

    # 2. find the Arena by the building names and tap it
    x, y = go_to_building(phone, log, "Arena", view=view)
    app.town_view = None
    phone.tap_xy(x, y)
    log.info("tapped the Arena at (%d, %d)", x, y)

    # 3. your standing: the row above Challenge reads "433  [W4R]name  18.8M  1,175"
    phone.wait_for(text="Arena of Glory", region=(0, 0.03, 0.7, 0.1), timeout=10)
    rank, points = my_standing(phone)
    log.info("arena: rank #%s, %s points", rank, points)

    # 4. Challenge (bottom centre)
    phone.tap(text="Challenge", region=ARENA_CHALLENGE, timeout=10)
    phone.wait_for(text="Challenge List", region=LIST_TITLE, timeout=10)
    log.info("challenge list open")
    # !! "+" next to "Daily challenges: N" probably buys attempts (gems): never tap it.

    # 5. attack until the daily attempts are used, a different player each time where possible (see pick_opponent):
    #    green (weaker than me) not yet attacked -> Free Refresh (only if it's free) -> red not yet attacked ->
    #    only then someone a second time. Each fight: Quick Deploy -> Fight -> pause -> Retreat (ends it at once, as a
    #    loss: the user's choice) -> tap anywhere to exit -> back to the Challenge List.
    #    !! Out of attempts the game offers more for gems: we stop at 0 and never tap "+" or anything with gems.
    attack_all(phone, log)

    # 6. leave the arena (Challenge List -> Arena -> town) so the next job can start straight away
    phone.back(2)
    if phone.exists(text="Backpack", region=NAV_REGION, timeout=6):
        log.info("back in town")


def attack_all(phone: Phone, log: Logger) -> None:
    """Fight until the daily attempts are used (see step 5 in arena())."""
    refreshes = 0
    attacked: dict[tuple[int | None, int], int] = {}  # player (power, row y) -> times attacked this run
    for _ in range(MAX_FIGHTS):
        open_challenge_list(phone)
        left = attempts_left(phone)
        log.info("daily challenges left: %s", left)
        if not left:
            log.info("no attempts left; done for today")
            return
        rows = opponents(phone)
        log.info(
            "opponents: %s",
            ", ".join(f"{'green' if g else 'red'} {p:,}" if p else f"{'green' if g else 'red'} ?" for _, g, p in rows),
        )
        fresh_green = pick_opponent(rows, attacked, green=True, fresh=True)
        if fresh_green is None and refreshes < MAX_REFRESHES and free_refresh(phone, log):
            refreshes += 1
            attacked.clear()  # a new list: new players
            continue
        pick = fresh_green or pick_opponent(rows, attacked, green=False, fresh=True) or pick_opponent(rows, attacked)
        if pick is None:
            log.info("no opponent found; done for now")
            return
        y, green, power = pick
        times = attacked.get((power, y), 0)
        log.info(
            "attacking %s %s%s",
            "green" if green else "red",
            f"{power:,}" if power else "?",
            f" (again: attacked {times}x already)" if times else "",
        )
        attacked[(power, y)] = times + 1
        fight(phone, log, y)
    log.info("stopped after %d fights (safety limit)", MAX_FIGHTS)


def pick_opponent(
    rows: list[tuple[int, bool, int | None]],
    attacked: dict[tuple[int | None, int], int],
    green: bool | None = None,
    fresh: bool = False,
) -> tuple[int, bool, int | None] | None:
    """The row to attack: the lowest power among the rows that match, or None.
    green=True/False: only green/red rows; fresh=True: only players not attacked yet this run.
    With neither: everyone, the least-attacked first, then green before red."""
    pick = [
        (attacked.get((p, y), 0), not g, p if p is not None else 10**12, y, g, p)
        for y, g, p in rows
        if (green is None or g == green) and not (fresh and (p, y) in attacked)
    ]  # unreadable power: last
    if not pick:
        return None
    *_, y, g, p = min(pick)
    return y, g, p


MAX_FIGHTS = 10  # safety limit per run (daily attempts are usually 4)
MAX_REFRESHES = 3  # per run, so a refresh can never loop
LIST_TITLE = (0.1, 0.2, 0.9, 0.27)  # "Challenge List" box title
FIGHT_BUTTON = (0.5, 0.9, 0.98, 0.99)  # Squad Settings: green "Fight" (bottom right)
QUICK_DEPLOY = (0.02, 0.9, 0.5, 0.99)  # Squad Settings: teal "Quick Deploy" (bottom left, left of Fight)
PAUSE_AREA = (0, 0.7, 0.4, 0.88)  # battle: pause button, bottom left (templates/battle_pause.png)
RETREAT_AREA = (0.15, 0.53, 0.5, 0.63)  # paused: "Retreat" (left) / "Continue" (right)
POWER_X = (285, 430)  # the power figure beside the fist icon: green = lower than mine, red = higher
SWORDS_X = (880, 990)  # the teal swords button at the right of each row


def attempts_left(phone: Phone) -> int:
    """N from "Daily challenges: N" (above Free Refresh)."""
    for m in vision.ocr_lines(phone.screen(DAILY_CHALLENGES), DAILY_CHALLENGES):
        n = re.search(r"challenges\W*(\d+)", m.text, re.IGNORECASE)
        if n:
            return int(n.group(1))
    raise RuntimeError("could not read 'Daily challenges: N'")


def opponents(phone: Phone) -> list[tuple[int, bool, int | None]]:
    return read_opponents(phone.screen((0, 0.28, 1, 0.74)))


def read_opponents(img: Image) -> list[tuple[int, bool, int | None]]:
    """[(y, green, power)] for the rows in the Challenge List, top to bottom. green = power lower than mine (the
    game's own colour). power: the real value (15.9M -> 15,900,000; 166,500 -> 166,500), or None if unreadable."""
    x1, x2, y1, y2 = POWER_X[0], POWER_X[1], 700, 1720
    hsv = cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    coloured = (hsv[:, :, 1] > 120) & (hsv[:, :, 2] > 80)
    rows, start = [], None
    for i, on in enumerate([*list(coloured.sum(axis=1) > 3), False]):  # bands of coloured digits = rows
        if on and start is None:
            start = i
        if not on and start is not None:
            if i - start > 15:
                hue = float(np.median(hsv[start:i, :, 0][coloured[start:i]]))
                y = y1 + (start + i) // 2
                green = 35 <= hue <= 85
                rows.append((y, green, power_value(img, y)))
            start = None
    return rows


def power_value(img: Image, y: int) -> int | None:
    """The coloured power figure beside the fist, as a real number. Two formats: "15.9M" (1M and up, always one
    decimal) and "166,500" (under 1M, full number). OCR loses the dot and commas, so: digits read + whether there's
    an M. A reading of 1-3 digits can only be the M format (full numbers have 4+ digits)."""
    part = img[y - 30 : y + 30, POWER_X[0] - 10 : POWER_X[1] + 10]
    hsv = cv2.cvtColor(part, cv2.COLOR_BGR2HSV)
    sat, val = hsv[:, :, 1], hsv[:, :, 2]
    reads = []
    for mask in (
        (sat > 100) & (val > 150),  # bright fill only, no dark outline: the most exact, so first
        sat > 120,
        sat > cv2.threshold(sat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0],
    ):
        big = cv2.resize(mask.astype(np.uint8) * 255, None, fx=4, fy=4, interpolation=cv2.INTER_NEAREST)
        big = cv2.copyMakeBorder(255 - big, 30, 30, 60, 30, cv2.BORDER_CONSTANT, value=255)
        for psm in (7, 8):
            reads.append(
                pytesseract.image_to_string(big, config=f"--psm {psm} -c tessedit_char_whitelist=0123456789.,M").strip()
            )
    digits = max((re.sub(r"\D", "", r) for r in reads), key=len)  # longest (first on a tie): OCR drops digits
    if not digits:
        return None
    if any("M" in r for r in reads) or len(digits) <= 3:
        return int(digits) * 100_000  # 159 -> 15.9M
    return int(digits)


def open_challenge_list(phone: Phone) -> None:
    """Be on the Challenge List: after a fight we may land on the Arena screen instead."""
    if phone.exists(text="Challenge List", region=LIST_TITLE, timeout=2):
        return
    phone.tap(text="Challenge", region=ARENA_CHALLENGE, timeout=10)
    phone.wait_for(text="Challenge List", region=LIST_TITLE, timeout=10)


def fight(phone: Phone, log: Logger, y: int) -> None:
    """Swords -> Squad Settings -> Quick Deploy -> Fight -> pause -> Retreat -> result -> tap anywhere to exit."""
    tap_swords(phone, y)
    start_battle(phone, log)
    pause_and_retreat(phone)
    result = phone.wait_for(text="Tap anywhere", region=(0.15, 0.93, 0.85, 0.99), timeout=15)
    outcome = phone.find(
        text=re.compile(r"Failed|Victory|Win", re.IGNORECASE), region=(0.1, 0.24, 0.9, 0.32), reuse=True
    )
    log.info("fight over: %s", outcome.text if outcome else "result shown")
    phone.tap_xy(*result.center)  # "Tap anywhere to exit"
    phone.wait_gone(text="Tap anywhere", region=(0.15, 0.93, 0.85, 0.99), timeout=10)


def start_battle(phone: Phone, log: Logger) -> None:
    """Squad Settings: Quick Deploy (bottom left: the strongest squad) first, then green Fight (bottom right) -> the
    battle (its pause button shows). A tap while the screen is still settling in is ignored: then Fight is still
    there, tap it again."""
    phone.tap(text="Quick Deploy", region=QUICK_DEPLOY, timeout=15)
    log.info("quick deploy")
    time.sleep(1)  # the squad is placed
    phone.tap(text="Fight", region=FIGHT_BUTTON, timeout=10)
    for _ in range(3):
        if phone.exists(image="battle_pause", region=PAUSE_AREA, timeout=8):
            return
        if not phone.exists(text="Fight", region=FIGHT_BUTTON, timeout=1):
            return  # not on Squad Settings any more: pause_and_retreat waits for the battle
        log.info("Fight tap ignored; tapping it again")
        phone.tap(text="Fight", region=FIGHT_BUTTON, timeout=3)


def pause_and_retreat(phone: Phone) -> None:
    """Battle: pause (bottom left), then Retreat. A pause tap right as the fight starts is ignored, so tap pause
    again until the Retreat / Continue menu shows."""
    phone.wait_for(image="battle_pause", region=PAUSE_AREA, timeout=20)
    for _ in range(8):
        phone.tap(image="battle_pause", region=PAUSE_AREA, timeout=5, pause=0.2)
        if phone.exists(text="Retreat", region=RETREAT_AREA, timeout=1.5):
            phone.tap(text="Retreat", region=RETREAT_AREA, timeout=3)
            return
    raise RuntimeError("the battle didn't pause (no Retreat / Continue menu)")


def tap_swords(phone: Phone, y: int) -> None:
    """Tap the swords button of the row at y, after checking it really is the teal button."""
    box = (SWORDS_X[0], y - 45, SWORDS_X[1], y + 45)
    hue = vision.median_hue(phone.screen((0, 0.3, 1, 0.72)), box)
    if not 75 <= hue <= 105:
        raise RuntimeError(f"swords button at y={y} isn't teal (hue {hue:.0f}); not tapping")
    phone.tap_xy((SWORDS_X[0] + SWORDS_X[1]) // 2, y)


def free_refresh(phone: Phone, log: Logger) -> bool:
    """Tap Free Refresh only if it says "Free" and is green. Returns True if refreshed."""
    m = phone.find(text="Free", region=FREE_REFRESH)
    if not m:
        log.info("refresh button doesn't say Free (probably costs gems): not tapping")
        return False
    img = phone.last_screen
    box = (m.x - 60, m.y - 20, m.x + m.w + 220, m.y + m.h + 20)
    if not 35 <= vision.median_hue(img, box) <= 85:
        log.info("refresh button isn't green: not tapping")
        return False
    phone.tap_xy(*m.center, pause=1.5)
    log.info("used Free Refresh")
    return True


def my_standing(phone: Phone) -> tuple[int | None, int]:
    return read_standing(phone.screen(ARENA_MY_ROW))


def read_standing(img: Image) -> tuple[int | None, int]:
    """(rank, points) from your own row: the rank is the number at the far left (None when it says "Unranked"),
    the points the right-most number. Name and power in between are ignored.
    "Unranked" (the weekly reset) counts as 0 points: the white points on its tan row don't OCR."""
    if vision.find_text(img, "Unranked", ARENA_MY_RANK):
        return None, 0
    nums = []
    for m in vision.ocr_lines(img, ARENA_MY_ROW):
        for word in m.text.split():
            if re.fullmatch(r"\d[\d,]*", word):
                nums.append((m.center[0], int(word.replace(",", ""))))
    nums.sort()
    if not nums:
        raise RuntimeError("could not read the arena points")
    rank = nums[0][1] if nums[0][0] < img.shape[1] * 0.2 else None  # left edge only ("Unranked" = None)
    return rank, nums[-1][1]
