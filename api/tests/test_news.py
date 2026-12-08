"""
Tests for "From the news": reading RSS feeds, keeping only Dhaka thefts, saving facts only, and the endpoints.
No internet is used: the feeds are small made-up examples in the same format as the real ones.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import database_status, get_db
from app.main import app
from app.modules.areas.service import load_area_file
from app.modules.news import extract, feeds, service
from app.security import hash_password
from app.setup_db import apply_schema

pytestmark = pytest.mark.skipif(
    not database_status()["ok"],
    reason="Database not running. Start it: Terminal -> Run Task -> 'SafeZone: start database'",
)
SAFE = {"X-SafeZone": "1"}
NOW = datetime.now(timezone.utc)
THANAS = ["Gulshan", "Kotwali", "Mirpur", "Mohammadpur", "Tejgaon", "Uttara", "Ramna"]

# Same shape as The Daily Star's feed: the headline sits inside an <a>, and the year has two digits
DAILY_STAR = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>Crime</title>
<item><title><a href="https://www.thedailystar.net/x/1">Phone snatched from woman at Farmgate</a></title>
<link>https://www.thedailystar.net/x/1</link><description>Two men on a motorbike took it near the foot overbridge</description>
<pubDate>{(NOW - timedelta(hours=3)).strftime('%a, %d %b %y %H:%M:%S +0600')}</pubDate></item>
<item><title><a href="https://www.thedailystar.net/x/2">Robbery in Habiganj: 3 held</a></title>
<link>https://www.thedailystar.net/x/2</link><description>One suspect had earlier lived in Mohammadpur, Dhaka</description>
<pubDate>{(NOW - timedelta(hours=5)).strftime('%a, %d %b %y %H:%M:%S +0600')}</pubDate></item>
<item><title><a href="https://www.thedailystar.net/x/3">Fire breaks out in Gulshan restaurant</a></title>
<link>https://www.thedailystar.net/x/3</link><description>No one was hurt</description>
<pubDate>{(NOW - timedelta(hours=6)).strftime('%a, %d %b %y %H:%M:%S +0600')}</pubDate></item>
</channel></rss>""".encode()

# Same shape as Prothom Alo's feed: keywords and the story text in extra fields
PROTHOM_ALO = f"""<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"
 xmlns:media="http://search.yahoo.com/mrss/"><channel><title>Prothom Alo English</title>
<item><title>Motorbike stolen from apartment parking, CCTV shows thief</title><link>https://en.prothomalo.com/a/1</link>
<description></description><pubDate>{(NOW - timedelta(days=1)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate>
<media:keywords>Crime,Theft</media:keywords><content:encoded>&lt;p&gt;The theft happened in Uttara in the capital on Monday night.&lt;/p&gt;</content:encoded></item>
<item><title>Old story: bag snatched in Ramna</title><link>https://en.prothomalo.com/a/2</link><description></description>
<pubDate>{(NOW - timedelta(days=200)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>
</channel></rss>""".encode()


@pytest.fixture(scope="module", autouse=True)
def db():
    database = get_db()
    assert database.name == "safezone_test"
    database.client.drop_database(database.name)
    apply_schema(database)
    load_area_file(database)
    yield database
    database.client.drop_database(database.name)


@pytest.fixture(autouse=True)
def clean(db):
    db.news_items.delete_many({})
    db.rate_counters.delete_many({})
    db.login_attempts.delete_many({})


def fake_fetch(feed):
    return feeds.parse({"dailystar": DAILY_STAR, "prothomalo": PROTHOM_ALO}[feed["source"]])


def person(db, role):
    phone = f"+8801799700{ {'admin': 101, 'verifier': 102}[role] }"
    if not db.users.find_one({"phone": phone}):
        db.users.insert_one({"name_en": role.title(), "phone": phone, "password_hash": hash_password("pass-1234"), "role": role,
                             "status": "active", "failed_logins": 0, "locked_until": None, "created_at": NOW})
    browser = TestClient(app)
    assert browser.post("/api/v1/auth/login", json={"phone": phone, "password": "pass-1234"}, headers=SAFE).status_code == 200
    return browser


# ---------------------------------------------------------------- reading the feeds
def test_parse_both_feed_formats():
    star = feeds.parse(DAILY_STAR)
    assert star[0]["title"] == "Phone snatched from woman at Farmgate"  # the <a> inside <title> is read
    assert star[0]["published_at"].year == NOW.year  # "26" -> 2026
    alo = feeds.parse(PROTHOM_ALO)
    assert "Uttara" in alo[0]["text"] and "Theft" in alo[0]["text"]  # story text and keywords, used only to find the place


# ---------------------------------------------------------------- the rules
@pytest.mark.parametrize("title, summary, text, expected", [
    ("Phone snatched from woman at Farmgate", "", "", ("phone_snatching", "Tejgaon", "headline")),
    ("Two on motorbike snatch garment worker's bag in Mirpur", "", "", ("bag_snatching", "Mirpur", "headline")),
    ("Motorbike stolen from Uttara parking", "", "", ("motorbike_theft", "Uttara", "headline")),
    ("Robbery in Habiganj: 3 held", "One had lived in Mohammadpur, Dhaka", "", None),  # another district's story
    ("Fire breaks out in Gulshan restaurant", "", "", None),  # not a theft
    ("Thief caught red-handed in Kotwali", "", "", None),  # Kotwali is in many cities: needs "Dhaka"
    ("Thief caught red-handed in Kotwali", "Police in Dhaka said", "", ("other", "Kotwali", "headline")),
    ("Thief steals hospital cable", "", "It happened in Ramna on Monday.", None),  # a place deep in the text alone is too weak
    ("Thief steals hospital cable", "", "It happened in Ramna in the capital.", ("other", "Ramna", "story")),
])
def test_dhaka_theft_rules(title, summary, text, expected):
    found = extract.analyse(title, summary, text, THANAS)
    assert (found and (found["theft_type"], found["thana"], found["found_in"])) == expected or (found is None and expected is None)


# ---------------------------------------------------------------- saving
def test_collect_keeps_dhaka_thefts_only_and_facts_only(db):
    result = service.collect(fetch=fake_fetch)
    assert (result["read"], result["new"], result["skipped"]) == (5, 2, 3)  # Habiganj, fire and the 200-day-old story skipped
    saved = {i["url"]: i for i in db.news_items.find()}
    assert saved["https://www.thedailystar.net/x/1"]["area_code"] == db.areas.find_one({"name_en": "Tejgaon"})["code"]
    assert saved["https://en.prothomalo.com/a/1"]["theft_type"] == "motorbike_theft"
    for item in saved.values():  # only facts and the link: never the story text or summary
        assert not {"text", "summary", "description"} & set(item)
    again = service.collect(fetch=fake_fetch)
    assert again["new"] == 0 and again["known"] == 2  # each story is saved once


def test_one_broken_feed_does_not_stop_the_others(db):
    def half_broken(feed):
        if feed["source"] == "dailystar":
            raise TimeoutError("feed did not answer")
        return fake_fetch(feed)
    result = service.collect(fetch=half_broken)
    assert result["new"] == 1 and result["errors"] == ["The Daily Star: TimeoutError"]


# ---------------------------------------------------------------- endpoints
def test_public_news_and_admin_hide(db, monkeypatch):
    monkeypatch.setattr(feeds, "fetch", fake_fetch)
    admin = person(db, "admin")
    assert person(db, "verifier").post("/api/v1/admin/news/refresh", headers=SAFE).status_code == 403
    assert admin.post("/api/v1/admin/news/refresh", headers=SAFE).json()["new"] == 2

    everyone = TestClient(app)
    items = everyone.get("/api/v1/public/news").json()["items"]
    assert len(items) == 2 and items[0]["source_name"] == "The Daily Star" and items[0]["area"]["name_en"] == "Tejgaon"
    uttara = db.areas.find_one({"name_en": "Uttara", "type": "thana"})["code"]
    assert [i["theft_type"] for i in everyone.get("/api/v1/public/news", params={"area": uttara}).json()["items"]] == ["motorbike_theft"]
    assert everyone.get("/api/v1/public/news", params={"days": 5}).status_code == 422

    wrong = items[0]["id"]
    assert admin.put(f"/api/v1/admin/news/{wrong}", json={"hidden": True}, headers=SAFE).json()["hidden"] is True
    assert wrong not in [i["id"] for i in everyone.get("/api/v1/public/news").json()["items"]]
    listed = admin.get("/api/v1/admin/news").json()
    assert listed["total"] == 2 and listed["last_run"]["new"] == 2 and len(listed["feeds"]) == 2
    assert db.audit_logs.find_one({"action": "news.hide"})
