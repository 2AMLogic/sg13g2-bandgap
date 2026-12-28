"""Offline checks of mc_stats.py on synthetic run directories (stdlib only)."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("mc_stats.py")


def make_run(path, section, points):
    """points: {corner: [vref, ...]}"""
    (path / "artifacts").mkdir(parents=True)
    request = {
        "corners": {
            "process": [
                {
                    "name": "stat",
                    "sections": [{"lib": "x/cornerMOShv.lib", "section": section}],
                }
            ]
        },
        "monte_carlo": {"seed": 1},
    }
    units = [
        {
            "corner_id": f"{corner}/mc{i}",
            "status": "pass",
            "monte_carlo": {"seed": i},
            "measurements": [{"name": "vref_v", "value": value}],
        }
        for corner, values in points.items()
        for i, value in enumerate(values)
    ]
    for name, data in [
        ("request.json", request),
        ("envelope.json", {"corners": units}),
        ("inputs.json", {"dut_sha256": path.name}),
        ("artifacts/batch-shards.json", {"shards": [{"job_id": "j"}]}),
    ]:
        (path / name).write_text(json.dumps(data))


class McStatsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def run_stats(self, label, base, revised):
        return subprocess.run(
            [sys.executable, SCRIPT, self.root / "out", f"{label}={base},{revised}"],
            check=False,
            capture_output=True,
            text=True,
        )

    def outputs(self):
        return sorted(p.name for p in self.root.glob("out*"))

    def test_rejects_population_label_that_disagrees_with_a_request(self):
        base, revised = self.root / "base", self.root / "rev"
        make_run(base, "mos_tt_stat", {"p": [1.0, 1.1]})
        make_run(revised, "mos_tt_mismatch", {"p": [1.0, 1.1]})
        for label in ("mos_tt_stat", "mos_tt_mismatch"):
            self.assertNotEqual(self.run_stats(label, base, revised).returncode, 0)
        self.assertEqual(self.outputs(), [])

    def test_sparse_points_are_marked_and_others_kept(self):
        full = [1.0 + 0.001 * i for i in range(20)]
        points = {"full": full, "two": [1.0, 1.1], "one": [1.0]}
        base, revised = self.root / "base", self.root / "rev"
        make_run(base, "mos_tt_stat", points)
        make_run(revised, "mos_tt_stat", points)
        result = self.run_stats("mos_tt_stat", base, revised)
        self.assertEqual(result.returncode, 0, result.stderr)
        with (self.root / "out-paired.csv").open() as handle:
            rows = {r["corner"]: r for r in csv.DictReader(handle)}
        self.assertEqual(rows["full"]["ratio_ci95_low"], "1.000")
        self.assertEqual(rows["two"]["paired_draws"], "2")
        self.assertEqual(rows["two"]["std_ratio"], "1.000")
        self.assertEqual(rows["two"]["ratio_ci95_low"], "unavailable")
        self.assertEqual(rows["one"]["std_ratio"], "unavailable")
        self.assertEqual(rows["one"]["baseline_std_mv"], "unavailable")

    def test_existing_output_leaves_nothing_partial(self):
        base, revised = self.root / "base", self.root / "rev"
        make_run(base, "mos_tt_stat", {"p": [1.0, 1.1]})
        make_run(revised, "mos_tt_stat", {"p": [1.0, 1.1]})
        (self.root / "out-jobs.csv").write_text("keep")
        self.assertNotEqual(self.run_stats("mos_tt_stat", base, revised).returncode, 0)
        self.assertEqual(self.outputs(), ["out-jobs.csv"])
        self.assertEqual((self.root / "out-jobs.csv").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
