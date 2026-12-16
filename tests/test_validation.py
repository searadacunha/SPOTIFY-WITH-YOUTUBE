"""Validation and legacy database recovery regression tests."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from common import Track
from storage import Store


class ValidationTests(unittest.TestCase):
    def test_same_timestamp_uses_attempt_order_per_destination(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        first, second = ("tv", "player"), ("other", "player")
        a, b = "A" * 22, "B" * 22
        self.assertTrue(store.record_handled(a, first, "A" * 11, when=1))
        self.assertTrue(store.record_handled(b, first, "B" * 11, when=1))
        self.assertTrue(store.record_handled(a, second, "A" * 11, when=1))
        self.assertTrue(store.was_handled(b, first))
        self.assertFalse(store.record_handled(b, first, "B" * 11, when=1))
        self.assertTrue(store.record_handled(a, first, "A" * 11, when=1))
        self.assertTrue(store.was_handled(a, first))
        self.assertTrue(store.was_handled(a, second))

    def test_unreadable_diagnostic_never_overrides_or_erases_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.sqlite3"
            original = Store(path)
            original.record_handled("A" * 22, ("tv", "player"), "A" * 11)
            with original.db:
                original.db.execute("INSERT INTO state VALUES ('last_done', '{')")
            original.close()
            reopened = Store(path)
            try:
                self.assertIsNone(reopened.get_state("last_done"))
                self.assertTrue(reopened.was_handled("A" * 22, ("tv", "player")))
                self.assertEqual(reopened.db.execute(
                    "SELECT payload FROM state WHERE name='last_done'").fetchone()[0], "{")
            finally:
                reopened.close()

    def test_track_rejects_incomplete_or_malformed_metadata(self):
        valid = ("A" * 22, "Track", ("Artist",), 180)
        for values in (
            (None, *valid[1:]),
            (valid[0], None, valid[2], valid[3]),
            (valid[0], valid[1], (None,), valid[3]),
            (valid[0], valid[1], valid[2], "180"),
            (valid[0], valid[1], valid[2], True),
            (valid[0], valid[1], valid[2], float("nan")),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                Track(*values)

    def test_incomplete_legacy_last_done_does_not_prevent_startup(self):
        snapshots = [
            "invalid legacy payload",
            {"outcome": "sent", "track_id": "A" * 22},
            {"outcome": "sent", "track_id": "A" * 22,
             "destination": "not a destination", "time": 1},
            {"outcome": "sent", "track_id": "A" * 22,
             "destination": ["tv", "smarttube"], "time": float("nan")},
        ]
        for snapshot in snapshots:
            with self.subTest(snapshot=snapshot), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "legacy.sqlite3"
                with sqlite3.connect(path) as db:
                    db.execute("CREATE TABLE state (name TEXT PRIMARY KEY, payload TEXT)")
                    db.execute("INSERT INTO state VALUES ('last_done', ?)",
                               (json.dumps(snapshot),))
                store = Store(path)
                try:
                    self.assertFalse(store.was_handled("A" * 22, ("tv", "smarttube")))
                finally:
                    store.close()


if __name__ == "__main__":
    unittest.main()
