"""
feeds.py (news) - read the newspapers' RSS feeds (the format sites publish for automatic reading).

Checked on 3 Dec 2026: both sites' robots.txt allow this, and each offers the feed for exactly this use.
  The Daily Star   its "Crime & justice" feed (only crime stories)
  Prothom Alo      its English feed (all stories; crime ones carry the keyword "Crime")
Dhaka Tribune and bdnews24 have no working feed; bdnews24 also blocks AI crawlers, so it is not used.

We ask each feed at most once an hour, with a clear name for our reader. Nothing else on the sites is fetched.
"""
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

FEEDS = [
    {"source": "dailystar", "name": "The Daily Star", "url": "https://www.thedailystar.net/news/bangladesh/crime-justice/rss.xml"},
    {"source": "prothomalo", "name": "Prothom Alo", "url": "https://en.prothomalo.com/feed/"},
]
USER_AGENT = "SafeZone-NewsReader/0.1 (student project; reads RSS once an hour)"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
KEYWORDS = "{http://search.yahoo.com/mrss/}keywords"


def _text(element: ET.Element | None) -> str:
    """All text inside an element (The Daily Star puts each headline inside an <a> link)."""
    return "".join(element.itertext()).strip() if element is not None else ""


def _date(value: str) -> datetime | None:
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.year < 100:  # "Thu, 03 Dec 26 ..." -> 2026
        parsed = parsed.replace(year=parsed.year + 2000)
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def parse(xml: bytes) -> list[dict]:
    """The stories in one RSS feed: title, link, summary, text (used only to find the place), date."""
    stories = []
    for item in ET.fromstring(xml).iter("item"):
        link = _text(item.find("link"))
        if not link.startswith("https://"):
            continue
        stories.append({
            "title": _text(item.find("title")),
            "url": link,
            "summary": _text(item.find("description")),
            "text": f"{_text(item.find(KEYWORDS))} {_text(item.find(CONTENT))}",
            "published_at": _date(_text(item.find("pubDate"))),
        })
    return stories


def fetch(feed: dict, timeout: float = 20.0) -> list[dict]:
    response = httpx.get(feed["url"], headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True)
    response.raise_for_status()
    return parse(response.content)
