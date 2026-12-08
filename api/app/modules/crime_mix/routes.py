"""
routes.py (crime mix) - "Which kinds of crime are reported here at this time?" (anyone, no log-in).

  GET /api/v1/public/crime-mix?area=<thana or ward code>
  GET /api/v1/public/crime-mix?area=mirpur&at=2026-12-04T19:30     (a chosen Dhaka time, e.g. for tests)
  GET /api/v1/public/crime-mix                                      (all of Dhaka: every thana, weighted by its reports)
  GET /api/v1/public/crime-mix/where?category=snatching             (WHERE is this crime type most likely now?)

Uses the Dhaka time now (UTC+6), works out the prayer-time period for today's date (Isha moves with the seasons),
and asks the model trained in Colab on news reports with REAL crime times. A ward uses its thana (the model
learned thanas). Every answer carries where it comes from and what it means, so the page can never show bare numbers.
"""
from datetime import datetime

from fastapi import APIRouter, Query, Response

from app.db import get_db
from app.errors import AppError
from app.modules.crime_mix.model import FEW_REPORTS, get_model
from app.modules.crime.overview import level_for
from app.modules.crime_mix.periods import dhaka_tz

router = APIRouter(prefix="/api/v1/public", tags=["Public"])

# The Crime statistics page's category keys (crime_categories) -> the model's crime types.
# Kidnapping, burglary and vehicle thefts had too few reports with a REAL time to be learned on their own
# (the notebook joined them into "Other crimes"), so for them the page says the estimate is not available.
CATEGORY_TO_MODEL = {
    "murder": "Murder", "rape": "Rape / sexual violence", "robbery": "Robbery / dacoity",
    "snatching": "Snatching / mugging", "assault": "Assault", "arson": "Arson / explosives", "theft": "Theft",
    "drugs": "Drugs / smuggling", "other": "Other crimes",
    "burglary": "Burglary", "vehicle_theft": "Vehicle theft", "motorbike_theft": "Vehicle theft",
}

MEANING_EN = ("Estimated crime-type mix: of the crimes reported in Dhaka news for similar places and times, "
              "the share of each kind. It is NOT the chance that a crime will happen.")
WHERE_MEANING_EN = ("Where this kind of crime is most likely at this time: each thana's share of the reports of this "
                    "kind we would expect from Dhaka news now (how many crimes the thana has in the news x how common "
                    "this kind is there at this time). It is NOT the chance that a crime will happen.")
WHERE_MEANING_BN = ("এই সময়ে এই ধরনের অপরাধ কোথায় সবচেয়ে বেশি সম্ভাব্য: ঢাকার সংবাদ অনুযায়ী এখন এই ধরনের যত খবর আশা "
                    "করা যায়, তার মধ্যে প্রতিটি থানার ভাগ (থানাটির খবরের সংখ্যা × এই সময়ে সেখানে এই ধরনের ভাগ)। "
                    "এটি কোনো অপরাধ ঘটার সম্ভাবনা নয়।")
MEANING_BN = ("আনুমানিক অপরাধের ধরন: একই ধরনের এলাকা ও সময়ে ঢাকার সংবাদে যত অপরাধের খবর এসেছে, তার মধ্যে কোন "
              "ধরন কত ভাগ। এটি কোনো অপরাধ ঘটার সম্ভাবনা নয়।")


def _when(model, at: str | None, response: Response) -> datetime:
    tz = dhaka_tz(model.config)
    if not at:
        response.headers["Cache-Control"] = "public, max-age=120"  # the period changes a few times a day
        return datetime.now(tz)
    try:
        return datetime.strptime(at, "%Y-%m-%dT%H:%M").replace(tzinfo=tz)
    except ValueError:
        raise AppError(422, "invalid_input", "Use the form 2026-12-04T19:30.", {"at": "Use YYYY-MM-DDTHH:MM."})


@router.get("/crime-mix/where", summary="Where is this crime type most likely right now? (news reports with real times)")
def crime_where(response: Response, category: str = Query(..., max_length=40),
                at: str | None = Query(None, max_length=16, description="Dhaka time YYYY-MM-DDTHH:MM; empty = now")):
    db = get_db()
    cat = db.crime_categories.find_one({"key": category})
    if not cat:
        raise AppError(422, "invalid_input", "Unknown crime category.", {"category": "Unknown crime category."})
    model = get_model("REAL")
    when = _when(model, at, response)
    model_class = CATEGORY_TO_MODEL.get(category)
    base = {"category": {"key": category, "name_en": cat["name_en"], "name_bn": cat.get("name_bn", "")},
            "time": when.strftime("%Y-%m-%dT%H:%M"), "weekday": when.strftime("%A").lower(),
            "source": "REAL", "meaning_en": WHERE_MEANING_EN, "meaning_bn": WHERE_MEANING_BN}
    if model_class not in model.classes:
        return {**base, "available": False, "areas": []}
    result = model.where(model_class, when)
    names = {a["code"]: a for a in db.areas.find({"type": "thana"}, {"code": 1, "name_en": 1, "name_bn": 1})}
    rows = [r for r in result["areas"] if r["code"] in names and r["reports"] > 0]
    for rank, r in enumerate(rows):
        r.update(rank=rank + 1, level=level_for(rank, len(rows)),
                 name_en=names[r["code"]]["name_en"], name_bn=names[r["code"]].get("name_bn", ""))
    return {**base, "available": True, "model_type": model_class, "period": result["period"],
            "period_bn": result["period_bn"], "areas": rows}


@router.get("/crime-mix", summary="Estimated crime-type mix for an area right now (news reports with real times)")
def crime_mix(response: Response,
              area: str | None = Query(None, max_length=40, description="thana or ward code; empty = all of Dhaka"),
              at: str | None = Query(None, max_length=16, description="Dhaka time YYYY-MM-DDTHH:MM; empty = now")):
    db = get_db()
    if area:
        found = db.areas.find_one({"code": area, "is_active": True}, {"geom": 0})
        if not found:
            raise AppError(404, "area_not_found", "We don't know this area.")
        thana = found
        if found["type"] == "ward":  # the model learned thanas: use the ward's thana
            thana = db.areas.find_one({"_id": {"$in": found.get("thana_ids", [])}, "type": "thana"}, {"geom": 0}) or found
    else:  # all of Dhaka
        found = thana = {"code": None, "name_en": "Dhaka", "name_bn": "ঢাকা", "type": "city"}

    model = get_model("REAL")
    when = _when(model, at, response)

    result = model.ranked(thana["code"], when)
    reports_here = (model.info.get("area_reports", {}).get(thana["code"], 0) if thana["code"]
                    else model.info.get("reports", 0))
    tested = model.card["test_scores"]
    winner = tested[model.card["winner"]]
    baseline = next(v for k, v in tested.items() if k.startswith("M0"))
    return {
        "area": {"code": found["code"], "name_en": found["name_en"], "name_bn": found["name_bn"], "type": found["type"]},
        "based_on": {"code": thana["code"], "name_en": thana["name_en"], "name_bn": thana["name_bn"]},
        "time": when.strftime("%Y-%m-%dT%H:%M"),
        "weekday": when.strftime("%A").lower(),
        **result,
        "source": "REAL",
        "source_en": "Dhaka crime news reports where the article gave the real time of the crime",
        "source_bn": "ঢাকার অপরাধের সংবাদ, যেখানে প্রতিবেদনে অপরাধের আসল সময় লেখা ছিল",
        "meaning_en": MEANING_EN,
        "meaning_bn": MEANING_BN,
        "reports": model.info.get("reports"),
        "years": model.info.get("years"),
        "reports_here": reports_here,
        "few_reports_here": reports_here < FEW_REPORTS,
        "model": model.card["winner"],
        "test": {  # trained on 2013-2023, tested on 2024-2026 news it had never seen
            "reports": model.card["test_rows_2024_2026"],
            "top3": winner["top3"], "baseline_top3": baseline["top3"],
            "log_loss": winner["log_loss"], "baseline_log_loss": baseline["log_loss"],
        },
    }
