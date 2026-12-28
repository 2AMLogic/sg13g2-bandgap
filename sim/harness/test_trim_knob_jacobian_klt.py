#!/usr/bin/env python3
"""Self-test of sim/harness/trim_knob_jacobian_klt.py (issue #975). Stdlib
only: no simulator, no PDK -- tiny temp-dir fixtures and in-memory reports,
plus the committed legacy record as the oracle for the ported Jacobian
analysis."""

from __future__ import annotations

import argparse
import contextlib
import csv
import fcntl
import io
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import klt_corner_bundle as bundle  # noqa: E402
import submission_identity as si  # noqa: E402
import trim_knob_jacobian_klt as kj  # noqa: E402
from test_evidence_store import FakeStore  # noqa: E402

HARNESS_DIR = Path(__file__).resolve().parent
SIM_DIR = HARNESS_DIR.parent
REPO_ROOT = SIM_DIR.parent
EXP_DIR = SIM_DIR / "trim-knob-jacobian"
LEGACY_RECORD = EXP_DIR / "records" / "20261002-131827-d770c09a"
RUNNER = EXP_DIR / "run_klt_sim.sh"
SEED_CSV = SIM_DIR / "closed-loop-startup" / "records" / "20261118-082945-3e600d97.csv"

MEASUREMENTS = dict(fb_v=2.0, sns1_v=0.7082, sns2_v=0.7080, vref_v=1.0, det_v=0.01,
                    vbeq3_v=0.7088, i_mkfb_a=1e-13)


def corner(label: str, family: str, knob: str, temp: int, vdd: float = 3.30,
           status: str = "pass", **meas) -> dict:
    """One `klt sim` corner as the batch runner reports it (HBT section as the
    process, the supply axis native, the `corners.params` echo)."""
    base = dict(MEASUREMENTS)
    base.update(meas)
    return {
        "corner_id": f"{bundle.CORNER_SECTIONS[label][0]}/{vdd:.3f}V/{temp}C/params:x",
        "process": bundle.CORNER_SECTIONS[label][0],
        "temperature_c": temp,
        "supply_v": {"Vvdd": vdd},
        "status": status,
        "params": _params(family, knob),
        "measurements": [{"name": k, "value": v} for k, v in base.items()],
    }


def _params(family: str, knob: str) -> dict:
    rows = kj.knob_param_rows(family)
    index = kj.FAMILIES[family].index(knob)
    return {k: v[index] for k, v in rows.items()}


def report(corners: list[dict], status: str = "pass") -> dict:
    return {"status": status, "corners": corners, "passed": sum(c["status"] == "pass" for c in corners),
            "failed": sum(c["status"] == "fail" for c in corners),
            "errored": sum(c["status"] == "error" for c in corners), "corner_count": len(corners)}


def bind(work: Path, sid: str, seed_csv: Path = SEED_CSV) -> str:
    """Commit a real submission identity for one shard's report, as the runner
    does around its fleet submission; returns the report's file name."""
    body = work / f"body-{sid}.spice"
    body.write_text(f"* {sid}\n")
    request = work / f"request-{sid}.json"
    request.write_text(json.dumps({"netlist": str(body)}))
    rep = work / f"report-{sid}.json"
    si.begin(request, rep, [seed_csv], {})
    rep.write_text("{}")
    si.commit(rep)
    return rep.name


def shard_report(sid: str, corners: list[dict]) -> dict:
    """One shard's report, stamped with the digest of the body `bind` submits."""
    data = report(corners)
    data["environment"] = {"netlist_sha256": hashlib.sha256(f"* {sid}\n".encode()).hexdigest()}
    return data


def bound_report(work: Path, seed_csv: Path = SEED_CSV) -> Path:
    """A report carrying `merge`'s seed binding and nothing else."""
    path = work / "bound-report.json"
    path.write_text(json.dumps({"nodeset_seed": {"name": seed_csv.name,
                                                 "sha256": si.sha256_file(seed_csv)}}))
    return path


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


class GridTests(unittest.TestCase):
    def test_grid_is_the_legacy_405_points(self):
        pts = kj.expected_points()
        self.assertEqual(len(pts), 5 * 3 * 3 * 9)
        self.assertEqual(len(set(pts)), len(pts))
        self.assertEqual(pts[0], "typ_base_-40c_2.97v")
        self.assertIn("typ_a_lo_27c_3.30v", pts)
        self.assertIn("fs_d_2_125c_3.63v", pts)
        # the legacy record's own corner ids, as a set
        legacy = {(r["corner_label"] + "_" + r["temp_c"] + "c_" + r["vdd_v"] + "v")
                  for r in read_csv(LEGACY_RECORD.with_suffix(".csv"))}
        self.assertEqual(set(pts), legacy)

    def test_shard_ids_unique_and_two_families_per_process(self):
        ids = [kj.shard_id(l, f) for l in kj.shard_plan() for f in kj.FAMILIES]
        self.assertEqual(len(ids), 10)
        self.assertEqual(len(set(ids)), 10)
        self.assertEqual(kj.shard_id("typ", "main"), "typ-main")
        self.assertEqual(kj.shard_id("fs", "b"), "fs-b")
        self.assertEqual(kj.shard_plan(), ["typ", "bcs", "wcs", "sf", "fs"])

    def test_knob_rows_zip_to_the_legacy_settings(self):
        main = kj.knob_param_rows("main")
        self.assertEqual(list(main), ["trim_code", "gctat", "ggain"])
        self.assertEqual(main["trim_code"], [128, 120, 136, 128, 128, 128, 128])
        self.assertEqual(main["gctat"], [0, 0, 0, 4.164e-7, 8.328e-7, 0, 0])
        self.assertEqual(main["ggain"], [0, 0, 0, 0, 0, 2.765e-7, 5.530e-7])
        self.assertEqual(kj.knob_param_rows("b"), {"r2t_l": [4.42e-6, 8.84e-6]})

    def test_params_echo_names_exactly_one_knob(self):
        for family, knobs in kj.FAMILIES.items():
            for knob in knobs:
                self.assertEqual(kj.knob_of(family, _params(family, knob)), knob)
        with self.assertRaises(SystemExit):
            kj.knob_of("main", {"trim_code": 100, "gctat": 0, "ggain": 0})
        with self.assertRaises(SystemExit):
            kj.knob_of("b", {})
        with self.assertRaises(SystemExit):
            kj.knob_of("main", {})

    def test_split_label(self):
        self.assertEqual(kj.split_label("typ_a_lo"), ("typ", "a_lo"))
        for bad in ("typ", "typ_x_1", "typa_lo", "typ_base_"):
            with self.assertRaises(SystemExit):
                kj.split_label(bad)


class BodyTemplateTests(unittest.TestCase):
    """The committed body carries the design's own cards: the resized
    amplifier (the point of issue #975), the core and the ladder."""

    def cards(self, path: Path) -> list[str]:
        return [l for l in path.read_text().splitlines() if l.startswith("X") or l.startswith("RS")]

    def test_amplifier_is_the_resized_one_and_matches_the_design(self):
        body = (EXP_DIR / "testbench" / "trim_knob_jacobian.body.spice.tmpl").read_text()
        design = [l for l in (REPO_ROOT / "design/netlist/bandgap_amp.spice").read_text().splitlines()
                  if l.startswith("X")]
        wired = [l.replace(" in_p ", " sns2 ").replace(" in_n ", " sns1 ").replace(" out ", " fb ")
                 .replace("XMTAIL tail out ", "XMTAIL tail fb ") for l in design]
        body_amp = [l for l in body.splitlines() if l.startswith(("XMTAIL", "XMP", "XMN"))]
        self.assertEqual(body_amp, wired)
        self.assertEqual(len(body_amp), 9)
        for card in body_amp:
            if card.startswith("XMN"):
                self.assertIn("w=40u l=4u", card)
        self.assertNotIn("sg13_hv_nmos w=10u l=1u ng=1 m=1\nXMN", body)

    def test_core_and_ladder_match_the_design(self):
        body = (EXP_DIR / "testbench" / "trim_knob_jacobian.body.spice.tmpl").read_text()
        trim = self.cards(REPO_ROOT / "design/netlist/bandgap_trim.spice")
        self.assertEqual([l for l in body.splitlines() if l.startswith(("XRU", "RS"))], trim)
        self.assertEqual(len(trim), 255 + 8)
        core = [l for l in (REPO_ROOT / "design/netlist/bandgap_core.spice").read_text().splitlines()
                if l.startswith("X") and not l.startswith("XRU")]
        body_core = [l for l in body.splitlines() if l.startswith("X") and not l.startswith(
            ("XRU", "RS", "XMTAIL", "XMP", "XMN", "XRPU", "XMSENSE", "XMKFB"))]
        # the committed XR2 card sits behind the R2_BRANCH token
        self.assertEqual([l for l in core if not l.startswith("XR2 ")], body_core)
        self.assertIn(kj.R2_AS_BUILT, core)
        self.assertIn(".param trim_code=128", body)  # hoisted: corners.params is top-level only
        self.assertNotIn(".param trim_code=128\n.ends", body)
        for token in ("@@OSDI_DIR@@", "@@VDD@@", "@@MSENSE_W@@", "@@FB_SEED@@", "@@R2_BRANCH@@",
                      "@@KNOB_B_PARAM@@"):
            self.assertIn(token, body)
        # a token named in prose would be substituted there too -- the
        # structural ones must appear on a line of their own only
        self.assertEqual([l for l in body.splitlines() if "@@R2_BRANCH@@" in l], ["@@R2_BRANCH@@"])
        self.assertEqual([l for l in body.splitlines() if "@@KNOB_B_PARAM@@" in l], ["@@KNOB_B_PARAM@@"])


class BodyTextTests(unittest.TestCase):
    SEEDS = {("typ", "27", "3.30"): dict(fb_final_v="2.1", sns1_final_v="0.708",
                                         sns2_final_v="0.708", vref_final_v="1.048")}

    def test_unfilled_placeholder_refused(self):
        with self.assertRaises(SystemExit):
            kj.body_text("@@NOPE@@ @@FB_SEED@@", "/o", "typ", "10u", self.SEEDS, "s.csv", "main")

    def test_missing_seed_row_refused(self):
        with self.assertRaises(SystemExit):
            kj.body_text("@@FB_SEED@@", "/o", "typ", "10u", {}, "s.csv", "main")

    def test_families_render_the_r2_branch(self):
        tmpl = "@@R2_BRANCH@@\n@@KNOB_B_PARAM@@\n@@VDD@@ @@MSENSE_W@@ @@OSDI_DIR@@/x @@FB_SEED@@\n"
        main = kj.body_text(tmpl, "/o", "typ", "10u", self.SEEDS, "s.csv", "main")
        self.assertEqual(main, f"{kj.R2_AS_BUILT}\n{kj.KNOB_B_INACTIVE}\n3.30 10u /o/x 2.1\n")
        b = kj.body_text(tmpl, "/o", "typ", "10u", self.SEEDS, "s.csv", "b")
        self.assertEqual(b, f"{kj.R2_SERIES}\n.param r2t_l=4.42u\n3.30 10u /o/x 2.1\n")
        self.assertIn("w=2u l=82.7u", kj.R2_SERIES)  # R2 itself is never re-sized
        self.assertIn("l={r2t_l}", kj.R2_SERIES)

    def test_committed_template_renders_for_every_variant(self):
        tmpl = (EXP_DIR / "testbench" / "trim_knob_jacobian.body.spice.tmpl").read_text()
        seeds = kj.load_seeds(SEED_CSV)
        for label in kj.shard_plan():
            for family in kj.FAMILIES:
                text = kj.body_text(tmpl, "/opt/osdi", label, "10u", seeds, str(SEED_CSV), family)
                self.assertNotIn("@@", text)
                self.assertIn("Vvdd vdd 0 dc 3.30\n", text)   # the seed row's supply; the request alters it
                self.assertIn(f"v(vref)={seeds[(label, '27', '3.30')]['vref_final_v']}", text)
                xmn = [l for l in text.splitlines() if l.startswith("XMN")]
                self.assertEqual(len(xmn), 4, (label, family))
                self.assertTrue(all("w=40u l=4u" in l for l in xmn), (label, family))


class PrepareTests(unittest.TestCase):
    BODY_TMPL = ("* body\n.control\npre_osdi @@OSDI_DIR@@/psp103.osdi\n.endc\n"
                 ".nodeset v(fb)=@@FB_SEED@@ v(sns1)=@@SNS1_SEED@@ v(sns2)=@@SNS2_SEED@@ "
                 "v(vref)=@@VREF_SEED@@\nVvdd vdd 0 dc @@VDD@@\n@@KNOB_B_PARAM@@\n@@R2_BRANCH@@\n"
                 "XMSENSE det sns1 vss vss sg13_hv_nmos w=@@MSENSE_W@@ l=0.5u\n")
    REQUEST_TMPL = json.dumps({
        "_comment": "prepare fixture", "engine": "ngspice", "netlist": "@@BODY@@",
        "netlist_source": "schematic", "models": {"lib": "@@CORNER_BUNDLE@@"},
        "corners": {"process": ["typ"], "temperature_c": [27],
                    "params": {"trim_code": [128], "gctat": [0], "ggain": [0]}},
        "analysis": {"kind": "op", "args": ""},
        "measurements": [{"name": "vref_v", "expr": "v(vref)"}],
        "options": {"timeout_s": 900, "keep_artifacts": True},
    }, indent=2) + "\n"
    PDK = "ihp-sg13g2"
    BATCH = ("--pdk", PDK, "--batch-pdk-root", "/submit/pdk",
             "--batch-osdi-root", "/opt/pdk", "--provision", "/prov.sh")
    LOCAL = ("--osdi-dir", "/host/osdi", "--bundle", "/host/sg13g2_corners.lib")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        (self.work / "body.tmpl").write_text(self.BODY_TMPL)
        (self.work / "request.tmpl").write_text(self.REQUEST_TMPL)
        self.seed_csv = self.work / "s.csv"
        with self.seed_csv.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["corner_label", "temp_c", "vdd_v", "status", "fb_final_v",
                        "sns1_final_v", "sns2_final_v", "vref_final_v"])
            for label in kj.shard_plan():
                w.writerow([label, "27", "3.30", "PASS", "2", "0.7", "0.7", "1.05"])

    def prepare(self, *flags: str) -> None:
        rc = kj.main(["prepare", *flags,
                      "--request-template", str(self.work / "request.tmpl"),
                      "--body-template", str(self.work / "body.tmpl"),
                      "--work", str(self.work), "--seed-csv", str(self.seed_csv),
                      "--msense-w", "10u"])
        self.assertEqual(rc, 0)

    def request(self, name: str) -> dict:
        return json.loads((self.work / name).read_text())

    def lib_cards(self, label: str) -> str:
        models = f"/submit/pdk/{self.PDK}/libs.tech/ngspice/models"
        _hbt, mos, res = bundle.CORNER_SECTIONS[label]
        return (f'.lib "{models}/cornerMOShv.lib" {mos}\n'
                f'.lib "{models}/cornerRES.lib" {res}\n')

    def test_sanity_is_the_base_knob_on_the_host(self):
        self.prepare("--mode", "sanity", *self.LOCAL)
        body = (self.work / "body.spice").read_text()
        self.assertIn("pre_osdi /host/osdi/psp103.osdi\n", body)
        self.assertIn(kj.R2_AS_BUILT + "\n", body)
        self.assertNotIn(".lib ", body)
        req = self.request("request.json")
        self.assertEqual(req["corners"], {"process": ["typ"], "temperature_c": [27],
                                          "supply_v": {"Vvdd": [3.30]},
                                          "params": {"trim_code": [128], "gctat": [0], "ggain": [0]}})
        self.assertNotIn("backend", req)
        self.assertNotIn("batch", req)
        self.assertFalse((self.work / "body-sanity-batch.spice").exists())

    def test_sanity_batch_is_the_fleet_shape_and_shares_the_grid_writer(self):
        self.prepare("--mode", "batch", *self.BATCH)
        self.prepare("--mode", "sanity", "--sanity-backend", "batch", *self.BATCH)
        sid = kj.shard_id("typ", "main")
        self.assertEqual((self.work / "body-sanity-batch.spice").read_bytes(),
                         (self.work / f"body-{sid}.spice").read_bytes())
        sanity_text = (self.work / "request.json").read_text()
        sanity, grid = self.request("request.json"), self.request(f"request-{sid}.json")
        self.assertEqual(sanity["backend"], "batch")
        self.assertEqual(sanity["corners"], {"process": ["hbt_typ"], "temperature_c": [27],
                                             "supply_v": {"Vvdd": [3.30]},
                                             "params": {"trim_code": [128], "gctat": [0], "ggain": [0]}})
        self.assertEqual(grid["corners"]["params"], kj.knob_param_rows("main"))
        self.assertEqual(sanity["batch"], {"provision_script_path": "/prov.sh",
                                           "job_timeout_s": kj.JOB_TIMEOUT_S})
        self.assertFalse((self.work / "body.spice").exists())
        # the bytes, which the parsed dicts above cannot see: the anchor point's
        # base knob as the template spells it (integers), the grid's rows as
        # `knob_param_rows` renders them (floats)
        self.assertIn('"trim_code": [\n        128\n      ]', sanity_text)
        self.assertIn('"trim_code": [\n        128.0,\n        120.0,\n',
                      (self.work / f"request-{sid}.json").read_text())

    def test_fleet_sanity_request_is_written_once(self):
        """The writer serializes the anchor point's own axes in its only write:
        no grid-shaped request ever sits at the sanity filename, and an
        interruption leaves nothing half-done for `klt sim` to pick up."""
        written: list[str] = []
        write_text = Path.write_text

        def spy(path: Path, data: str, *args, **kwargs):
            written.append(path.name)
            return write_text(path, data, *args, **kwargs)

        with mock.patch.object(Path, "write_text", spy):
            self.prepare("--mode", "sanity", "--sanity-backend", "batch", *self.BATCH)
        self.assertEqual(written, ["body-sanity-batch.spice", "request.json"])
        self.assertEqual(self.request("request.json")["corners"]["temperature_c"], [27])

    def test_batch_is_ten_shards_sweeping_temperature_and_supply_natively(self):
        self.prepare("--mode", "batch", *self.BATCH)
        sids = [kj.shard_id(l, f) for l in kj.shard_plan() for f in kj.FAMILIES]
        self.assertEqual(len(sids), 10)
        self.assertEqual(sorted(p.name for p in self.work.glob("request-*.json")),
                         sorted(f"request-{s}.json" for s in sids))
        self.assertEqual(sorted(p.name for p in self.work.glob("body-*.spice")),
                         sorted(f"body-{s}.spice" for s in sids))
        rows = [line.split("\t") for line in (self.work / "manifest.tsv").read_text().splitlines()]
        self.assertEqual([r[0] for r in rows], sids)
        for row in rows:
            sid, label, family, req, _rep, _art, _body, _fixed, _decks, _knobs = row
            self.assertEqual(row, [sid, label, family, f"request-{sid}.json",
                                   f"report-{sid}.json", f"artifacts-{sid}",
                                   f"body-fixed-{sid}.spice", f"report-{sid}-fixed.json",
                                   f"decks-fixed-{sid}", ",".join(kj.FAMILIES[family])])
            text = (self.work / f"body-{sid}.spice").read_text()
            self.assertIn(f"pre_osdi /opt/pdk/{self.PDK}/libs.tech/ngspice/osdi/psp103.osdi\n", text)
            self.assertIn("Vvdd vdd 0 dc 3.30\n", text)
            self.assertTrue(text.endswith(self.lib_cards(label)), sid)
            if family == "b":
                self.assertIn(kj.R2_SERIES + "\n", text)
                self.assertIn(".param r2t_l=4.42u\n", text)
            else:
                self.assertIn(kj.R2_AS_BUILT + "\n", text)
            r = self.request(req)
            self.assertEqual(r["netlist"], str(self.work / f"body-{sid}.spice"))
            self.assertEqual(r["backend"], "batch")
            self.assertEqual(r["models"], {"pdk": self.PDK,
                                           "lib": "libs.tech/ngspice/models/cornerHBT.lib"})
            self.assertEqual(r["corners"], {"process": [bundle.CORNER_SECTIONS[label][0]],
                                            "temperature_c": list(kj.TEMPS),
                                            "supply_v": {"Vvdd": list(kj.VDDS)},
                                            "params": kj.knob_param_rows(family)})
            self.assertEqual(r["batch"], {"provision_script_path": "/prov.sh",
                                          "job_timeout_s": kj.JOB_TIMEOUT_S})
        self.assertEqual(json.loads((self.work / "expected-grid.json").read_text()),
                         {"points": kj.expected_points()})

    def test_unknown_token_in_provision_path_refused(self):
        with self.assertRaisesRegex(SystemExit, "request template.*@@PROV_TYPO@@"):
            self.prepare("--mode", "batch", *self.BATCH[:-1], "/tmp/@@PROV_TYPO@@/provision.sh")
        self.assertFalse(list(self.work.glob("request*.json")))


class MergeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.expected = self.work / "expected.json"
        self.expected.write_text(json.dumps({"points": kj.expected_points()}))

    def write_shards(self, skip: set | None = None, mutate=None) -> Path:
        rows = []
        for label in kj.shard_plan():
            for family in kj.FAMILIES:
                sid = kj.shard_id(label, family)
                if skip and (label, family) in skip:
                    continue
                corners = [corner(label, family, knob, temp, vdd)
                           for temp in kj.TEMPS for vdd in kj.VDDS for knob in kj.FAMILIES[family]]
                if mutate:
                    mutate(label, family, corners)
                (self.work / f"report-{sid}-fixed.json").write_text(
                    json.dumps(shard_report(sid, corners)) + "\n")
                rows.append("\t".join([sid, label, family, "r", bind(self.work, sid), "a",
                                       "b", f"report-{sid}-fixed.json", "d", "k"]))
        manifest = self.work / "manifest.tsv"
        manifest.write_text("\n".join(rows) + "\n")
        return manifest

    def merge(self, manifest: Path) -> dict:
        out = self.work / "merged.json"
        kj.main(["merge", "--manifest", str(manifest), "--work", str(self.work),
                 "--expect-grid", str(self.expected), "-o", str(out)])
        return json.loads(out.read_text())

    def test_full_grid_merges_with_knob_labels_and_supply(self):
        merged = self.merge(self.write_shards())
        self.assertEqual(merged["status"], "pass")
        self.assertEqual(merged["grid"]["complete"], True)
        ids = [f"{c['process']}_{c['temperature_c']:g}c_{next(iter(c['supply_v'].values())):.2f}v"
               for c in merged["corners"]]
        self.assertEqual(ids, kj.expected_points())
        c0 = merged["corners"][0]
        self.assertTrue(c0["corner_id"].startswith("typ_base/2.970V/-40C/params:"), c0["corner_id"])
        self.assertEqual(c0["supply_v"], {"Vvdd": 2.97})
        b = next(c for c in merged["corners"] if c["process"] == "wcs_b_2")
        self.assertEqual(b["params"], {"r2t_l": 8.84e-06})

    def test_missing_shard_is_refused(self):
        skip = {("sf", "b")}
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.merge(self.write_shards(skip=skip))
        self.assertFalse((self.work / "merged.json").exists())

    def test_a_shard_from_another_process_is_refused(self):
        def mutate(label, family, corners):
            if label == "wcs" and family == "main":
                for c in corners:
                    c["process"] = "hbt_typ"
                    c["corner_id"] = "hbt_typ" + c["corner_id"][c["corner_id"].find("/"):]
        with self.assertRaisesRegex(SystemExit, "not the dispatched hbt_wcs"):
            self.merge(self.write_shards(mutate=mutate))
        self.assertFalse((self.work / "merged.json").exists())

    def test_a_typ_response_in_the_fs_slot_is_refused(self):
        # typ, fs and sf share hbt_typ: only the submitted body tells them apart
        manifest = self.write_shards()
        shutil.copy(self.work / "report-typ-main-fixed.json", self.work / "report-fs-main-fixed.json")
        with self.assertRaisesRegex(SystemExit, "not this shard's measurements"):
            self.merge(manifest)
        self.assertFalse((self.work / "merged.json").exists())

    def test_a_report_without_a_body_digest_is_refused(self):
        manifest = self.write_shards()
        path = self.work / "report-typ-main-fixed.json"
        data = json.loads(path.read_text())
        del data["environment"]
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(SystemExit, "netlist_sha256 None"):
            self.merge(manifest)

    def test_a_rail_or_axis_off_the_requested_grid_is_refused(self):
        for key, value in (("supply_v", {"Vvdd": 3.304}), ("supply_v", {"Vmkfb": 2.97}),
                           ("supply_v", {}), ("temperature_c", 27.4)):
            def mutate(label, family, corners):
                if label == "bcs" and family == "main":
                    corners[0][key] = value
            with self.subTest(key=key, value=value):
                with self.assertRaisesRegex(SystemExit, "not a requested point"):
                    self.merge(self.write_shards(mutate=mutate))
                self.assertFalse((self.work / "merged.json").exists())

    def test_echo_naming_no_knob_is_refused(self):
        def mutate(label, family, corners):
            if label == "bcs" and family == "main":
                corners[0]["params"] = {"trim_code": 100, "gctat": 0, "ggain": 0}
        with self.assertRaises(SystemExit):
            self.merge(self.write_shards(mutate=mutate))


class EnrichTests(unittest.TestCase):
    def run_enrich(self, corners):
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d, "in.json"), Path(d, "out.json")
            src.write_text(json.dumps({"corners": corners}))
            args = type("A", (), {"report": str(src), "output": str(out)})
            kj.enrich(args)
            return json.loads(out.read_text())

    def test_pass_adds_dvsns_and_keeps_the_verdict(self):
        c = corner("typ", "main", "base", 27)
        c["process"] = "typ_base"
        c["supply_v"] = {"Vvdd": 3.30}
        rep = self.run_enrich([c])
        names = [m["name"] for m in rep["corners"][0]["measurements"]]
        self.assertIn("dvsns_v", names)
        self.assertEqual(rep["corners"][0]["status"], "pass")
        self.assertEqual(rep["status"], "pass")

    def test_closed_loop_failure_is_regraded(self):
        c = corner("typ", "main", "base", 27, sns1_v=0.75, sns2_v=0.70)
        c["process"] = "typ_base"
        c["supply_v"] = {"Vvdd": 3.30}
        rep = self.run_enrich([c])
        self.assertEqual(rep["corners"][0]["status"], "fail")
        self.assertEqual(rep["corners"][0]["diagnostics"][0]["code"], "closed_loop_verdict")
        self.assertEqual(rep["failed"], 1)

    def test_label_that_is_not_a_knob_point_is_refused(self):
        c = corner("typ", "main", "base", 27)
        c["process"] = "typ_nope"
        with self.assertRaises(SystemExit):
            self.run_enrich([c])


class SpecTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.spec = self.work / "spec.json"
        self.spec.write_text(json.dumps({
            "Netlist provenance": "`@@SEED_RECORD@@` @ `@@SEED_GIT_SHA@@` ran @@SEED_AMP_GEOMETRY@@",
            "extra_columns": {"hbt_section": {"typ": "hbt_typ", "bcs": "hbt_bcs"},
                              "msense_w": {}, "knob_id": {}},
        }))
        self.out = self.work / "out.json"
        self.report = bound_report(self.work)

    def expand(self) -> dict:
        return kj.expand_spec(json.loads(self.spec.read_text()),
                              json.loads(self.report.read_text()), REPO_ROOT, "10u")

    def test_columns_expand_over_the_nine_knobs(self):
        data = self.expand()
        extra = data["extra_columns"]
        self.assertEqual(list(extra), ["hbt_section", "msense_w", "knob_id", "trim_code",
                                       "r2_trim_l", "gctat_gm", "ggain_gm"])
        self.assertEqual(len(extra["hbt_section"]), 2 * 9)
        self.assertEqual(extra["hbt_section"]["bcs_b_2"], "hbt_bcs")
        self.assertEqual(extra["knob_id"]["typ_b_2"], "b_2")
        self.assertEqual(extra["trim_code"]["typ_a_lo"], "120")
        self.assertEqual(extra["r2_trim_l"]["typ_base"], "none")
        self.assertEqual(extra["r2_trim_l"]["typ_b_2"], "8.84u")
        self.assertEqual(extra["gctat_gm"]["typ_c_1"], "4.164e-7")
        self.assertEqual(extra["ggain_gm"]["typ_d_2"], "5.530e-7")
        self.assertEqual(extra["msense_w"]["typ_base"], "10u")
        text = data["Netlist provenance"]
        self.assertIn(f"`{SEED_CSV.name}`", text)
        self.assertIn("XMN1-XMN4 w=10u l=1u", text)   # the seed record simulated the PRE-resize amp
        self.assertNotIn("@@", text)

    def test_seed_relation_is_derived_from_the_geometry(self):
        self.assertIn("same XMN geometry", kj.seed_relation(REPO_ROOT, "XMN1-XMN4 w=40u l=4u"))
        self.assertIn("NOT this record's DUT", kj.seed_relation(REPO_ROOT, "XMN1-XMN4 w=10u l=1u"))

    def test_seed_binding_is_required_and_checked_against_the_committed_file(self):
        self.assertEqual(kj.bound_seed_csv(REPO_ROOT, json.loads(self.report.read_text())),
                         SEED_CSV.resolve())
        for bad in ({}, {"nodeset_seed": {"name": SEED_CSV.name, "sha256": "0" * 64}}):
            with self.assertRaises(SystemExit):
                kj.bound_seed_csv(REPO_ROOT, bad)

    def test_unfilled_token_refused(self):
        data = json.loads(self.spec.read_text())
        data["Claim"] = "@@NOT_A_TOKEN@@"
        self.spec.write_text(json.dumps(data))
        with self.assertRaises(SystemExit):
            self.expand()

    def test_xmn_geometry_parsing(self):
        text = ("XMN1 d1 d1 vss vss sg13_hv_nmos w=40u l=4u ng=1 m=1\n" * 4)
        self.assertEqual(kj._xmn_geometry(text, "x"), "XMN1-XMN4 w=40u l=4u")
        with self.assertRaises(SystemExit):
            kj._xmn_geometry(text.replace("w=40u l=4u", "w=10u l=1u", 1), "x")
        with self.assertRaises(SystemExit):
            kj._xmn_geometry("", "x")

    def test_seed_amplifier_at_the_seed_records_commit(self):
        sha = SEED_CSV.stem.rsplit("-", 1)[-1]
        have = subprocess.run(["git", "-C", str(REPO_ROOT), "cat-file", "-e", sha],
                              capture_output=True, check=False)
        if have.returncode != 0:
            self.skipTest("git history not available")
        self.assertEqual(kj.seed_amplifier_geometry(REPO_ROOT, SEED_CSV), "XMN1-XMN4 w=10u l=1u")
        with self.assertRaises(SystemExit):
            kj.seed_amplifier_geometry(REPO_ROOT, SEED_CSV.with_name("20261118-082945-0000000.csv"))


class JacobianTests(unittest.TestCase):
    def run_jacobian(self, rows: list[dict]) -> list[dict]:
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d, "in.csv"), Path(d, "out.csv")
            with src.open("w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            args = type("A", (), {"csv": str(src), "output": str(out)})
            with contextlib.redirect_stdout(io.StringIO()):
                kj.jacobian(args)
            return read_csv(out)

    def test_port_reproduces_the_legacy_digest_byte_for_byte(self):
        """The awk block of run_knob_jacobian.sh, ported: the legacy record's
        own rows give back its committed -jacobian.csv exactly -- cell
        formats (c_ratio %.6f beside c_ratio_2x %.4f), gate verdicts and all."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "jacobian.csv")
            with contextlib.redirect_stdout(io.StringIO()):
                kj.main(["jacobian", str(LEGACY_RECORD.with_suffix(".csv")), "-o", str(out)])
            self.assertEqual(out.read_bytes(),
                             LEGACY_RECORD.with_name(LEGACY_RECORD.name + "-jacobian.csv").read_bytes())
        digest = read_csv(LEGACY_RECORD.with_name(LEGACY_RECORD.name + "-jacobian.csv"))
        self.assertEqual({r["group_status"] for r in digest}, {"PASS"})
        self.assertEqual(len(digest), 15)

    def synthetic_rows(self) -> list[dict]:
        """45 PASS rows of one (typ, 3.30 V) group whose columns hit the
        legacy record's typ/3.30 V ratios exactly: the knobs as pure shapes."""
        legacy = [r for r in read_csv(LEGACY_RECORD.with_suffix(".csv"))
                  if r["corner_label"].startswith("typ_") and r["vdd_v"] == "3.30"]
        return [dict(r) for r in legacy]

    def statuses(self, rows: list[dict], **override) -> dict:
        rows = [dict(r) for r in rows]
        for knob, delta in override.items():
            for r in rows:
                if r["corner_label"] == f"typ_{knob}" and r["temp_c"] == "125":
                    r["vref_v"] = f"{float(r['vref_v']) + delta:.6e}"
        return {(r["corner_label"], r["vdd_v"]): r for r in self.run_jacobian(rows)}

    def status(self, **override) -> str:
        return self.statuses(self.synthetic_rows(), **override)[("typ", "3.30")]["group_status"]

    def test_gates_trip_individually(self):
        self.assertEqual(self.status(), "PASS")
        # G1: knob A off the dT/T prediction by more than 5% (ddrift halves)
        self.assertEqual(self.status(a_hi=-0.003), "FAIL")
        # G2: knob B no longer parallel to A (|b_minus_a| > 0.02)
        self.assertEqual(self.status(b_1=0.0005), "FAIL")
        # G3: knob C no longer independent (|c_minus_a| < 0.30)
        self.assertEqual(self.status(c_1=0.002), "FAIL")
        # G3: knob C of the same sign as A
        self.assertEqual(self.status(c_1=0.0035), "FAIL")
        # G3: knob C not linear over 2x (> 10%)
        self.assertEqual(self.status(c_2=-0.0015), "FAIL")
        # G4: knob D no longer level-only (|d_ratio| > 0.05)
        self.assertEqual(self.status(d_1=0.0015), "FAIL")
        # within every threshold: still PASS
        self.assertEqual(self.status(a_hi=-0.0002, b_1=0.0002, c_1=-0.0002, c_2=-0.0003,
                                    d_1=0.0005), "PASS")

    def test_a_disconnected_knob_fails(self):
        for knob in ("a", "b", "c", "d"):
            names = ("a_hi",) if knob == "a" else (f"{knob}_1", f"{knob}_2")
            rows = self.synthetic_rows()
            base = {r["temp_c"]: r["vref_v"] for r in rows if r["corner_label"] == "typ_base"}
            for r in rows:
                if r["corner_label"] in {f"typ_{n}" for n in names}:
                    r["vref_v"] = base[r["temp_c"]]
            self.assertEqual(self.statuses(rows)[("typ", "3.30")]["group_status"], "FAIL", knob)

    def test_zero_c_ratio_fails(self):
        """G3 wants a strictly negative C ratio, not merely a non-positive one."""
        rows = self.synthetic_rows()
        base = {r["temp_c"]: float(r["vref_v"]) for r in rows if r["corner_label"] == "typ_base"}
        for r in rows:
            step = {"typ_c_1": 0.02, "typ_c_2": 0.04}.get(r["corner_label"])
            if step:   # level moves, drift does not: c_ratio = 0
                r["vref_v"] = f"{base[r['temp_c']] + step:.6e}"
        row = self.statuses(rows)[("typ", "3.30")]
        self.assertEqual(float(row["c_ratio"]), 0.0)
        self.assertEqual(row["group_status"], "FAIL")

    def test_incomplete_group_is_zeros_and_fail(self):
        rows = [r for r in self.synthetic_rows() if not (r["corner_label"] == "typ_c_1" and r["temp_c"] == "-40")]
        got = self.run_jacobian(rows)
        row = next(r for r in got if r["corner_label"] == "typ" and r["vdd_v"] == "3.30")
        self.assertEqual(row["group_status"], "FAIL")
        self.assertEqual((row["n_pass"], row["n_grid"]), ("26", "26"))
        self.assertEqual([row[c] for c in kj.JACOBIAN_HEADER[5:]], ["0"] * 29)
        row = next(r for r in got if r["corner_label"] == "typ" and r["vdd_v"] == "2.97")
        self.assertEqual(row["group_status"], "FAIL")
        self.assertEqual((row["n_pass"], row["n_grid"]), ("0", "0"))

    def test_an_off_grid_temperature_does_not_stand_in_for_a_grid_one(self):
        rows = self.synthetic_rows()
        for r in rows:
            if r["corner_label"] == "typ_d_2" and r["temp_c"] == "125" and r["vdd_v"] == "3.30":
                r["temp_c"] = "125.5"
        row = next(r for r in self.run_jacobian(rows) if r["corner_label"] == "typ" and r["vdd_v"] == "3.30")
        self.assertEqual(row["group_status"], "FAIL")
        self.assertEqual([row[c] for c in kj.JACOBIAN_HEADER[5:]], ["0"] * 29)

    def test_failed_point_counts_against_the_group(self):
        rows = self.synthetic_rows()
        for r in rows:
            if r["corner_label"] == "typ_d_2" and r["temp_c"] == "125":
                r["status"] = "FAIL"
        row = next(r for r in self.run_jacobian(rows) if r["corner_label"] == "typ" and r["vdd_v"] == "3.30")
        self.assertEqual((row["n_pass"], row["n_grid"], row["group_status"]), ("26", "27", "FAIL"))


class CompareTests(unittest.TestCase):
    def test_shipped_pair_compares_only_the_complete_groups(self):
        records = EXP_DIR / "records"
        new = records / "20261226-063030-9d6a83d5"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            kj.main(["compare", "--new", f"{new}-jacobian.csv", "--new-record", f"{new}.csv",
                     "--old", f"{LEGACY_RECORD}-jacobian.csv", "--old-record", f"{LEGACY_RECORD}.csv"])
        text = buf.getvalue()
        self.assertIn("Δbase_vref27_v over the 13 comparable groups: +1.2050 … +1.8030 mV", text)
        self.assertIn("fs/2.97 V (25/27), fs/3.30 V (26/27)", text)
        self.assertIn("| fs | 2.97 | 1046.76 | — | — |", text)
        self.assertIn("`20261002-131827-d770c09a` 0, `20261226-063030-9d6a83d5` 3.", text)

    def test_a_missing_row_makes_its_group_incomplete(self):
        rows = [r for r in read_csv(LEGACY_RECORD.with_suffix(".csv"))
                if (r["corner_label"], r["temp_c"], r["vdd_v"]) != ("typ_d_2", "125", "3.30")]
        with tempfile.TemporaryDirectory() as d:
            src, table = Path(d, "new.csv"), Path(d, "new-jacobian.csv")
            with src.open("w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                kj.main(["jacobian", str(src), "-o", str(table)])
                kj.main(["compare", "--new", str(table), "--new-record", str(src),
                         "--old", f"{LEGACY_RECORD}-jacobian.csv",
                         "--old-record", f"{LEGACY_RECORD}.csv"])
        text = buf.getvalue()
        self.assertIn("(no values, no Δ): typ/3.30 V (26/27)", text)
        self.assertIn("Δbase_vref27_v over the 14 comparable groups: +0.0000 … +0.0000 mV", text)

    def test_a_duplicate_row_does_not_stand_in_for_a_missing_one(self):
        source = read_csv(LEGACY_RECORD.with_suffix(".csv"))
        at = {(r["corner_label"], r["temp_c"], r["vdd_v"]): r for r in source}
        replaced = [at[("typ_d_2", "27", "3.30")] if r is at[("typ_d_2", "125", "3.30")] else r
                    for r in source]
        for rows, n_grid in ((replaced, "27"), (source + [at[("typ_d_2", "27", "3.30")]], "28")):
            with tempfile.TemporaryDirectory() as d:
                src, table = Path(d, "new.csv"), Path(d, "new-jacobian.csv")
                with src.open("w", newline="") as fh:
                    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                    w.writeheader()
                    w.writerows(rows)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    kj.main(["jacobian", str(src), "-o", str(table)])
                    kj.main(["compare", "--new", str(table), "--new-record", str(src),
                             "--old", f"{LEGACY_RECORD}-jacobian.csv",
                             "--old-record", f"{LEGACY_RECORD}.csv"])
                group = next(r for r in read_csv(table)
                             if (r["corner_label"], r["vdd_v"]) == ("typ", "3.30"))
            self.assertEqual((group["group_status"], group["n_grid"]), ("FAIL", n_grid))
            self.assertIn("(no values, no Δ): typ/3.30 V", buf.getvalue())
            self.assertIn("Δbase_vref27_v over the 14 comparable groups: +0.0000 … +0.0000 mV",
                          buf.getvalue())

    def test_compare_reports_missing_and_failed_points(self):
        with tempfile.TemporaryDirectory() as d:
            new_csv = Path(d, "new.csv")
            rows = read_csv(LEGACY_RECORD.with_suffix(".csv"))
            rows = [r for r in rows if r["corner_label"] != "typ_d_2"]
            for r in rows:
                if r["corner_label"] == "fs_c_1":
                    r["status"] = "FAIL"
            with new_csv.open("w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                kj.main(["compare", "--new", str(LEGACY_RECORD.with_name(LEGACY_RECORD.name + "-jacobian.csv")),
                         "--new-record", str(new_csv),
                         "--old", str(LEGACY_RECORD.with_name(LEGACY_RECORD.name + "-jacobian.csv")),
                         "--old-record", str(LEGACY_RECORD.with_suffix(".csv"))])
            text = buf.getvalue()
            # typ_d_2 at 3 temperatures x 3 supplies is absent; fs_c_1 (9 points) is FAIL
            self.assertIn("missing from the new record: 9", text)
            self.assertIn("`20261002-131827-d770c09a` 0, `new` 9.", text)
            # ... so typ and fs carry no values, whatever the companion says
            self.assertIn("| typ | 3.30 | 0.333197 | — | — |", text)
            self.assertIn("Δa_ratio over the 9 comparable groups: +0.0000 … +0.0000", text)


class VerifyStoredTests(unittest.TestCase):
    """`verify-stored` is the D2 check a stored record escapes: it must pass
    the resized amplifier and fail the pre-resize one, reading the snapshots
    through `klt artifact get` (stubbed: it writes the files)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.prefix = "sim/trim-knob-jacobian/netlist-snapshots/20260101-000000-abcdef1"
        self.manifest = self.work / "m.manifest.json"
        self.manifest.write_text(json.dumps({"schema_version": 1, "entries": [
            {"name": f"sim/trim-knob-jacobian/netlist-snapshots/20260101-000000-abcdef1/{n}.spice"}
            for n in ("typ_base_27c_3.30v", "typ_b_1_27c_3.30v")]}))
        tmpl = (EXP_DIR / "testbench" / "trim_knob_jacobian.body.spice.tmpl").read_text()
        seeds = kj.load_seeds(SEED_CSV)
        self.body = kj.body_text(tmpl, "/opt/osdi", "typ", "10u", seeds, str(SEED_CSV), "main")

    def fake_get(self, decks: list[str]):
        def run(cmd, **_kw):
            self.assertEqual(cmd[:3], ["klt", "artifact", "get"])
            self.assertEqual(cmd[cmd.index("--prefix") + 1], self.prefix + "/")
            out = Path(cmd[cmd.index("-o") + 1]) / self.prefix
            out.mkdir(parents=True)
            for name, text in zip(("typ_base_27c_3.30v.spice", "typ_b_1_27c_3.30v.spice"), decks):
                (out / name).write_text(text)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return run

    def verify(self, decks: list[str]) -> int:
        args = type("A", (), dict(experiment="trim-knob-jacobian", record_id="20260101-000000-abcdef1",
                                  manifest=str(self.manifest), repo_root=str(REPO_ROOT), dut=None,
                                  klt="klt"))
        with mock.patch.object(kj.subprocess, "run", self.fake_get(decks)), \
                contextlib.redirect_stdout(io.StringIO()):
            return kj.verify_stored(args)

    def test_resized_amplifier_passes_and_the_pre_resize_one_fails(self):
        self.assertEqual(self.verify([self.body, self.body]), 0)
        stale = self.body.replace("sg13_hv_nmos w=40u l=4u", "sg13_hv_nmos w=10u l=1u")
        self.assertNotEqual(stale, self.body)
        self.assertEqual(self.verify([self.body, stale]), 1)
        # a dropped device is a mismatch too
        self.assertEqual(self.verify([self.body, self.body.replace("XMN4 pn", "* XMN4 pn")]), 1)

    def test_amp_geometry_readback(self):
        dut_signature, _resolve, spice_instances = kj._checker()
        devices = spice_instances(self.body)
        text = (REPO_ROOT / "design/netlist/bandgap_amp.spice").read_text()
        self.assertIn("XMN1 40u/4u; XMN2 40u/4u; XMN3 40u/4u; XMN4 40u/4u", kj._amp_geometry(devices))
        self.assertEqual(kj._amp_geometry(spice_instances(text)), kj._amp_geometry(devices))
        self.assertEqual(dut_signature(spice_instances(text), devices),
                         dut_signature(spice_instances(text)))
        self.assertIn("XMTAIL<absent>", kj._amp_geometry({}))


class RecordTests(unittest.TestCase):
    """`record` publishes the record and its -jacobian.csv companion under ONE
    id, or nothing: every simulated deck is read back against the design
    first, the companion comes from the rows the record CSV itself holds, and
    a superseded DUT or an incomplete grid leaves no trace."""

    RID = "20260101-000000-abcdef1"
    SUFFIXES = (".csv", ".md", "-report.json", "-jacobian.csv")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.root = self.work / "repo"
        self.records = self.root / "sim" / "trim-knob-jacobian" / "records"
        # the design the decks are read back against, as this repo carries it
        shutil.copytree(REPO_ROOT / "design" / "netlist", self.root / "design" / "netlist")
        # the seed record the report binds to; reading its amplifier needs git
        # history, which the fixture tree has none of (SpecTests covers that)
        seed_dir = self.root / kj.SEED_RECORDS
        seed_dir.mkdir(parents=True)
        shutil.copy(SEED_CSV, seed_dir)
        patch = mock.patch.object(kj, "seed_amplifier_geometry",
                                  return_value="XMN1-XMN4 w=10u l=1u")
        patch.start()
        self.addCleanup(patch.stop)
        self.spec = EXP_DIR / "testbench" / "trim_knob_jacobian.record-spec.json"
        tmpl = (EXP_DIR / "testbench" / "trim_knob_jacobian.body.spice.tmpl").read_text()
        self.body = kj.body_text(tmpl, "/opt/osdi", "typ", "10u", kj.load_seeds(SEED_CSV),
                                 str(SEED_CSV), "main")

    def enriched(self) -> Path:
        """The merged, enriched 405-point report of a campaign whose point
        values are the legacy record's own rows, through the real `merge` and
        `enrich` steps; every corner's deck is `deck.cir` beside the report."""
        legacy = read_csv(LEGACY_RECORD.with_suffix(".csv"))
        by_point = {(kj.split_label(r["corner_label"]), int(float(r["temp_c"])), float(r["vdd_v"])): r
                    for r in legacy}
        rows = []
        for label in kj.shard_plan():
            for family in kj.FAMILIES:
                sid = kj.shard_id(label, family)
                corners = []
                for temp in kj.TEMPS:
                    for vdd in kj.VDDS:
                        for knob in kj.FAMILIES[family]:
                            r = by_point[((label, knob), temp, vdd)]
                            c = corner(label, family, knob, temp, vdd,
                                       **{k: float(r[k]) for k in MEASUREMENTS})
                            c["artifacts"] = {"log": "corner.log", "deck": "deck.cir"}
                            corners.append(c)
                fixed = f"report-{sid}-fixed.json"
                (self.work / fixed).write_text(json.dumps(shard_report(sid, corners)) + "\n")
                rows.append("\t".join([sid, label, family, "r", bind(self.work, sid),
                                       "a", "b", fixed, "d", "k"]))
        (self.work / "manifest.tsv").write_text("\n".join(rows) + "\n")
        (self.work / "expected.json").write_text(json.dumps({"points": kj.expected_points()}))
        (self.work / "corner.log").write_text("log\n")
        (self.work / "deck.cir").write_text(self.body)
        out = self.work / "report-enriched.json"
        with contextlib.redirect_stdout(io.StringIO()):
            kj.main(["merge", "--manifest", str(self.work / "manifest.tsv"), "--work", str(self.work),
                     "--expect-grid", str(self.work / "expected.json"), "-o", str(self.work / "merged.json")])
            kj.main(["enrich", str(self.work / "merged.json"), "-o", str(out)])
        return out

    def record(self, rep: Path, store: FakeStore) -> tuple[int, str]:
        args = argparse.Namespace(report=str(rep), spec=str(self.spec),
                                  experiment=str(self.root / "sim" / "trim-knob-jacobian"),
                                  repo_root=str(self.root), record_id=self.RID,
                                  record_id_out=str(self.work / "record-id.txt"))
        cwd = os.getcwd()
        os.chdir(self.work)   # the runner does: artifact paths are relative to WORK
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                rc = kj.record(args, store=store)
        finally:
            os.chdir(cwd)
        return rc, out.getvalue()

    def test_record_and_its_jacobian_publish_under_one_id(self):
        rep = self.enriched()
        store = FakeStore()
        rc, out = self.record(rep, store)
        self.assertEqual(rc, 0)
        self.assertEqual({p.name for p in self.records.iterdir()}, {self.RID + s for s in self.SUFFIXES})
        self.assertTrue((self.root / "manifests" / "artifacts"
                         / f"trim-knob-jacobian-{self.RID}.manifest.json").is_file())
        self.assertEqual((self.work / "record-id.txt").read_text().strip(), self.RID)
        # one log + one snapshot per point, all under the record id
        self.assertEqual(len(store.put_names), 2 * 405)
        self.assertTrue(all(f"/{self.RID}/" in name for name in store.put_names), store.put_names[:2])
        self.assertIn("405/405 PASS", out)
        self.assertIn("0 FAIL the gates", out)
        self.assertIn("XMN1 40u/4u", out)
        # the companion is the record's own rows through the ported analysis
        rows = read_csv(self.records / f"{self.RID}.csv")
        self.assertEqual(len(rows), 405)
        self.assertEqual({r["status"] for r in rows}, {"PASS"})
        with (self.records / f"{self.RID}-jacobian.csv").open(newline="") as fh:
            table = list(csv.reader(fh))
        self.assertEqual(table, kj.jacobian_table(rows))
        # ... and those rows being the legacy record's points, it IS the
        # legacy digest, byte for byte
        self.assertEqual((self.records / f"{self.RID}-jacobian.csv").read_bytes(),
                         LEGACY_RECORD.with_name(LEGACY_RECORD.name + "-jacobian.csv").read_bytes())
        md = (self.records / f"{self.RID}.md").read_text()
        self.assertIn(self.RID, md)
        self.assertIn("-jacobian.csv", md)

    def test_the_validated_bytes_are_the_stored_bytes(self):
        """A deck swapped after the gate read it cannot reach the store."""
        rep = self.enriched()
        stale = self.body.replace("sg13_hv_nmos w=40u l=4u", "sg13_hv_nmos w=10u l=1u")
        gate, staged = kj.require_simulated_decks, []

        def swap_after(snapshots, repo_root):
            gate(snapshots, repo_root)
            (self.work / "deck.cir").write_text(stale)

        store = FakeStore()
        put = store.put
        store.put = lambda files, root: (staged.extend(
            p.read_text() for p, name in files if "netlist-snapshots" in name), put(files, root))[1]
        with mock.patch.object(kj, "require_simulated_decks", swap_after):
            self.assertEqual(self.record(rep, store)[0], 0)
        self.assertEqual(len(staged), 405)
        for text in staged:
            xmn = [l for l in text.splitlines() if l.startswith("XMN")]
            self.assertTrue(xmn and all("w=40u l=4u" in l for l in xmn))

    def test_an_ungraded_report_cannot_publish_an_open_loop_solve_as_pass(self):
        self.enriched()
        merged = self.work / "merged.json"
        data = json.loads(merged.read_text())
        bad = next(c for c in data["corners"] if c["process"] == "typ_base"
                   and c["temperature_c"] == -40 and c["supply_v"]["Vvdd"] == 2.97)
        for m in bad["measurements"]:
            m["value"] = {"vref_v": 0.1004023, "det_v": 2.9, "sns1_v": 0.1}.get(m["name"], m["value"])
        merged.write_text(json.dumps(data))
        self.assertEqual(self.record(merged, FakeStore())[0], 0)
        rows = read_csv(self.records / f"{self.RID}.csv")
        self.assertEqual([(r["corner_label"], r["temp_c"], r["vdd_v"]) for r in rows
                          if r["status"] != "PASS"], [("typ_base", "-40", "2.97")])
        with (self.records / f"{self.RID}-jacobian.csv").open(newline="") as fh:
            group = next(r for r in csv.DictReader(fh)
                         if (r["corner_label"], r["vdd_v"]) == ("typ", "2.97"))
        self.assertEqual((group["group_status"], group["n_pass"]), ("FAIL", "26"))

    def test_the_width_column_is_the_one_the_decks_carry(self):
        rep = self.enriched()
        self.assertEqual(self.record(rep, FakeStore())[0], 0)
        self.assertEqual({r["msense_w"] for r in read_csv(self.records / f"{self.RID}.csv")}, {"10u"})

    def test_a_deck_with_another_msense_width_publishes_nothing(self):
        rep = self.enriched()
        stale = self.body.replace("sg13_hv_nmos w=10u l=0.5u", "sg13_hv_nmos w=20u l=0.5u")
        self.assertNotEqual(stale, self.body)
        (self.work / "deck.cir").write_text(stale)
        store = FakeStore()
        with self.assertRaises(SystemExit):
            self.record(rep, store)
        self.assertEqual(store.put_names, [])

    def test_an_unbound_shard_cannot_be_merged(self):
        self.enriched()
        si.sidecar_path(self.work / "report-typ-main.json").unlink()
        with self.assertRaises(SystemExit) as ctx:
            self.merge_again()
        self.assertIn("no verified submitted body", str(ctx.exception))

    def test_shards_with_different_seeds_cannot_be_merged(self):
        self.enriched()
        other = self.work / "20990101-000000-abcdef1.csv"
        other.write_text("x\n")
        bind(self.work, "typ-main", other)
        with self.assertRaises(SystemExit) as ctx:
            self.merge_again()
        self.assertIn("different seed records", str(ctx.exception))

    def test_provenance_comes_from_the_published_report(self):
        rep = self.enriched()
        data = json.loads(rep.read_text())
        del data["nodeset_seed"]
        rep.write_text(json.dumps(data))
        store = FakeStore()
        with self.assertRaises(SystemExit):
            self.record(rep, store)
        self.assertEqual(store.put_names, [])
        self.assertFalse(self.records.exists())

    def test_undefined_ctat_prediction_fails_only_its_group(self):
        for temp, value in ((27, 0.0), (125, None)):
            rows = read_csv(LEGACY_RECORD.with_suffix(".csv"))
            base = {int(float(r["temp_c"])): r for r in rows
                    if r["corner_label"] == "typ_base" and r["vdd_v"] == "3.30"}
            base[temp]["vbeq3_v"] = str(value) if value is not None else base[27]["vbeq3_v"]
            table = kj.jacobian_table(rows)
            self.assertEqual(kj.gate_failures(table), 1)
            bad = dict(zip(table[0], next(r for r in table[1:] if r[:2] == ["typ", "3.30"])))
            self.assertEqual((bad["group_status"], bad["c_dev_vs_pred_pct"]), ("FAIL", "nan"))

    def test_the_seed_binding_travels_with_the_report(self):
        data = json.loads(self.enriched().read_text())
        self.assertEqual(data["nodeset_seed"],
                         {"name": SEED_CSV.name, "sha256": si.sha256_file(SEED_CSV)})

    def merge_again(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            kj.main(["merge", "--manifest", str(self.work / "manifest.tsv"), "--work", str(self.work),
                     "--expect-grid", str(self.work / "expected.json"),
                     "-o", str(self.work / "again.json")])

    def test_a_deck_with_another_amplifier_publishes_nothing(self):
        rep = self.enriched()
        stale = self.body.replace("sg13_hv_nmos w=40u l=4u", "sg13_hv_nmos w=10u l=1u")
        self.assertNotEqual(stale, self.body)
        (self.work / "deck.cir").write_text(stale)
        store = FakeStore()
        with self.assertRaises(SystemExit) as ctx:
            self.record(rep, store)
        self.assertIn("design/netlist/bandgap_amp.spice", str(ctx.exception))
        self.assertIn("XMN1 10u/1u", str(ctx.exception))
        self.assertFalse(self.records.exists(), "a campaign of a superseded DUT publishes nothing")
        self.assertFalse((self.root / "manifests").exists())
        self.assertEqual(store.put_names, [])

    def test_a_report_off_the_requested_rail_publishes_nothing(self):
        rep = self.enriched()
        data = json.loads(rep.read_text())
        data["corners"][0]["supply_v"] = {"Vmkfb": 2.97}
        rep.write_text(json.dumps(data))
        store = FakeStore()
        with self.assertRaisesRegex(SystemExit, "not a requested point"):
            self.record(rep, store)
        self.assertFalse(self.records.exists())
        self.assertEqual(store.put_names, [])

    def test_an_incomplete_grid_publishes_nothing(self):
        rep = self.enriched()
        data = json.loads(rep.read_text())
        data["corners"] = [c for c in data["corners"] if c["process"] != "fs_d_2"]
        rep.write_text(json.dumps(data))
        store = FakeStore()
        with self.assertRaises(SystemExit):
            self.record(rep, store)
        self.assertFalse(self.records.exists())
        self.assertFalse((self.root / "manifests").exists())
        self.assertEqual(store.put_names, [])


class RunnerTests(unittest.TestCase):
    def test_runner_hashes_the_generator_and_the_verdict_module(self):
        text = RUNNER.read_text()
        self.assertIn('--extra "${KJ_PY}"', text)
        self.assertIn('--extra "${HARNESS_DIR}/enrich_pvt_report.py"', text)
        self.assertIn('--extra "${SEED_CSV}"', text)
        self.assertIn("--wait-for-capacity", text)   # through si_set_dispatch
        self.assertIn("si_set_dispatch", text)
        self.assertNotIn('"${FIXUP_UNBOUND[@]}"', text)   # no unbound opt-in here
        self.assertIn("--backend batch", text)
        self.assertIn("ANCHOR_VREF_V=\"1.04881\"", text)   # the resized-amplifier anchor (#957)
        self.assertIn("verify-stored", text)   # the D2 check a stored record escapes

    def run_batch_that_stops_partway(self, work: Path, hold_lock: bool) -> int:
        """The runner's own `kj_batch`, whose first campaign-writing step
        (`prepare`) fails."""
        text = RUNNER.read_text()
        funcs = text[text.index("kj_lock_campaign() {"):text.index("kj_record() {")]
        script = "\n".join([
            "set -euo pipefail", f"WORK='{work}'; KJ_PY=kj EXP_DIR=e STEM=s SEED_CSV=c MSENSE_W=1",
            "PDK=p BATCH_LIB_ROOT=l BATCH_OSDI_ROOT=o BATCH_PROVISION_SCRIPT=v",
            "klt_sim_require_provision() { :; }",
            'python3() { [[ "$1" == -c ]] && { command python3 "$@"; return; }; return 7; }',
            funcs, "kj_sanity() { :; }", "kj_batch"])
        with (work / "campaign.lock").open("w") as held:
            if hold_lock:
                fcntl.flock(held, fcntl.LOCK_EX)
            return subprocess.run(["bash", "-c", script], capture_output=True, check=False).returncode

    def test_a_retry_invalidates_the_completed_report_before_replacing_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            done = Path(d, "report-enriched.json")
            done.write_text("{}")
            # a concurrent holder (another --batch / --record) is refused, nothing touched
            self.assertEqual(self.run_batch_that_stops_partway(Path(d), hold_lock=True), 4)
            self.assertTrue(done.exists())
            self.assertEqual(self.run_batch_that_stops_partway(Path(d), hold_lock=False), 7)
            self.assertFalse(done.exists(), "--record must find nothing after a partial retry")

    def test_fixup_relocates_the_osdi_cards(self):
        self.assertIn('--runner-osdi-root "${BATCH_OSDI_ROOT}"', RUNNER.read_text())

    def test_a_relative_work_dir_is_made_absolute(self):
        preamble = RUNNER.parents[1] / "harness" / "klt_sim_preamble.sh"
        with tempfile.TemporaryDirectory() as d:
            got = subprocess.run(
                ["bash", "-c", f"source '{preamble}'; KLT_SIM_WORK=work klt_sim_work_dir --record; "
                               'printf %s "${WORK}"'],
                cwd=d, capture_output=True, text=True, check=True).stdout
            self.assertEqual(got.splitlines()[-1], str(Path(d).resolve() / "work"))

    def test_legacy_runner_and_template_are_gone(self):
        self.assertFalse((EXP_DIR / "run_knob_jacobian.sh").exists())
        self.assertFalse((EXP_DIR / "testbench" / "tb_trim_knob_jacobian.spice.tmpl").exists())

    def test_record_spec_requires_every_measurement_and_names_the_seed_tokens(self):
        spec = json.loads((EXP_DIR / "testbench" / "trim_knob_jacobian.record-spec.json").read_text())
        request = json.loads((EXP_DIR / "testbench" / "trim_knob_jacobian.request.json.tmpl")
                             .read_text().replace("@@", ""))
        self.assertEqual(spec["pass_requires"], [m["name"] for m in request["measurements"]])
        for token in kj.SEED_TOKENS:
            self.assertIn(token, spec["Netlist provenance"])


if __name__ == "__main__":
    unittest.main()
