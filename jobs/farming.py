"""Kingshot job: farming. Every 7.5 h.

World map -> magnifying glass (bottom left) -> search panel; for Bread, Wood, Stone and Iron: pick it in the row,
the highest level (the "+" by the slider is grey; held until it is) and the "Only search for full Resources"
tick -> Search -> Gather -> heroes off -> Deploy. jobs.toml [farming] queues = how many marches farming sends.
A round: one march per resource (its gathering hero kept), then, once those gather, the next round is booked from
their timers (the slowest + the way back), then the rest go out to random resources without heroes. At the booked
time every unsecured gathering march is recalled and it starts again. On the formation page card 1 is that
resource's gathering hero when it's free (templates/gather_hero_<resource>.png): it stays, heroes 2 and 3 go;
any other hero there (its gathering hero is out): all heroes go. Auto-Join's Queue Limit = the other marches.
"Other Troops are marching toward the same target" -> Cancel, search again. Troops aren't waited for.
Starts on the city screen or world map; after_job backs out to where it started.
"""

from __future__ import annotations

import json
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import cv2
import numpy as np
import pytesseract

import config
from core import switches, vision
from core.phone import ElementNotFound
from core.schedule import utcnow
from core.task import job, run_parts
from core.timeparse import parse_duration
from core.vision import load_template
from jobs.online_rewards import close_panel
from regions import (
    AUTO_JOIN_CLOSE_X,
    AUTO_JOIN_ENABLE,
    AUTO_JOIN_FLAG,
    AUTO_JOIN_HANDLE,
    AUTO_JOIN_LIMIT_ROW,
    AUTO_JOIN_LIMIT_TITLE,
    AUTO_JOIN_MINUS_X,
    AUTO_JOIN_PLUS_X,
    AUTO_JOIN_STOP,
    AUTO_JOIN_TICK_UP,
    AUTO_JOIN_TICK_X,
    AUTO_JOIN_TITLE,
    AUTO_JOIN_TRACK_X,
    AUTO_JOIN_TYPES,
    DEPLOY_BUTTON,
    HERO_FACE,
    HERO_MINUS,
    LEFT_MID,
    MARCH_BADGE,
    MARCH_QUEUE,
    MARCH_RECALL_X,
    MARCH_ROW_STEP,
    MARCH_ROW_Y,
    MARCHING_TITLE,
    NAV_REGION,
    QUEUE_ROW_STEP,
    QUEUE_ROW_Y,
    RECALL_CONFIRM,
    SAME_TARGET_CANCEL,
    SCREEN_TITLE,
    SEARCH_BUTTON,
    SEARCH_GO,
    SEARCH_LEVEL_LABEL,
    SEARCH_LEVEL_PLUS,
    SEARCH_ROW,
    SEARCH_TICK,
    SIDE_PANEL,
    SIDE_PANEL_WILDERNESS_TAB,
    TILE_GATHER,
)

if TYPE_CHECKING:
    from logging import Logger

    from core.phone import Phone
    from core.vision import Image
    from game import Kingshot

RESOURCES = ("Bread", "Wood", "Stone", "Iron")
TILE_KEYS = ("Mill", "Lumber", "Quarry", "ron Mine")  # in their tiles' names (Idle Mill / Lumberyard / ...)
MARCHES = 6  # march slots ("Marching N/6") when jobs.toml [farming] marches is missing or wrong
QUEUES = 4  # marches farming sends when jobs.toml [farming] queues is missing or wrong
GATHER_HERO_MATCH = 0.8  # card 1 vs templates/gather_hero_<resource>.png: own hero 1.0, other heroes <= 0.43
EVERY = timedelta(hours=7, minutes=30)  # fallback round time when the gathering timers don't read
HOME_MARGIN = timedelta(seconds=15)  # marches out: come back this long after the slowest timer runs out
FARMING_FILE = config.LOG_DIR / "farming.json"  # next_refresh: the next regular run; march: last march time (s);
# queue_limit_set: the Auto-Join Queue Limit was set this round; booked: next_refresh comes from this round's hero
# marches (the marches without heroes go out after that)


@dataclass
class March:
    """A row of the world map's Marching list: status "Gathering" / "Returning" / "Rallying" / coordinates (on its
    way), kind = the resource on its icon (None: not a resource march), secured = white badge on the icon."""

    status: str
    kind: str | None
    secured: bool
    y: int
    timer: timedelta | None  # the countdown under the status: time left gathering / coming home / to the tile


SEARCH_PANEL_GO = (0.2, 0.9, 0.8, 0.99)  # the search panel's "Search" button (the panel is open)
DEPLOY_TAP = (822, 2240)


@job(timeout=1800)  # every 7.5 h (the job returns it); waiting for marches to come home can take many minutes
def farming(app: Kingshot, phone: Phone, log: Logger):
    """Every run, first: jobs.toml [farming] secured = 0 -> recall_secured recalls the secured gathering marches
    (alliance "Great ..." buildings). The regular run (when the slowest hero march of the last round is due home):
    set_queue_limit, recall every unsecured gathering march, wait for the marches out (coming home, rallies) to free their slots, send the hero
    marches. A follow-up run (marches arrived, or one failed) goes on with the round without recalling (see
    gather_all); it sets the queue limit only if that didn't work this round."""
    refresh = refresh_due()
    next_run = [EVERY]

    def queue_part(app: Kingshot, phone: Phone, log: Logger) -> None:
        if not (refresh or app.parts or not load_farming().get("queue_limit_set")):
            log.info("auto-join: Queue Limit already set this round")
            check_auto_join(app, phone, log)  # a rally type can run out between rounds
            return
        save_farming(queue_limit_set=False)  # stays False if this fails: the next run sets it again
        set_queue_limit(app, phone, log)
        save_farming(queue_limit_set=True)

    def secured_part(app: Kingshot, phone: Phone, log: Logger) -> None:
        if secured_marches():
            log.info("secured gathering: %d march(es) kept, nothing recalled", secured_marches())
            return
        to_world_map(phone)
        if not recall_gathering(phone, log, secured=True):
            log.info("secured gathering: none out")

    def gather_part(app: Kingshot, phone: Phone, log: Logger) -> None:
        next_run[0] = gather_all(app, phone, log, recall=refresh)

    run_parts(app, phone, log, {"set_queue_limit": queue_part, "recall_secured": secured_part, "gather": gather_part})
    return next_run[0]


def refresh_due() -> bool:
    """A regular run: the time booked for it (FARMING_FILE "next_refresh", minus 2 min) has come, or none is booked."""
    data = load_farming()
    try:
        if "next_refresh" in data:
            return utcnow() >= datetime.fromisoformat(data["next_refresh"]) - timedelta(minutes=2)
        if "refreshed" in data:  # the older file: the last full send + EVERY
            return utcnow() - datetime.fromisoformat(data["refreshed"]) >= EVERY - timedelta(minutes=30)
    except ValueError:
        pass
    return True


def load_farming() -> dict:
    try:
        return json.loads(FARMING_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save_farming(**values: object) -> None:
    FARMING_FILE.write_text(json.dumps({**load_farming(), **values}))


def open_search_panel(app: Kingshot, phone: Phone, log: Logger) -> None:
    """World map -> magnifying glass (bottom left) -> search panel. Skipped if it's already open."""
    if phone.exists(text="Search", region=SEARCH_PANEL_GO, timeout=1):
        return
    to_world_map(phone)
    app.tap_on_main(
        phone, log, image="search_button", region=SEARCH_BUTTON, then={"text": "Search", "region": SEARCH_PANEL_GO}
    )
    phone.wait_for(text="Search", region=SEARCH_PANEL_GO, timeout=10)
    log.info("search panel open")


def total_marches() -> int:
    """The account's march slots: jobs.toml [farming] marches, else MARCHES."""
    try:
        return max(1, int(switches.setting("farming", "marches", MARCHES)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return MARCHES


def farming_queues() -> int:
    """How many marches farming sends: jobs.toml [farming] queues (0..all marches), else QUEUES."""
    try:
        queues = int(switches.setting("farming", "queues", QUEUES))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        queues = QUEUES
    return max(0, min(total_marches(), queues))


def secured_marches() -> int:
    """Marches kept for secured gathering (alliance territory, sent by hand): jobs.toml [farming] secured, else 0."""
    try:
        secured = int(switches.setting("farming", "secured", 0))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        secured = 0
    return max(0, min(total_marches(), secured))


def auto_join_limit() -> int:
    """Auto-Join's Queue Limit: the marches neither farming nor secured gathering uses (at least 0)."""
    return max(0, total_marches() - farming_queues() - secured_marches())


def set_queue_limit(app: Kingshot, phone: Phone, log: Logger) -> None:
    """Search panel -> Terror -> Auto Join (flag, bottom right): Stop it if it runs (orange Stop), set the Queue Limit
    to auto_join_limit() with "-" / "+" (the number box is read after each tap), Enable (a fresh 8 h), close the
    pop-up and the search panel. A limit of 0 (farming and secured gathering use every march): Auto-Join is stopped
    and left off. Select type: every rally type ticked except those whose team rewards are all claimed; all of
    them claimed: Auto-Join is left off."""
    limit = auto_join_limit()
    if limit <= 0:
        stop_auto_join(app, phone, log)
        log.info(
            "auto-join: left off (%d marches: farming %d, secured gathering %d)",
            total_marches(),
            farming_queues(),
            secured_marches(),
        )
        return
    open_auto_join(app, phone, log)
    configure_auto_join(phone, log, limit)


def configure_auto_join(phone: Phone, log: Logger, limit: int) -> None:
    """On the open Auto-Join pop-up: Stop (if it runs), Select type, Queue Limit, Enable (if any rally type has
    team rewards left; otherwise it's left off), then close the pop-up and the search panel."""
    stop_if_running(phone, log)  # Stop puts the Queue Limit back to 6; the boxes ignore taps while it runs
    if not set_rally_types(phone, log):  # every type's team rewards are claimed: nothing left to join
        log.info("auto-join: left off (every rally type's team rewards are claimed)")
        close_auto_join(phone)
        on_world_map(phone)
        return
    for _ in range(total_marches() * 2):  # a tap can be ignored: read again after each one
        value, row_y = queue_limit(phone)
        if value == limit:
            break
        if value is None:
            raise RuntimeError("the Auto-Join Queue Limit doesn't read; not enabling")
        phone.tap_xy(AUTO_JOIN_MINUS_X if value > limit else AUTO_JOIN_PLUS_X, row_y)
        time.sleep(0.7)
    else:
        raise RuntimeError(f"the Auto-Join Queue Limit isn't {limit} after tapping -/+; not enabling")
    phone.forget_screen()
    if not button_is(phone.screen(), AUTO_JOIN_ENABLE, hues=(75, 105)):  # teal "Enable" (or "Restart")
        raise RuntimeError("Auto-Join: the Enable button isn't teal; not tapping")
    phone.tap_xy(*mid(AUTO_JOIN_ENABLE))
    time.sleep(1.5)
    phone.forget_screen()
    if not button_is(phone.screen(), AUTO_JOIN_STOP, hues=(5, 25)):
        raise RuntimeError("Auto-Join didn't start (Stop isn't orange)")
    log.info("auto-join: enabled with Queue Limit %d", limit)
    close_auto_join(phone)
    on_world_map(phone)  # Back closes the search panel


RALLY_CLAIMED = re.compile(r"claimed\D*([\dOo]+)\s*/\s*([\dOo]+)", re.IGNORECASE)


def ticked(img: Image, y: int) -> bool:
    """The Select type checkbox at this row has its (pale) green tick."""
    hsv = cv2.cvtColor(img[y - 25 : y + 25, AUTO_JOIN_TICK_X - 25 : AUTO_JOIN_TICK_X + 25], cv2.COLOR_BGR2HSV)
    return float(((hsv[:, :, 0] >= 45) & (hsv[:, :, 0] <= 80) & (hsv[:, :, 1] > 50)).mean()) > 0.15


def rally_types(img: Image) -> list[tuple[str, int, int, int]]:
    """Select type rows: (name, team rewards claimed, cap, checkbox y)."""
    lines = vision.ocr_lines(img, AUTO_JOIN_TYPES)
    rows = []
    for line in lines:
        m = RALLY_CLAIMED.search(line.text)
        if not m:
            continue
        got, cap = (int(g.replace("O", "0").replace("o", "0")) for g in m.groups())
        y = line.center[1]
        above = [n for n in lines if y - 80 < n.center[1] < y - 20 and not RALLY_CLAIMED.search(n.text)]
        rows.append((above[-1].text if above else "?", got, cap, y - AUTO_JOIN_TICK_UP))
    return rows


def check_auto_join(app: Kingshot, phone: Phone, log: Logger) -> None:
    """Between rounds: open Auto-Join and look. Every box as it should be (ticked = team rewards left) and running
    (or off with nothing left): close it untouched. Otherwise the full set-up: Stop, Select type, Queue Limit,
    Enable."""
    limit = auto_join_limit()
    if limit <= 0:
        return
    open_auto_join(app, phone, log)
    img = phone.screen()
    rows = rally_types(img)
    running = button_is(img, AUTO_JOIN_STOP, hues=(5, 25))
    left = any(got < cap for _, got, cap, _ in rows)
    wrong = [name for name, got, cap, y in rows if ticked(img, y) != (got < cap)]
    if rows and not wrong and running == left:
        log.info("auto-join: rally types as they should be (%s)", ", ".join(f"{n} {g}/{c}" for n, g, c, _ in rows))
        close_auto_join(phone)
        on_world_map(phone)
        return
    log.info(
        "auto-join: %s; setting it up again",
        f"to change: {', '.join(wrong)}"
        if wrong
        else ("not running" if left else "running with every rally type used up")
        if rows
        else "types don't read",
    )
    configure_auto_join(phone, log, limit)


def set_rally_types(phone: Phone, log: Logger) -> bool:
    """Select type: every rally type ticked, except those whose team rewards are all claimed ("Team rewards
    claimed: 50/50"): those are unticked. A box that doesn't change after a tap, or rows that don't read, are only
    logged: Auto-Join is still enabled as before. False if every type is used up (Auto-Join stays off then)."""
    phone.forget_screen()
    img = phone.screen()
    rows = rally_types(img)
    if not rows:
        log.warning("auto-join: no rally types read (Select type); left as they are")
        return True
    done = []
    for name, got, cap, y in rows:
        want = got < cap
        for _ in range(2):  # a tap can be ignored: look again
            if ticked(img, y) == want:
                break
            phone.tap_xy(AUTO_JOIN_TICK_X, y)
            time.sleep(0.6)
            phone.forget_screen()
            img = phone.screen()
        else:
            if ticked(img, y) != want:
                log.warning("auto-join: %s didn't %s", name, "tick" if want else "untick")
        done.append(f"{name} {got}/{cap} {'on' if ticked(img, y) else 'off'}")
    log.info("auto-join types: %s", ", ".join(done))
    return any(got < cap for _, got, cap, _ in rows)


def stop_auto_join(app: Kingshot, phone: Phone, log: Logger) -> None:
    """Auto Join off (so no rally takes a march), and back to the world map. Nothing to do if it's already off."""
    open_auto_join(app, phone, log)
    if not stop_if_running(phone, log):
        log.info("auto-join: already off")
    close_auto_join(phone)
    on_world_map(phone)  # Back closes the search panel


def stop_if_running(phone: Phone, log: Logger) -> bool:
    """Tap Stop if Auto-Join runs (its Stop is orange). True if it was stopped."""
    phone.forget_screen()
    if not button_is(phone.screen(), AUTO_JOIN_STOP, hues=(5, 25)):
        return False
    phone.tap_xy(*mid(AUTO_JOIN_STOP))
    time.sleep(1.5)
    log.info("auto-join: stopped")
    return True


def close_auto_join(phone: Phone) -> None:
    title = phone.find(text="Auto", region=AUTO_JOIN_TITLE)
    if not title:  # no blind tap: the Deals icon is there on the map
        raise ElementNotFound("the Auto-Join pop-up isn't open")
    phone.tap_xy(AUTO_JOIN_CLOSE_X, title.center[1])
    phone.wait_gone(text="Auto", region=AUTO_JOIN_TITLE, timeout=5)


def open_auto_join(app: Kingshot, phone: Phone, log: Logger) -> None:
    """Search panel -> Terror -> the Auto Join flag (bottom right) -> the Auto-Join pop-up."""
    open_search_panel(app, phone, log)
    m = phone.find(text="Terror", region=SEARCH_ROW)
    if not m:
        swipe_row_to_start(phone)  # Terror is the row's second target
        m = phone.find(text="Terror", region=SEARCH_ROW)
    if not m:
        raise ElementNotFound("Terror isn't in the search row")
    phone.tap_xy(m.center[0], m.center[1] - 60)  # the tile picture above its name
    time.sleep(1.2)
    phone.tap_xy(*AUTO_JOIN_FLAG)
    phone.wait_for(text="Auto", region=AUTO_JOIN_TITLE, timeout=10)
    time.sleep(1)
    phone.forget_screen()


def mid_region(region: tuple[float, float, float, float]) -> tuple[int, int]:
    """Centre of a fractional region, in pixels."""
    return int((region[0] + region[2]) / 2 * 1080), int((region[1] + region[3]) / 2 * 2340)


def mid(box: tuple[int, int, int, int]) -> tuple[int, int]:
    """Centre of a pixel box."""
    return (box[0] + box[2]) // 2, (box[1] + box[3]) // 2


def button_is(img: Image, box: tuple[int, int, int, int], hues: tuple[int, int]) -> bool:
    """The button in this pixel box is coloured (not grey) with its hue in the range."""
    return vision.coloured_share(img, box) > 0.3 and hues[0] <= vision.median_hue(img, box) <= hues[1]


def queue_limit(phone: Phone) -> tuple[int | None, int]:
    """The Auto-Join pop-up's Queue Limit, from where the slider's teal handle sits (the number box's lone digit
    doesn't OCR); None if no handle is seen. The row is found from its "Queue Limit" header (the pop-up's layout
    moves with updates). Also returns the row's y."""
    phone.forget_screen()
    header = phone.find(text="Queue Limit", region=AUTO_JOIN_LIMIT_TITLE)
    if not header:
        raise ElementNotFound("the Auto-Join pop-up's Queue Limit isn't on screen")
    y = header.center[1] + AUTO_JOIN_LIMIT_ROW
    x1, x2 = AUTO_JOIN_TRACK_X
    hsv = cv2.cvtColor(phone.screen()[y - 10 : y + 10, x1:x2], cv2.COLOR_BGR2HSV)
    hue, sat = np.median(hsv[:, :, 0], axis=0), np.median(hsv[:, :, 1], axis=0)
    xs = np.nonzero((hue >= 85) & (hue <= 100) & (sat > 100))[0]  # the handle (the green fill is ~78)
    if len(xs) < 10:
        return None, y
    at_4, step = AUTO_JOIN_HANDLE
    return round((x1 + float(xs.mean()) - at_4) / step) + 4, y


def gather_all(app: Kingshot, phone: Phone, log: Logger, recall: bool = True) -> timedelta:
    """recall=True (the regular run): recall every unsecured gathering march (map's Marching list; secured ones,
    rallies and other marches stay). Then the side panel's Wilderness tab (March Queue: one row per march slot) is
    read: marches still out -> the job ends and comes back when the slowest is home (see marches_home; the game is
    closed meanwhile). Else, into the "Idle" slots:
    1. each resource with none of ours out, its gathering hero kept; the job comes back when they gather;
    2. all out and gathering: the next round is booked from their timers (see plan_next);
    3. then the rest of jobs.toml's queues: random resources without heroes; the job comes back at the booked time.
    A march that fails is tried again after RETRY_MINUTES (only the missing ones are sent then). Returns when the
    job should run next."""
    to_world_map(phone)
    if recall:
        recall_gathering(phone, log)
        save_farming(next_refresh=(utcnow() + EVERY).isoformat(), booked=False)  # plan_next books the real time
    slots = marches_home(phone, log, recall)
    if isinstance(slots, timedelta):  # marches still out: come back when they're home
        if recall:  # the comeback is this round's regular run again (it recalls what has reached its tile by then)
            save_farming(next_refresh=(utcnow() + slots).isoformat())
        return slots
    missing, extras = to_send(slots)
    if not missing and not load_farming().get("booked"):  # the hero marches are out: they book the round first
        wait = plan_next(phone, log, sent=False)
        if not extras or not load_farming().get("booked"):  # nothing more to send, or still on their way
            return wait
    if missing:  # new hero marches: they book the round (an older booking, e.g. a follow-up run after a hand
        save_farming(booked=False)  # recall, would end their gathering early)
    todo = missing or [random.choice(RESOURCES) for _ in range(extras)]
    ours = [k for q in slots if (k := q.kind)]
    free = sum(q.idle for q in slots)
    log.info(
        "march queue: %d of %d idle; ours out: %d of %d (%s); to send %s: %s",
        free,
        len(slots),
        len(ours),
        farming_queues(),
        ", ".join(sorted(ours)) or "-",
        "with heroes" if missing else "without heroes",
        ", ".join(todo) or "-",
    )
    failed = []
    if todo:
        open_search_panel(app, phone, log)
    for kind in todo[:free]:
        try:
            gather(phone, log, kind)
        except (ElementNotFound, RuntimeError) as e:  # only this one is tried again
            log.info("%s: not sent (%s)", kind, e)
            failed.append(kind)
            back_to_search(app, phone, log)
    if len(todo) > free:
        log.info("no free march for %s", ", ".join(todo[free:]))
    if failed:
        log.info("trying %s again in %d min", ", ".join(failed), config.RETRY_MINUTES)
        return timedelta(minutes=config.RETRY_MINUTES)
    return plan_next(phone, log, sent=bool(missing and todo[:free]))


def to_send(slots: list[Slot]) -> tuple[list[str], int]:
    """What farming sends, from the March Queue: (each resource with none of ours out: a march with its gathering
    hero, how many more without heroes after those, up to jobs.toml's queues)."""
    ours = [k for q in slots if (k := q.kind)]
    want = max(farming_queues() - len(ours), 0)
    missing = [k for k in RESOURCES if k not in ours][:want]
    return missing, want - len(missing)


def marches_home(phone: Phone, log: Logger, recall: bool) -> list[Slot] | timedelta:
    """Read the March Queue once. Nothing coming home, no rally holding a slot a resource with none of ours out
    needs (the random extra marches only take what's idle) and (regular run) none of ours still on its way to its
    tile: the March Queue. Else how long until the slowest of them is done (+ HOME_MARGIN; RETRY_MINUTES when no
    timer reads): the job comes back then instead of waiting with the game open. A follow-up run doesn't wait for
    ours on their way: they're the ones it sent."""
    on_world_map(phone)
    slots = march_queue(phone, log)
    close_panel(phone)
    moving = [q for q in slots if q.returning or (recall and q.on_way)]
    short = len(to_send(slots)[0]) - sum(q.idle for q in slots)  # slots a hero march needs that a rally holds
    if not moving and short <= 0:
        return slots
    timers = [q.timer for q in moving if q.timer]
    wait = max(timers) + HOME_MARGIN if timers else timedelta(minutes=config.RETRY_MINUTES)
    log.info(
        "%d march(es) coming home or on their way, %d slot(s) short; closing the game, back in %s",
        len(moving),
        max(short, 0),
        wait,
    )
    return wait


def plan_next(phone: Phone, log: Logger, sent: bool) -> timedelta:
    """When to run next. The round is booked already (the hero marches did it): at the booked time. Else from the
    March Queue: ours still on their way: when the slowest arrives (right after sending, that's also the march time,
    kept for the way back). All gathering (only the hero marches are out then): the round is booked for when the
    slowest is home again = its gathering time left + the march time back. Timers unread: EVERY."""
    if load_farming().get("booked"):
        return until_refresh(log)
    to_world_map(phone)
    on_world_map(phone)
    slots = march_queue(phone, log)
    close_panel(phone)
    ours = [q for q in slots if q.kind]
    on_way = [q for q in ours if q.on_way]
    if on_way:
        timers = [q.timer for q in on_way if q.timer]
        wait = max(timers) if timers else timedelta(minutes=2)
        if sent and timers:
            save_farming(march=wait.total_seconds())
        log.info("%d march(es) on their way (longest %s); back when they gather", len(on_way), wait)
        return wait + timedelta(seconds=20)
    gathering = [q.timer for q in ours if q.gathering]
    left = [t for t in gathering if t]
    if left and len(left) == len(gathering):
        march = timedelta(seconds=float(load_farming().get("march", 300)))
        wait = max(left) + march + timedelta(minutes=1)
        save_farming(next_refresh=(utcnow() + wait).isoformat(), booked=True)
        log.info("hero marches gathering (longest %s left) + %s back: next round in %s", max(left), march, wait)
        return wait
    log.info("gathering times not readable; next round in %s", EVERY)
    save_farming(next_refresh=(utcnow() + EVERY).isoformat(), booked=True)
    return EVERY


def until_refresh(log: Logger) -> timedelta:
    """Time left to the booked round (FARMING_FILE next_refresh); at least a minute."""
    try:
        at = datetime.fromisoformat(load_farming()["next_refresh"])
    except (KeyError, ValueError):
        return EVERY
    wait = max(at - utcnow(), timedelta(minutes=1))
    log.info("round booked by the hero marches: next round in %s", wait)
    return wait


def back_to_search(app: Kingshot, phone: Phone, log: Logger) -> None:
    """After a failed send: back out (a tile box or the formation page may be open) and reopen the search panel."""
    for _ in range(3):
        if phone.exists(text="Town", region=NAV_REGION, timeout=1):
            break
        phone.back()
        time.sleep(1)
    open_search_panel(app, phone, log)


@dataclass
class Slot:
    """A row of the side panel's March Queue (Wilderness tab): its title ("Gathering Lv.8 Idle Mill", "Great Mill
    gathering" = secured, "Attack Lv.8 Titan Roc", "March Queue 6") and second line (a timer, or "Idle")."""

    title: str
    line2: str

    @property
    def text(self) -> str:
        """Both lines (a march on its way has its timer on the title line: "Go to Lv.8 Idle Iron Mine 00:00:10")."""
        return f"{self.title} {self.line2}"

    @property
    def idle(self) -> bool:
        return "Idle" in self.line2 or self.title.startswith("March Queue")

    @property
    def kind(self) -> str | None:
        """The resource of one of our marches, from its tile's name (OCR reads "Iron" as "lron": the keys skip that
        letter). None for anything else, also a secured gather at an alliance "Great ..." building."""
        if "Great" in self.text:
            return None
        return next((k for k, t in zip(RESOURCES, TILE_KEYS, strict=True) if t in self.text), None)

    @property
    def returning(self) -> bool:
        return "eturn" in self.text

    @property
    def on_way(self) -> bool:
        """One of ours still marching to its tile: "Go to Lv.8 Idle Mill"."""
        return bool(self.kind) and "Go to" in self.text

    @property
    def gathering(self) -> bool:
        """One of ours at its tile: any row of ours that isn't on its way or coming home (OCR can garble "Gathering"
        into "Da ng", so the word itself isn't relied on)."""
        return bool(self.kind) and not self.on_way and not self.returning

    @property
    def moving(self) -> bool:
        """Coming home, or one of ours still on its way to its tile."""
        return self.returning or self.on_way

    @property
    def timer(self) -> timedelta | None:
        return parse_duration(self.line2) if re.search(r"\d:\d\d", self.line2) else None


def march_queue(phone: Phone, log: Logger) -> list[Slot]:
    """Side panel (">" tab, left) -> Wilderness tab -> March Queue: one Slot per march slot, top to bottom."""
    phone.tap(image="side_tab", region=LEFT_MID, timeout=5)
    phone.wait_for(text="Wilderness", region=SIDE_PANEL, timeout=10)
    phone.tap_xy(*SIDE_PANEL_WILDERNESS_TAB)
    phone.wait_for(text="March Queue", region=MARCH_QUEUE, timeout=10)
    time.sleep(1)
    phone.forget_screen()
    lines = vision.ocr_lines(phone.screen(MARCH_QUEUE), MARCH_QUEUE)
    rows: dict[int, list[vision.Match]] = {}
    for m in lines:
        i = (m.center[1] - QUEUE_ROW_Y) // QUEUE_ROW_STEP
        if 0 <= i < total_marches():
            rows.setdefault(i, []).append(m)
    slots = []
    for i in sorted(rows):
        low = [m for m in rows[i] if re.search(r"\d:\d\d|\bIdle\b", m.text)]  # the timer, or "Idle"
        top = [m for m in rows[i] if m not in low]
        slots.append(Slot(" ".join(m.text for m in sorted(top, key=lambda m: m.x)), " ".join(m.text for m in low)))
    log.info("march queue: %s", "; ".join(f"{q.title} [{q.line2}]" for q in slots))
    return slots


def max_timer_text(rows: list[March]) -> str:
    timers = [m.timer for m in rows if m.timer]
    return str(max(timers)) if timers else "timer unread"


def to_world_map(phone: Phone, tries: int = 3) -> None:
    """From the town to the world map (the bottom-right button names the other view). A tap right after the game
    has loaded can be ignored: tap again until the button says "Town"."""
    for _ in range(tries):
        if on_world(phone, timeout=1):
            return
        if not phone.exists(text="World", region=NAV_REGION):  # neither town nor world map (a pop-up?)
            time.sleep(2)
            continue
        phone.tap(text="World", region=NAV_REGION)
        if on_world(phone, timeout=10):
            time.sleep(1.5)
            return
    raise ElementNotFound(f"the world map didn't open after {tries} taps on World")


def on_world(phone: Phone, timeout: float = 1) -> bool:
    """On the world map: the bottom-right button says "Town", or the magnifying glass (bottom left, world map only)
    shows. The image check also works when the map is tinted at night and the label doesn't read."""
    try:
        phone.wait_any(
            {"text": "Town", "region": NAV_REGION}, {"image": "search_button", "region": SEARCH_BUTTON}, timeout=timeout
        )
        return True
    except ElementNotFound:
        return False


def first_row_y(img: Image) -> int:
    """Centre y of the Marching list's first row: the top of the first teal button in the recall column. The list
    moves (an event banner under the profile pushes it ~35 px down), so it's found, not fixed. MARCH_ROW_Y if
    there's no button (no march out)."""
    x1, x2 = MARCH_RECALL_X - 23, MARCH_RECALL_X + 24
    hsv = cv2.cvtColor(img[470:800, x1:x2], cv2.COLOR_BGR2HSV)
    teal = ((hsv[:, :, 0] >= 86) & (hsv[:, :, 0] <= 98) & (hsv[:, :, 1] > 80)).mean(axis=1) > 0.4
    top = int(teal.argmax()) if teal.any() else None
    return MARCH_ROW_Y if top is None else 470 + top + 26


def marches_out(phone: Phone) -> tuple[int, int]:
    """How many marches are out, and the first row's centre y: the rows of the Marching list (world map, left),
    counted by the teal button at each row's right end (recall / view / speed-up). The "N/6" counter isn't used: it
    sits on the animated portal and misreads. A folded-up list (only its "Marching" title) is opened first."""
    for _ in range(2):
        phone.forget_screen()
        img = phone.screen()
        top = first_row_y(img)
        n = 0
        while n < total_marches():
            y = top + MARCH_ROW_STEP * n
            box = (MARCH_RECALL_X - 23, y - 22, MARCH_RECALL_X + 24, y + 22)
            if not (vision.coloured_share(img, box) > 0.5 and 86 <= vision.median_hue(img, box) <= 98):
                break
            n += 1
        if n:
            return n, top
        title = phone.find(text="Marching", region=MARCHING_TITLE, reuse=True)
        if not title:
            return 0, top
        phone.tap_xy(*title.center)  # folded up: open it
        time.sleep(1)
    return 0, MARCH_ROW_Y


def march_rows(phone: Phone) -> list[March]:
    """The marches in the list, top to bottom (see March)."""
    out, top = marches_out(phone)
    img = phone.last_screen
    rows = []
    for i in range(out):
        y = top + MARCH_ROW_STEP * i
        x1, y1, x2, y2 = MARCH_BADGE
        hsv = cv2.cvtColor(img[y + y1 : y + y2, x1:x2], cv2.COLOR_BGR2HSV)
        secured = int(((hsv[:, :, 1] < 40) & (hsv[:, :, 2] > 215)).sum()) > 50
        timer = parse_duration(white_text(img, (85, y + 2, 260, y + 34), "0123456789:"))
        rows.append(March(white_text(img, (85, y - 38, 260, y - 4)), march_kind(img, y), secured, y, timer))
    return rows


ICON_CROP = 10  # px cut off each side of the march_<kind> templates (whole: an iron icon read as stone, 11-23)


def march_kind(img: Image, y: int) -> str | None:
    """The resource on a row's icon (templates/march_<kind>.png), or None (a rally, an attack, ...)."""
    part = img[y - 40 : y + 40, 5:95]
    scores = {}
    for kind in ("bread", "wood", "stone", "iron"):
        t = load_template(f"march_{kind}")[0]
        t = t[ICON_CROP:-ICON_CROP, ICON_CROP:-ICON_CROP]  # the icon only: the template's edges hold background
        scores[kind] = float(cv2.minMaxLoc(cv2.matchTemplate(part, t, cv2.TM_CCOEFF_NORMED))[1])
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] >= 0.82 else None  # own icon 0.96-1.0, the other resources <= 0.74


def recall_gathering(phone: Phone, log: Logger, secured: bool = False) -> int:
    """Recall every unsecured resource march that is gathering now (secured=True: every secured one instead, white
    badge: an alliance "Great ..." building). Rallies and other marches stay; one still marching to its tile is
    recalled by the next run, once it gathers. The list is read again after each recall: rows move up when a march
    gets home. Returns how many were recalled."""
    recalled = 0
    for _ in range(total_marches()):
        on_world_map(phone)
        rows = march_rows(phone)
        if secured:
            gathering = [m for m in rows if m.secured and m.status.startswith("Gather")]
        else:
            gathering = [m for m in rows if m.kind and not m.secured and m.status.startswith("Gather")]
        if not gathering:  # (OCR may cut the end of "Gathering")
            break
        m = gathering[0]
        phone.tap_xy(MARCH_RECALL_X, m.y)  # the teal return arrow at the row's right end
        confirm = phone.wait_for(text="Confirm", region=RECALL_CONFIRM, timeout=5)  # "Recall squad?"
        phone.tap_xy(*confirm.center)
        time.sleep(1.5)
        recalled += 1
        log.info("recalled a %s%s march", "secured " if m.secured else "", m.kind or "gathering")
    if not secured:
        for m in march_rows(phone):
            if m.secured and m.status.startswith("Gather"):
                log.info("left a secured %s march out", m.kind or "gathering")
    return recalled


def recall_longest(phone: Phone, log: Logger) -> bool:
    """Free one march for another job (intel's bear / lion). Marches out beyond jobs.toml [farming] (more secured
    gathering than `secured`, more unsecured than `queues`) go first; else any unsecured gathering march. Either way
    the one with the most gathering time left is recalled (farming sends it again). False if there's none."""
    on_world_map(phone)
    rows = [m for m in march_rows(phone) if m.status.startswith("Gather")]
    secured = [m for m in rows if m.secured]
    unsecured = [m for m in rows if m.kind and not m.secured]
    extra = (secured if len(secured) > secured_marches() else []) + (
        unsecured if len(unsecured) > farming_queues() else []
    )
    pick = extra or unsecured
    if not pick:
        return False
    m = max(pick, key=lambda r: r.timer or timedelta())
    phone.tap_xy(MARCH_RECALL_X, m.y)  # the teal return arrow at the row's right end
    confirm = phone.wait_for(text="Confirm", region=RECALL_CONFIRM, timeout=5)  # "Recall squad?"
    phone.tap_xy(*confirm.center)
    time.sleep(1.5)
    log.info(
        "recalled the %s%s march with the most gathering left (%s)%s",
        "secured " if m.secured else "",
        m.kind or "gathering",
        m.timer or "timer unread",
        " (over jobs.toml's count)" if extra else "",
    )
    return True


def on_world_map(phone: Phone) -> None:
    """The plain world map (bottom menu says "Town"): close whatever is open over it (Back, at most 3 times)."""
    for _ in range(3):
        if phone.exists(text="Town", region=NAV_REGION, timeout=1):
            return
        phone.back()
        time.sleep(1)
    raise RuntimeError("not on the world map")


def white_text(img: Image, box: tuple[int, int, int, int], whitelist: str = "") -> str:
    """OCR of only the white pixels in a pixel box (white text over the moving map)."""
    x1, y1, x2, y2 = box
    hsv = cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    mask = ((hsv[:, :, 1] < 60) & (hsv[:, :, 2] > 200)).astype(np.uint8) * 255
    big = cv2.resize(255 - mask, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
    big = cv2.copyMakeBorder(big, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    config = f"--psm 7 -c tessedit_char_whitelist={whitelist}" if whitelist else "--psm 7"
    return pytesseract.image_to_string(big, config=config).strip()


def gather(phone: Phone, log: Logger, kind: str, tries: int = 3) -> None:
    """One march to a Lv.8 tile of this resource. Starts and ends on the world map."""
    for attempt in range(tries):
        if not phone.exists(text="Search", region=SEARCH_PANEL_GO, timeout=1):
            phone.tap(image="search_button", region=SEARCH_BUTTON, timeout=10)
            phone.wait_for(text="Search", region=SEARCH_PANEL_GO, timeout=10)
        m = phone.find(text=kind, region=SEARCH_ROW)
        if not m:
            swipe_row_to_end(phone)  # Bread / Wood / Stone / Iron are at the row's right end
            m = phone.find(text=kind, region=SEARCH_ROW)
        if not m:
            raise ElementNotFound(f"{kind} isn't in the search row")
        phone.tap_xy(m.center[0], m.center[1] - 60)  # the tile picture above its name
        time.sleep(1.2)
        max_level(phone, log, kind)  # each resource keeps its own level: always check it
        log.info("%s: searching at Lv.%s (the highest)", kind, level_label(phone.last_screen) or "?")
        if vision.coloured_share(phone.last_screen, SEARCH_TICK) < 0.1:
            raise RuntimeError(f"{kind}: 'Only search for full Resources' isn't ticked; not searching")
        phone.tap_xy(*SEARCH_GO)
        gather_button = phone.wait_for(text="Gather", region=TILE_GATHER, timeout=10)
        for _ in range(2):  # a tap while the tile box is still animating in is ignored: tap again
            phone.tap_xy(*gather_button.center)
            if phone.exists(text=kind, region=SCREEN_TITLE, timeout=8):  # formation page, titled by the resource
                break
        else:
            raise ElementNotFound(f"{kind}: the formation page didn't open after Gather")
        remove_heroes(phone, log, kind)
        hue = vision.median_hue(phone.screen(DEPLOY_BUTTON), DEPLOY_BUTTON)
        if not 75 <= hue <= 105:
            raise RuntimeError(f"{kind}: Deploy isn't teal (hue {hue:.0f}); not tapping")
        phone.tap_xy(*DEPLOY_TAP)
        time.sleep(2)
        phone.forget_screen()
        cancel = phone.find(text="Cancel", region=SAME_TARGET_CANCEL)
        if cancel:  # someone already marches there: another tile
            log.info("%s: tile already targeted; searching again", kind)
            phone.tap_xy(*cancel.center)
            time.sleep(1.5)
            phone.back()  # formation page -> world map
            time.sleep(1.5)
            continue
        log.info("%s: deployed (attempt %d)", kind, attempt + 1)
        return
    log.info("%s: no free tile after %d tries", kind, tries)


def remove_heroes(phone: Phone, log: Logger, kind: str) -> None:
    """Formation page: card 1 is this resource's gathering hero (it's free; see gather_hero_score): heroes 3 and 2
    go. Anyone else on card 1 (the gathering hero is out), or nobody: heroes 3, 2 and 1 go. Their orange "-" is
    tapped right to left (so the cards can't shift), then the cards must show the empty "+". A card still holding
    its hero gets its "-" tapped again (a tap can be ignored); a "+" card is never tapped (that opens Select
    Heroes). Raises if a hero stays on: that march isn't deployed (it's sent again later)."""
    time.sleep(1)  # the page finishes opening
    phone.forget_screen()
    score = gather_hero_score(phone.screen(), kind)
    off = (3, 2) if score >= GATHER_HERO_MATCH else (3, 2, 1)
    done = "gathering hero on, heroes 2 and 3 off" if len(off) == 2 else "gathering hero not free, all heroes off"
    for _ in range(3):
        phone.forget_screen()
        img = phone.screen()
        on = [hero for hero in off if not card_empty(img, hero)]
        if not on:
            log.info("%s: %s (hero match %.2f)", kind, done, score)
            return
        for hero in on:
            phone.tap_xy(*HERO_MINUS[hero])
            time.sleep(1)
    phone.forget_screen()
    img = phone.screen()
    still = [hero for hero in off if not card_empty(img, hero)]
    if still:
        raise RuntimeError(f"{kind}: hero(es) {still} still on the formation after 3 tries; not deploying")
    log.info("%s: %s (hero match %.2f)", kind, done, score)


def gather_hero_score(img: Image, kind: str) -> float:
    """How well formation card 1 matches this resource's gathering hero (templates/gather_hero_<kind>.png; the
    game puts that hero there when it's free): its own ~1.0, other heroes <= 0.43."""
    x1, y1, x2, y2 = HERO_FACE
    part = img[y1 - 20 : y2 + 20, x1 - 20 : x2 + 20]
    template = load_template(f"gather_hero_{kind.lower()}")[0]
    return float(cv2.minMaxLoc(cv2.matchTemplate(part, template, cv2.TM_CCOEFF_NORMED))[1])


def card_empty(img: Image, hero: int) -> bool:
    """Formation card 1 / 2 / 3 is empty: no orange "-" at its top right (a hero's card has it; ~68% orange there).
    (Not the white "+" in the middle: a hero in a white fur coat looked empty that way.)"""
    x, y = HERO_MINUS[hero]
    hsv = cv2.cvtColor(img[y - 15 : y + 15, x - 20 : x + 20], cv2.COLOR_BGR2HSV)
    orange = (hsv[:, :, 0] >= 5) & (hsv[:, :, 0] <= 20) & (hsv[:, :, 1] > 150) & (hsv[:, :, 2] > 180)
    return float(orange.mean()) < 0.2


def swipe_row_to_start(phone: Phone) -> None:
    """Swipe the search panel's row of targets right until it stops moving (Beasts, Terror, ... at the left)."""
    for _ in range(6):
        phone.forget_screen()
        before = phone.screen(SEARCH_ROW)
        phone.swipe(150, 1785, 950, 1785, ms=400)
        time.sleep(1)
        phone.forget_screen()
        if vision.screen_diff(before, phone.screen(SEARCH_ROW), SEARCH_ROW) < 3:
            return


def swipe_row_to_end(phone: Phone) -> None:
    """Swipe the search panel's row of targets left until it stops moving."""
    for _ in range(6):
        phone.forget_screen()
        before = phone.screen(SEARCH_ROW)
        phone.swipe(950, 1785, 150, 1785, ms=400)
        time.sleep(1)
        phone.forget_screen()
        if vision.screen_diff(before, phone.screen(SEARCH_ROW), SEARCH_ROW) < 3:
            return


def max_level(phone: Phone, log: Logger, kind: str) -> None:
    """The highest search level: the "+" right of the slider is grey there. Teal: hold it until it's grey."""
    for _ in range(4):
        phone.forget_screen()
        if vision.coloured_share(phone.screen(), SEARCH_LEVEL_PLUS) < 0.2:
            return
        log.info("%s: not at the highest level yet; holding +", kind)
        x1, y1, x2, y2 = SEARCH_LEVEL_PLUS
        phone.hold_xy((x1 + x2) // 2, (y1 + y2) // 2, seconds=3)
        time.sleep(0.5)
    raise RuntimeError(f"{kind}: the level's + button is still not grey; not searching")


def level_label(img: Image) -> int | None:
    """The number in the search panel's "Lv.N" label, or None."""
    x1, y1, x2, y2 = SEARCH_LEVEL_LABEL
    gray = cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
    big = cv2.resize(cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1], None, fx=3, fy=3)
    big = cv2.copyMakeBorder(big, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    text = pytesseract.image_to_string(big, config="--psm 7 -c tessedit_char_whitelist=Lv.0123456789")
    m = re.search(r"(\d+)", text)
    return int(m.group(1)) if m else None
