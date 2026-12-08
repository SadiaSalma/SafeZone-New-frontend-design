"""
service.py (news) - "From the news": Dhaka thefts reported by newspapers, shown with a link to the story.

  collect()      read the feeds, keep the Dhaka thefts (extract.py), save ONE line per story:
                 the headline, the link, the date, the thana and the theft type. The story text is never kept.
                 A story is saved once (the link is unique), so running it again adds only new stories.
  public_news()  the stories for the website (all of Dhaka, or one thana), newest first
  admin_news()   every saved story, for the admin's News tab (with the last run's numbers)
  set_hidden()   an admin hides a story that was matched wrongly (e.g. the wrong place)

News stories are NOT verified by SafeZone: they never create alerts and are always shown apart from
verified reports, with the newspaper's name and a link to the original story.
"""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo.errors import DuplicateKeyError

from app.audit import write_audit
from app.db import get_db
from app.errors import AppError
from app.modules.news import extract, feeds
from app.modules.reports.schemas import THEFT_LABELS

KEEP_DAYS = 90
LAST_RUN: dict = {}  # the newest collect() result, shown on the admin page


def _thanas() -> dict[str, dict]:
    return {a["name_en"]: a for a in get_db().areas.find({"type": "thana"}, {"name_en": 1, "name_bn": 1, "code": 1})}


def collect(fetch=None, now: datetime | None = None) -> dict:
    """Read every feed once. Returns how many stories were read, kept as new, already known, or skipped."""
    fetch = fetch or feeds.fetch  # looked up now, so tests can swap in a fake reader
    now = now or datetime.now(timezone.utc)
    db = get_db()
    thanas = _thanas()
    result = {"read": 0, "new": 0, "known": 0, "skipped": 0, "errors": [], "at": now}
    for feed in feeds.FEEDS:
        try:
            stories = fetch(feed)
        except Exception as error:  # noqa: BLE001 - one broken feed must not stop the others
            result["errors"].append(f"{feed['name']}: {type(error).__name__}")
            continue
        for story in stories:
            result["read"] += 1
            published = story["published_at"]
            found = extract.analyse(story["title"], story["summary"], story["text"], list(thanas)) if published else None
            if not found or published < now - timedelta(days=KEEP_DAYS) or published > now + timedelta(hours=1):
                result["skipped"] += 1
                continue
            if db.news_items.find_one({"url": story["url"]}, {"_id": 1}):
                result["known"] += 1
                continue
            area = thanas[found["thana"]]
            try:
                db.news_items.insert_one({
                    "source": feed["source"], "source_name": feed["name"], "url": story["url"],
                    "title": story["title"][:300], "published_at": published, "theft_type": found["theft_type"],
                    "area_id": area["_id"], "area_code": area["code"], "found_in": found["found_in"],
                    "hidden": False, "fetched_at": now,
                })
                result["new"] += 1
            except DuplicateKeyError:  # another run saved it a moment ago
                result["known"] += 1
    LAST_RUN.clear()
    LAST_RUN.update(result)
    return result


def _row(item: dict, areas: dict) -> dict:
    area = areas.get(item.get("area_id")) or {}
    en, bn = THEFT_LABELS.get(item["theft_type"], ("Theft", "চুরি"))
    return {"id": str(item["_id"]), "source_name": item["source_name"], "url": item["url"], "title": item["title"],
            "published_at": item["published_at"], "theft_type": item["theft_type"], "theft_name_en": en, "theft_name_bn": bn,
            "area": {"code": area.get("code"), "name_en": area.get("name_en", ""), "name_bn": area.get("name_bn", "")},
            "found_in": item.get("found_in", ""), "hidden": item.get("hidden", False)}


def _areas_of(items: list[dict]) -> dict:
    ids = list({i.get("area_id") for i in items if i.get("area_id")})
    return {a["_id"]: a for a in get_db().areas.find({"_id": {"$in": ids}}, {"code": 1, "name_en": 1, "name_bn": 1})}


def public_news(area_code: str | None = None, days: int = 30, limit: int = 20, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    query: dict = {"hidden": False, "published_at": {"$gte": now - timedelta(days=days)}}
    if area_code:
        query["area_code"] = area_code
    items = list(get_db().news_items.find(query).sort("published_at", -1).limit(limit))
    return [_row(i, _areas_of(items)) for i in items]


def admin_news(page: int = 1, per_page: int = 30) -> dict:
    db = get_db()
    items = list(db.news_items.find().sort("published_at", -1).skip((page - 1) * per_page).limit(per_page))
    return {"page": page, "per_page": per_page, "total": db.news_items.count_documents({}),
            "items": [_row(i, _areas_of(items)) for i in items],
            "feeds": [{"name": f["name"], "url": f["url"]} for f in feeds.FEEDS],
            "last_run": LAST_RUN or None}


def set_hidden(admin: dict, item_id: str, hidden: bool) -> dict:
    try:
        oid = ObjectId(item_id)
    except (InvalidId, TypeError):
        raise AppError(404, "news_not_found", "This news story does not exist.")
    db = get_db()
    if not db.news_items.find_one_and_update({"_id": oid}, {"$set": {"hidden": hidden}}):
        raise AppError(404, "news_not_found", "This news story does not exist.")
    write_audit("news.hide" if hidden else "news.show", "news_items", entity_id=oid, actor_id=admin["_id"], actor_role="admin",
                after={"hidden": hidden})
    item = db.news_items.find_one({"_id": oid})
    return _row(item, _areas_of([item]))
