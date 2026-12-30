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
  papers.py authors ID...    print each paper's author block, for institutions
  papers.py mark-sent ID...  mark papers as delivered
  papers.py load FILE        rebuild the queue from saved day records (JSON lines)
  papers.py record FILE      write today's day record; --message FILE, --state, --fetch-failed
  papers.py send FILE        post a text file to the Slack workflow in $SLACK_WEBHOOK
  papers.py stats            count papers by status

Status goes new -> scored -> sent.
"""
import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
RSS_NS = {
    "arxiv": "http://arxiv.org/schemas/atom",
    "dc": "http://purl.org/dc/elements/1.1/",
}
ATOM_NS = {"a": "http://www.w3.org/2005/Atom"}
API_PAGE = 500
TIMEZONE = ZoneInfo("Asia/Jerusalem")
WORKFLOW_SLOTS = 4  # the Slack workflow has title1-title4 and text1-text4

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


def author_block(paper_id):
    """Text above the abstract. The feed and API do not carry institutions."""
    pdf = http_get(f"https://export.arxiv.org/pdf/{paper_id}", attempts=2)
    text = subprocess.run(
        ["pdftotext", "-l", "1", "-", "-"], input=pdf, capture_output=True, check=True, timeout=60
    ).stdout.decode("utf-8", "replace")
    return clean(re.split(r"\bA\s?bstract\b", text, maxsplit=1, flags=re.I)[0])


def cmd_authors(db, config, args):
    for paper_id in map(strip_version, args.ids):
        try:
            print(f"{paper_id}: {author_block(paper_id)[:1500]}")
        except Exception as error:
            print(f"{paper_id}: unavailable ({type(error).__name__})")
        time.sleep(3)


def cmd_mark_sent(db, config, args):
    count = 0
    for paper_id in args.ids:
        count += db.execute(
            "UPDATE papers SET status = 'sent', sent_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND status = 'scored'", (strip_version(paper_id),)
        ).rowcount
    print(f"{count} of {len(args.ids)} papers marked sent")


def today():
    return datetime.now(TIMEZONE).date()


def date_range(start, end):
    if start >= end:
        return f"{end.day} {end:%B}"
    if start.month == end.month:
        return f"{start.day}-{end.day} {end:%B}"
    return f"{start.day} {start:%B} - {end.day} {end:%B}"


def cmd_load(db, config, args):
    """Each line is {"id": "YYYY-MM-DD", "data": <day record>}, as the database exports it."""
    text = Path(args.file).read_text("utf-8") if args.file != "none" else ""
    days = sorted(
        ((d["id"], d["data"]) for d in map(json.loads, filter(str.strip, text.splitlines()))),
        key=lambda day: day[0],
    )
    # Day records keep only IDs, so papers already dealt with come back without text.
    add = (
        "INSERT OR IGNORE INTO papers (id, title, abstract, authors, categories, status, reason) "
        "VALUES (?, '', '', '', '', 'scored', 'seen on an earlier day')"
    )
    for _, day in days:
        db.executemany(add, [(i,) for i in day["seen"]])
        for p in day["leftover"]:
            db.execute(add, (p["id"],))
            db.execute(
                "UPDATE papers SET title = ?, authors = ?, score = ?, reason = ? "
                "WHERE id = ? AND status != 'sent'",
                (p["title"], p["authors"], p["score"], p["reason"], p["id"]),
            )
        for i in day["digest"]:
            db.execute(add, (i,))
            db.execute("UPDATE papers SET status = 'sent' WHERE id = ?", (i,))
    print(f"{len(days)} day records loaded")
    unsent = [day_id for day_id, day in days if day["state"] != "sent"]
    if unsent:
        print("UNSENT digests:", ", ".join(unsent))
    if any(day_id == today().isoformat() for day_id, _ in days):
        print("TODAY already has a record")
    end = today()
    fetched = [day_id for day_id, day in days if day["fetched"] and day_id < end.isoformat()]
    start = date.fromisoformat(fetched[-1]) + timedelta(days=1) if fetched else end
    print("DATES covered:", date_range(start, end))
    # arXiv announces nothing on Saturday or Sunday, so only skipped weekdays count.
    skipped = [start + timedelta(days=i) for i in range((end - start).days)]
    if any(day.weekday() < 5 for day in skipped):
        # Announcements trail submissions by up to about four days over a weekend.
        print(f"MISSED days: also run fetch --days {len(skipped) + 5}")


def cmd_record(db, config, args):
    left = db.execute("SELECT COUNT(*) FROM papers WHERE status = 'new'").fetchone()[0]
    if left:
        sys.exit(f"error: {left} papers still unscored; nothing written")
    def ids(where):
        return [r["id"] for r in db.execute(f"SELECT id FROM papers WHERE {where} ORDER BY id")]
    leftover = db.execute(
        "SELECT id, title, authors, score, reason FROM papers "
        "WHERE status = 'scored' AND score >= ? ORDER BY id", (config["min_score"],)
    )
    record = {
        "state": args.state,
        "fetched": not args.fetch_failed,
        "seen": ids("title != ''"),
        "digest": ids("status = 'sent' AND sent_at IS NOT NULL"),
        "leftover": [dict(r) for r in leftover],
        "message": Path(args.message).read_text("utf-8"),
    }
    Path(args.file).write_text(json.dumps(record, ensure_ascii=False), "utf-8")
    print(f"record for {today()}: {len(record['seen'])} seen, {len(record['digest'])} in digest, "
          f"{len(record['leftover'])} left over")


def workflow_fields(text):
    """Slack does not format text inside a workflow variable, so the workflow itself makes
    title1-title4 bold. Every variable is always sent; unused ones are empty."""
    fields = {"header": ""}
    for n in range(1, WORKFLOW_SLOTS + 1):
        fields[f"title{n}"] = fields[f"text{n}"] = ""
    header, papers = [], []
    for block in re.split(r"\n\s*\n", text.strip()):
        first, _, rest = block.partition("\n")
        title = re.fullmatch(r"\*(.+)\*", first.strip())
        if title and rest.strip():
            papers.append((title.group(1), rest.strip()))
        elif papers:
            sys.exit("error: text after the papers that is not a paper; not sent")
        else:
            header.append(block)
    if len(papers) > WORKFLOW_SLOTS:
        sys.exit(f"error: more than {WORKFLOW_SLOTS} papers; not sent")
    fields["header"] = "\n".join(header)
    for n, (title, body) in enumerate(papers, 1):
        fields[f"title{n}"], fields[f"text{n}"] = title, body
    return fields


def cmd_send(db, config, args):
    # Never print the URL: anyone who has it can post to the workflow.
    url = os.environ.get("SLACK_WEBHOOK", "").strip()
    if not url.startswith("https://hooks.slack.com/"):
        sys.exit("error: SLACK_WEBHOOK is missing or not a Slack URL; not sent")
    text = Path(args.file).read_text("utf-8").strip()
    if not text:
        sys.exit("error: empty message; not sent")
    request = urllib.request.Request(
        url, data=json.dumps(workflow_fields(text)).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:  # one attempt only: a retry after a timeout could deliver twice
        with urllib.request.urlopen(request, timeout=30) as response:
            ok = json.loads(response.read()).get("ok") is True
    except urllib.error.HTTPError as error:
        sys.exit(f"error: Slack refused the message (HTTP {error.code}); not sent")
    except Exception as error:
        sys.exit(f"error: no clear answer from Slack ({type(error).__name__}); may have been sent")
    if not ok:
        sys.exit("error: Slack did not accept the message")
    print("accepted by Slack")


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
    p = commands.add_parser("authors")
    p.add_argument("ids", nargs="+")
    p.set_defaults(run=cmd_authors)
    p = commands.add_parser("mark-sent")
    p.add_argument("ids", nargs="+")
    p.set_defaults(run=cmd_mark_sent)
    p = commands.add_parser("load")
    p.add_argument("file", help="exported day records, or none on the first run")
    p.set_defaults(run=cmd_load)
    p = commands.add_parser("record")
    p.add_argument("file")
    p.add_argument("--message", required=True, help="text file with the digest message")
    p.add_argument("--state", choices=["pending", "sent"], default="pending")
    p.add_argument("--fetch-failed", action="store_true")
    p.set_defaults(run=cmd_record)
    p = commands.add_parser("send")
    p.add_argument("file", help="text file with the message")
    p.set_defaults(run=cmd_send)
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
