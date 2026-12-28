#!/usr/bin/env python3
"""Self-test of sim/harness/boxtc_trim_klt.py (issue #973). Stdlib only: no
simulator, no PDK -- tiny temp-dir fixtures and in-memory reports."""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boxtc_companion as bxc  # noqa: E402
import boxtc_trim_klt as bt  # noqa: E402
import klt_corner_bundle as bundle  # noqa: E402
import merge_batch_shards as mbs  # noqa: E402
from test_evidence_store import FakeStore  # noqa: E402

HARNESS_DIR = Path(__file__).resolve().parent
SIM_DIR = HARNESS_DIR.parent
REPO_ROOT = SIM_DIR.parent
EXP_DIR = SIM_DIR / "closed-loop-vref-boxtc-trim"
RUNNER = EXP_DIR / "run_klt_sim.sh"
STEM = "closed_loop_vref_boxtc_trim"
LEGACY_RECORD = EXP_DIR / "records" / "20261001-043806-729d889"
SEED_CSV = SIM_DIR / "closed-loop-startup" / "records" / "20261118-082945-3e600d97.csv"
AMP = REPO_ROOT / "design" / "netlist" / "bandgap_amp.spice"


def rows_of(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


def csv_text(header: list, body: list[list]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(body)
    return buf.getvalue()


def op_corner(label: str, code: int, temp: int, vdd: float, status="pass", **meas) -> dict:
    base = dict(fb_v=2.496376, sns1_v=0.7082546, sns2_v=0.7080896, vref_v=1.048814,
                det_v=0.008528007, vbeq3_v=0.7088315, i_mkfb_a=9.677396e-14)
    base.update(meas)
    return {
        "corner_id": f"{label}/{vdd:.2f}V/{temp}C/params:trim_code={code}",
        "process": label, "temperature_c": temp, "supply_v": {"Vvdd": vdd},
        "status": status, "params": {"trim_code": code},
        "measurements": [{"name": k, "value": v} for k, v in base.items()],
    }


def tran_corner(label: str, status="pass", **meas) -> dict:
    base = dict(fb_v=2.496376, sns1_v=0.7082546, sns2_v=0.7080896, det_v=0.008528007,
                i_mkfb_a=9.677396e-14, vref_2ms_v=1.04881, vref_3ms_v=1.04881)
    base.update(meas)
    return {
        "corner_id": f"{label}_tranval/3.30V/27C", "process": f"{label}_tranval",
        "temperature_c": 27, "supply_v": {"Vvdd": 3.30}, "status": status,
        "measurements": [{"name": k, "value": v} for k, v in base.items()],
    }


def enriched(corners: list[dict]) -> dict:
    report = {"status": "pass", "corners": corners}
    with tempfile.TemporaryDirectory() as td:
        src, dst = Path(td) / "in.json", Path(td) / "out.json"
        src.write_text(json.dumps(report))
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            bt.enrich(argparse.Namespace(report=str(src), output=str(dst)))
        return json.loads(dst.read_text())


def named(corner: dict) -> dict:
    return {m["name"]: m.get("value") for m in corner["measurements"]}


class GridTests(unittest.TestCase):
    def test_grid_size_and_uniqueness(self):
        pts = bt.expected_points()
        self.assertEqual(len(pts), 5 * 3 * 8 * 3 + 3 * 8 * 4 + 5)
        self.assertEqual(len(set(pts)), len(pts))
        self.assertIn("typ_code128_-40c_3.30v", pts)
        self.assertIn("fs_code127_125c_3.63v", pts)
        self.assertIn("wcs_code255_75c_3.30v", pts)
        self.assertIn("typ_tranval_27c_3.30v", pts)
        self.assertNotIn("sf_code0_27c_3.30v", pts, "far codes run on {typ, bcs, wcs} only")

    def test_shard_plan_is_the_legacy_seed_mapping(self):
        plan = bt.shard_plan()
        self.assertEqual(len(plan), 45 + 9 + 5)
        self.assertEqual(len({s.sid for s in plan}), len(plan))
        by_key = {(s.label, s.vdd, s.seed_c, s.codes): s.temps for s in plan if s.kind == bt.KIND_OP}
        self.assertEqual(by_key[("typ", 3.30, -40, bt.NEAR_CODES)], (-40, -20, 0))
        self.assertEqual(by_key[("typ", 3.30, 27, bt.NEAR_CODES)], (27, 50))
        self.assertEqual(by_key[("typ", 3.30, 125, bt.NEAR_CODES)], (75, 100, 125))
        self.assertEqual(by_key[("wcs", 3.30, 125, bt.FAR_CODES)], (75, 100, 125))
        self.assertNotIn(("sf", 3.30, 27, bt.FAR_CODES), by_key)
        for shard in plan:
            if shard.kind == bt.KIND_TRAN:
                self.assertEqual((shard.vdd, shard.temps, shard.codes), (3.30, (27,), (128,)))
        self.assertEqual([s.manifest_row().split("\t")[0] for s in bt.sanity_plan()],
                         ["op-near-typ-3p30-s27", "tran-typ-3p30-s27"])
        self.assertEqual(plan[45].sid, "op-far-typ-3p30-sm40",
                         "the far codes get their own request beside the near band's")

    def test_manifest_round_trips(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.tsv"
            path.write_text("".join(s.manifest_row() + "\n" for s in bt.shard_plan()))
            self.assertEqual(bt.read_manifest(path), bt.shard_plan())
            first = bt.shard_plan()[0]
            path.write_text(first.manifest_row().replace(first.sid, "x", 1) + "\n")
            with self.assertRaises(SystemExit):
                bt.read_manifest(path)

    def test_gate_cap_is_the_legacy_arithmetic(self):
        self.assertEqual(bt.GATE_DELTA_PPM_CAP, "17.86")
        self.assertEqual(bt.VALIDATE_TOL_V, 0.0001)


class AmplifierGuardTests(unittest.TestCase):
    """The geometry check issue #973 asks of the stored snapshots, applied to
    the source: a body whose amplifier is not the committed one is refused."""

    def test_committed_templates_carry_the_committed_amplifier(self):
        for kind, name in ((bt.KIND_OP, f"{STEM}.body.spice.tmpl"),
                           (bt.KIND_TRAN, f"{STEM}.tran.body.spice.tmpl")):
            with self.subTest(kind=kind):
                bt.require_amp_matches_design(kind, (EXP_DIR / "testbench" / name).read_text(), AMP)

    def test_a_pre_resize_card_is_refused_by_name(self):
        committed = AMP.read_text()
        self.assertIn("XMN1 d1 d1 vss vss sg13_hv_nmos w=40u l=4u ng=1 m=1", committed)
        stale = committed.replace("w=40u l=4u", "w=10u l=1u")
        with self.assertRaises(SystemExit) as ctx:
            bt.require_amp_matches_design("op", stale, AMP)
        self.assertIn("XMN1", str(ctx.exception))
        self.assertIn("l=1u", str(ctx.exception))

    def test_an_absent_card_is_refused(self):
        committed = AMP.read_text()
        missing = "\n".join(line for line in committed.splitlines()
                            if not line.startswith("XMP3 "))
        with self.assertRaises(SystemExit) as ctx:
            bt.require_amp_matches_design("tran", missing, AMP)
        self.assertIn("XMP3", str(ctx.exception))
        self.assertIn("<absent>", str(ctx.exception))

    def test_node_names_are_not_part_of_the_card(self):
        """The bench rewires the amplifier's ports (in_p <- sns2, out -> fb)."""
        rewired = AMP.read_text().replace("XMP1 d1 in_p tail", "XMP1 d1 sns2 tail")
        bt.require_amp_matches_design("op", rewired, AMP)

    def test_design_without_every_card_is_refused(self):
        with self.assertRaises(SystemExit):
            bt.require_amp_matches_design("op", AMP.read_text(), SIM_DIR / "lib" / "nodeset_seed.sh")


class SeedTests(unittest.TestCase):
    SEEDS = {
        ("typ", "-40", "3.30"): {"fb_final_v": "a"},
        ("typ", "27", "3.30"): {"fb_final_v": "b"},
        ("typ", "125", "3.30"): {"fb_final_v": "c"},
        ("bcs", "27", "2.97"): {"fb_final_v": "d"},
    }

    def test_mapped_seed_then_27c_fallback(self):
        self.assertEqual(bt.seed_for(self.SEEDS, "typ", -40, 3.30, "s")["fb_final_v"], "a")
        self.assertEqual(bt.seed_for(self.SEEDS, "bcs", 125, 2.97, "s")["fb_final_v"], "d")
        with self.assertRaises(SystemExit):
            bt.seed_for(self.SEEDS, "typ", 27, 2.97, "s")

    def test_seed_provenance_names_the_record_and_its_amplifier(self):
        path, record_id, amp = bt.seed_provenance(SEED_CSV, REPO_ROOT, bt.DEFAULT_STARTUP_BODY)
        self.assertEqual(path, str(SEED_CSV.relative_to(REPO_ROOT)))
        self.assertEqual(record_id, SEED_CSV.stem)
        self.assertEqual(amp, "XMN1-XMN4 sg13_hv_nmos l=1u m=1 ng=1 w=10u")

    def test_seed_provenance_is_honest_when_history_is_missing(self):
        with tempfile.TemporaryDirectory() as td:
            csv = Path(td) / "20261118-082945-00000000.csv"
            csv.write_text("corner_label\n")
            path, record_id, amp = bt.seed_provenance(csv, Path(td), bt.DEFAULT_STARTUP_BODY)
        self.assertEqual((record_id, amp), ("20261118-082945-00000000", "not readable from git history"))
        self.assertEqual(path, csv.name)


class PrepareTests(unittest.TestCase):
    def prepare(self, td: str, **overrides) -> Path:
        work = Path(td)
        args = dict(mode="batch", sanity_backend="local",
                    request_template=str(EXP_DIR / "testbench" / f"{STEM}.request.json.tmpl"),
                    body_template=str(EXP_DIR / "testbench" / f"{STEM}.body.spice.tmpl"),
                    tran_request_template=str(EXP_DIR / "testbench" / f"{STEM}.tran.request.json.tmpl"),
                    tran_body_template=str(EXP_DIR / "testbench" / f"{STEM}.tran.body.spice.tmpl"),
                    amp_netlist=str(AMP), work=str(work), seed_csv=str(SEED_CSV), msense_w="10u",
                    bundle=None, pdk="ihp-sg13g2", batch_pdk_root="/submitter/pdk", batch_osdi_root="/opt/pdk",
                    provision="/bin/true",
                    repo_root=str(REPO_ROOT), startup_body=bt.DEFAULT_STARTUP_BODY)
        args.update(overrides)
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            bt.prepare(argparse.Namespace(**args))
        return work

    def test_batch_writes_59_fleet_shaped_requests(self):
        with tempfile.TemporaryDirectory() as td:
            work = self.prepare(td)
            plan = bt.read_manifest(work / "manifest.tsv")
            self.assertEqual(plan, bt.shard_plan())
            self.assertEqual(json.loads((work / "expected-grid.json").read_text())["points"],
                             bt.expected_points())
            for shard in plan:
                req = json.loads((work / shard.request).read_text())
                self.assertEqual(req["backend"], "batch")
                self.assertEqual(req["models"]["pdk"], "ihp-sg13g2")
                hbt, mos, res = bundle.CORNER_SECTIONS[shard.label]
                self.assertEqual(req["corners"]["process"], [hbt])
                self.assertEqual(req["corners"]["temperature_c"], list(shard.temps))
                if shard.kind == bt.KIND_OP:
                    self.assertEqual(req["corners"]["params"], {"trim_code": list(shard.codes)})
                    self.assertEqual(req["analysis"]["kind"], "op")
                else:
                    self.assertNotIn("params", req["corners"])
                    self.assertEqual(req["analysis"], {"kind": "tran", "args": "50n 3m"})
                self.assertTrue(req["options"]["keep_artifacts"])
                body = (work / shard.body).read_text()
                self.assertIn(f'.lib "/submitter/pdk/ihp-sg13g2/libs.tech/ngspice/models/cornerMOShv.lib" {mos}', body)
                self.assertIn(f'.lib "/submitter/pdk/ihp-sg13g2/libs.tech/ngspice/models/cornerRES.lib" {res}', body)
                self.assertIn("pre_osdi /opt/pdk/ihp-sg13g2/libs.tech/ngspice/osdi/psp103.osdi", body)
                self.assertIn("XMN1 d1 d1 vss vss sg13_hv_nmos w=40u l=4u ng=1 m=1", body)
                self.assertNotIn("@@", body)

    def test_each_variant_carries_its_own_supply_and_seed(self):
        with tempfile.TemporaryDirectory() as td:
            work = self.prepare(td)
            seeds = bt.load_seeds(str(SEED_CSV))
            for shard in bt.shard_plan():
                body = (work / shard.body).read_text()
                self.assertIn(f"Vvdd vdd 0 dc {shard.vdd:.2f}\n" if shard.kind == bt.KIND_OP
                              else f"PWL(0 0 200u {shard.vdd:.2f} 3m {shard.vdd:.2f})", body)
                if shard.kind != bt.KIND_OP:
                    continue
                row = seeds[(shard.label, str(shard.seed_c), f"{shard.vdd:.2f}")]
                self.assertIn(f".nodeset v(fb)={row['fb_final_v']} v(sns1)={row['sns1_final_v']} "
                              f"v(sns2)={row['sns2_final_v']} v(vref)={row['vref_final_v']}", body)

    def test_sanity_is_two_points(self):
        for backend in ("local", "batch"):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as td:
                work = self.prepare(td, mode="sanity", sanity_backend=backend,
                                    osdi_dir="/host/osdi", bundle="/host/corners.lib")
                self.assertEqual(sorted(p.name for p in work.glob("*request-*.json")),
                                 ["sanity-request-op-near-typ-3p30-s27.json", "sanity-request-tran-typ-3p30-s27.json"],
                                 "the sanity files are prefixed: the anchor is also a grid shard")
                self.assertEqual([p.name for p in work.glob("body-*")], [])
                op = json.loads((work / "sanity-request-op-near-typ-3p30-s27.json").read_text())
                self.assertEqual(op["corners"], {"process": ["hbt_typ"] if backend == "batch" else ["typ"],
                                                 "temperature_c": [27], "params": {"trim_code": [128]}})
                if backend == "batch":
                    self.assertEqual(op["backend"], "batch")
                else:
                    self.assertEqual(op["models"], {"lib": "/host/corners.lib"})
                    self.assertNotIn("backend", op)
                tran_body = (work / "sanity-body-tran-typ-3p30-s27.spice").read_text()
                self.assertIn(".param trim_code=128", tran_body)

    def test_prepare_refuses_a_stale_body_before_writing_anything(self):
        with tempfile.TemporaryDirectory() as td:
            stale = Path(td) / "stale.body.spice.tmpl"
            stale.write_text((EXP_DIR / "testbench" / f"{STEM}.body.spice.tmpl").read_text()
                             .replace("w=40u l=4u", "w=10u l=1u"))
            with self.assertRaises(SystemExit):
                self.prepare(td, body_template=str(stale))
            self.assertEqual(list(Path(td).glob("request-*.json")), [])


class MergeTests(unittest.TestCase):
    def test_relabel_gives_op_and_tran_points_the_record_grammar(self):
        report = {"corners": [
            {"corner_id": "typ/novdd/27C/params:trim_code=128", "process": "hbt_typ", "temperature_c": 27,
             "params": {"trim_code": 128}},
            {"corner_id": "typ/novdd/-40C/params:trim_code=127", "params": {"trim_code": 127}, "temperature_c": -40},
        ]}
        bt.relabel(report, bt.Shard(bt.KIND_OP, "typ", 3.30, 27, (27, -40), (127, 128)))
        self.assertEqual([c["corner_id"] for c in report["corners"]],
                         ["typ_code128/3.30V/27C/params:trim_code=128", "typ_code127/3.30V/-40C/params:trim_code=127"])
        self.assertEqual([c["process"] for c in report["corners"]], ["typ_code128", "typ_code127"])
        self.assertTrue(all(c["supply_v"] == {"Vvdd": 3.30} for c in report["corners"]))
        report = {"corners": [{"corner_id": "bcs/novdd/27C", "process": "hbt_bcs", "temperature_c": 27}]}
        bt.relabel(report, bt.tran_shards(["bcs"])[0])
        self.assertEqual(report["corners"][0]["corner_id"], "bcs_tranval/3.30V/27C")
        self.assertEqual(report["corners"][0]["process"], "bcs_tranval")

    def test_an_op_point_without_its_code_echo_is_refused(self):
        report = {"corners": [{"corner_id": "typ/novdd/27C", "temperature_c": 27}]}
        with self.assertRaises(SystemExit):
            bt.relabel(report, bt.sanity_plan()[0])


class EnrichTests(unittest.TestCase):
    def test_op_point_is_graded_by_the_closed_loop_verdict(self):
        good = op_corner("typ_code128", 128, 27, 3.30)
        railed = op_corner("typ_code127", 127, 27, 3.30, fb_v=3.29)
        report = enriched([good, railed])
        self.assertEqual(report["status"], "fail")
        self.assertEqual([c["status"] for c in report["corners"]], ["pass", "fail"])
        self.assertEqual(named(report["corners"][0])["trim_code"], "128",
                         "the CSV cell keeps the record vocabulary")
        self.assertAlmostEqual(named(report["corners"][0])["dvsns_v"], 0.7082546 - 0.7080896)
        self.assertEqual(report["corners"][1]["diagnostics"][0]["message"], "fb_railed")

    def test_transient_point_is_graded_against_its_own_op_row(self):
        op = op_corner("typ_code128", 128, 27, 3.30)
        agree = tran_corner("typ")
        report = enriched([op, agree])
        self.assertEqual([c["status"] for c in report["corners"]], ["pass", "pass"])
        self.assertEqual(named(report["corners"][1])["vref_op_v"], 1.048814)
        self.assertAlmostEqual(named(report["corners"][1])["vref_op_delta_v"], 4e-6)
        self.assertEqual(named(report["corners"][1])["vref_settle_delta_v"], 0.0)
        self.assertEqual(named(report["corners"][1])["trim_code"], "128")

    def test_transient_mismatch_and_unsettle_fail_the_point(self):
        op = op_corner("typ_code128", 128, 27, 3.30)
        off = tran_corner("typ", vref_3ms_v=1.0490)
        moving = tran_corner("bcs", vref_2ms_v=1.04781)
        report = enriched([op, off, moving])
        self.assertEqual([c["status"] for c in report["corners"]], ["pass", "fail", "fail"])
        self.assertEqual(report["corners"][1]["diagnostics"][0]["message"], "tran_op_mismatch")
        self.assertEqual(report["corners"][2]["diagnostics"][0]["message"],
                         "op_point_absent; not_settled")

    def test_a_transient_point_without_its_op_row_fails(self):
        report = enriched([op_corner("typ_code128", 128, 27, 3.30, status="error"),
                           tran_corner("typ")])
        self.assertEqual(report["corners"][1]["diagnostics"][0]["message"], "op_point_absent")
        self.assertNotIn("vref_op_delta_v", named(report["corners"][1]))

    def test_a_klt_failure_stays_a_failure_with_its_operands_untouched(self):
        failed = op_corner("typ_code128", 128, 100, 3.30, status="fail", vref_v=None)
        failed["diagnostics"] = [{"code": "ngspice_fatal", "message": "singular matrix"}]
        report = enriched([failed])
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["corners"][0]["diagnostics"][0]["code"], "ngspice_fatal")


class CompanionTests(unittest.TestCase):
    """The two companions are ports of the legacy runner's awk blocks: the
    committed ones regenerate byte for byte from the legacy record."""

    def test_legacy_companions_regenerate_from_the_module(self):
        rows = bt.read_rows(LEGACY_RECORD.with_suffix(".csv"))
        box = bt.box_tc_groups(rows)
        self.assertEqual(csv_text(bt.BOX_HEADER, [bt.format_box(g) for g in box]),
                         LEGACY_RECORD.with_name(LEGACY_RECORD.name + "-boxtc.csv").read_text())
        self.assertEqual(csv_text(bt.TRIMDT_HEADER, bt.trim_dtc_rows(box)),
                         LEGACY_RECORD.with_name(LEGACY_RECORD.name + "-trimdtc.csv").read_text())

    def test_the_box_derivation_shares_the_module_span_and_filters_pass_points(self):
        rows = [dict(corner_label="typ_code128", vdd_v="3.30", status="PASS", temp_c=str(t),
                     vref_v=f"{1.0 + 1e-5 * (t + 40):.6e}") for t in bt.TEMPS]
        rows.append(dict(corner_label="typ_code128", vdd_v="3.30", status="FAIL", temp_c="50",
                         vref_v="9.0"))
        group = bt.box_tc_groups(rows)[0]
        self.assertEqual((group["n_pass"], group["n_grid"]), (8, 9))
        self.assertAlmostEqual(group["box_tc_ppm_per_c"], 1e6 * (165e-5) / (bxc.SPAN_C * (1.0 + 67e-5)))
        with mock.patch.object(bxc, "SPAN_C", 100):
            self.assertAlmostEqual(bt.box_tc_groups(rows)[0]["box_tc_ppm_per_c"],
                                   1e6 * (165e-5) / (100 * (1.0 + 67e-5)))

    def test_a_group_without_a_pass_27c_point_is_omitted(self):
        rows = [dict(corner_label="typ_code128", vdd_v="3.30", status="PASS", temp_c=str(t), vref_v="1.05")
                for t in bt.TEMPS if t != 27]
        self.assertEqual(bt.box_tc_groups(rows), [])

    def test_gate_status_follows_the_cap(self):
        def group(code, tc):
            return {"corner_label": f"typ_code{code}", "vdd_v": "3.30", "box_tc_ppm_per_c": tc}
        near = bt.trim_dtc_rows([group(128, 10.0), group(127, 10.0 + 17.85),
                                 group(129, 10.0 + 17.87)])
        self.assertEqual([r[9] for r in near], ["OK", "FAIL"])
        self.assertEqual([r[6] for r in near], ["17.850", "17.870"])
        self.assertEqual([r[7] for r in near], ["0.1749", "0.1751"])
        far = bt.trim_dtc_rows([group(128, 10.0), group(0, 900.0), group(255, 500.0)])
        self.assertEqual([(r[2], r[4], r[9]) for r in far], [("far", 0, "n/a"), ("far", 255, "n/a")])

    def test_the_worst_delta_is_picked_numerically(self):
        def group(corner, tc):
            return {"corner_label": corner, "vdd_v": "3.30", "box_tc_ppm_per_c": tc}
        trim = bt.trim_dtc_rows([group("typ_code128", 10.0), group("typ_code127", 19.0),
                                 group("typ_code129", 30.0)])
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            bt.report_companions("r", [], trim)
        self.assertIn("+20.000 ppm/C", out.getvalue())

    def test_cli_refuses_a_header_only_companion_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            record = Path(td) / "20260101-000000-abc1234.csv"
            record.write_text("corner_label,vdd_v,status,temp_c,vref_v\nsf_code128,3.30,PASS,50,1.0\n")
            run = subprocess.run([sys.executable, str(HARNESS_DIR / "boxtc_trim_klt.py"), "companions",
                                  str(record)], capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("header-only", run.stderr)
            self.assertEqual(sorted(p.name for p in Path(td).iterdir()), [record.name])

    def test_cli_writes_both_companions(self):
        with tempfile.TemporaryDirectory() as td:
            record = Path(td) / "20260101-000000-abc1234.csv"
            record.write_text(LEGACY_RECORD.with_suffix(".csv").read_text())
            run = subprocess.run([sys.executable, str(HARNESS_DIR / "boxtc_trim_klt.py"), "companions",
                                  str(record)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("17.86", run.stdout)
            self.assertEqual(sorted(p.name for p in Path(td).iterdir()),
                             ["20260101-000000-abc1234-boxtc.csv", "20260101-000000-abc1234-trimdtc.csv",
                              record.name])


def full_grid(passing=lambda shard, code: True) -> list[dict]:
    """An enriched-report corner list over all 461 identities."""
    corners = []
    for shard in bt.shard_plan():
        if shard.kind == bt.KIND_OP:
            corners += [op_corner(f"{shard.label}_code{c}", c, t, shard.vdd,
                                  status="pass" if passing(shard, c) else "fail")
                        for c in shard.codes for t in shard.temps]
        else:
            corner = tran_corner(shard.label)
            corner["status"] = "pass" if passing(shard, 128) else "fail"
            corners.append(corner)
    return corners


def find(corners: list[dict], process: str, temp=27, vdd=3.30) -> dict:
    return next(c for c in corners if c["process"] == process and c["temperature_c"] == temp
                and c["supply_v"] == {"Vvdd": vdd})


class ValidateTests(unittest.TestCase):
    def refusal(self, corners: list[dict], **report) -> str:
        with self.assertRaises(SystemExit) as ctx:
            bt.require_record_grade(dict(report, corners=corners))
        self.assertIn("refusing to mint a record", str(ctx.exception))
        return str(ctx.exception)

    def test_the_full_grid_with_a_sound_anchor_passes(self):
        self.assertAlmostEqual(bt.require_record_grade({"corners": full_grid()}), 4e-6)

    def test_a_lone_passing_transient_point_is_refused(self):
        self.assertIn("not the complete grid", self.refusal([tran_corner("typ")]))

    def test_a_missing_point_is_refused(self):
        self.assertIn("not the complete grid", self.refusal(full_grid()[1:]))

    def test_the_anchor_is_checked_on_its_measurements_not_its_status(self):
        for process, name, value, word in (
                (f"typ_{bt.TRAN_LABEL}", "vref_3ms_v", float("nan"), "lacks finite"),
                (f"typ_{bt.TRAN_LABEL}", "vref_2ms_v", 1.0470, "not settled"),
                ("typ_code128", "vref_v", 1.0495, "misses its .op"),
                ("typ_code128", "vref_v", None, "lacks finite")):
            with self.subTest(word=word, name=name):
                corners = full_grid()
                for m in find(corners, process)["measurements"]:
                    if m["name"] == name:
                        m["value"] = value
                self.assertIn(word, self.refusal(corners))

    def test_a_failed_anchor_point_is_refused(self):
        for process in (f"typ_{bt.TRAN_LABEL}", "typ_code128"):
            corners = full_grid()
            find(corners, process).update(status="error", diagnostics=[{"message": "timeout"}])
            self.assertIn("timeout", self.refusal(corners))

    def test_a_non_finite_transient_operand_fails_in_enrich(self):
        report = enriched([op_corner("typ_code128", 128, 27, 3.30),
                           tran_corner("typ", vref_3ms_v=float("nan"))])
        self.assertEqual(report["corners"][1]["status"], "fail")


def binding(**overrides) -> dict:
    path, record_id, amp = bt.seed_provenance(SEED_CSV, REPO_ROOT, bt.DEFAULT_STARTUP_BODY)
    base = {"seed_path": path, "seed_record": record_id, "seed_amp": amp, "msense_w": "10u",
            "amp": bt.amp_cards(AMP.read_text())}
    base.update(overrides)
    return base


class SpecTests(unittest.TestCase):
    TEMPLATE = EXP_DIR / "testbench" / f"{STEM}.record-spec.json"

    def spec(self, **overrides) -> dict:
        return bt.expand_spec(json.loads(self.TEMPLATE.read_text()), binding(**overrides))

    def test_columns_expand_over_codes_and_the_transient_label(self):
        extra = self.spec()["extra_columns"]
        self.assertEqual(extra["mos_section"]["sf_code127"], "mos_sf")
        self.assertEqual(extra["mos_section"]["fs_tranval"], "mos_fs")
        self.assertEqual(extra["hbt_section"]["wcs_code255"], "hbt_wcs")
        self.assertEqual(len(extra["msense_w"]), 5 * (len(bt.ALL_CODES) + 1))
        self.assertEqual(set(extra["msense_w"].values()), {"10u"})
        self.assertEqual(extra["mos_section"].get("sf_code0", None), "mos_sf",
                         "a row outside the grid is harmless; the adapter keys by the row's label")

    def test_provenance_states_both_amplifiers_and_the_seed_record(self):
        data = self.spec()
        provenance = data["Netlist provenance"]
        self.assertIn(str(SEED_CSV.relative_to(REPO_ROOT)), provenance)
        self.assertIn(SEED_CSV.stem, provenance)
        self.assertIn("XMN1-XMN4 sg13_hv_nmos l=1u m=1 ng=1 w=10u -- NOT the XMN1-XMN4", provenance)
        self.assertIn("XMN1 sg13_hv_nmos l=4u m=1 ng=1 w=40u", data["Devices"])
        self.assertIn("XMTAIL sg13_hv_pmos l=1u m=1 ng=1 w=10u", data["Devices"])
        self.assertNotIn("@@", json.dumps({k: v for k, v in data.items() if k != "_comment"}))

    def test_the_seed_amplifier_is_never_assumed_to_be_stale(self):
        self.assertNotIn("pre-resize", self.TEMPLATE.read_text().split('"Netlist provenance"')[1]
                         .split('"PDK"')[0])
        fresh = self.spec(seed_amp="XMN1-XMN4 sg13_hv_nmos l=4u m=1 ng=1 w=40u")
        self.assertIn("the same XMN1-XMN4 cards", fresh["Netlist provenance"])
        lost = self.spec(seed_amp="not readable from git history")
        self.assertIn("not established", lost["Netlist provenance"])


class CampaignCase(unittest.TestCase):
    """A prepared batch work directory with submission identities and reports
    shaped like `klt sim`'s: each analysis declares its own measurements."""

    OP_NAMES = ("sns1_v", "sns2_v", "fb_v", "vref_v", "det_v", "vbeq3_v", "i_mkfb_a")
    TRAN_NAMES = ("sns1_v", "sns2_v", "fb_v", "det_v", "vbeq3_v", "i_mkfb_a",
                  "vref_2ms_v", "vref_3ms_v")
    prepare = PrepareTests.prepare

    def campaign(self, work: Path, shards: list) -> None:
        self.prepare(str(work))
        (work / "manifest.tsv").write_text("".join(s.manifest_row() + "\n" for s in shards))
        for shard in shards:
            report_path = work / shard.report
            extras = ["--extra", str(SEED_CSV)]
            for verb in ("begin", "commit"):
                if verb == "commit":
                    report_path.write_text('{"status": "pass"}')
                args = [str(work / shard.request), str(report_path), *extras] if verb == "begin" \
                    else [str(report_path)]
                subprocess.run([sys.executable, str(HARNESS_DIR / "submission_identity.py"), verb, *args],
                               check=True, capture_output=True)
            names = self.OP_NAMES if shard.kind == bt.KIND_OP else self.TRAN_NAMES
            corners = []
            for code in shard.codes:
                for temp in shard.temps:
                    make = op_corner("x", code, temp, shard.vdd) if shard.kind == bt.KIND_OP \
                        else tran_corner("x")
                    suffix = f"/params:trim_code={code}" if shard.kind == bt.KIND_OP else ""
                    make.update(corner_id=f"{shard.label}/novdd/{temp}C{suffix}")
                    make.pop("supply_v")
                    if shard.kind != bt.KIND_OP:
                        make.pop("params", None)
                    corners.append(make)
            (work / shard.fixed_report).write_text(json.dumps({
                "status": "pass", "corners": corners,
                "measurements": [{"name": n, "unit": None, "limits": None} for n in names]}))

    def merge(self, work: Path, shards: list) -> dict:
        points = work / "points.json"
        points.write_text(json.dumps({"points": bt.expected_points(shards)}))
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            bt.main(["merge", "--manifest", str(work / "manifest.tsv"), "--work", str(work),
                     "--expect-grid", str(points), "-o", str(work / "merged.json")])
        return json.loads((work / "merged.json").read_text())


class MergeEntryTests(CampaignCase):
    ANCHORS = bt.sanity_plan()

    def test_the_two_analyses_merge_with_their_own_declarations(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            self.campaign(work, self.ANCHORS)
            merged = self.merge(work, self.ANCHORS)
        self.assertEqual({m["name"] for m in merged["measurements"]},
                         set(self.OP_NAMES) | set(self.TRAN_NAMES))
        self.assertEqual(len(merged["corners"]), 2)
        self.assertIn("amp", merged[bt.BINDING_KEY])

    def test_shards_of_one_analysis_must_still_agree(self):
        shards = [bt.shard_plan()[0], bt.shard_plan()[1]]
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            self.campaign(work, shards)
            path = work / shards[1].fixed_report
            report = json.loads(path.read_text())
            report["measurements"].pop()
            path.write_text(json.dumps(report))
            with self.assertRaises(mbs.ShardError):
                self.merge(work, shards)

    def test_a_sanity_run_cannot_change_the_batch_binding(self):
        with tempfile.TemporaryDirectory() as td:
            work = self.prepare(td)
            before = (work / bt.BINDING_FILE).read_bytes()
            other = work / "20260101-000000-00000000.csv"
            other.write_text(SEED_CSV.read_text())
            self.prepare(td, mode="sanity", seed_csv=str(other), osdi_dir="/o", bundle="/b")
            self.assertEqual((work / bt.BINDING_FILE).read_bytes(), before)

    def test_a_work_dir_re_prepared_after_submission_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            self.campaign(work, self.ANCHORS)
            self.prepare(td, msense_w="20u", seed_csv=str(SEED_CSV))
            (work / "manifest.tsv").write_text("".join(s.manifest_row() + "\n" for s in self.ANCHORS))
            with self.assertRaises(SystemExit) as ctx:
                self.merge(work, self.ANCHORS)
        self.assertIn("re-prepared", str(ctx.exception))


class RecordTests(CampaignCase):
    def publish(self, work: Path, passing=lambda shard, code: True, deck_text=None):
        self.prepare(str(work))
        bound = json.loads((work / bt.BINDING_FILE).read_text())
        (work / "corner.log").write_text("log\n")
        (work / "corner.cir").write_text(deck_text or AMP.read_text().replace(".end\n", "\n"))
        corners = full_grid(passing)
        for corner in corners:
            corner["artifacts"] = {"log": str(work / "corner.log"), "deck": "corner.cir"}
        report = {"status": "pass", "corners": corners, bt.BINDING_KEY: bound}
        for key, value in (("passed", "pass"), ("failed", "fail")):
            report[key] = sum(c["status"] == value for c in corners)
        report["status"] = "fail" if report["failed"] else "pass"
        (work / "report.json").write_text(json.dumps(report))
        root = work / "repo"
        args = argparse.Namespace(
            report=str(work / "report.json"), work=str(work), repo_root=str(root),
            spec=str(SpecTests.TEMPLATE), experiment=str(root / "sim" / "closed-loop-vref-boxtc-trim"),
            record_id="20260101-000000-abc1234")
        store = FakeStore()
        cwd = os.getcwd()
        os.chdir(work)
        try:
            with mock.patch("sys.stdout", new_callable=io.StringIO):
                bt.record(args, store=store)
        finally:
            os.chdir(cwd)
        return root, store

    def test_record_and_both_companions_publish_under_one_id(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = self.publish(Path(td).resolve())
            names = {p.name for p in (root / "sim/closed-loop-vref-boxtc-trim/records").iterdir()}
        self.assertLessEqual({f"20260101-000000-abc1234{s}" for s in
                              (".csv", ".md", "-report.json", "-boxtc.csv", "-trimdtc.csv")}, names)

    def test_an_underivable_companion_publishes_nothing(self):
        anchors_only = lambda shard, code: shard.label == "typ" and code == 128 and shard.vdd == 3.30
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(SystemExit) as ctx:
                self.publish(Path(td).resolve(), passing=anchors_only)
            self.assertIn("neighbour", str(ctx.exception))
            self.assertFalse((Path(td) / "repo").exists())

    def test_a_deck_with_another_amplifier_is_refused(self):
        stale = AMP.read_text().replace("w=40u l=4u", "w=10u l=1u")
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(SystemExit) as ctx:
                self.publish(Path(td).resolve(), deck_text=stale)
            self.assertIn("simulated deck", str(ctx.exception))
            self.assertFalse((Path(td) / "repo").exists())


class RunnerTests(unittest.TestCase):
    def test_runner_names_the_sanity_point_the_module_writes(self):
        text = RUNNER.read_text()
        self.assertIn(f'SANITY_OP="{bt.sanity_plan()[0].sid}"', text)
        self.assertIn('"sanity-report-${SANITY_OP}.json"', text)
        self.assertEqual([s.kind for s in bt.sanity_plan()], [bt.KIND_OP, bt.KIND_TRAN],
                         "the transient twin is prepared with the anchor and rides the grid")
        self.assertIn('--anchor "vref_v=${ANCHOR_VREF_V}:${ANCHOR_TOL_V}"', text)
        self.assertNotIn("vref_3ms_v=${ANCHOR_VREF_V}", text,
                         "the pre-dispatch gate is one .op point; the transient path is gated by validate")
        self.assertIn("sanity_anchors.py", text)
        # the record gate runs after the campaign; `record` re-runs it itself
        self.assertEqual(text.count('bt_validate "${WORK}/report-enriched.json"'), 1)
        self.assertIn('"${BT_PY}" record "${WORK}/report-enriched.json"', text)
        for banned in ("ngspice -b", "xargs -P", "parallel", "nohup", "setsid", "--magnitude"):
            self.assertNotIn(banned, text)

    def test_runner_leaves_the_fallback_body_to_fixup(self):
        """Issue #980: the manifest's fixed-body column is the unbound
        fallback's destination and its body column the regenerated source.
        The runner writes no fallback ahead of fixup -- nothing is piped
        through sed into it -- and hands fixup the two under their own flags,
        never swapped. (The loop itself runs end to end in
        test_harness_runners.TrimRunnerFixupTests.)"""
        text = RUNNER.read_text()
        self.assertIn('--body "${WORK}/${fbody}" \\', text)
        self.assertIn('--body-source "${WORK}/${body}" \\', text)
        self.assertNotIn('--body "${WORK}/${body}"', text)
        self.assertNotIn('--body-source "${WORK}/${fbody}"', text)
        self.assertNotRegex(text, r"\bsed\b")
        self.assertNotIn('> "${WORK}/${fbody}"', text)
        shard = bt.shard_plan()[0]
        self.assertEqual((shard.body, shard.fixed_body),
                         (f"body-{shard.sid}.spice", f"body-fixed-{shard.sid}.spice"))

    def test_legacy_loop_and_templates_are_gone(self):
        """The legacy pair still carried the pre-resize amplifier (#946); the
        body + request pair is the point definition now."""
        self.assertFalse((EXP_DIR / "run_pvt_sweep.sh").exists())
        self.assertFalse((EXP_DIR / "testbench" / "tb_closed_loop_vref_boxtc_trim.spice.tmpl").exists())
        self.assertTrue(os.access(RUNNER, os.X_OK))
        self.assertEqual(sorted(p.name for p in (EXP_DIR / "testbench").iterdir()), sorted([
            f"{STEM}.body.spice.tmpl", f"{STEM}.request.json.tmpl", f"{STEM}.tran.body.spice.tmpl",
            f"{STEM}.tran.request.json.tmpl", f"{STEM}.record-spec.json"]))


if __name__ == "__main__":
    unittest.main()
