#!/usr/bin/env python3
"""Daily arXiv paper queue. Standard library only.

  papers.py fetch            add today's announced papers (RSS)
  papers.py fetch --days 4   backfill missed days (arXiv API)
  papers.py titles           list the titles of unscored papers (--offset N for more)
  papers.py shortlist ID...  keep these for abstract review, screen out all other
                             unscored papers (--none to screen out every one)
  papers.py pending          print a batch of unscored papers as JSON
  papers.py save FILE        save scores: [{"id": "...", "score": 0-10, "reason": "..."}]
  papers.py digest           print the best unsent papers as JSON
  papers.py mark-sent ID...  mark papers as delivered
  papers.py stats            count papers by status

Status goes new -> scored -> sent.
"""
import argparse
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RSS_NS = {
    "arxiv": "http://arxiv.org/schemas/atom",
    "dc": "http://purl.org/dc/elements/1.1/",
}
ATOM_NS = {"a": "http://www.w3.org/2005/Atom"}
API_PAGE = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    id         TEXT PRIMARY KEY,   -- arXiv ID without version
    title      TEXT NOT NULL,
    abstract   TEXT NOT NULL,
    authors    TEXT NOT NULL,
    categories TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'scored', 'sent')),
    score      REAL,
    reason     TEXT,
    fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at    TEXT
)
"""


def clean(text):
    return " ".join((text or "").split())


def strip_version(arxiv_id):
    return re.sub(r"v\d+$", "", arxiv_id.strip())


def http_get(url, attempts=4):
    request = urllib.request.Request(url, headers={"User-Agent": "arxiv-paper-queue/1.0"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError) as error:
            code = getattr(error, "code", None)
            retryable = code is None or code == 429 or code >= 500
            if not retryable or attempt == attempts - 1:
                raise
            time.sleep(5 * 2**attempt)


def parse_rss(data, include_cross_lists):
    wanted = {"new", "cross"} if include_cross_lists else {"new"}
    for item in ET.fromstring(data).iter("item"):
        if item.findtext("arxiv:announce_type", "", RSS_NS) not in wanted:
            continue
        description = item.findtext("description", "")
        yield {
            "id": strip_version(item.findtext("link", "").split("/abs/")[-1]),
            "title": clean(item.findtext("title")),
            "abstract": clean(description.split("Abstract:", 1)[-1]),
            "authors": clean(item.findtext("dc:creator", "", RSS_NS)),
            "categories": " ".join(c.text for c in item.findall("category") if c.text),
        }


def parse_atom(data):
    for entry in ET.fromstring(data).findall("a:entry", ATOM_NS):
        yield {
            "id": strip_version(entry.findtext("a:id", "", ATOM_NS).split("/abs/")[-1]),
            "title": clean(entry.findtext("a:title", "", ATOM_NS)),
            "abstract": clean(entry.findtext("a:summary", "", ATOM_NS)),
            "authors": ", ".join(
                clean(n.text) for n in entry.findall("a:author/a:name", ATOM_NS)
            ),
            "categories": " ".join(
                c.get("term", "") for c in entry.findall("a:category", ATOM_NS)
            ),
        }


def fetch_api(categories, days):
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    query = "({}) AND submittedDate:[{:%Y%m%d%H%M} TO {:%Y%m%d%H%M}]".format(
        " OR ".join(f"cat:{c}" for c in categories), start, now
    )
    offset = 0
    while True:
        params = urllib.parse.urlencode({
            "search_query": query, "start": offset, "max_results": API_PAGE,
            "sortBy": "submittedDate", "sortOrder": "descending",
        })
        page = list(parse_atom(http_get(f"https://export.arxiv.org/api/query?{params}")))
        yield from page
        if len(page) < API_PAGE:
            return
        offset += API_PAGE
        time.sleep(3)  # arXiv asks API clients to wait 3 seconds between requests


def cmd_fetch(db, config, args):
    if args.days:
        papers = fetch_api(config["categories"], args.days)
    else:
        url = "https://rss.arxiv.org/rss/" + "+".join(config["categories"])
        papers = parse_rss(http_get(url), config["include_cross_lists"])
    seen = added = 0
    for paper in papers:
        seen += 1
        added += db.execute(
            "INSERT OR IGNORE INTO papers (id, title, abstract, authors, categories) "
            "VALUES (:id, :title, :abstract, :authors, :categories)", paper
        ).rowcount
    print(f"{seen} papers in feed, {added} new to the queue")


def cmd_titles(db, config, args):
    total = db.execute("SELECT COUNT(*) FROM papers WHERE status = 'new'").fetchone()[0]
    rows = db.execute(
        "SELECT id, title FROM papers WHERE status = 'new' ORDER BY id LIMIT ? OFFSET ?",
        (args.limit, args.offset),
    ).fetchall()
    for row in rows:
        print(row["id"], row["title"])
    end = args.offset + len(rows)
    more = f"; continue with --offset {end}" if end < total else "; end of list"
    print(f"[{len(rows)} shown, {end} of {total}{more}]")


def cmd_shortlist(db, config, args):
    keep = {strip_version(i) for i in args.ids}
    if bool(keep) == args.none:
        sys.exit("error: give the IDs to keep, or --none; nothing changed")
    new = {r["id"] for r in db.execute("SELECT id FROM papers WHERE status = 'new'")}
    if keep - new:
        sys.exit(f"error: not unscored papers: {sorted(keep - new)}; nothing changed")
    # Screened-out papers get no score, so they can never reach a digest.
    db.executemany(
        "UPDATE papers SET status = 'scored', reason = 'screened out by title' WHERE id = ?",
        [(i,) for i in new - keep],
    )
    print(f"{len(keep)} kept for abstract review, {len(new - keep)} screened out")


def cmd_pending(db, config, args):
    rows = db.execute(
        "SELECT id, title, abstract, authors FROM papers WHERE status = 'new' "
        "ORDER BY id LIMIT ?", (args.limit or config["batch_size"],)
    )
    print(json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=1))


def cmd_save(db, config, args):
    text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text("utf-8")
    items = json.loads(text)
    if not isinstance(items, list):
        sys.exit("error: expected a JSON list; nothing saved")
    for item in items:
        score = item.get("score") if isinstance(item, dict) else None
        if type(score) not in (int, float) or not 0 <= score <= 10 or "id" not in item:
            sys.exit(f"error: need an id and a score from 0 to 10: {item!r}; nothing saved")
    saved, skipped = 0, []
    for item in items:
        paper_id = strip_version(str(item["id"]))
        changed = db.execute(
            "UPDATE papers SET status = 'scored', score = ?, reason = ? "
            "WHERE id = ? AND status != 'sent'",
            (item["score"], str(item.get("reason", "")), paper_id),
        ).rowcount
        saved += changed
        if not changed:
            skipped.append(paper_id)
    left = db.execute("SELECT COUNT(*) FROM papers WHERE status = 'new'").fetchone()[0]
    print(f"{saved} scores saved, {left} papers still pending")
    if skipped:
        print("skipped (unknown or already sent):", ", ".join(skipped))


def cmd_digest(db, config, args):
    rows = db.execute(
        "SELECT id, title, authors, score, reason, 'https://arxiv.org/abs/' || id AS url "
        "FROM papers WHERE status = 'scored' AND score >= ? "
        "ORDER BY score DESC, id DESC LIMIT ?",
        (config["min_score"], config["digest_size"]),
    )
    print(json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=1))


def cmd_mark_sent(db, config, args):
    count = 0
    for paper_id in args.ids:
        count += db.execute(
            "UPDATE papers SET status = 'sent', sent_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND status = 'scored'", (strip_version(paper_id),)
        ).rowcount
    print(f"{count} of {len(args.ids)} papers marked sent")


def cmd_stats(db, config, args):
    for row in db.execute("SELECT status, COUNT(*) AS n FROM papers GROUP BY status"):
        print(f"{row['status']}: {row['n']}")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--db", default=HERE / "papers.db", help="database file")
    commands = parser.add_subparsers(required=True)

    p = commands.add_parser("fetch")
    p.add_argument("--days", type=int, help="backfill this many days using the API")
    p.set_defaults(run=cmd_fetch)
    p = commands.add_parser("titles")
    p.add_argument("--limit", type=int, default=150)
    p.add_argument("--offset", type=int, default=0)
    p.set_defaults(run=cmd_titles)
    p = commands.add_parser("shortlist")
    p.add_argument("ids", nargs="*")
    p.add_argument("--none", action="store_true", help="screen out every unscored paper")
    p.set_defaults(run=cmd_shortlist)
    p = commands.add_parser("pending")
    p.add_argument("--limit", type=int)
    p.set_defaults(run=cmd_pending)
    p = commands.add_parser("save")
    p.add_argument("file", help="JSON file, or - for stdin")
    p.set_defaults(run=cmd_save)
    p = commands.add_parser("digest")
    p.set_defaults(run=cmd_digest)
    p = commands.add_parser("mark-sent")
    p.add_argument("ids", nargs="+")
    p.set_defaults(run=cmd_mark_sent)
    p = commands.add_parser("stats")
    p.set_defaults(run=cmd_stats)

    args = parser.parse_args()
    config = json.loads((HERE / "config.json").read_text("utf-8"))
    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    try:
        with db:  # commits on success, rolls back on error
            db.execute(SCHEMA)
            args.run(db, config, args)
    finally:
        db.close()


if __name__ == "__main__":
    main()
