import json
import unittest
from pathlib import Path

from wardflow import analyze, html_report


def dataset():
    return json.loads(Path(__file__).with_name("sample.json").read_text(encoding="utf-8"))


class CapacityAuditTests(unittest.TestCase):
    def test_sample_totals_match_manual_integrals(self):
        observation, stepdown = analyze(dataset())["wards"]
        for record, expected in [(observation, (4, 15, 93.75, 2, 3)), (stepdown, (3, 14, 87.5, 1.5, 1.5))]:
            keys = ["peak_census", "occupied_bed_hours", "occupancy_pct", "hours_over_capacity", "excess_bed_hours"]
            self.assertEqual(tuple(record[k] for k in keys), expected)

    def test_simultaneous_handoff_has_no_spurious_peak(self):
        data = dataset()
        first, second = data["stays"][:2]
        second["ward"] = first["ward"]
        data["stays"] = [second, first]
        ward = analyze(data)["wards"][0]
        self.assertEqual(ward["peak_census"], 1)
        self.assertEqual(len(ward["intervals"]), 2)
        self.assertEqual(ward["occupied_bed_hours"], 7.5)

    def test_overlaps_are_rejected_even_outside_window(self):
        data = dataset()
        data["window"] = {"start": "2026-02-01T00:00:00Z", "end": "2026-02-02T00:00:00Z"}
        data["stays"][0]["out"] = "2026-01-12T11:01:00Z"
        with self.assertRaisesRegex(ValueError, "overlapping"):
            analyze(data)

    def test_null_departure_clipped_and_offsets_normalized(self):
        data = dataset()
        data["stays"] = [{"encounter": "A", "ward": "Step-down", "in": "2026-01-12T02:00:00-06:00", "out": None}]
        empty, used = analyze(data)["wards"]
        self.assertEqual(empty["peak_census"], 0)
        self.assertEqual(used["occupied_bed_hours"], 8)

    def test_right_boundary_excluded(self):
        data = dataset()
        data["stays"] = [{"encounter": "A", "ward": "Observation", "in": data["window"]["end"], "out": None}]
        self.assertEqual(analyze(data)["wards"][0]["occupied_bed_hours"], 0)

    def test_rejects_offsetless_timestamps_and_zero_capacity(self):
        data = dataset()
        data["window"]["start"] = "2026-01-12T08:00:00"
        with self.assertRaisesRegex(ValueError, "UTC offset"):
            analyze(data)
        data = dataset()
        data["staffed_beds"]["Observation"] = 0
        with self.assertRaisesRegex(ValueError, "positive integer"):
            analyze(data)

    def test_html_escapes_ward_names(self):
        data = dataset()
        data["staffed_beds"]["<demo>"] = 1
        page = html_report(analyze(data))
        self.assertIn("&lt;demo&gt;", page)
        self.assertNotIn("<demo>", page)


if __name__ == "__main__":
    unittest.main()
