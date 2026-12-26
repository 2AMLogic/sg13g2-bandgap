"""Regression tests for characterization report figures."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import spotcheck_common as sc
from spotcheck_common import iq, iq_signed_grade


def iq_envelope(corners, *, limits_min=-5e-05):
    """A closed-loop-iq `klt sim` envelope over `corners`.

    Each corner is `(corner_id, avg, sample, margin, status)`: the graded
    average, the two time samples (both `sample`) and the stored margin.
    """
    report = {
        "measurements": [
            {"name": "iq_2ms_a", "unit": None, "limits": None, "status": "pass", "worst_case": None},
            {"name": "iq_3ms_a", "unit": None, "limits": None, "status": "pass", "worst_case": None},
        ],
        "corners": [],
    }
    graded = None
    for corner_id, avg, sample, margin, status in corners:
        report["corners"].append({
            "corner_id": corner_id,
            "status": status,
            "measurements": [
                {"name": "iq_2ms_a", "value": sample, "status": "pass", "margin": None},
                {"name": "iq_3ms_a", "value": sample, "status": "pass", "margin": None},
                {"name": "iq_avg_a", "value": avg, "unit": "A", "status": status, "margin": margin},
            ],
        })
        if graded is None or margin < graded["margin"]:
            graded = {"corner_id": corner_id, "value": avg, "margin": margin}
    report["measurements"].append({
        "name": "iq_avg_a", "unit": "A", "limits": {"min": limits_min}, "status": "pass",
        "worst_case": graded, "spec_row": "iq",
    })
    return report


SIGNED = [  # avg keeps ngspice's sign; margin = avg - (-5e-05)
    ("wcs/-40C/2.97V", -1.95769e-05, 1.95769e-05, 3.04231e-05, "pass"),
    ("bcs/125C/3.63V", -4.17771e-05, 4.17771e-05, 8.2229e-06, "pass"),
]
LINE = (
    "Iq signed grade: 2/2 corners re-derived (avg < 0, samples >= 0, margin = avg - limits.min); "
    "limits.min -5e-05 A; binding bcs/125C/3.63V: avg -4.17771e-05 A, margin 8.2229e-06 A, pass; "
    "rollup names a smallest-margin corner"
)


class IqSpotcheckTests(unittest.TestCase):
    def test_signed_and_unsigned_csvs_report_the_same_current_magnitudes(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "iq"
            for sign in ("-", ""):
                with self.subTest(sign=sign):
                    record.with_suffix(".csv").write_text(
                        "corner_label,temp_c,vdd_v,status,iq_avg_a,iq_settle_delta_a\n"
                        f"wcs,-40,2.97,PASS,{sign}1.958e-5,0\n"
                        f"bcs,125,3.63,PASS,{sign}4.178e-5,0\n"
                        "typ,27,3.30,FAIL,,\n",
                        encoding="utf-8",
                    )
                    with contextlib.redirect_stdout(io.StringIO()) as output:
                        iq(str(record))
                    self.assertEqual(
                        output.getvalue().strip(),
                        "Iq sch trim-bearing: 2/3 PASS; 19.58..41.78 uA; "
                        "<50 uA: 2/2; <20 uA: 1/2; worst bcs/125C/3.63V; "
                        "margin to 50 uA 16.4%; max settle delta 0 A",
                    )


class IqSignedGradeTests(unittest.TestCase):
    def check(self, envelope):
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "iq"
            record.with_name("iq-report.json").write_text(
                json.dumps(envelope), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                iq_signed_grade(str(record))
            return output.getvalue().strip()

    def test_rederives_every_corner_and_the_binding_corner(self):
        self.assertEqual(self.check(iq_envelope(SIGNED)), LINE)

    def test_rollup_may_name_either_of_two_equally_binding_corners(self):
        tied = SIGNED + [("typ/125C/3.63V", -4.17771e-05, 4.17771e-05, 8.2229e-06, "pass")]
        envelope = iq_envelope(tied)
        for corner_id in (SIGNED[1][0], tied[-1][0]):
            with self.subTest(corner_id=corner_id):
                envelope["measurements"][-1]["worst_case"]["corner_id"] = corner_id
                self.assertIn(f"binding {corner_id}: avg -4.17771e-05 A", self.check(envelope))

    def test_refuses_a_rollup_with_the_wrong_binding_value_or_margin(self):
        for field in ("value", "margin"):
            with self.subTest(field=field):
                envelope = iq_envelope(SIGNED)
                worst = envelope["measurements"][-1]["worst_case"]
                worst[field] = -worst[field]
                with self.assertRaisesRegex(ValueError, rf"rollup worst_case\.{field}"):
                    self.check(envelope)

    def test_rollup_status_must_match_the_grade_across_corners(self):
        envelope = iq_envelope(SIGNED)
        envelope["measurements"][-1]["status"] = "fail"
        with self.assertRaisesRegex(ValueError, "rollup status fail.*expected pass"):
            self.check(envelope)

        envelope = iq_envelope(SIGNED + [("sf/27C/3.30V", -6e-05, 6e-05, -1e-05, "fail")])
        envelope["measurements"][-1]["status"] = "fail"
        self.assertIn("margin -1e-05 A, fail", self.check(envelope))
        envelope["measurements"][-1]["status"] = "pass"
        with self.assertRaisesRegex(ValueError, "rollup status pass.*expected fail"):
            self.check(envelope)

    def test_refuses_the_pre_648_magnitude_rewritten_envelope(self):
        # The November 22 shape: the average was rewritten to a magnitude
        # while the margin stayed the one graded from the signed value.
        rewritten = [("bcs/125C/3.63V", 4.17771e-05, 4.17771e-05, 8.2229e-06, "pass")]
        with self.assertRaisesRegex(ValueError, "bcs/125C/3.63V: iq_avg_a 4.17771e-05"):
            self.check(iq_envelope(rewritten))

    def test_refuses_a_negative_time_sample(self):
        with self.assertRaisesRegex(ValueError, "sf/27C/3.30V: iq_2ms_a -2.76224e-05 is not a magnitude"):
            self.check(iq_envelope(SIGNED + [("sf/27C/3.30V", -2.76224e-05, -2.76224e-05, 2.23776e-05, "pass")]))

    def test_refuses_a_margin_that_does_not_rederive(self):
        with self.assertRaisesRegex(ValueError, "margin 1e-05 differs from avg - limits.min"):
            self.check(iq_envelope(SIGNED + [("sf/27C/3.30V", -2.76224e-05, 2.76224e-05, 1e-05, "pass")]))

    def test_refuses_a_margin_whose_sign_disagrees_with_the_grade(self):
        with self.assertRaisesRegex(ValueError, "margin -1e-05 but status pass"):
            self.check(iq_envelope(SIGNED + [("sf/27C/3.30V", -6e-05, 6e-05, -1e-05, "pass")]))

    def test_rounded_corner_margin_cannot_cross_the_pass_threshold(self):
        envelope = iq_envelope([("typ/27C/3.30V", -5e-05, 5e-05, 0.0, "pass")])
        self.assertIn("margin 0 A, pass", self.check(envelope))
        envelope["corners"][0]["measurements"][-1]["margin"] = -1e-19
        with self.assertRaisesRegex(ValueError, "margin -1e-19 differs"):
            self.check(envelope)

    def test_refuses_a_rollup_that_names_a_corner_that_is_not_binding(self):
        envelope = iq_envelope(SIGNED)
        envelope["measurements"][-1]["worst_case"]["corner_id"] = "wcs/-40C/2.97V"
        with self.assertRaisesRegex(ValueError, "rollup worst case names wcs/-40C/2.97V"):
            self.check(envelope)

    def test_refuses_any_other_lower_limit(self):
        with self.assertRaisesRegex(ValueError, "limits.min -4e-05, not -5e-05"):
            self.check(iq_envelope(SIGNED, limits_min=-4e-05))


class HoistedReportHelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = sc.SIM
        sc.SIM = Path(self.tmp.name)
        self.addCleanup(setattr, sc, "SIM", old)

    def write(self, rel, text):
        (sc.SIM / rel).write_text(text)

    def run_helper(self, fn, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fn(*args)
        return out.getvalue()

    def test_psrr_sch_all_keeps_limit_failing_corners(self):
        self.write("p.csv", "corner_label,temp_c,vdd_v,psrr_dc_db,status\n"
                   "typ,27,3.30,75.0,PASS\nwcs,125,2.97,55.0,FAIL\n")
        self.assertEqual(
            self.run_helper(sc.psrr_sch_all, "p"),
            "PSRR@DC sch trim-bearing: 55.000..75.000 dB; >60 dB: 1/2; >70 dB: 1/2; "
            "worst at wcs/125C/2.97V\n")

    def test_yield_report_prints_one_line_per_measurement(self):
        self.write("y.json", json.dumps({"measurements": [{
            "name": "m", "sigma_target": {"lower_bound": 0.99876, "k": 3.0, "met": True},
            "converged_n": {"n_converged": 9, "n_requested": 10}}]}))
        self.assertEqual(
            self.run_helper(sc.yield_report, "y.json"),
            "item-6 m: 9/10 converged; 95% lower bound 0.9988; target 3 met=True\n")

    def test_draws_parity_joins_by_key_and_checks_negctrl(self):
        head = "point,draw_index,status,vref_v\n"
        self.write("new.csv", head + "nominal,1,PASS,1.0\nnominal,0,PASS,1.1\n"
                   "negctrl,0,PASS,1.2\nnegctrl,1,PASS,1.2\n")
        self.write("old.csv", head + "nominal,0,PASS,1.1\nnominal,1,PASS,1.05\n")
        self.assertEqual(
            self.run_helper(sc.draws_parity, "new", "old"),
            "first 300 draws per point: 2/2 matching statuses; 1/2 identical Vref strings\n"
            "deterministic control: 2 converged; distinct Vref (V) ['1.2']\n")

    def test_spec_envelopes_reads_the_named_spec_row(self):
        self.write("r-report.json", json.dumps({
            "passed": 3, "corner_count": 4,
            "measurements": [{"spec_row": "iq", "status": "pass", "limits": {"min": -5e-05},
                              "worst_case": {"value": -4e-05, "corner_id": "c", "margin": 1e-05}}]}))
        self.assertEqual(
            self.run_helper(sc.spec_envelopes, {"iq": "r"}),
            "item-5 envelope iq: pass; limits {'min': -5e-05}; worst -4e-05 at c "
            "(margin 1e-05); corners 3/4 pass\n")


if __name__ == "__main__":
    unittest.main()
