# Illumineers Digest

Weekly (Monday) and on-demand public Lorcana news digest: tournaments, news, community,
summarized by Claude with a citation on every bullet. Public:
`https://clesiemo3.com/illumineers-digest/` (GitHub Pages). GitHub repo is
`illumineers-digest`, same as this folder. Python, Jinja templates.

## Commands
- `uv sync`
- `uv run digest build` (last 7 days), `--days 3` (on demand), `--no-ai` (no Claude calls),
  `--backend api` (bills the API instead of the subscription).
- `uv run digest render <YYYY-MM-DD>`: re-render a saved digest after template edits.
- No tests yet. After code changes, run a `--no-ai` build and open the page.

## Pipeline
collect → web search → summarize → render → publish. Citations to IDs that weren't collected
are dropped in code, and web-search stories are kept only if their URL came back in that
run's search, so links can't be invented. Tournament stats are computed in Python, not by Claude.

## Sources (decisions are settled; don't reopen unless the user does)
- inkdecks RSS: used with the owner's permission, titles/descriptions/links only, never
  decklists. Cloudflare blocks our scripts; the user saves `inkdecks.rss` from the browser
  (git-ignored; >3 days old warns). Don't try to get around Cloudflare.
- Lorcanahunter: off (`tournaments.lorcanahunter: false`).
- Reddit: off since 2026-11-23 (public RSS and new API access ended). Use `inbox.md`.
- Facebook group: `inbox.md` only; never scrape. X/Twitter: no API; Bluesky + web search.
- `inbox.md` format: `- URL — note` under a `## YYYY-MM-DD` heading, then rebuild.
- Config: `config/sources.yaml`, `config/accounts.yaml` (both git-ignored locally).

## Fan content credit
- `templates/_credit.html.j2` is Ravensburger's required credit, word for word ("Fan content" in `../CLAUDE.md`). The index
  and every digest include it (added to the 10 issues published before 2026-12-23 by editing only their footers).

## Schedule and publish
- Built at home on the Pi, not in Actions (sources block cloud IPs).
- `scripts/publish.sh [build args]`: pull, build, commit and push `data/` + `site/`.
  `NO_PUSH=1` commits only; `STOP_AFTER=feed` (refresh + check) or `STOP_AFTER=build` (no commit). `.github/workflows/digest.yml` deploys `site/` to Pages on push.
- Runs on the Pi: `lorcana-job@illumineers-digest.timer`, log `~/logs/lorcana-jobs/illumineers-digest.log` there (`/pi`).
  Mondays 9:00. `scripts/install-schedule.sh` is the old Mac schedule; don't install it alongside.
- Use `/deploy` for ad-hoc publishes; verify the Pages run and the live page.

## Gotchas
- Failures have been silent before (OAuth login expired, stale inkdecks feed, a bad Pages
  artifact). After a scheduled run, check the log and the live page, not just the exit code.
- If a published digest is wrong (e.g. a placeholder winner), rebuild that date and push,
  but confirm with the user before pushing a rebuilt digest. Use `/rebuild-digest [YYYY-MM-DD]`
  (review with `scripts/review_digest.py`, preview, then push only on the user's yes).
- Podcast show notes live in `../rov-podcast`, not here; this repo only supplies the digest.
- Subscription backend is for this personal digest only; don't use it to serve others.
