"""
archive.py (news) - collect crimes reported in Bangladeshi newspapers over the YEARS, into a CSV file.

Where the history comes from: each newspaper's sitemap (the list of all its pages, published for search
engines and allowed by its robots.txt, checked 3 Dec 2026):
  The Daily Star       English  yearly lists, back to the 1990s   - the link holds the headline words
  Dhaka Tribune        English  monthly lists, from 2013          - the link holds the headline words
  Prothom Alo          Bangla   daily lists, about the last 100 days - only an id, so each crime-section
                                                                     article's headline is read
  Prothom Alo English  English  daily lists, about the last 100 days (crime section only)
(bdnews24 blocks AI crawlers in its robots.txt, so it is not used. Jugantor keeps no history list.)

For every story: crime type + place (archive_rules.py), translated to English. A story is kept only when
BOTH are found. Saved per story: date, newspaper, language, crime type, district, thana, a short English
summary ("Murder in Sylhet"), the headline (or the link's words) and the link. Never the story text.

Politeness: one request every 1.5 seconds, a clear name for our reader, and everything downloaded is cached
in api/.data/news-cache, so a second run (or a run that was stopped) does not ask the sites again.
"""
import csv
import hashlib
import html
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from app.modules.news.archive_rules import crime_type, find_place
from app.modules.news.extract import PLACE_ALIASES

UA = {"User-Agent": "SafeZone-NewsReader/0.1 (student project; one request every 1.5 s)"}
DHAKA = timezone(timedelta(hours=6))
PAUSE = 1.5
# Sections that are never Bangladeshi crime news
SKIP_SECTIONS = r"/(world|sports?|entertainment|opinion|op-ed|editorial|lifestyle|business|economy|tech|technology|showbiz|" \
                r"star-multimedia|weekend|campus|culture|arts|travel|health|education|environment|youth|video|photo|feature|fun|religion)/"
CRIME_TYPES = ["murder", "rape", "kidnapping", "snatching", "robbery", "burglary", "drugs", "trafficking", "smuggling",
               "theft", "fraud", "extortion", "explosives", "arson", "assault"]
COLUMNS = ["date", "newspaper", "language", "crime_type", "district", "thana", "summary_en", "headline", "headline_from", "url"]


class Reader:
    """Polite downloader with a disk cache."""

    def __init__(self, cache: Path, log=print):
        self.cache = cache
        self.cache.mkdir(parents=True, exist_ok=True)
        self.last = 0.0
        self.log = log
        self.client = httpx.Client(headers=UA, timeout=60, follow_redirects=True)
        self.requests = 0

    def get(self, url: str, keep: bool = True) -> str | None:
        path = self.cache / (hashlib.sha1(url.encode()).hexdigest() + ".txt")
        if keep and path.exists():
            return path.read_text(encoding="utf-8")
        for attempt in range(3):
            wait = self.last + PAUSE - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.last = time.monotonic()
            self.requests += 1
            try:
                r = self.client.get(url)
            except httpx.HTTPError as error:
                self.log(f"  ! {url}: {type(error).__name__}")
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(int(r.headers.get("retry-after", "0") or 0) or 10 * (attempt + 1))
                continue
            if r.status_code != 200:
                self.log(f"  ! {url}: HTTP {r.status_code}")
                return None
            if keep:
                path.write_text(r.text, encoding="utf-8")
            return r.text
        return None


def _locs(xml: str) -> list[tuple[str, str]]:
    """(link, lastmod) for every <url> in a sitemap."""
    out = []
    for block in re.findall(r"<url>(.*?)</url>", xml, re.S):
        loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", block)
        mod = re.search(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", block)
        if loc:
            out.append((html.unescape(loc.group(1)), mod.group(1) if mod else ""))
    return out


def _day(value: str) -> str:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(DHAKA).date().isoformat()
    except ValueError:
        return value[:10]


def _slug_words(url: str) -> str:
    """'.../journalist-stabbed-narail-3788716' -> 'journalist stabbed narail'."""
    last = url.rstrip("/").rsplit("/", 1)[-1]
    return re.sub(r"[-_]+", " ", re.sub(r"-?\d{5,}$", "", last)).strip()


def _meta(page: str, prop: str) -> str:
    m = re.search(rf'<meta[^>]+(?:property|name)="{prop}"[^>]*content="([^"]*)"', page) \
        or re.search(rf'<meta[^>]+content="([^"]*)"[^>]*(?:property|name)="{prop}"', page)
    return html.unescape(m.group(1)).strip() if m else ""


class Collector:
    def __init__(self, reader: Reader, thanas: list[tuple[str, str]], log=print):
        self.reader, self.thanas, self.log = reader, thanas, log
        self.rows: dict[str, dict] = {}
        self.seen = 0

    def consider(self, *, url: str, day: str, newspaper: str, language: str, text: str, headline: str, headline_from: str) -> None:
        self.seen += 1
        kind = crime_type(text)
        place = find_place(text, self.thanas, PLACE_ALIASES) if kind else None
        if not kind or not place or url in self.rows:
            return
        district, thana = place
        where = f"{thana}, {district}" if thana else district
        self.rows[url] = {"date": day, "newspaper": newspaper, "language": language, "crime_type": kind, "district": district,
                          "thana": thana, "summary_en": f"{kind.capitalize()} in {where}", "headline": headline,
                          "headline_from": headline_from, "url": url}

    # -------------------------------------------------------- English papers: the link holds the headline words
    def slug_site(self, newspaper: str, index_url: str, keep_file, since: int) -> None:
        index = self.reader.get(index_url, keep=False) or ""
        files = [u for u, _ in _locs(index)] or re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", index)
        files = [f for f in files if keep_file(f) and (m := re.search(r"(19|20)\d{2}", f)) and int(m.group(0)) >= since]
        self.log(f"{newspaper}: {len(files)} sitemap files")
        for n, file_url in enumerate(sorted(files), 1):
            current = str(datetime.now(DHAKA).year) in file_url or datetime.now(DHAKA).strftime("%Y-%m") in file_url
            xml = self.reader.get(file_url, keep=not current) or ""  # this year's list still grows: read it fresh
            before = len(self.rows)
            for url, mod in _locs(xml):
                if re.search(SKIP_SECTIONS, url):
                    continue
                words = _slug_words(url)
                self.consider(url=url, day=_day(mod), newspaper=newspaper, language="English", text=words,
                              headline=words, headline_from="link words")
            self.log(f"  [{n}/{len(files)}] {file_url.rsplit('/', 1)[-1]}: +{len(self.rows) - before} crimes (total {len(self.rows)})")

    # -------------------------------------------------------- Prothom Alo: only an id in the link, so read the headline
    def prothom_alo(self, newspaper: str, language: str, base: str, sections: str, max_articles: int) -> None:
        index = self.reader.get(f"{base}/sitemap.xml", keep=False) or ""
        days = sorted(set(re.findall(rf"{re.escape(base)}/sitemap/sitemap-daily-\d{{4}}-\d{{2}}-\d{{2}}\.xml", index)), reverse=True)
        urls = []
        for i, day_url in enumerate(days):
            xml = self.reader.get(day_url, keep=i > 1) or ""  # the newest two days still grow: read them fresh
            urls += [(u, m) for u, m in _locs(xml) if re.search(sections, u)]
        urls = list(dict.fromkeys(urls))[:max_articles]
        self.log(f"{newspaper}: {len(days)} daily lists, {len(urls)} crime-section articles to read")
        for n, (url, mod) in enumerate(urls, 1):
            page = self.reader.get(url) or ""
            title = re.sub(r"\s+", " ", _meta(page, "og:title")).strip()
            description = re.sub(r"\s+", " ", _meta(page, "og:description")).strip()
            published = re.search(r'"datePublished"\s*:\s*"([^"]+)"', page)
            if title:
                self.consider(url=url, day=_day(published.group(1) if published else mod), newspaper=newspaper, language=language,
                              text=f"{title} {description}", headline=title, headline_from="headline")
            if n % 100 == 0:
                self.log(f"  read {n}/{len(urls)} articles (total crimes {len(self.rows)})")

    def write(self, path: Path) -> dict:
        rows = sorted(self.rows.values(), key=lambda r: (r["date"], r["newspaper"]), reverse=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig: Excel shows Bangla correctly
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        summary = {"rows": len(rows), "stories_looked_at": self.seen, "requests": self.reader.requests,
                   "by_paper": {}, "by_type": {}, "years": sorted({r["date"][:4] for r in rows})}
        for r in rows:
            summary["by_paper"][r["newspaper"]] = summary["by_paper"].get(r["newspaper"], 0) + 1
            summary["by_type"][r["crime_type"]] = summary["by_type"].get(r["crime_type"], 0) + 1
        path.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        return summary
