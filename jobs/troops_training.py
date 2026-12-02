"""Kingshot job: troops training. Runs again when the slowest of the three trainings is done.

World map -> side panel -> Town tab (preselected) -> Troops Training: Infantry's green arrow -> the town, centred
on the Barracks with its menu open -> "Train" (always at the same spot) -> training page. Its bottom
tabs switch between Barracks / Stable / Range; on each: its quantity (jobs.toml [troops_training.quantity]) -> Train. A tab that is still
training shows "Speedups" instead of Train and is left alone. Quantity 0: that building is skipped (its timer too).
!! Never Finish (gems) or Speedups.
"""

from __future__ import annotations

import re
import time
from datetime import timedelta
from typing import TYPE_CHECKING

import cv2
import numpy as np
import pytesseract

from core import switches, vision
from core.task import job
from core.timeparse import parse_duration
from jobs.online_rewards import ROW_BUTTON_X, open_side_panel
from regions import (
    BARRACKS_NAME,
    SIDE_PANEL,
    SIDE_PANEL_TOWN_TAB,
    TRAIN_BUTTON,
    TRAIN_QTY,
    TRAIN_QTY_FIELD,
    TRAIN_TABS,
    TRAIN_TIMER,
    TRAIN_TITLE,
    TRAIN_XI,
)

if TYPE_CHECKING:
    from logging import Logger

    from core.phone import Phone
    from game import Kingshot

NO_TIMER_WAIT = timedelta(hours=1)  # no countdown read at all: look again this soon
TROOP_KIND = {"Barracks": "Infantry", "Stable": "Cavalry", "Range": "Archers"}
SIDE_ROW = {"Barracks": "Infantry", "Stable": "Cavalry", "Range": "Archer"}  # the side panel's Troops Training rows
# training page title: "Apex Infantry", "Truegold Archers", ... (the helmet over the "d" can hide it: "Truegol")
TROOP_TITLE = re.compile(r"Apex|Truegol")
TROOPS_QUANTITY = {  # defaults; jobs.toml [troops_training.quantity] overrides them
    "Barracks": 950,
    "Stable": 950,
    "Range": 820,
}
QTY_BOX = (810, 1892)  # the quantity box
MENU_LABELS = (0.0, 0.5, 1.0, 0.66)  # the Barracks menu's labels (Details, Train, ...; number and places vary)
MENU_ICON_ABOVE = 90  # px from a menu label up to its round button
BARRACKS_XY = (527, 1053)  # the Barracks itself, centred the same way


@job(priority=90)  # when the slowest of the three trainings is done (the job returns it)
def troops_training(app: Kingshot, phone: Phone, log: Logger):
    open_training(app, phone, log)
    log.info("training page open")

    waits = []
    for tab, xy in TRAIN_TABS.items():
        quantity = quantity_for(tab)
        if quantity <= 0:  # jobs.toml quantity 0: skip this building (its timer doesn't book the next run)
            log.info("%s: skipped (quantity 0)", tab)
            continue
        phone.tap_xy(*xy)
        phone.wait_for(text=TROOP_TITLE, region=TRAIN_TITLE, timeout=10)
        time.sleep(1.5)  # the page settles (it can show "Train" for a moment)
        phone.forget_screen()
        if phone.exists(text="Training", region=TRAIN_TIMER):
            log.info("%s: still training", tab)
        elif phone.exists(text="Train", region=TRAIN_BUTTON):
            tier = pick_xi(phone)  # the top tier when it's unlocked (in colour), else the page's own choice
            title = phone.read_text(TRAIN_TITLE)  # over the 3D troop: only its tier word reads reliably
            troop = f"{'Truegold' if 'Truegol' in title else 'Apex'} {TROOP_KIND[tab]}"
            set_quantity(phone, quantity)
            phone.tap(text="Train", region=TRAIN_BUTTON, timeout=5)
            time.sleep(1.5)
            log.info("%s: training %d %s%s", tab, quantity, troop, " (XI)" if tier else "")
        else:
            raise RuntimeError(f"{tab}: neither Training nor a Train button; not touching it")
        wait = training_left(phone)
        if wait:
            waits.append(wait)
    phone.back()  # training page -> town
    if not waits:
        log.info("no training countdown read; looking again in %s", NO_TIMER_WAIT)
        return NO_TIMER_WAIT
    log.info("training left: %s; the slowest is done in %s", ", ".join(str(w) for w in waits), max(waits))
    return max(waits) + timedelta(minutes=1)


def training_left(phone: Phone, tries: int = 6) -> timedelta | None:
    """This building's training countdown ("Training  10:36:26"), once two readings agree (within 5 s)."""
    last = None
    for _ in range(tries):
        phone.forget_screen()
        now = parse_duration(phone.read_text(TRAIN_TIMER))
        if now and last and abs((now - last).total_seconds()) <= 5:
            return now
        last = now
        time.sleep(0.7)
    return None


def pick_xi(phone: Phone) -> bool:
    """Select tier XI when it isn't greyed out (locked: a grey stone portrait, ~10-20 % coloured; unlocked ~66 %).
    True if XI is selected now."""
    img = phone.screen()
    if vision.coloured_share(img, TRAIN_XI) < 0.4:
        return False
    x1, y1, x2, y2 = TRAIN_XI
    phone.tap_xy((x1 + x2) // 2, (y1 + y2) // 2)
    phone.wait_for(text="Truegol", region=TRAIN_TITLE, timeout=5)  # the page now shows the XI troop
    time.sleep(1)
    phone.forget_screen()
    return True


def quantity_for(tab: str) -> int:
    """Troops per training for this building: jobs.toml [troops_training.quantity], else TROOPS_QUANTITY."""
    value = switches.settings("troops_training", "quantity").get(tab, TROOPS_QUANTITY[tab])
    try:
        return int(value)
    except (TypeError, ValueError):
        return TROOPS_QUANTITY[tab]


def centre_on(app: Kingshot, phone: Phone, log: Logger, building: str = "Barracks") -> None:
    """World map -> side panel -> Town tab -> Troops Training: the building's row (Infantry / Cavalry / Archers),
    its green arrow -> the town, centred on that building (wherever the town's buildings are); idle: its menu open."""
    open_side_panel(app, phone, log)
    if not phone.exists(text="Troops Training", region=SIDE_PANEL, timeout=2):  # the Town tab is preselected
        phone.tap_xy(*SIDE_PANEL_TOWN_TAB)
        phone.wait_for(text="Troops Training", region=SIDE_PANEL, timeout=5)
    m = phone.wait_for(text=SIDE_ROW[building], region=SIDE_PANEL, timeout=5)
    phone.tap_xy(ROW_BUTTON_X, m.center[1] + 20)  # the row's green arrow (right end)
    app.town_view = None  # the town is now centred on the building


def open_training(app: Kingshot, phone: Phone, log: Logger) -> None:
    """centre_on the Barracks -> Barracks menu -> Train -> training page."""
    centre_on(app, phone, log)
    # idle: its menu is open (name shown); troops ready: a bubble over it instead, no name or menu: tap the building
    # (the first tap only collects them, the next opens its menu)
    for _ in range(3):
        if phone.exists(text="Barracks", region=BARRACKS_NAME, timeout=5):
            break
        phone.tap_xy(*BARRACKS_XY)
    else:
        phone.wait_for(text="Barracks", region=BARRACKS_NAME, timeout=5)
    time.sleep(1)  # the menu pops up after the name
    phone.tap_xy(*menu_train(phone))
    phone.wait_for(text=TROOP_TITLE, region=TRAIN_TITLE, timeout=10)


def menu_train(phone: Phone) -> tuple[int, int]:
    """Where to tap the Barracks menu's Train. Its buttons sit on an arc and move with their number (Details,
    Upgrade, Train; at max level no Upgrade: Details, Train; upgrading: Details, Finish, Speedups, Train); Details
    is first, Train last at the same height. OCR reads "Details"; "Train" (a pointing hand and a glow on it) only
    from its white letters: the whole row right of Details is read that way and Train tapped where it is."""
    details = phone.wait_for(text="Details", region=MENU_LABELS, timeout=5)
    x0, y = details.center
    img = phone.last_screen
    x1 = x0 + 90  # past "Details"
    hsv = cv2.cvtColor(img[y - 24 : y + 24, x1:], cv2.COLOR_BGR2HSV)
    mask = ((hsv[:, :, 1] < 60) & (hsv[:, :, 2] > 200)).astype(np.uint8) * 255  # white letters only
    big = cv2.resize(255 - mask, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
    data = pytesseract.image_to_data(big, config="--psm 11", output_type=pytesseract.Output.DICT)
    for word, left, width in zip(data["text"], data["left"], data["width"], strict=True):
        if "rain" in word:
            return x1 + (left + width // 2) // 3, y - MENU_ICON_ABOVE
    raise RuntimeError(f"Barracks menu: no Train right of Details at {details.center}")


def set_quantity(phone: Phone, quantity: int) -> None:
    phone.tap_xy(*QTY_BOX)
    phone.wait_for(text="OK", region=TRAIN_QTY_FIELD, timeout=3)  # !! else OK's spot is the Speedups button
    phone.key("KEYCODE_MOVE_END")
    for _ in range(6):
        phone.key("KEYCODE_DEL")
    phone.type_text(str(quantity))
    phone.tap(text="OK", region=TRAIN_QTY_FIELD, timeout=3)
    time.sleep(1)
    phone.forget_screen()
    read = phone.read_text(TRAIN_QTY).replace(",", "")
    if str(quantity) not in read:
        raise RuntimeError(f"quantity reads {read!r}, not {quantity}; not training")
