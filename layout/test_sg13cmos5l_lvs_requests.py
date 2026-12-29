#!/usr/bin/env python3
"""The SG13CMOS5L LVS requests must actually check the bias resistor (#1002).

Without ``reference.device_bulk`` the two-terminal reference card never pairs
with the three-terminal extracted ``rhigh``, and halving ``RB`` leaves the
LVS verdict unchanged.

Run from the repo root::

    python3 layout/test_sg13cmos5l_lvs_requests.py
"""

import json
import pathlib
import unittest

LAYOUT = pathlib.Path(__file__).resolve().parent


def load(cell: str, name: str) -> dict:
    return json.loads((LAYOUT / f"sg13cmos5l-{cell}" / name).read_text())


class ResistorLvsTest(unittest.TestCase):
    def test_requests_compare_rhigh_with_bulk_on_vss(self):
        for cell in ("bandgap_amp", "bandgap_top"):
            with self.subTest(cell=cell):
                request = load(cell, "lvs_request.json")
                self.assertEqual(request["reference"]["device_bulk"]["rhigh"], "vss")
                options = request["options"]
                self.assertEqual(options["compare_parameters"]["rhigh"], ["R", "L", "W"])
                self.assertEqual(options["parameter_tolerance"], 0.002)

    def test_amplifier_report_matches_every_device_and_net(self):
        report = load("bandgap_amp", "lvs_report.json")
        self.assertEqual(report["status"], "match")
        for kind in ("devices", "nets"):
            counts = report["counts"][kind]
            self.assertEqual(counts["matched"], counts["layout"], kind)
            self.assertEqual(counts["matched"], counts["reference"], kind)


if __name__ == "__main__":
    unittest.main()
