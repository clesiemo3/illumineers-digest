"""Tests for scripts/check_feed.py. Run: uv run python -m unittest discover tests"""

import importlib.util
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "check_feed", Path(__file__).resolve().parent.parent / "scripts" / "check_feed.py")
check_feed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_feed)

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)  # the Worlds Monday


def feed(*events, posted="Mon, 07 Dec 2026 09:00:00 +0000"):
    items = "".join(
        f"<item><title>{t}</title><pubDate>{posted}</pubDate><description>{t} (US) took place on "
        f"{d} featuring {n} players.{f' Winner of the event: {w} with {deck}.' if w else ''}"
        f"</description></item>"
        for t, d, n, w, deck in events)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{items}</channel></rss>'


def check(xml):
    return check_feed.problems(xml, NOW, timedelta(days=3), timedelta(days=8), 64)


class CheckFeedTest(unittest.TestCase):
    def test_worlds_placeholder_flagged(self):
        # The first Dec 7 feed: one player "won" Core and Infinity with the same deck title.
        xml = feed(("Worlds Core", "December 4, 2026", 38, "TT_Cav0", "Ruby Emerald"),
                   ("Worlds Infinity", "December 4, 2026", 38, "TT_Cav0", "Ruby Emerald"))
        found = check(xml)
        self.assertEqual(len(found), 1)
        self.assertIn("placeholder?", found[0])

    def test_worlds_confirmed_passes(self):
        # The corrected feed: the champion is on every page, but with different decks.
        xml = feed(("Worlds Sealed", "December 4, 2026", 38, "RHS_Jacob Frank", "Jacob F's Deck"),
                   ("Worlds Core", "December 4, 2026", 38, "RHS_Jacob Frank", "Send me"),
                   ("Worlds Infinity", "December 4, 2026", 38, "RHS_Jacob Frank", "Raven’s crime"))
        self.assertEqual(check(xml), [])

    def test_stale_feed_flagged(self):
        xml = feed(("CCQ", "November 28, 2026", 120, "A", "Deck"), posted="Mon, 30 Nov 2026 09:00:00 +0000")
        self.assertTrue(any(p.startswith("stale") for p in check(xml)))

    def test_big_event_without_winner_flagged(self):
        xml = feed(("CCQ Big", "December 5, 2026", 170, None, None),
                   ("Weekly", "December 5, 2026", 12, None, None))
        found = check(xml)
        self.assertEqual(len(found), 1)
        self.assertIn("CCQ Big", found[0])

    def test_saved_feed_parses(self):
        saved = Path(__file__).resolve().parent.parent / "inkdecks.rss"
        if not saved.exists():
            self.skipTest("no saved inkdecks.rss")
        check_feed.problems(saved.read_text(encoding="utf-8"), NOW, timedelta(days=3), timedelta(days=8), 64)

    def test_main_exit_codes(self):
        saved = Path(__file__).resolve().parent.parent / "inkdecks.rss"
        if not saved.exists():
            self.skipTest("no saved inkdecks.rss")
        self.assertEqual(check_feed.main([str(saved), "--now", "2027-01-30T00:00"]), check_feed.TEMPFAIL)
        self.assertEqual(check_feed.main(["/nonexistent.rss"]), 1)


if __name__ == "__main__":
    unittest.main()
