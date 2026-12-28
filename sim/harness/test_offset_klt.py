#!/usr/bin/env python3
"""Self-test of sim/harness/offset_klt.py and its bench (issue #972). Stdlib
only: no simulator, no PDK -- tiny temp-dir fixtures and in-memory reports."""

from __future__ import annotations

import contextlib
import csv
import json
import re
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import klt_corner_bundle as bundle  # noqa: E402
import fixup_batch_report as fbr  # noqa: E402
import klt_sim_evidence as kse  # noqa: E402
import submission_identity as si  # noqa: E402
import offset_klt as ok  # noqa: E402
import seed_deck  # noqa: E402

HARNESS_DIR = Path(__file__).resolve().parent
SIM_DIR = HARNESS_DIR.parent
REPO_ROOT = SIM_DIR.parent
EXP_DIR = SIM_DIR / "closed-loop-offset"
TESTBENCH = EXP_DIR / "testbench"
RUNNER = EXP_DIR / "run_klt_sim.sh"

#: Every token `prepare` fills and none of the DUT.
BODY_TMPL = ("* body\n"
             ".control\n"
             "pre_osdi @@OSDI_DIR@@/psp103.osdi\n"
             ".endc\n"
             ".nodeset v(fb)=@@FB_SEED@@ v(sns1)=@@SNS1_SEED@@ v(sns1_amp)=@@SNS1_SEED@@ "
             "v(sns2)=@@SNS2_SEED@@ v(vref)=@@VREF_SEED@@\n"
             ".param vos=0\n"
             "Vvdd vdd 0 dc @@VDD@@\n"
             "Vos sns1_amp sns1 dc {vos}\n"
             "XMSENSE det sns1 vss vss sg13_hv_nmos w=@@MSENSE_W@@ l=0.5u\n")
REQUEST_TMPL = json.dumps({
    "engine": "ngspice",
    "netlist": "@@BODY@@",
    "netlist_source": "schematic",
    "models": {"lib": "@@CORNER_BUNDLE@@"},
    "corners": {"process": ["typ"], "supply_v": {"Vvdd": [3.30]}, "temperature_c": [27],
                "params": {"vos": [0, 0.005, -0.005]}},
    "analysis": {"kind": "op", "args": ""},
    "measurements": [{"name": "vref_op_v", "expr": "v(vref)"}],
    "options": {"timeout_s": 900, "keep_artifacts": True},
}, indent=2) + "\n"
PDK = "ihp-sg13g2"
BATCH = ("--pdk", PDK, "--batch-pdk-root", "/submit/pdk",
         "--batch-osdi-root", "/opt/pdk", "--provision", "/prov.sh")
LOCAL = ("--osdi-dir", "/host/osdi", "--bundle", "/host/sg13g2_corners.lib")
VOS_VALUES = [0, 0.005, -0.005]


def seed_value(label: str, temp: int, vdd: float, node: str) -> str:
    """A distinct, traceable seed per (point, node): e.g. `0.7080` for sns1."""
    base = {"fb_final_v": "2.", "sns1_final_v": "0.7", "sns2_final_v": "0.6", "vref_final_v": "1.0"}[node]
    return f"{base}{abs(temp):03d}{str(vdd).replace('.', '')}"


def write_seed_csv(path: Path, rows=ok.POINTS) -> None:
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["corner_label", "temp_c", "vdd_v", "status", "fb_final_v",
                    "sns1_final_v", "sns2_final_v", "vref_final_v"])
        for label, temp, vdd in rows:
            w.writerow([label, str(temp), f"{vdd:.2f}", "PASS"]
                       + [seed_value(label, temp, vdd, node) for node in
                          ("fb_final_v", "sns1_final_v", "sns2_final_v", "vref_final_v")])


def fixture_corner(hbt: str, vdd: float, temp: int, vos: float, status: str = "pass", **meas):
    values = dict(fb_op_v=2.49, sns1_op_v=0.708, sns1_amp_op_v=0.708 + vos, sns2_op_v=0.708,
                  vref_op_v=1.0488, loop_err_v=0.00017, vos_op_v=vos)
    values.update(meas)
    cid = f"{hbt}/{vdd:.3f}V/{temp}C/params:vos={vos:g}"
    return {"corner_id": cid, "process": hbt, "temperature_c": temp, "status": status,
            "supply_v": {"Vvdd": vdd}, "params": {"vos": vos},
            "measurements": [{"name": k, "value": v} for k, v in values.items()]}


def fixture_report(corners: list[dict]) -> dict:
    counts = {s: sum(1 for c in corners if c["status"] == s) for s in ("pass", "fail", "error")}
    return {"status": "pass" if counts["pass"] == len(corners) else "fail",
            "passed": counts["pass"], "failed": counts["fail"], "errored": counts["error"],
            "corner_count": len(corners), "corners": corners}


class GridTests(unittest.TestCase):
    def test_grid_is_three_paired_points_times_three_vos(self):
        pts = ok.expected_points()
        self.assertEqual(len(pts), 9)
        self.assertEqual(len(set(pts)), 9)
        self.assertEqual(pts[:3], ["typ_vos0_27c_3.30v", "typ_vospos_27c_3.30v", "typ_vosneg_27c_3.30v"])
        self.assertIn("wcs_vosneg_-40c_2.97v", pts)
        self.assertIn("bcs_vospos_125c_3.63v", pts)
        self.assertNotIn("typ_vos0_-40c_2.97v", pts)

    def test_shard_ids_unique(self):
        ids = [ok.shard_id(label, vdd, temp) for label, temp, vdd in ok.POINTS]
        self.assertEqual(len(set(ids)), 3)
        self.assertIn("wcs-2p97-tm40", ids)

    def test_vos_tag_vocabulary_is_the_committed_records(self):
        self.assertEqual([ok.vos_tag(v) for v in VOS_VALUES], ["0", "pos", "neg"])
        with self.assertRaises(SystemExit):
            ok.vos_tag(0.01)

    def test_unfilled_placeholder_refused(self):
        seeds = {("typ", "27", "3.30"): dict(fb_final_v="1", sns1_final_v="1",
                                              sns2_final_v="1", vref_final_v="1")}
        with self.assertRaises(SystemExit):
            ok.body_text("@@NOPE@@ @@FB_SEED@@", "/o", "typ", 3.30, 27, "10u", seeds, "s.csv")

    def test_unfilled_embedded_placeholder_refused(self):
        seeds = {("typ", "27", "3.30"): dict(fb_final_v="1", sns1_final_v="1",
                                              sns2_final_v="1", vref_final_v="1")}
        with self.assertRaises(SystemExit):
            ok.body_text("v(fb)=@@FB_SEED@@\ntemp=@@NOPE@@C\n", "/o", "typ", 3.30, 27,
                         "10u", seeds, "s.csv")

    def test_missing_seed_row_refused(self):
        with self.assertRaises(SystemExit):
            ok.body_text(BODY_TMPL, "/o", "typ", 3.30, 27, "10u", {}, "s.csv")

    def test_body_text_is_seed_decks(self):
        """Issue #1007: the nodeset substitution is seed_deck's, not a copy
        here -- the same corner must start from the same voltages in every
        bench."""
        self.assertIs(ok.body_text, seed_deck.seeded_body)


class CommittedBenchTests(unittest.TestCase):
    """The committed body, request and runner: the resized amplifier, the
    legacy pass criteria, and the legacy corner grammar."""

    AMPS = ("XMTAIL", "XMP1", "XMP2", "XMP3", "XMP4", "XMN1", "XMN2", "XMN3", "XMN4")

    @classmethod
    def def_cards(cls, text: str) -> dict[str, list[str]]:
        cards = {}
        for line in text.splitlines():
            tokens = line.split()
            if tokens and tokens[0] in cls.AMPS:
                cards[tokens[0]] = [t for t in tokens[1:] if "=" in t] + [tokens[-1]]
        return cards

    def test_body_carries_the_design_amplifiers_geometry(self):
        body = self.def_cards((TESTBENCH / "closed_loop_offset.body.spice.tmpl").read_text())
        design = self.def_cards((REPO_ROOT / "design/netlist/bandgap_amp.spice").read_text())
        self.assertEqual(sorted(body), sorted(self.AMPS))
        for name in self.AMPS:
            with self.subTest(device=name):
                self.assertEqual(body[name], design[name])

    def test_body_is_the_resized_amplifier_and_the_param_probe(self):
        text = (TESTBENCH / "closed_loop_offset.body.spice.tmpl").read_text()
        self.assertEqual(len(re.findall(r"^XMN[1-4] .*w=40u l=4u ", text, re.M)), 4)
        self.assertIsNone(re.search(r"^XMN[1-4] .*w=10u", text, re.M))
        self.assertIn("\n.param vos=0\n", text)
        self.assertIn("Vos sns1_amp sns1 dc {vos}", text)
        self.assertIn("XMP2 d2 sns1_amp tail vdd", text)
        cards = [ln for ln in text.splitlines() if not ln.startswith("*")]
        stray = [ln for ln in cards
                 if ln.startswith((".lib ", ".options temp=", "@@")) or ln.split()[:1] == [".end"]]
        self.assertEqual(stray, [])

    def test_request_keeps_the_legacy_pass_criteria_and_op_analysis(self):
        req = json.loads((TESTBENCH / "closed_loop_offset.request.json.tmpl").read_text())
        self.assertEqual(req["analysis"], {"kind": "op", "args": ""})
        meas = {m["name"]: m for m in req["measurements"]}
        self.assertEqual(meas["loop_err_v"]["limits"], {"max": 0.02})
        self.assertEqual(meas["loop_err_v"]["expr"], "abs(v(sns2) - v(sns1_amp))")
        self.assertEqual(meas["vref_op_v"]["limits"]["min"], 0.3)
        self.assertEqual(meas["vref_op_v"]["limits"]["max"], {"frac_of": "Vvdd", "fraction": 1})
        self.assertEqual(req["corners"]["params"], {"vos": VOS_VALUES})
        self.assertTrue(req["options"]["keep_artifacts"])
        self.assertTrue(all("spice" not in m for m in req["measurements"]))

    def test_record_spec_names_the_superseded_record_and_the_seed_field(self):
        spec = json.loads((TESTBENCH / "closed_loop_offset.record-spec.json").read_text())
        self.assertIn("20261001-085731-e5507b2", spec["Netlist provenance"])
        self.assertIn("@@SEED_RECORD@@", spec["Nodeset seed provenance"])
        self.assertIn("PRE-RESIZE", spec["Nodeset seed provenance"])
        self.assertEqual(spec["pass_requires"],
                         ["fb_op_v", "sns1_op_v", "sns1_amp_op_v", "sns2_op_v",
                          "vref_op_v", "loop_err_v", "vos_op_v"])

    def test_runner_gates_through_the_shared_cli_on_the_resized_anchor(self):
        text = RUNNER.read_text()
        self.assertIn("sanity_anchors.py", text)
        self.assertIn('--anchor "vref_op_v=${ANCHOR_VREF_V}:${ANCHOR_TOL_V}"', text)
        self.assertIn('ANCHOR_VREF_V="1.048814"', text)
        self.assertNotIn("sanity gate: PASS", text)
        self.assertIn("--wait-for-capacity", text)
        self.assertIn('SEED_RECORD_ID="20261118-082945-3e600d97"', text)
        self.assertFalse((EXP_DIR / "run_offset_check.sh").exists())
        self.assertFalse((EXP_DIR / "testbench/tb_closed_loop_offset.spice.tmpl").exists())


def write_sidecars(work: Path, seed_csv: Path) -> None:
    """The submission identity si_shard commits for each prepared shard."""
    for line in (work / "manifest.tsv").read_text().splitlines():
        sid, _label, _vdd, _temp, req, rep, *_rest = line.split("\t")
        body = f"body-{sid}.spice"
        si.sidecar_path(work / rep).write_text(json.dumps({
            "request_sha256": si.sha256_file(work / req),
            "closure": {body: si.sha256_file(work / body)},
            "extras": {seed_csv.name: si.sha256_file(seed_csv)}}))


def quiet(*args):
    """Run a subcommand with its operator output swallowed."""
    with contextlib.redirect_stdout(io.StringIO()):
        return ok.main(*args)


class PrepareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        (self.work / "body.tmpl").write_text(BODY_TMPL)
        (self.work / "request.tmpl").write_text(REQUEST_TMPL)
        self.seed_csv = self.work / "s.csv"
        write_seed_csv(self.seed_csv)

    def prepare(self, *flags: str) -> None:
        self.assertEqual(quiet(["prepare", *flags,
                                  "--request-template", str(self.work / "request.tmpl"),
                                  "--body-template", str(self.work / "body.tmpl"),
                                  "--work", str(self.work), "--seed-csv", str(self.seed_csv),
                                  "--msense-w", "10u"]), 0)

    def read(self, name: str) -> str:
        return (self.work / name).read_text()

    def test_batch_writes_one_fleet_request_per_pvt_point(self):
        self.prepare("--mode", "batch", *BATCH)
        rows = [line.split("\t") for line in self.read("manifest.tsv").splitlines()]
        self.assertEqual([(r[1], r[2], r[3], r[10]) for r in rows],
                         [("typ", "3.30", "27", "0,pos,neg"), ("wcs", "2.97", "-40", "0,pos,neg"),
                          ("bcs", "3.63", "125", "0,pos,neg")])
        self.assertEqual(json.loads(self.read("expected-grid.json"))["points"], ok.expected_points())
        for sid, label, vdd, temp, req, _rep, _art, _body, fixed, decks, _tags in rows:
            with self.subTest(shard=sid):
                request = json.loads(self.read(req))
                hbt, mos, res = bundle.CORNER_SECTIONS[label]
                self.assertEqual(request["backend"], "batch")
                self.assertEqual(request["models"], {"pdk": PDK, "lib": "libs.tech/ngspice/models/cornerHBT.lib"})
                self.assertEqual(request["batch"], {"provision_script_path": "/prov.sh"})
                self.assertEqual(request["corners"]["process"], [hbt])
                self.assertEqual(request["corners"]["supply_v"], {"Vvdd": [float(vdd)]})
                self.assertEqual(request["corners"]["temperature_c"], [int(temp)])
                self.assertEqual(request["corners"]["params"], {"vos": VOS_VALUES})
                body = self.read(f"body-{sid}.spice")
                self.assertTrue(body.endswith(
                    f'.lib "/submit/pdk/{PDK}/libs.tech/ngspice/models/cornerMOShv.lib" {mos}\n'
                    f'.lib "/submit/pdk/{PDK}/libs.tech/ngspice/models/cornerRES.lib" {res}\n'))
                self.assertIn("pre_osdi /opt/pdk/", body)
                self.assertNotIn("/submit/pdk", body.split("* Batch mode only")[0])
                self.assertIn(f"Vvdd vdd 0 dc {float(vdd):g}\n", body)
                self.assertIn(f"XMSENSE det sns1 vss vss sg13_hv_nmos w=10u l=0.5u", body)
                self.assertNotIn("@@", body)
                self.assertNotIn("@@", self.read(req))
                self.assertTrue((self.work / fixed).name)

    def test_batch_bakes_each_points_own_exact_seed_row(self):
        self.prepare("--mode", "batch", *BATCH)
        for label, temp, vdd in ok.POINTS:
            body = self.read(f"body-{ok.shard_id(label, vdd, temp)}.spice")
            want = (f".nodeset v(fb)={seed_value(label, temp, vdd, 'fb_final_v')}"
                    f" v(sns1)={seed_value(label, temp, vdd, 'sns1_final_v')}"
                    f" v(sns1_amp)={seed_value(label, temp, vdd, 'sns1_final_v')}"
                    f" v(sns2)={seed_value(label, temp, vdd, 'sns2_final_v')}"
                    f" v(vref)={seed_value(label, temp, vdd, 'vref_final_v')}\n")
            with self.subTest(point=(label, temp, vdd)):
                self.assertIn(want, body)

    def test_sanity_is_the_one_anchor_point_at_vos_zero(self):
        for flags, backend in ((("--sanity-backend", "local", *LOCAL), "local"),
                               (("--sanity-backend", "batch", *BATCH), "batch")):
            with self.subTest(backend=backend):
                self.prepare("--mode", "sanity", *flags)
                request = json.loads(self.read("request.json"))
                self.assertEqual(request["corners"]["params"], {"vos": [0]})
                self.assertEqual(request["corners"]["process"], ["typ"] if backend == "local" else ["hbt_typ"])
                self.assertEqual(request["corners"]["supply_v"], {"Vvdd": [3.30]})
                self.assertEqual(request["corners"]["temperature_c"], [27])
                self.assertEqual("batch" in request, backend == "batch")

    def test_unknown_request_template_token_refused(self):
        template = json.loads(REQUEST_TMPL)
        template["corners"]["process"] = ["@@PROCESS_TYPO@@"]
        (self.work / "request.tmpl").write_text(json.dumps(template))
        for flags in (("--mode", "sanity", "--sanity-backend", "local", *LOCAL),
                      ("--mode", "batch", *BATCH)):
            with self.subTest(mode=flags[1]), self.assertRaises(SystemExit):
                self.prepare(*flags)


class MergeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        (self.work / "body.tmpl").write_text(BODY_TMPL)
        (self.work / "request.tmpl").write_text(REQUEST_TMPL)
        self.seed_csv = self.work / "s.csv"
        write_seed_csv(self.seed_csv)
        quiet(["prepare", "--mode", "batch", *BATCH,
                 "--request-template", str(self.work / "request.tmpl"),
                 "--body-template", str(self.work / "body.tmpl"),
                 "--work", str(self.work), "--seed-csv", str(self.seed_csv), "--msense-w", "10u"])
        self.rows = [line.split("\t") for line in (self.work / "manifest.tsv").read_text().splitlines()]
        write_sidecars(self.work, self.seed_csv)

    def write_shards(self, mutate=None) -> None:
        for sid, label, vdd, temp, *_rest in self.rows:
            hbt = bundle.CORNER_SECTIONS[label][0]
            corners = [fixture_corner(hbt, float(vdd), int(temp), vos) for vos in VOS_VALUES]
            if mutate:
                mutate(corners, label)
            (self.work / f"report-{sid}-fixed.json").write_text(json.dumps(fixture_report(corners)))

    def merge(self) -> dict:
        out = self.work / "merged.json"
        self.assertEqual(quiet(["merge", "--manifest", str(self.work / "manifest.tsv"),
                                  "--work", str(self.work),
                                  "--expect-grid", str(self.work / "expected-grid.json"),
                                  "-o", str(out)]), 0)
        return json.loads(out.read_text())

    def test_points_take_the_committed_corner_label_grammar(self):
        self.write_shards()
        merged = self.merge()
        self.assertEqual([kse.corner_id(c)[0] for c in merged["corners"]], ok.expected_points())
        self.assertEqual([c["process"] for c in merged["corners"][:3]],
                         ["typ_vos0", "typ_vospos", "typ_vosneg"])
        self.assertTrue(merged["grid"]["complete"])
        self.assertEqual(merged["status"], "pass")
        self.assertEqual(merged["corner_count"], 9)

    def test_corner_without_params_echo_refused(self):
        self.write_shards(lambda corners, label: corners[1].pop("params") if label == "wcs" else None)
        with self.assertRaises(SystemExit):
            self.merge()

    def test_wrong_supply_or_temperature_refused(self):
        self.write_shards(lambda corners, label: corners[0]["supply_v"].__setitem__("Vvdd", 3.30)
                          if label == "wcs" else None)
        with self.assertRaises(SystemExit):
            self.merge()
        self.write_shards(lambda corners, label: corners[0].__setitem__("temperature_c", 27)
                          if label == "bcs" else None)
        with self.assertRaises(SystemExit):
            self.merge()

    def test_wrong_returned_process_or_prefix_refused(self):
        for field, value in (("process", "hbt_typ"),
                             ("corner_id", "hbt_typ/2.970V/-40C/params:vos=0")):
            with self.subTest(field=field):
                self.write_shards(lambda corners, label: corners[0].__setitem__(field, value)
                                  if label == "wcs" else None)
                with self.assertRaisesRegex(SystemExit, "not the dispatched hbt_wcs"):
                    self.merge()

    def test_merged_report_carries_the_prepared_binding(self):
        self.write_shards()
        binding = self.merge()[ok.BINDING_KEY]
        self.assertEqual(binding["seed_record"], "s")
        self.assertEqual(binding["seed_sha256"], si.sha256_file(self.seed_csv))

    def test_shard_submitted_with_another_seed_or_unbound_refused(self):
        self.write_shards()
        side = si.sidecar_path(self.work / self.rows[0][5])
        ident = json.loads(side.read_text())
        ident["extras"]["s.csv"] = "0" * 64
        side.write_text(json.dumps(ident))
        with self.assertRaisesRegex(SystemExit, "not the ones"):
            self.merge()
        side.unlink()
        with self.assertRaisesRegex(SystemExit, "no bound submission identity"):
            self.merge()

    def test_shard_missing_a_vos_row_is_an_incomplete_grid(self):
        self.write_shards(lambda corners, label: corners.pop() if label == "typ" else None)
        with self.assertRaises(SystemExit):
            self.merge()


class EnrichTests(unittest.TestCase):
    def enrich(self, corners: list[dict]) -> dict:
        tmp = Path(tempfile.mkdtemp())
        (tmp / "merged.json").write_text(json.dumps(fixture_report(corners)))
        quiet(["enrich", str(tmp / "merged.json"), "-o", str(tmp / "enriched.json")])
        return json.loads((tmp / "enriched.json").read_text())

    def test_pass_point_gains_its_requested_offset_column(self):
        corner = fixture_corner("hbt_typ", 3.30, 27, 0.005)
        merged = self.enrich([corner])
        got = {m["name"]: m["value"] for m in merged["corners"][0]["measurements"]}
        self.assertEqual(got["vos_v"], 0.005)
        self.assertEqual(merged["corners"][0]["status"], "pass")
        self.assertEqual((merged["passed"], merged["status"]), (1, "pass"))

    def test_point_whose_offset_did_not_take_fails(self):
        corner = fixture_corner("hbt_typ", 3.30, 27, 0.005, vos_op_v=0.0)
        merged = self.enrich([corner])
        failed = merged["corners"][0]
        self.assertEqual(failed["status"], "fail")
        self.assertEqual([d["code"] for d in failed["diagnostics"]], ["offset_not_applied"])
        self.assertEqual((merged["failed"], merged["status"]), (1, "fail"))

    def test_klt_failed_point_is_left_as_graded(self):
        corner = fixture_corner("hbt_typ", 3.30, 27, -0.005, status="fail", vos_op_v=None)
        merged = self.enrich([corner])
        self.assertNotIn("vos_v", {m["name"] for m in merged["corners"][0]["measurements"]})
        self.assertEqual(merged["failed"], 1)


class SpecTests(unittest.TestCase):
    SPEC = json.dumps({
        "extra_columns": {"hbt_section": {"typ": "hbt_typ", "wcs": "hbt_wcs", "bcs": "hbt_bcs"},
                          "mos_section": {"typ": "mos_tt", "wcs": "mos_ss", "bcs": "mos_ff"},
                          "res_section": {"typ": "res_typ", "wcs": "res_wcs", "bcs": "res_bcs"}},
        "Nodeset seed provenance": "seeds from `@@SEED_RECORD@@`, the pre-resize amplifier's",
        "pass_requires": ["vref_op_v"],
    })

    def spec(self, seed_record: str = "20261118-082945-3e600d97", reported=None) -> dict:
        tmp = Path(tempfile.mkdtemp())
        (tmp / "spec.json").write_text(self.SPEC)
        binding = {"seed_record": seed_record, "seed_name": f"{seed_record}.csv", "msense_w": "10u"}
        (tmp / ok.BINDING_FILE).write_text(json.dumps(binding))
        (tmp / "report.json").write_text(json.dumps({ok.BINDING_KEY: reported or binding}))
        out = tmp / "out.json"
        quiet(["spec", str(tmp / "spec.json"), "--work", str(tmp), "--report", str(tmp / "report.json"),
                 "--seed-record-id", "20261118-082945-3e600d97", "-o", str(out)])
        return json.loads(out.read_text())

    def test_columns_expand_over_the_vos_labels_and_name_the_seed_record(self):
        data = self.spec()
        extra = data["extra_columns"]
        self.assertEqual(extra["hbt_section"]["wcs_vosneg"], "hbt_wcs")
        self.assertEqual(extra["mos_section"]["bcs_vospos"], "mos_ff")
        self.assertEqual(extra["point_corner"]["typ_vos0"], "typ")
        self.assertEqual(extra["vos_tag"]["typ_vospos"], "pos")
        self.assertEqual(extra["msense_w"]["bcs_vosneg"], "10u")
        self.assertEqual(sorted(extra["vos_tag"]),
                         sorted(f"{label}_vos{tag}" for label, _t, _v in ok.POINTS for _v, tag in ok.VOS))
        self.assertEqual(data["Nodeset seed provenance"],
                         "seeds from `sim/closed-loop-startup/records/20261118-082945-3e600d97.csv`, "
                         "the pre-resize amplifier's")

    def test_other_seed_record_refused_until_the_statement_is_reestablished(self):
        with self.assertRaises(SystemExit):
            self.spec("20270101-000000-abcdef1")

    def test_report_merged_under_another_binding_refused(self):
        with self.assertRaisesRegex(SystemExit, "not merged under"):
            self.spec(reported={"seed_record": "20260830-132425-d83f7c4"})

    def test_adapter_emits_the_seed_field_only_when_the_spec_carries_it(self):
        corner = fixture_corner("hbt_typ", 3.30, 27, 0.0)
        report = {"corners": [corner], "environment": {}, "provenance": {}}
        spec = {**json.loads(self.SPEC), "Experiment": "e", "Claim": "c", "PDK": "p",
                "Corner matrix run": "m", "request": "r"}
        text = kse.build_md(report, spec, "20261226-000000-abcdef1", 1, 1, [])
        self.assertIn("- **Nodeset seed provenance**: seeds from `@@SEED_RECORD@@`", text)
        spec.pop("Nodeset seed provenance")
        self.assertNotIn("Nodeset seed provenance", kse.build_md(report, spec, "x", 1, 1, []))


class CompareTests(unittest.TestCase):
    OLD_HEADER = ("point_corner,vos_tag,corner_label,hbt_section,mos_section,res_section,temp_c,vdd_v,"
                  "msense_w,vos_v,status,fb_seed_v,fb_op_v,sns1_op_v,sns1_amp_op_v,sns2_op_v,"
                  "vref_op_v,loop_err_v")

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.old, self.new = tmp / "old.csv", tmp / "new.csv"
        self.out = tmp / "drift.md"

    def write(self, path: Path, header: str, rows: list[list[str]]) -> None:
        with path.open("w", newline="") as fh:
            csv.writer(fh, lineterminator="\n").writerows([header.split(","), *rows])

    def legacy_rows(self, sens: float, vref0: float, loop: str, failed_tag: str | None = None,
                    drop_tag: str | None = None) -> list[list[str]]:
        rows = []
        for i, (label, temp, vdd) in enumerate(ok.POINTS):
            for j, (vos, tag) in enumerate(ok.VOS):
                if tag == drop_tag:
                    continue
                vref = vref0 + i * 0.004 + sens * vos
                status = "FAIL" if tag == failed_tag else "PASS"
                rows.append([label, tag, f"{label}_vos{tag}", "h", "m", "r", str(temp), f"{vdd:.2f}",
                             "10u", f"{vos:.3f}", status, "2.49e+00", "2.49e+00", "7.08e-01",
                             "7.08e-01", "7.08e-01", f"{vref:.6e}", loop])
        return rows

    def adapter_rows(self, sens: float, vref0: float, loop: str, drop_label: str | None = None) -> list[list[str]]:
        rows = []
        for label, temp, vdd in ok.POINTS:
            if label == drop_label:
                continue
            for vos, tag in ok.VOS:
                rows.append([f"{label}_vos{tag}", label, tag, "h", "m", "r", "10u", str(temp),
                             f"{vdd:.2f}", "PASS", "2.49e+00", "7.08e-01", "7.08e-01", "7.08e-01",
                             f"{vref0 + sens * vos:.6e}", loop, f"{vos:.3f}", f"{vos:.6e}"])
        return rows

    def compare(self) -> str:
        quiet(["compare", "--old-csv", str(self.old), "--new-csv", str(self.new), "-o", str(self.out)])
        return self.out.read_text()

    def test_matching_points_report_vref_and_sensitivity_drift(self):
        self.write(self.old, self.OLD_HEADER, self.legacy_rows(6.6790, 1.047278, "0.000394"))
        self.write(self.new, "corner_label,point_corner,vos_tag,hbt_section,mos_section,res_section,msense_w,temp_c,vdd_v,status,"
                             "fb_op_v,sns1_op_v,sns1_amp_op_v,sns2_op_v,vref_op_v,loop_err_v,vos_op_v,vos_v",
                    self.adapter_rows(6.7000, 1.048814, "1.649819e-04"))
        text = self.compare()
        self.assertIn("| `typ_vos0` | 0 | PASS | PASS | 1.047278 | 1.048814 | +0.001536 | "
                      "3.940e-04 | 1.650e-04 |", text)
        self.assertIn("| `wcs_vos0` | 0 | PASS | PASS | 1.051278 | 1.048814 | -0.002464 |", text)
        self.assertIn("| `bcs_vosneg` | neg | PASS | PASS | 1.021883 | 1.015314 | -0.006569 |", text)
        for label, drift in (("typ", "+0.0210"), ("wcs", "+0.0210"), ("bcs", "+0.0210")):
            self.assertIn(f"| `{label}` | 6.6790 | 6.7000 | {drift} | +0.31 |", text)
        table = [ln.split("|")[1].strip() for ln in text.splitlines() if ln.startswith("| `")]
        self.assertEqual(table[:9], [f"`{label}_vos{tag}`"
                                     for label, _temp, _vdd in ok.POINTS for _v, tag in ok.VOS])
        self.assertEqual(table[9:], ["`typ`", "`wcs`", "`bcs`"])

    def test_row_missing_from_either_record_is_named_not_dropped(self):
        self.write(self.old, self.OLD_HEADER, self.legacy_rows(6.679, 1.047278, "0.000394", drop_tag="neg"))
        self.write(self.new, "corner_label,point_corner,vos_tag,hbt_section,mos_section,res_section,msense_w,temp_c,vdd_v,status,"
                             "fb_op_v,sns1_op_v,sns1_amp_op_v,sns2_op_v,vref_op_v,loop_err_v,vos_op_v,vos_v",
                    self.adapter_rows(6.7, 1.048814, "1.649819e-04", drop_label="bcs"))
        text = self.compare()
        self.assertEqual(re.findall(r"(?m)^\| `(\w+)` \| \w+ \| missing \| PASS \|", text),
                         ["typ_vosneg", "wcs_vosneg"])
        self.assertEqual(re.findall(r"(?m)^\| `(\w+)` \| \w+ \| PASS \| missing \|", text),
                         ["bcs_vos0", "bcs_vospos"])
        self.assertIn("| `bcs_vosneg` | - | missing | missing |", text)
        self.assertIn("| `typ` | incomplete | 6.7000 | | |", text)
        self.assertIn("| `bcs` | incomplete | incomplete | | |", text)

    def test_failed_or_rejected_solve_is_reported_as_such(self):
        self.write(self.old, self.OLD_HEADER, self.legacy_rows(6.679, 1.047278, "0.000394", failed_tag="pos"))
        self.write(self.new, "corner_label,point_corner,vos_tag,hbt_section,mos_section,res_section,msense_w,temp_c,vdd_v,status,"
                             "fb_op_v,sns1_op_v,sns1_amp_op_v,sns2_op_v,vref_op_v,loop_err_v,vos_op_v,vos_v",
                    self.adapter_rows(6.7, 1.048814, "1.649819e-04"))
        text = self.compare()
        self.assertEqual(text.count("| `typ` | pos:FAIL | 6.7000 | | |"), 1)
        self.assertIn("| `typ_vospos` | pos | FAIL | PASS |", text)

    NEW_HEADER = ("corner_label,point_corner,vos_tag,hbt_section,mos_section,res_section,msense_w,"
                  "temp_c,vdd_v,status,fb_op_v,sns1_op_v,sns1_amp_op_v,sns2_op_v,vref_op_v,"
                  "loop_err_v,vos_op_v,vos_v")

    def test_adapter_generated_failed_row_is_reported_without_a_drift(self):
        failed = fixture_corner("hbt_typ", 3.30, 27, 0.005, status="error")
        failed.update(corner_id="typ_vospos/3.300V/27C/params:vos=0.005", process="typ_vospos",
                      measurements=[])
        names = self.NEW_HEADER.split(",")[10:]
        extra = {col: {"typ_vospos": value} for col, value in
                 (("point_corner", "typ"), ("vos_tag", "pos"), ("hbt_section", "h"),
                  ("mos_section", "m"), ("res_section", "r"))}
        rows, _ = kse.build_csv(fixture_report([failed]),
                                {"extra_columns": extra, "pass_requires": ["vref_op_v"]}, names)
        self.assertEqual(rows[0]["vref_op_v"], "")
        table = self.adapter_rows(6.7, 1.048814, "1.649819e-04")
        columns = self.NEW_HEADER.split(",")
        table[1] = [str(rows[0].get(c, "")) for c in columns]
        self.write(self.old, self.OLD_HEADER, self.legacy_rows(6.679, 1.047278, "0.000394"))
        self.write(self.new, self.NEW_HEADER, table)
        text = self.compare()
        self.assertIn(f"| `typ_vospos` | pos | PASS | {rows[0]['status']} | 1.080673 | - | - | "
                      "3.940e-04 | - |", text)
        self.assertIn(f"| `typ` | 6.6790 | pos:{rows[0]['status']} | | |", text)

    def test_changed_conditions_under_the_same_label_get_no_drift(self):
        for column, value in (("temp_c", "125"), ("vdd_v", "3.63"), ("vos_v", "0.010"),
                              ("mos_section", "other")):
            with self.subTest(column=column):
                table = self.adapter_rows(6.7, 1.048814, "1.649819e-04")
                table[1][self.NEW_HEADER.split(",").index(column)] = value
                self.write(self.old, self.OLD_HEADER, self.legacy_rows(6.679, 1.047278, "0.000394"))
                self.write(self.new, self.NEW_HEADER, table)
                text = self.compare()
                self.assertRegex(text, r"(?m)^\| `typ_vospos` \|.*\| conditions differ \|")
                self.assertIn("| conditions differ | |", text)


class OsdiRepointTests(unittest.TestCase):
    def test_runner_osdi_root_moves_to_the_local_pdk_root(self):
        card = "  pre_osdi /opt/pdk/ihp-sg13g2/libs.tech/ngspice/osdi/psp103.osdi\n"
        self.assertEqual(fbr.repoint_body(card, "/opt/pdk", "/host/pdk"),
                         card.replace("/opt/pdk", "/host/pdk"))
        self.assertEqual(fbr.repoint_body(card, "/elsewhere", "/host/pdk"), card)

    def test_snapshot_of_a_fixed_deck_is_pdk_root_relative(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "body.spice").write_text("pre_osdi /opt/osdi-root/p/a.osdi\n")
        (tmp / "deck.cir").write_text(".include /job/inputs/netlist.cir\n")
        (tmp / "r.json").write_text(json.dumps(
            {"corners": [{"corner_id": "c", "artifacts": {"deck": str(tmp / "deck.cir")}}]}))
        root = tmp / "local-pdk"
        body = tmp / "fixed-body.spice"
        body.write_text(fbr.repoint_body((tmp / "body.spice").read_text(), "/opt/pdk", str(root),
                                         "/opt/osdi-root"))
        out = fbr.fixup(tmp / "r.json", body, "/opt/pdk", str(root), tmp / "fixed", "/opt/osdi-root")
        lines = kse.inline_deck(Path(out["corners"][0]["artifacts"]["deck"]), str(root))
        self.assertIn("pre_osdi ${PDK_ROOT}/p/a.osdi", lines)


if __name__ == "__main__":
    unittest.main()
