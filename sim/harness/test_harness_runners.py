#!/usr/bin/env python3
"""Integration tests for the klt-sim shell runners and submission identity.

The tests exercise the runner scripts with fixture reports and a mock klt.
Run from the repository root with python3 sim/harness/test_harness_runners.py.
"""

from __future__ import annotations

import ast
import contextlib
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
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boxtc_trim_klt as bt
import fixup_batch_report as fbr
import klt_corner_bundle as bundle
import klt_sim_evidence as kse
import offset_klt as ok
import pex_merge_shards as pms
import submission_identity as si
import trim_coverage_klt as tc
import trim_mc_klt as tm
from seed_deck import fill_deck
from test_trim_mc_klt import TEMPLATE as TRIM_TEMPLATE
from test_trim_mc_klt import bash_request_glob, write_seed_csv
from _test_support import TempDirCase

HARNESS = Path(__file__).resolve().parent
SIM_DIR = HARNESS.parent


def report_of(corners: list[dict]) -> dict:
    counts = Counter(c["status"] for c in corners)
    status = "fail" if counts["fail"] else "error" if counts["error"] else "pass"
    return {
        "status": status,
        "corner_count": len(corners),
        "passed": counts["pass"],
        "failed": counts["fail"],
        "errored": counts["error"],
        "corners": corners,
        "provenance": {"klt_version": "0.5.0"},
    }


# --------------------------------------------------------------------------
# submission identity / resumable shards (#332)
# --------------------------------------------------------------------------

MOCK_KLT = """#!/usr/bin/env bash
# mock `klt`: counts submissions, writes a passing report, runs no simulator
if [[ "$1" == "--version" ]]; then echo "mock-klt 1.0"; exit 0; fi
echo "$2" >> "${MOCK_COUNT}"
echo '{"status": "pass", "corners": [{"corner_id": "typ/27C", "artifacts": {"deck": "deck.cir"}}]}'
"""


class ResumeIdentityTests(TempDirCase):
    def setUp(self) -> None:
        super().setUp()
        self.klt = self.write("bin/klt", MOCK_KLT)
        self.klt.chmod(0o755)
        self.count = self.tmp / "count.txt"
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.tmpl = self.write("tmpl/body.tmpl", "* template v1\n.include @@PEX@@\n")
        self.extraction = "R1 a b 1\n"
        self.make_inputs()

    def make_inputs(self, template=None, extraction=None, body_extra="", measure="vref_v",
                    axis=(-40, 27)) -> None:
        """Mimic a runner's regeneration of body / PEX include / request."""
        if template is not None:
            self.tmpl.write_text(template, encoding="utf-8")
        (self.work / "pex_body.inc").write_text(extraction or self.extraction, encoding="utf-8")
        body = self.tmpl.read_text().replace("@@PEX@@", "pex_body.inc") + body_extra
        (self.work / "body-typ.spice").write_text(body, encoding="utf-8")
        req = {"netlist": str(self.work / "body-typ.spice"),
               "corners": {"temperature_c": list(axis)},
               "measurements": [{"name": measure, "spice": f".meas tran {measure} find v(a) at=1m"}]}
        (self.work / "request-typ.json").write_text(json.dumps(req), encoding="utf-8")

    def shard(self, **env) -> subprocess.CompletedProcess:
        script = (
            f'set -euo pipefail; WORK="{self.work}"; HARNESS_DIR="{HARNESS}"; KLT_BIN="{self.klt}"; '
            f'IDENT_ARGS=(--declare "klt_version=mock" --extra "{self.tmpl}"); '
            f'source "{HARNESS}/submission_identity.sh"; '
            'si_shard request-typ.json report-typ.json artifacts-typ "typ (test)"'
        )
        e = {**os.environ, "MOCK_COUNT": str(self.count)}
        e.pop(si.ENV_ALLOW_LEGACY, None)
        e.pop(si.ENV_REDISPATCH, None)
        e.update(env)
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=e)

    def submissions(self) -> int:
        return len(self.count.read_text().split()) if self.count.exists() else 0

    def first_run(self) -> None:
        r = self.shard()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.submissions(), 1)
        self.assertTrue(si.sidecar_path(self.work / "report-typ.json").is_file())

    def test_unchanged_resume_reuses_without_redispatch(self) -> None:
        self.first_run()
        self.make_inputs()  # regeneration is byte-identical
        r = self.shard()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.submissions(), 1)
        self.assertIn("skipping", r.stdout)

    def test_mutations_invalidate_reuse(self) -> None:
        cases = {
            "template": dict(template="* template v2\n.include @@PEX@@\n"),
            "included extraction": dict(extraction="R1 a b 2\n"),
            "request measurement": dict(measure="vref_other"),
            "request axis": dict(axis=(-40, 27, 125)),
            "generated body": dict(body_extra=".param x=1\n"),
        }
        for name, mut in cases.items():
            with self.subTest(name):
                self.setUp()
                self.first_run()
                self.make_inputs(**mut)
                r = self.shard()
                self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
                self.assertEqual(self.submissions(), 1)  # refused, not silently reused
                self.assertIn("different inputs", r.stderr)
                self.assertIn("new work dir", r.stderr.lower())
                self.tearDown()

    def test_stale_redispatch_opt_in_resubmits_and_rebinds(self) -> None:
        self.first_run()
        self.make_inputs(extraction="R1 a b 2\n")
        r = self.shard(**{si.ENV_REDISPATCH: "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.submissions(), 2)
        self.assertEqual(self.shard().returncode, 0)  # now bound to the new inputs
        self.assertEqual(self.submissions(), 2)

    def test_declared_identity_change_invalidates(self) -> None:
        self.first_run()
        r = subprocess.run(
            [sys.executable, str(HARNESS / "submission_identity.py"), "check",
             str(self.work / "request-typ.json"), str(self.work / "report-typ.json"),
             "--declare", "klt_version=other", "--extra", str(self.tmpl)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, si.EXIT_REFUSE)
        self.assertIn("declared", r.stderr)

    def test_seed_renderer_provenance_on_resume(self) -> None:
        request = self.work / "request-typ.json"
        report = self.work / "report-typ.json"
        seeds = self.write("seeds.csv", "corner_label,temp_c\ntyp,27\n")
        renderer = self.write("seed_deck.py", (HARNESS / "seed_deck.py").read_text())
        old_extras = [self.tmpl, seeds]
        extras = [*old_extras, renderer]

        def bind(files: list[Path]) -> None:
            si.begin(request, report, files, {})
            report.write_text('{"status": "pass"}')
            si.commit(report)

        bind(old_extras)
        self.assertEqual(si.check(request, report, old_extras, {}, env={})[0], si.EXIT_REUSE)
        self.assertEqual(si.check(request, report, extras, {}, env={})[0], si.EXIT_REFUSE)
        bind(extras)
        self.assertEqual(si.check(request, report, extras, {}, env={})[0], si.EXIT_REUSE)
        with renderer.open("a") as f:
            f.write("\n# renderer edit\n")
        rc, message = si.check(request, report, extras, {}, env={})
        self.assertEqual(rc, si.EXIT_REFUSE)
        self.assertIn("changed: extras", message)

    def test_legacy_report_without_sidecar_is_refused_not_trusted(self) -> None:
        (self.work / "report-typ.json").write_text('{"status": "pass"}')
        r = self.shard()
        self.assertEqual(r.returncode, 4)
        self.assertEqual(self.submissions(), 0)
        self.assertIn("no committed submission identity", r.stderr)

    def test_legacy_report_explicit_opt_in_reuses_with_warning(self) -> None:
        (self.work / "report-typ.json").write_text('{"status": "pass"}')
        r = self.shard(**{si.ENV_ALLOW_LEGACY: "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.submissions(), 0)
        self.assertIn("UNBOUND", r.stdout)

    def test_sidecar_only_written_after_submission_completes(self) -> None:
        report = self.work / "report-typ.json"
        si.begin(self.work / "request-typ.json", report, [], {})
        self.assertFalse(si.sidecar_path(report).exists())
        self.assertTrue(si.pending_path(report).exists())
        # a pending identity never authorises reuse
        report.write_text('{"status": "pass"}')
        rc, _ = si.check(self.work / "request-typ.json", report, [], {}, env={})
        self.assertEqual(rc, si.EXIT_REFUSE)
        # no report written => commit refuses and no sidecar appears
        report.unlink()
        with self.assertRaises(si.IdentityError):
            si.commit(report)
        self.assertFalse(si.sidecar_path(report).exists())

    def test_inputs_changing_during_submission_are_not_committed(self) -> None:
        report = self.work / "report-typ.json"
        si.begin(self.work / "request-typ.json", report, [], {})
        report.write_text('{"status": "pass"}')
        (self.work / "pex_body.inc").write_text("R1 a b 99\n")
        with self.assertRaises(si.IdentityError):
            si.commit(report)
        self.assertFalse(si.sidecar_path(report).exists())

    def test_non_pass_report_is_redispatched(self) -> None:
        (self.work / "report-typ.json").write_text('{"status": "fail"}')
        self.assertEqual(self.shard().returncode, 0)
        self.assertEqual(self.submissions(), 1)

    def test_fixup_snapshots_original_submitted_body_not_regenerated(self) -> None:
        self.first_run()
        report = self.work / "report-typ.json"
        deck = self.work / "deck.cir"
        deck.write_text('.include "/var/tmp/eda-job-1/inputs/netlist.cir"\n')
        # the world moves on after submission: body, include, template regenerate
        self.make_inputs(template="* CHANGED\n.include @@PEX@@\n", extraction="R1 a b 777\n")
        out = self.tmp / "fixed"
        rc = fbr.main([str(report), "--runner-pdk-root", "/opt/pdk", "--local-pdk-root", "/p",
                       "--decks-out", str(out), "-o", str(self.tmp / "fixed.json")])
        self.assertEqual(rc, 0)
        fixed = json.loads((self.tmp / "fixed.json").read_text())
        deck_text = Path(fixed["corners"][0]["artifacts"]["deck"]).read_text()
        body_path = Path(deck_text.split('"')[1])
        self.assertIn("template v1", body_path.read_text())
        self.assertNotIn("CHANGED", body_path.read_text())
        self.assertEqual((body_path.parent / "pex_body.inc").read_text(), self.extraction)

    def test_fixup_refuses_tampered_snapshot_and_unbound_report(self) -> None:
        self.first_run()
        report = self.work / "report-typ.json"
        (si.snapshot_dir(report) / "closure" / "pex_body.inc").write_text("tampered")
        with self.assertRaises(SystemExit):
            fbr.main([str(report), "--local-pdk-root", "/p", "--decks-out",
                      str(self.tmp / "o"), "-o", str(self.tmp / "o.json")])
        legacy = self.work / "report-legacy.json"
        legacy.write_text('{"status": "pass", "corners": []}')
        body = self.write("b.spice", "x")
        with self.assertRaises(SystemExit):  # regenerated --body alone is not accepted
            fbr.main([str(legacy), "--body", str(body), "--local-pdk-root", "/p",
                      "--decks-out", str(self.tmp / "o2"), "-o", str(self.tmp / "o2.json")])
        self.assertEqual(fbr.main([str(legacy), "--body", str(body), "--allow-unbound",
                                   "--local-pdk-root", "/p", "--decks-out", str(self.tmp / "o3"),
                                   "-o", str(self.tmp / "o3.json")]), 0)

    # --- the unbound fallback is generated only when it is used (#980) -----

    def unbound_report(self) -> Path:
        """A legacy report beside a deck naming the runner's staged include."""
        (self.work / "deck.cir").write_text('.include "/var/tmp/eda-job-1/inputs/netlist.cir"\n')
        legacy = self.work / "report-legacy.json"
        legacy.write_text(json.dumps(report_of([{"corner_id": "typ/27C", "status": "pass",
                                                 "artifacts": {"deck": "deck.cir"}}])))
        return legacy

    def fixed_body(self, name: str) -> Path:
        """The body the fixed report NAME.json's deck includes."""
        fixed = json.loads((self.tmp / f"{name}.json").read_text())
        return Path(Path(fixed["corners"][0]["artifacts"]["deck"]).read_text().split('"')[1])

    def test_bound_report_never_reads_the_fallback_source_even_with_the_opt_in(self) -> None:
        self.first_run()
        report = self.work / "report-typ.json"
        (self.work / "deck.cir").write_text('.include "/var/tmp/eda-job-1/inputs/netlist.cir"\n')
        # the world moves on after submission: body, include, template regenerate
        self.make_inputs(template="* CHANGED\n.include @@PEX@@\n", extraction="R1 a b 777\n")
        fallback = self.work / "body-fixed-typ.spice"
        for source in (self.work / "body-typ.spice", self.work / "absent.spice"):
            with self.subTest(source=source.name):
                rc = fbr.main([str(report), "--allow-unbound", "--body", str(fallback),
                               "--body-source", str(source), "--runner-pdk-root", "/opt/pdk",
                               "--local-pdk-root", "/p", "--decks-out", str(self.tmp / "bound"),
                               "-o", str(self.tmp / "bound.json")])
                self.assertEqual(rc, 0)
                self.assertFalse(fallback.exists())
                body = self.fixed_body("bound")
                self.assertEqual(body, self.tmp / "bound/submitted-body/body-typ.spice")
                self.assertIn("template v1", body.read_text())
                self.assertNotIn("CHANGED", body.read_text())
                self.assertEqual((body.parent / "pex_body.inc").read_text(), self.extraction)

    def test_unbound_opt_in_writes_the_fallback_from_the_regenerated_body(self) -> None:
        legacy = self.unbound_report()
        # The regenerated body carries both spellings a batch body has: the
        # per-process bridge's quoted runner PDK path, and a bare include.
        self.make_inputs(body_extra=(
            '.lib "/opt/pdk/sg13g2/libs.tech/ngspice/models/cornerMOShv.lib" mos_typ\n'
            "pre_osdi /opt/pdk/sg13g2/libs.tech/ngspice/osdi/psp103.osdi\n"))
        regenerated = self.work / "body-typ.spice"
        fallback = self.work / "body-fixed-typ.spice"
        args = [str(legacy), "--body", str(fallback), "--body-source", str(regenerated),
                "--runner-pdk-root", "/opt/pdk", "--local-pdk-root", "/p"]
        # The default refusal stands: no opt-in, nothing written.
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            fbr.main([*args, "--decks-out", str(self.tmp / "refused"),
                      "-o", str(self.tmp / "refused.json")])
        self.assertFalse(fallback.exists())
        # With the opt-in, fixup itself writes the fallback at --body -- the
        # sibling name the runner always used, so the bare include resolves --
        # repointing the runner paths as a submitted body's are (#983).
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = fbr.main([*args, "--allow-unbound", "--decks-out", str(self.tmp / "unbound"),
                           "-o", str(self.tmp / "unbound.json")])
        self.assertEqual(rc, 0)
        self.assertIn("WARNING report-legacy.json is unbound; using --body", err.getvalue())
        want = regenerated.read_text().replace('"/opt/pdk/', '"/p/')
        self.assertIn('.lib "/p/sg13g2/libs.tech/ngspice/models/cornerMOShv.lib" mos_typ\n', want)
        want = want.replace("pre_osdi /opt/pdk/", "pre_osdi /p/")
        self.assertIn("pre_osdi /p/sg13g2/libs.tech/ngspice/osdi/psp103.osdi\n", want)
        self.assertEqual(fallback.read_text(), want)
        body = self.fixed_body("unbound")
        self.assertEqual(body, fallback)
        self.assertEqual((body.parent / "pex_body.inc").read_text(), self.extraction)

    def test_body_source_needs_body_and_an_absent_source_is_refused(self) -> None:
        legacy = self.unbound_report()
        fallback = self.work / "body-fixed-typ.spice"
        cases = ((["--body-source", str(self.work / "body-typ.spice")], "--body-source needs --body"),
                 (["--body", str(fallback), "--body-source", str(self.work / "absent.spice")],
                  "regenerated body not found"))
        for extra, message in cases:
            with (self.subTest(message=message), contextlib.redirect_stderr(io.StringIO()) as err,
                  self.assertRaises(SystemExit)):
                fbr.main([str(legacy), *extra, "--allow-unbound", "--local-pdk-root", "/p",
                          "--decks-out", str(self.tmp / "o"), "-o", str(self.tmp / "o.json")])
            self.assertIn(message, err.getvalue())
        self.assertFalse(fallback.exists())

    def test_tampered_snapshot_is_refused_even_with_the_opt_in_and_a_fallback_source(self) -> None:
        # An identity that exists but no longer verifies is refused; the
        # legacy opt-in is for a report with NO identity, and the offer of a
        # regenerated body does not rescue it.
        self.first_run()
        report = self.work / "report-typ.json"
        (si.snapshot_dir(report) / "closure" / "pex_body.inc").write_text("tampered")
        fallback = self.work / "body-fixed-typ.spice"
        with (contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit)):
            fbr.main([str(report), "--allow-unbound", "--body", str(fallback),
                      "--body-source", str(self.work / "body-typ.spice"), "--local-pdk-root", "/p",
                      "--decks-out", str(self.tmp / "o"), "-o", str(self.tmp / "o.json")])
        self.assertIn("altered since submission", err.getvalue())
        self.assertFalse(fallback.exists())
        self.assertFalse((self.tmp / "o/submitted-body").exists())


class BoundShardCheckTests(TempDirCase):
    """The one merge-side check (#994) every bench runs before it reads a fleet
    shard: the sidecar must name the request, body and seed record the bench's
    binding fixed at preparation time."""

    REPORT = "report-typ.json"
    BINDING = {"seed_name": "seeds.csv", "seed_sha256": "s" * 64,
               "shards": {"typ": {"request_sha256": "1" * 64, "body_sha256": "b" * 64}}}
    LABELS = dict(tool="bench_klt", binding_file="binding.json")

    def sidecar(self, **override) -> Path:
        path = si.sidecar_path(self.tmp / self.REPORT)
        path.write_text(json.dumps({
            "request_sha256": "1" * 64, "closure": {"body-typ.spice": "b" * 64},
            "extras": {"seeds.csv": "s" * 64}, **override}), encoding="utf-8")
        return path

    def check(self, sid: str = "typ", body: str = "body-typ.spice") -> None:
        si.require_submitted_as_bound(self.tmp / self.REPORT, sid, body, self.BINDING, **self.LABELS)

    def test_sidecar_naming_the_bound_request_body_and_seed_passes(self) -> None:
        self.sidecar()
        self.check()

    def test_missing_sidecar_or_unbound_shard_is_refused_with_the_labels(self) -> None:
        pattern = r"^bench_klt: {}: no bound submission identity \(report-typ\.identity\.json\)$"
        with self.assertRaisesRegex(SystemExit, pattern.format("typ")):
            self.check()
        self.sidecar()
        with self.assertRaisesRegex(SystemExit, pattern.format("other")):
            self.check(sid="other")

    def test_drift_in_any_of_the_three_fields_is_refused(self) -> None:
        pattern = (r"^bench_klt: typ: the submitted request/body/seed are not the ones binding\.json "
                   r"binds -- the work directory was re-prepared after submission$")
        for field, override in (("request", {"request_sha256": "0" * 64}),
                                ("body", {"closure": {"body-typ.spice": "0" * 64}}),
                                ("seed", {"extras": {"seeds.csv": "0" * 64}})):
            with self.subTest(field=field):
                self.sidecar(**override)
                with self.assertRaisesRegex(SystemExit, pattern):
                    self.check()

    def test_absent_or_null_closure_and_extras_count_as_drift(self) -> None:
        for ident in ({"request_sha256": "1" * 64},
                      {"request_sha256": "1" * 64, "closure": None,
                       "extras": {"seeds.csv": "s" * 64}},
                      {"request_sha256": "1" * 64, "closure": {"body-typ.spice": "b" * 64},
                       "extras": None}):
            with self.subTest(ident=ident):
                si.sidecar_path(self.tmp / self.REPORT).write_text(json.dumps(ident), encoding="utf-8")
                with self.assertRaisesRegex(SystemExit, "re-prepared"):
                    self.check()

    def test_body_is_read_under_the_callers_own_filename(self) -> None:
        self.sidecar()
        with self.assertRaisesRegex(SystemExit, "re-prepared"):
            self.check(body="body-fixed-typ.spice")

    def test_malformed_sidecar_is_never_accepted(self) -> None:
        si.sidecar_path(self.tmp / self.REPORT).write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.check()


class PexSanityRequestTests(TempDirCase):
    """The local sanity path's two renders -- body, then request -- through the
    real pex_runner.sh and a mock klt (issues #830 and #944): the shared
    renderer's bytes, and an unfilled token stopping before the engine."""

    #: The body stand-in: pex_instantiate_body with BODY_TEMPLATE and the
    #: KEY=VALUE arguments, then the request -- every --sanity arm's order.
    BODY_STANDIN = """\
set -euo pipefail
EXP=bench
STEM=bench
source "$1" --sanity
shift
BODY_TEMPLATE="${TEMPLATE}"
pex_instantiate_body "${OSDI_DIR}" "${WORK}/pex_body.inc" "$@" > "${WORK}/body.spice" || exit $?
pex_sanity_local || exit $?
"""

    #: The family stand-in: each --sanity arm's own call into
    #: pex_instantiate_body, exactly as the runners make it -- the AC and Vref
    #: family runners' shared mains over a fixture PEX include, the core
    #: bench's native-supply call, and the schematic entry points behind
    #: pex_schematic_dut_setup's width render. The enricher is a
    #: stub and the anchor gate a no-op: neither is under test here.
    FAMILY_STANDIN = """\
set -euo pipefail
EXP=bench
STEM=bench
source "$1" --sanity
BODY_TEMPLATE="${TEMPLATE}"
case "${FAMILY}" in
  ac)
    source "${HARNESS_DIR}/pex_ac_runner.sh"
    KIND=fixture
    check_anchors() { :; }
    _ac_main "${WORK}/pex_body.inc" pex_record_mint
    ;;
  ac-schematic)
    pex_schematic_dut_setup --dut-template "${TEMPLATE}"
    source "${HARNESS_DIR}/pex_ac_runner.sh"
    KIND=fixture
    check_anchors() { :; }
    schematic_ac_main
    ;;
  vref)
    source "${HARNESS_DIR}/pex_vref_runner.sh"
    check_anchors() { :; }
    _vref_main "${WORK}/pex_body.inc" pex_record_mint
    ;;
  vref-schematic)
    pex_schematic_dut_setup --dut-template "${TEMPLATE}"
    source "${HARNESS_DIR}/pex_vref_runner.sh"
    check_anchors() { :; }
    schematic_vref_main
    ;;
  supply)
    pex_schematic_dut_setup --dut-template "${TEMPLATE}"
    source "${HARNESS_DIR}/supply_bench_runner.sh"
    check_anchors() { :; }
    supply_bench_main
    ;;
  core)
    pex_instantiate_body "${OSDI_DIR}" "${WORK}/pex_body.inc" > "${WORK}/body.spice" || exit $?
    pex_sanity_local '{"supply_v": {"Vvdd": [3.30]}}' || exit $?
    ;;
esac
"""

    #: The fixture's body template: every token a --sanity arm fills.
    BODY = ("* bench body\n"
            "pre_osdi @@OSDI_DIR@@/psp103.osdi\n"
            ".include @@PEX_BODY@@\n"
            "Vvdd vdd 0 DC @@VDD@@ AC 1 0\n"
            "XMSENSE det sns1 vss vss sg13_hv_nmos w=@@MSENSE_W@@ l=0.5u\n"
            ".options @@OPTS@@\n")

    #: family -> the committed body templates its --sanity renders: the ten
    #: distinct templates of the eleven PEX/schematic runners (the PEX box-TC
    #: runner shares the endpoint PEX template) plus the PSRR proposal variant
    FAMILY_TEMPLATES = {
        "ac": ("closed-loop-psrr-pex/testbench/closed_loop_psrr_pex.body.spice.tmpl",
               "closed-loop-zout-pex/testbench/closed_loop_zout_pex.body.spice.tmpl"),
        "ac-schematic": ("closed-loop-psrr/testbench/closed_loop_psrr.body.spice.tmpl",
                         "closed-loop-psrr/variants/p12-w2.body.spice.tmpl"),
        "vref": ("closed-loop-vref-pvt-pex/testbench/closed_loop_vref_pvt_pex.body.spice.tmpl",),
        "vref-schematic": (
            "closed-loop-vref-pvt/testbench/closed_loop_vref_pvt.body.spice.tmpl",
            "closed-loop-vref-pvt-boxtc/testbench/closed_loop_vref_pvt_boxtc.body.spice.tmpl"),
        "supply": ("closed-loop-iq/testbench/closed_loop_iq.body.spice.tmpl",
                   "closed-loop-startup/testbench/closed_loop_startup.body.spice.tmpl",
                   "startup-time-to-release/testbench/startup_time_to_release.body.spice.tmpl"),
        "core": ("core-open-loop-bias-pex/testbench/core_open_loop_bias_pex.body.spice.tmpl",),
    }

    #: the families whose DUT rides the width-rendered template, body ref "unused"
    SCHEMATIC = ("ac-schematic", "vref-schematic", "supply")

    def setUp(self) -> None:
        super().setUp()
        self.work = self.tmp / "work"
        self.write("work/body.spice", "* sanity body\n")
        self.write("harness/klt_corner_bundle.py",
                   "import pathlib, sys\npathlib.Path(sys.argv[2]).touch()\n")
        self.write("harness/enrich_ac_report.py", "import sys\nsys.exit(0)\n")
        self.write("lib/msense_width.sh", 'read_msense_width() { MSENSE_W="10u"; }\n')
        for name in ("submission_identity.sh", "seed_deck.py",
                     "pex_ac_runner.sh", "pex_vref_runner.sh", "supply_bench_runner.sh"):
            (self.tmp / "harness" / name).symlink_to(HARNESS / name)
        self.write("env.sh", "PDK=fixture\n")
        self.osdi = self.write("fixture/libs.tech/ngspice/osdi/psp103.osdi", "").parent
        self.klt = self.write("klt", MOCK_KLT)
        self.klt.chmod(0o755)
        self.runner = self.write("bench/run.sh", """\
set -euo pipefail
EXP=bench
STEM=bench
source "$1" --sanity
pex_sanity_local "$2" || exit $?
""")
        self.body_runner = self.write("bench/body.sh", self.BODY_STANDIN)
        self.family_runner = self.write("bench/family.sh", self.FAMILY_STANDIN)
        self.template = self.write("bench/testbench/bench.request.json.tmpl", json.dumps({
            "netlist": "@@BODY@@", "models": {"lib": "@@CORNER_BUNDLE@@"},
            "corners": {"process": ["typ", "fs"], "temperature_c": [-40, 125]},
        }))
        self.body_template = self.write("bench/testbench/bench.body.spice.tmpl", self.BODY)
        self.count = self.tmp / "submissions"

    def run_bench(self, runner: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(runner), str(HARNESS / "pex_runner.sh"), *args],
            env={"PATH": os.environ["PATH"], "HOME": str(self.tmp), "PDK_ROOT": str(self.tmp),
                 "KLT_SIM_KLT": str(self.klt), "KLT_SIM_WORK": str(self.work),
                 "MOCK_COUNT": str(self.count), **env}, capture_output=True, text=True)

    def run_sanity(self, extra: dict) -> subprocess.CompletedProcess:
        return self.run_bench(self.runner, json.dumps(extra))

    def run_body(self, *kv: str, **env: str) -> subprocess.CompletedProcess:
        return self.run_bench(self.body_runner, *kv, TEMPLATE=str(self.body_template), **env)

    def expected_body(self, template: Path, body_ref: str, kv: dict[str, str]) -> bytes:
        return fill_deck(template.read_text(), {
            "@@OSDI_DIR@@": str(self.osdi), "@@PEX_BODY@@": body_ref,
            **{f"@@{key}@@": value for key, value in kv.items()}}, "body").encode()

    def test_valid_request_bytes(self):
        supply = {"Vvdd": [3.3]}
        run = self.run_sanity({"supply_v": supply, "temperature_c": [-40]})
        self.assertEqual(run.returncode, 0, run.stderr)
        expected = {"netlist": str(self.work / "body.spice"),
                    "models": {"lib": str(self.work / "sg13g2_corners.lib")},
                    "corners": {"process": ["typ"], "temperature_c": [27], "supply_v": supply}}
        self.assertEqual((self.work / "request.json").read_bytes(),
                         (json.dumps(expected, indent=2) + "\n").encode())
        self.assertEqual(self.count.read_text().splitlines(), ["request.json"])

    def assert_refused(self, extra: dict, token: str) -> None:
        run = self.run_sanity(extra)
        self.assertNotEqual(run.returncode, 0, run.stdout)
        self.assertIn(token, run.stderr)
        self.assertFalse((self.work / "request.json").exists())
        self.assertFalse(self.count.exists())

    def test_unknown_template_token_stops_dispatch(self):
        request = json.loads(self.template.read_text())
        request["corners"]["process"] = ["@@PROCESS_TYPO@@"]
        self.template.write_text(json.dumps(request))
        self.assert_refused({}, "@@PROCESS_TYPO@@")

    def test_unknown_token_in_extra_corners_stops_dispatch(self):
        self.assert_refused({"supply_v": {"@@EXTRA_TYPO@@": [3.3]}}, "@@EXTRA_TYPO@@")

    def test_unknown_token_in_overridden_temperature_stops_dispatch(self):
        self.assert_refused({"temperature_c": ["@@EXTRA_TYPO@@"]}, "@@EXTRA_TYPO@@")

    def test_body_bytes_are_the_shared_renderers_and_reach_the_request(self):
        run = self.run_body("VDD=3.30", "MSENSE_W=10u", "OPTS=reltol=5e-3")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual((self.work / "body.spice").read_bytes(), (
            "* bench body\n"
            f"pre_osdi {self.osdi}/psp103.osdi\n"
            f".include {self.work}/pex_body.inc\n"
            "Vvdd vdd 0 DC 3.30 AC 1 0\n"
            "XMSENSE det sns1 vss vss sg13_hv_nmos w=10u l=0.5u\n"
            ".options reltol=5e-3\n").encode())
        self.assertEqual((self.work / "body.spice").read_bytes(), self.expected_body(
            self.body_template, f"{self.work}/pex_body.inc",
            {"VDD": "3.30", "MSENSE_W": "10u", "OPTS": "reltol=5e-3"}))
        request = json.loads((self.work / "request.json").read_text())
        self.assertEqual(request["netlist"], str(self.work / "body.spice"))
        self.assertEqual(self.count.read_text().splitlines(), ["request.json"])

    def test_body_substitution_is_literal(self):
        osdi = self.write("a&b/osdi/psp103.osdi", "").parent
        run = self.run_body("VDD=3.30", "MSENSE_W=10u", "OPTS=reltol=5e-3",
                            SG13G2_OSDI_DIR=str(osdi))
        self.assertEqual(run.returncode, 0, run.stderr)
        body = (self.work / "body.spice").read_text()
        self.assertIn(f"pre_osdi {osdi}/psp103.osdi\n", body)
        self.assertNotIn("@@", body)
        self.assertEqual(self.count.read_text().splitlines(), ["request.json"])

    def test_body_typo_is_named_before_klt(self):
        committed = (SIM_DIR / "closed-loop-vref-pvt-pex" / "testbench"
                     / "closed_loop_vref_pvt_pex.body.spice.tmpl")
        typo = self.write("typo.body.spice.tmpl",
                          committed.read_text().replace("@@VDD@@", "@@VDD_TYPO@@"))
        run = self.run_bench(self.family_runner, FAMILY="vref", TEMPLATE=str(typo))
        self.assertNotEqual(run.returncode, 0, run.stdout)
        self.assertIn("@@VDD_TYPO@@", run.stderr)
        self.assertEqual((self.work / "body.spice").read_bytes(), b"")
        self.assertFalse((self.work / "request.json").exists())
        self.assertFalse(self.count.exists())

    def test_every_family_argument_map_fills_its_committed_template(self):
        seeds = dict(zip(("FB_SEED", "SNS1_SEED", "SNS2_SEED", "VREF_SEED"), seed_values("5")))
        width = {"MSENSE_W": "10u"}
        kv_of = {"ac": {"VDD": "3.30", **seeds},
                 "ac-schematic": {"VDD": "3.30", **seeds, **width},
                 "vref": {"VDD": "3.30"},
                 "vref-schematic": {"VDD": "3.30", **width},
                 "supply": {"VDD": "3.30", **width},
                 "core": {}}
        self.write("closed-loop-startup/records/20261118-082945-3e600d97.csv",
                   seed_csv(SEED_HEADER_SANS_MSENSE, seed_rows("5")))
        for family, templates in self.FAMILY_TEMPLATES.items():
            schematic = family in self.SCHEMATIC
            for i, rel in enumerate(templates):
                with self.subTest(family=family, template=rel):
                    work = self.tmp / "work" / f"{family}-{i}"
                    work.mkdir(parents=True)
                    count = self.tmp / f"count-{family}-{i}"
                    run = self.run_bench(self.family_runner, FAMILY=family,
                                         TEMPLATE=str(SIM_DIR / rel),
                                         KLT_SIM_WORK=str(work), MOCK_COUNT=str(count))
                    self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                    # expected bytes come from the committed template, not from
                    # the width-rendered WORK copy the runner read
                    source = SIM_DIR / rel
                    if schematic:
                        self.assertIn("@@MSENSE_W@@", source.read_text())
                    body_ref = "unused" if schematic else f"{work}/pex_body.inc"
                    self.assertEqual((work / "body.spice").read_bytes(),
                                     self.expected_body(source, body_ref, kv_of[family]))
                    self.assertEqual(count.read_text().splitlines(), ["request.json"])


# --------------------------------------------------------------------------
# The PEX runners' merge entry point (issues #331, #981): pex_merge_shards.py,
# which the shared driver calls after fixup, driven against synthetic fixed
# shard reports with the inputs pex_batch_dispatch hands it.
# --------------------------------------------------------------------------

LABELS = ("typ", "bcs", "wcs", "sf", "fs")
HBT = {"typ": "hbt_typ", "bcs": "hbt_bcs", "wcs": "hbt_wcs", "sf": "hbt_typ", "fs": "hbt_typ"}
SUPPLIES = ("2.97", "3.30", "3.63")
PEX_RUNNERS = {
    "closed-loop-vref-pvt-pex": "closed_loop_vref_pvt_pex",
    "closed-loop-psrr-pex": "closed_loop_psrr_pex",
}


def supply_vid(vdd: str) -> str:
    """The suffix a shard's supply is filed under: the VALUE at two decimals,
    '.' -> 'p' (3.3 and 3.30 are both 3p30, 3.005 is 3p00) -- the generator's
    own f"{vdd:.2f}" rule, carried to every shell stage through manifest.tsv
    (#924)."""
    return f"{float(vdd):.2f}".replace(".", "p")


def display_names(vdds) -> list[str]:
    """What a PEX --batch calls each request in its messages, in dispatch
    order: the manifest row's process, plus its physical supply for a
    per-supply request (VDDS set) -- and no description of the request's
    size, which is the request's to state (#951)."""
    if vdds is None:
        return list(LABELS)
    return [f"{label}/{float(vdd)}V" for label in LABELS for vdd in vdds]


class PexMergeShardsTests(TempDirCase):
    def template(self, exp: str) -> Path:
        return SIM_DIR / exp / "testbench" / f"{PEX_RUNNERS[exp]}.request.json.tmpl"

    def temps(self, exp: str) -> list:
        return json.loads(self.template(exp).read_text())["corners"]["temperature_c"]

    def shards(self, exp: str, skip: tuple = (), dup: tuple = (), vdds=SUPPLIES,
               skip_plan: tuple = ()) -> Path:
        """Per-(label, vdd) `-fixed` reports and manifest.tsv as the runner
        leaves them: no supply axis (the ramp is baked in); vref_v encodes the
        shard's vdd. Filed under supply_vid(): the generator's two-decimal
        stem. `skip` omits both report file and plan row; `skip_plan` omits
        only the plan row (leaving the report file on disk)."""
        d = self.tmp / "work"
        if d.exists():
            shutil.rmtree(d)
        d.mkdir()
        rows: list[str] = []
        for label in LABELS:
            for vdd in vdds:
                if (label, vdd) in skip:
                    continue
                corners = [
                    {
                        "corner_id": f"{HBT[label]}/novdd/{t:g}C",
                        "process": HBT[label],
                        "temperature_c": t,
                        "status": "pass",
                        "measurements": [{"name": "vref_v", "value": float(vdd)}],
                    }
                    for t in self.temps(exp)
                ]
                if (label, vdd) in dup:
                    corners = corners + corners[:1]
                rep = report_of(corners)
                stem = f"{label}-{supply_vid(vdd)}"
                (d / f"report-{stem}-fixed.json").write_text(json.dumps(rep))
                if (label, vdd) not in skip_plan:
                    rows.append(f"{label}\t{float(vdd)}\t{stem}")
        (d / "manifest.tsv").write_text("\n".join(rows) + ("\n" if rows else ""))
        return d

    def call(self, exp: str, work: Path, *, vdds=SUPPLIES, plan: Path | None = None,
             native: bool = False, template: Path | None = None) -> subprocess.CompletedProcess:
        """The driver's merge stage on WORK: pex_merge_shards.py with the
        inputs pex_batch_dispatch passes it (native: VDDS unset, no --supplies)."""
        out = self.tmp / "report-merged.json"
        tmpl = template if template is not None else self.template(exp)
        argv = [sys.executable, str(HARNESS / "pex_merge_shards.py"),
                "--request-template", str(tmpl), "--work", str(work), "-o", str(out),
                "--plan", str(work / "manifest.tsv" if plan is None else plan)]
        if not native:
            argv += ["--supplies", *vdds]
        return subprocess.run(argv, check=False, capture_output=True, text=True)

    def test_complete_grid_merges_then_reaches_enrichment(self) -> None:
        for exp in PEX_RUNNERS:
            with self.subTest(exp=exp):
                work = self.shards(exp)
                r = self.call(exp, work)
                self.assertEqual(r.returncode, 0, r.stderr)
                merged = json.loads((self.tmp / "report-merged.json").read_text())
                n = len(LABELS) * len(SUPPLIES) * len(self.temps(exp))
                self.assertEqual(merged["corner_count"], n)
                self.assertTrue(merged["grid"]["complete"])
                self.assertEqual(len(merged["grid"]["expected"]), n)
                enriched = self.tmp / "report-enriched.json"
                e = subprocess.run(
                    [sys.executable, str(SIM_DIR / "harness" / "enrich_pvt_report.py"),
                     str(self.tmp / "report-merged.json"), "-o", str(enriched)],
                    check=False, capture_output=True, text=True, cwd=self.tmp,
                )
                self.assertEqual(e.returncode, 0, e.stderr)
                self.assertTrue(enriched.exists())
                (self.tmp / "report-merged.json").unlink()

    def test_supply_hint_matches_each_shards_declared_supply(self) -> None:
        for exp in PEX_RUNNERS:
            with self.subTest(exp=exp):
                work = self.shards(exp)
                # One merge argument per plan row, in plan order: the row's
                # supply is the shard's identity hint, its stem names the report.
                specs = pms.shard_specs(work / "manifest.tsv", work, per_supply=True)
                self.assertEqual(len(specs), len(LABELS) * len(SUPPLIES))
                for spec in specs:
                    hint, path = spec.split("=", 1)
                    label, vdd = hint.split("@")
                    self.assertEqual(path, f"{work}/report-{label}-{supply_vid(vdd)}-fixed.json")
                self.assertEqual([s.partition("@")[0] for s in specs],
                                 [label for label in LABELS for _ in SUPPLIES])
                # End to end: every merged corner's baked vdd (vref_v) equals
                # the supply identity the hint gave it ...
                self.assertEqual(self.call(exp, work).returncode, 0)
                merged = json.loads((self.tmp / "report-merged.json").read_text())
                ids = merged["grid"]["expected"]
                for c, ident in zip(merged["corners"], ids):
                    self.assertTrue(ident.endswith(f"_{c['measurements'][0]['value']:.2f}v"), ident)
                # ... and the expected grid is the runner's VDDS over the
                # template's own temperatures.
                self.assertEqual(ids, [f"{l}_{t:g}c_{float(v):.2f}v"
                                       for l in LABELS for v in SUPPLIES for t in self.temps(exp)])
                (self.tmp / "report-merged.json").unlink()

    def test_supply_spelling_does_not_change_the_shard_names(self) -> None:
        # 3.3 and 3.30 are one supply. The generator writes the same shard
        # plan and filenames for both spellings, while the merger derives
        # expected supplies independently from VDDS.
        short = ("2.97", "3.3", "3.63")
        for exp in PEX_RUNNERS:
            with self.subTest(exp=exp):
                work = self.shards(exp, vdds=short)  # on disk: the generator's names
                grids = []
                for vdds in (short, SUPPLIES):
                    r = self.call(exp, work, vdds=vdds)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    merged = json.loads((self.tmp / "report-merged.json").read_text())
                    self.assertTrue(merged["grid"]["complete"])
                    grids.append(merged["grid"]["expected"])
                    (self.tmp / "report-merged.json").unlink()
                self.assertEqual(grids[0], grids[1])
                self.assertEqual(len(grids[0]), len(LABELS) * len(SUPPLIES) * len(self.temps(exp)))
                for vdds in (short, SUPPLIES):
                    self.assertEqual(pms.grid_axes(self.template(exp), [float(v) for v in vdds])[1],
                                     [2.97, 3.3, 3.63])
                # The hint keeps the plan row's own spelling; nothing is rebuilt.
                self.assertIn(f"typ@3.3={work}/report-typ-{supply_vid('3.3')}-fixed.json",
                              pms.shard_specs(work / "manifest.tsv", work, per_supply=True))

    def test_halfway_supply_merges_with_physical_supply_and_fails_when_missing(self) -> None:
        # 3.005 rounds to stem 3p00 in Python (whereas bash printf rounded it
        # to 3p01). The merge reads the generator's stem and physical supply
        # while still validating against the independently declared VDDS axis.
        vdds = ("3.005",)
        exp = "closed-loop-vref-pvt-pex"
        work = self.shards(exp, vdds=vdds)
        self.assertEqual(pms.shard_specs(work / "manifest.tsv", work, per_supply=True)[0],
                         f"typ@3.005={work}/report-typ-3p00-fixed.json")
        self.assertEqual(pms.grid_axes(self.template(exp), [3.005])[1], [3.005])
        r = self.call(exp, work, vdds=vdds)
        self.assertEqual(r.returncode, 0, r.stderr)
        merged = json.loads((self.tmp / "report-merged.json").read_text())
        self.assertTrue(merged["grid"]["complete"])
        self.assertEqual(merged["corner_count"], len(LABELS) * len(self.temps(exp)))
        (self.tmp / "report-merged.json").unlink()

        # Dropping a planned report file fails before publication.
        (work / "report-wcs-3p00-fixed.json").unlink()
        r = self.call(exp, work, vdds=vdds)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.tmp / "report-merged.json").exists())

        # Dropping the row from manifest.tsv still fails grid validation
        # because expected axes stay independent of the shard plan.
        work = self.shards(exp, vdds=vdds, skip=(("wcs", "3.005"),))
        r = self.call(exp, work, vdds=vdds)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("missing", r.stderr)
        self.assertFalse((self.tmp / "report-merged.json").exists())

    def test_omitted_shard_rejected_before_publication(self) -> None:
        for exp in PEX_RUNNERS:
            with self.subTest(exp=exp):
                work = self.shards(exp)
                (work / "report-wcs-3p63-fixed.json").unlink()
                r = self.call(exp, work)
                self.assertNotEqual(r.returncode, 0)
                self.assertFalse((self.tmp / "report-merged.json").exists())

    def test_dropped_plan_row_rejected_against_independent_grid(self) -> None:
        # Even if every remaining planned report is on disk (or the omitted
        # shard's file is also present), dropping a row from manifest.tsv must
        # fail grid validation against the independently declared grid.
        for exp in PEX_RUNNERS:
            with self.subTest(exp=exp):
                work = self.shards(exp, skip_plan=(("wcs", "3.63"),))
                r = self.call(exp, work)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("missing", r.stderr)
                self.assertFalse((self.tmp / "report-merged.json").exists())

    def test_missing_empty_or_malformed_shard_plan_rejected(self) -> None:
        exp = "closed-loop-vref-pvt-pex"
        work = self.shards(exp)
        plan = work / "manifest.tsv"
        rows = plan.read_text().splitlines()
        for name, content in (
            ("missing", None),
            ("empty", ""),
            ("two-columns", "typ\t3.3\n"),
            ("four-columns", "typ\t3.3\ttyp-3p30\textra\n"),
            ("native-row-in-per-supply", "typ\t-\ttyp\n"),
        ):
            with self.subTest(case=name):
                if content is None:
                    plan.unlink(missing_ok=True)
                else:
                    plan.write_text(content)
                r = self.call(exp, work)
                self.assertNotEqual(r.returncode, 0)
                self.assertFalse((self.tmp / "report-merged.json").exists())

        # An explicit --plan path is read instead of WORK/manifest.tsv: the
        # complete default plan beside it does not rescue an alt plan that
        # dropped a row, and a per-supply row is refused for a native bench.
        alt_plan = self.write("alt-manifest.tsv",
                              "\n".join(ln for ln in rows if not ln.startswith("fs\t")) + "\n")
        plan.write_text("\n".join(rows) + "\n")
        r = self.call(exp, work, plan=alt_plan)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("missing", r.stderr)
        self.assertFalse((self.tmp / "report-merged.json").exists())
        alt_plan.write_text("typ\t3.3\ttyp-3p30\n")
        native_tmpl = SIM_DIR / "core-open-loop-bias-pex/testbench/core_open_loop_bias_pex.request.json.tmpl"
        r = self.call("core-open-loop-bias-pex", work, plan=alt_plan, native=True, template=native_tmpl)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("specifies supply", r.stderr)
        self.assertFalse((self.tmp / "report-merged.json").exists())

    def test_native_supply_merges_and_rejects_missing_plan_row(self) -> None:
        tmpl = SIM_DIR / "core-open-loop-bias-pex/testbench/core_open_loop_bias_pex.request.json.tmpl"
        corners_cfg = json.loads(tmpl.read_text())["corners"]
        supplies = corners_cfg["supply_v"]["Vvdd"]
        temps = corners_cfg["temperature_c"]
        work = self.tmp / "native-work"
        work.mkdir()
        rows = []
        for label in LABELS:
            corners = [
                {
                    "corner_id": f"{HBT[label]}/{v:g}V/{t:g}C",
                    "process": HBT[label],
                    "supply_v": {"Vvdd": v},
                    "temperature_c": t,
                    "status": "pass",
                    "measurements": [{"name": "vref_v", "value": 1.05}],
                }
                for v in supplies for t in temps
            ]
            (work / f"report-{label}-fixed.json").write_text(json.dumps(report_of(corners)))
            rows.append(f"{label}\t-\t{label}")
        (work / "manifest.tsv").write_text("\n".join(rows) + "\n")

        r = self.call("core-open-loop-bias-pex", work, native=True, template=tmpl)
        self.assertEqual(r.returncode, 0, r.stderr)
        merged = json.loads((self.tmp / "report-merged.json").read_text())
        self.assertTrue(merged["grid"]["complete"])
        self.assertEqual(merged["corner_count"], len(LABELS) * len(supplies) * len(temps))
        (self.tmp / "report-merged.json").unlink()

        (work / "manifest.tsv").write_text("\n".join(rows[:-1]) + "\n")
        r = self.call("core-open-loop-bias-pex", work, native=True, template=tmpl)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("missing", r.stderr)
        self.assertFalse((self.tmp / "report-merged.json").exists())

    def test_shard_missing_a_point_rejected(self) -> None:
        exp = "closed-loop-vref-pvt-pex"
        work = self.shards(exp)
        f = work / "report-fs-2p97-fixed.json"
        rep = json.loads(f.read_text())
        rep["corners"].pop()
        f.write_text(json.dumps(report_of(rep["corners"])))
        r = self.call(exp, work)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("missing", r.stderr)
        self.assertFalse((self.tmp / "report-merged.json").exists())

    def test_duplicate_identities_rejected(self) -> None:
        for exp in PEX_RUNNERS:
            with self.subTest(exp=exp):
                work = self.shards(exp, dup=(("typ", "3.30"),))
                r = self.call(exp, work)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("duplicate", r.stderr)
                self.assertFalse((self.tmp / "report-merged.json").exists())

    def test_runners_no_longer_call_merger_without_a_grid(self) -> None:
        # The merge call lives once, in the shared driver every PEX runner
        # sources, and goes through the SG13G2 entry point -- never the
        # generic merger's serialized CLI (#981).
        driver = (SIM_DIR / "harness" / "pex_runner.sh").read_text()
        self.assertIn('python3 "${HARNESS_DIR}/pex_merge_shards.py" "${merge_args[@]}"', driver)
        self.assertNotIn("--labels", driver)
        self.assertNotIn("CORNER_LABELS", driver)
        self.assertIn('--supplies "${VDDS[@]}"', driver)
        self.assertNotIn("merge_batch_shards.py", driver)
        self.assertNotIn("--expect-", driver)
        self.assertFalse((HARNESS / "pex_merge_call.sh").exists())
        for exp in PEX_RUNNERS:
            text = (SIM_DIR / exp / "run_klt_sim.sh").read_text()
            self.assertIn("harness/pex_runner.sh", text)
            self.assertNotIn("merge_batch_shards.py", text.replace("(sim/harness/merge_batch_shards.py)", ""))

    def test_plan_rows_set_stems_hints_and_order(self) -> None:
        # Stems, supply hints and merge order are the plan's, never rebuilt
        # from the corner map x VDDS: a plan whose rows are reordered merges
        # the same complete grid with its corners in that order.
        exp = "closed-loop-vref-pvt-pex"
        work = self.shards(exp)
        plan = work / "manifest.tsv"
        rows = plan.read_text().splitlines()
        self.assertEqual(pms.shard_specs(plan, work, per_supply=True)[:2], [
            f"typ@2.97={work}/report-typ-2p97-fixed.json",
            f"typ@3.3={work}/report-typ-3p30-fixed.json",
        ])
        plan.write_text("\n".join([rows[-1], *rows[:-1]]) + "\n")
        r = self.call(exp, work)
        self.assertEqual(r.returncode, 0, r.stderr)
        merged = json.loads((self.tmp / "report-merged.json").read_text())
        self.assertTrue(merged["grid"]["complete"])
        self.assertEqual([c["process"] for c in merged["corners"]][:len(self.temps(exp))],
                         ["fs"] * len(self.temps(exp)))

    def test_template_process_axis_checked_against_corner_map(self) -> None:
        exp = "closed-loop-vref-pvt-pex"
        work = self.shards(exp)
        request = json.loads(self.template(exp).read_text())
        for name, processes in (("reordered", ["bcs", "typ", "wcs", "sf", "fs"]),
                                ("short", list(LABELS[:-1])),
                                ("renamed", ["typ", "bcs", "wcs", "sf", "fast"])):
            with self.subTest(processes=name):
                request["corners"]["process"] = processes
                tmpl = self.write(f"{name}.request.json.tmpl", json.dumps(request))
                r = self.call(exp, work, template=tmpl)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("differ from klt_corner_bundle.CORNER_SECTIONS", r.stderr)
                self.assertFalse((self.tmp / "report-merged.json").exists())
        self.assertEqual(self.call(exp, work).returncode, 0)

    def test_native_supplies_come_from_the_templates_single_rail(self) -> None:
        exp = "closed-loop-vref-pvt-pex"
        with self.assertRaises(SystemExit) as ctx:
            pms.grid_axes(self.template(exp), None)
        self.assertIn("expected exactly one supply_v rail", str(ctx.exception))
        core = SIM_DIR / "core-open-loop-bias-pex/testbench/core_open_loop_bias_pex.request.json.tmpl"
        corners = json.loads(core.read_text())["corners"]
        self.assertEqual(pms.grid_axes(core, None),
                         (list(LABELS), list(corners["supply_v"]["Vvdd"]), list(corners["temperature_c"])))
        # The declared VDDS is the supply axis of a per-supply bench even
        # when its template also carries a rail.
        self.assertEqual(pms.grid_axes(core, [3.005])[1], [3.005])

    def test_bad_rows_and_wrong_supply_mode_refused(self) -> None:
        work = self.tmp / "work"
        work.mkdir()
        plan = work / "manifest.tsv"
        for name, content, per_supply, token in (
            ("two-columns", "typ\t3.3\n", True, "malformed"),
            ("four-columns", "typ\t3.3\ttyp-3p30\textra\n", True, "malformed"),
            ("blank-line", "typ\t3.3\ttyp-3p30\n\n", True, "malformed"),
            ("empty-field", "typ\t\ttyp-3p30\n", True, "malformed"),
            ("empty", "", True, "empty"),
            ("dash-row-in-per-supply", "typ\t-\ttyp\n", True, "omits supply"),
            ("supply-row-in-native", "typ\t3.3\ttyp-3p30\n", False, "specifies supply '3.3'"),
        ):
            with self.subTest(case=name):
                plan.write_text(content)
                with self.assertRaises(SystemExit) as ctx:
                    pms.shard_specs(plan, work, per_supply=per_supply)
                self.assertIn(token, str(ctx.exception))
        plan.unlink()
        with self.assertRaises(SystemExit) as ctx:
            pms.shard_specs(plan, work, per_supply=True)
        self.assertIn("shard plan not found", str(ctx.exception))
        # A well-formed row either side of the mode is accepted as is.
        plan.write_text("typ\t-\ttyp\nfs\t-\tfs\n")
        self.assertEqual(pms.shard_specs(plan, work, per_supply=False),
                         [f"typ={work}/report-typ-fixed.json", f"fs={work}/report-fs-fixed.json"])
        plan.write_text("typ\t3.3\ttyp-3p30\n")
        self.assertEqual(pms.shard_specs(plan, work, per_supply=True),
                         [f"typ@3.3={work}/report-typ-3p30-fixed.json"])

    def test_non_numeric_supplies_refused_and_spaced_work_dir_merges(self) -> None:
        exp = "closed-loop-vref-pvt-pex"
        work = self.shards(exp)
        spaced = self.tmp / "a work dir"
        work.rename(spaced)
        self.assertEqual(self.call(exp, spaced).returncode, 0)
        merged = json.loads((self.tmp / "report-merged.json").read_text())
        self.assertTrue(merged["grid"]["complete"])
        (self.tmp / "report-merged.json").unlink()
        r = self.call(exp, spaced, vdds=("2.97", "three", "3.63"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--supplies must be numbers", r.stderr)
        self.assertFalse((self.tmp / "report-merged.json").exists())


# --------------------------------------------------------------------------
# PEX shard plan (#899, #924). gen_pex_batch_requests.py writes each shard's
# process, optional physical supply, and exact stem into WORK/manifest.tsv;
# dispatch, fixup, and merge all read those rows rather than reconstructing
# names in Bash (where 3.005 formatted to 3p01 while Python wrote 3p00).
# Below, the real generator, the real pex_batch_dispatch loops and the real
# submission identity run against a mock klt; only the two stages that need
# fleet deck content (the report fixup and the merge) are stood in by a
# recorder that refuses a shard file that is not on disk (or run through the
# real pex_merge_shards.py when verifying grid validation).
# --------------------------------------------------------------------------

#: Stands in for fixup_batch_report.py and pex_merge_shards.py: records its
#: argv to $STAGE_LOG (one JSON list per call), refuses a shard file that is
#: not on disk (the merge's, like the entry point's, from the plan's stems
#: under --work), and writes the output the next stage reads. Runs no simulator.
STAGE_RECORDER = """\
import json, os, pathlib, shutil, sys
prog, argv = pathlib.Path(sys.argv[1]).name, sys.argv[2:]
with open(os.environ["STAGE_LOG"], "a") as log:
    log.write(json.dumps([prog, *argv]) + "\\n")
out = pathlib.Path(argv[argv.index("-o") + 1])
if prog == "fixup_batch_report.py":
    # the report, and the regenerated body offered as the unbound fallback's
    # source; --body names a destination a bound campaign never writes (#980)
    shards = [pathlib.Path(argv[0]), pathlib.Path(argv[argv.index("--body-source") + 1])]
else:
    plan, work = pathlib.Path(argv[argv.index("--plan") + 1]), pathlib.Path(argv[argv.index("--work") + 1])
    shards = [work / f"report-{row.split(chr(9))[2]}-fixed.json" for row in plan.read_text().splitlines()]
missing = [str(p) for p in shards if not p.is_file()]
if missing:
    sys.exit(f"{prog}: no shard file on disk: {missing}")
if prog == "fixup_batch_report.py":
    shutil.copy(argv[0], out)
else:
    out.write_text(json.dumps({"status": "pass"}))
"""


class PexShardNamingTests(TempDirCase):
    """Every stage of a PEX runner's --batch uses the generator's shard plan
    (process, optional physical supply, exact stem) without rebuilding names."""

    def setUp(self) -> None:
        super().setUp()
        self.recorder = self.write("stage_recorder.py", STAGE_RECORDER)
        self.write("env.sh", "PDK=fixture\n")
        self.write("fixture/libs.tech/ngspice/osdi/psp103.osdi", "")
        (self.tmp / "harness").mkdir()
        for name in ("submission_identity.sh", "submission_identity.py",
                     "gen_pex_batch_requests.py", "klt_corner_bundle.py", "seed_deck.py",
                     "fixup_batch_report.py"):
            (self.tmp / "harness" / name).symlink_to(HARNESS / name)

    def bench(self, vdds=None, in_flight: int | None = None, *,
              templates: tuple[Path, Path] | None = None, real_fixup: bool = False) -> Path:
        """A PEX runner carrying only the driver's own config -- VDDS as
        spelled (None: the supply swept natively), the concurrent-set opt-in
        -- over templates for that layout, with the fleet-content stages
        recorded instead of run. TEMPLATES (request, body) stands a committed
        experiment's own pair in for the synthetic one. REAL_FIXUP lets
        fixup_batch_report.py itself run (only the merge is recorded)."""
        corners = {"process": list(LABELS), "temperature_c": [-40, 27, 125]}
        body = "* bench body\n.include @@PEX_BODY@@\n"
        if vdds is None:
            corners["supply_v"] = {"Vvdd": [3.3]}
            body += "Vdd vdd 0 3.30\n"
        else:
            body += "Vdd vdd 0 @@VDD@@\n"
        request = json.dumps(
            {"netlist": "@@BODY@@", "models": {"lib": "@@CORNER_BUNDLE@@"}, "corners": corners})
        if templates is not None:
            request, body = (path.read_text() for path in templates)
        self.write("bench/testbench/bench.request.json.tmpl", request)
        self.write("bench/testbench/bench.body.spice.tmpl", body)
        lines = ["#!/usr/bin/env bash", "set -euo pipefail",
                 "enable -n mapfile 2>/dev/null || :", "EXP=bench", "STEM=bench"]
        if vdds is not None:
            lines.append(f"VDDS=({' '.join(vdds)})")
        if in_flight is not None:
            lines.append(f"PEX_BATCH_MAX_IN_FLIGHT={in_flight}")
        recorded = "pex_merge_shards.py" if real_fixup else "fixup_batch_report.py|pex_merge_shards.py"
        lines += [
            "python3() {",
            '  case "${1##*/}" in',
            f'    {recorded}) command python3 "${{STAGE_RECORDER}}" "$@" ;;',
            '    *) command python3 "$@" ;;',
            "  esac",
            "}",
            f'source "{HARNESS}/pex_runner.sh" "$@"',
            'case "${MODE}" in',
            "  --sanity) exit 0 ;;",  # the gate; pex_sanity_local needs a simulator
            "  --batch) pex_batch_dispatch --supply-word supply ;;",
            "esac",
        ]
        # Executable: the driver's sanity gate runs it by path, not via bash.
        runner = self.write("bench/run_klt_sim.sh", "\n".join(lines) + "\n")
        runner.chmod(0o755)
        return runner

    def run_batch(self, runner: Path, name: str, klt: str = MOCK_KLT, *,
                  work: Path | None = None,
                  extra_env: dict[str, str] | None = None) -> tuple[subprocess.CompletedProcess, Path]:
        mock = self.write("bin/klt", klt)
        mock.chmod(0o755)
        work = work if work is not None else self.tmp / name
        self.log, self.count = self.tmp / f"{name}-stages.jsonl", self.tmp / f"{name}-submissions"
        self.log.unlink(missing_ok=True)
        self.count.unlink(missing_ok=True)
        env = {
            "PATH": os.environ["PATH"], "HOME": str(self.tmp), "PDK_ROOT": str(self.tmp),
            "KLT_SIM_KLT": str(mock), "KLT_SIM_WORK": str(work),
            "KLT_SIM_BATCH_PDK_ROOT": str(self.tmp / "runner-pdk"),
            "KLT_BATCH_PROVISION_SCRIPT": shutil.which("true"),
            "STAGE_RECORDER": str(self.recorder), "STAGE_LOG": str(self.log),
            "MOCK_COUNT": str(self.count),
        }
        if extra_env:
            env.update(extra_env)
        run = subprocess.run(
            ["bash", str(runner), "--batch"], check=False, capture_output=True, text=True, env=env)
        return run, work

    def batch(self, runner: Path, name: str, klt: str = MOCK_KLT, *,
              work: Path | None = None, extra_env: dict[str, str] | None = None) -> Path:
        """RUNNER --batch in its own (or supplied) work dir: the sanity gate,
        the generator, the dispatch, the fixup and the merge all run, klt is
        the mock, and the recorder's log and the mock's submissions land
        beside the work dir."""
        run, work = self.run_batch(runner, name, klt, work=work, extra_env=extra_env)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return work

    def recorded(self, prog: str) -> list[list[str]]:
        return [a for a in map(json.loads, self.log.read_text().splitlines()) if a[0] == prog]

    def assert_filed_under(self, work: Path, vdds, *,
                           check_exact_dir: bool = True) -> list[str]:
        """Every stage filed each shard under the stem the generator wrote to
        manifest.tsv (per `label-<supply vid>` with VDDS, bare `label`
        without): dispatch handed the mock klt exactly those requests, fixup
        was handed each report with the manifest's fallback destination and the
        regenerated body as its source and wrote each -fixed report under it,
        and the merge entry point was pointed at that plan and work dir,
        hearing no --labels and (with VDDS) supplies as spelled -- and
        with no VDDS, no --supplies at all, so the template's rail is its
        axis. Returns the stems, in dispatch order."""
        labels = list(LABELS)
        if vdds is None:
            stems, expected_rows = labels, [f"{label}\t-\t{label}" for label in labels]
        else:
            stems = [f"{label}-{supply_vid(vdd)}" for label in labels for vdd in vdds]
            expected_rows = [
                f"{label}\t{float(vdd)}\t{label}-{supply_vid(vdd)}"
                for label in labels for vdd in vdds
            ]
        self.assertEqual((work / "manifest.tsv").read_text().splitlines(), expected_rows)
        if check_exact_dir:
            self.assertEqual(sorted(p.name for p in work.glob("request-*.json")),
                             sorted(f"request-{s}.json" for s in stems))
            self.assertEqual(sorted(p.name for p in work.glob("body-*.spice")),
                             sorted(f"body-{s}.spice" for s in stems))
        # A bound campaign writes no fallback deck (#980): fixup reads the
        # submitted snapshot, and the regenerated body rides only as the
        # unbound fallback's source.
        self.assertEqual(list(work.glob("body-fixed-*.spice")), [])
        submitted = [a for a in self.count.read_text().splitlines()
                     if re.fullmatch(r"request-.+\.json", a)]
        self.assertEqual(submitted, [f"request-{s}.json" for s in stems])
        fixups = self.recorded("fixup_batch_report.py")
        self.assertEqual([Path(a[1]).name for a in fixups], [f"report-{s}.json" for s in stems])
        self.assertEqual([Path(a[a.index("--body") + 1]).name for a in fixups],
                         [f"body-fixed-{s}.spice" for s in stems])
        self.assertEqual([Path(a[a.index("--body-source") + 1]).name for a in fixups],
                         [f"body-{s}.spice" for s in stems])
        self.assertEqual([Path(a[a.index("-o") + 1]).name for a in fixups],
                         [f"report-{s}-fixed.json" for s in stems])
        (merge,) = self.recorded("pex_merge_shards.py")
        self.assertEqual(merge[merge.index("--request-template") + 1],
                         str(self.tmp / "bench/testbench/bench.request.json.tmpl"))
        self.assertEqual(merge[merge.index("--work") + 1], str(work))
        self.assertEqual(merge[merge.index("--plan") + 1], str(work / "manifest.tsv"))
        self.assertEqual(merge[merge.index("-o") + 1], str(work / "report-merged.json"))
        self.assertNotIn("--labels", merge)
        if vdds is None:
            self.assertNotIn("--supplies", merge)
        else:
            after = merge.index("--supplies") + 1
            self.assertEqual(merge[after:after + len(vdds)], list(vdds))
        self.assertTrue((work / "report-merged.json").is_file())
        return stems

    def test_halfway_supply_uses_generators_stem_and_physical_supply(self) -> None:
        # Issue #924 reproduction: with VDDS=(3.005), Python writes stem 3p00
        # while bash printf wrote 3p01. Every stage must use the generator's
        # 3p00 stem while passing physical supply 3.005 to the merger, in both
        # dispatch modes, and a resume skips already-bound shards.
        vdds = ("3.005",)
        for name, in_flight, klt in (("seq-3005", None, MOCK_KLT), ("set-3005", 2, MOCK_KLT_SET)):
            with self.subTest(dispatch=name):
                runner = self.bench(vdds, in_flight=in_flight)
                work = self.batch(runner, name, klt)
                stems = self.assert_filed_under(work, vdds)
                self.assertIn("typ-3p00", stems)
                self.assertFalse(list(work.glob("*3p01*")))
                for stem in stems:
                    self.assertTrue(si.sidecar_path(work / f"report-{stem}.json").is_file(), stem)
                # Resume in the same work dir reuses every bound shard.
                self.batch(runner, f"{name}-resume", klt, work=work)
                self.assertFalse(self.count.exists())

    def test_supply_spellings_file_the_same_shards(self) -> None:
        # 3.3 and 3.30 are one supply. Both spellings run the whole --batch
        # path and leave identical shard plans, requests, bodies and reports.
        listings = []
        for name, vdds in (("short", ("2.97", "3.3", "3.63")),
                           ("padded", ("2.97", "3.30", "3.63"))):
            work = self.batch(self.bench(vdds), name)
            self.assert_filed_under(work, vdds)
            listings.append(sorted(p.name for p in work.iterdir()))
        self.assertEqual(listings[0], listings[1])
        self.assertIn("request-typ-3p30.json", listings[0])
        self.assertIn("report-typ-3p30-fixed.json", listings[0])

    def test_concurrent_set_dispatch_files_the_generated_shards(self) -> None:
        # The opt-in `klt sim --batch-set` path (PEX_BATCH_MAX_IN_FLIGHT)
        # builds the same names: ONE set, carrying exactly the generator's
        # requests, each member report harvested under its own stem.
        vdds = ("2.97", "3.3", "3.63")
        work = self.batch(self.bench(vdds, in_flight=2), "set", klt=MOCK_KLT_SET)
        stems = self.assert_filed_under(work, vdds)
        argv = self.count.read_text().splitlines()
        self.assertEqual(argv.count("--batch-set"), 1)
        self.assertEqual(batch_members(argv), [f"request-{s}.json" for s in stems])
        for stem in stems:
            self.assertTrue(si.sidecar_path(work / f"report-{stem}.json").is_file(), stem)

    def test_native_supply_sweep_keeps_the_per_process_names(self) -> None:
        # No VDDS: one shard per process under its bare label, no suffix, in
        # both dispatch modes; the merger hears the request template's own
        # supply rail, and nothing is filed under a supply.
        for name, in_flight, klt in (("sequential", None, MOCK_KLT), ("set", 2, MOCK_KLT_SET)):
            with self.subTest(dispatch=name):
                work = self.batch(self.bench(None, in_flight), name, klt)
                self.assert_filed_under(work, None)

    def test_messages_name_each_request_by_process_and_physical_supply(self) -> None:
        # Issue #951: the sequential path appended its own description of the
        # request ("(3 points, one fleet job)") to the name, which no request
        # is bound to match. Both dispatch modes say the manifest row's
        # process, plus its physical supply for a per-supply request, and
        # nothing else: when dispatching, when a resume skips the shard, and
        # when a submission goes wrong.
        for layout, vdds in (("native", None), ("supply", ("2.97",))):
            names = display_names(vdds)
            for mode, in_flight, klt in (("seq", None, MOCK_KLT), ("set", 2, MOCK_KLT_SET)):
                with self.subTest(layout=layout, dispatch=mode):
                    runner = self.bench(vdds, in_flight=in_flight)
                    run, work = self.run_batch(runner, f"{mode}-{layout}", klt)
                    self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                    out = run.stdout.splitlines()
                    if in_flight is None:
                        self.assertEqual(
                            [ln for ln in out if ln.startswith("run_klt_sim.sh: dispatching")],
                            [f"run_klt_sim.sh: dispatching {name}" for name in names])
                    else:
                        self.assertEqual([ln for ln in out if ln.startswith("  - ")],
                                         [f"  - {name}" for name in names])
                    resumed, _ = self.run_batch(runner, f"{mode}-{layout}-resume", klt, work=work)
                    self.assertEqual(resumed.returncode, 0, resumed.stdout + resumed.stderr)
                    self.assertEqual(
                        [ln for ln in resumed.stdout.splitlines() if ln.endswith(", skipping")],
                        [f"run_klt_sim.sh: {name} already complete (identity verified), skipping"
                         for name in names])
            # A sequential submission that exits non-zero after writing its
            # report, and a set member that wrote none.
            with self.subTest(layout=layout, error="graded non-pass"):
                run, _ = self.run_batch(self.bench(vdds), f"nonpass-{layout}", MOCK_KLT + "exit 1\n")
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertEqual(
                    [ln for ln in run.stdout.splitlines() if "graded non-pass" in ln],
                    [f"run_klt_sim.sh: {name} graded non-pass -- recorded, continuing"
                     for name in names])
            with self.subTest(layout=layout, error="no member report"):
                stem = "request-wcs" if vdds is None else f"request-wcs-{supply_vid(vdds[0])}"
                run, _ = self.run_batch(self.bench(vdds, in_flight=2), f"skipped-{layout}",
                                        MOCK_KLT_SET, extra_env={"MOCK_SKIP": stem})
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(
                    [ln.split(": the set returned no report")[0]
                     for ln in run.stderr.splitlines() if "the set returned no report" in ln],
                    [f"run_klt_sim.sh: {names[LABELS.index('wcs')]}"])

    def test_boxtc_grid_is_named_without_a_fixed_count(self) -> None:
        # Issue #951 reproduction: the committed box-TC request -- eight
        # temperatures, `remote.hosts: 2` -- over the Vref body it shares and
        # the supplies its runner declares. The sequential log said "typ/2.97V
        # (3 points, one fleet job)" for a request of eight points in two
        # fleet jobs; it names the request and leaves the size to the request.
        exp = SIM_DIR / "closed-loop-vref-pvt-pex-boxtc"
        declared = re.search(r"^VDDS=\((.+)\)$", (exp / "run_klt_sim.sh").read_text(), re.M)
        self.assertIsNotNone(declared)
        vdds = tuple(declared.group(1).split())
        runner = self.bench(vdds, templates=(
            exp / "testbench" / "closed_loop_vref_pvt_pex_boxtc.request.json.tmpl",
            SIM_DIR / "closed-loop-vref-pvt-pex" / "testbench"
            / "closed_loop_vref_pvt_pex.body.spice.tmpl",
        ))
        run, work = self.run_batch(runner, "boxtc")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        announced = [ln for ln in run.stdout.splitlines()
                     if ln.startswith("run_klt_sim.sh: dispatching")]
        self.assertEqual(announced[0], "run_klt_sim.sh: dispatching typ/2.97V")
        self.assertEqual(announced,
                         [f"run_klt_sim.sh: dispatching {name}" for name in display_names(vdds)])
        # The grid the log no longer describes is unchanged: 15 requests of
        # eight temperatures, each split across two hosts -- 120 points.
        requests = [json.loads(p.read_text()) for p in sorted(work.glob("request-*.json"))]
        self.assertEqual(len(requests), 15)
        self.assertEqual({r["remote"]["hosts"] for r in requests}, {2})
        self.assertEqual({len(r["corners"]["temperature_c"]) for r in requests}, {8})
        self.assertEqual(
            sum(len(r["corners"]["process"]) * len(r["corners"]["temperature_c"])
                for r in requests),
            120)

    def test_reused_work_dir_ignores_stale_shard_files(self) -> None:
        # Re-running with a different supply grid in a reused work dir leaves
        # earlier request/body/report files on disk, but dispatch, fixup, and
        # merge read only the current invocation's generated rows.
        work = self.batch(self.bench(("2.97", "3.30", "3.63")), "reused-first")
        self.assertTrue((work / "request-typ-2p97.json").is_file())
        self.assertTrue((work / "report-typ-2p97-fixed.json").is_file())

        self.batch(self.bench(("3.005",)), "reused-second", work=work)
        self.assert_filed_under(work, ("3.005",), check_exact_dir=False)
        # Stale files remain on disk, proving exclusion came from manifest.tsv.
        self.assertTrue((work / "request-typ-2p97.json").is_file())
        self.assertTrue((work / "report-typ-2p97-fixed.json").is_file())

    def test_missing_planned_report_fails_against_declared_grid(self) -> None:
        # A planned shard omitted by --batch-set never produces a merged
        # report: fixup fails on the missing planned report, and even if the
        # merge stage is invoked directly with that row dropped from the plan,
        # the independent grid axes reject the incomplete merge.
        vdds = ("3.005",)
        runner = self.bench(vdds, in_flight=2)
        run, work = self.run_batch(
            runner, "missing-3005", MOCK_KLT_SET,
            extra_env={"MOCK_SKIP": "request-wcs-3p00"},
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse((work / "report-merged.json").exists())

        # Populate valid per-temperature shard reports for the remaining four
        # planned rows and drop wcs from manifest.tsv: the real merge entry
        # point, given the driver's inputs, must still fail against the
        # independently declared process/supply grid.
        plan_rows = [
            ln for ln in (work / "manifest.tsv").read_text().splitlines()
            if not ln.startswith("wcs\t")
        ]
        (work / "manifest.tsv").write_text("\n".join(plan_rows) + "\n")
        for ln in plan_rows:
            label, vdd, stem = ln.split("\t")
            corners = [
                {"corner_id": f"{HBT[label]}/novdd/{t:g}C", "process": HBT[label],
                 "temperature_c": t, "status": "pass",
                 "measurements": [{"name": "vref_v", "value": float(vdd)}]}
                for t in (-40, 27, 125)
            ]
            (work / f"report-{stem}-fixed.json").write_text(json.dumps(report_of(corners)))
        out = work / "report-merged.json"
        r = subprocess.run(
            [sys.executable, str(HARNESS / "pex_merge_shards.py"),
             "--request-template", str(self.tmp / "bench/testbench/bench.request.json.tmpl"),
             "--work", str(work), "--plan", str(work / "manifest.tsv"), "-o", str(out),
             "--supplies", *vdds],
            check=False, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("missing", r.stderr)
        self.assertIn("wcs_", r.stderr)
        self.assertFalse(out.exists())

    def test_shell_stages_read_the_generated_shard_plan_without_rebuilding_names(self) -> None:
        # pex_supply_vid and the duplicate shell shard-enumeration loops are
        # removed; dispatch, fixup, and merge read the generator's plan, and
        # the merge entry point takes the plan's stems and hints rather than
        # deriving them from labels x supplies (#981).
        merge_entry = (HARNESS / "pex_merge_shards.py").read_text()
        driver = (HARNESS / "pex_runner.sh").read_text()
        self.assertNotIn("pex_supply_vid", driver)
        self.assertNotIn("tr '.' 'p'", driver)
        self.assertNotIn("printf '%.2f'", driver)
        self.assertNotIn('for label in "${CORNER_LABELS[@]}"', driver)
        self.assertNotIn('for vdd in "${VDDS[@]}"', driver)
        self.assertNotIn('for v in "${VDDS[@]-}"', driver)
        self.assertIn("manifest.tsv", driver)
        self.assertIn('"--plan"', merge_entry)
        # The merger reads the corner map for grid validation only; stems
        # stay the plan's.
        for rebuilt in ("pex_supply_vid", ".2f"):
            self.assertNotIn(rebuilt, merge_entry)

    def write_staged_deck(self, work: Path) -> None:
        """The deck the mock's report names (relative to WORK): the runner's
        staged include, and a `.lib` card on the runner's baked PDK root."""
        (work / "deck.cir").write_text(
            '.include "/var/tmp/eda-job-1/inputs/netlist.cir"\n'
            f'.lib {self.tmp}/runner-pdk/x.lib typ\n', encoding="utf-8")

    def test_bound_shards_read_the_submitted_closure_and_write_no_fallback(self) -> None:
        # Issue #980, through fixup_batch_report.py itself: a fresh campaign
        # and its resume repoint every deck at the shard's own submitted
        # closure, and no stage writes the fallback body.
        vdds = ("2.97",)
        runner = self.bench(vdds, real_fixup=True)
        work = self.tmp / "bound"
        work.mkdir()
        stems = [f"{label}-{supply_vid(vdds[0])}" for label in LABELS]
        self.write_staged_deck(work)
        run, work = self.run_batch(runner, "bound", work=work)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.batch(runner, "bound-resume", work=work)
        self.assertFalse(self.count.exists())  # the resume submitted nothing
        self.assertEqual(list(work.glob("body-fixed-*.spice")), [])
        for stem in stems:
            fixed = json.loads((work / f"report-{stem}-fixed.json").read_text())
            deck = work / fixed["corners"][0]["artifacts"]["deck"]
            text = deck.read_text()
            body = Path(text.split('"')[1])
            self.assertEqual(body, work / f"decks-fixed-{stem}/submitted-body/body-{stem}.spice")
            self.assertEqual(body.read_bytes(),
                             (si.snapshot_dir(work / f"report-{stem}.json") / "closure"
                              / f"body-{stem}.spice").read_bytes())
            self.assertIn(f".lib {self.tmp}/x.lib typ\n", text)  # the deck's runner root, repointed

    def test_legacy_opt_in_makes_fixup_write_the_fallback_from_the_regenerated_body(self) -> None:
        # The other branch of #980: with KLT_SIM_ALLOW_UNBOUND_REPORTS=1 and a
        # report carrying no identity, each shard is reused UNBOUND and fixup
        # itself writes body-fixed-<stem>.spice from the regenerated
        # body-<stem>.spice -- the runner writes nothing ahead of it -- and
        # repoints the deck at that copy.
        vdds = ("2.97",)
        runner = self.bench(vdds, real_fixup=True)
        work = self.tmp / "legacy"
        work.mkdir()
        stems = [f"{label}-{supply_vid(vdds[0])}" for label in LABELS]
        self.write_staged_deck(work)
        legacy = report_of([{"corner_id": "typ/27C", "status": "pass", "artifacts": {"deck": "deck.cir"}}])
        for stem in stems:
            self.write(f"legacy/report-{stem}.json", json.dumps(legacy))
        run, work = self.run_batch(runner, "legacy", work=work, extra_env={si.ENV_ALLOW_LEGACY: "1"})
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertFalse(self.count.exists())  # every shard reused; nothing submitted
        self.assertEqual(run.stderr.count("is unbound; using --body"), len(stems))
        for stem in stems:
            fallback = work / f"body-fixed-{stem}.spice"
            self.assertEqual(fallback.read_text(), (work / f"body-{stem}.spice").read_text().replace(
                f'"{self.tmp}/runner-pdk/', f'"{self.tmp}/'))
            fixed = json.loads((work / f"report-{stem}-fixed.json").read_text())
            deck = work / fixed["corners"][0]["artifacts"]["deck"]
            self.assertEqual(Path(deck.read_text().split('"')[1]), fallback)
            self.assertFalse((work / f"decks-fixed-{stem}/submitted-body").exists())


# --------------------------------------------------------------------------
# The trim runners' fixup loop, end to end (#980). sim/trim-coverage and
# sim/closed-loop-vref-boxtc-trim write their own manifest rows and their own
# fixup loops over pex_runner.sh; neither loop has a bench stand-in, so the
# real runners go through a real --batch with a mock klt, the real fixup, and
# the stages after it (merge, enrich, the sanity gate) stubbed.
# --------------------------------------------------------------------------

MOCK_KLT_DECK = """#!/usr/bin/env bash
# mock `klt`: counts submissions and writes each request a passing report
# whose deck includes the runner's staged netlist and names the runner's baked
# PDK root; runs no simulator. One request (-o DIR, the report on stdout) or
# a --batch-set (-o DIR, one member report under DIR/<stem>/).
if [[ "$1" == "--version" ]]; then echo "mock-klt 1.0"; exit 0; fi
args=("$@"); outdir=""; requests=(); collecting=0
for ((i = 0; i < ${#args[@]}; i++)); do
  case "${args[$i]}" in
    --batch-set) collecting=1 ;;
    -o) outdir="${args[$((i + 1))]}"; collecting=0 ;;
    --*) collecting=0 ;;
    *) [[ ${collecting} -eq 1 ]] && requests+=("${args[$i]}") ;;
  esac
done
printf '%s\\n' "${args[@]}" >> "${MOCK_COUNT}"
report() {  # DECK_DIR: the report of a deck at DECK_DIR/deck.cir, on stdout
  mkdir -p "$1"
  printf '.include "/var/tmp/eda-job-1/inputs/netlist.cir"\\n.lib %s/fixture.lib typ\\n' \\
    "${KLT_SIM_BATCH_PDK_ROOT}" > "$1/deck.cir"
  printf '{"status": "pass", "corners": [{"corner_id": "typ/27C", "artifacts": {"deck": "%s/deck.cir"}}]}\\n' "$1"
}
if [[ ${#requests[@]} -eq 0 ]]; then
  report "${outdir}"
else
  for req in "${requests[@]}"; do
    stem="$(basename "${req}" .json)"
    mkdir -p "${outdir}/${stem}"
    report "${outdir}/${stem}" > "${outdir}/${stem}/report.json"
  done
  echo '{"schema_version": 1, "status": "pass", "requests": []}'
fi
"""

#: The stages around the fixup loop that need a simulator, a PDK or a full
#: grid: the local sanity gate's bundle and anchor check, and the merge /
#: enrich / validate passes that read the merged grid. Everything else --
#: prepare, the submission identity, fixup_batch_report.py -- is the real one.
TRIM_RUNNER_PROBE = """\
python3() {
  case "${1##*/}:${2:-}" in
    klt_corner_bundle.py:*|sanity_anchors.py:*|*_klt.py:merge|*_klt.py:enrich|*_klt.py:validate) return 0 ;;
    *) command python3 "$@" ;;
  esac
}
"""


class TrimRunnerFixupTests(TempDirCase):
    """Issue #980 through the two trim runners' own fixup loops: a bound
    campaign reads each shard's submitted closure and writes no fallback; the
    legacy opt-in makes fixup write the fallback from the regenerated body the
    runner hands it as --body-source."""

    RUNNERS = ("trim-coverage", "closed-loop-vref-boxtc-trim", "closed-loop-offset")
    #: A legacy work dir's per-shard deck: the runner's staged include, and a
    #: `.lib` card on the runner's baked PDK root.
    LEGACY_DECK = ('.include "/var/tmp/eda-job-1/inputs/netlist.cir"\n'
                   ".lib {runner}/fixture.lib typ\n")

    def setUp(self) -> None:
        super().setUp()
        self.klt = self.write("bin/klt", MOCK_KLT_DECK)
        self.klt.chmod(0o755)
        self.count = self.tmp / "submissions"
        probe = self.write("probe.sh", TRIM_RUNNER_PROBE)
        # A space in the local PDK path: model operands must survive it.
        self.local = self.tmp / "PDK releases"
        for model in ("osdi/psp103.osdi", "osdi/psp103_nqs.osdi", "osdi/r3_cmc.osdi",
                      "osdi/mosvar.osdi", "models/cornerMOShv.lib", "models/cornerRES.lib"):
            self.write(f"{self.local.name}/ihp-sg13g2/libs.tech/ngspice/{model}", "")
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(self.tmp), "BASH_ENV": str(probe),
            "PDK_ROOT": str(self.local), "KLT_SIM_KLT": str(self.klt),
            "KLT_SIM_BATCH_PDK_ROOT": str(self.tmp / "runner-pdk"),
            "KLT_SIM_BATCH_OSDI_ROOT": str(self.tmp / "runner-osdi"),
            "KLT_BATCH_PROVISION_SCRIPT": shutil.which("true"),
            "MOCK_COUNT": str(self.count),
        }

    def batch(self, exp: str, work: Path, **env: str) -> subprocess.CompletedProcess:
        self.count.unlink(missing_ok=True)
        return subprocess.run(
            ["bash", str(SIM_DIR / exp / "run_klt_sim.sh"), "--batch"], check=False, cwd=SIM_DIR.parent,
            capture_output=True, text=True,
            env={**self.env, "KLT_SIM_WORK": str(work), **env})

    def grid_submissions(self) -> list[str]:
        """The grid requests the mock klt was handed; the sanity point's
        request.json / sanity-request-*.json is not a grid shard."""
        if not self.count.exists():
            return []
        return [a for a in self.count.read_text().splitlines()
                if re.fullmatch(r"request-.+\.json", a)]

    def planned(self, exp: str) -> list[tuple[str, str, str]]:
        """(request, report, artifacts dir) of every shard the runner plans."""
        if exp == "trim-coverage":
            return [(f"request-{sid}.json", f"report-{sid}.json", f"artifacts-{sid}")
                    for sid in (tc.shard_id(label, vdd, temp)
                                for label, vdd, temp, _ in tc.shard_plan())]
        if exp == "closed-loop-offset":
            return [(f"request-{sid}.json", f"report-{sid}.json", f"artifacts-{sid}")
                    for sid in (ok.shard_id(label, vdd, temp) for label, temp, vdd in ok.POINTS)]
        return [(s.request, s.report, s.artifacts) for s in bt.shard_plan()]

    def shards(self, exp: str, work: Path) -> list[tuple[Path, ...]]:
        """Per manifest row, as filed in WORK: (request, report, the regenerated
        body, the fallback destination, the fixed report, the fixed decks dir)."""
        if exp != "closed-loop-vref-boxtc-trim":  # the two share these columns
            out = []
            for row in (work / "manifest.tsv").read_text().splitlines():
                sid, req, rep, fallback, fixed, decks = (row.split("\t")[i] for i in (0, 4, 5, 7, 8, 9))
                out.append(tuple(work / name for name in (
                    req, rep, f"body-{sid}.spice", fallback, fixed, decks)))
            return out
        return [tuple(work / name for name in (s.request, s.report, s.body, s.fixed_body,
                                                s.fixed_report, s.decks))
                for s in bt.read_manifest(work / "manifest.tsv")]

    def assert_local_models(self, body: str, deck: Path) -> None:
        """Every `pre_osdi` card names a model that exists on the submitter, and
        reaches DECK's snapshot as a `${PDK_ROOT}` reference -- both read with
        the evidence reader's own operand grammar."""
        def operands(lines: list[str]) -> list[str]:
            return [m[m.lastindex] for m in map(kse._PRE_OSDI_RE.match, lines) if m]

        models = operands(body.splitlines())
        self.assertTrue(models)
        for model in models:
            self.assertTrue(Path(model).is_file(), model)
        self.assertEqual(operands(kse.inline_deck(deck, str(self.local))),
                         [f"${{PDK_ROOT}}/{Path(m).relative_to(self.local)}" for m in models])

    def deck_of(self, fixed: Path) -> Path:
        return fixed.parent / json.loads(fixed.read_text())["corners"][0]["artifacts"]["deck"]

    def test_bound_campaign_reads_the_submitted_closure_and_writes_no_fallback(self) -> None:
        for exp in self.RUNNERS:
            with self.subTest(runner=exp):
                work = self.tmp / f"{exp}-bound"
                run = self.batch(exp, work)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                shards = self.shards(exp, work)
                self.assertEqual([request.name for request, *_ in shards],
                                 [request for request, *_ in self.planned(exp)])
                self.assertEqual(self.grid_submissions(), [r.name for r, *_ in shards])
                self.assertEqual(list(work.glob("body-fixed-*.spice")), [])
                self.assertNotIn("unbound", run.stderr)
                for _request, report, source, _fallback, fixed, decks in shards:
                    self.assertTrue(si.sidecar_path(report).is_file(), report.name)
                    text = self.deck_of(fixed).read_text()
                    body = Path(text.split('"')[1])
                    self.assertEqual(body, decks / "submitted-body" / source.name)
                    want = (si.snapshot_dir(report) / "closure" / source.name).read_text()
                    self.assertEqual(body.read_text(), fbr.repoint_body(
                        want, str(self.tmp / "runner-pdk"), str(self.local),
                        str(self.tmp / "runner-osdi")))
                    self.assert_local_models(body.read_text(), self.deck_of(fixed))
                    # the deck's own unquoted runner root is repointed too
                    self.assertIn(f".lib {self.local}/fixture.lib typ\n", text)
                    self.assertNotIn(str(self.tmp / "runner-pdk"), text)

    def test_legacy_opt_in_makes_fixup_write_the_fallback_from_the_regenerated_body(self) -> None:
        for exp in self.RUNNERS:
            with self.subTest(runner=exp):
                work = self.tmp / f"{exp}-legacy"
                planned = self.planned(exp)
                deck = self.LEGACY_DECK.format(runner=self.tmp / "runner-pdk")
                for _request, report, artifacts in planned:  # a legacy work dir: passing reports, no identity
                    self.write(f"{exp}-legacy/{artifacts}/deck.cir", deck)
                    self.write(f"{exp}-legacy/{report}", json.dumps(report_of([{
                        "corner_id": "typ/27C", "status": "pass",
                        "artifacts": {"deck": f"{artifacts}/deck.cir"}}])))
                run = self.batch(exp, work, **{si.ENV_ALLOW_LEGACY: "1"})
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertEqual(self.grid_submissions(), [])  # every shard reused UNBOUND
                shards = self.shards(exp, work)
                self.assertEqual(run.stderr.count("is unbound; using --body"), len(shards))
                for _request, report, source, fallback, fixed, decks in shards:
                    self.assertFalse(si.sidecar_path(report).exists())
                    self.assertEqual(fallback.name, f"body-fixed-{source.name[len('body-'):]}")
                    self.assertEqual(fallback.read_text(), fbr.repoint_body(
                        source.read_text(), str(self.tmp / "runner-pdk"), str(self.local),
                        str(self.tmp / "runner-osdi")))
                    self.assert_local_models(fallback.read_text(), self.deck_of(fixed))
                    self.assertEqual(Path(self.deck_of(fixed).read_text().split('"')[1]), fallback)
                    self.assertFalse((decks / "submitted-body").exists())


# --------------------------------------------------------------------------
# Single-point runner's corner->section map (#814). run_one_point.sh carries
# the last shell copy of the SG13G2 table that sim/lib/pvt_preflight.sh does
# not own (the runner deliberately does not source that file), so its three
# `declare -A` arrays are read back as data by the shared drift checker.
# --------------------------------------------------------------------------

SINGLE_POINT_RUNNER = SIM_DIR / "closed-loop-vref-boxtc-pretrim-aidsfree" / "run_one_point.sh"


class SinglePointRunnerCornerMapTests(TempDirCase):
    def test_runner_corner_sections_match_the_shared_mapping(self) -> None:
        self.assertEqual(
            bundle.sections_from_preflight(str(SINGLE_POINT_RUNNER)), bundle.CORNER_SECTIONS
        )

    def test_drifted_runner_copy_is_rejected_at_the_drifted_corner(self) -> None:
        expected = bundle.CORNER_SECTIONS
        text = SINGLE_POINT_RUNNER.read_text()
        for drift, old, new in (
            ("selects a different MOS section", "[sf]=mos_sf", "[sf]=mos_fs"),
            ("loses its HBT section", "[sf]=hbt_typ ", ""),
        ):
            with self.subTest(drift):
                self.assertIn(old, text)
                copy = self.write("run_one_point.sh", text.replace(old, new, 1))
                table = bundle.sections_from_preflight(str(copy))
                self.assertNotEqual(table, expected)
                self.assertEqual(
                    {c for c in table.keys() | expected.keys() if table.get(c) != expected.get(c)},
                    {"sf"},
                )


# --------------------------------------------------------------------------
# submission_identity.sh si_set_* -- concurrent `klt sim --batch-set` dispatch
# --------------------------------------------------------------------------

#: mock `klt --batch-set`: records the invocation, writes one per-member
#: report where the real client writes it (<outdir>/<request stem>/report.json)
#: and prints the aggregate envelope. Runs no simulator and touches no fleet.
#: MOCK_SKIP (a request stem) omits that member's report, standing in for a
#: member the set could not run.
MOCK_KLT_SET = """#!/usr/bin/env bash
if [[ "$1" == "--version" ]]; then echo "mock-klt 1.0"; exit 0; fi
args=("$@"); outdir=""; requests=(); collecting=0
for ((i = 0; i < ${#args[@]}; i++)); do
  case "${args[$i]}" in
    --batch-set) collecting=1 ;;
    -o) outdir="${args[$((i + 1))]}"; collecting=0 ;;
    --*) collecting=0 ;;
    *) [[ ${collecting} -eq 1 ]] && requests+=("${args[$i]}") ;;
  esac
done
printf '%s\n' "${args[@]}" >> "${MOCK_COUNT}"
for req in "${requests[@]}"; do
  stem="$(basename "${req}" .json)"
  [[ "${stem}" == "${MOCK_SKIP:-}" ]] && continue
  mkdir -p "${outdir}/${stem}"
  printf '{"status": "pass", "corners": [{"corner_id": "%s", "artifacts": {"deck": "%s/%s/deck.cir"}}]}\n' \
    "${stem}" "${outdir}" "${stem}" > "${outdir}/${stem}/report.json"
done
echo '{"schema_version": 1, "status": "pass", "requests": []}'
"""

SHARDS = ("typ", "bcs")


class SetDispatchTests(TempDirCase):
    """si_set_add / si_set_dispatch: the 15 independent requests of a PVT
    campaign go to ONE `klt sim --batch-set` (issue #402) instead of one
    blocking `klt sim` each, without loosening the #332 identity contract.
    """

    def setUp(self) -> None:
        super().setUp()
        self.klt = self.write("bin/klt", MOCK_KLT_SET)
        self.klt.chmod(0o755)
        self.count = self.tmp / "count.txt"
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.tmpl = self.write("tmpl/body.tmpl", "* template v1\n")
        self.make_inputs()

    def make_inputs(self, body_extra: str = "") -> None:
        for label in SHARDS:
            body = self.work / f"body-{label}.spice"
            body.write_text(self.tmpl.read_text() + body_extra, encoding="utf-8")
            (self.work / f"request-{label}.json").write_text(
                json.dumps({"netlist": str(body), "corners": {"temperature_c": [27]}}),
                encoding="utf-8",
            )

    def dispatch(self, in_flight: int = 2, **env) -> subprocess.CompletedProcess:
        adds = "; ".join(
            f'si_set_add request-{label}.json report-{label}.json "{label}"'
            for label in SHARDS
        )
        script = (
            f'set -euo pipefail; WORK="{self.work}"; HARNESS_DIR="{HARNESS}"; '
            f'KLT_BIN="{self.klt}"; '
            f'IDENT_ARGS=(--declare "klt_version=mock" --extra "{self.tmpl}"); '
            f'source "{HARNESS}/submission_identity.sh"; '
            f'si_set_reset; {adds}; si_set_dispatch batch-set {in_flight}'
        )
        e = {**os.environ, "MOCK_COUNT": str(self.count)}
        e.pop(si.ENV_ALLOW_LEGACY, None)
        e.pop(si.ENV_REDISPATCH, None)
        e.update(env)
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=e)

    def invocations(self) -> list[list[str]]:
        if not self.count.exists():
            return []
        text = self.count.read_text()
        return [block.splitlines() for block in text.split("--batch-set\n")[1:]]

    def test_one_invocation_carries_every_shard(self) -> None:
        r = self.dispatch()
        self.assertEqual(r.returncode, 0, r.stderr)
        # The whole campaign is ONE client run, not one per shard.
        self.assertEqual(len(self.invocations()), 1, self.count.read_text())
        argv = self.count.read_text().split()
        for label in SHARDS:
            self.assertIn(f"request-{label}.json", argv)
        self.assertIn("--max-in-flight", argv)
        self.assertIn("--wait-for-capacity", argv)

    def test_member_reports_are_harvested_and_bound(self) -> None:
        r = self.dispatch()
        self.assertEqual(r.returncode, 0, r.stderr)
        for label in SHARDS:
            report = self.work / f"report-{label}.json"
            # Copied to the per-shard path the fixup/merge steps read...
            self.assertTrue(report.is_file(), f"{label} report not harvested")
            self.assertEqual(
                json.loads(report.read_text())["corners"][0]["corner_id"], f"request-{label}"
            )
            # ...and bound to the inputs it was submitted with (#332).
            self.assertTrue(si.sidecar_path(report).is_file(), f"{label} left unbound")

    def test_capacity_wait_is_always_passed(self) -> None:
        # The fleet is vCPU-budgeted: a submit that does not wait out
        # `batch_no_capacity` fails the campaign instead of queueing.
        self.dispatch()
        argv = self.count.read_text().split()
        self.assertEqual(argv[argv.index("--wait-for-capacity") + 1], "600")
        # A completed shard is not re-submitted, so clear the results first.
        self.count.unlink()
        for label in SHARDS:
            report = self.work / f"report-{label}.json"
            report.unlink()
            si.sidecar_path(report).unlink()
        self.dispatch(**{"KLT_SIM_CAPACITY_WAIT_S": "900"})
        argv = self.count.read_text().split()
        self.assertEqual(argv[argv.index("--wait-for-capacity") + 1], "900")

    def test_member_shard_concurrency_is_bounded_when_asked(self) -> None:
        # The fleet's shared vCPU budget, not the client, is what a campaign
        # actually runs out of: MAX_IN_FLIGHT x `remote.hosts` jobs are wanted
        # at once and the overflow is refused, so both bounds must be settable.
        self.dispatch()
        self.assertNotIn("--max-concurrent-jobs", self.count.read_text().split())
        self.count.unlink()
        for label in SHARDS:
            report = self.work / f"report-{label}.json"
            report.unlink()
            si.sidecar_path(report).unlink()
        self.dispatch(**{"KLT_SIM_MAX_CONCURRENT_JOBS": "3"})
        argv = self.count.read_text().split()
        self.assertEqual(argv[argv.index("--max-concurrent-jobs") + 1], "3")

    def test_unchanged_rerun_submits_nothing(self) -> None:
        self.assertEqual(self.dispatch().returncode, 0)
        self.count.unlink()
        self.make_inputs()  # regeneration is byte-identical
        r = self.dispatch()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.invocations(), [])  # nothing re-submitted
        self.assertIn("nothing to submit", r.stdout)

    def test_changed_inputs_refuse_rather_than_reuse(self) -> None:
        self.assertEqual(self.dispatch().returncode, 0)
        self.make_inputs(body_extra=".param x=1\n")
        r = self.dispatch()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("different inputs", r.stderr)

    def test_missing_member_report_is_reported_and_left_unbound(self) -> None:
        # A member the set could not run must not be silently bound to a
        # stale/absent report -- the merge is what refuses a partial grid,
        # and a resume has to re-dispatch exactly this shard.
        r = self.dispatch(**{"MOCK_SKIP": "request-typ"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("the set returned no report", r.stderr)
        self.assertFalse((self.work / "report-typ.json").exists())
        self.assertFalse(si.sidecar_path(self.work / "report-typ.json").is_file())
        # ...while its siblings still land.
        self.assertTrue(si.sidecar_path(self.work / "report-bcs.json").is_file())

    def test_a_previous_runs_member_report_is_never_harvested_again(self) -> None:
        # The same regression, into a work dir that has ALREADY been used --
        # the resumable case this harness exists for. `--batch-set` writes its
        # member reports into <outdir>/<stem>/ and does not clear them, so a
        # member it cannot run this time leaves the previous run's file
        # sitting there. Harvesting it would `commit` old measurements under
        # the identity si_set_add just `begin`-ed for the CURRENT inputs: a
        # verified binding of a stale report to a new DUT (#332).
        self.assertEqual(self.dispatch().returncode, 0)
        member = self.work / "batch-set" / "request-typ" / "report.json"
        self.assertTrue(member.is_file(), "first run left no member report to go stale")
        first = (self.work / "report-typ.json").read_text()

        self.make_inputs(body_extra=".param x=1\n")  # the DUT body changes
        r = self.dispatch(**{si.ENV_REDISPATCH: "1", "MOCK_SKIP": "request-typ"})

        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("the set returned no report", r.stderr)
        # Cleared before the submit, so "no report" is not satisfied by last
        # time's file...
        self.assertFalse(member.is_file(), "stale member report survived the submit")
        # ...the shard is left unbound (`begin` dropped the old sidecar and
        # nothing re-published it), so a resume re-dispatches exactly it...
        self.assertFalse(
            si.sidecar_path(self.work / "report-typ.json").is_file(),
            "stale report was bound to the new inputs",
        )
        self.assertEqual((self.work / "report-typ.json").read_text(), first)
        # ...while the sibling that DID run is harvested and bound as usual.
        bcs = self.work / "report-bcs.json"
        self.assertTrue(si.sidecar_path(bcs).is_file())
        self.assertEqual(
            si.check(
                self.work / "request-bcs.json", bcs, [self.tmpl], {"klt_version": "mock"}
            )[0],
            si.EXIT_REUSE,
        )


class SetDispatchWiringTests(unittest.TestCase):
    """The shared driver offers the concurrent path, and the 120-point
    box-TC campaign (#402, the DUT whose sequential run was 7+ h) opts in.
    """

    def test_driver_dispatches_a_set_when_opted_in(self) -> None:
        driver = (SIM_DIR / "harness" / "pex_runner.sh").read_text()
        self.assertIn("PEX_BATCH_MAX_IN_FLIGHT", driver)
        self.assertIn("si_set_dispatch", driver)
        self.assertIn("si_shard", driver)  # the default path is still there

    def test_boxtc_runner_opts_in(self) -> None:
        runner = (SIM_DIR / "closed-loop-vref-pvt-boxtc" / "run_klt_sim.sh").read_text()
        self.assertIn("PEX_BATCH_MAX_IN_FLIGHT", runner)

    def test_boxtc_runner_defaults_to_the_measured_concurrency(self) -> None:
        # The out-of-the-box invocation must be the configuration that was
        # measured to complete, not one measured to lose shards: the fleet is
        # shared and vCPU-budgeted, and 3 requests x 8 shard jobs overran it
        # (384 vCPU vs BATCH_MAX_VCPU=224, ~half the campaign's shards lost).
        # 2 x 3 lost none. Both stay overridable from the environment.
        runner = (SIM_DIR / "closed-loop-vref-pvt-boxtc" / "run_klt_sim.sh").read_text()
        self.assertIn('PEX_BATCH_MAX_IN_FLIGHT="${PEX_BATCH_MAX_IN_FLIGHT:-2}"', runner)
        self.assertIn(
            'KLT_SIM_MAX_CONCURRENT_JOBS="${KLT_SIM_MAX_CONCURRENT_JOBS:-3}"', runner
        )

    def test_every_batch_submit_waits_out_a_capacity_refusal(self) -> None:
        helper = (SIM_DIR / "harness" / "submission_identity.sh").read_text()
        for fn in ("si_shard", "si_set_dispatch"):
            body = helper.split(f"{fn}() {{", 1)[1]
            self.assertIn("--wait-for-capacity", body.split("\n}\n", 1)[0], fn)

    def test_pex_boxtc_runner_overrides_the_body_template_before_sourcing_the_driver(self) -> None:
        assignment = (
            'BODY_TEMPLATE="${_here}/../closed-loop-vref-pvt-pex/testbench/'
            'closed_loop_vref_pvt_pex.body.spice.tmpl"'
        )
        runner = (SIM_DIR / "closed-loop-vref-pvt-pex-boxtc" / "run_klt_sim.sh").read_text()
        self.assertIn(assignment, runner)
        source_line = 'source "${_here}/../harness/pex_runner.sh"'
        self.assertIn(source_line, runner)
        # The ordering is the contract: the override only reaches the
        # submission identity when it precedes the source line.
        self.assertLess(runner.index(assignment), runner.index(source_line))

    def test_pex_driver_resolves_the_body_template_only_at_the_default(self) -> None:
        driver = (SIM_DIR / "harness" / "pex_runner.sh").read_text()
        occurrences = [
            line
            for line in driver.splitlines()
            if "${STEM}.body.spice.tmpl" in line and not line.lstrip().startswith("#")
        ]
        self.assertEqual(
            occurrences,
            [
                'BODY_TEMPLATE="${BODY_TEMPLATE:-${EXP_DIR}/testbench/${STEM}.body.spice.tmpl}"',
                # pex_schematic_dut_setup's default render source (#650): the
                # committed per-stem template. An override reaches the render
                # only as the explicit --dut-template flag, never an ambient
                # DUT_TEMPLATE variable (#670), so the sed itself names no
                # template path.
                '  local default_dut="${EXP_DIR}/testbench/${STEM}.body.spice.tmpl"',
            ],
        )

    def test_shared_pex_body_template_exists_and_the_per_stem_copy_does_not(self) -> None:
        shared = (
            SIM_DIR / "closed-loop-vref-pvt-pex"
            / "testbench" / "closed_loop_vref_pvt_pex.body.spice.tmpl"
        )
        self.assertTrue(shared.is_file(), shared)
        # Stem-exact on purpose: the non-PEX closed-loop-vref-pvt-boxtc bench
        # legitimately keeps its own ..._boxtc.body.spice.tmpl on main.
        per_stem = (
            SIM_DIR / "closed-loop-vref-pvt-pex-boxtc"
            / "testbench" / "closed_loop_vref_pvt_pex_boxtc.body.spice.tmpl"
        )
        self.assertFalse(per_stem.exists(), per_stem)


CAPTURING_KLT = r"""#!/usr/bin/env bash
# stand-in `klt` for the Monte Carlo stage submit: records its argv, one
# argument per line, in ${MC_KLT_ARGV} and answers a passing --batch-set
# envelope naming every request it was handed; runs no simulator
printf '%s\n' "$@" > "${MC_KLT_ARGV}"
report='{"requests": ['
sep=""
collecting=""
for arg in "$@"; do
  if [[ -z "${collecting}" ]]; then
    [[ "${arg}" == --batch-set ]] && collecting=1
    continue
  fi
  case "${arg}" in
    -*) break ;;
    *) report="${report}${sep}{\"request\": \"${arg}\", \"exit_code\": 0}"; sep="," ;;
  esac
done
printf '%s]}\n' "${report}"
"""


def batch_members(argv: list[str]) -> list[str]:
    """The request files a recorded stand-in argv hands `--batch-set`: the
    arguments after it, up to the next option."""
    members = []
    for arg in argv[argv.index("--batch-set") + 1:]:
        if arg.startswith("-"):
            break
        members.append(arg)
    return members


def mc_submit_stage(work: Path, stage: str, klt: Path, argv: Path) -> subprocess.CompletedProcess:
    """The real mc_submit_stage STAGE (sim/harness/mc_runner.sh) over WORK,
    submitting through the stand-in KLT. ARGV is removed first, so an absent
    file afterwards means the batch command never ran. mc_runner.sh is sourced
    the way its runners source it, behind the shared preamble, with the two
    source-time lookups (seed record, XMSENSE width) stubbed: no PDK, no
    committed record, no fleet."""
    argv.unlink(missing_ok=True)
    script = (
        f'set -euo pipefail; WORK="{work}"; HARNESS_DIR="{HARNESS}"; KLT_BIN="{klt}"; '
        # Bash 3.2 has no mapfile. Exercise that constraint on newer CI shells too.
        "enable -n mapfile 2>/dev/null || :; "
        f'source "{HARNESS}/klt_sim_preamble.sh"; '
        "klt_sim_newest_seed_csv() { :; }; klt_sim_read_msense_width() { :; }; "
        f'source "{HARNESS}/mc_runner.sh"; mc_submit_stage {stage}'
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("KLT_SIM_")}
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                          env={**env, "MC_KLT_ARGV": str(argv)})


class McSubmitStageTests(TempDirCase):
    """Issue #881: mc_submit_stage submits the requests the stage manifest
    lists -- read once, for the count and the members alike. It used to expand
    `request-<stage>-*.json` twice, so a reused work dir also submitted the
    request files an earlier preparation had left behind: decks outside the
    current campaign."""

    def setUp(self) -> None:
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.argv = self.tmp / "argv.txt"
        self.klt = self.write("bin/klt", CAPTURING_KLT)
        self.klt.chmod(0o755)
        self.write("t.tmpl", TRIM_TEMPLATE)
        write_seed_csv(self.tmp / "s.csv")

    def codes(self, code_stars: dict[str, int]) -> str:
        """codes.json for one draw per point, at CODE_STARS[point]."""
        path = self.tmp / "codes.json"
        path.write_text(json.dumps({f"{point}|0": {"code_star": code}
                                    for point, code in code_stars.items()}))
        return str(path)

    def prepare(self, stage: str, *, code_stars: dict[str, int] | None = None,
                n: int = 1, draws_per_request: int = 100) -> list[str]:
        """The real trim_mc_klt.py prepare CLI into the work dir: the stage
        manifest's request filenames, in manifest order."""
        extra = ["--codes", self.codes(code_stars)] if code_stars else []
        run = subprocess.run(
            [sys.executable, str(HARNESS / "trim_mc_klt.py"), "prepare", "--stage", stage,
             "--work", str(self.work), "--template", str(self.tmp / "t.tmpl"),
             "--seed-csv", str(self.tmp / "s.csv"), "--msense-w", "10u", "--dut-sha", "s",
             "--pdk", "pdk", "--local-pdk-root", "/lr", "--local-osdi-dir", "/lo",
             "--seed", "1", "--n", str(n), "--draws-per-request", str(draws_per_request),
             *extra],
            capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        manifest = json.loads((self.work / f"manifest-{stage}.json").read_text())
        return [entry["request"] for entry in manifest]

    def submit(self, stage: str) -> subprocess.CompletedProcess:
        return mc_submit_stage(self.work, stage, self.klt, self.argv)

    def submitted(self) -> list[str] | None:
        """The request files that reached the batch command; None if it never ran."""
        if not self.argv.is_file():
            return None
        return batch_members(self.argv.read_text().splitlines())

    def test_a_reused_work_dir_submits_only_the_manifest_requests(self) -> None:
        """The issue's two-pass fixture, one draw per point: all four fits
        give code* 128, then the same work dir is prepared again with the BCS
        fit failed (code* -1). Preparation skips that draw and lists three
        requests, while the earlier BCS request file and its artifact tree
        stay on disk -- and exactly the three listed files are submitted."""
        fitted = {point: 128 for point in tm.POINTS}
        self.assertEqual(len(self.prepare("verify", code_stars=fitted)), 4)
        current = self.prepare("verify", code_stars={**fitted, "bcs": -1})
        self.assertEqual(len(current), 3)
        decks = sum(len(json.loads((self.work / name).read_text())["decks"]) for name in current)
        self.assertEqual(decks, 9)
        self.assertTrue((self.work / "request-verify-bcs-00.json").is_file())
        stale_unit = (self.work / "artifacts-verify" / "request-verify-bcs-00"
                      / tm.verify_id("bcs", 0, 27, 128))
        stale_unit.mkdir(parents=True)

        run = self.submit("verify")

        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.submitted(), current)
        self.assertIn("verify stage -- 3 requests on the fleet", run.stdout)
        self.assertTrue(stale_unit.is_dir())

    def test_an_unchanged_stage_submits_every_member_once_with_resume(self) -> None:
        """Twice over an unchanged stage -- the second pass being the resume:
        every manifest member reaches the batch command once, in the order
        the retired glob expanded to, behind the unchanged batch options."""
        members = self.prepare("fit", n=5, draws_per_request=2)
        self.assertEqual(len(members), 12)
        expected = bash_request_glob(self.work, "fit")
        self.assertCountEqual(expected, members)
        for _ in range(2):
            run = self.submit("fit")
            self.assertEqual(run.returncode, 0, run.stderr)
            recorded = self.argv.read_text().splitlines()
            self.assertEqual(batch_members(recorded), expected)
            self.assertEqual(recorded[0], "sim")
            self.assertEqual(recorded[recorded.index("--max-in-flight") + 1], "4")
            self.assertIn("--resume", recorded)
            self.assertEqual(recorded[recorded.index("--format") + 1], "json")
            self.assertEqual(recorded[recorded.index("-o") + 1], "artifacts-fit")
            self.assertIn("fit stage -- 12 requests on the fleet", run.stdout)

    def test_an_empty_manifest_submits_nothing(self) -> None:
        """No draw fits any more, so preparation lists nothing while the
        earlier pass's request files are still on disk: not one is submitted,
        and the empty stage is no failure."""
        self.prepare("verify", code_stars={point: 128 for point in tm.POINTS})
        self.assertEqual(self.prepare("verify", code_stars={point: -1 for point in tm.POINTS}), [])

        run = self.submit("verify")

        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIsNone(self.submitted())
        self.assertIn("verify stage -- 0 requests on the fleet", run.stdout)

    def test_an_unreadable_manifest_stops_the_dispatch(self) -> None:
        """Missing, malformed or not a list: the request files are on disk,
        and none is submitted."""
        self.prepare("verify", code_stars={point: 128 for point in tm.POINTS})
        manifest = self.work / "manifest-verify.json"
        for text in (None, "{not json", '{"request": "request-verify-nominal-00.json"}'):
            with self.subTest(manifest=text):
                if text is None:
                    manifest.unlink()
                else:
                    manifest.write_text(text)
                run = self.submit("verify")
                self.assertNotEqual(run.returncode, 0)
                self.assertIsNone(self.submitted())
                self.assertIn("stage manifest", run.stderr)
                self.assertIn("nothing was submitted", run.stderr)


class SchematicDutSeamTests(unittest.TestCase):
    """The shell side of the six schematic-DUT benches: one shared setup,
    one shared record mint, one shared AC flow -- kept shared (#650).
    """

    #: the six schematic-DUT wrappers and the identity extra each appends
    WRAPPERS = {
        "closed-loop-iq": "enrich_supply_bench_report.py",
        "closed-loop-startup": "enrich_supply_bench_report.py",
        "startup-time-to-release": "enrich_supply_bench_report.py",
        "closed-loop-vref-pvt": None,
        "closed-loop-vref-pvt-boxtc": None,
        "closed-loop-psrr": "enrich_ac_report.py",
    }

    NETLISTS = ("bandgap_startup.spice", "bandgap_core.spice", "bandgap_amp.spice")

    def test_every_wrapper_delegates_to_the_shared_setup(self) -> None:
        for exp, extra in self.WRAPPERS.items():
            with self.subTest(exp=exp):
                script = (SIM_DIR / exp / "run_klt_sim.sh").read_text()
                call = "pex_schematic_dut_setup"
                if extra is not None:
                    call += f' "${{HARNESS_DIR}}/{extra}"'
                self.assertIn(call, script)
                # The setup must not be re-typed here -- that is the
                # duplication #650 removed. No msense read, no template
                # render, no netlist list.
                self.assertNotIn("read_msense_width", script)
                self.assertNotIn("@@MSENSE_W@@", script)
                for netlist in self.NETLISTS:
                    self.assertNotIn(
                        f'--extra "${{REPO_ROOT}}/design/netlist/{netlist}"', script)
                # The flow is the family runner's, not a local case block.
                self.assertNotIn('case "${MODE}"', script)

    def test_the_shared_setup_carries_the_schematic_dut(self) -> None:
        driver = (SIM_DIR / "harness" / "pex_runner.sh").read_text()
        body = driver.split("pex_schematic_dut_setup() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('source "${SIM_DIR}/lib/msense_width.sh"', body)
        self.assertIn('"${WORK}/msense_w.txt"', body)
        self.assertIn('BODY_TEMPLATE="${WORK}/body.spice.tmpl"', body)
        for netlist in self.NETLISTS:
            self.assertIn(f'--extra "${{REPO_ROOT}}/design/netlist/{netlist}"', body)

    def test_every_schematic_record_delegates_to_the_shared_mint(self) -> None:
        # The --extraction-sources-less twin of pex_record_mint: defined once
        # beside it, and none of its callers re-types the adapter call.
        driver = (SIM_DIR / "harness" / "pex_runner.sh").read_text()
        self.assertIn("schematic_record_mint() {", driver)
        mint = driver.split("schematic_record_mint() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("klt_sim_evidence.py", mint)
        self.assertNotIn("--extraction-sources", mint)
        for rel in ("harness/pex_vref_runner.sh", "harness/supply_bench_runner.sh"):
            with self.subTest(rel=rel):
                text = (SIM_DIR / rel).read_text()
                self.assertIn("schematic_record_mint", text)
                self.assertNotIn("klt_sim_evidence.py", text)

    def test_the_psrr_wrapper_delegates_its_flow_to_the_ac_runner(self) -> None:
        # closed-loop-psrr used to re-type pex_ac_main's --sanity/--batch/
        # --record arms inline; the schematic twin is a runner function now.
        script = (SIM_DIR / "closed-loop-psrr" / "run_klt_sim.sh").read_text()
        self.assertIn("schematic_ac_main", script)
        self.assertNotIn("klt_sim_evidence.py", script)
        runner = (SIM_DIR / "harness" / "pex_ac_runner.sh").read_text()
        self.assertIn("schematic_ac_main() {", runner)
        self.assertIn("_ac_main() {", runner)
        # One flow, not two: the arms live once, in _ac_main.
        for arm in ("--sanity)", "--batch)", "--record)"):
            self.assertEqual(runner.count(arm), 1, arm)

    # -- #670: the render source and record spec are explicit flags on the
    # shared setup, not ambient variables the caller's environment can set.
    # The tests below run the real function bodies (extracted from
    # pex_runner.sh) in a stubbed subshell: a fake msense_width.sh, a fake
    # klt_sim_evidence.py that captures its argv, and small committed /
    # variant / decoy template+spec files. No SPICE, no PDK, no klt.

    def _schematic_stub_tree(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="schematic-dut-seam-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel in ("sim/lib", "repo", "exp/testbench", "exp/variants",
                    "work", "harness"):
            (root / rel).mkdir(parents=True)
        (root / "sim" / "lib" / "msense_width.sh").write_text(
            'read_msense_width() { MSENSE_W="0.42"; }\n'
        )
        (root / "exp" / "testbench" / "stubstem.body.spice.tmpl").write_text(
            "body @@MSENSE_W@@ committed\n"
        )
        (root / "exp" / "testbench" / "stubstem.record-spec.json").write_text("{}\n")
        (root / "exp" / "variants" / "proposal.body.spice.tmpl").write_text(
            "body @@MSENSE_W@@ variant\n"
        )
        (root / "exp" / "variants" / "proposal.record-spec.json").write_text("{}\n")
        # The decoys an exported DUT_TEMPLATE / RECORD_SPEC / _SCHEMATIC_
        # RECORD_SPEC would point at: distinguishable by content.
        (root / "evil.body.spice.tmpl").write_text("body evil-dut\n")
        (root / "evil.record-spec.json").write_text("{}\n")
        (root / "harness" / "klt_sim_evidence.py").write_text(
            "import os, sys\n"
            'open(os.environ["SPEC_CAPTURE"], "w").write("\\n".join(sys.argv[1:]))\n'
        )
        return root

    def _run_schematic_setup(self, root: Path, call: str) -> subprocess.CompletedProcess:
        """Run the real pex_schematic_dut_setup + schematic_record_mint
        bodies from sim/harness/pex_runner.sh in a stubbed `set -euo
        pipefail` subshell, with the environment polluted exactly the way
        #670 fears, then dump IDENT_ARGS, the spec state and the mint's
        captured argv for the assertions."""
        driver = (SIM_DIR / "harness" / "pex_runner.sh").read_text()
        setup = driver.split("pex_schematic_dut_setup() {", 1)[1].split("\n}\n", 1)[0]
        mint = driver.split("schematic_record_mint() {", 1)[1].split("\n}\n", 1)[0]
        default_spec = root / "exp" / "testbench" / "stubstem.record-spec.json"
        script = "\n".join([
            "set -euo pipefail",
            f'SIM_DIR="{root}/sim"',
            f'REPO_ROOT="{root}/repo"',
            f'EXP_DIR="{root}/exp"',
            'STEM="stubstem"',
            f'WORK="{root}/work"',
            f'HARNESS_DIR="{root}/harness"',
            f'SPEC_CAPTURE="{root}/spec-capture.txt"',
            "export SPEC_CAPTURE",
            # The pollution under test: exported harness-generic names.
            f'export DUT_TEMPLATE="{root}/evil.body.spice.tmpl"',
            f'export RECORD_SPEC="{root}/evil.record-spec.json"',
            f'export _SCHEMATIC_RECORD_SPEC="{root}/evil.record-spec.json"',
            # What pex_runner.sh's source time already contributed: the
            # committed per-stem template rides the identity from there.
            "IDENT_ARGS=("
            f'--extra "{root}/exp/testbench/stubstem.body.spice.tmpl")',
            f"pex_schematic_dut_setup() {{\n{setup}\n}}",
            f"schematic_record_mint() {{\n{mint}\n}}",
            call,
            f'printf \'%s\\n\' "${{_SCHEMATIC_RECORD_SPEC}}" > "{root}/spec-state.txt"',
            f'printf \'%s\\n\' "${{IDENT_ARGS[@]}}" > "{root}/ident.txt"',
            'schematic_record_mint report.json',
        ])
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def _ident(self, root: Path) -> list[str]:
        return (root / "ident.txt").read_text().splitlines()

    def test_exported_dut_template_and_record_spec_cannot_reach_the_helpers(self) -> None:
        root = self._schematic_stub_tree()
        enricher = root / "harness" / "enricher.py"
        enricher.write_text("# enricher\n")
        default_spec = root / "exp" / "testbench" / "stubstem.record-spec.json"
        committed = root / "exp" / "testbench" / "stubstem.body.spice.tmpl"
        r = self._run_schematic_setup(
            root,
            # The wrapper's exact call pattern (closed-loop-psrr): the empty
            # VARIANT_SETUP_ARGS must expand cleanly under `set -u` on the
            # as-built path (#670).
            f'VARIANT_SETUP_ARGS=(); pex_schematic_dut_setup "{enricher}" '
            '${VARIANT_SETUP_ARGS[@]+"${VARIANT_SETUP_ARGS[@]}"}',
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        # The render came from the committed template, not the decoy.
        self.assertEqual(
            (root / "work" / "body.spice.tmpl").read_text(), "body 0.42 committed\n"
        )
        # The identity kept the source-time committed template exactly once
        # (no duplicate re-add) and gained exactly the netlists + enricher.
        self.assertEqual(self._ident(root), [
            "--extra", str(committed),
            "--extra", f"{root}/repo/design/netlist/bandgap_startup.spice",
            "--extra", f"{root}/repo/design/netlist/bandgap_core.spice",
            "--extra", f"{root}/repo/design/netlist/bandgap_amp.spice",
            "--extra", str(enricher),
        ])
        # The mint bound the harness default spec, not the exported decoys.
        self.assertEqual(
            (root / "spec-state.txt").read_text().strip(), str(default_spec)
        )
        argv = (root / "spec-capture.txt").read_text().splitlines()
        self.assertEqual(
            argv[argv.index("--spec") + 1], str(default_spec)
        )

    def test_dut_template_flag_binds_the_variant_render_source_to_the_identity(self) -> None:
        root = self._schematic_stub_tree()
        enricher = root / "harness" / "enricher.py"
        enricher.write_text("# enricher\n")
        committed = root / "exp" / "testbench" / "stubstem.body.spice.tmpl"
        variant = root / "exp" / "variants" / "proposal.body.spice.tmpl"
        r = self._run_schematic_setup(
            root,
            f'pex_schematic_dut_setup "{enricher}" --dut-template "{variant}"',
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            (root / "work" / "body.spice.tmpl").read_text(), "body 0.42 variant\n"
        )
        ident = self._ident(root)
        # Both templates ride the identity, each exactly once: the committed
        # one from source time, the variant one from the flag (#670).
        self.assertEqual(ident.count(str(committed)), 1)
        self.assertEqual(ident.count(str(variant)), 1)

    def test_dut_template_equal_to_the_default_leaves_the_identity_alone(self) -> None:
        root = self._schematic_stub_tree()
        committed = root / "exp" / "testbench" / "stubstem.body.spice.tmpl"
        r = self._run_schematic_setup(
            root, f'pex_schematic_dut_setup --dut-template "{committed}"'
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        # submission_identity.py refuses a duplicate --extra basename; an
        # explicit default must not re-add what source time already hashed.
        self.assertEqual(self._ident(root).count(str(committed)), 1)

    def test_record_spec_flag_is_forwarded_to_the_shared_mint(self) -> None:
        root = self._schematic_stub_tree()
        variant_spec = root / "exp" / "variants" / "proposal.record-spec.json"
        r = self._run_schematic_setup(
            root, f'pex_schematic_dut_setup --record-spec "{variant_spec}"'
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            (root / "spec-state.txt").read_text().strip(), str(variant_spec)
        )
        argv = (root / "spec-capture.txt").read_text().splitlines()
        self.assertEqual(argv[argv.index("--spec") + 1], str(variant_spec))

    def test_unknown_and_valueless_options_fail_closed(self) -> None:
        for call in ("pex_schematic_dut_setup --bogus",
                     "pex_schematic_dut_setup --dut-template",
                     "pex_schematic_dut_setup --record-spec",
                     "pex_schematic_dut_setup --record-spec --bogus",
                     'pex_schematic_dut_setup --record-spec ""',
                     "pex_schematic_dut_setup --dut-template --help"):
            with self.subTest(call=call):
                root = self._schematic_stub_tree()
                r = self._run_schematic_setup(root, call)
                self.assertEqual(r.returncode, 2, r.stderr)
                # Failed before any render: no WORK side effects.
                self.assertFalse((root / "work" / "body.spice.tmpl").exists())

    def test_empty_extras_and_bash43_unbound_arrays(self) -> None:
        # Zero positional extras under `set -u` (Bash < 4.4 treats an empty
        # array expansion as unbound).
        root = self._schematic_stub_tree()
        r = self._run_schematic_setup(root, "pex_schematic_dut_setup")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_record_spec_relative_path_is_anchored_to_the_caller(self) -> None:
        root = self._schematic_stub_tree()
        (root / "chosen.json").write_text('{"who": "caller"}\n')
        (root / "work" / "chosen.json").write_text('{"who": "work"}\n')
        r = self._run_schematic_setup(
            root,
            f'cd "{root}"; pex_schematic_dut_setup --record-spec chosen.json; '
            f'cd "{root}/work"',
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            (root / "spec-state.txt").read_text().strip(), str(root / "chosen.json")
        )

    def test_relative_spelling_of_the_committed_template_is_the_default(self) -> None:
        root = self._schematic_stub_tree()
        committed = root / "exp" / "testbench" / "stubstem.body.spice.tmpl"
        r = self._run_schematic_setup(
            root,
            f'cd "{root}"; pex_schematic_dut_setup '
            "--dut-template exp/testbench/stubstem.body.spice.tmpl",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._ident(root).count(str(committed)), 1)

    def test_the_psrr_wrapper_passes_variant_overrides_as_explicit_flags(self) -> None:
        # #670: the variant render source and record spec reach the shared
        # setup as --dut-template / --record-spec flags; the wrapper no
        # longer sets ambient DUT_TEMPLATE / RECORD_SPEC variables or
        # appends the identity --extra itself.
        script = (SIM_DIR / "closed-loop-psrr" / "run_klt_sim.sh").read_text()
        self.assertIn("--dut-template", script)
        self.assertIn("--record-spec", script)
        self.assertIn("VARIANT_SETUP_ARGS=()", script)
        self.assertNotIn("DUT_TEMPLATE=", script)
        self.assertNotIn("RECORD_SPEC=", script)
        self.assertNotIn('IDENT_ARGS+=(--extra "${DUT_TEMPLATE}")', script)

    def test_the_driver_binds_the_record_spec_as_harness_state_only(self) -> None:
        driver = (SIM_DIR / "harness" / "pex_runner.sh").read_text()
        # Unconditional at source time: an inherited _SCHEMATIC_RECORD_SPEC
        # is overwritten the moment the driver is sourced (#670).
        self.assertIn(
            '_SCHEMATIC_RECORD_SPEC="${EXP_DIR}/testbench/${STEM}.record-spec.json"',
            driver,
        )
        mint = driver.split("schematic_record_mint() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('--spec "${_SCHEMATIC_RECORD_SPEC}"', mint)
        # The ambient-environment seam is gone, not merely shadowed.
        self.assertNotIn("${DUT_TEMPLATE", driver)
        self.assertNotIn("${RECORD_SPEC", driver)


# --------------------------------------------------------------------------
# Runner identity coverage (#661, #729). Changes to request generation or
# the shared verdict code must invalidate the reports produced with them.
# --------------------------------------------------------------------------

#: Every non-test module in sim/harness/, by import name.
HARNESS_PY = {
    p.stem: p
    for p in HARNESS.glob("*.py")
    if not p.name.startswith("test_")
}

#: The shared verdict module every enricher's constants come from (#661).
VERDICT_MODULE = "enrich_pvt_report"

#: A runner participates in the submission-identity scaffold when its own
#: script builds an identity (IDENT_ARGS) or enters a shared dispatch main.
#: sim/closed-loop-vref-mc deliberately does neither -- klt's own --resume
#: owns reuse there, and no IDENT_ARGS list exists to extend.
IDENTITY_ENTRY = re.compile(
    r"IDENT_ARGS|si_shard|si_set_|pex_batch_dispatch|[a-z_]+_main\b"
)


def first_party_import_closure(modules: set, *, exclude=()) -> set:
    """Follow imports within sim/harness, stopping at excluded modules."""
    seen: set = set()
    stack = list(modules)
    while stack:
        name = stack.pop()
        if name in seen or name in exclude or name not in HARNESS_PY:
            continue
        seen.add(name)
        for node in ast.walk(ast.parse(HARNESS_PY[name].read_text())):
            if isinstance(node, ast.Import):
                stack.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                stack.append(node.module)
    return seen


#: Non-comment `source` statement targeting a `.sh` file (#663). Handles nested
#: double quotes inside `$(...)` such as `$(dirname "${BASH_SOURCE[0]}")/...`
#: and `$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/...`, while stopping
#: before `#` comments so prose/comment mentions do not over-match.
SOURCE_SH_RE = re.compile(
    r'^\s*source\s+["\']?(?:[^\n#]*?/)?([A-Za-z0-9_.-]+\.sh)(?:["\'\s;&|<>#]|$)',
    re.MULTILINE,
)


#: A `source` in command position (line start, or after `;` `&` `|` `(` `{`,
#: `then`/`do`/`else`, or `$(`/backtick), independent of SOURCE_SH_RE (#680).
SOURCE_CMD_RE = re.compile(
    r"(?:^|[;&|({`]|\b(?:then|do|else)\b)\s*source\s+(?=(?P<arg>[^\n]*))"
)
_SH_BASENAME_RE = re.compile(r"([A-Za-z0-9_.-]+\.sh)\b")


def _inside_quotes(prefix: str) -> bool:
    """True when PREFIX ends inside an open '...' or "..." string; a quote of
    the other kind inside an open string is literal (`"it's"`)."""
    state = None
    for ch in prefix:
        if ch in "\"'" and state in (None, ch):
            state = None if state else ch
    return state is not None


def executable_harness_sources(text: str, harness_names: set) -> list:
    """(lineno, helper, line) for every executable `source` command (several
    per line are each considered) whose first literal `*.sh` argument is a
    sim/harness helper. Found without
    SOURCE_SH_RE, so a sourcing idiom the regex cannot see is still listed.
    Comment lines, trailing comments, and `source` inside an open double
    quote (echo/printf prose, `${VAR:?...(source x)...}` diagnostics) are
    not commands and are skipped.
    """
    found = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for m in SOURCE_CMD_RE.finditer(line):
            before = line[: m.start("arg")]
            if _inside_quotes(before):
                continue  # inside a quoted string: prose, not a command
            arg = m.group("arg").split(" #")[0]
            hit = _SH_BASENAME_RE.search(arg)
            if hit and hit.group(1) in harness_names:
                found.append((lineno, hit.group(1), line))
    return found


def unrecognized_harness_sources(
    scripts, harness_names: set, root: Path = SIM_DIR
) -> list:
    """(script, lineno, helper) for each executable harness `source` that
    SOURCE_SH_RE does not recognize *at that line*, so a second recognized
    source of the same helper on another line cannot mask it.
    """
    misses = []
    for script in scripts:
        for lineno, helper, line in executable_harness_sources(
            script.read_text(), harness_names
        ):
            if helper not in {m.group(1) for m in SOURCE_SH_RE.finditer(line)}:
                try:
                    shown = script.relative_to(root.parent)
                except ValueError:
                    shown = script
                misses.append((str(shown), lineno, helper))
    return misses


def harness_shell_names() -> set:
    return {p.name for p in HARNESS.glob("*.sh")}


def runner_shell_closure(runner: Path) -> dict[Path, str]:
    """RUNNER plus every sim/harness/*.sh it sources, transitively: the
    family bases and, through them, the shared preamble and identity
    helpers whose --extra lists build the runner's submission identity.
    """
    closure: dict[Path, str] = {}
    stack = [runner]
    while stack:
        path = stack.pop()
        if path in closure:
            continue
        text = path.read_text()
        closure[path] = text
        for match in SOURCE_SH_RE.finditer(text):
            sourced = HARNESS / match.group(1)
            if sourced != path and sourced.is_file():
                stack.append(sourced)
    return closure


class EnricherIdentityCoverageTests(TempDirCase):
    """Bind request generators, their request-shaping imports, and verdict code."""

    def _batch_probe_env(self) -> dict:
        """Run the batch generators and capture the first shard's check arguments.

        The model files satisfy the shell preflight. Stub extraction, klt
        and sanity checks so the probe needs neither a simulator nor a PDK.
        """
        for pdk in ("ihp-sg13g2", "ihp-sg13cmos5l"):
            for model in ("osdi/psp103.osdi", "osdi/r3_cmc.osdi",
                          "models/cornerMOShv.lib", "models/cornerRES.lib"):
                self.write(f"{pdk}/libs.tech/ngspice/{model}", "")
        probe = self.write("probe.sh", r'''
python3() {
  if [[ "$1" == */submission_identity.py && "$2" == check ]]; then
    printf '%s\n' "${@:5}" > "${WORK}/identity-args"
    exit 0
  fi
  if [[ "${MODE}" == --batch && " $* " == *" --request-template "* &&
        " $* " != *" --mode sanity "* ]]; then
    printf '%s\n' "$1" >> "${WORK}/generators"
    command python3 "$@"
  fi
}
''')
        return {
            "PATH": os.environ["PATH"], "HOME": str(self.tmp), "BASH_ENV": str(probe),
            "PDK_ROOT": str(self.tmp), "KLT_SIM_CMOS5L_BATCH_READY": "1",
            "KLT_SIM_KLT": "true", "KLT_BATCH_PROVISION_SCRIPT": shutil.which("true"),
        }

    def test_runners_hash_request_generators_and_verdict_code(self) -> None:
        env = self._batch_probe_env()
        for script in sorted(SIM_DIR.glob("*/run_klt_sim.sh")):
            if not IDENTITY_ENTRY.search(script.read_text()):
                continue
            with self.subTest(runner=script.parent.name):
                work = self.tmp / script.parent.name
                run = subprocess.run(
                    ["bash", str(script), "--batch"], cwd=SIM_DIR.parent,
                    env={**env, "KLT_SIM_WORK": str(work)}, capture_output=True, text=True,
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                generators = {Path(s).resolve() for s in (work / "generators").read_text().splitlines()}
                self.assertTrue(generators)
                for generator in generators:
                    self.assertEqual(generator, HARNESS_PY.get(generator.stem))
                # The multi-command generators also import their merge and
                # enrichment code. Only prepare shapes the shard request.
                required = first_party_import_closure(
                    {g.stem for g in generators}, exclude={"merge_batch_shards", VERDICT_MODULE})
                union = "\n".join(runner_shell_closure(script).values())
                named = {m for m in HARNESS_PY if re.search(rf"\b{m}\.py\b", union)}
                if VERDICT_MODULE in first_party_import_closure(named):
                    required.add(VERDICT_MODULE)
                args = (work / "identity-args").read_text().splitlines()
                extras = [Path(value).resolve() for flag, value in zip(args, args[1:])
                          if flag == "--extra"]
                for module in sorted(required):
                    with self.subTest(module=module):
                        self.assertEqual(extras.count(HARNESS_PY[module]), 1)

    def test_shell_closure_resolves_shared_runners_and_transitive_deps(self) -> None:
        # #663: guard against the source-line regex silently dropping
        # nested-quote idioms such as `$(dirname "${BASH_SOURCE[0]}")/...`.
        expected_pex_chain = {
            "pex_runner.sh",
            "klt_sim_preamble.sh",
            "submission_identity.sh",
        }
        iq_names = {
            p.name for p in runner_shell_closure(SIM_DIR / "closed-loop-iq/run_klt_sim.sh")
        }
        self.assertTrue(
            expected_pex_chain | {"supply_bench_runner.sh"} <= iq_names,
            f"closed-loop-iq closure missing expected harness scripts: {sorted(iq_names)}",
        )

        # Edge case: pre-resolved variable (`source "${_here}/../harness/pex_runner.sh"`).
        boxtc_names = {
            p.name
            for p in runner_shell_closure(
                SIM_DIR / "closed-loop-vref-pvt-pex-boxtc/run_klt_sim.sh"
            )
        }
        self.assertTrue(
            expected_pex_chain | {"pex_vref_runner.sh"} <= boxtc_names,
            f"closed-loop-vref-pvt-pex-boxtc closure incomplete: {sorted(boxtc_names)}",
        )

        # CMOS5L base also sources klt_sim_preamble.sh via nested quotes.
        cmos5l_names = {
            p.name
            for p in runner_shell_closure(
                SIM_DIR / "sg13cmos5l-closed-loop-startup/run_klt_sim.sh"
            )
        }
        self.assertTrue(
            {"cmos5l_runner.sh", "klt_sim_preamble.sh", "submission_identity.sh"}
            <= cmos5l_names,
            f"sg13cmos5l-closed-loop-startup closure incomplete: {sorted(cmos5l_names)}",
        )

        # Every runner that sources pex_runner.sh must resolve the full chain.
        # Discovery is independent of SOURCE_SH_RE (#680), so a mid-line
        # source cannot hide a runner from this loop.
        names_h = harness_shell_names()
        pex_runners = [
            s
            for s in sorted(SIM_DIR.glob("*/run_klt_sim.sh"))
            if any(
                h == "pex_runner.sh"
                for _, h, _ in executable_harness_sources(s.read_text(), names_h)
            )
        ]
        self.assertGreater(len(pex_runners), 0)
        for script in pex_runners:
            names = {p.name for p in runner_shell_closure(script)}
            self.assertTrue(
                expected_pex_chain <= names,
                f"{script.parent.name} closure missing transitive pex_runner chain: {sorted(names)}",
            )

    def test_shell_closure_ignores_comments_and_prose(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "run_klt_sim.sh"
            script.write_text(
                "#!/usr/bin/env bash\n"
                '# source "$(dirname "${BASH_SOURCE[0]}")/../harness/pex_ac_runner.sh"\n'
                "# prose mention of ../harness/pex_vref_runner.sh\n"
                'echo "source ../harness/supply_bench_runner.sh"\n'
                'source "${HARNESS_DIR}/submission_identity.sh" # unlike ../harness/pex_ac_runner.sh\n'
                'source "${EXP_DIR}/foo.env" # unlike ../harness/pex_vref_runner.sh\n'
            )
            names = {p.name for p in runner_shell_closure(script)}
        self.assertEqual(names, {"run_klt_sim.sh", "submission_identity.sh"})

    def test_shell_closure_regex_recognizes_every_harness_source(self) -> None:
        # #680: SOURCE_SH_RE is line-anchored on purpose; make that assumption
        # a checked one so an unsupported idiom fails loudly, not silently.
        names = harness_shell_names()
        scripts = sorted(SIM_DIR.rglob("*.sh"))
        self.assertTrue(
            any(executable_harness_sources(p.read_text(), names) for p in scripts)
        )
        misses = unrecognized_harness_sources(scripts, names)
        self.assertEqual(
            misses, [], f"harness source the closure regex cannot see: {misses}"
        )

    def test_shell_closure_reports_unrecognized_source_idioms(self) -> None:
        names = {"pex_runner.sh", "klt_sim_preamble.sh"}
        cases = {
            "standalone": ('  source "${H}/pex_runner.sh"\n', []),
            "nested": (
                'source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/pex_runner.sh"\n',
                [],
            ),
            "and_list": ('[[ -f x ]] && source "${H}/pex_runner.sh"\n', [1]),
            "inline_then": (
                'if [[ -n "${P}" ]]; then source "${H}/pex_runner.sh"; fi\n',
                [1],
            ),
            "cmd_subst": ('x=$(source "${H}/pex_runner.sh")\n', [1]),
            "masked_by_second": (
                'source "${H}/pex_runner.sh"\n'
                '[[ -f x ]] && source "${H}/pex_runner.sh"\n',
                [2],
            ),
            "two_sources_one_line": (
                'source "${H}/klt_sim_preamble.sh" && source "${H}/pex_runner.sh"\n',
                [1],
            ),
            "two_sources_semicolon": (
                'source "${H}/klt_sim_preamble.sh"; source "${H}/pex_runner.sh"\n',
                [1],
            ),
            "nonharness_then_harness": (
                'source "${H}/env.sh" && source "${H}/pex_runner.sh"\n',
                [1],
            ),
            "apostrophe_earlier": (
                'echo "it\'s fine"; source "${H}/pex_runner.sh"\n',
                [1],
            ),
            "comment": ('# [[ x ]] && source "${H}/pex_runner.sh"\n', []),
            "echo": ('echo "source ${H}/pex_runner.sh"\n', []),
            "printf": ("printf 'a; source %s/pex_runner.sh' x\n", []),
            "diagnostic": (
                ': "${PDK_ROOT:?set PDK_ROOT (source ${H}/pex_runner.sh) or export it}"\n',
                [],
            ),
            "trailing_comment": (
                'source "${H}/klt_sim_preamble.sh" # unlike pex_runner.sh\n',
                [],
            ),
        }
        with tempfile.TemporaryDirectory() as td:
            for label, (body, expected) in cases.items():
                script = Path(td) / f"{label}.sh"
                script.write_text("#!/usr/bin/env bash\n" + body)
                got = unrecognized_harness_sources([script], names, root=Path(td))
                # lines are offset by the shebang line
                self.assertEqual(
                    [lineno - 1 for _, lineno, _ in got], expected, label
                )
                for _, _, helper in got:
                    self.assertIn(helper, names, label)

    def test_shell_closure_discovers_mid_line_pex_runner_source(self) -> None:
        names = {"pex_runner.sh"}
        text = '[[ -f x ]] && source "${H}/pex_runner.sh"\n'
        self.assertEqual(
            [h for _, h, _ in executable_harness_sources(text, names)],
            ["pex_runner.sh"],
        )

    def test_the_shared_verdict_module_still_exists(self) -> None:
        # The probe above keys on this module by name; if it is ever renamed
        # or split, the coverage test above silently stops checking anything.
        self.assertIn(VERDICT_MODULE, HARNESS_PY)
        self.assertTrue(
            any(
                VERDICT_MODULE in first_party_import_closure({name})
                for name in ("enrich_supply_bench_report", "enrich_ac_report")
            ),
            "the enrichers no longer import the shared verdict module; "
            "update VERDICT_MODULE",
        )


# --------------------------------------------------------------------------
# AC-bench node seeds (issue #740). pex_ac_runner.sh picked the startup seed
# record by mtime and read it by column position. 73c420a2's record dropped
# the msense_w column the four records before it carried, every positional
# field after it moved by one, and `SEEDS_OF typ 3.30` -- the lookup all three
# AC benches make before their --sanity point -- came back empty. Which record
# a checkout picked was a tie-break artefact of its mtimes, so the failure was
# environment-dependent. The record is now picked by name through the shared
# klt_sim_newest_seed_csv and read by header, like every other seed consumer.
# --------------------------------------------------------------------------

#: The two committed startup-record headers: the four records before
#: 73c420a2, then 73c420a2's own, which has no msense_w.
SEED_HEADER_WITH_MSENSE = (
    "corner_label,hbt_section,mos_section,res_section,temp_c,vdd_v,msense_w,status,"
    "det_early_v,fb_early_v,fb_final_v,sns1_final_v,sns2_final_v,vref_final_v,"
    "det_final_v,i_mkfb_final_a,dvsns_final_v")
SEED_HEADER_SANS_MSENSE = SEED_HEADER_WITH_MSENSE.replace(",msense_w", "")

#: Stand-in for an AC bench's run_klt_sim.sh, with a fixture tree standing in
#: for sim/: the same two sources, in the order the bench takes them
#: (pex_runner.sh sources the preamble at its own source time, then the bench
#: sources pex_ac_runner.sh, which selects the record as it is sourced). It
#: names the record selected, then does one of
#:   lookup   the --sanity gate's own SEEDS_OF call;
#:   sanity   the real _ac_main --sanity, with the deck write replaced by an
#:            echo into the deck file, the simulator by a read of the deck it
#:            was handed, and the enricher and the anchor gate by no-ops -- so
#:            what would reach the deck is the test's evidence, and nothing
#:            simulates.
AC_BENCH_STANDIN = """\
set -euo pipefail
SIM_DIR="$1"; HARNESS_DIR="$2"; ACTION="$3"
IDENT_ARGS=()
source "${HARNESS_DIR}/klt_sim_preamble.sh"
source "${HARNESS_DIR}/pex_ac_runner.sh"
printf 'SEED_CSV=%s\\n' "${SEED_CSV}"
case "${ACTION}" in
  lookup) SEEDS_OF typ 3.30 ;;
  sanity)
    MODE=--sanity; WORK="$4"; OSDI_DIR=/models; KIND=psrr
    pex_instantiate_body() { printf 'DECK %s\\n' "$*"; }
    pex_sanity_local() { echo "SIMULATED"; cat "${WORK}/body.spice"; }
    python3() { :; }
    check_anchors() { :; }
    _ac_main body.inc pex_record_mint ;;
esac
"""


def seed_values(tag: str) -> tuple[str, str, str, str]:
    """FB, SNS1, SNS2 and VREF for one row, in the records' own `%.6e`
    rendering, with TAG (one digit) in every value: each row's four voltages
    are its own, so a lookup that matched a decoy, or read a neighbouring
    column, cannot return the string the test expects."""
    return (f"{tag}.111110e+00", f"0.{tag}111100e+00",
            f"0.{tag}111200e+00", f"1.{tag}111300e+00")


def seed_rows(tag: str) -> list[dict]:
    """A startup record's rows: one typ/27C/3.30V PASS row carrying the seeds
    TAG marks, then four decoys that each differ from it in exactly one key --
    status, temperature, supply, corner -- while carrying their own."""
    def row(corner: str, temp: int, vdd: str, status: str, tag_: str) -> dict:
        fb, sns1, sns2, vref = seed_values(tag_)
        return {"corner_label": corner, "hbt_section": "hbt_typ",
                "mos_section": "mos_tt", "res_section": "res_typ",
                "temp_c": temp, "vdd_v": vdd, "msense_w": "10u", "status": status,
                "det_early_v": "0.1", "fb_early_v": "0.2", "fb_final_v": fb,
                "sns1_final_v": sns1, "sns2_final_v": sns2, "vref_final_v": vref,
                "det_final_v": "0.01", "i_mkfb_final_a": "1e-14",
                "dvsns_final_v": "0.0004"}

    return [row("typ", 27, "3.30", "PASS", tag),
            row("typ", 27, "3.30", "FAIL", "9"),
            row("typ", 125, "3.30", "PASS", "8"),
            row("typ", 27, "2.97", "PASS", "7"),
            row("bcs", 27, "3.30", "PASS", "6")]


def seed_csv(header: str, rows: list[dict]) -> str:
    """ROWS as a startup record under HEADER (one comma-joined line), in its
    column order; a column a row carries that HEADER lacks is dropped."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=header.split(","), lineterminator="\n",
                            extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


class AcBenchSeedTests(TempDirCase):
    """The three AC benches' node seeds: which record, and how it is read."""

    #: the benches that take their --sanity | --batch | --record flow from
    #: pex_ac_runner.sh
    BENCHES = ("closed-loop-psrr", "closed-loop-psrr-pex", "closed-loop-zout-pex")

    #: the record a lookup test is pointed at, alone in its directory
    RECORD = "20261118-082945-3e600d97.csv"

    def _run_ac_bench(self, action: str, records: dict[str, str] | None = None,
                      mtimes: dict[str, int] | None = None,
                      root: Path | None = None) -> tuple[subprocess.CompletedProcess, Path]:
        """AC_BENCH_STANDIN doing ACTION against a sim/ tree under ROOT whose
        closed-loop-startup/records/ holds RECORDS ({name: text}); MTIMES
        ({name: seconds}) is stamped on after the writes."""
        root = root or self.tmp
        records_dir = root / "sim" / "closed-loop-startup" / "records"
        records_dir.mkdir(parents=True)
        for name, text in (records or {}).items():
            (records_dir / name).write_text(text, encoding="utf-8")
        for name, mtime in (mtimes or {}).items():
            os.utime(records_dir / name, (mtime, mtime))
        (root / "work").mkdir()
        standin = self.write("ac-bench.sh", AC_BENCH_STANDIN)
        run = subprocess.run(
            ["bash", str(standin), str(root / "sim"), str(HARNESS), action,
             str(root / "work")],
            capture_output=True, text=True,
        )
        return run, records_dir

    def test_the_sanity_seeds_are_read_by_column_name(self) -> None:
        """Issue #740: the four voltages come back exact, FB SNS1 SNS2 VREF,
        from the PASS row at typ/27C/3.30V -- not from the decoys beside it --
        under both committed headers and under a shuffled one."""
        shuffled = ",".join(reversed(SEED_HEADER_SANS_MSENSE.split(",")))
        headers = {"with-msense-w": (SEED_HEADER_WITH_MSENSE, "1"),
                   "without-msense-w": (SEED_HEADER_SANS_MSENSE, "2"),
                   "shuffled": (shuffled, "3")}
        for case, (header, tag) in headers.items():
            with self.subTest(header=case):
                run, records_dir = self._run_ac_bench(
                    "lookup", {self.RECORD: seed_csv(header, seed_rows(tag))},
                    root=self.tmp / case)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stderr, "")
                self.assertEqual(
                    run.stdout,
                    f"SEED_CSV={records_dir / self.RECORD}\n"
                    f"{' '.join(seed_values(tag))}\n")

    def test_a_record_without_a_usable_pass_row_is_refused(self) -> None:
        """Issue #740: no PASS row at the point, a seed column the header
        lacks, or an empty seed value -- each prints nothing (so nothing can
        seed a deck), exits 3, and names its one cause on stderr."""
        rows = seed_rows("1")
        cases = {
            "no-pass-row": (SEED_HEADER_SANS_MSENSE, rows[1:],
                            "no typ/27C/3.30 seed row in {record}"),
            "column-missing": (SEED_HEADER_SANS_MSENSE.replace(",vref_final_v", ""),
                               rows, "no vref_final_v column in {record}"),
            "value-empty": (SEED_HEADER_SANS_MSENSE,
                            [{**rows[0], "vref_final_v": ""}, *rows[1:]],
                            "typ/27C/3.30 PASS row in {record} has an empty vref_final_v"),
        }
        for case, (header, case_rows, cause) in cases.items():
            with self.subTest(case=case):
                run, records_dir = self._run_ac_bench(
                    "lookup", {self.RECORD: seed_csv(header, case_rows)},
                    root=self.tmp / case)
                self.assertEqual(run.returncode, 3, run.stderr)
                self.assertEqual(run.stdout, f"SEED_CSV={records_dir / self.RECORD}\n")
                self.assertEqual(
                    run.stderr,
                    f"run_klt_sim.sh: {cause}\n".format(
                        record=records_dir / self.RECORD))

    def test_sanity_passes_the_four_voltage_tokens_to_the_deck(self) -> None:
        rows = seed_rows("1")
        rows[0].update(fb_final_v="0", sns1_final_v="-.25", sns2_final_v="+2.",
                       vref_final_v=" 1.23456789E-01 ")
        run, records_dir = self._run_ac_bench(
            "sanity", {self.RECORD: seed_csv(SEED_HEADER_WITH_MSENSE, rows)})
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, "")
        self.assertEqual(run.stdout, (
            f"SEED_CSV={records_dir / self.RECORD}\nSIMULATED\n"
            "DECK /models body.inc VDD=3.30 FB_SEED=0 SNS1_SEED=-.25"
            " SNS2_SEED=+2. VREF_SEED=1.23456789E-01\n"))

    def test_an_unusable_seed_row_never_reaches_the_deck(self) -> None:
        cases = (("vref_final_v", "", "empty"),
                 ("sns1_final_v", " ", "empty"),
                 ("sns2_final_v", "nan", "invalid"),
                 ("fb_final_v", "1e999", "invalid"),
                 ("vref_final_v", "0.7 0.8", "invalid"))
        for index, (column, value, cause) in enumerate(cases):
            with self.subTest(column=column, value=value):
                rows = seed_rows("1")
                rows[0][column] = value
                root = self.tmp / str(index)
                run, records_dir = self._run_ac_bench(
                    "sanity", {self.RECORD: seed_csv(SEED_HEADER_SANS_MSENSE, rows)},
                    root=root)
                self.assertEqual(run.returncode, 3, run.stderr)
                self.assertFalse((root / "work" / "body.spice").exists())
                self.assertEqual(run.stdout, f"SEED_CSV={records_dir / self.RECORD}\n")
                self.assertEqual(run.stderr, (
                    "run_klt_sim.sh: typ/27C/3.30 PASS row in"
                    f" {records_dir / self.RECORD} has an {cause} {column}\n"))

    def test_the_record_is_the_newest_by_name_whatever_the_mtimes(self) -> None:
        """Issue #740: `ls -t | head -1` made the choice a tie-break artefact
        of a fresh checkout's mtimes. The greatest timestamped primary wins
        by filename, whether the older record is newer by mtime or both share
        one, and the *-tc.csv / *-vs-schematic* companions -- newer-named
        than their own record, one newer-named than every record -- never
        win."""
        older, newer = "20261001-083332-e5507b2.csv", self.RECORD
        records = {older: seed_csv(SEED_HEADER_WITH_MSENSE, seed_rows("1")),
                   newer: seed_csv(SEED_HEADER_SANS_MSENSE, seed_rows("2")),
                   newer[:-4] + "-tc.csv": seed_csv(SEED_HEADER_SANS_MSENSE, seed_rows("5")),
                   newer[:-4] + "-vs-schematic.csv":
                       seed_csv(SEED_HEADER_SANS_MSENSE, seed_rows("5")),
                   "20261231-235959-fffffff-tc.csv":
                       seed_csv(SEED_HEADER_SANS_MSENSE, seed_rows("5")),
                   newer[:-4] + ".md": "the record's narrative"}
        t0 = 1_700_000_000
        scenarios = {"older-record-newest-by-mtime": {older: t0 + 3600, newer: t0},
                     "equal-mtimes": {older: t0, newer: t0}}
        for case, mtimes in scenarios.items():
            with self.subTest(mtimes=case):
                run, records_dir = self._run_ac_bench(
                    "lookup", records, mtimes, root=self.tmp / case)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stderr, "")
                self.assertEqual(
                    run.stdout,
                    f"SEED_CSV={records_dir / newer}\n{' '.join(seed_values('2'))}\n")

    def test_companions_alone_are_no_seed_record(self) -> None:
        """Issue #740: a records directory holding only companions, or
        nothing, is named on stderr and exits 3 before any lookup."""
        records = {self.RECORD[:-4] + "-tc.csv": "a companion",
                   self.RECORD[:-4] + "-vs-schematic.csv": "a companion"}
        for case, files in {"companions-only": records, "empty": {}}.items():
            with self.subTest(records=case):
                run, records_dir = self._run_ac_bench("lookup", files, root=self.tmp / case)
                self.assertEqual(run.returncode, 3)
                self.assertEqual(run.stdout, "")
                self.assertEqual(
                    run.stderr, f"run_klt_sim.sh: no seed record in {records_dir}/\n")

    def test_the_three_ac_benches_select_the_record_through_the_shared_helper(self) -> None:
        """Issue #740: pex_ac_runner.sh -- the one flow all three AC benches
        source -- takes its record from klt_sim_newest_seed_csv, with no
        private glob left beside it, and each bench stays in the identity
        probe's discovery set: that probe is what runs all three entry points
        through --batch and its nested --sanity to the lookup."""
        runner = (HARNESS / "pex_ac_runner.sh").read_text()
        self.assertIn("klt_sim_newest_seed_csv || exit $?", runner)
        for retired in ("*.csv", '$8=="PASS"', "$11, $12, $13, $14"):
            self.assertNotIn(retired, runner)
        for bench in self.BENCHES:
            with self.subTest(bench=bench):
                script = (SIM_DIR / bench / "run_klt_sim.sh").read_text()
                self.assertIn('source "${HARNESS_DIR}/pex_ac_runner.sh"', script)
                self.assertTrue(IDENTITY_ENTRY.search(script))


if __name__ == "__main__":
    unittest.main()
