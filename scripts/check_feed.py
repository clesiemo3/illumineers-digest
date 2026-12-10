"""Preflight for the Monday digest: is the saved inkdecks feed fresh and final?

    python3 scripts/check_feed.py [inkdecks.rss] [--max-age-days 3] [--now 2026-12-07T09:00]

Exit 0 when the feed is fine, 75 (EX_TEMPFAIL, "try again later") when it is
stale or still shows placeholder results, 1 when it can't be read at all.
Standard library only, so it runs before `uv sync`.

Placeholder checks, from past bad weeks:
- Worlds 2026 (Dec 7): the first feed listed one player as the winner of two
  different Worlds events with the same deck title ("Ruby Emerald"). The real
  results named the champion on each page with a different deck each time. So
  the same winner *and* the same deck title on separate events is flagged.
- A big event (default 64+ players) whose description has no winner yet.
"""

import argparse
import email.utils
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

TEMPFAIL = 75
DESCRIPTION = re.compile(
    r"\((?P<country>[A-Z]{2})\) took place on (?P<date>\w+ \d{1,2}, \d{4})"
    r"(?: featuring (?P<players>\d+) players)?\."
    r"(?: Winner of the event: (?P<winner>.+?) with (?P<deck>.+?)\.)?\s*$"
)


def problems(xml: str, now: datetime, max_age: timedelta, window: timedelta, big: int) -> list[str]:
    root = ET.fromstring(xml)
    items = root.findall("./channel/item")
    if not items:
        return ["the feed has no events"]
    out = []

    published = [email.utils.parsedate_to_datetime(d) for i in items if (d := i.findtext("pubDate"))]
    if published:
        newest = max(published)
        if now - newest > max_age:
            out.append(f"stale: newest event was posted {newest:%a %b %d} "
                       f"({(now - newest).days} days ago). Save a fresh copy from the browser.")

    seen = defaultdict(list)  # (winner, date, deck) -> titles
    for i in items:
        title = (i.findtext("title") or "").strip()
        m = DESCRIPTION.search(re.sub(r"<[^>]+>", " ", i.findtext("description") or "").strip())
        if not m:
            continue
        when = datetime.strptime(m["date"], "%B %d, %Y").replace(tzinfo=timezone.utc)
        if now - when > window:
            continue
        players = int(m["players"] or 0)
        if not m["winner"]:
            if players >= big:
                out.append(f"no winner yet for {title} ({players} players, {m['date']})")
            continue
        seen[(m["winner"].strip(), m["date"], m["deck"].strip().lower())].append(title)
    for (winner, day, deck), titles in seen.items():
        if len(set(titles)) > 1:
            out.append(f"placeholder? {winner} is listed as winning {len(set(titles))} events on {day} "
                       f"with the same deck title \"{deck}\": {'; '.join(sorted(set(titles)))}")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("feed", nargs="?", default=str(Path(__file__).resolve().parent.parent / "inkdecks.rss"))
    ap.add_argument("--max-age-days", type=float, default=3, help="newest item must be newer than this")
    ap.add_argument("--window-days", type=float, default=8, help="only check events this recent")
    ap.add_argument("--big-event", type=int, default=64, help="players at which a missing winner matters")
    ap.add_argument("--now", help="pretend it's this ISO time (for tests)")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now).replace(tzinfo=timezone.utc) if a.now else datetime.now(timezone.utc)
    try:
        xml = Path(a.feed).read_text(encoding="utf-8")
        found = problems(xml, now, timedelta(days=a.max_age_days), timedelta(days=a.window_days), a.big_event)
    except (OSError, ET.ParseError) as e:
        print(f"inkdecks feed check: can't read {a.feed}: {e}", file=sys.stderr)
        return 1
    if found:
        print("inkdecks feed check: not publishing yet.")
        for p in found:
            print(f"  ! {p}")
        return TEMPFAIL
    print("inkdecks feed check: fresh, no placeholder winners.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
