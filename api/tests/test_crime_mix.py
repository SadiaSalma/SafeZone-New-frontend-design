"""
Tests for the crime-type estimate (model trained in Colab, ml-crime-analysis/colab/crime_mix_notebook.ipynb).

Checks: prayer-time periods move with the seasons, the endpoint gives a ranked list that adds up to 100% and always
says where it comes from and what it means, wards use their thana, and wrong input gets clear errors.
"""
from datetime import date, datetime

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.db import database_status, get_db
from app.main import app
from app.modules.areas.service import load_area_file
from app.modules.crime.admin import seed_categories
from app.modules.crime_mix import periods
from app.modules.crime_mix.model import _percents_adding_to_100, get_model
from app.setup_db import apply_schema

client = TestClient(app)
URL = "/api/v1/public/crime-mix"


# ---------- no database needed ----------

def test_prayer_times_match_published_dhaka_timetables():
    config = get_model().config
    # published: 21 Jun Fajr 03:44, Maghrib 18:48, Isha 20:16 - our calculation is within about 1 minute
    assert periods.prayer_times(config, date(2026, 6, 21)) == {"fajr": "03:43", "sunrise": "05:11", "maghrib": "18:47", "isha": "20:15"}
    assert periods.prayer_times(config, date(2026, 12, 5))["isha"] == "18:31"


def test_isha_is_not_a_fixed_clock_time():
    config = get_model().config
    seven_pm = lambda d: datetime(d.year, d.month, d.day, 19, 30)  # noqa: E731
    assert periods.period_for(config, seven_pm(date(2026, 12, 5))) == "After Isha"  # winter: Isha 18:31
    assert periods.period_for(config, seven_pm(date(2026, 6, 21))) == "Evening"     # summer: Maghrib 18:47, Isha 20:15


def test_every_minute_of_the_day_has_one_period():
    config = get_model().config
    for minute in range(0, 1440, 7):
        assert periods.period_for(config, datetime(2026, 3, 1, minute // 60, minute % 60)) in {p["name"] for p in config["periods"]}


def test_percents_always_add_up_to_100():
    rng = np.random.default_rng(1)
    for _ in range(200):
        p = rng.dirichlet(np.ones(9))
        out = _percents_adding_to_100(p)
        assert round(sum(out), 1) == 100.0
        assert all(abs(o - 100 * x) <= 0.1 + 1e-9 for o, x in zip(out, p))


def test_model_gives_a_full_distribution_for_every_period_and_area():
    model = get_model()
    for area in ["mirpur", "gulshan", "not-in-the-model"]:
        for period in model.period_names:
            p = model.proba(area, period, "no", 12)
            assert p.shape == (len(model.classes),) and abs(p.sum() - 1) < 1e-9 and (p > 0).all()


# ---------- the endpoint (needs the database for the area names) ----------

needs_db = pytest.mark.skipif(not database_status()["ok"], reason="Database not running. Start it: scripts/start_db.py")


@pytest.fixture(scope="module")
def db():
    database = get_db()
    assert database.name == "safezone_test"
    database.client.drop_database(database.name)
    apply_schema(database)
    load_area_file(database)
    seed_categories(database)
    yield database
    database.client.drop_database(database.name)


@needs_db
def test_ranked_list_for_an_area_at_a_chosen_time(db):
    r = client.get(URL, params={"area": "mirpur", "at": "2026-12-04T19:30"})
    assert r.status_code == 200
    d = r.json()
    assert d["period"] == "After Isha" and d["weekday"] == "friday" and d["weekend"] is True
    assert d["prayer_times"]["isha"] == "18:31"
    cats = d["categories"]
    assert [c["rank"] for c in cats] == list(range(1, len(cats) + 1))
    assert [c["percent"] for c in cats] == sorted((c["percent"] for c in cats), reverse=True)
    assert round(sum(c["percent"] for c in cats), 1) == 100.0
    assert all(c["name_en"] and c["name_bn"] for c in cats)
    # it always says where it comes from and what it is NOT
    assert d["source"] == "REAL" and "real time" in d["source_en"]
    assert "NOT the chance" in d["meaning_en"]
    assert d["reports"] > 0 and d["reports_here"] > 0 and d["test"]["top3"] > d["test"]["baseline_top3"]


@needs_db
def test_same_place_and_time_gives_the_same_answer(db):
    a = client.get(URL, params={"area": "gulshan", "at": "2026-06-21T02:00"}).json()
    b = client.get(URL, params={"area": "gulshan", "at": "2026-06-21T02:00"}).json()
    assert a["categories"] == b["categories"] and a["period"] == "Late Night"


@needs_db
def test_now_is_used_when_no_time_is_given(db):
    r = client.get(URL, params={"area": "dhanmondi"})
    assert r.status_code == 200 and r.json()["period"]
    assert "max-age" in r.headers["cache-control"]


@needs_db
def test_a_ward_uses_its_thana(db):
    ward = db.areas.find_one({"type": "ward"})
    thana = db.areas.find_one({"_id": ward["thana_ids"][0]})
    d = client.get(URL, params={"area": ward["code"]}).json()
    assert d["area"]["code"] == ward["code"] and d["based_on"]["code"] == thana["code"]


@needs_db
def test_a_thana_with_few_reports_says_so(db):
    d = client.get(URL, params={"area": "tejgaon-ind-area"}).json()
    assert d["reports_here"] == 0 and d["few_reports_here"] is True


@needs_db
def test_wrong_input(db):
    assert client.get(URL, params={"area": "nowhere"}).status_code == 404
    assert client.get(URL, params={"area": "mirpur", "at": "yesterday"}).status_code == 422


@needs_db
def test_no_area_means_all_of_dhaka(db):
    d = client.get(URL, params={"at": "2026-12-04T19:30"}).json()
    assert d["area"]["name_en"] == "Dhaka" and d["area"]["type"] == "city" and d["few_reports_here"] is False
    assert round(sum(c["percent"] for c in d["categories"]), 1) == 100.0
    mirpur = client.get(URL, params={"area": "mirpur", "at": "2026-12-04T19:30"}).json()
    assert d["categories"] != mirpur["categories"]  # the city mix is not just one thana's


# ---------- "where is this crime type most likely now?" ----------

def test_where_follows_bayes_rule():
    """Each thana's % = its reports x the model's share of this type there, as a share of all thanas."""
    model = get_model()
    when = datetime(2026, 12, 4, 19, 30)
    out = model.where("Snatching / mugging", when)
    assert round(sum(r["percent"] for r in out["areas"]), 1) == 100.0
    assert "unknown" not in {r["code"] for r in out["areas"]}
    k = model.classes.index("Snatching / mugging")
    reports = model.info["area_reports"]
    expected = {a: n * model.proba(a, "After Isha", "yes", 19)[k] for a, n in reports.items() if a != "unknown"}
    best = max(expected, key=expected.get)
    assert out["areas"][0]["code"] == best
    assert abs(out["areas"][0]["percent"] - 100 * expected[best] / sum(expected.values())) <= 0.1


@needs_db
def test_where_endpoint_ranks_thanas_with_levels(db):
    d = client.get(URL + "/where", params={"category": "snatching", "at": "2026-12-04T19:30"}).json()
    assert d["available"] is True and d["model_type"] == "Snatching / mugging" and d["period"] == "After Isha"
    rows = d["areas"]
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
    assert [r["percent"] for r in rows] == sorted((r["percent"] for r in rows), reverse=True)
    assert rows[0]["level"] == "very_high" and rows[-1]["level"] == "low"
    assert all(r["name_en"] and r["reports"] > 0 for r in rows)
    assert "NOT the chance" in d["meaning_en"]


@needs_db
def test_where_says_when_the_model_cannot_tell(db):
    # too few reports with real times: the notebook joined these into "Other crimes"
    for key in ("kidnapping", "burglary", "motorbike_theft"):
        d = client.get(URL + "/where", params={"category": key}).json()
        assert d["available"] is False and d["areas"] == []
    assert client.get(URL + "/where", params={"category": "nonsense"}).status_code == 422
