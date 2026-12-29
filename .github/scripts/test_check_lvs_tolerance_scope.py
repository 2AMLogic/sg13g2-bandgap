#!/usr/bin/env python3
"""Self-test for check_lvs_tolerance_scope.py. Stdlib only.

    python3 .github/scripts/test_check_lvs_tolerance_scope.py
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from _ci_common import Report
from check_lvs_tolerance_scope import check

TOP = "layout/bandgap_top/lvs_report.json"


def tolerated(reference: str, name: str = "l_um", cls: str = "rppd") -> dict:
    return {
        "category": "device.parameter_tolerated",
        "device": {"class": cls, "reference": reference},
        "property": {"name": name},
    }


def problems(
    findings: list[dict],
    rel: str = TOP,
    tolerance: float = 0.002,
    **overrides: object,
) -> list[str]:
    data = {
        "parameter_tolerance": tolerance,
        "mismatches": findings,
        "category_counts": {"device.parameter_tolerated": len(findings)} if findings else {},
        **overrides,
    }
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / rel
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        report = Report()
        check(Path(tmp), report)
        return report.problems


class ToleranceScope(unittest.TestCase):
    def test_folded_resistors_pass(self) -> None:
        self.assertEqual(
            problems([tolerated("X1_R1", "r"), tolerated("X3_RPU", cls="rhigh")]), []
        )

    def test_straight_trim_unit_is_rejected(self) -> None:
        # Negative control: RU128 at l=3.435u against the drawn 3.430u is
        # absorbed by klt 0.10.9 (error count unchanged) as these two findings.
        found = problems([tolerated("U128", "r"), tolerated("U128")])
        self.assertEqual(len(found), 2)
        self.assertIn("U128", found[0])

    def test_sg13cmos5l_folded_resistors_pass(self) -> None:
        for cell, names in (("amp", ["B"]), ("top", ["X2_RB", "X3_RPU"])):
            rel = f"layout/sg13cmos5l-bandgap_{cell}/lvs_report.json"
            findings = [tolerated(n, cls="rhigh") for n in names]
            self.assertEqual(problems(findings, rel=rel), [])

    def test_sg13cmos5l_top_rppd_is_rejected(self) -> None:
        # The cell's tolerance also reaches its `rppd` devices; none is listed.
        rel = "layout/sg13cmos5l-bandgap_top/lvs_report.json"
        self.assertEqual(len(problems([tolerated("X1_R1")], rel=rel)), 1)

    def test_width_of_a_folded_resistor_is_rejected(self) -> None:
        self.assertEqual(len(problems([tolerated("X1_R1", "w_um")])), 1)

    def test_wider_tolerance_is_rejected(self) -> None:
        self.assertEqual(len(problems([], tolerance=0.01)), 1)

    def test_tolerance_on_an_unlisted_cell_is_rejected(self) -> None:
        self.assertEqual(len(problems([], rel="layout/bandgap_amp/lvs_report.json")), 1)

    def test_compact_report_is_rejected(self) -> None:
        # `klt lvs --omit-mismatches`: totals survive, the detail does not.
        found = problems(
            [],
            mismatches_omitted=True,
            category_counts={"device.parameter_tolerated": 8},
        )
        self.assertEqual(len(found), 1)
        self.assertIn("total of 8", found[0])

    def test_partial_detail_is_rejected(self) -> None:
        counts = {"device.parameter_tolerated": 2}
        self.assertEqual(
            len(problems([tolerated("X1_R1")], category_counts=counts)), 1
        )

    def test_missing_category_counts_is_rejected(self) -> None:
        self.assertEqual(len(problems([], category_counts=None)), 1)


if __name__ == "__main__":
    unittest.main()
