"""
news_archive.py - build a CSV of crimes reported in Bangladeshi newspapers (English and Bangla), over the years.

    .venv/Scripts/python.exe scripts/news_archive.py                      # everything (takes about an hour)
    .venv/Scripts/python.exe scripts/news_archive.py --since 2025 --bangla-articles 50   # a quick try

Output: the CSV (default api/.data/news_crimes.csv) and a .summary.json beside it.
Downloads are cached in api/.data/news-cache, so running it again is fast and does not ask the sites again.
How it works and which newspapers: app/modules/news/archive.py.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import get_db  # noqa: E402
from app.modules.news.archive import Collector, Reader  # noqa: E402

API = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("--since", type=int, default=1990, help="first year for the English papers' history")
parser.add_argument("--bangla-articles", type=int, default=5000, help="at most this many Prothom Alo articles to read")
parser.add_argument("--out", default=str(API / ".data" / "news_crimes.csv"))
parser.add_argument("--skip", default="", help="comma list of: dailystar,dhakatribune,prothomalo,prothomalo-en")
args = parser.parse_args()
skip = set(filter(None, args.skip.split(",")))


def log(text: str) -> None:
    print(text, flush=True)


thanas = [(a["name_en"], a.get("name_bn", "")) for a in get_db().areas.find({"type": "thana"}, {"name_en": 1, "name_bn": 1})]
collector = Collector(Reader(API / ".data" / "news-cache", log), thanas, log)
if "prothomalo" not in skip:
    collector.prothom_alo("Prothom Alo", "Bangla", "https://www.prothomalo.com", r"/bangladesh/crime/", args.bangla_articles)
if "prothomalo-en" not in skip:
    collector.prothom_alo("Prothom Alo English", "English", "https://en.prothomalo.com", r"/crime", args.bangla_articles)
if "dhakatribune" not in skip:
    collector.slug_site("Dhaka Tribune", "https://www.dhakatribune.com/sitemap.xml",
                        lambda f: bool(__import__("re").search(r"/\d{4}-\d{2}-01\.xml$", f)), args.since)
if "dailystar" not in skip:
    collector.slug_site("The Daily Star", "https://www.thedailystar.net/sitemap.xml", lambda f: "/sitemaps/" in f, args.since)
summary = collector.write(Path(args.out))
log(f"\nSaved {summary['rows']} crimes to {args.out}")
log(f"Looked at {summary['stories_looked_at']} stories with {summary['requests']} requests.")
log(f"By newspaper: {summary['by_paper']}")
log(f"By crime type: {summary['by_type']}")
