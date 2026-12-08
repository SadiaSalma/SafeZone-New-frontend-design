"""
news_figures.py (crime) - monthly crime figures per thana, COUNTED from our Dhaka newspaper crime dataset.

The Crime statistics page (danger map, top 10, pie chart) adds up monthly figures per area and category
(crime_stats). Those figures now come from the news dataset instead of made-up sample numbers:

    1. build(csv)  reads SafeZone_Dhaka_crimes_MERGED_real_and_synthetic_time.csv (3,010 Dhaka crime reports,
                   2013-2026) and counts reports per thana, crime category and month -> data/news_crime_figures.json
                   (totals only: no headlines, names or links)
    2. load(db)    puts those totals into crime_stats, with a source that says exactly what they are

Counting rules (honest, nothing invented):
  - month = the crime's REAL date from the article; if the article gave none, the publication date
    (never a simulated date). Rows with no known date at all (105 rows from 2014) are left out.
  - thana = the dataset's safezone_area_code. Reports that name only "Dhaka" are left out (no area to colour).
  - the same crime in two newspapers (same thana + category + real date) is counted ONCE.
  - every crime report counts, whatever the time quality: times don't matter for monthly figures.
These are crimes REPORTED IN NEWSPAPERS: newspapers cover only some crimes, so they are not police statistics.
"""
import csv
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from pymongo import InsertOne
from pymongo.database import Database

from app.db import get_db

FIGURES_FILE = Path(__file__).resolve().parents[3] / "data" / "news_crime_figures.json"

# dataset label (crime_type_original) -> SafeZone crime category key (see admin.DEFAULT_CATEGORIES)
CATEGORY = {
    "murder": "murder", "rape": "rape", "kidnapping": "kidnapping",
    "robbery": "robbery",
    "snatching / mugging": "snatching", "snatching": "snatching", "mugging": "snatching",
    "burglary": "burglary", "theft": "theft",
    "assault": "assault", "assault on police": "assault",
    "arson": "arson", "explosives": "arson",
    "drugs": "drugs", "smuggling": "drugs",
    "extortion": "other", "fraud": "other", "trafficking": "other",
    "vehicle theft": "vehicle_theft",  # or motorbike_theft, decided from the headline below
}
MOTORBIKE = re.compile(r"motor ?cycle|motor ?bike|\bbikes?\b|মোটরসাইকেল|মোটর সাইকেল|বাইক", re.I)


def source_text(newspapers: list[str], years: tuple[int, int]) -> str:
    return (f"Crimes reported in Dhaka newspapers {years[0]}-{years[1]} ({', '.join(newspapers)}), "
            "counted by SafeZone per thana and month - newspaper reports, not official police statistics")


def category_of(row: dict) -> str:
    key = CATEGORY[row["crime_type_original"].strip()]
    if key == "vehicle_theft" and MOTORBIKE.search(f"{row['headline']} {row.get('summary_en', '')}"):
        return "motorbike_theft"
    return key


def build(csv_path: str | Path, out: Path = FIGURES_FILE) -> dict:
    """Count the dataset into monthly totals per thana and category, and save them as JSON."""
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig")))
    skipped = Counter()
    counts: Counter = Counter()
    seen_duplicates: set = set()
    newspapers: Counter = Counter()
    for r in rows:
        if not r["safezone_area_code"]:
            skipped["no thana (only 'Dhaka')"] += 1
            continue
        if r["date_quality"] == "real":
            day = r["Incident_Date"]          # the crime's date, read from the article
        elif r["date"]:
            day = r["date"]                   # publication date (real), when the article gave no crime date
        else:
            skipped["no known date"] += 1
            continue
        cat = category_of(r)
        if r["possible_duplicate"] != "FALSE":
            key = (r["safezone_area_code"], cat, r["Incident_Date"])
            if key in seen_duplicates:
                skipped["same crime in another newspaper"] += 1
                continue
            seen_duplicates.add(key)
        counts[(r["safezone_area_code"], cat, day[:7])] += 1
        newspapers[r["newspaper"]] += 1
    months = sorted({m for _, _, m in counts})
    years = (int(months[0][:4]), int(months[-1][:4]))
    data = {
        "about": "Monthly crime counts per Dhaka thana, counted from newspaper crime reports. Totals only. "
                 "Made by app/modules/crime/news_figures.py from " + Path(csv_path).name,
        "made": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "source": source_text([n for n, _ in newspapers.most_common()], years),
        "rows_in_dataset": len(rows),
        "reports_counted": sum(counts.values()),
        "left_out": dict(skipped),
        "figures": [{"area": a, "category": c, "month": m, "count": n} for (a, c, m), n in sorted(counts.items())],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    return data


def load(db: Database | None = None, path: Path = FIGURES_FILE) -> dict:
    """Replace the news figures in crime_stats with the ones in the JSON file. Figures an admin typed in
    (any other source) are never changed: where both exist for the same cell, the admin's figure stays."""
    db = db if db is not None else get_db()
    if not path.exists():
        return {"loaded": 0, "missing_file": str(path)}
    data = json.loads(path.read_text(encoding="utf-8"))
    source = data["source"]
    areas = {a["code"]: a["_id"] for a in db.areas.find({"type": "thana"}, {"code": 1})}
    cats = {c["key"]: c["_id"] for c in db.crime_categories.find({}, {"key": 1})}
    removed = db.crime_stats.delete_many({"source": source}).deleted_count
    admin_cells = {(s["area_id"], s["category_id"], s["month"]) for s in db.crime_stats.find({}, {"area_id": 1, "category_id": 1, "month": 1})}
    now = datetime.now(timezone.utc)
    ops, unknown = [], Counter()
    for f in data["figures"]:
        if f["area"] not in areas or f["category"] not in cats:
            unknown[f["area"] if f["area"] not in areas else f["category"]] += f["count"]
            continue
        year, month = map(int, f["month"].split("-"))
        cell = (areas[f["area"]], cats[f["category"]], datetime(year, month, 1, tzinfo=timezone.utc))
        if cell in admin_cells:
            continue
        ops.append(InsertOne({"area_id": cell[0], "category_id": cell[1], "month": cell[2], "count": f["count"],
                              "source": source, "updated_at": now}))
    if ops:
        db.crime_stats.bulk_write(ops, ordered=False)
    return {"loaded": len(ops), "replaced": removed, "reports": data["reports_counted"], "not_matched": dict(unknown)}
