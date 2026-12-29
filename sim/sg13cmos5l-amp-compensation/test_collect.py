"""Offline checks of collect.py on synthetic run and job directories (stdlib only)."""

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("collect.py")
KEY = "stat/3.630V/-40C/mc0"
LIBS = ["cornerPNP.lib", "cornerMOShv.lib", "cornerRES.lib"]
SECTIONS = ["stat", "mos_tt_mismatch", "res_stat"]
# Recorded from klt's own expansion of this point (request seed 20261113).
SEEDS = {
    "process_seed": 698837671,
    "mismatch_seed": 438713978,
    "rndseed": 1272277293,
    "seed_scope": "point",
}
CAMPAIGN = {
    "models": {"pdk": "p"},
    "corners": {
        "process": [
            {
                "name": "stat",
                "sections": [
                    {"lib": f"models/{lib}", "section": section}
                    for lib, section in zip(LIBS, SECTIONS)
                ],
            }
        ],
        "supply_v": {"Vvdd": [3.63]},
        "temperature_c": [-40],
    },
    "monte_carlo": {"n": 2, "seed": 20261113, "vary": "both", "seed_scope": "point"},
    "analysis": {"kind": "tran", "args": "2u 2m"},
    "measurements": [{"name": "vref_v", "spice": ".meas vref_v at=2m"}],
    "options": {"timeout_s": 20},
}
SHARD = {
    "models": CAMPAIGN["models"],
    "analysis": CAMPAIGN["analysis"],
    "measurements": CAMPAIGN["measurements"],
    "options": {"timeout_s": 8, "waveforms": False},
    "_explicit_points": [
        {
            "process": "stat",
            "process_sections": SECTIONS,
            "process_section_libs": LIBS,
            "supply_v": {"Vvdd": 3.63},
            "temperature_c": -40,
            "sample_index": 0,
            "mc_seed": SEEDS,
            "variant": None,
            "supply_waveforms": [],
        }
    ],
}


def files(path):
    return {p: p.read_bytes() for p in path.rglob("*") if p.is_file()}


class CollectTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_dir = self.root / "run"
        (self.run_dir / "artifacts").mkdir(parents=True)
        for name, text in [
            ("deck.cir", "deck"),
            ("bandgap_top.spice", "dut"),
            ("request.json", json.dumps(CAMPAIGN)),
            ("inputs.json", "{}"),
            ("envelope.json", "source envelope"),
            ("artifacts/batch-shards.json", "klt resume map"),
        ]:
            (self.run_dir / name).write_text(text)

    def job(self, name, request=SHARD, status="pass", models="m"):
        path = self.root / name
        path.mkdir()
        seeds = request.get("_explicit_points", SHARD["_explicit_points"])[0]["mc_seed"]
        report = {
            "environment": {
                "netlist_closure": [
                    {"sha256": hashlib.sha256(t).hexdigest()} for t in (b"deck", b"dut")
                ],
                "corner_section_libs": [{"name": "l", "sha256": models}],
                "osdi_preload": [],
            },
            "corners": [
                {
                    "corner_id": KEY,
                    "status": status,
                    "monte_carlo": {
                        "seed": seeds["rndseed"],
                        "process_seed": seeds["process_seed"],
                        "mismatch_seed": seeds["mismatch_seed"],
                    },
                    "measurements": [{"name": "vref_v", "value": 1.2}],
                    "diagnostics": [{"code": status}],
                }
            ],
        }
        (path / "report.json").write_text(json.dumps(report))
        (path / "request.json").write_text(json.dumps(request))
        return path

    def collect(self, *jobs, out="out"):
        before = files(self.run_dir)
        result = subprocess.run(
            [sys.executable, SCRIPT, self.run_dir, self.root / out, *jobs],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(files(self.run_dir), before)
        return result

    def read(self, name):
        return json.loads((self.root / "out" / name).read_text())

    def assert_rejected(self, message, *jobs):
        result = self.collect(*jobs)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertFalse((self.root / "out").exists())

    def test_collects_into_a_new_directory(self):
        result = self.collect(self.job("a"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            [u["corner_id"] for u in self.read("envelope.json")["corners"]], [KEY]
        )

    def test_accepts_part_of_the_grid_but_not_another_grid(self):
        grid = {k: v for k, v in SHARD.items() if k != "_explicit_points"}
        grid["corners"] = copy.deepcopy(CAMPAIGN["corners"])
        grid["monte_carlo"] = CAMPAIGN["monte_carlo"] | {"n": 1}
        other = copy.deepcopy(grid)
        other["corners"]["temperature_c"] = [27]
        self.assert_rejected("grid or sampling", self.job("a", other))
        other = grid | {"monte_carlo": grid["monte_carlo"] | {"seed": 20261114}}
        self.assert_rejected("grid or sampling", self.job("b", other))
        self.assertEqual(self.collect(self.job("c", grid)).returncode, 0)

    def test_rejects_another_request_seed(self):
        shard = copy.deepcopy(SHARD)
        shard["_explicit_points"][0]["mc_seed"]["rndseed"] = 1
        self.assert_rejected("seed differs", self.job("a", shard))

    def test_rejects_another_measurement_or_model_library(self):
        shard = copy.deepcopy(SHARD)
        shard["measurements"][0]["spice"] = ".meas vref_v at=1m"
        self.assert_rejected("measurements", self.job("a", shard))
        shard = copy.deepcopy(SHARD)
        shard["models"] = {"pdk": "other"}
        self.assert_rejected("models", self.job("b", shard))
        self.assert_rejected(
            "library hashes", self.job("c"), self.job("d", models="other")
        )

    def test_no_matching_job_or_existing_output_changes_nothing(self):
        silent = self.root / "silent"
        silent.mkdir()
        self.assert_rejected("no job belongs", silent)
        job = self.job("a")
        self.assertEqual(self.collect(job).returncode, 0)
        before = files(self.root / "out")
        self.assertNotEqual(self.collect(silent).returncode, 0)
        self.assertNotEqual(self.collect(job).returncode, 0)
        self.assertEqual(files(self.root / "out"), before)

    def test_recovered_failure_stays_visible(self):
        result = self.collect(self.job("a", status="timeout"), self.job("b"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("in a: timeout", result.stdout)
        self.assertEqual(
            [u["status"] for u in self.read("envelope.json")["corners"]], ["pass"]
        )
        (failure,) = self.read("failed-attempts.json")
        self.assertEqual((failure["job_id"], failure["corner_id"]), ("a", KEY))
        self.assertEqual(failure["diagnostics"], [{"code": "timeout"}])


if __name__ == "__main__":
    unittest.main()
