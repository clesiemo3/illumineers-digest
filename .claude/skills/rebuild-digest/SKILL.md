---
name: rebuild-digest
description: Rebuild one week's Illumineers Digest locally, review it for unsourced claims, unknown card names and conflicting winners, preview it, and push only after the user says go. Use when the user says "rebuild the digest", "redo this week's digest", "the digest has the wrong winner", "add this to the digest and rebuild", or runs /rebuild-digest [YYYY-MM-DD].
---

# /rebuild-digest [YYYY-MM-DD]

Rebuilds a published (or not-yet-published) weekly digest after a problem: a stale
inkdecks feed (Oct 26: 4 events instead of 11), placeholder winners (Dec 7: Worlds),
or a source the collectors missed. Past rebuilds: `git show d4257b6`.

Work from the repo root (`~/code/lorcana/illumineers-digest`). Use `NO_NOTIFY=1` on every
`publish.sh` call here, so the user doesn't get Monday-job notifications.

**Never push before the user's explicit go-ahead in step 7.** Facts must be real: every
claim needs a collected source, and card names must exist in card data.

## 1. Pick the week and check the tree

- Week = the argument, else the newest folder in `data/`. Digests are keyed by their end
  date (a Monday), and the build covers the 7 days before it, so the build needs `--end <week>`.
- `git status --short data site inbox.md` must be clean. If not, stop and ask: a previous
  unpushed rebuild may be sitting there.
- Note what is published: `git log --oneline -3 -- data/<week>` and the headline in
  `site/digests/<week>.json`.

## 2. Refresh the feed and show what's wrong

```bash
NO_NOTIFY=1 STOP_AFTER=feed scripts/publish.sh
```

This pulls, downloads `inkdecks.rss` (keeping the old copy if Cloudflare blocks it) and runs
`scripts/check_feed.py`. Exit 75 means stale or placeholder results; show the `!` lines.
For a past week, also run `python3 scripts/check_feed.py --now <week>T23:59` so the
placeholder checks look at that week's events.

If the download failed and the feed is stale, ask the user to save a fresh copy from the
browser (`https://inkdecks.com/lorcana-tournaments/feed.rss` → `mv ~/Downloads/feed.rss
inkdecks.rss`). Never try to get past Cloudflare.

## 3. Collect corrections and extra sources

Ask the user (one question) what's wrong and whether they have sources to add. Also read
the entries in `inbox.md` dated inside the week's window.

- A correction must come with a URL the digest can cite (an official post, an event page).
  Add it to `inbox.md` as `- URL — note` under a `## YYYY-MM-DD` heading dated inside the
  window (start <= date <= week, where start is 7 days before). The note text is what Claude reads, so state the fact plainly.
- If the user has no URL, offer to search for one. Add only a URL you actually opened that
  states the fact. Otherwise leave the claim out; never write an uncited correction.
- Don't edit `summary.json` or the HTML by hand: everything goes through a build.

## 4. Rebuild locally (no commit, no push)

Run in the background (Claude calls take a few minutes):

```bash
NO_NOTIFY=1 STOP_AFTER=build scripts/publish.sh --end <week>
```

Add `SKIP_FEED_CHECK=1` only if the user has seen step 2's warnings and wants to go ahead.
It ends by listing the changed files under `data/` and `site/`. Check the log for
`  ! ` source errors and `web search failed`, and report them.

## 5. Review pass

```bash
python3 scripts/review_digest.py <week>
```

It compares against `origin/main` (the published version) and prints four sections. These
are flags to triage, not verdicts; many are false positives (sentence-initial words, place
names, event names):

1. **Claims the cited sources don't back**: bullets with no sources or uncollected IDs, and
   names or numbers in a bullet that none of its cited items mention. For each flag, open
   the cited items in `data/<week>/collected.json` and decide: supported, unsupported, or
   needs the source page read.
2. **Card names**: `Name - Version` strings missing from LorcanaJSON, phrases close to a
   card name but not one ("Retro Device" vs Retro Evolution Device), and the known card
   names mentioned. Then read every bullet yourself for card names the script can't spot
   and check each with `python3 scripts/review_digest.py card "<name>" ...`. Deck nicknames
   are fine when they're clearly deck names; a named card that doesn't exist is not.
3. **Winners and decks**: inkdecks results that changed after the build, `check_feed.py`
   placeholder warnings, bullets naming a winner other than the inkdecks event they cite,
   winners no source mentions, and winners added or dropped vs the published version. Any
   real conflict (two sources, two winners) must be resolved with a corroborating official
   source, or the bullet must say the result is unconfirmed.
4. **Diff vs published**: headline, bullet-level changes per section, and collected-item
   counts by source.

Summarize for the user: what changed, what you verified, and every unresolved flag. If a
flag is a real error, fix the input (inbox entry, fresher feed) and go back to step 4.
Don't patch the output.

## 6. Preview

Start the `digest-site` server from `.claude/launch.json` with `preview_start` and open
`http://localhost:8431/digests/<week>.html` in the browser pane. Check at ~375 px and
~1400 px wide: headline, the corrected bullets, citation popovers, the source list. Also
glance at `http://localhost:8431/` (the archive) for the new headline.

## 7. STOP: ask for the go-ahead

End the turn with the review summary and the question: push the rebuilt <week> digest?
Wait for the user's own yes in chat. If they decline, offer to undo the local rebuild with
`git restore data site` (and `git restore inbox.md` if they don't want the entry kept).

## 8. Commit, push, watch

Only after the yes. Stage explicit paths, never `git add -A`:

```bash
git add data/<week> site/digests/<week>.html site/digests/<week>.json site/feed.xml site/index.html inbox.md
git commit -F- <<'EOF'
Rebuild <week> digest with <what was fixed, e.g. confirmed Worlds result>

<One or two sentences: what changed in the inputs (fresh inkdecks feed, inbox entry for
the official post naming X) and why.>

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
git push
```

Then verify the deploy:

- `gh run list --workflow digest.yml -L 1`, then `gh run watch <id> --exit-status`.
- `curl -s https://clesiemo3.com/illumineers-digest/digests/<week>.json` shows the new
  headline (Pages can lag a minute), and the live page has the corrected bullets.

Report what was pushed (commit hash), the run result and what the live check showed.
