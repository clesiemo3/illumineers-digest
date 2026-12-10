"""Review a locally built digest before it is pushed.

    python3 scripts/review_digest.py [YYYY-MM-DD]          # default: newest data/ folder
    python3 scripts/review_digest.py --base HEAD 2026-12-07  # compare against another git ref
    python3 scripts/review_digest.py card "Buzz Lightyear"  # look a card name up

Prints a Markdown report with four parts. They are flags for a person (or
Claude) to check, not verdicts:

1. Citations: bullets with no sources, sources that were never collected, and
   names or numbers in a bullet that none of its cited sources mention.
2. Card names: "Name - Version" strings that aren't in LorcanaJSON's card data,
   and the known card names the digest does mention.
3. Results: winners and decks that disagree across sources: the build's inkdecks
   items vs the freshly saved feed, check_feed.py's placeholder checks, bullets
   that name a different winner than the inkdecks item they cite, and winners
   that changed from the published version.
4. Diff vs the published version (origin/main by default).

Standard library only. Card data is cached in ~/.cache/illumineers-digest/.
"""

import argparse
import difflib
import json
import re
import subprocess
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECTIONS = ("tldr", "meta", "players", "news", "community")
CARDS_URL = "https://lorcanajson.org/files/current/en/allCards.json"
CARDS_CACHE = Path.home() / ".cache" / "illumineers-digest" / "allCards.json"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
WINNER = re.compile(r"Winner: (?P<winner>.+?) with a deck titled “(?P<deck>.+?)”")
FEED_WINNER = re.compile(r"Winner of the event: (?P<winner>.+?) with (?P<deck>.+?)\.\s*$")
NAME = re.compile(r"\b[A-Z][\w'’Øø-]*(?:\.[\w'’Øø-]+)*(?:\s+[A-Z][\w'’Øø-]*(?:\.[\w'’Øø-]+)*)*")
# Words that start sentences or are everywhere in Lorcana writing; not worth flagging.
COMMON = {
    "the", "a", "an", "and", "or", "but", "this", "that", "these", "those", "it", "its", "his", "her",
    "their", "our", "we", "you", "he", "she", "they", "in", "on", "at", "for", "from", "with", "after",
    "before", "if", "when", "while", "also", "so", "as", "to", "of", "by", "one", "two", "three",
    "lorcana", "disney", "ravensburger", "inkdecks", "worlds", "world", "championship", "champion",
    "amber", "amethyst", "emerald", "ruby", "sapphire", "steel", "core", "infinity", "constructed",
    "sealed", "super", "dlc", "ccq", "set", "deck", "decks", "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "sunday", "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december", "youtube", "bluesky", "reddit",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
    "x", "instagram", "facebook", "rules", "villainy", "check", "season", "top", "official",
}


def norm(s: str) -> str:
    s = re.sub(r"[‐-―−]", " ", s).translate(str.maketrans("ØøÆæ", "OoAa"))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def git_show(ref: str, path: str) -> str | None:
    r = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def bullets(summary: dict):
    for sec in SECTIONS:
        for b in summary.get(sec, []):
            yield sec, b


# --- 1. citations ------------------------------------------------------------

def check_citations(summary: dict, collected: dict) -> list[str]:
    by_id = {i["id"]: i for i in collected["items"]} | {t["id"]: t for t in collected["tournaments"]}
    out = []
    for sec, b in bullets(summary):
        srcs = b.get("sources", [])
        missing = [s for s in srcs if s not in by_id]
        if not srcs:
            out.append(f"- **{sec}** no sources: {b['text']}")
            continue
        if missing:
            out.append(f"- **{sec}** cites IDs that weren't collected ({', '.join(missing)}): {b['text']}")
        cited = norm(" ".join(
            f"{by_id[s].get('title', by_id[s].get('name', ''))} {by_id[s].get('text', '')} "
            f"{by_id[s].get('author', '')} {by_id[s].get('url', '')}"
            for s in srcs if s in by_id))
        unsupported = []
        # Numbers (player counts, dates) and capitalized names not found in any cited source.
        for n in re.findall(r"\b\d[\d,.]*\b", b["text"]):
            if norm(n) and norm(n) not in cited.split():
                unsupported.append(n)
        for m in NAME.finditer(b["text"]):
            name = m[0]
            # A lone capitalized word at the start of a sentence is just grammar.
            if " " not in name and re.search(r"(^|[.!?:]\s+)$", b["text"][:m.start()]):
                continue
            words = [w for w in norm(name).split() if w not in COMMON]
            if words and not all(w in cited for w in words):
                unsupported.append(name)
        if unsupported:
            uniq = list(dict.fromkeys(unsupported))
            out.append(f"- **{sec}** not in cited sources ({', '.join(srcs)}): "
                       f"{', '.join(f'`{u}`' for u in uniq)}\n  > {b['text']}")
    return out


# --- 2. card names -----------------------------------------------------------

def load_cards(max_age_days: float = 7) -> list[dict]:
    fresh = CARDS_CACHE.exists() and time.time() - CARDS_CACHE.stat().st_mtime < max_age_days * 86400
    if not fresh:
        try:
            req = urllib.request.Request(CARDS_URL, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
            json.loads(body)
            CARDS_CACHE.parent.mkdir(parents=True, exist_ok=True)
            CARDS_CACHE.write_bytes(body)
        except Exception as e:  # noqa: BLE001
            if not CARDS_CACHE.exists():
                raise SystemExit(f"Can't load card data from {CARDS_URL}: {e}")
            print(f"(card data refresh failed, using cached copy: {e})", file=sys.stderr)
    return json.loads(CARDS_CACHE.read_text())["cards"]


def card_index(cards):
    full = {norm(c.get("fullName") or c["name"]): c.get("fullName") or c["name"] for c in cards}
    names = {norm(c["name"]): c["name"] for c in cards}
    return full, names


def lookup(query: str, cards) -> list[str]:
    full, names = card_index(cards)
    q = norm(query)
    hits = sorted({v for k, v in full.items() if q in k})
    if hits:
        return hits
    close = difflib.get_close_matches(q, list(full) + list(names), n=8, cutoff=0.6)
    return [f"(no exact match; close: {full.get(c) or names.get(c)})" for c in close] or ["(not found)"]


def check_cards(summary: dict, cards) -> tuple[list[str], list[str]]:
    full, names = card_index(cards)
    text = "\n".join([summary.get("headline", "")] + [b["text"] for _, b in bullets(summary)])
    bad = []
    # "Name - Version" style full names, with a hyphen or dash between.
    for m in re.finditer(r"([A-Z][\w'’.]*(?:\s+[A-Z][\w'’.]*){0,4})\s+[-–—]\s+([A-Z][\w'’.,!]*(?:\s+[\w'’.,!]+){0,5})", text):
        cand = norm(f"{m[1]} {m[2]}")
        if not any(k.startswith(cand) or cand.startswith(k) for k in full if k.split()[0] == cand.split()[0]):
            bad.append(f"- `{m[0]}` is not a card in LorcanaJSON. Closest: "
                       + ", ".join(lookup(f"{m[1]} {m[2]}", cards)[:3]))
    # Capitalized phrases that are close to, but not, a card name ("Retro Device").
    known = set(names) | {norm(c.get("version") or "") for c in cards} | set(full)
    for m in set(NAME.findall(text)):
        words = norm(m).split()
        while words and words[0] in COMMON:  # "Amethyst Retro Device" -> "retro device"
            words.pop(0)
        n = " ".join(words)
        if " " not in m or len(words) < 2 or n in known:
            continue
        close = difflib.get_close_matches(n, list(known), n=1, cutoff=0.68)
        if close:
            bad.append(f"- `{m}` looks like a card name but isn't one. Closest: "
                       + ", ".join(lookup(close[0], cards)[:3]))
    t = f" {norm(text)} "
    found = sorted({v for k, v in names.items() if len(k) > 3 and f" {k} " in t and k not in COMMON})
    return bad, found


# --- 3. results --------------------------------------------------------------

def feed_winners(path: Path) -> dict[str, tuple[str, str]]:
    import xml.etree.ElementTree as ET
    if not path.exists():
        return {}
    out = {}
    for i in ET.fromstring(path.read_text(encoding="utf-8")).findall("./channel/item"):
        desc = re.sub(r"<[^>]+>", " ", i.findtext("description") or "").strip()
        if m := FEED_WINNER.search(desc):
            out[(i.findtext("link") or "").strip().rstrip("/")] = (m["winner"].strip(), m["deck"].strip())
    return out


def winners_named(text: str) -> list[str]:
    pat = r"([A-Z][\w'’.Øø-]*(?:\s+[A-Z][\w'’.Øø-]*){0,3})\s+(?:\([^)]*\)\s+)?(?:won|wins|took|is (?:the )?(?:\d{4} )?(?:[\w ]+ )?[Cc]hampion)"
    text = re.sub(r"\b(\w+)['’]s\s", "", text)  # "Austria's Jacob Frank" -> "Jacob Frank"
    return [m for m in re.findall(pat, text) if norm(m) not in COMMON]


def check_results(summary: dict, collected: dict, published: dict | None) -> list[str]:
    out = []
    items = {i["id"]: i for i in collected["items"]}
    built = {}
    for i in collected["items"]:
        if i["source"] == "inkdecks" and (m := WINNER.search(i["text"])):
            built[i["url"].rstrip("/")] = (i["title"], m["winner"], m["deck"])
    fresh = feed_winners(ROOT / "inkdecks.rss")
    for url, (title, w, d) in built.items():
        if url in fresh and fresh[url] != (w, d):
            out.append(f"- inkdecks changed since the build for **{title}**: built with {w} / “{d}”, "
                       f"feed now says {fresh[url][0]} / “{fresh[url][1]}”. Rebuild?")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_feed.py"), str(ROOT / "inkdecks.rss"),
                        "--now", f"{collected['end']}T23:59"], capture_output=True, text=True)
    out += [f"- check_feed: {line.strip()[2:]}" for line in r.stdout.splitlines() if line.strip().startswith("!")]

    for sec, b in bullets(summary):
        named = {norm(n) for n in winners_named(b["text"])}
        for s in b.get("sources", []):
            i = items.get(s)
            if not i or i["source"] != "inkdecks" or not (m := WINNER.search(i["text"])):
                continue
            w = norm(re.sub(r"^\[[^\]]*\]\s*", "", m["winner"]))  # drop a team tag like [uP.TA]
            if w not in norm(b["text"]):
                event = norm(i["title"]).split()
                # Only flag when the bullet seems to talk about this event's result.
                if named and any(word in norm(b["text"]) for word in event if len(word) > 3 and word not in COMMON):
                    out.append(f"- **{sec}** cites {s} ({i['title']}, winner {m['winner']}) but names "
                               f"{', '.join(sorted(named))}: {b['text']}")
        others = [items[s] for s in b.get("sources", []) if s in items and items[s]["source"] != "inkdecks"]
        for n in named:
            if others and not any(n in norm(f"{o['title']} {o['text']}") for o in others) \
                    and not any(n in norm(items[s]["text"]) for s in b.get("sources", []) if s in items):
                out.append(f"- **{sec}** names winner `{n}` that none of its sources mention: {b['text']}")
    if published:
        old = {norm(n) for _, b in bullets(published) for n in winners_named(b["text"])}
        new = {norm(n) for _, b in bullets(summary) for n in winners_named(b["text"])}
        if old - new:
            out.append(f"- winners in the published version but not this one: {', '.join(sorted(old - new))}")
        if new - old:
            out.append(f"- winners new in this version: {', '.join(sorted(new - old))}")
    return out


# --- 4. diff -----------------------------------------------------------------

def diff(summary: dict, published: dict | None, collected: dict, pub_collected: dict | None) -> list[str]:
    if not published:
        return ["- No published version (a new week)."]
    out = []
    if summary.get("headline") != published.get("headline"):
        out += [f"- Headline was: {published.get('headline')}", f"- Headline now: {summary.get('headline')}"]
    for sec in SECTIONS:
        old = [b["text"] for b in published.get(sec, [])]
        new = [b["text"] for b in summary.get(sec, [])]
        if old == new:
            continue
        out.append(f"\n**{sec}** ({len(old)} → {len(new)} bullets)")
        for line in difflib.unified_diff(old, new, lineterm="", n=0):
            if line.startswith(("---", "+++", "@@")):
                continue
            out.append(f"    {line}")
    if pub_collected:
        def counts(c):
            d = {}
            for i in c["items"]:
                d[i["source"]] = d.get(i["source"], 0) + 1
            return d
        a, b = counts(pub_collected), counts(collected)
        ch = [f"{s} {a.get(s, 0)}→{b.get(s, 0)}" for s in sorted(set(a) | set(b)) if a.get(s, 0) != b.get(s, 0)]
        if ch:
            out.append(f"\nCollected items changed: {', '.join(ch)}")
        if collected.get("errors"):
            out.append(f"Source errors in this build: {'; '.join(collected['errors'])}")
    return out or ["- No changes from the published version."]


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["card"]:
        cards = load_cards()
        for q in argv[1:]:
            print(f"{q}: " + "; ".join(lookup(q, cards)))
        return 0
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("date", nargs="?", help="digest date (data/ folder); default: newest")
    ap.add_argument("--base", default="origin/main", help="git ref of the published version")
    a = ap.parse_args(argv)
    slug = a.date or sorted(p.name for p in (ROOT / "data").iterdir() if p.is_dir())[-1]
    folder = ROOT / "data" / slug
    summary = json.loads((folder / "summary.json").read_text())
    collected = json.loads((folder / "collected.json").read_text())
    pub = git_show(a.base, f"data/{slug}/summary.json")
    pub_c = git_show(a.base, f"data/{slug}/collected.json")
    published = json.loads(pub) if pub else None
    pub_collected = json.loads(pub_c) if pub_c else None

    print(f"# Review of the {slug} digest ({collected['start']} to {collected['end']})\n")
    print(f"Headline: {summary.get('headline')}\n")
    sections = [
        ("1. Claims the cited sources don't back", check_citations(summary, collected)),
    ]
    cards = load_cards()
    bad, found = check_cards(summary, cards)
    sections.append(("2. Card names", bad + ([f"- Known cards mentioned: {', '.join(found)}"] if found else [])))
    sections.append(("3. Winners and decks", check_results(summary, collected, published)))
    sections.append((f"4. Diff vs published ({a.base})", diff(summary, published, collected, pub_collected)))
    for title, lines in sections:
        print(f"## {title}\n")
        print("\n".join(lines) if lines else "- Nothing flagged.")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
