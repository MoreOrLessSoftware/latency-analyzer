"""
Tests for the by-source chart: what the camera, Sunshine and Moonlight each measure on the host present's timeline.
Run with: python -m unittest discover -s tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analyzer"))

import phases  # noqa: E402

# Medians from a 119.88 Hz run at 97 fps with RTSS
FULL = {
    "frames_to_white": 24.87, "frames_to_black": 26.84,
    "host present -> capture": 6.13,
    "capture -> sent": 3.62,
    "capture -> client present (Moonlight's capture to present)": 11.62,
    "first packet -> client present": 7.86,
}


def medians(values):
    return values.get


class SourceRowsTest(unittest.TestCase):
    def test_places_each_source_on_the_host_presents_timeline(self):
        rows, marks, notes = phases.source_rows(medians(FULL), "white")
        self.assertEqual([label for label, _ in rows], ["Camera", "Sunshine", "Moonlight"])
        camera, sunshine, moonlight = (segs for _, segs in rows)
        self.assertEqual(camera, [("Host present → photon, to white (camera)", phases.CAMERA, 0.0, 24.87)])
        self.assertEqual([(k, s, v) for _, k, s, v in sunshine], [(phases.HOST, 0.0, 6.13), (phases.HOST, 6.13, 3.62)])
        # Moonlight starts at Sunshine's capture, split at the first packet, and the camera's remainder follows it
        self.assertEqual([k for _, k, _, _ in moonlight], [phases.CLIENT, phases.CLIENT, phases.DERIVED])
        self.assertAlmostEqual(moonlight[0][2], 6.13)
        self.assertAlmostEqual(moonlight[0][3], 11.62 - 7.86)
        self.assertAlmostEqual(moonlight[1][2], 6.13 + 11.62 - 7.86)
        self.assertAlmostEqual(moonlight[1][3], 7.86)
        self.assertAlmostEqual(moonlight[2][2], 6.13 + 11.62)
        self.assertAlmostEqual(moonlight[2][3], 24.87 - 6.13 - 11.62)
        # Sunshine's capture, Moonlight's span and the remainder add up to the camera's measurement
        self.assertAlmostEqual(moonlight[2][2] + moonlight[2][3], 24.87)
        self.assertEqual([name for name, _ in marks], ["capture", "client present"])
        self.assertAlmostEqual(marks[1][1], 6.13 + 11.62)
        self.assertEqual(notes, [])

    def test_each_direction_uses_its_own_camera_median(self):
        rows, _, _ = phases.source_rows(medians(FULL), "black")
        self.assertEqual(rows[0][1][0][3], 26.84)
        self.assertAlmostEqual(rows[2][1][-1][3], 26.84 - 6.13 - 11.62)

    def test_moonlight_in_one_piece_without_the_first_packet(self):
        values = {k: v for k, v in FULL.items() if k != "first packet -> client present"}
        rows, _, _ = phases.source_rows(medians(values), "white")
        moonlight = rows[2][1]
        self.assertEqual([(n, k) for n, k, _, _ in moonlight], [
            ("Capture → client present (Moonlight)", phases.CLIENT),
            ("Client present → photon (camera minus Sunshine and Moonlight)", phases.DERIVED)])
        # A first packet outside Moonlight's span can't split it either
        rows, _, _ = phases.source_rows(medians(dict(FULL, **{"first packet -> client present": 12.0})), "white")
        self.assertEqual(len(rows[2][1]), 2)

    def test_sunshine_without_its_send_time(self):
        values = {k: v for k, v in FULL.items() if k != "capture -> sent"}
        rows, _, _ = phases.source_rows(medians(values), "white")
        self.assertEqual([n for n, _, _, _ in rows[1][1]], ["Host present → capture (test app and Sunshine)"])

    def test_without_moonlight_the_rest_is_capture_to_photon(self):
        values = {k: v for k, v in FULL.items() if "client present" not in k}
        rows, marks, notes = phases.source_rows(medians(values), "white")
        self.assertEqual([label for label, _ in rows], ["Camera", "Sunshine", "Rest"])
        self.assertEqual(rows[2][1], [("Capture → photon (camera minus Sunshine)", phases.DERIVED, 6.13, 24.87 - 6.13)])
        self.assertEqual(marks, [("capture", 6.13)])
        self.assertEqual(notes, [])

    def test_nothing_to_place_without_sunshines_capture_or_the_camera(self):
        self.assertEqual(phases.source_rows(medians({"frames_to_white": 24.87}), "white"), ([], [], []))
        self.assertEqual(phases.source_rows(medians({"host present -> capture": 6.13}), "white"), ([], [], []))
        self.assertEqual(phases.source_chart(medians({"frames_to_white": 24.87})), "")

    def test_logs_ending_after_the_photon_leave_the_rest_empty(self):
        # Clocks that don't line up: Sunshine and Moonlight end 0.5 ms after the camera's photon
        values = dict(FULL, frames_to_white=6.13 + 11.62 - 0.5)
        rows, _, notes = phases.source_rows(medians(values), "white")
        self.assertEqual(rows[2][1][-1][3], 0.0)
        self.assertEqual(len(notes), 1)
        self.assertIn("end 0.50 ms after the camera's photon", notes[0])
        # Without Moonlight, a capture after the photon
        rows, _, notes = phases.source_rows(medians({"frames_to_white": 5.0, "host present -> capture": 6.13}), "white")
        self.assertEqual(rows[2][1][0][3], 0.0)
        self.assertEqual(len(notes), 1)


class SourceChartTest(unittest.TestCase):
    def test_draws_a_bar_for_each_source(self):
        svg = phases.source_chart(medians(FULL))
        self.assertIn('aria-label="Host present to photon, by source"', svg)
        for label in ("Camera", "Sunshine", "Moonlight"):
            self.assertIn(f">{label}</text>", svg)
        self.assertIn('class="seg camera"', svg)
        self.assertIn('class="seg derived"', svg)
        self.assertIn('<pattern id="hatch-derived"', svg)
        # Dashed lines where the sources meet
        self.assertEqual(svg.count('class="mark"'), 2)
        self.assertIn(">client present</text>", svg)
        self.assertIn("Camera minus the others: client present → photon", svg)
        self.assertIn("Frames turning black only differ in the camera&#39;s total and the worked-out span (+1.97 ms here).", svg)

    def test_notes_clocks_that_dont_line_up(self):
        svg = phases.source_chart(medians(dict(FULL, frames_to_white=17.0, frames_to_black=None)))
        self.assertIn("the clocks they were placed with don&#x27;t line up", svg)
        self.assertNotIn("Frames turning black", svg)

    def test_without_moonlight(self):
        values = {k: v for k, v in FULL.items() if "client present" not in k}
        svg = phases.source_chart(medians(values), "black")
        self.assertIn(">Rest</text>", svg)
        self.assertNotIn("Moonlight", svg)
        self.assertIn("Camera minus Sunshine: capture → photon", svg)
        self.assertIn("Medians for frames turning black", svg)
        self.assertEqual(svg.count('class="mark"'), 1)


if __name__ == "__main__":
    unittest.main()
