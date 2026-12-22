"""Kingshot (com.run.tower.defense): what every job shares.

Launch sequence seen on 2026-10-03 (fresh start, ~25 s total):
    0-2 s   black (Unity starting)
    ~6 s    "WHITE BEAR STUDIO" splash
    9-15 s  loading screen, progress text "0.00 MB / 0.01 MB (0.00%)" near the bottom + tips
    ~20 s   transition, "Skip transition animations"
    25 s+   offer pop-up(s), e.g. "Imperial Consortium", each with a close X somewhere in the
            top-right quarter (templates/close_x.png)
            !! these pop-ups have real-money buttons (e.g. "₹89.00") — never tap blindly !!
"""

import re
import time
from logging import Logger
from typing import Any

import cv2
import numpy as np

from core import vision
from core.phone import ElementNotFound, Phone, PhoneError
from core.task import Task
from core.vision import Image
from regions import (
    LOADING,
    LOADING_REGION,
    NAV_Q4,
    NAV_REGION,
    POPUP_X_REGION,
    QUIT_CANCEL,
    QUIT_TEXT,
    RESOURCE_PACK_ENTER,
    SESSION_TAKEN_TEXT,
    TAP_TO_CLOSE_REGION,
    WELCOME_CONFIRM,
    WELCOME_TITLE,
)

TAP_TO_CLOSE = re.compile(r"Tap (to close|anywhere|any blank)", re.IGNORECASE)  # pop-ups closed by a tap

TYRANT_TITLE = (0, 0.36, 1, 0.44)  # "Palace Occupied!" banner of the Tyrant announcement (seen 2026-12-22)

# A new game version is out: the game sits on "Checking version info" (bottom bar) and never loads.
CHECKING_VERSION = "Checking version info"
PLAY_STORE = "com.android.vending"
PLAY_BUTTONS = (0, 0.33, 1, 0.55)  # the game's Google Play sheet: Uninstall | Update / Play (seen 2026-12-22)
PLAY_UPDATE = re.compile(r"\bUpdate\b", re.IGNORECASE)
PLAY_BUSY = re.compile(r"\bCancel\b|Pending|Installing|\d+\s*%", re.IGNORECASE)  # an update already under way
PLAY_UP_TO_DATE = re.compile(r"\b(Play|Open)\b", re.IGNORECASE)


class GameUpdating(Exception):
    """The game is being updated in Google Play; the jobs retry after retry_minutes."""


class Kingshot(Task):
    name = "kingshot"
    package: str = "com.run.tower.defense"
    jobs_package = "jobs"  # jobs/*.py, one file per job
    town_view = None  # town view position if known: (0, 0) right after a fresh launch
    timeout = 240  # per job
    open_timeout = 240  # launch + loading + pop-ups
    enabled = True

    # ------------------------------------------------------------------ hooks (runner calls these)
    # launch -> on_open -> [before_job -> job] ... -> close app. Jobs start on the city screen.
    def on_open(self, phone: Phone, log: Logger) -> None:
        self.open_game(phone, log)
        try:
            self.close_popups(phone, log)
        except ElementNotFound:
            if phone.exists(text=CHECKING_VERSION, region=LOADING_REGION):
                self.update_game(phone, log)  # always raises
            raise
        self._just_opened = True
        self.town_view = (0, 0)  # fresh launch: town view centred on the Town Center

    def before_job(self, phone: Phone, log: Logger) -> None:
        if getattr(self, "_just_opened", False):  # on_open already left us on the city screen
            self._just_opened = False
        else:
            self.to_main_screen(phone, log)  # the previous job may have ended deep in a menu
            self.town_view = None  # ...and moved the town view
        self.start_view = self.current_view(phone)

    def town_from_launch(self, phone: Phone, log: Logger) -> tuple[float, float] | None:
        """The town view with a known position, for jobs that go to a building: right after a fresh launch it is
        centred on the Town Center ((0, 0)); otherwise the game is relaunched (the user's choice: more reliable than
        working out where an old view is). Returns the view."""
        if self.town_view is None:
            log.info("town view unknown: relaunching the game")
            phone.launch(self.package, self.activity)
            self.on_open(phone, log)
        self._just_opened = False
        return self.town_view

    def after_job(self, phone: Phone, log: Logger) -> None:
        """Close the job's pages and go back to the view the job started from: world map or town."""
        self.to_main_screen(phone, log)
        if self.current_view(phone) != self.start_view:
            button, then = ("World", "Town") if self.start_view == "world" else ("Town", "World")
            phone.tap(text=button, region=NAV_Q4, timeout=5)
            phone.wait_for(text=then, region=NAV_Q4, timeout=15)
            self.town_view = None
        log.info("back on the %s", self.start_view)

    @staticmethod
    def current_view(phone: Phone) -> str:
        """'world' or 'town': the bottom-right button names the other one."""
        return "world" if phone.exists(text="Town", region=NAV_Q4) else "town"

    def session_taken(self, phone: Phone) -> bool:
        """'The account has been logged in on another device.' (Tips box with Contact Us / Reconnect).
        Never tap Reconnect: that would kick the user off their own phone."""
        return phone.exists(text="logged in on another device", region=SESSION_TAKEN_TEXT)

    # ------------------------------------------------------------------ shared steps
    def to_main_screen(self, phone: Phone, log: Logger, max_back: int = 6) -> int | None:
        """Get to the city / world map: close pop-ups, and press Back while the bottom menu isn't showing
        (e.g. a job left a menu or box open). Back is never pressed with the bottom menu visible, so it
        can't reach the game's exit prompt."""
        for i in range(max_back + 1):
            try:
                return self.close_popups(phone, log, timeout=2)
            except ElementNotFound:
                if i == max_back:
                    raise
                log.info("not on the city / world map; pressing Back (%d)", i + 1)
                phone.back()

    def open_game(self, phone: Phone, log: Logger) -> None:
        """The app is launched (runner did that); wait until it has finished loading."""
        t0 = time.monotonic()
        try:  # the loading bar shows up a few seconds after launch (splash first)
            phone.wait_for(text=LOADING, region=LOADING_REGION, timeout=30)
            log.info("loading screen after %.0fs", time.monotonic() - t0)
        except ElementNotFound:
            log.info("no loading bar seen (fast start?)")
        phone.wait_gone(text=LOADING, region=LOADING_REGION, timeout=120)
        phone.wait_stable(region=NAV_REGION, timeout=60, still_for=2)  # bottom menu: event banners animate
        log.info("game loaded after %.0fs", time.monotonic() - t0)

    def installed_version(self, phone: Phone) -> str:
        m = re.search(r"versionName=(\S+)", phone.shell(f"dumpsys package {self.package}"))
        return m.group(1) if m else "?"

    def update_game(self, phone: Phone, log: Logger) -> None:
        """Stuck on "Checking version info": a newer version is needed. Open the game's Google Play page and tap
        Update (nothing else is ever tapped there), then raise GameUpdating so the jobs retry after retry_minutes,
        by when it has installed. If Play has no update (Play / Open), it's something else, e.g. no internet."""
        version = self.installed_version(phone)
        log.info("stuck on %r (installed %s): opening Google Play", CHECKING_VERSION, version)
        phone.shell(f"am start -a android.intent.action.VIEW -d market://details?id={self.package} -p {PLAY_STORE}")
        which = phone.wait_any(
            {"text": PLAY_UPDATE, "region": PLAY_BUTTONS},
            {"text": PLAY_BUSY, "region": PLAY_BUTTONS},
            {"text": PLAY_UP_TO_DATE, "region": PLAY_BUTTONS},
            timeout=30,
        )
        if which == 2:
            phone.home()
            raise RuntimeError(f"stuck on {CHECKING_VERSION!r} but Google Play has no update ({version}): no internet?")
        if which == 0:
            phone.tap_xy(*phone.last_match.center)
            phone.wait_for(text=PLAY_BUSY, region=PLAY_BUTTONS, timeout=30)
            log.info("game update started in Google Play")
        phone.home()  # the download goes on in the background
        raise GameUpdating(f"game {version} is being updated in Google Play; jobs retry later")

    @staticmethod
    def _wait_gone_quietly(phone: Phone, **target: Any) -> None:
        """After closing a pop-up: wait (up to 3 s) until it has gone, so the same one isn't tapped twice.
        Another pop-up in the same place is fine: the loop handles it next."""
        try:
            phone.wait_gone(timeout=3, **target)
        except PhoneError:
            pass

    def close_popups(self, phone: Phone, log: Logger, max_popups: int = 8, timeout: float = 30) -> int:
        """Close pop-ups until the bottom menu (city or world map) shows with none left:
        offer pop-ups by their X, "Welcome back!" (offline income) by its Confirm button.
        Returns as soon as the menu shows; a pop-up arriving later is handled by tap_on_main().
        (The city is animated, so no wait_stable.) Raises ElementNotFound if nothing known shows."""
        closed = 0
        while self._close_one_popup(phone, log, closed, max_popups, timeout):
            closed += 1
        log.info("closed %d pop-up(s); on the city / world map", closed)
        return closed

    def dismiss_blocker(self, phone: Phone, log: Logger) -> bool:
        """After a job failed (something wasn't found): close one pop-up in the way, if there is one: an X (known, or
        found by its shape), "Tap to close" / "Tap anywhere", Welcome back, Enter Game. True if one was closed."""
        try:
            return self._close_one_popup(phone, log, 0, 1, timeout=1)
        except (ElementNotFound, RuntimeError):
            return False

    def _close_one_popup(
        self,
        phone: Phone,
        log: Logger,
        closed: int,
        max_popups: int,
        timeout: float,
        also: dict[str, Any] | None = None,
    ) -> bool:
        """Wait for a pop-up, the bottom menu, or `also`; close a pop-up if that's what showed.
        Returns True if a pop-up was closed, False if the menu (or `also`) showed. If one way of closing fails (e.g.
        "Quit game" was read but there's no Cancel), the other ways are tried on the same screen."""
        targets = {
            "x": {"image": "close_x", "region": POPUP_X_REGION},  # pop-ups first
            "x_orange": {"image": "close_x_orange", "region": POPUP_X_REGION},  # the same X on an orange sale pop-up
            "welcome": {"text": "Welcome back", "region": WELCOME_TITLE},
            "enter_game": {"text": "Enter Game", "region": RESOURCE_PACK_ENTER},  # after an update (resource pack box)
            "quit": {"text": "Quit game", "region": QUIT_TEXT},  # a Back too many on a main screen: always Cancel
            "tap_to_close": {"text": TAP_TO_CLOSE, "region": TAP_TO_CLOSE_REGION},  # e.g. "Chief Minister" appointment
            "tyrant": {"text": "Palace Occupied", "region": TYRANT_TITLE},  # "Palace Occupied!" (Tyrant event): Back
            "main": also or {"text": "Backpack", "region": NAV_REGION},
        }
        failed: set[str] = set()
        while True:
            keys = [k for k in targets if k not in failed]
            try:  # after a failed way the pop-up is already there: a short look
                which = keys[phone.wait_any(*(targets[k] for k in keys), timeout=3 if failed else timeout)]
            except ElementNotFound:  # nothing known showed: a pop-up with an X of a new colour / size?
                xy = any_close_x(phone.screen())
                if xy is None or closed >= max_popups:
                    raise
                log.info("closing pop-up %d (an X found by its shape at %s)", closed + 1, xy)
                phone.tap_xy(*xy)
                time.sleep(1.5)
                return True
            if which == "main":
                return False
            if closed >= max_popups:
                raise RuntimeError(f"still a pop-up after closing {max_popups}; something is off")
            try:
                self._close_popup(phone, log, which, closed + 1)
                return True
            except ElementNotFound as e:
                log.info("pop-up %d: %s didn't work (%s); trying the other ways", closed + 1, which, e)
                failed.add(which)
                phone.forget_screen()

    def _close_popup(self, phone: Phone, log: Logger, which: str, n: int) -> None:
        """Close pop-up number n, found by `which` (a key of _close_one_popup's targets; its match is last_match)."""
        if which in ("x", "x_orange"):
            m = phone.last_match
            log.info("closing pop-up %d (X at %s, score %.2f)", n, m.center, m.score)
            phone.tap_xy(*m.center)
            self._wait_gone_quietly(phone, image=m.text, region=POPUP_X_REGION)
        elif which == "quit":
            log.info("pop-up %d: 'Quit game?' -> Cancel", n)
            phone.tap(text="Cancel", region=QUIT_CANCEL, timeout=5)  # !! never Confirm (it quits)
            self._wait_gone_quietly(phone, text="Quit game", region=QUIT_TEXT)
        elif which == "tap_to_close":
            m = phone.last_match
            log.info("closing pop-up %d (%r at %s)", n, m.text, m.center)
            phone.tap_xy(*m.center)
            self._wait_gone_quietly(phone, text=TAP_TO_CLOSE, region=TAP_TO_CLOSE_REGION)
        elif which == "tyrant":  # no X: Back closes it (the user's way)
            log.info("pop-up %d: 'Palace Occupied!' (Tyrant) -> Back", n)
            phone.back()
            self._wait_gone_quietly(phone, text="Palace Occupied", region=TYRANT_TITLE)
        elif which == "enter_game":  # "Resource pack downloading...": always Enter Game (the user's choice)
            log.info("pop-up %d: resource pack -> Enter Game", n)
            phone.tap_xy(*phone.last_match.center)
            self._wait_gone_quietly(phone, text="Enter Game", region=RESOURCE_PACK_ENTER)
        else:
            log.info("pop-up %d: Welcome back (offline income) -> Confirm", n)
            phone.tap(text="Confirm", region=WELCOME_CONFIRM, timeout=5)
            self._wait_gone_quietly(phone, text="Welcome back", region=WELCOME_TITLE)

    def tap_on_main(
        self, phone: Phone, log: Logger, timeout: float = 15, then: dict[str, Any] | None = None, **target: Any
    ) -> vision.Match:
        """First tap of a job on the city / world map, done straight away (no extra look first).
        If a pop-up turns up instead (they can arrive a moment late), close it, then tap.
        then={text/image, region}: what the tap should open. The game now and then ignores a job's first tap, so
        if that doesn't show within 8 s (and the button is still there) tap once more."""
        closed = 0
        while self._close_one_popup(phone, log, closed, 8, timeout, also=target):
            closed += 1
        m = phone.last_match
        phone.tap_xy(*m.center)
        if then and not phone.exists(**then, timeout=8):
            phone.forget_screen()
            if phone.find(**target):  # still on the same screen: the tap was ignored
                log.info("first tap ignored; tapping again")
                phone.tap_xy(*m.center)
        return m


def any_close_x(img: Image, min_score: float = 0.78) -> tuple[int, int] | None:
    """A pop-up's close X found by its cross shape alone, whatever its colours: light on dark or dark on light, any
    hue, sizes 0.8-1.25x. Each pixel is compared with its surroundings (brighter / darker than the local average),
    so no colour is assumed. (x, y) or None. Real X buttons score 0.83-0.95, normal screens <= 0.70."""
    part, (ox, oy) = vision.crop(img, POPUP_X_REGION)
    tpl = _contrast_masks(vision.load_template("close_x")[0])[0][6:-6, 6:-6]
    best, at = 0.0, None
    for mask in _contrast_masks(part):
        for scale in (0.8, 0.9, 1.0, 1.1, 1.25):
            t = cv2.resize(tpl, None, fx=scale, fy=scale)
            _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(mask, t, cv2.TM_CCOEFF_NORMED))
            if score > best:
                best, at = score, (ox + x + t.shape[1] // 2, oy + y + t.shape[0] // 2)
    return at if best >= min_score else None


def _contrast_masks(img: Image) -> list[np.ndarray]:
    """[pixels clearly brighter than their surroundings, pixels clearly darker] as 0/255 images."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    local = cv2.blur(g, (45, 45))
    return [((g - local > 15) * 255).astype(np.float32), ((local - g > 15) * 255).astype(np.float32)]
