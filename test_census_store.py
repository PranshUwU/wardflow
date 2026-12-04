import json
import sqlite3
import unittest
from pathlib import Path

from census_store import import_shift, lookup


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.shift = json.loads(Path(__file__).with_name("sample.json").read_text())
        import_shift(self.db, self.shift)

    def test_boundary_and_timezone(self):
        at = "2026-01-12T05:30:00-04:00"
        self.assertEqual(lookup(self.db, "Observation", at)["occupied"], 4)
        self.assertIsNone(lookup(self.db, "Observation", "2026-01-12T16:00:00Z"))

    def test_replay_replaces_shift(self):
        self.shift["staffed_beds"]["Observation"] = 3
        import_shift(self.db, self.shift)
        self.assertEqual(lookup(self.db, "Observation", "2026-01-12T10:00:00Z")["beds"], 3)

    def test_overlapping_import_preserves_previous_shift(self):
        self.shift["window"]["end"] = "2026-01-12T15:00:00Z"
        with self.assertRaisesRegex(ValueError, "overlapping"):
            import_shift(self.db, self.shift)
        self.assertEqual(lookup(self.db, "Step-down", "2026-01-12T15:30:00Z")["occupied"], 1)
