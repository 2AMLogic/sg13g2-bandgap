"""Exercise generated requests with the klt grader. See README.md for setup."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from math import inf, nextafter
from pathlib import Path

from klayout_tools.sim import _grade_measurement_value
from run import BENCH_REV

RUNNER = Path(__file__).resolve().with_name("run.py")


class RequestLimitsTest(unittest.TestCase):
    def test_acceptance_boundaries(self):
        # (measurement, exact target, direction of the passing side, strict)
        vref = [("vref_settle_v", 1e-3, -inf, True)]
        cases = {
            "psrr": [("psrr_db", 60, inf, True)],
            "iq": [("iq_a", 50e-6, -inf, True), ("iq_settle_a", 1e-6, -inf, True)],
            "tc": [
                ("tc_endpoint_ppm_per_c", 50, -inf, True),
                ("tc_box_ppm_per_c", 50, -inf, True),
            ],
            "startup": [
                ("t_settle_s", 1e-3, -inf, True),
                ("dvsns_v", 0.02, -inf, False),
                ("det_release_ratio", 0.2, -inf, False),
                ("fb_headroom_v", 0.05, inf, False),
            ],
            "vref": vref,
            "mc": vref,
            "mc-mos": vref,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Run the normal generator against the pinned fixtures and stop at submission.
            (root / "klt").symlink_to(shutil.which("true"))
            downstream = os.environ["CM5_BENCH"]
            pin = subprocess.check_output(
                ["git", "-C", downstream, "show", f"{BENCH_REV}:sim/pdk.json"]
            )
            env = {
                **os.environ,
                "PATH": tmp + os.pathsep + os.environ["PATH"],
                "CM5_PDK_REVISION": json.loads(pin)["revision"],
                "PDK_ROOT": tmp,
            }
            for bench, metrics in cases.items():
                out = root / bench
                subprocess.run(
                    [sys.executable, RUNNER, bench, downstream, out],
                    env=env,
                    check=True,
                )
                request = json.loads((out / "request.json").read_text())
                specs = {m["name"]: m for m in request["measurements"]}
                for metric, target, inside, strict in metrics:
                    with self.subTest(bench=bench, metric=metric):
                        for value, expected in [
                            (target, "fail" if strict else "pass"),
                            (nextafter(target, inside), "pass"),
                            (nextafter(target, -inside), "fail"),
                        ]:
                            status, _, _ = _grade_measurement_value(
                                specs[metric], value
                            )
                            self.assertEqual(status, expected, f"{metric} at {value!r}")


if __name__ == "__main__":
    unittest.main()
