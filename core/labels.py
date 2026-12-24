"""Plain names and one-line descriptions of every job, part and setting, for the Telegram messages.

jobs.toml and the code use names like pet_adventure / set_queue_limit; people read "Ally Treasure" / "Auto-Join
limit". A job, part or setting added later needs a line here too (telegram_bot's /edit only shows what's listed).
"""

JOBS = {
    "alliance_tech_contribution": ("Alliance tech", "Donates bread to the alliance tech (Covenant-Making)."),
    "arena": ("Arena", "Fights in the Arena once a day, just before the reset."),
    "bank": ("Bank", "Withdraws the Bank's Daily 5% box when its day is up, and deposits again."),
    "claim_rewards": ("Claim rewards", "Claims mail and alliance rewards and helps alliance members."),
    "collect_stamina": ("Collect stamina", "Takes the free Gourmet Feast meat (stamina)."),
    "conquest": ("Conquest", "Claims the Conquest idle income chest when it's ready."),
    "dailies": ("Dailies", "Collects the daily freebies (the parts below)."),
    "farming": ("Farming", "Sends marches to gather bread, wood, stone and iron."),
    "fountain": ("Fountain", "Collects the Fountain of Life water every 12 h."),
    "intel_mission": ("Intel missions", "Claims finished intel missions and starts new ones."),
    "journey_supplies": ("Journey supplies", "Claims the free journey supplies."),
    "online_rewards": ("Online rewards", "Opens the online reward chest whenever one is ready."),
    "pet_adventure": ("Ally Treasure", "Claims and shares the alliance's pet treasure chests."),
    "pet_hunt": ("Pet hunts", "Claims pet hunts and sends the pets out again until no attempts are left."),
    "recruit_heroes": ("Recruit heroes", "Uses the free hero recruits when their timers end."),
    "troops_training": ("Troops training", "Trains troops in every idle barracks, stable and range."),
    "voyage": ("Voyage event", "Claims and sends out the Wavebound Voyage ships while the event runs."),
}
PARTS = {
    "dailies": {
        "gems": ("Free gem chests", "The free chests in the Top-up Center."),
        "vip": ("VIP rewards", "The daily VIP XP chest and free VIP bundle."),
        "deals": ("Deals rewards", "Sign-in & Earn It and Hero Rally rewards."),
        "nomadic_merchant": ("Nomadic Merchant", "Buys the resource-priced boxes (and VIP XP with gems)."),
        "cassie_recruit": ("Cassie bubbles", "Taps Cassie's bubbles on the town buildings."),
        "truegold_crucible": ("Truegold Crucible", "The daily Truegold Crucible."),
    },
    "pet_adventure": {
        "ally_treasure": ("Claim treasure", "Claims the alliance's shared chests."),
        "my_shares": ("Share my chests", "Shares your own chests with the alliance."),
    },
    "claim_rewards": {
        "mail_rewards": ("Mail rewards", "Read & Claim All in the mail."),
        "alliance_rewards": ("Alliance chests", "Claims the Loot Chest and Alliance Gift chests."),
        "help_members": ("Help members", "Help All for alliance members' requests."),
    },
    "arena": {
        "pan_extra_intel_mission": ("Extra intel mission", "Picks up the extra intel missions first."),
        "arena": ("Arena fights", "Uses the day's Arena challenges."),
    },
    "farming": {
        "set_queue_limit": ("Auto-Join limit", "Sets Auto-Join's queue limit to the marches farming leaves free."),
        "recall_secured": ("Recall secured", "Recalls secured gathering marches when Secured marches is 0."),
        "gather": ("Gather", "Recalls and resends the gathering marches."),
    },
}
# Number settings: (section, key) -> (label, description, smallest allowed value)
SETTINGS = {
    ("settings", "retry_minutes"): ("Retry after (min)", "How long a failed job waits before it tries again.", 1),
    ("farming", "marches"): ("March slots", "How many march slots the account has.", 1),
    ("farming", "queues"): ("Gathering marches", "How many of them farming sends out.", 0),
    ("farming", "secured"): ("Secured marches", "Marches kept for secured gathering (sent by hand).", 0),
    ("troops_training.quantity", "Barracks"): ("Barracks troops", "Troops per training. 0 skips it.", 0),
    ("troops_training.quantity", "Stable"): ("Stable troops", "Troops per training. 0 skips it.", 0),
    ("troops_training.quantity", "Range"): ("Range troops", "Troops per training. 0 skips it.", 0),
}


def label(job: str) -> str:
    """pet_adventure -> Ally Treasure; a job not listed: troops_training -> Troops training."""
    return JOBS.get(job, (job.replace("_", " ").capitalize(), ""))[0]
