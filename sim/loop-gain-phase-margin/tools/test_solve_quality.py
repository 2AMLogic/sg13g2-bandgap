#!/usr/bin/env python3
"""Regression tests for the loop-gain solve-quality gate (issue #289).

Replays COMMITTED responses (read-only) through tools/solve_quality.py and
through the klt_trim_axis.py record path, so the shell bench's helper call and
the fleet recorder are exercised on the same known-corrupted and known-clean
data. Run:  python3 sim/loop-gain-phase-margin/tools/test_solve_quality.py
"""
from __future__ import annotations

import argparse
import cmath
import contextlib
import csv
import hashlib
import io
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parent
EXP = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import klt_trim_axis as kta  # noqa: E402
import solve_quality as sq  # noqa: E402

CORNERS = EXP / "corners"
# (record, unit) -> committed response
CORRUPT = [
    ("20261001-085806-e5507b2", "wcs_125c_2.97v"),        # the 36.3 deg "margin"
    ("20260829-103017-1d98d88", "fs_125c_3.63v"),         # the 43.9 deg / -16.26 dB
    ("20260829-115938-6fa92b5", "fs_125c_3.63v"),
    ("20261003-151849-bc6b7ce", "wcs_code32_np_125c_2.97v"),    # coarse (dec 30)
    ("20261003-151849-bc6b7ce", "wcs_code192_fine_125c_2.97v"),  # fine (dec 300)
    ("20261003-151849-bc6b7ce", "wcs_code128_np_125c_2.97v"),     # the anchor's deck, coarse
    ("20261003-151849-bc6b7ce", "wcs_code128_np_fine_125c_2.97v"),  # the anchor's deck, fine
]
CLEAN = [
    ("20261003-151849-bc6b7ce", "wcs_code128_125c_2.97v"),        # probe, coarse (carries the NaN msg)
    ("20261003-151849-bc6b7ce", "wcs_code128_fine_125c_2.97v"),   # probe, fine
    ("20261003-151849-bc6b7ce", "wcs_code160_np_125c_2.97v"),     # np, coarse
    ("20261003-151849-bc6b7ce", "wcs_code160_np_fine_125c_2.97v"),  # np, fine
    ("20261003-151849-bc6b7ce", "wcs_code0_np_fine_125c_2.97v"),    # worst clean (0.6643)
]


def load(record: str, unit: str):
    return sq.read_ac_txt(CORNERS / record / f"{unit}.ac.txt")


def smooth_rows(n_per_dec: int = 30, dc_db: float = 46.0, pole_hz: float = 3e7,
                phase_at_xover: float | None = None) -> list[sq.Row]:
    """A clean single-pole-ish response 1 Hz..1 GHz; phase constant-ish."""
    rows = []
    n = 9 * n_per_dec
    for k in range(n + 1):
        f = 10 ** (k / n_per_dec)
        mag = dc_db - 10 * math.log10(1 + (f / pole_hz) ** 2)
        ph = 180.0 if phase_at_xover is None else phase_at_xover
        rows.append((f, mag, ph))
    return rows


class MetricTests(unittest.TestCase):
    def test_committed_corrupted_responses_rejected(self):
        for record, unit in CORRUPT:
            with self.subTest(record=record, unit=unit):
                ok, ripple, reason = sq.assess(load(record, unit))
                self.assertFalse(ok)
                self.assertEqual(reason, "ripple_exceeds_threshold")
                self.assertGreaterEqual(ripple, 4.0985 - 1e-4)

    def test_committed_clean_responses_accepted_coarse_and_fine(self):
        for record, unit in CLEAN:
            with self.subTest(record=record, unit=unit):
                ok, ripple, reason = sq.assess(load(record, unit))
                self.assertTrue(ok, (ripple, reason))
                self.assertEqual(reason, "none")
                self.assertLessEqual(ripple, 0.6643 + 1e-4)

    def test_calibration_gap_over_every_committed_unit(self):
        """No committed ac.txt reads between the clean max and corrupted min,
        so 1.0 dB sits in a gap that is actually empty."""
        values = []
        for ac in CORNERS.glob("*/*.ac.txt"):
            rows = sq.read_ac_txt(ac)
            if rows and len(rows) >= 100 and rows[0][0] <= 1.5 and 20 < rows[0][1] < 60:
                values.append(sq.ripple_db(rows))
        self.assertGreater(len(values), 100)
        self.assertEqual([v for v in values if 0.6644 < v < 4.0984], [])
        self.assertTrue(any(v >= 4.0984 for v in values))

    def test_log_nan_message_is_not_a_criterion(self):
        """Clean units whose logs carry the ngspice 'temperature limiting NaN'
        message are still classified by response quality (accepted)."""
        needle = "temperature limiting function received NaN"
        seen = 0
        for record, unit in CLEAN[:1]:
            log = (CORNERS / record / f"{unit}.log").read_text(encoding="utf-8", errors="replace")
            if needle in log:
                seen += 1
                self.assertTrue(sq.assess(load(record, unit))[0], unit)
        # every committed clean unit that carries the message must be accepted;
        # find at least one such clean unit in the whole record to prove the point
        if not seen:
            for ac in (CORNERS / "20261003-151849-bc6b7ce").glob("*.ac.txt"):
                log = ac.with_name(ac.name[:-len(".ac.txt")] + ".log")
                if needle in log.read_text(encoding="utf-8", errors="replace"):
                    ok, ripple, _ = sq.assess(sq.read_ac_txt(ac))
                    if ok:
                        seen += 1
                        break
        self.assertGreater(seen, 0, "no clean unit with the NaN message found")

    def test_threshold_boundary(self):
        base = smooth_rows(pole_hz=1e15)  # flat, so a spike's ripple is the spike
        band = [n for n, (f, _, _) in enumerate(base) if 1e7 <= f <= 2e8]
        mid = band[len(band) // 2]

        def with_spike(delta):
            rows = list(base)
            f, m, p = rows[mid]
            rows[mid] = (f, m + delta, p)
            return rows

        self.assertTrue(sq.assess(with_spike(sq.RIPPLE_MAX_DB - 0.001))[0])
        self.assertFalse(sq.assess(with_spike(sq.RIPPLE_MAX_DB + 0.001))[0])
        # spike outside the band is not seen (documented limit)
        rows = list(base)
        f, m, p = rows[5]
        rows[5] = (f, m + 20, p)
        self.assertTrue(sq.assess(rows)[0])

    def test_missing_truncated_nonfinite_insufficient(self):
        base = smooth_rows()
        self.assertEqual(sq.assess(None)[2], "no_data")
        self.assertEqual(sq.assess([])[2], "no_data")
        self.assertEqual(sq.assess(base[: len(base) // 2])[2], "truncated_sweep")
        self.assertEqual(sq.assess(base[10:])[2], "truncated_sweep")
        bad = list(base)
        bad[100] = (bad[100][0], math.nan, 0.0)
        self.assertEqual(sq.assess(bad)[2], "non_finite")
        bad[100] = (bad[100][0], math.inf, 0.0)
        self.assertEqual(sq.assess(bad)[2], "non_finite")
        sparse = [r for r in base if not (1e7 <= r[0] <= 2e8)] + [r for r in base if r[0] == 1e7]
        sparse.sort()
        self.assertEqual(sq.assess(sparse)[2], "insufficient_band_points")

    def test_read_ac_txt_unparseable_is_nonfinite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.ac.txt"
            path.write_text(" 1.0 nan 1.0 0\n 2.0 abc 2.0 0\n", encoding="utf-8")
            self.assertEqual(sq.assess(sq.read_ac_txt(path))[2], "non_finite")
            self.assertIsNone(sq.read_ac_txt(Path(tmp) / "missing"))
            (Path(tmp) / "empty").write_text("", encoding="utf-8")
            self.assertIsNone(sq.read_ac_txt(Path(tmp) / "empty"))

    def test_cli_matches_assess(self):
        """The shell bench's interface (one line, exit 0)."""
        def run(path):
            out = subprocess.run([sys.executable, str(TOOLS / "solve_quality.py"), "check", str(path)],
                                 capture_output=True, text=True, check=True)
            return out.stdout.split()
        bad = run(CORNERS / CORRUPT[0][0] / f"{CORRUPT[0][1]}.ac.txt")
        self.assertEqual(bad[0], "REJECT")
        self.assertEqual(bad[2], "ripple_exceeds_threshold")
        self.assertAlmostEqual(float(bad[1]), 15.0336, places=3)
        good = run(CORNERS / CLEAN[2][0] / f"{CLEAN[2][1]}.ac.txt")
        self.assertEqual(good[0], "OK")
        self.assertEqual(good[2], "none")
        self.assertEqual(run("/nonexistent/x.ac.txt"), ["REJECT", "-", "no_data"])


class DecideTests(unittest.TestCase):
    def test_rejected_cannot_pass_via_any_route(self):
        # a rejected solve with a healthy-looking crossing ...
        self.assertEqual(sq.decide(False, True, "FOUND", 95.0, False)[0], "FAIL")
        # ... and via the marginal-notch exception
        v, crossing_ok, used = sq.decide(False, True, "NONE", None, True)
        self.assertEqual((v, crossing_ok, used), ("FAIL", False, False))

    def test_clean_marginal_notch_still_passes(self):
        self.assertEqual(sq.decide(True, True, "NONE", None, True), ("PASS", True, True))
        self.assertEqual(sq.decide(True, True, "NONE", None, False)[0], "FAIL")

    def test_clean_low_but_positive_margin_passes_unstable_fails(self):
        self.assertEqual(sq.decide(True, True, "FOUND", 3.0, False)[0], "PASS")
        self.assertEqual(sq.decide(True, True, "FOUND", 0.0, False)[0], "FAIL")
        self.assertEqual(sq.decide(True, True, "FOUND", -12.0, True)[0], "FAIL")  # notch can't soften FOUND

    def test_op_check_still_effective(self):
        self.assertEqual(sq.decide(True, False, "FOUND", 60.0, False)[0], "FAIL")

    def test_clean_unstable_crossing_end_to_end(self):
        rows = smooth_rows(pole_hz=2e5, phase_at_xover=-20.0)
        ok, _, _ = sq.assess(rows)
        self.assertTrue(ok)
        with tempfile.TemporaryDirectory() as tmp:
            ac = Path(tmp) / "u.ac.txt"
            kta.write_ac_txt(rows, ac)
            status, _fc, pm, *_ = kta.crossover(ac)
        self.assertEqual(status, "FOUND")
        self.assertLess(float(pm), 0)
        self.assertEqual(sq.decide(ok, True, status, float(pm), False)[0], "FAIL")


class PrepareTests(unittest.TestCase):
    """cmd_prepare's batch guard (issue #652): --provision-script has no
    host-path default any more, so a batch prepare without it must refuse
    before writing any request."""

    def test_batch_target_without_provision_script_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(work=tmp, target="batch", only=None, plan="pvt",
                                      codes=None, batch_pdk_root="/opt/pdk",
                                      provision_script=None)
            with self.assertRaises(SystemExit):
                kta.cmd_prepare(args)


class RippleScanTests(unittest.TestCase):
    """cmd_ripple_scan delegates its `wrdata` parse to
    solve_quality.read_ac_txt (issue #707): the inline float() loop it used
    to carry crashed on a malformed token where read_ac_txt carries it as a
    NaN row through ripple_db."""

    def scan(self, corners_dir):
        seen = []
        orig = sq.read_ac_txt

        def spy(path):
            seen.append(Path(path).name)
            return orig(path)

        buf = io.StringIO()
        with mock.patch.object(sq, "read_ac_txt", side_effect=spy), \
                contextlib.redirect_stdout(buf):
            kta.cmd_ripple_scan(argparse.Namespace(corners=str(corners_dir)))
        return seen, buf.getvalue()

    def test_every_file_goes_through_read_ac_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            kta.write_ac_txt(smooth_rows(), tmp / "b.ac.txt")
            kta.write_ac_txt(smooth_rows(), tmp / "a.ac.txt")
            seen, out = self.scan(tmp)
        self.assertEqual(seen, ["a.ac.txt", "b.ac.txt"])  # sorted glob order
        self.assertEqual(len(out.strip().splitlines()), 2)

    def test_malformed_token_is_a_nan_row_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "bad.ac.txt").write_text(
                " 1.0e+00  3.0e+01  1.0e+00  0.0e+00\n"
                " 2.0e+00  oops     2.0e+00  0.0e+00\n", encoding="utf-8")
            seen, out = self.scan(tmp)
        self.assertEqual(seen, ["bad.ac.txt"])
        self.assertIn("bad", out)


def write_raw(path: Path, rows: list[sq.Row], op_fb: float) -> None:
    names = ["frequency", "v(fb_src)", "v(fb_load)", "v(op_fb)"]
    lines = ["Title: test", "Plotname: AC Analysis", "Flags: complex", f"No. Variables: {len(names)}",
             f"No. Points: {len(rows)}", "Variables:"]
    lines += [f"\t{n}\t{nm}\tfrequency" for n, nm in enumerate(names)]
    lines.append("Values:")
    for k, (f, mag, ph) in enumerate(rows):
        t = 10 ** (mag / 20) * cmath.exp(1j * math.radians(ph))
        lines.append(f" {k}\t{f:.9e},0")
        lines.append(f"\t{t.real:.9e},{t.imag:.9e}")
        lines.append("\t1,0")
        lines.append(f"\t{op_fb:.9e},0")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class RecorderPathTests(unittest.TestCase):
    """Replay committed responses through prepared decks and synthetic fleet reports."""

    def prepare(self, work, names, codes):
        args = argparse.Namespace(
            work=work,
            target="batch",
            only=names,
            plan="characterization",
            codes=codes,
            batch_pdk_root="/opt/pdk",
            provision_script="test.sh",
        )
        kta.cmd_prepare(args)

    def seed_repository(self, repo):
        original = repo / "sim/closed-loop-startup/records/startup.csv"
        original.parent.mkdir(parents=True)
        original.write_text(
            "corner_label,temp_c,vdd_v,status,fb_final_v,sns1_final_v,sns2_final_v,vref_final_v\n"
            "wcs,125,2.97,PASS,2.183120,0.8,0.8,1.2\n"
        )
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "add", str(original)], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
                        "commit", "--no-gpg-sign", "-qm", "Startup seed"], cwd=repo, check=True)
        return original

    def test_retry_refuses_same_path_seed_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            original = self.seed_repository(repo)
            work = repo / "work"
            bench = work / "wcs_125c_2.97v_bench"
            fine = work / "wcs_125c_2.97v_fine"
            with mock.patch.multiple(kta, REPO_ROOT=repo, SIM_DIR=repo / "sim"):
                self.prepare(work, [bench.name], "128")
                (bench / "report.json").write_text('{"corners": [{}]}')
                deck = (bench / "body.spice").read_bytes()
                original.write_text(original.read_text().replace("2.183120", "2.283120"))
                with self.assertRaisesRegex(SystemExit, "seed.*changed"):
                    self.prepare(work, [bench.name, fine.name], "128")
            self.assertEqual((bench / "body.spice").read_bytes(), deck)
            self.assertFalse(fine.exists())

    def test_retry_with_different_git_abbreviation(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            seed = self.seed_repository(repo)
            work = repo / "work"
            bench = work / "wcs_125c_2.97v_bench"
            fine = work / "wcs_125c_2.97v_fine"
            with mock.patch.multiple(kta, REPO_ROOT=repo, SIM_DIR=repo / "sim"):
                subprocess.run(["git", "config", "core.abbrev", "8"], cwd=repo, check=True)
                self.prepare(work, [bench.name], "128")
                (bench / "report.json").write_text('{"corners": [{}]}')
                original = json.loads((bench / "point.json").read_text())
                subprocess.run(["git", "config", "core.abbrev", "12"], cwd=repo, check=True)
                self.assertNotEqual(kta.git_short(original["seed_csv"]), original["seed_rev"])
                self.prepare(work, [bench.name, fine.name], "128")
            added = json.loads((fine / "point.json").read_text())
            self.assertEqual(added["seed_rev"], original["seed_rev"])
            self.assertEqual(added["fb_seed_v"], original["fb_seed_v"])
            self.assertEqual(added["seed_sha256"], hashlib.sha256(seed.read_bytes()).hexdigest())

    def test_batch_retry_without_digest_preserves_completed_points_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            bench = work / "wcs_125c_2.97v_bench"
            fine = work / "wcs_125c_2.97v_fine"
            self.prepare(work, [bench.name], "128")
            metadata = bench / "point.json"
            legacy = json.loads(metadata.read_text())
            del legacy["seed_sha256"]
            metadata.write_text(json.dumps(legacy))
            (bench / "report.json").write_text('{"corners": [{}]}')
            self.prepare(work, [bench.name], "32")
            self.assertEqual(json.loads(metadata.read_text()), legacy)
            with self.assertRaisesRegex(SystemExit, "lacks a content digest"):
                self.prepare(work, [fine.name], "32")
            self.assertFalse(fine.exists())

    def test_batch_retry_after_truncated_utf8_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            bench = work / "wcs_125c_2.97v_bench"
            self.prepare(work, [bench.name], "128")
            (bench / "report.json").write_bytes(b'{"unit": "\xc2')
            self.prepare(work, [bench.name], "32")
            request = json.loads((bench / "request.json").read_text())
            straps = request["corners"]["supply_v"]
            self.assertEqual(kta.code_from_straps({k: v[0] for k, v in straps.items()}), 32)

    def test_record_rejects_corrupt_and_publishes_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            work = tmp / "work"
            pdir = work / kta.point_name("wcs", "125", "2.97", "bench", "probe")
            records = tmp / "sim/closed-loop-startup/records"
            records.mkdir(parents=True)
            header = "corner_label,temp_c,vdd_v,status,fb_final_v,sns1_final_v,sns2_final_v,vref_final_v"
            original = records / "20261001-startup.csv"
            original.write_text(header + "\nwcs,125,2.97,PASS,2.183120,0.8,0.8,1.2\n")
            seed_fb = 2.183120
            codes = "128,64,32,96"
            with mock.patch.object(kta, "SIM_DIR", tmp / "sim"):
                self.prepare(work, [pdir.name], codes)
            body = (pdir / "body.spice").read_text()
            self.assertIn("seeds=" + original.name + "@unknown", body)
            self.assertIn(".nodeset v(fb_load)=2.183120 v(fb_src)=2.183120 ", body)
            # Exercise the 50 mV operating-point gate on both sides using the clean response.
            units = [
                (128, CLEAN[0], seed_fb),
                (64, CORRUPT[0], seed_fb),
                (32, CLEAN[0], seed_fb + 0.049),
                (96, CLEAN[0], seed_fb + 0.051),
            ]
            corners = []
            for code, (record, unit), fb_op in units:
                raw = pdir / f"code{code}.raw"
                write_raw(raw, load(record, unit), fb_op)
                corners.append(
                    {
                        "status": "pass",
                        "supply_v": kta.strap_values(code),
                        "measurements": [{"name": "fb_op_v", "value": fb_op}],
                        "artifacts": {"raw": str(raw)},
                    }
                )
            (pdir / "report.json").write_text(
                json.dumps({"status": "pass", "corners": corners}), encoding="utf-8"
            )
            newer = records / "20261201-startup.csv"
            newer.write_text(original.read_text().replace("2.183120", "2.283120"))
            with mock.patch.object(kta, "SIM_DIR", tmp / "sim"):
                for attempt in ("direct", "retry"):
                    with self.subTest(attempt=attempt):
                        if attempt == "retry":
                            fine = work / kta.point_name(
                                "wcs", "125", "2.97", "fine", "probe"
                            )
                            self.prepare(work, [pdir.name, fine.name], codes)
                            added = (fine / "body.spice").read_text()
                            self.assertIn(f"seeds={original.name}@unknown", added)
                            self.assertIn(".nodeset v(fb_load)=2.183120 ", added)
                        self.assertEqual((pdir / "body.spice").read_text(), body)
                        self.check_record(work, tmp / attempt, original, newer, seed_fb)

    def check_record(self, work, exp, original, newer, seed_fb):
        rid = "20260101-000000-test"
        (exp / "records").mkdir(parents=True)
        with mock.patch.object(kta, "git_short", return_value="later-revision"):
            kta.cmd_record(
                argparse.Namespace(
                    work=work, experiment=exp, record_id=rid, plan="characterization"
                )
            )
        with (exp / "records" / f"{rid}.csv").open(newline="") as fh:
            rows = {r["trim_code"]: r for r in csv.DictReader(fh)}
        clean, bad = rows["128"], rows["64"]
        self.assertEqual(float(clean["fb_seed_v"]), seed_fb)
        self.assertEqual((clean["status"], clean["quality"]), ("PASS", "ok"))
        self.assertTrue(clean["phase_margin_deg"])
        self.assertEqual(rows["32"]["status"], "PASS")
        self.assertEqual((rows["96"]["status"], rows["96"]["quality"]), ("FAIL", "ok"))
        self.assertEqual((bad["status"], bad["quality"]), ("FAIL", "inconclusive"))
        self.assertEqual(bad["reject_reason"], "ripple_exceeds_threshold")
        self.assertEqual((bad["phase_margin_deg"], bad["crossover_hz"]), ("", ""))
        self.assertTrue(bad["ripple_db"] and bad["dc_gain_db"])
        md = (exp / "records" / f"{rid}.md").read_text()
        self.assertIn(original.name + "` @ `unknown`", md)
        self.assertIn(hashlib.sha256(original.read_bytes()).hexdigest(), md)
        self.assertNotIn(newer.name, md)
        self.assertIn("Inconclusive points", md)
        self.assertTrue(
            (exp / "corners" / rid / "wcs_code64_125c_2.97v.ac.txt").is_file()
        )

    def test_legacy_report_without_seed_binding_refused_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            exp = Path(tmp) / "experiment"
            point = work / kta.point_name("wcs", "125", "2.97", "bench", "probe")
            point.mkdir(parents=True)
            (point / "point.json").write_text(json.dumps({"pdk_root": "/opt/pdk"}))
            (point / "report.json").write_text(json.dumps({"corners": [{}]}))
            with self.assertRaisesRegex(SystemExit, "original startup seed"):
                self.prepare(work, [point.name], "128")
            self.assertFalse((point / "body.spice").exists())
            with self.assertRaisesRegex(SystemExit, "original startup seed"):
                kta.cmd_record(
                    argparse.Namespace(
                        work=work, experiment=exp, record_id="old", plan="pvt"
                    )
                )
            self.assertFalse(exp.exists())

    def test_np_twin_must_be_clean_and_op_checked(self):
        """A control (np) row cannot take equilibrium evidence from a corrupted probe twin."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            work = tmp / "work"
            names = [kta.point_name("wcs", "125", "2.97", "bench", v) for v in ("probe", "np")]
            with mock.patch.object(kta, "newest_seed_csv", wraps=kta.newest_seed_csv) as discover, \
                    mock.patch.object(kta, "parse_seeds", wraps=kta.parse_seeds) as load_csv:
                self.prepare(work, names, "32")
            discover.assert_called_once_with(kta.SIM_DIR)
            load_csv.assert_called_once()
            for variant, resp in (("probe", CORRUPT[3]), ("np", CLEAN[2])):
                pdir = work / kta.point_name("wcs", "125", "2.97", "bench", variant)
                seed_fb = float(json.loads((pdir / "point.json").read_text())["fb_seed_v"])
                raw = pdir / "u.raw"
                write_raw(raw, load(*resp), seed_fb)
                meas = [{"name": "fb_op_v", "value": seed_fb}] if variant == "probe" else []
                (pdir / "report.json").write_text(json.dumps({"status": "pass", "corners": [{
                    "status": "pass", "supply_v": kta.strap_values(32), "measurements": meas,
                    "artifacts": {"raw": str(raw)}}]}), encoding="utf-8")
            # the np clean response and the corrupted probe twin must agree on DC gain
            # (both are wcs/125/2.97 code-128-matrix DC 46.3857 dB), so only quality differs.
            exp = tmp / "exp"
            (exp / "records").mkdir(parents=True)
            orig = kta.PLANS["characterization"]
            kta.PLANS["test"] = [p for p in orig if p[:2] == ("wcs", "125") and p[2] == "2.97"
                                 and p[3] == "bench"]
            try:
                kta.cmd_record(argparse.Namespace(work=str(work), experiment=str(exp),
                                                  record_id="20260101-000001-test", plan="test"))
            finally:
                del kta.PLANS["test"]
            with (exp / "records" / "20260101-000001-test.csv").open(newline="", encoding="utf-8") as fh:
                rows = {r["deck"]: r for r in csv.DictReader(fh)}
            self.assertEqual(rows["probe"]["status"], "FAIL")
            self.assertEqual(rows["np"]["quality"], "ok")
            self.assertEqual(rows["np"]["status"], "FAIL")  # twin evidence invalid


class SnapshotTextTests(unittest.TestCase):
    """snapshot_text delegates batch staged-include rewriting to fixup_batch_report."""

    def test_batch_deck_preserves_auxiliary_netlist_with_same_basename(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            body = root / "body.spice"
            body.write_text("Rbody vdd vref 1k\n", encoding="utf-8")
            deck_dir = root / "run"
            aux = deck_dir / "aux" / "netlist.cir"
            aux.parent.mkdir(parents=True)
            aux.write_text("Caux vref 0 1p\n", encoding="utf-8")
            deck = deck_dir / "corner.cir"
            deck.write_text(
                '* batch deck\n'
                '.include "/var/tmp/eda-job-42/inputs/netlist.cir"\n'
                '.include "aux/netlist.cir"\n'
                '.end\n',
                encoding="utf-8",
            )
            snap = kta.snapshot_text(deck, body, "/opt/pdk")
            self.assertFalse(deck.with_suffix(".snapshot-src.cir").exists())
        lines = snap.splitlines()
        self.assertEqual(lines.count("Rbody vdd vref 1k"), 1, snap)
        self.assertEqual(lines.count("Caux vref 0 1p"), 1, snap)
        self.assertNotIn("/inputs/netlist.cir", snap)

    def test_batch_deck_with_quoted_runner_path_containing_space(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            body = root / "body.spice"
            body.write_text(
                '.lib "/opt/pdk/ihp-sg13g2/models/cornerMOShv.lib" mos_ss\n'
                "Rbody vdd vref 1k\n",
                encoding="utf-8",
            )
            deck = root / "corner.cir"
            deck.write_text(
                '* batch deck with spaced runner path\n'
                '.lib "/opt/pdk/ihp-sg13g2/models/cornerHBT.lib" hbt_wcs\n'
                '.include "/var/tmp/eda job 42/inputs/netlist.cir"\n'
                "write /var/tmp/eda-job-42/outputs/corner.raw\n"
                ".end\n",
                encoding="utf-8",
            )
            snap = kta.snapshot_text(deck, body, "/opt/pdk")
            self.assertFalse(deck.with_suffix(".snapshot-src.cir").exists())
        lines = snap.splitlines()
        self.assertEqual(lines.count("Rbody vdd vref 1k"), 1, snap)
        self.assertNotIn("/inputs/netlist.cir", snap)
        self.assertNotIn("/opt/pdk", snap)
        self.assertIn('.lib "${PDK_ROOT}/ihp-sg13g2/models/cornerHBT.lib" hbt_wcs', lines)
        self.assertIn('.lib "${PDK_ROOT}/ihp-sg13g2/models/cornerMOShv.lib" mos_ss', lines)
        self.assertIn("write corner.raw", lines)

    def test_local_deck_resolves_relative_and_absolute_body_and_preserves_aux(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            pdk_root = str(root / "pdk")
            body = root / "body.spice"
            body.write_text("Rbody vdd vref 1k\n", encoding="utf-8")
            deck_dir = root / "artifacts" / "unit0"
            aux = deck_dir / "aux" / "body.spice"
            aux.parent.mkdir(parents=True)
            aux.write_text("Caux vref 0 1p\n", encoding="utf-8")
            for name, body_ref in (
                ("relative", "../../body.spice"),
                ("absolute", str(body)),
            ):
                with self.subTest(body_ref=name):
                    deck = deck_dir / f"{name}.cir"
                    deck.write_text(
                        f'.lib "{pdk_root}/ihp-sg13g2/models/cornerHBT.lib" hbt_typ\n'
                        f'.include "{body_ref}"\n'
                        '.include "aux/body.spice"\n'
                        f"write {deck_dir}/out.raw\n"
                        ".end\n",
                        encoding="utf-8",
                    )
                    snap = kta.snapshot_text(deck, body, pdk_root)
                    self.assertFalse(deck.with_suffix(".snapshot-src.cir").exists())
                    lines = snap.splitlines()
                    self.assertEqual(lines.count("Rbody vdd vref 1k"), 1, snap)
                    self.assertEqual(lines.count("Caux vref 0 1p"), 1, snap)
                    self.assertNotIn(pdk_root, snap)
                    self.assertIn('.lib "${PDK_ROOT}/ihp-sg13g2/models/cornerHBT.lib" hbt_typ', lines)
                    self.assertIn("write out.raw", lines)


if __name__ == "__main__":
    unittest.main()
