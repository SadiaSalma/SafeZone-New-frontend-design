"""
extract.py (news) - decide whether one news story is a THEFT in DHAKA, and find its thana and theft type.

Simple, explainable keyword rules (no AI), so anyone can read why a story was kept:

  1. It must be about a theft: words like "snatch", "stole", "theft", "pickpocket", "burglary", "mugging",
     "robbery" (or the Bangla চুরি / ছিনতাই). Otherwise it is skipped.
  2. It must name one of SafeZone's 41 Dhaka thanas (or a well-known place inside one, e.g. "Farmgate"
     -> Tejgaon). The headline is searched first, then the summary, then the story text.
  3. It must really be in Dhaka: a headline that names another district (e.g. "Habiganj") is skipped,
     and "Kotwali" (a thana name used in many cities) only counts when the story also says "Dhaka".

Only the RESULT is kept (thana, theft type, where it was found); the story text itself is never stored.
"""
import re

# Theft words -> SafeZone theft type. The first rule that matches wins, so the specific ones come first.
THEFT_RULES: list[tuple[str, str]] = [
    (r"\bpickpocket", "pickpocket"),
    # Snatchers in Dhaka often ride motorbikes or sit in a CNG, so what was TAKEN is checked first
    (r"\b(phone|mobile|smartphone|handset)s?\b.{0,40}\b(snatch|stole|stolen)|\b(snatch|stole|stolen)\w*\b.{0,40}\b(phone|mobile|handset)", "phone_snatching"),
    (r"\b(bag|purse|handbag|vanity bag)s?\b.{0,40}\b(snatch|stole|stolen)|\bsnatch\w*\b.{0,40}\b(bag|purse)", "bag_snatching"),
    (r"\bburglar|\bbreak-?in\b|\bbroke into\b|\bhouse theft|\bhome theft", "burglary"),
    (r"\bshop\b.{0,40}\b(theft|stole|looted)|\bshoplift", "shop_theft"),
    (r"\b(motorbike|motorcycle)s?\b.{0,30}\b(stolen|theft|lifted)\b|\b(stole|stolen|theft of)\b.{0,30}\b(motorbike|motorcycle)", "motorbike_theft"),
    (r"\bbicycles?\b.{0,30}\b(stolen|theft|lifted)\b|\b(stole|stolen|theft of)\b.{0,30}\bbicycle", "bicycle_theft"),
    (r"\b(cng|auto-?rickshaw)s?\b.{0,30}\b(stolen|theft|lifted)\b|\b(stole|stolen|theft of)\b.{0,30}\b(cng|auto-?rickshaw)", "cng_theft"),
    (r"\b(car|private car|microbus)s?\b.{0,30}\b(stolen|theft|lifted)\b|\bcar thie", "car_theft"),
    (r"\bsnatch|\bmugg|\brobbery|\brobbed|\bdacoity|\btheft|\bthie(f|ves)\b|\bstole\b|\bstolen\b|\blooted|চুরি|ছিনতাই|ডাকাতি", "other"),
]

# Places people name in the news that sit inside one of SafeZone's thanas (only certain ones)
PLACE_ALIASES: dict[str, str] = {
    "farmgate": "Tejgaon", "karwan bazar": "Tejgaon", "kawran bazar": "Tejgaon",
    "shahbag": "Shahbagh", "banani": "Gulshan", "baridhara": "Gulshan",
    "dhaka airport": "Biman Bandar", "shahjalal international airport": "Biman Bandar",
    "darussalam": "Darus Salam", "kamrangirchar": "Kamrangir Char", "chawkbazar": "Chak Bazar",
    "chowkbazar": "Chak Bazar", "uttarkhan": "Uttar Khan", "dakkhinkhan": "Dakshinkhan",
    "kadamtoli": "Kadamtali", "tejgaon industrial": "Tejgaon Ind. Area", "sher-e-bangla nagar": "Sher-e-bangla Nagar",
    "agargaon": "Sher-e-bangla Nagar", "sadarghat": "Sutrapur", "new market": "New Market", "nilkhet": "New Market",
}

# Names shared with other cities: they count only if the story also says "Dhaka"
NEEDS_DHAKA = {"Kotwali"}

# Districts outside Dhaka city: a headline naming one of these (and no Dhaka thana) is not a Dhaka story
OTHER_PLACES = [
    "chattogram", "chittagong", "narayanganj", "gazipur", "savar", "keraniganj", "tongi", "cumilla", "comilla",
    "sylhet", "khulna", "rajshahi", "barishal", "barisal", "rangpur", "mymensingh", "habiganj", "sunamganj",
    "moulvibazar", "brahmanbaria", "noakhali", "feni", "lakshmipur", "chandpur", "cox's bazar", "bandarban",
    "rangamati", "khagrachhari", "jessore", "jashore", "kushtia", "satkhira", "bagerhat", "jhenaidah",
    "magura", "narail", "chuadanga", "meherpur", "bogura", "bogra", "pabna", "sirajganj", "natore", "naogaon",
    "chapainawabganj", "joypurhat", "dinajpur", "thakurgaon", "panchagarh", "nilphamari", "lalmonirhat",
    "kurigram", "gaibandha", "jamalpur", "sherpur", "netrokona", "kishoreganj", "tangail", "manikganj",
    "munshiganj", "narsingdi", "faridpur", "rajbari", "madaripur", "gopalganj", "shariatpur", "patuakhali",
    "pirojpur", "jhalokati", "bhola", "barguna",
]


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def theft_type(text: str) -> str | None:
    """The SafeZone theft type a story is about, or None if it is not about a theft."""
    lowered = text.lower()
    for pattern, kind in THEFT_RULES:
        if re.search(pattern, lowered):
            return kind
    return None


def _find_thana(text: str, thanas: list[str]) -> str | None:
    """The first thana (or alias) named in this text, by position. Whole words only."""
    lowered = text.lower()
    best: tuple[int, str] | None = None
    names = {name.lower(): name for name in thanas} | {alias: target for alias, target in PLACE_ALIASES.items() if target in thanas}
    for word, thana in names.items():
        match = re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", lowered)
        if match and (best is None or match.start() < best[0]):
            best = (match.start(), thana)
    return best[1] if best else None


def analyse(title: str, summary: str, text: str, thanas: list[str]) -> dict | None:
    """Look at one story. Returns {"theft_type", "thana", "found_in"} for a Dhaka theft, else None."""
    title, summary, text = _plain(title), _plain(summary), _plain(text)
    everything = f"{title} {summary} {text}"
    kind = theft_type(f"{title} {summary}") or theft_type(text)
    if not kind:
        return None

    for found_in, part in (("headline", title), ("summary", summary), ("story", text)):
        thana = _find_thana(part, thanas)
        if thana:
            break
    else:
        return None

    says_dhaka = bool(re.search(r"\b(dhaka|capital)\b|ঢাকা", everything.lower()))
    if thana in NEEDS_DHAKA and not says_dhaka:
        return None
    headline_elsewhere = any(re.search(rf"\b{re.escape(place)}\b", title.lower()) for place in OTHER_PLACES)
    if headline_elsewhere and found_in != "headline":
        return None  # e.g. "Robbery in Habiganj ..." that mentions a Dhaka place further down
    if found_in == "story" and not says_dhaka:
        return None  # a thana name deep in the text alone is too weak
    return {"theft_type": kind, "thana": thana, "found_in": found_in}
