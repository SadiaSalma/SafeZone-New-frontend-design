"""
text.py (alerts) - Task 20: writing the alert from a FIXED template (FR-16).

What goes in: what kind of theft, WHERE (the place the victim wrote in the report - "Sector 6, Road 6" -
plus the thana and ward), WHEN (the exact time, Dhaka time) and one piece of safety advice for that kind of theft.
Never the victim, the GD or the stolen items' details (privacy.py still checks for those).

Example (the report's landmark was "Sector 6, Road 6"):
  EN: "SafeZone alert: Phone snatching at Sector 6, Road 6, Uttara (Ward 1) today at 11:20 PM.
       Keep your phone out of sight near the road. Verified with a police GD."
  BN: "সেফজোন সতর্কবার্তা: আজ রাত ১১টা ২০ মিনিটে উত্তরা (ওয়ার্ড ১) এলাকায় (Sector 6, Road 6) ফোন ছিনতাইয়ের ঘটনা ঘটেছে।
       রাস্তার পাশে ফোন হাতে রাখবেন না। পুলিশের জিডি দিয়ে যাচাই করা।"
  Without a landmark: "... Phone snatching near Uttara (Ward 1) today at 11:20 PM. ..."
"""
from datetime import datetime, timedelta, timezone

from app.db import get_db
from app.modules.reports.schemas import THEFT_LABELS

DHAKA = timezone(timedelta(hours=6))
BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

# How each theft reads in a Bangla sentence ("... এলাকায় ফোন ছিনতাইয়ের ঘটনা ঘটেছে।")
EVENT_BN = {
    "phone_snatching": "ফোন ছিনতাইয়ের ঘটনা ঘটেছে", "bag_snatching": "ব্যাগ ছিনতাইয়ের ঘটনা ঘটেছে",
    "pickpocket": "পকেটমারের ঘটনা ঘটেছে", "motorbike_theft": "মোটরসাইকেল চুরি হয়েছে",
    "bicycle_theft": "সাইকেল চুরি হয়েছে", "car_theft": "গাড়ি চুরি হয়েছে", "cng_theft": "সিএনজি অটোরিকশা চুরি হয়েছে",
    "burglary": "বাসায় চুরির ঘটনা ঘটেছে", "shop_theft": "দোকানে চুরির ঘটনা ঘটেছে", "other": "চুরির ঘটনা ঘটেছে",
}

ADVICE = {  # (English, Bangla) - one short tip per theft type
    "phone_snatching": ("Keep your phone out of sight near the road.", "রাস্তার পাশে ফোন হাতে রাখবেন না।"),
    "bag_snatching": ("Hold your bag on the side away from the road.", "ব্যাগ রাস্তার উল্টো দিকে শক্ত করে ধরুন।"),
    "pickpocket": ("Keep your wallet in a front pocket in crowds.", "ভিড়ে মানিব্যাগ সামনের পকেটে রাখুন।"),
    "motorbike_theft": ("Use a disc lock and park in a guarded place.", "ডিস্ক লক ব্যবহার করুন, পাহারা আছে এমন জায়গায় রাখুন।"),
    "bicycle_theft": ("Lock your bicycle to something fixed.", "সাইকেল কোনো স্থির জিনিসের সাথে তালা দিন।"),
    "car_theft": ("Park in a guarded place and lock the steering.", "পাহারা আছে এমন জায়গায় গাড়ি রাখুন, স্টিয়ারিং লক করুন।"),
    "cng_theft": ("Never leave the CNG unattended with the key inside.", "চাবি রেখে সিএনজি একা ফেলে যাবেন না।"),
    "burglary": ("Check your doors and window grills tonight.", "আজ রাতে দরজা ও জানালার গ্রিল ভালো করে দেখুন।"),
    "shop_theft": ("Keep valuables away from the counter edge.", "দামি জিনিস কাউন্টারের কিনারা থেকে দূরে রাখুন।"),
    "other": ("Stay alert and keep valuables out of sight.", "সতর্ক থাকুন, দামি জিনিস লুকিয়ে রাখুন।"),
}


def _time_words(when: datetime) -> tuple[str, str]:
    """'11:20 PM' / 'রাত ১১টা ২০ মিনিটে' ('11 PM' / 'রাত ১১টায়' on the hour) - the exact time in Dhaka time."""
    local = when.astimezone(DHAKA)
    hour12 = local.hour % 12 or 12
    ampm = "AM" if local.hour < 12 else "PM"
    en = f"{hour12}:{local.minute:02d} {ampm}" if local.minute else f"{hour12} {ampm}"
    part = ("ভোর" if 4 <= local.hour < 6 else "সকাল" if local.hour < 12 else "দুপুর" if local.hour < 15
            else "বিকেল" if local.hour < 18 else "সন্ধ্যা" if local.hour < 20 else "রাত") if local.hour >= 4 else "রাত"
    hour_bn = str(hour12).translate(BN_DIGITS)
    bn = f"{part} {hour_bn}টা {str(local.minute).translate(BN_DIGITS)} মিনিটে" if local.minute else f"{part} {hour_bn}টায়"
    return en, bn


def _landmark(report: dict) -> str:
    """The place the victim wrote in the report ("Sector 6, Road 6"), tidied: no end full stop, at most 120 letters."""
    return " ".join((report.get("landmark") or "").split()).rstrip(".,;:- ")[:120]


def _day_words(when: datetime, now: datetime) -> tuple[str, str]:
    days = (now.astimezone(DHAKA).date() - when.astimezone(DHAKA).date()).days
    if days == 0:
        return "today", "আজ"
    if days == 1:
        return "yesterday", "গতকাল"
    date = when.astimezone(DHAKA)
    return f"on {date.day} {date:%b}", f"{str(date.day).translate(BN_DIGITS)} তারিখ"


def template(report: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    db = get_db()
    thana = db.areas.find_one({"_id": report.get("thana_id")}, {"name_en": 1, "name_bn": 1}) or {}
    ward = db.areas.find_one({"_id": report.get("ward_id")}, {"name_en": 1, "name_bn": 1}) or {}
    theft_en = THEFT_LABELS[report["theft_type"]][0]
    time_en, time_bn = _time_words(report["occurred_at"])
    day_en, day_bn = _day_words(report["occurred_at"], now)
    tip_en, tip_bn = ADVICE[report["theft_type"]]

    area_en = thana.get("name_en", "Dhaka") + (f" ({ward['name_en']})" if ward else "")
    area_bn = (thana.get("name_bn") or thana.get("name_en", "ঢাকা")) + (f" ({ward.get('name_bn') or ward['name_en']})" if ward else "")
    landmark = _landmark(report)
    if not landmark:
        where_en, where_bn = f"near {area_en}", f"{area_bn} এলাকায়"
    elif landmark.lower().startswith(("near ", "at ", "in ", "on ", "beside ", "opposite ", "behind ", "inside ")):
        where_en, where_bn = f"{landmark}, {area_en}", f"{area_bn} এলাকায় ({landmark})"
    else:
        where_en, where_bn = f"at {landmark}, {area_en}", f"{area_bn} এলাকায় ({landmark})"
    return {
        "text_en": f"SafeZone alert: {theft_en} {where_en} {day_en} at {time_en}. {tip_en} Verified with a police GD.",
        "text_bn": f"সেফজোন সতর্কবার্তা: {day_bn} {time_bn} {where_bn} {EVENT_BN[report['theft_type']]}। {tip_bn} পুলিশের জিডি দিয়ে যাচাই করা।",
    }
