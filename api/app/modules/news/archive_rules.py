"""
archive_rules.py (news) - read a Bangladeshi news headline (English OR Bangla) and find:
  - the CRIME TYPE (in English): murder, rape, kidnapping, snatching, robbery, burglary, theft, drugs,
    trafficking, smuggling, fraud, extortion, arson, assault
  - the PLACE (in English): one of Bangladesh's 64 districts, plus the thana when it is one of Dhaka's

Plain keyword rules (no AI), so every result can be explained. Bangla words are matched as parts of words,
because Bangla adds endings to place names ("সিলেটে" = in Sylhet, "ঢাকায়" = in Dhaka).
Used by scripts/news_archive.py to build the CSV of crimes reported in the news.
"""
import re

# ---------------------------------------------------------------- crime types (first match wins)
CRIME_RULES: list[tuple[str, str, list[str]]] = [
    # (type, English pattern, Bangla words)
    # links drop small words, so "hacked to death" can arrive as "hacked death"
    ("murder", r"\bmurder|\bkilled\b|\bkills?\b|\b(?:stabbed|hacked|beaten|bludgeoned|strangled|shot)(?: to)? death|\bslain\b|\bhomicide|\bbody (?:found|recovered)",
     ["হত্যা", "খুন", "কুপিয়ে", "পিটিয়ে মেরে", "লাশ উদ্ধার", "নিহত"]),
    ("rape", r"\brap(?:e|ed|ist)\b|\bgang-?rape|\bsexual(?:ly)? assault", ["ধর্ষণ", "ধর্ষক", "ধর্ষিত"]),
    ("kidnapping", r"\bkidnap|\babduct|\bhostage", ["অপহরণ", "অপহৃত", "জিম্মি"]),
    ("snatching", r"\bsnatch|\bmugg", ["ছিনতাই"]),
    ("robbery", r"\brobber|\brobbed\b|\bdacoit|\bloot", ["ডাকাতি", "ডাকাত", "লুট"]),
    ("burglary", r"\bburglar|\bbreak-?in\b|\bbroke into\b", ["সিঁধ"]),
    ("drugs", r"\byaba\b|\bdrugs?\b|\bnarcotic|\bheroin|\bphensedyl|\bcannabis|\bganja\b|\bmeth\b|\bcrystal meth",
     ["ইয়াবা", "মাদক", "হেরোইন", "ফেনসিডিল", "গাঁজা"]),
    ("trafficking", r"\btraffick", ["মানব পাচার", "পাচারকারী"]),
    ("smuggling", r"\bsmuggl|\bcontraband", ["চোরাচালান"]),
    # after smuggling, because "চোর" (thief) is also the start of "চোরাচালান" (smuggling)
    ("theft", r"\btheft|\bthie(?:f|ves)\b|\bstole\b|\bstolen\b|\bpickpocket", ["চুরি", "চোর"]),
    ("fraud", r"\bfraud|\bscam|\bswindl|\bembezzl|\bforg(?:ed|ery)\b|\bcheat", ["প্রতারণা", "প্রতারক", "জালিয়াতি", "আত্মসাৎ", "ভুয়া"]),
    ("extortion", r"\bextort", ["চাঁদাবাজি", "চাঁদা দাবি"]),
    ("explosives", r"\bcrude bombs?\b|\bpetrol bombs?\b|\bcocktails?\b|\bied\b|\bbomb (?:attack|blast|explosion)",
     ["ককটেল", "পেট্রলবোমা", "হাতবোমা", "বোমা বিস্ফোরণ"]),
    ("arson", r"\barson|\btorch(?:ed)?\b|\bset (?:on )?fire|\bset ablaze",
     ["অগ্নিসংযোগ", "আগুন ধরিয়ে", "আগুন দেওয়া", "আগুন দিয়ে", "আগুন দেয়", "বাসে আগুন"]),
    ("assault", r"\bassault|\battack(?:ed|s)?\b|\bbeaten\b|\bstabbed\b|\bhacked\b|\bclash", ["হামলা", "মারধর", "ছুরিকাঘাত", "সংঘর্ষ"]),
]
# Deaths that are not crimes: "killed" in these stories is an accident, so "murder" must not be chosen
ACCIDENT = r"\b(crash|accident|collision|collide|capsiz\w*|drown\w*|electrocut\w*|lightning|landslide|collapse\w*|blast|explosion|" \
           r"fire|flood\w*|storm|truck|bus|train|road)\b|দুর্ঘটনা|বজ্রপাত|পানিতে ডুবে|বিদ্যুৎস্পৃষ্ট|ধসে|বিস্ফোরণে"

# ---------------------------------------------------------------- places
# The 64 districts: English name (and other spellings), Bangla name
DISTRICTS: list[tuple[str, list[str], str]] = [
    ("Dhaka", ["dhaka"], "ঢাকা"), ("Gazipur", ["gazipur", "tongi"], "গাজীপুর"), ("Narayanganj", ["narayanganj"], "নারায়ণগঞ্জ"),
    ("Narsingdi", ["narsingdi"], "নরসিংদী"), ("Munshiganj", ["munshiganj"], "মুন্সিগঞ্জ"), ("Manikganj", ["manikganj"], "মানিকগঞ্জ"),
    ("Tangail", ["tangail"], "টাঙ্গাইল"), ("Kishoreganj", ["kishoreganj"], "কিশোরগঞ্জ"), ("Faridpur", ["faridpur"], "ফরিদপুর"),
    ("Rajbari", ["rajbari"], "রাজবাড়ী"), ("Gopalganj", ["gopalganj"], "গোপালগঞ্জ"), ("Madaripur", ["madaripur"], "মাদারীপুর"),
    ("Shariatpur", ["shariatpur"], "শরীয়তপুর"), ("Chattogram", ["chattogram", "chittagong", "ctg"], "চট্টগ্রাম"),
    ("Cox's Bazar", ["cox's bazar", "coxs bazar", "cox s bazar", "cox bazar"], "কক্সবাজার"), ("Cumilla", ["cumilla", "comilla"], "কুমিল্লা"),
    ("Feni", ["feni"], "ফেনী"), ("Noakhali", ["noakhali"], "নোয়াখালী"), ("Lakshmipur", ["lakshmipur", "laxmipur"], "লক্ষ্মীপুর"),
    ("Chandpur", ["chandpur"], "চাঁদপুর"), ("Brahmanbaria", ["brahmanbaria"], "ব্রাহ্মণবাড়িয়া"), ("Rangamati", ["rangamati"], "রাঙামাটি"),
    ("Khagrachhari", ["khagrachhari", "khagrachari"], "খাগড়াছড়ি"), ("Bandarban", ["bandarban"], "বান্দরবান"),
    ("Sylhet", ["sylhet"], "সিলেট"), ("Moulvibazar", ["moulvibazar"], "মৌলভীবাজার"), ("Habiganj", ["habiganj"], "হবিগঞ্জ"),
    ("Sunamganj", ["sunamganj"], "সুনামগঞ্জ"), ("Khulna", ["khulna"], "খুলনা"), ("Jashore", ["jashore", "jessore"], "যশোর"),
    ("Satkhira", ["satkhira"], "সাতক্ষীরা"), ("Bagerhat", ["bagerhat"], "বাগেরহাট"), ("Narail", ["narail"], "নড়াইল"),
    ("Magura", ["magura"], "মাগুরা"), ("Jhenaidah", ["jhenaidah", "jhenidah"], "ঝিনাইদহ"), ("Kushtia", ["kushtia"], "কুষ্টিয়া"),
    ("Chuadanga", ["chuadanga"], "চুয়াডাঙ্গা"), ("Meherpur", ["meherpur"], "মেহেরপুর"), ("Rajshahi", ["rajshahi"], "রাজশাহী"),
    ("Natore", ["natore"], "নাটোর"), ("Naogaon", ["naogaon"], "নওগাঁ"), ("Chapainawabganj", ["chapainawabganj", "chapai nawabganj"], "চাঁপাইনবাবগঞ্জ"),
    ("Pabna", ["pabna"], "পাবনা"), ("Sirajganj", ["sirajganj"], "সিরাজগঞ্জ"), ("Bogura", ["bogura", "bogra"], "বগুড়া"),
    ("Joypurhat", ["joypurhat"], "জয়পুরহাট"), ("Rangpur", ["rangpur"], "রংপুর"), ("Dinajpur", ["dinajpur"], "দিনাজপুর"),
    ("Thakurgaon", ["thakurgaon"], "ঠাকুরগাঁও"), ("Panchagarh", ["panchagarh"], "পঞ্চগড়"), ("Nilphamari", ["nilphamari"], "নীলফামারী"),
    ("Lalmonirhat", ["lalmonirhat"], "লালমনিরহাট"), ("Kurigram", ["kurigram"], "কুড়িগ্রাম"), ("Gaibandha", ["gaibandha"], "গাইবান্ধা"),
    ("Mymensingh", ["mymensingh"], "ময়মনসিংহ"), ("Jamalpur", ["jamalpur"], "জামালপুর"), ("Sherpur", ["sherpur"], "শেরপুর"),
    ("Netrokona", ["netrokona", "netrakona"], "নেত্রকোনা"), ("Barishal", ["barishal", "barisal"], "বরিশাল"),
    ("Patuakhali", ["patuakhali"], "পটুয়াখালী"), ("Pirojpur", ["pirojpur"], "পিরোজপুর"), ("Jhalokati", ["jhalokati", "jhalakathi"], "ঝালকাঠি"),
    ("Bhola", ["bhola"], "ভোলা"), ("Barguna", ["barguna"], "বরগুনা"),
]
CAPITAL = r"\bcapital\b|রাজধানী"
# Dhaka thana names also used for places in other cities: they count only when nothing else points elsewhere
AMBIGUOUS_THANAS = {"Kotwali", "New Market", "Cantonment", "Biman Bandar"}


def _english_hit(word: str, text: str) -> int | None:
    m = re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text)
    return m.start() if m else None


# Bangla is often spelled with either the long or the short vowel sign ("যাত্রাবাড়ী" / "যাত্রাবাড়ি"),
# and some letters have two forms; both sides are made the same before comparing
_BANGLA_SAME = str.maketrans({"ী": "ি", "ূ": "ু"})


def _bangla_plain(text: str) -> str:
    return text.replace("ড়", "ড়").replace("ঢ়", "ঢ়").replace("য়", "য়").translate(_BANGLA_SAME)


def _bangla_hit(word: str, text: str) -> int | None:
    i = _bangla_plain(text).find(_bangla_plain(word)) if word else -1
    return i if i >= 0 else None


def crime_type(text: str) -> str | None:
    text = text.replace("আত্মহত্যা", "")  # suicide is not a crime here (it contains "হত্যা", killing)
    lowered = text.lower()
    accident = re.search(ACCIDENT, lowered)
    for kind, pattern, bangla in CRIME_RULES:
        if kind == "murder" and accident and not re.search(r"\bmurder|হত্যা|খুন", lowered):
            continue  # "3 killed in bus crash" is an accident, not a murder
        if re.search(pattern, lowered) or any(word in text for word in bangla):
            return kind
    return None


def find_place(text: str, thanas: list[tuple[str, str]], aliases: dict[str, str]) -> tuple[str, str] | None:
    """(district, thana) of the first place named. thana is "" outside Dhaka city or when unknown."""
    lowered = text.lower()
    hits: list[tuple[int, str, str]] = []  # (position, district, thana)
    for name, spellings, bangla in DISTRICTS:
        for spelling in spellings:
            pos = _english_hit(spelling, lowered)
            if pos is not None:
                hits.append((pos, name, ""))
        pos = _bangla_hit(bangla, text)
        if pos is not None:
            hits.append((pos, name, ""))
    for name_en, name_bn in thanas:
        for pos in (_english_hit(name_en.lower(), lowered), _bangla_hit(name_bn, text) if len(name_bn) > 2 else None):
            if pos is not None:
                hits.append((pos, "Dhaka", name_en))
    for alias, thana in aliases.items():
        pos = _english_hit(alias, lowered)
        if pos is not None:
            hits.append((pos, "Dhaka", thana))
    capital = re.search(CAPITAL, lowered)
    if capital:
        hits.append((capital.start(), "Dhaka", ""))
    if not hits:
        return None
    other_districts = {d for _, d, t in hits if d != "Dhaka"}
    usable = [h for h in hits if not (h[2] in AMBIGUOUS_THANAS and (other_districts or not re.search(r"dhaka|capital|ঢাকা|রাজধানী", lowered)))]
    if not usable:
        return None
    pos, district, thana = min(usable, key=lambda h: (h[0], h[2] == ""))  # earliest; a thana beats "Dhaka" at the same spot
    if district == "Dhaka" and not thana:  # "Dhaka" first, but a Dhaka thana named later says where in Dhaka
        thana = next((t for _, d, t in sorted(usable) if d == "Dhaka" and t), "")
    return district, thana
