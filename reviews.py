#!/usr/bin/env python3
"""Aggregate competitor app-store reviews (Apple App Store + Google Play) into SQLite.

Usage:
  python reviews.py fetch                  # pull new reviews for every competitor in config.yaml
  python reviews.py fetch --only Wahed     # just one competitor
  python reviews.py stats [--days 30]      # rating summary per competitor/store
  python reviews.py export reviews.csv     # dump everything to CSV
  python reviews.py digest [--days 7]      # LLM summary (needs ANTHROPIC_API_KEY)

Sources:
  iOS:     Apple's public customer-reviews RSS feed (no key, ~500 newest per storefront)
  Android: google-play-scraper (scrapes public pages; rate-limited, may break on format changes)
"""
import argparse
import csv
import json
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

import requests
import yaml

DB_DEFAULT = "reviews.db"
UA = "Mozilla/5.0 (compatible; review-aggregator/1.0)"

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
  store TEXT NOT NULL,            -- 'ios' | 'android'
  review_id TEXT NOT NULL,
  competitor TEXT NOT NULL,
  app_id TEXT NOT NULL,
  country TEXT,
  rating INTEGER,
  title TEXT,
  text TEXT,
  author TEXT,
  app_version TEXT,
  review_date TEXT,               -- ISO 8601 UTC
  thumbs_up INTEGER,
  developer_reply TEXT,
  fetched_at TEXT NOT NULL,
  PRIMARY KEY (store, review_id)
);
CREATE INDEX IF NOT EXISTS idx_reviews_date ON reviews (competitor, review_date);
"""


# ---------------------------------------------------------------- iOS
def _label(d, key):
    v = d.get(key)
    return v.get("label") if isinstance(v, dict) else None


def parse_ios_entries(entries, competitor, app_id, country):
    """Normalize Apple RSS 'entry' items. The first entry of a feed can be app metadata
    (it has no 'im:rating'); those are skipped."""
    if isinstance(entries, dict):  # a feed with one entry returns a dict, not a list
        entries = [entries]
    out = []
    for e in entries or []:
        if "im:rating" not in e:
            continue
        out.append({
            "store": "ios",
            "review_id": e["id"]["label"],
            "competitor": competitor,
            "app_id": app_id,
            "country": country,
            "rating": int(_label(e, "im:rating")),
            "title": _label(e, "title"),
            "text": _label(e, "content"),
            "author": (e.get("author") or {}).get("name", {}).get("label"),
            "app_version": _label(e, "im:version"),
            "review_date": _label(e, "updated"),
            "thumbs_up": int(_label(e, "im:voteSum") or 0),
            "developer_reply": None,  # not exposed by the RSS feed
        })
    return out


def fetch_ios(competitor, app_id, country, max_pages, session=None, sleep=1.0):
    s = session or requests.Session()
    rows = []
    for page in range(1, max_pages + 1):
        url = (f"https://itunes.apple.com/{country}/rss/customerreviews/"
               f"page={page}/id={app_id}/sortby=mostrecent/json")
        r = s.get(url, headers={"User-Agent": UA}, timeout=20)
        if r.status_code == 404:
            break
        r.raise_for_status()
        entries = r.json().get("feed", {}).get("entry")
        batch = parse_ios_entries(entries, competitor, app_id, country)
        if not batch:
            break
        rows += batch
        time.sleep(sleep)
    return rows


# ------------------------------------------------------------ Android
def normalize_play(items, competitor, package, country):
    out = []
    for it in items:
        at = it.get("at")
        if isinstance(at, datetime):
            at = at.replace(tzinfo=timezone.utc).isoformat() if at.tzinfo is None else at.astimezone(timezone.utc).isoformat()
        out.append({
            "store": "android",
            "review_id": it["reviewId"],
            "competitor": competitor,
            "app_id": package,
            "country": country,
            "rating": it.get("score"),
            "title": None,  # Play reviews have no title
            "text": it.get("content"),
            "author": it.get("userName"),
            "app_version": it.get("reviewCreatedVersion") or it.get("appVersion"),
            "review_date": at,
            "thumbs_up": it.get("thumbsUpCount") or 0,
            "developer_reply": it.get("replyContent"),
        })
    return out


def fetch_android(competitor, package, country, lang, max_reviews):
    from google_play_scraper import Sort, reviews  # imported lazily
    items, token = [], None
    while len(items) < max_reviews:
        batch, token = reviews(package, lang=lang, country=country, sort=Sort.NEWEST,
                               count=min(200, max_reviews - len(items)),
                               continuation_token=token)
        items += batch
        if not batch or token is None:
            break
        time.sleep(1.0)
    return normalize_play(items, competitor, package, country)


# ------------------------------------------------------------ storage
def connect(path):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def upsert(db, rows):
    """Insert new reviews; update ones whose text/rating/reply changed (users edit reviews).
    Returns the number of previously unseen reviews."""
    now = datetime.now(timezone.utc).isoformat()
    new = 0
    for r in rows:
        exists = db.execute("SELECT 1 FROM reviews WHERE store=? AND review_id=?",
                            (r["store"], r["review_id"])).fetchone()
        r = {**r, "fetched_at": now}
        if exists:
            db.execute("""UPDATE reviews SET rating=:rating, title=:title, text=:text,
                          developer_reply=:developer_reply, thumbs_up=:thumbs_up, fetched_at=:fetched_at
                          WHERE store=:store AND review_id=:review_id""", r)
        else:
            db.execute("""INSERT INTO reviews VALUES (:store,:review_id,:competitor,:app_id,:country,
                          :rating,:title,:text,:author,:app_version,:review_date,:thumbs_up,
                          :developer_reply,:fetched_at)""", r)
            new += 1
    db.commit()
    return new


# ------------------------------------------------------------ commands
def cmd_fetch(args):
    cfg = yaml.safe_load(open(args.config))
    d = cfg.get("defaults", {})
    db = connect(args.db)
    session = requests.Session()
    for c in cfg["competitors"]:
        if args.only and c["name"].lower() != args.only.lower():
            continue
        get = lambda k: c.get(k, d.get(k))
        if c.get("ios_id") and not args.android_only:
            for country in get("ios_countries"):
                try:
                    rows = fetch_ios(c["name"], c["ios_id"], country, get("ios_max_pages"), session)
                    print(f"[ios]     {c['name']:<11} {country}: {len(rows):>4} fetched, {upsert(db, rows):>4} new")
                except Exception as e:  # keep going: one broken source shouldn't stop the run
                    print(f"[ios]     {c['name']:<11} {country}: ERROR {e}", file=sys.stderr)
        if c.get("android_package") and not args.ios_only:
            for country in get("android_countries"):
                try:
                    rows = fetch_android(c["name"], c["android_package"], country,
                                         get("android_lang"), get("android_max_reviews"))
                    print(f"[android] {c['name']:<11} {country}: {len(rows):>4} fetched, {upsert(db, rows):>4} new")
                except Exception as e:
                    print(f"[android] {c['name']:<11} {country}: ERROR {e}", file=sys.stderr)


def since(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def cmd_stats(args):
    db = connect(args.db)
    q = """SELECT competitor, store, COUNT(*), ROUND(AVG(rating),2),
                  ROUND(100.0*SUM(rating<=2)/COUNT(*),1)
           FROM reviews WHERE review_date >= ? GROUP BY competitor, store ORDER BY competitor, store"""
    print(f"{'competitor':<12}{'store':<9}{'n':>6}{'avg':>7}{'%1-2★':>8}   (last {args.days} days)")
    for row in db.execute(q, (since(args.days),)):
        print(f"{row[0]:<12}{row[1]:<9}{row[2]:>6}{row[3]:>7}{row[4]:>8}")


def cmd_export(args):
    db = connect(args.db)
    cur = db.execute("SELECT * FROM reviews ORDER BY review_date DESC")
    with open(args.path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([c[0] for c in cur.description])
        w.writerows(cur)
    print(f"wrote {args.path}")


def cmd_digest(args):
    import anthropic  # pip install anthropic
    db = connect(args.db)
    rows = db.execute("""SELECT competitor, store, rating, COALESCE(title,''), text FROM reviews
                         WHERE review_date >= ? AND text IS NOT NULL AND length(text) > 20
                         ORDER BY competitor, review_date DESC""", (since(args.days),)).fetchall()
    if not rows:
        sys.exit("no reviews in that window")
    by = {}
    for comp, store, rating, title, text in rows:
        by.setdefault(comp, []).append(f"[{store} {rating}★] {title} {text}"[:400])
    blob = "\n\n".join(f"## {c}\n" + "\n".join(v[:150]) for c, v in by.items())
    msg = anthropic.Anthropic().messages.create(
        model=args.model, max_tokens=2000,
        messages=[{"role": "user", "content":
            "You are a product analyst for a halal robo-advisor. Below are recent app-store reviews of "
            "competitor apps. For each competitor give: top complaints, top praise, feature requests. "
            "Then list 3 opportunities for us. Be specific and cite review counts roughly.\n\n" + blob}])
    print(msg.content[0].text)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", default=DB_DEFAULT)
    p.add_argument("--config", default="config.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch"); f.add_argument("--only"); f.add_argument("--ios-only", action="store_true")
    f.add_argument("--android-only", action="store_true"); f.set_defaults(fn=cmd_fetch)
    s = sub.add_parser("stats"); s.add_argument("--days", type=int, default=30); s.set_defaults(fn=cmd_stats)
    e = sub.add_parser("export"); e.add_argument("path"); e.set_defaults(fn=cmd_export)
    g = sub.add_parser("digest"); g.add_argument("--days", type=int, default=7)
    g.add_argument("--model", default="claude-sonnet-5-5"); g.set_defaults(fn=cmd_digest)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
