"""Kingshot job: Fountain of Life (Water Essence). It takes 12 h to fill, so it runs every 12 h.

World map -> side panel -> Daily tab -> "Fountain of Life" row's button (green tick when full) -> My Island, centred
on the fountain -> pinch to zoom out, so both water droplet bubbles are on screen (one over the fountain, one by the
well) -> tap each droplet -> My Island's back arrow -> world map. (Built 2026-12-22.)
"""

from __future__ import annotations

import time
from datetime import timedelta
from typing import TYPE_CHECKING

from core.task import job
from jobs.online_rewards import ROW_BUTTON_X, close_panel, find_daily_row, open_daily_tab
from regions import NAV_REGION

if TYPE_CHECKING:
    from logging import Logger

    from core.phone import Phone
    from game import Kingshot

FILL_TIME = timedelta(hours=12)
ISLAND_TITLE = (0.1, 0.05, 0.5, 0.1)  # "My Island" (top left, next to the back arrow)
ISLAND_BACK = (70, 158)  # My Island: the back arrow (top left) -> world map
ISLAND_MAP = (0, 0.08, 1, 0.9)  # My Island: where droplet bubbles can be (below the title, above the bottom menu)
MAX_DROPLETS = 6  # stops the tap loop if a droplet somehow stays (2 seen 12-22)


@job()
def fountain(app: Kingshot, phone: Phone, log: Logger):
    open_daily_tab(app, phone, log)
    row = find_daily_row(phone, "Fountain of Life")
    if not row:
        log.info("fountain: no Fountain of Life row in the Daily tab")
        close_panel(phone)
        return FILL_TIME
    phone.tap_xy(ROW_BUTTON_X, row.center[1] + 23)  # the row's button -> My Island
    phone.wait_for(text="My Island", region=ISLAND_TITLE, timeout=20)
    time.sleep(2)  # the camera glides to the fountain

    phone.pinch(
        (330, 750), (500, 1050), (750, 1650), (580, 1350), steps=200
    )  # zoom out; a fast pinch (20 steps) is ignored
    time.sleep(1.5)
    collected = 0
    for _ in range(MAX_DROPLETS):
        phone.forget_screen()
        m = phone.find(image="fountain_droplet", region=ISLAND_MAP)
        if not m:
            break
        phone.tap_xy(*m.center)
        collected += 1
        time.sleep(2)
    log.info("fountain: collected %d droplet(s)", collected)

    phone.tap_xy(*ISLAND_BACK)  # -> world map
    phone.wait_for(text="Town", region=NAV_REGION, timeout=20)
    return FILL_TIME
