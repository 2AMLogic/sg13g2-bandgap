#!/usr/bin/env python3
"""Self-test of sim/harness/vref_mc_klt.py (issue #403). Stdlib only: no simulator, no PDK."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enrich_pvt_report as epr  # noqa: E402
import trim_mc_klt as tm  # noqa: E402
import vref_mc_klt as vm  # noqa: E402
from test_harness_runners import (  # noqa: E402
    CAPTURING_KLT, IDENTITY_ENTRY, batch_members, mc_submit_stage)
from test_trim_mc_klt import bash_request_glob, write_seed_csv  # noqa: E402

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
    #: request-writing loop and the CLI flag registration in #816; the deck
    #: substitutions, seed mapping included, in #1017).
    IMPORTED = ("sections_for", "make_ctx", "op_value", "Results", "BAD_LOG", "render_mc_deck",
                "request_for", "build_report", "fill_record_spec", "write_requests",
                "add_required_args", "add_prepare_args", "add_assemble_args",
                "add_spec_subparser")
    #: Names it must not hold a copy of; it reaches these through sections_for.
    NOT_COPIED = IMPORTED + ("HBT", "MOS", "RES", "load_seeds", "SEED_FIELDS")

    def test_shared_names_are_imported_not_re_implemented(self):
        for name in self.IMPORTED:
            self.assertIs(getattr(vm, name, None), getattr(tm, name),
                          f"{name} must be the trim_mc_klt object, not a local copy")

    def test_no_shared_name_is_shadowed_by_a_local_copy(self):
        # Catches a re-typed definition even for a name this module does not
        # import today (the HBT/MOS/RES corner->section maps, load_seeds,
        # SEED_FIELDS).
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

    def test_mc_record_delegates_draws_companion_to_adapter_without_shell_copy(self):
        helper = self.script("harness/mc_runner.sh")
        body = helper.split("mc_record() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("--draws-csv", body)
        self.assertIn("--allow-graded-fail", body)
        self.assertNotIn(".md", body)
        self.assertNotIn("cp ", body)

    def test_the_mc_stage_submits_its_manifest_once_with_resume(self):
        """Issue #881, the other campaign on the shared submit step, twice
        over an unchanged stage (the second pass being the resume): its
        members come from manifest-mc.json -- nominal-first on purpose here --
        and the batch command still receives each once, with --resume, in the
        order the retired request-mc-*.json glob expanded to."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        work = root / "work"
        work.mkdir()
        template, seed_csv = root / "t.tmpl", root / "s.csv"
        template.write_text(TEMPLATE)
        write_seed_csv(seed_csv)
        klt, argv = root / "klt", root / "argv.txt"
        klt.write_text(CAPTURING_KLT)
        klt.chmod(0o755)
        with redirect_stdout(io.StringIO()):
            rc = vm.main([
                "prepare", "--work", str(work), "--template", str(template),
                "--seed-csv", str(seed_csv), "--msense-w", "10u", "--dut-sha", "s",
                "--pdk", "pdk", "--local-pdk-root", "/lr", "--local-osdi-dir", "/lo",
                "--seed", "1", "--n", "3", "--draws-per-request", "2"])
        self.assertEqual(rc, 0)
        manifest = json.loads((work / "manifest-mc.json").read_text())
        members = [entry["request"] for entry in manifest]
        self.assertEqual((len(members), members[0]), (12, "request-mc-nominal-00.json"))
        expected = bash_request_glob(work, "mc")
        self.assertCountEqual(expected, members)
        for _ in range(2):
            run = mc_submit_stage(work, "mc", klt, argv)
            self.assertEqual(run.returncode, 0, run.stderr)
            recorded = argv.read_text().splitlines()
            self.assertEqual(batch_members(recorded), expected)
            self.assertIn("--resume", recorded)
            self.assertEqual(recorded[recorded.index("-o") + 1], "artifacts-mc")
            self.assertIn("mc stage -- 12 requests on the fleet", run.stdout)


class McCheckoutCase(unittest.TestCase):
    """A disposable checkout of both Monte Carlo wrappers -- the harness, env
    and lib, a fixed clock and HEAD, `test_evidence_store.FakeStore` for the
    artifact store -- for tests that drive a real `run_klt_sim.sh` (#874)."""

    HARNESS = Path(__file__).resolve().parent
    SIM = HARNESS.parent
    STAMP = "20261204-120000"
    SHA = "f82c8b83"
    RID = f"{STAMP}-{SHA}"
    BENCHES = (
        ("closed-loop-vref-trim-mc", "trim_mc", "three_sigma_max_dev_pct"),
        ("closed-loop-vref-mc", "closed_loop_vref_mc", "mean_vref_v"),
    )

    def _make_checkout(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="mc-record-pub-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()

        # Copy the small harness + env + lib + MC bench scripts/specs so
        # klt_sim_evidence.py resolves repo_root inside this disposable tree.
        (root / "sim" / "harness").mkdir(parents=True)
        for src in self.HARNESS.iterdir():
            if src.is_file() and (
                not src.name.startswith("test_") or src.name == "test_evidence_store.py"
            ):
                shutil.copy2(src, root / "sim" / "harness" / src.name)
        shutil.copy2(self.SIM / "env.sh", root / "sim" / "env.sh")
        (root / "sim" / "lib").mkdir(parents=True)
        shutil.copy2(self.SIM / "lib" / "msense_width.sh", root / "sim" / "lib" / "msense_width.sh")

        seed_dir = root / "sim" / "closed-loop-startup" / "records"
        seed_dir.mkdir(parents=True)
        write_seed_csv(seed_dir / "20261118-082945-3e600d97.csv")

        for exp, stem, _metric in self.BENCHES:
            exp_dir = root / "sim" / exp
            (exp_dir / "testbench").mkdir(parents=True)
            shutil.copy2(self.SIM / exp / "run_klt_sim.sh", exp_dir / "run_klt_sim.sh")
            shutil.copy2(
                self.SIM / exp / "testbench" / f"{stem}.record-spec.json",
                exp_dir / "testbench" / f"{stem}.record-spec.json",
            )

        osdi = root / "pdk" / "ihp-sg13g2" / "libs.tech" / "ngspice" / "osdi"
        osdi.mkdir(parents=True)
        (osdi / "psp103.osdi").write_bytes(b"")
        (osdi / "r3_cmc.osdi").write_bytes(b"")

        bindir = root / "bin"
        bindir.mkdir()
        date_stub = bindir / "date"
        date_stub.write_text(
            "#!/usr/bin/env bash\n"
            f'if [[ "$*" == "-u +%Y%m%d-%H%M%S" ]]; then echo "{self.STAMP}"; exit 0; fi\n'
            'exec /bin/date "$@"\n',
            encoding="utf-8",
        )
        date_stub.chmod(0o755)
        git_stub = bindir / "git"
        git_stub.write_text(
            "#!/usr/bin/env bash\n"
            'case "$*" in\n'
            f'  *"rev-parse --short HEAD") echo "{self.SHA}" ;;\n'
            '  *"remote get-url origin") echo "https://github.com/2AMLogic/sg13g2-bandgap.git" ;;\n'
            '  *"log -1 --format=%h"*) echo "abc1234" ;;\n'
            '  *) exec /usr/bin/git "$@" ;;\n'
            "esac\n",
            encoding="utf-8",
        )
        git_stub.chmod(0o755)

        pyshim = root / "pyshim"
        pyshim.mkdir()
        (pyshim / "sitecustomize.py").write_text(
            "import evidence_store\n"
            "from test_evidence_store import FakeStore\n"
            "evidence_store.Store = FakeStore\n",
            encoding="utf-8",
        )
        return root

    def _make_work(
        self,
        root: Path,
        name: str,
        exp: str,
        *,
        corner_status: str = "pass",
        draws_bytes: bytes | None = b"point,draw_index,vref_v\nnominal,0,1.050000\n",
        log_text: str = "ngspice synthetic log\n",
    ) -> Path:
        _exp, _stem, metric = next(b for b in self.BENCHES if b[0] == exp)
        work = root / name
        rep_dir = work / "rep"
        rep_dir.mkdir(parents=True)
        (work / "msense_w.txt").write_text("10u", encoding="utf-8")
        cid = "typ_mismatch_27c_3.30v"
        log_path = rep_dir / f"{cid}.log"
        deck_path = rep_dir / f"{cid}.spice"
        log_path.write_text(log_text, encoding="utf-8")
        deck_path.write_text("* synthetic deck\nR1 a 0 1k\n.end\n", encoding="utf-8")
        report = {
            "status": corner_status,
            "corners": [
                {
                    "corner_id": "typ_mismatch/3.30V/27C",
                    "process": "typ_mismatch",
                    "temperature_c": 27,
                    "supply_v": {"Vvdd": 3.30},
                    "status": corner_status,
                    "measurements": [
                        {"name": "n_draws", "value": 2},
                        {"name": "n_pass", "value": 2 if corner_status == "pass" else 1},
                        {"name": metric, "value": 0.42 if corner_status == "pass" else 0.75},
                    ],
                    "artifacts": {"log": str(log_path), "deck": str(deck_path)},
                }
            ],
        }
        (work / "report-assembled.json").write_text(json.dumps(report), encoding="utf-8")
        if draws_bytes is not None:
            (work / "draws.csv").write_bytes(draws_bytes)
        return work

    def _run_record(self, root: Path, exp: str, work: Path) -> subprocess.CompletedProcess:
        return self._run(root, exp, work, "--record")

    def _run(self, root: Path, exp: str, work: Path, mode: str, klt: str = "true") -> subprocess.CompletedProcess:
        py_paths = [str(root / "pyshim"), str(root / "sim" / "harness")]
        if os.environ.get("PYTHONPATH"):
            py_paths.append(os.environ["PYTHONPATH"])
        env = {
            **os.environ,
            "PATH": f"{root / 'bin'}:{os.environ['PATH']}",
            "PYTHONPATH": ":".join(py_paths),
            "PDK_ROOT": str(root / "pdk"),
            "KLT_SIM_KLT": klt,
            "KLT_SIM_WORK": str(work),
            "KLT_SIM_N": "2",
        }
        env.pop("KLT_ARTIFACT_BROKER", None)
        env.pop("KLT_SIM_SUBMIT_KLT", None)
        env.pop("KLT_SIM_PROBE", None)
        return subprocess.run(
            ["bash", str(root / "sim" / exp / "run_klt_sim.sh"), mode],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    @staticmethod
    def _published_files(root: Path, exp: str) -> dict[str, bytes]:
        out: dict[str, bytes] = {}
        for sub in (f"sim/{exp}/records", "manifests/artifacts"):
            base = root / sub
            if base.exists():
                for p in sorted(base.rglob("*")):
                    if p.is_file():
                        out[p.relative_to(root).as_posix()] = p.read_bytes()
        return out


class McRecordPublicationTests(McCheckoutCase):
    """Issue #874: end-to-end `--record` publication through both MC wrappers
    using a disposable checkout, fixed clock, and `test_evidence_store.FakeStore`."""

    def test_fresh_passing_and_graded_fail_mc_reports_publish_draw_bytes(self):
        for exp, _stem, _metric in self.BENCHES:
            for status, result_prefix in (("pass", "1/1 point PASS"), ("fail", "0/1 point PASS")):
                with self.subTest(runner=exp, status=status):
                    root = self._make_checkout()
                    draws = f"point,draw_index,vref_v\nnominal,0,1.05\n# {exp} {status}\n".encode("utf-8")
                    work = self._make_work(root, "work", exp, corner_status=status, draws_bytes=draws)
                    res = self._run_record(root, exp, work)
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    files = self._published_files(root, exp)
                    rec_prefix = f"sim/{exp}/records/{self.RID}"
                    self.assertEqual(files[f"{rec_prefix}-draws.csv"], draws)
                    self.assertIn(f"- **Result**: {result_prefix}".encode("utf-8"), files[f"{rec_prefix}.md"])
                    self.assertIn(f"manifests/artifacts/{exp}-{self.RID}.manifest.json", files)
                    self.assertIn(f"{rec_prefix}.csv", files)
                    self.assertIn(f"{rec_prefix}-report.json", files)

    def test_repeated_id_with_different_draws_exits_nonzero_and_preserves_every_file(self):
        for exp, _stem, _metric in self.BENCHES:
            with self.subTest(runner=exp, shape="after-full-publish"):
                root = self._make_checkout()
                draws1 = b"point,draw_index,vref_v\nnominal,0,1.050000\n"
                draws2 = b"point,draw_index,vref_v\nnominal,0,9.999999\n"
                w1 = self._make_work(root, "work1", exp, corner_status="fail", draws_bytes=draws1, log_text="log 1\n")
                self.assertEqual(self._run_record(root, exp, w1).returncode, 0)
                before = self._published_files(root, exp)

                for retry_status in ("pass", "fail"):
                    w2 = self._make_work(
                        root, f"work2-{retry_status}", exp,
                        corner_status=retry_status, draws_bytes=draws2, log_text="log 2\n",
                    )
                    res = self._run_record(root, exp, w2)
                    self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
                    self.assertEqual(self._published_files(root, exp), before)

            with self.subTest(runner=exp, shape="preexisting-md-and-draws"):
                root = self._make_checkout()
                rec_dir = root / "sim" / exp / "records"
                rec_dir.mkdir(parents=True, exist_ok=True)
                (rec_dir / f"{self.RID}.md").write_bytes(b"# Preexisting record\n")
                (rec_dir / f"{self.RID}-draws.csv").write_bytes(b"point,draw_index\nold,0\n")
                before = self._published_files(root, exp)

                for retry_status in ("pass", "fail"):
                    w2 = self._make_work(
                        root, f"work-{retry_status}", exp,
                        corner_status=retry_status, draws_bytes=b"point,draw_index\nnew,0\n",
                    )
                    res = self._run_record(root, exp, w2)
                    self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
                    self.assertEqual(self._published_files(root, exp), before)

    def test_existing_draw_companion_alone_blocks_publication(self):
        for exp, _stem, _metric in self.BENCHES:
            with self.subTest(runner=exp):
                root = self._make_checkout()
                rec_dir = root / "sim" / exp / "records"
                rec_dir.mkdir(parents=True, exist_ok=True)
                (rec_dir / f"{self.RID}-draws.csv").write_bytes(b"point,draw_index\nalone,0\n")
                before = self._published_files(root, exp)

                work = self._make_work(
                    root, "work", exp, corner_status="pass", draws_bytes=b"point,draw_index\nnew,0\n"
                )
                res = self._run_record(root, exp, work)
                self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertEqual(self._published_files(root, exp), before)
                self.assertFalse((root / ".evidence-scratch").exists())

    def test_missing_draw_input_publishes_no_partial_record(self):
        for exp, _stem, _metric in self.BENCHES:
            with self.subTest(runner=exp):
                root = self._make_checkout()
                before = self._published_files(root, exp)
                work = self._make_work(root, "work", exp, corner_status="pass", draws_bytes=None)
                res = self._run_record(root, exp, work)
                self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertEqual(self._published_files(root, exp), before)
                self.assertFalse((root / ".evidence-scratch").exists())


class SanityProbeReferenceTests(McCheckoutCase):
    """Issue #882: `--sanity`'s check-probe is the wrapper's only reader of a
    per-draw CSV, and it takes the committed pre-trim record by name -- never a
    lookup over records/*-draws.csv, by which any record whose name sorts ahead
    of it (OLDER) would re-aim the comparison. ANCHOR is the record
    sim/closed-loop-vref-mc/README.md's "Live verification NOT performed" cites;
    a rebaseline updates it here and at the wrapper's probe call."""

    EXP = "closed-loop-vref-mc"
    ANCHOR = "20260909-232418-c9b83ab-draws.csv"
    OLDER = "20260101-000000-0000000-draws.csv"
    PROBE = 3  # run_klt_sim.sh's KLT_SIM_PROBE default

    def _fake_klt(self, root: Path) -> Path:
        """A klt whose every deck returns one vref, in the tree check-probe reads."""
        klt = root / "klt"
        klt.write_text(
            "#!/usr/bin/env python3\n"
            "import json, pathlib, sys\n"
            "if sys.argv[1] == '--version':\n"
            "    print('klt-fake')\n"
            "    sys.exit(0)\n"
            "request, out = pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[sys.argv.index('-o') + 1])\n"
            "print(json.dumps({'status': 'pass'}))\n"
            "for deck in json.loads(request.read_text())['decks']:\n"
            "    unit = out / request.stem / deck['id']\n"
            "    unit.mkdir(parents=True, exist_ok=True)\n"
            "    (unit / 'stdout.bin').write_text('v(vref) = 1.050000e+00\\n')\n",
            encoding="utf-8",
        )
        klt.chmod(0o755)
        return klt

    def test_probe_compares_against_the_committed_pre_trim_record(self):
        tracked = self.SIM / self.EXP / "records" / self.ANCHOR
        with tracked.open(newline="") as fh:
            committed = [r["vref_v"] for r in csv.DictReader(fh) if r["point"] == "nominal"]
        older = b"point,draw_index,seed,vref_v\n" + b"".join(
            f"nominal,{d},{20260909 + d},9.999999\n".encode() for d in range(self.PROBE))
        for others in ((), (self.OLDER,)):
            with self.subTest(records=(self.ANCHOR, *others)):
                root = self._make_checkout()
                exp = root / "sim" / self.EXP
                shutil.copy2(self.SIM / self.EXP / "testbench" / "tb_closed_loop_vref_mc.spice.tmpl",
                             exp / "testbench")
                netlist = root / "design" / "netlist" / "bandgap_startup.spice"
                netlist.parent.mkdir(parents=True)
                netlist.write_text("XMSENSE vdd sns gnd 0 nmos w=10u l=0.13u\n", encoding="utf-8")
                records = exp / "records"
                records.mkdir()
                shutil.copy2(tracked, records / self.ANCHOR)
                for name in others:
                    (records / name).write_bytes(older)

                res = self._run(root, self.EXP, root / "work", "--sanity", klt=str(self._fake_klt(root)))
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertEqual(re.findall(r"committed=(\S+)", res.stdout), committed[:self.PROBE])


if __name__ == "__main__":
    unittest.main()
