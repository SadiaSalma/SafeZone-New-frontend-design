"""
Tests for the crime figures counted from the newspaper dataset (app/modules/crime/news_figures.py).

A small made-up CSV in the same format as the real dataset checks every counting rule: the real crime date or the
publication date (never a simulated one), duplicates counted once, reports without a thana left out, categories
mapped, motorbikes told apart from cars - and that loading never touches figures an admin typed in.
"""
import csv
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import database_status, get_db
from app.main import app
from app.modules.areas.service import load_area_file
from app.modules.crime import news_figures
from app.modules.crime.admin import seed_categories
from app.setup_db import apply_schema

COLUMNS = ["safezone_area_code", "date_quality", "Incident_Date", "date", "crime_type_original", "headline",
           "summary_en", "possible_duplicate", "newspaper"]


def row(area, kind, incident, published, real_date=True, duplicate="FALSE", paper="The Daily Star", headline="x"):
    return dict(zip(COLUMNS, [area, "real" if real_date else "simulated", incident, published, kind, headline, "",
                              duplicate, paper]))


@pytest.fixture
def made(tmp_path):
    rows = [
        row("mirpur", "murder", "2025-03-30", "2025-04-01"),                              # real date -> March
        row("mirpur", "snatching / mugging", "2025-04-03", "2025-04-02", real_date=False),  # simulated -> publication month
        row("mirpur", "mugging", "2025-04-20", "2025-04-21"),
        row("", "robbery", "2025-04-05", "2025-04-05"),                                    # no thana -> left out
        row("gulshan", "robbery", "2014-06-01", "", real_date=False),                      # no known date -> left out
        row("gulshan", "assault on police", "2025-05-01", "2025-05-02", duplicate="TRUE (also in Dhaka Tribune)"),
        row("gulshan", "assault", "2025-05-01", "2025-05-01", duplicate="TRUE (also in The Daily Star)", paper="Dhaka Tribune"),
        row("uttara", "vehicle theft", "2025-05-03", "2025-05-03", headline="Motorcycle stolen in Uttara"),
        row("uttara", "vehicle theft", "2025-05-04", "2025-05-04", headline="Car stolen in Uttara"),
        row("uttara", "explosives", "2025-05-04", "2025-05-04"),
        row("uttara", "extortion", "2025-05-04", "2025-05-04"),
    ]
    path = tmp_path / "crimes.csv"
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return news_figures.build(path, out=tmp_path / "figures.json"), tmp_path / "figures.json"


def cells(data):
    return {(f["area"], f["category"], f["month"]): f["count"] for f in data["figures"]}


def test_counting_rules(made):
    data, _ = made
    c = cells(data)
    assert c[("mirpur", "murder", "2025-03")] == 1            # the crime's real date, not the publication date
    assert c[("mirpur", "snatching", "2025-04")] == 2         # simulated date -> publication month; both labels -> snatching
    assert c[("gulshan", "assault", "2025-05")] == 1          # same crime in two papers: counted once
    assert c[("uttara", "motorbike_theft", "2025-05")] == 1 and c[("uttara", "vehicle_theft", "2025-05")] == 1
    assert c[("uttara", "arson", "2025-05")] == 1 and c[("uttara", "other", "2025-05")] == 1
    assert data["reports_counted"] == 8 and data["rows_in_dataset"] == 11
    assert data["left_out"] == {"no thana (only 'Dhaka')": 1, "no known date": 1, "same crime in another newspaper": 1}
    assert "not official police statistics" in data["source"] and "2025-2025" in data["source"]
    assert "headline" not in str(data["figures"])  # totals only


def test_every_dataset_label_has_a_category():
    assert set(news_figures.CATEGORY.values()) <= {key for key, *_ in __import__(
        "app.modules.crime.admin", fromlist=["DEFAULT_CATEGORIES"]).DEFAULT_CATEGORIES}


needs_db = pytest.mark.skipif(not database_status()["ok"], reason="Database not running. Start it: scripts/start_db.py")


@pytest.fixture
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
def test_load_replaces_news_figures_but_keeps_an_admins(db, made):
    data, path = made
    mirpur = db.areas.find_one({"code": "mirpur", "type": "thana"})
    murder = db.crime_categories.find_one({"key": "murder"})
    march = datetime(2025, 3, 1, tzinfo=timezone.utc)
    db.crime_stats.insert_one({"area_id": mirpur["_id"], "category_id": murder["_id"], "month": march, "count": 7,
                               "source": "DMP monthly statistics"})
    first = news_figures.load(db, path)
    assert first["loaded"] == len(data["figures"]) - 1  # the admin's cell is skipped
    assert db.crime_stats.find_one({"area_id": mirpur["_id"], "category_id": murder["_id"], "month": march})["count"] == 7
    again = news_figures.load(db, path)  # running it again does not double anything
    assert again["replaced"] == first["loaded"] and db.crime_stats.count_documents({}) == first["loaded"] + 1


@needs_db
def test_overview_uses_the_news_figures_for_all_years(db, made):
    _, path = made
    news_figures.load(db, path)
    visitor = TestClient(app)
    body = visitor.get("/api/v1/public/crime/overview", params={"months": 0}).json()
    assert body["areas_with_data"] == 3
    assert sum(c["count"] for c in body["by_category"]) == 8
    assert body["data_from"].startswith("2025-03") and body["data_until"].startswith("2025-05")
    assert "newspapers" in body["sources"][0]
    assert visitor.get("/api/v1/public/crime/overview", params={"months": 36}).status_code == 200
    # wards: the news names thanas only, so there are no ward figures
    wards = visitor.get("/api/v1/public/crime/overview", params={"months": 0, "level": "ward"}).json()
    assert wards["areas_with_data"] == wards["estimated_areas"] > 0  # wards: only estimates from their thana
