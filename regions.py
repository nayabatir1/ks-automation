"""Screen areas (fractions of the screen: x1, y1, x2, y2) and texts shared by all Kingshot jobs."""

import re

Q1, Q2 = (0.5, 0, 1, 0.5), (0, 0, 0.5, 0.5)
Q3, Q4 = (0, 0.5, 0.5, 1), (0.5, 0.5, 1, 1)
Q4_TOP = (0.5, 0.5, 1, 0.75)  # top section of Q4
BOTTOM_MID = (0.25, 0.75, 0.75, 1)  # bottom part, between Q3 and Q4

LOADING = re.compile(r"MB|\d\s*%")  # bottom progress text on the loading screen
LOADING_REGION = (0, 0.88, 1, 0.97)
POPUP_X_REGION = Q1  # pop-up close X
WELCOME_TITLE = (0, 0.2, 1, 0.35)  # "Welcome back!" offline-income pop-up title
WELCOME_CONFIRM = (0.15, 0.7, 0.85, 0.85)  # ...its green Confirm button
NAV_REGION = (0, 0.95, 1, 1)  # bottom menu: Conquest Heroes Backpack Shop Alliance World/Town
NAV_Q4 = (0.5, 0.95, 1, 1)  # ...its Q4 half: Shop Alliance World/Town
NAV_Q3 = (0, 0.95, 0.5, 1)  # ...its Q3 half: Conquest Heroes Backpack
LEFT_MID = (0, 0.33, 0.25, 0.67)  # left edge, middle third of the height
SIDE_PANEL = (0, 0.25, 0.65, 0.7)  # the panel the side tab opens (left side)
SIDE_PANEL_WILDERNESS_TAB = (337, 671)  # side panel: the "Wilderness" tab (middle; March Queue)
SIDE_PANEL_TOWN_TAB = (121, 669)  # side panel: the "Town" tab (left; Building Queue, Troops Training)
SIDE_PANEL_DAILY_TAB = (553, 669)  # side panel: the "Daily" tab (right of Town / Wilderness)
PANEL_TAB = (0.5, 0.38, 0.8, 0.56)  # the open panel's "<" tab (right edge of the panel)
CHEST_TIMER = (0.2, 0.78, 0.8, 0.88)  # online rewards: "Next Chest Ready In:" + countdown
BLANK_SPOT = (0.5, 0.12)  # tap here to close a reward screen (dimmed area, no buttons)
SESSION_TAKEN_TEXT = (0, 0.4, 1, 0.65)  # "The account has been logged in on another device." box
ALLIANCE_TITLE = (0, 0.04, 0.5, 0.1)  # "Alliance" title of the Alliance screen (next to the back arrow)
TECH_HEADER = (0, 0.1, 1, 0.2)  # alliance tech screen: "Your Contribution" / "Your Ranking"
RANKING_BUTTON = (983, 345)  # tech screen: "Ranking" in the top-right box (its label doesn't always OCR)
RANKING_DAILY_TAB = (284, 434)  # Alliance Ranking > Contribution: the "Daily" tab (left of Weekly)
RANKING_TOP_ROW = (0.3, 0.27, 0.93, 0.33)  # ...rank 1's row: name and score
RANKING_MY_ROW = (0, 0.84, 0.93, 0.9)  # ...your own row, pinned at the bottom: rank and score
TECH_STANDING = (0.35, 0.12, 0.8, 0.17)  # ...just the two lines "Your Contribution: 43,800" / "Your Ranking: 15"
TECH_BOX_TITLE = (0.1, 0.21, 0.9, 0.27)  # title of a tech's contribution box, e.g. "Covenant-Making"
CONTRIBUTE_RIGHT = (0.5, 0.72, 0.95, 0.82)  # contribution box: RIGHT (bread) Contribute button only
CONTRIBUTE_ATTEMPTS = (0.55, 0.715, 0.9, 0.745)  # contribution box: "Attempts: 23/25" above the RIGHT (bread) button
CONQUER_BUTTON = (0.2, 0.9, 0.8, 0.97)  # conquest screen: big "Conquer" button at the bottom
CHEST_CLAIM = (0.65, 0.72, 1, 0.8)  # conquest screen: the chest's green "Claim" button
IDLE_BOX_TOP = (0.1, 0.27, 0.9, 0.4)  # conquest "Idle Income" box: title + "Idle Time 09:00:00 (Max)"
IDLE_CLAIM = (0.15, 0.66, 0.85, 0.75)  # ...its big green "Claim" button
ARENA_MY_ROW = (0, 0.83, 1, 0.91)  # Arena of Glory: your own row above Challenge (rank ... points)
ARENA_MY_RANK = (0, 0.83, 0.2, 0.91)  # its left end: the rank, or "Unranked"
ARENA_CHALLENGE = (0.25, 0.92, 0.75, 0.99)  # Arena of Glory: the big teal "Challenge" button (red count badge)
DAILY_CHALLENGES = (0.15, 0.71, 0.85, 0.76)  # Challenge List: "Daily challenges: N" (+ next to it = gems: never)
FREE_REFRESH = (0.25, 0.76, 0.75, 0.81)  # Challenge List: green "Free Refresh" button
HEROES_TITLE = (0, 0.04, 0.5, 0.09)  # Heroes screen: "Heroes" next to the back arrow
RECRUIT_BUTTON = (0.4, 0.92, 1, 1)  # Heroes screen: "Recruit Heroes" (bottom right; "Drill Camp" left)
RECRUIT_TITLE = (0.5, 0.13, 1, 0.19)  # "Hero Recruitment" title, its second line
ADVANCED_TIMER = (
    0.05,
    0.675,
    0.5,
    0.698,
)  # Hero Recruitment, Advanced: "Next free: 00:04:25" (or "Daily free recruitments: 5")
ADVANCED_X1 = (0.05, 0.70, 0.47, 0.75)  # ...its left button: green "Recruit x1 / Free", else orange (keys: never)
EPIC_TIMER = (0.08, 0.908, 0.45, 0.925)  # Epic: "Next free: 1d 07:59:52"
EPIC_X1 = (0.05, 0.927, 0.47, 0.975)  # ...its left button, same as Advanced
GEMS_SHOP = (0.75, 0.03, 1, 0.1)  # Q1 top: cart + gems button (the count changes; matched by the cart picture)
TOPUP_TITLE = (0.1, 0.04, 0.6, 0.09)  # "Top-up Center" (real-money shop: never tap a ₹ price / TOP UP)
SHOP_TAB_DOTS = (0, 0.1, 1, 0.13)  # Top-up Center tab row: red dot at each tab's top right = something free
SHOP_TAB_ROW_Y = 330  # y to tap / swipe the tab row (icons + names, above the content)
SHOP_FREE_AREA = (0, 0.14, 1, 0.35)  # content header: the free chest ("Claimable" / "Free"), above any ₹ button
VIP_BADGE = (0.75, 0.07, 1, 0.12)  # Q1: orange V badge before "VIP 9" (the number changes; templates/vip_badge.png)
VIP_TITLE = (0.1, 0.04, 0.4, 0.09)  # VIP screen title "VIP"
VIP_XP_CHEST = (0.80, 0.20, 1, 0.24)  # VIP screen: daily sign-in VIP XP chest (under Shop); red dot = claimable
VIP_BUNDLE_CLAIM = (
    0.6,
    0.66,
    0.95,
    0.74,
)  # VIP screen: "VIP N Daily Free Bundle" green Claim (Special Pack below = ₹: never)
POPUP_CONTINUE = (0.1, 0.9, 0.9, 0.97)  # reward pop-ups: "Click to continue" / "Tap anywhere to exit"
DEALS_LABEL = (0.85, 0.2, 1, 0.25)  # Q1: "Deals" under its gift icon
SCREEN_TITLE = (0.1, 0.04, 0.6, 0.09)  # title next to the back arrow ("VIP", "Deals", ...)
TAB_NAMES = (0, 0.12, 1, 0.17)  # Top-up Center / Deals: tab names under the tab pictures
FREE_COLUMN = (40, 880, 420, 2300)  # Deals > Sign-in & Earn It / Hero Rally: the "Free" column (pixels)
TAB_TITLE = (0, 0.175, 0.7, 0.22)  # Top-up Center / Deals: big title of the open tab (its tab shows no name)
DEALS_TAB_ROW = (0, 0.09, 1, 0.15)  # Deals: the row of tab pictures / names (the Voyage ship is one of them)
VOYAGE_TAB = (0.05, 0.19, 0.45, 0.22)  # Deals > Voyage: the "Wavebound Voyage" sub-tab (left of My Treasures)
VOYAGE_BUTTON = (0.03, 0.92, 0.42, 0.97)  # ...bottom left: green "Claim All", then teal "Dispatch All"
VOYAGE_DURATION = (0.04, 0.83, 0.23, 0.865)  # ...first ship's "Duration 07:59:56" (above its Finish: never)
SHOP_NAV = (0.5, 0.95, 0.65, 1)  # bottom menu: "Shop"
SHOP_BOTTOM_TABS = (0, 0.93, 1, 1)  # Shop: bottom tabs Nomadic Merchant / Mystery / Arena / VIP...
MERCHANT_TIMER = (0.6, 0.14, 1, 0.2)  # Nomadic Merchant: "Refreshes in: 03:42:39"
MERCHANT_REFRESH = (0.6, 0.19, 1, 0.24)  # ...green "Free Refresh" (costs gems once the free ones are used: never)
MERCHANT_PRICES = [(x, y) for y in (1095, 1529) for x in (192, 540, 888)]  # centres of the 6 price bars (pixels)
COMPASS_BUTTON = (0.75, 0.65, 1, 0.8)  # world map, Q4 right: compass button -> Intel Mission
INTEL_HERO = (0, 0.12, 0.3, 0.26)  # Intel Mission: hero portrait (top left) while there's one to tap
CRUCIBLE_REMAINING = (0.25, 0.555, 0.65, 0.59)  # Truegold Crucible: "Remaining today: 7" (above the Refine button)
CRUCIBLE_REFINE = (0.3, 0.59, 0.7, 0.64)  # Truegold Crucible: teal "Refine" (7 a day, costs resources only)
CRUCIBLE_SUPER_X1 = (0.52, 0.83, 0.95, 0.89)  # ...teal "Super Refine x 1" (bottom right; "x N" is left: never)
INTEL_REFRESH = (0.2, 0.1, 0.8, 0.15)  # Intel Mission: "Refreshes In: 06:58:55" (the title OCRs as "tel Mission")
INTEL_MEAT = (875, 145, 1015, 200)  # Intel Mission: meat (stamina) number, top right (white on dark)
INTEL_MAP = (0, 0.18, 1, 0.75)  # Intel Mission: where mission pins can be
INTEL_VIEW = (0.2, 0.6, 0.8, 0.78)  # mission box: teal "View"
INTEL_ACTION = (0.25, 0.47, 0.75, 0.54)  # world map mission box: Rescue / Conquer / Attack (+ meat cost)
DEPLOY_PRESETS = (0, 0.09, 0.9, 0.16)  # Deploy: saved squad flags MO Viv ... M1
DEPLOY_TIME = (0.55, 0.9, 0.95, 0.935)  # Deploy: march time "00:00:10" above the Deploy button
DEPLOY_BUTTON = (0.55, 0.92, 0.97, 0.99)  # Deploy: teal "Deploy" (meat cost)
POPUP_EXIT = (0.1, 0.75, 0.9, 0.97)  # battle Rewards: "Tap anywhere to exit"
INTEL_MEAT_ICON = (840, 172)  # Intel Mission: the meat icon (NOT the green "+" right of it: buys)
GET_MORE_TITLE = (0.3, 0.18, 0.7, 0.23)  # stamina box: "Get More"
FEAST_BUTTON = (745, 850, 995, 940)  # Get More: Gourmet Feast's button (grey while "Next Supply" counts down)
BARRACKS_NAME = (0.3, 0.32, 0.7, 0.39)  # town, centred on the Barracks (side panel arrow): its name label
TRAIN_XI = (840, 1385, 985, 1545)  # training page: the tier XI portrait (rightmost; grey stone while locked)
TRAIN_TABS = {"Barracks": (202, 2290), "Stable": (540, 2290), "Range": (882, 2300)}  # training page, bottom tabs
TRAIN_TITLE = (0.2, 0.05, 0.8, 0.1)  # training page: "Apex Infantry", "Truegold Archers", ... (troop name)
TRAIN_BUTTON = (0.5, 0.86, 0.85, 0.9)  # teal "Train" (reads "Speedups" while training: never tapped)
TRAIN_QTY = (0.7, 0.8, 0.79, 0.82)  # quantity box (tap -> a text field with OK)
TRAIN_TIMER = (0.2, 0.75, 0.8, 0.78)  # while training: "Training  10:36:26" (the status panel)
TRAIN_QTY_FIELD = (0.8, 0.89, 0.95, 0.93)  # the quantity text field's "OK" (only while it is open)
QUIT_TEXT = (0.1, 0.38, 0.9, 0.48)  # the game's "Quit game?" prompt (Back on a main screen)
QUIT_CANCEL = (0.08, 0.5, 0.48, 0.58)  # ...its orange Cancel (left; Confirm on the right quits: never)
TAP_TO_CLOSE_REGION = (0, 0.5, 1, 1)  # a pop-up's "Tap to close" / "Tap anywhere to exit" (lower half)
RESOURCE_PACK_ENTER = (0.08, 0.6, 0.5, 0.66)  # launch after an update: "Enter Game" (orange; "Download Now" is right)
BANK_DAILY_BUTTON = (
    0.1,
    0.585,
    0.41,
    0.618,
)  # Deals > Bank: the Daily 5% box's button (Withdraw / Deposit / In Deposit)
BANK_DAILY_TIMER = (0.08, 0.42, 0.42, 0.45)  # Deals > Bank: the Daily 5% box's countdown (green bar above it)
BANK_DIALOG_DEPOSIT = (
    0.5,
    0.65,
    0.95,
    0.71,
)  # deposit dialog: teal "Deposit" (orange "TOP UP NOW" left of it = money: never)
MERCHANT_BUY_ITEM = (0.25, 0.41, 0.9, 0.46)  # merchant gem buy dialog: item name ("10 VIP XP")
MERCHANT_BUY_BUTTON = (0.28, 0.61, 0.72, 0.67)  # ...its orange gem-price button
PURCHASE_TEXT = (0.1, 0.47, 0.9, 0.52)  # gem "Purchase" pop-up: "Confirm to spend 19 gems to purchase this item?"
PURCHASE_DONT_SHOW = (
    297,
    1310,
    347,
    1360,
)  # ...its "Don't show this again today" checkbox (pixels; green tick when on)
PURCHASE_CONFIRM = (330, 1400, 750, 1500)  # ...its orange gem button (pixels)
MAIL_BUTTON = (0.8, 0.8, 1, 0.9)  # bottom right (town and world map): the mail envelope (templates/mail_button.png)
MAIL_TABS = {"Alliance": (336, 293), "System": (538, 293), "Reports": (745, 293)}  # Mail: the tabs with rewards
MAIL_CLAIM_ALL = (0.5, 0.95, 1, 1)  # Mail: "Read & Claim All" (bottom right; "Delete Read" left: never)
ALLIANCE_BUTTONS = (0, 0.3, 1, 0.85)  # Alliance screen: the button grid (War, Chests, ... Help). It moves
# up/down with the notice above it: buttons are found by their icons
CHEST_TABS = {"Loot Chest": (287, 711), "Alliance Gift": (793, 711)}  # Chests: the two tabs
CHEST_CLAIM_ALL = (0, 0.88, 1, 0.98)  # Chests: green "Claim All" (centre on Loot Chest, right on Alliance Gift)
BIG_CHEST = (360, 260, 720, 470)  # Chests: the big chest's lid (pixels); glows (lid open, light) when it can open
HELP_ALL = (0, 0.9, 1, 0.99)  # Alliance Help: teal "Help All" (gone when nobody needs help)
SEARCH_BUTTON = (
    0,
    0.65,
    0.3,
    0.85,
)  # world map, bottom left: magnifying glass -> search panel (templates/search_button.png)
SEARCH_ROW = (0, 0.71, 1, 0.81)  # search panel: the horizontal row Beasts / Terror / ... / Iron
SEARCH_LEVEL_LABEL = (600, 1910, 720, 1960)  # search panel: "Lv.8" above the level slider (pixels)
SEARCH_TICK = (255, 2110, 305, 2160)  # search panel: "Only search for full Resources" tick box (pixels)
SEARCH_GO = (540, 2240)  # search panel: teal "Search"
TILE_GATHER = (0.3, 0.48, 0.7, 0.53)  # found tile box: teal "Gather" (the "+" by Gathering Speed opens boosts: never)
HERO_MINUS = {
    1: (358, 586),
    2: (641, 586),
    3: (925, 586),
}  # formation page: the orange "-" of hero cards 1-3 (none: empty)
HERO_FACE = (165, 625, 345, 815)  # ...card 1's face (pixels): templates/gather_hero_<resource>.png
SAME_TARGET_CANCEL = (0.05, 0.58, 0.5, 0.66)  # "Other Troops are marching toward the same target": orange Cancel
MARCH_QUEUE = (0.05, 0.3, 0.55, 0.64)  # side panel > Wilderness: "March Queue" and its 6 rows
QUEUE_ROW_Y = 790  # ...first row starts here (pixels); one row every QUEUE_ROW_STEP
QUEUE_ROW_STEP = 110
MARCHING_TITLE = (0.02, 0.15, 0.35, 0.23)  # world map: the word "Marching" (no list = no march out)
MARCHING_COUNT = (290, 410, 385, 460)  # world map: "N/6" of "Marching N/6" (left, under the profile; pixels)
MARCH_ROW_Y = 515  # ...first march row's usual centre y (it moves: found by farming.first_row_y); each next row MARCH_ROW_STEP lower
MARCH_ROW_STEP = 90
MARCH_BADGE = (55, 8, 85, 32)  # ...a row's icon corner (x1, dy1, x2, dy2 from the row's y): white badge = secured
MARCH_RECALL_X = 328  # ...the row's teal return arrow (recall; "Returning" rows show a speed-up there: never)
RECALL_CONFIRM = (0.5, 0.58, 0.92, 0.66)  # "Recall squad?" box: teal Confirm (Cancel is left)
AUTO_JOIN_FLAG = (975, 2200)  # search panel with Terror chosen: the "Auto Join" flag, bottom right
AUTO_JOIN_TITLE = (0.25, 0.18, 0.75, 0.23)  # Auto-Join pop-up: its title
AUTO_JOIN_STOP = (110, 1860, 440, 1950)  # ...left button: orange "Stop" while it runs, grey when stopped
AUTO_JOIN_ENABLE = (540, 1860, 960, 1950)  # ...right button: teal "Enable" (stopped) / "Restart" (running)
AUTO_JOIN_LIMIT_TITLE = (0, 0.35, 1, 0.6)  # ...the "Queue Limit" header (the pop-up's layout moves with updates)
AUTO_JOIN_LIMIT_ROW = 111  # ...the slider row is this far below that header (px)
AUTO_JOIN_MINUS_X = 148  # ...its "-" (left end of the row)
AUTO_JOIN_PLUS_X = 725  # ...its "+" (right of the slider)
AUTO_JOIN_TRACK_X = (196, 676)  # ...the slider's track (between "-" and "+"): its teal handle moves along it
AUTO_JOIN_HANDLE = (477, 82)  # ...the handle's centre x at Queue Limit 4, and px per step (6: x ~641, 1: x ~231)
AUTO_JOIN_CLOSE_X = 1000  # ...its X: top right, level with the title
AUTO_JOIN_TYPES = (0.1, 0.5, 0.9, 0.8)  # ...the "Select type" rows: a rally name over "Team rewards claimed: X/Y"
AUTO_JOIN_TICK_X = 140  # ...each row's checkbox (left), its centre this far above the "claimed" line:
AUTO_JOIN_TICK_UP = 20
SEARCH_LEVEL_PLUS = (695, 1965, 765, 2035)  # search panel: the "+" right of the level slider (grey at the top level)
JOURNEY_SUPPLIES = (800, 173)  # Lostlands / Realm Journey crossroads: the supply counter (top, red dot)
JOURNEY_CLAIM = (0.65, 0.45, 0.92, 0.49)  # supply box: green "Claim" (grey "Next Supply" timer when not ready)
JOURNEY_CLOSE = (540, 2050)  # supply box: "Tap any blank space to close"
PET_TITLE = (0.1, 0.04, 0.6, 0.09)  # Pet Adventure: its title (top left)
PET_ALLY_TREASURE = (948, 2210)  # Pet Adventure: the Ally Treasure box (bottom right)
PET_BUTTON = (0.2, 0.9, 0.8, 0.98)  # Pet Adventure: "Claim All" (green) / "Hunt All" (teal), bottom centre
ALLY_TITLE = (0.25, 0.23, 0.75, 0.28)  # Ally Treasure pop-up: its title
ALLY_CLAIM_ALL = (0.2, 0.75, 0.8, 0.83)  # Ally Treasure pop-up: "Claim All" (gone once the day's claims are used)
ALLY_CLOSE = (1000, 598)  # Ally Treasure pop-up: its X
REWARDS_EXIT = (0, 0.9, 1, 0.97)  # a Rewards screen: "Tap anywhere to exit"
