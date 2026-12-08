"""
fetch_news.py - read the newspapers' RSS feeds once, now, and save the Dhaka thefts ("From the news").

The server already does this every hour by itself; this script is for trying it by hand:
    .venv/Scripts/python.exe scripts/fetch_news.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.modules.news.service import collect  # noqa: E402

result = collect()
print(f"Read {result['read']} stories: {result['new']} new Dhaka thefts saved, {result['known']} already saved, "
      f"{result['skipped']} skipped (not a Dhaka theft).")
for problem in result["errors"]:
    print("Problem:", problem)
