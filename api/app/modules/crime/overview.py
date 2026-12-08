"""
overview.py (crime) - Task 28: the danger score, levels and top 10 (FR-23, design doc 5.8, Design Revisions R6).

Danger score of an area, for the chosen months and category:

    score = sum over categories of (figure x category weight)  /  area size in km²

Dividing by km² is fair: a big thana naturally has more crime than a tiny one (R6).
A "total" mode (no division) is kept for people who want the raw numbers.

Thanas and wards are ranked SEPARATELY (mixing them would count each crime twice - R6).

Levels are RELATIVE (by rank, among areas that have figures):
    top 10% -> Very high, next 20% -> High, next 30% -> Medium, the rest -> Low
    no figures in the period -> No data
"Very high" therefore means "among the highest in Dhaka", not "above a safe limit".

WARDS (added 8 Dec 2026): newspapers name the thana, never the ward, so wards have no figures of their own.
A ward without its own figures gets an ESTIMATE from the thana(s) it lies in: the same crimes per km²
(the average of its thanas when it touches more than one), times the ward's size for the "total" view.
Such rows say "estimated": true and name the thana(s), so the page never shows them as counted figures.
A ward an admin typed real figures for keeps those.
A ward whose thana(s) had NO crimes in the news in the period (while other thanas did) is not left empty:
it shows the true count, 0, at the Low level, with "zero": true and its thana(s) named.
"""
from datetime import datetime, timezone

from app.db import get_db
from app.errors import AppError

LEVELS = [("very_high", 0.10), ("high", 0.20), ("medium", 0.30)]  # the rest with figures: low


def _months_back(n: int, now: datetime) -> datetime:
    """The first day of the month that is n-1 months before now's month (n=1 -> this month)."""
    year, month = now.year, now.month - (n - 1)
    while month <= 0:
        month += 12
        year -= 1
    return datetime(year, month, 1, tzinfo=timezone.utc)


def level_for(rank: int, count: int) -> str:
    """rank 0 = highest score, among `count` areas that have figures."""
    position = rank / count  # 0 .. <1
    edge = 0.0
    for name, share in LEVELS:
        edge += share
        if position < edge - 1e-9:
            return name
    return "low"


def overview(months: int, category: str | None, level: str, mode: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    db = get_db()
    # Figures are monthly totals: "last 3 months" = the 3 most recent whole months before this one,
    # because the current month's figures are usually not published yet.
    # months = 0 means every year we have figures for (the newspaper dataset starts in 2013)
    since = _months_back(months + 1, now) if months else datetime(1900, 1, 1, tzinfo=timezone.utc)
    until = _months_back(1, now)

    cats = {c["_id"]: c for c in db.crime_categories.find({"is_active": True})}
    if category:
        chosen = [c for c in cats.values() if c["key"] == category]
        if not chosen:
            raise AppError(422, "invalid_input", "Unknown crime category.", {"category": "Unknown crime category."})
        cats = {chosen[0]["_id"]: chosen[0]}

    areas = {a["_id"]: a for a in db.areas.find({"type": level, "is_active": True}, {"geom": 0})}
    stats = list(db.crime_stats.find({"month": {"$gte": since, "$lt": until}, "area_id": {"$in": list(areas)},
                                      "category_id": {"$in": list(cats)}}))
    weighted, totals, by_cat_area, by_category, sources, first, last = _add_up(stats, cats)

    estimates: dict = {}  # ward id -> its estimate from the thana(s) it lies in
    if level == "ward":
        thanas = {a["_id"]: a for a in db.areas.find({"type": "thana", "is_active": True}, {"geom": 0})}
        thana_stats = list(db.crime_stats.find({"month": {"$gte": since, "$lt": until}, "area_id": {"$in": list(thanas)},
                                                "category_id": {"$in": list(cats)}}))
        t_weighted, t_totals, t_by_cat, t_by_category, t_sources, t_first, t_last = _add_up(thana_stats, cats)
        for ward_id, ward in areas.items():
            parents = [thanas[t] for t in ward.get("thana_ids", []) if t in thanas]
            if ward_id in weighted or not any(p["_id"] in t_weighted for p in parents):
                continue
            kinds: dict = {}
            for p in parents:
                for key, n in t_by_cat.get(p["_id"], {}).items():
                    kinds[key] = kinds.get(key, 0) + n
            size = ward.get("size_km2") or 1
            estimates[ward_id] = {"weighted": _per_km2(t_weighted, parents) * size, "total": round(_per_km2(t_totals, parents) * size),
                                  "top_category": max(kinds.items(), key=lambda kv: kv[1])[0],
                                  "from": [{"code": p["code"], "name_en": p["name_en"], "name_bn": p.get("name_bn", "")}
                                           for p in parents]}
        if estimates:  # the pie chart and the dates then describe the thana figures the estimates come from
            for key, n in t_by_category.items():
                by_category[key] = by_category.get(key, 0) + n
            sources |= t_sources
            first = min(d for d in (first, t_first) if d) if (first or t_first) else None
            last = max(d for d in (last, t_last) if d) if (last or t_last) else None

    rows = []
    for area_id, area in areas.items():
        size = area.get("size_km2") or 1
        if area_id in weighted:
            score = weighted[area_id] / size if mode == "per_km2" else weighted[area_id]
            top_key = max(by_cat_area[area_id].items(), key=lambda kv: kv[1])[0]
            rows.append({"code": area["code"], "name_en": area["name_en"], "name_bn": area.get("name_bn", ""),
                         "size_km2": area.get("size_km2"), "score": round(score, 2), "total": totals[area_id],
                         "top_category": top_key})
        elif area_id in estimates:
            e = estimates[area_id]
            score = e["weighted"] / size if mode == "per_km2" else e["weighted"]
            rows.append({"code": area["code"], "name_en": area["name_en"], "name_bn": area.get("name_bn", ""),
                         "size_km2": area.get("size_km2"), "score": round(score, 2), "total": e["total"],
                         "top_category": e["top_category"], "estimated": True, "from": e["from"]})
    rows.sort(key=lambda r: -r["score"])
    for rank, row in enumerate(rows):
        same = rank > 0 and row["score"] == rows[rank - 1]["score"]  # a tie: same rank and level as the one above
        row["rank"] = rows[rank - 1]["rank"] if same else rank + 1
        row["level"] = rows[rank - 1]["level"] if same else level_for(rank, len(rows))

    zero = []  # wards whose thana(s) had no crimes in the news this period: a real 0, not an empty ward
    if level == "ward" and t_weighted:
        for area_id, area in areas.items():
            if area_id in weighted or area_id in estimates:
                continue
            parents = [thanas[t] for t in area.get("thana_ids", []) if t in thanas]
            zero.append({"code": area["code"], "name_en": area["name_en"], "name_bn": area.get("name_bn", ""),
                         "size_km2": area.get("size_km2"), "score": 0, "total": 0, "top_category": None,
                         "rank": len(rows) + 1, "level": "low", "zero": True,
                         "from": [{"code": p["code"], "name_en": p["name_en"], "name_bn": p.get("name_bn", "")}
                                  for p in parents]})
    zero_codes = {z["code"] for z in zero}
    no_data = [{"code": a["code"], "name_en": a["name_en"], "name_bn": a.get("name_bn", ""), "level": "no_data"}
               for i, a in areas.items() if i not in weighted and i not in estimates and a["code"] not in zero_codes]
    cat_names = {c["key"]: (c["name_en"], c.get("name_bn", "")) for c in db.crime_categories.find()}
    return {
        "months": months, "from": since, "until": until, "level": level, "mode": mode, "category": category,
        "areas": rows + zero + no_data,
        "top10": rows[:10],
        "by_category": [{"key": k, "name_en": cat_names[k][0], "name_bn": cat_names[k][1], "count": n}
                        for k, n in sorted(by_category.items(), key=lambda kv: -kv[1])],
        "categories": [{"key": c["key"], "name_en": c["name_en"], "name_bn": c.get("name_bn", ""), "weight": c["weight"]}
                       for c in sorted(db.crime_categories.find({"is_active": True}), key=lambda c: c["order"])],
        "sources": sorted(sources),
        "data_from": first, "data_until": last,
        "areas_with_data": len(rows),
        "estimated_areas": len(estimates),
        "zero_areas": len(zero),
    }


def _per_km2(numbers: dict, thanas: list[dict]) -> float:
    """Crimes per km² of these thanas (the average when there are several; a thana without figures counts 0)."""
    return sum(numbers.get(t["_id"], 0) / (t.get("size_km2") or 1) for t in thanas) / len(thanas)


def _add_up(stats: list[dict], cats: dict):
    """Add the monthly figures up per area: weighted score, total, per category; plus sources and the date range."""
    weighted: dict = {}
    totals: dict = {}
    by_cat_area: dict = {}
    by_category: dict = {}
    sources: set = set()
    first = last = None  # the first and last month that really had figures
    for s in stats:
        first = s["month"] if first is None or s["month"] < first else first
        last = s["month"] if last is None or s["month"] > last else last
        cat = cats[s["category_id"]]
        weighted[s["area_id"]] = weighted.get(s["area_id"], 0) + s["count"] * cat["weight"]
        totals[s["area_id"]] = totals.get(s["area_id"], 0) + s["count"]
        by_cat_area.setdefault(s["area_id"], {}).setdefault(cat["key"], 0)
        by_cat_area[s["area_id"]][cat["key"]] += s["count"]
        by_category[cat["key"]] = by_category.get(cat["key"], 0) + s["count"]
        sources.add(s["source"])
    return weighted, totals, by_cat_area, by_category, sources, first, last

