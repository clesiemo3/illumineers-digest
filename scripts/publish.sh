#!/bin/bash
# Build a digest on this machine, then commit and push it so GitHub Pages deploys it.
# Any arguments are passed to `digest build`, e.g. scripts/publish.sh --days 3
#
# Environment:
#   NO_PUSH=1          commit, but don't push.
#   STOP_AFTER=feed    only refresh the inkdecks feed and run check_feed.py.
#   STOP_AFTER=build   refresh, check and build into data/ and site/, then stop:
#                      no commit, no push (for reviewing a rebuild first).
#   SKIP_FEED_CHECK=1  build even if check_feed.py objects.
#   NO_NOTIFY=1        no macOS notifications.
set -euo pipefail

# launchd starts jobs with a bare PATH; add where uv and claude usually live.
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

cd "$(dirname "$0")/.."
echo "=== $(date '+%Y-%m-%d %H:%M:%S') digest run ==="

# macOS notification, so a failed Monday run doesn't go unnoticed.
# Set NO_NOTIFY=1 to turn them off.
notify() { # subtitle message [url to open on click]
  [ "${NO_NOTIFY:-}" = "1" ] && return 0
  # terminal-notifier: a click opens the URL, or does nothing. osascript notes open Script Editor.
  command -v terminal-notifier >/dev/null &&
    terminal-notifier -title "Illumineers Digest" -subtitle "$1" -message "$2" ${3:+-open "$3"} >/dev/null 2>&1 && return 0
  osascript -e "display notification \"$2\" with title \"Illumineers Digest\" subtitle \"$1\"" >/dev/null 2>&1 || true
}
build_log="$(mktemp)"
on_exit() {
  local status=$?
  rm -f "$build_log" inkdecks.rss.new
  # Under scripts/run-job.sh (RUN_JOB set), the wrapper sends the failure alert.
  if [ "$status" -ne 0 ] && [ -z "${RUN_JOB:-}" ]; then
    notify "Digest run failed" "Nothing was published. See ~/Library/Logs/illumineers-digest.log"
  fi
}
trap on_exit EXIT

# Prefer a long-lived token from `claude setup-token`, kept in the login keychain,
# over the regular Claude Code login, which can expire between Monday runs.
if token="$(security find-generic-password -s illumineers-digest-claude-token -w 2>/dev/null)"; then
  export CLAUDE_CODE_OAUTH_TOKEN="$token"
  echo "Using the Claude token from the keychain."
fi

# Without keepalives, ssh waits for hours on a connection that died while the Mac
# slept. These give up about a minute after it stops answering.
export GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=15 -o ServerAliveCountMax=3"

retry() { # command... : up to 3 tries, for network steps that are safe to repeat
  local try
  for try in 1 2 3; do
    "$@" && return 0
    echo "Try $try of 3 failed: $*"
    [ "$try" = 3 ] || sleep "${RETRY_WAIT:-20}"
  done
  return 1
}

# Only the fetch is retried: a rebase conflict needs a person.
retry git fetch --quiet origin
git rebase --autostash --quiet '@{upstream}'

# Refresh the saved inkdecks feed. Only replace the old copy when the download
# succeeds and is actually RSS, so a Cloudflare block page never overwrites it.
feed_ok=1
if curl -fsS -o inkdecks.rss.new https://inkdecks.com/lorcana-tournaments/feed.rss \
    && grep -q "<rss" inkdecks.rss.new; then
  mv inkdecks.rss.new inkdecks.rss
  echo "Downloaded a fresh inkdecks feed."
else
  feed_ok=0
  echo "inkdecks feed download failed; using the saved copy." >&2
fi

# Don't publish from a stale feed or one with placeholder winners. Exit 75 means
# "try again later": the launchd job has later start times that retry.
# SKIP_FEED_CHECK=1 publishes anyway (e.g. a rebuild you've checked by hand).
if [ "${SKIP_FEED_CHECK:-}" != "1" ] || [ "${STOP_AFTER:-}" = "feed" ]; then
  python3 scripts/check_feed.py inkdecks.rss || exit $?
fi
if [ "${STOP_AFTER:-}" = "feed" ]; then
  exit 0
fi

uv run digest build "$@" 2>&1 | tee "$build_log"

# Sources that failed but didn't stop the build ("  ! reddit: ...", "web search failed").
problems=$(grep -cE '^  ! |web search failed' "$build_log" || true)
[ "$feed_ok" = 1 ] || problems=$((problems + 1))

if [ "${STOP_AFTER:-}" = "build" ]; then
  echo "Built locally; STOP_AFTER=build so nothing was committed or pushed."
  git status --short data site
  exit 0
fi

git add data site
if git diff --cached --quiet; then
  echo "Nothing new to publish."
  exit 0
fi
git commit --quiet -m "Digest for $(date +%F)"
if [ "${NO_PUSH:-}" = "1" ]; then
  echo "Committed locally; NO_PUSH=1 so not pushing."
  exit 0
fi
retry git push --quiet
echo "Pushed. GitHub Pages will deploy the new digest."

if [ "$problems" -gt 0 ]; then
  notify "Published with $problems source problem(s)" "Some sources failed. See ~/Library/Logs/illumineers-digest.log" "https://clesiemo3.com/illumineers-digest/"
else
  notify "Digest published" "This week's digest is on its way to the site." "https://clesiemo3.com/illumineers-digest/"
fi
