#!/usr/bin/env python3
"""Self-test of sim/harness/vref_mc_klt.py (issue #403). Stdlib only: no simulator, no PDK."""

from __future__ import annotations

from contextlib import redirect_stderr
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enrich_pvt_report as epr  # noqa: E402
import trim_mc_klt as tm  # noqa: E402
import vref_mc_klt as vm  # noqa: E402
from test_harness_runners import IDENTITY_ENTRY  # noqa: E402
from test_trim_mc_klt import write_seed_csv  # noqa: E402

TEMPLATE = ("* point=@@POINT_LABEL@@ draw=@@DRAW_INDEX@@ temp=@@TEMP_C@@\n.options rndseed=@@SEED@@\n"
            ".nodeset v(fb)=@@FB_SEED@@ v(sns1)=@@SNS1_SEED@@ v(sns2)=@@SNS2_SEED@@ v(vref)=@@VREF_SEED@@\n"
            ".lib \"@@PDK_ROOT@@/@@PDK@@/m.lib\" @@HBT_SECTION@@ @@MOS_SECTION@@ @@RES_SECTION@@\n"
            "w=@@MSENSE_W@@ @@OSDI_DIR@@ @@DUT_GIT_SHA@@ @@VDD@@ @@CORNER_LABEL@@ @@MISMATCH_MODE@@\n")


def ctx():
    row = {"fb_final_v": "2.5", "sns1_final_v": "0.7", "sns2_final_v": "0.7", "vref_final_v": "1.05"}
    seeds = {(c, str(t), "3.30"): row for c, t in
             (("typ", 27), ("bcs", -40), ("bcs", 125), ("wcs", -40), ("wcs", 125))}
    return {"seeds": seeds, "seed_csv": "x.csv", "seed": 20260909, "pdk": "p", "pdk_root": "/r",
            "osdi_dir": "/o", "msense_w": "10u", "dut_sha": "sha"}


class RenderTests(unittest.TestCase):
    def test_seed_is_base_plus_draw_index(self):
        for d in (0, 2, 299):
            deck = vm.render_deck(TEMPLATE, ctx(), "nominal", d)
            self.assertIn(f".options rndseed={20260909 + d}\n", deck)

    def test_sections_and_temperature_per_point(self):
        self.assertIn("hbt_typ_mismatch mos_tt_mismatch res_typ_mismatch",
                      vm.render_deck(TEMPLATE, ctx(), "nominal", 0))
        self.assertIn("hbt_typ mos_tt res_typ\n", vm.render_deck(TEMPLATE, ctx(), "negctrl", 0))
        self.assertIn("temp=-40", vm.render_deck(TEMPLATE, ctx(), "wcs_n40", 0))
        self.assertIn("hbt_wcs_mismatch", vm.render_deck(TEMPLATE, ctx(), "wcs_125", 0))

    def test_unfilled_placeholder_refused(self):
        with self.assertRaises(SystemExit):
            vm.render_deck(TEMPLATE + "@@NOPE@@\n", ctx(), "nominal", 0)


class VerdictTests(unittest.TestCase):
    G = {"fb": "2.5", "sns1": "0.70", "sns2": "0.705", "det": "0.008", "i_mkfb": "1e-13"}

    def test_closed_loop_pass(self):
        self.assertTrue(vm.closed_loop_ok(self.G))

    def test_open_loop_and_railed_fail(self):
        self.assertFalse(vm.closed_loop_ok({**self.G, "sns2": "0.80"}))
        self.assertFalse(vm.closed_loop_ok({**self.G, "fb": "3.29"}))
        self.assertFalse(vm.closed_loop_ok({**self.G, "det": "1.0"}))

    def test_closed_loop_ok_follows_the_shared_constants(self):
        # Issue #657: the thresholds are enrich_pvt_report's, where the drift
        # guard reads them, not literals of this module.  With the margin at
        # 1 V, fb 2.5 sits within 1 V of the 3.30 V rail and is railed.
        with mock.patch.object(epr, "FB_RAIL_MARGIN_V", 1.0):
            self.assertFalse(vm.closed_loop_ok(self.G))
        self.assertTrue(vm.closed_loop_ok(self.G))


class StatTests(unittest.TestCase):
    def row(self, point, v, status="PASS"):
        r = [""] * 19
        r[0], r[11], r[18] = point, status, str(v)
        return r

    def test_zero_spread_negctrl(self):
        cells = vm.stat_block([self.row("negctrl", 1.047) for _ in range(5)], "negctrl")
        self.assertEqual(cells[:2], ["5", "5"])
        self.assertEqual(cells[3], "0.000000")

    def test_failed_draw_counts_in_n_draws_only(self):
        rows = [self.row("nominal", 1.0), self.row("nominal", 1.1), self.row("nominal", "", "FAIL")]
        cells = vm.stat_block(rows, "nominal")
        self.assertEqual(cells[:2], ["3", "2"])


class SharedSeamTests(unittest.TestCase):
    """Issue #463: this module must reach the shared Monte Carlo plumbing through
    trim_mc_klt rather than re-typing it. A re-typed copy drifts silently --
    both harnesses keep running and minting passing evidence against *different*
    PDK corner sections -- so identity, not equality, is what is asserted."""

    #: Names this module is required to take from trim_mc_klt, not define
    #: (the request/report/spec mechanics joined the seam in #702; the
    #: request-writing loop and the CLI flag registration in #816).
    IMPORTED = ("sections_for", "make_ctx", "op_value", "Results", "BAD_LOG", "SEED_FIELDS",
                "request_for", "build_report", "fill_record_spec", "write_requests",
                "add_required_args", "add_prepare_args", "add_assemble_args",
                "add_spec_subparser")
    #: Names it must not hold a copy of; it reaches these through sections_for.
    NOT_COPIED = IMPORTED + ("HBT", "MOS", "RES", "load_seeds")

    def test_shared_names_are_imported_not_re_implemented(self):
        for name in self.IMPORTED:
            self.assertIs(getattr(vm, name, None), getattr(tm, name),
                          f"{name} must be the trim_mc_klt object, not a local copy")

    def test_no_shared_name_is_shadowed_by_a_local_copy(self):
        # Catches a re-typed definition even for a name this module does not
        # import today (the HBT/MOS/RES corner->section maps, load_seeds).
        for name in self.NOT_COPIED:
            own = vars(vm).get(name, None)
            if own is not None:
                self.assertIs(own, getattr(tm, name),
                              f"{name} must be trim_mc_klt's, not re-typed here")

    def test_sections_resolves_against_this_modules_own_point_set(self):
        # The trap the shared derivation has to avoid: the point sets differ, so
        # `sections` must stay local even though the derivation is shared.
        self.assertEqual(vm.sections("bcs_125"),
                         ("hbt_bcs_mismatch", "mos_ff_mismatch", "res_bcs_mismatch"))
        self.assertEqual(vm.sections("negctrl"), ("hbt_typ", "mos_tt", "res_typ"))
        with self.assertRaises(KeyError):
            tm.sections("bcs_125")      # a vref-only point
        with self.assertRaises(KeyError):
            vm.sections("bcs")          # a trim-only point


class PrepareCliTests(unittest.TestCase):
    """`vref_mc_klt.py prepare` through its real argv (the flag registration
    it now takes from trim_mc_klt, #816) writes the chunked `decks` requests
    and a manifest in THIS module's POINTS order -- write_requests with
    sort_groups=False, which the trim campaign does not use."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.work = root / "out"
        template, seed_csv = root / "t.tmpl", root / "s.csv"
        template.write_text(TEMPLATE)
        write_seed_csv(seed_csv)
        self.args = [
            "prepare", "--work", str(self.work), "--template", str(template),
            "--seed-csv", str(seed_csv), "--msense-w", "10u", "--dut-sha", "s",
            "--pdk", "pdk", "--local-pdk-root", "/lr", "--local-osdi-dir", "/lo",
            "--seed", "1", "--n", "3", "--batch-pdk-root", "/opt/pdk",
            "--batch-osdi-dir", "/opt/o", "--provision", "/prov.sh", "--capacity-wait-s", "60"]

    def test_prepare_cli_rejects_nonpositive_chunk_sizes_before_rendering(self):
        for main, extra in ((vm.main, []), (tm.main, ["--stage", "fit"])):
            for size in ("0", "-1"):
                with self.subTest(cli=main.__module__, size=size):
                    err = io.StringIO()
                    with redirect_stderr(err), self.assertRaises(SystemExit) as caught:
                        main(self.args + extra + ["--draws-per-request", size])
                    self.assertEqual(caught.exception.code, 2)
                    self.assertIn("--draws-per-request", err.getvalue())
                    self.assertIn("positive", err.getvalue())
                    self.assertFalse(self.work.exists())

    def test_prepare_writes_decks_as_it_renders(self):
        render = vm.render_deck

        def check_progress(template, ctx, point, draw):
            if point == "negctrl" and draw == 0:
                self.assertTrue((self.work / "decks/mc_nominal_0.spice").is_file())
            return render(template, ctx, point, draw)

        with mock.patch.object(vm, "render_deck", check_progress):
            vm.main(self.args + ["--draws-per-request", "2"])

    def test_prepare_cli_chunks_per_point_and_keeps_this_modules_points_order(self):
        work = self.work
        rc = vm.main(self.args + ["--draws-per-request", "2"])
        self.assertEqual(rc, 0)
        # 3 draws at 2 per request -> 2 chunks per point; nominal leads, as POINTS does.
        manifest = json.loads((work / "manifest-mc.json").read_text())
        self.assertEqual([(e["point"], e["stem"]) for e in manifest[:3]],
                         [("nominal", "request-mc-nominal-00"),
                          ("nominal", "request-mc-nominal-01"),
                          ("negctrl", "request-mc-negctrl-00")])
        self.assertEqual(len(manifest), 2 * len(vm.POINTS))
        req = json.loads((work / "request-mc-nominal-00.json").read_text())
        self.assertEqual([u["id"] for u in req["decks"]], ["mc_nominal_0", "mc_nominal_1"])
        self.assertEqual(req["options"], {"timeout_s": vm.UNIT_TIMEOUT_S})
        self.assertEqual(req["backend"], "batch")
        self.assertEqual(req["batch"]["capacity_wait_s"], 60)
        self.assertIn("point=nominal", (work / "decks" / "mc_nominal_0.spice").read_text())


class RunnerSeamTests(unittest.TestCase):
    """Issue #816: both Monte Carlo runners take their prepare / submit /
    record steps from sim/harness/mc_runner.sh, which takes the seed-record
    lookup and dut_git_sha from klt_sim_preamble.sh -- the #739 cleanup the
    trim runner had missed: a bare, locale-sensitive `ls | sort | tail -1`
    that could select a *-tc.csv companion, and a shadowing dut_git_sha()."""

    SIM = Path(__file__).resolve().parents[1]
    RUNNERS = ("closed-loop-vref-mc", "closed-loop-vref-trim-mc")

    def script(self, rel: str) -> str:
        return (self.SIM / rel).read_text()

    def test_both_runners_source_mc_runner_after_pex_runner(self):
        for exp in self.RUNNERS:
            with self.subTest(runner=exp):
                script = self.script(f"{exp}/run_klt_sim.sh")
                self.assertIn('source "${HARNESS_DIR}/mc_runner.sh"', script)
                # mc_runner.sh builds on pex_runner.sh's setup (KLT_BIN, BATCH_PDK_ROOT, WORK).
                self.assertLess(script.index("harness/pex_runner.sh"),
                                script.index('source "${HARNESS_DIR}/mc_runner.sh"'))
                # The re-typed steps are gone, not merely wrapped.
                for retired in ("_prepare() {", "_stage() {", "_record() {",
                                '"${SUBMIT_KLT}" sim --batch-set'):
                    self.assertNotIn(retired, script)

    def test_the_trim_runner_delegates_its_seed_record_and_dut_sha(self):
        script = self.script("closed-loop-vref-trim-mc/run_klt_sim.sh")
        # #739's retired lookup: unfiltered and locale-sensitive.
        self.assertNotIn("| sort | tail -1", script)
        # klt_sim_preamble.sh's dut_git_sha (sourced through pex_runner.sh) is not shadowed...
        self.assertNotIn("dut_git_sha() {", script)
        # ...and is still what the record's seed provenance is read through.
        self.assertIn('seeds=${SEED_CSV##*/}@$(dut_git_sha "${SEED_CSV#"${REPO_ROOT}/"}")', script)
        # The lookup the runner reaches instead lives once, in the shared helper.
        helper = self.script("harness/mc_runner.sh")
        self.assertIn("klt_sim_newest_seed_csv || exit $?", helper)
        self.assertNotIn("| sort | tail -1", helper)

    def test_no_bare_seed_record_lookup_remains_under_sim(self):
        pattern = re.compile(r"closed-loop-startup/records/.*\|\s*sort\s*\|\s*tail")
        for script in sorted(self.SIM.rglob("*.sh")):
            with self.subTest(script=str(script.relative_to(self.SIM))):
                self.assertIsNone(pattern.search(script.read_text()))

    def test_the_mc_runner_stays_outside_the_identity_scaffold(self):
        # The issue's explicit boundary: the Monte Carlo runners ride klt's own
        # --resume, so neither they nor their shared helper may grow an identity
        # list or a *_main dispatch entry (test_harness_runners.py, IDENTITY_ENTRY).
        for rel in ("harness/mc_runner.sh", *(f"{e}/run_klt_sim.sh" for e in self.RUNNERS)):
            with self.subTest(script=rel):
                self.assertIsNone(IDENTITY_ENTRY.search(self.script(rel)))


if __name__ == "__main__":
    unittest.main()
