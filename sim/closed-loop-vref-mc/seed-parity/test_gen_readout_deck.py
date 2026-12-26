#!/usr/bin/env python3
"""Self-test of gen_readout_deck.py (issue #967). Stdlib only: no simulator, no PDK.

Guards the device table and instance naming against a synthetic deck, the
read-out block's placement (campaign deck unchanged, block after the campaign's
own prints), the host-invariant deck hash, the log parser's refusal of a missing
or unexpected value, the compare verdicts, and -- for every read-out committed
under results/ -- that it is still bound to the frozen template it names: the
re-rendered campaign deck's host-invariant sha256, the (device, parameter) sequence,
the record row its `.op` values reproduce, the control's seed-invariance and the
mismatch draws' seed-dependence.
"""

from __future__ import annotations

import contextlib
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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "harness"))
import gen_readout_deck as g  # noqa: E402

RUN_ID = "0123456789abcdef" * 2
SEED_CSV = g.REPO_ROOT / "sim/closed-loop-startup/records/20261118-082945-3e600d97.csv"
TEMPLATE_IN_TREE = "sim/closed-loop-vref-mc/testbench/tb_closed_loop_vref_mc.spice.tmpl"
# deck tree -> the fleet draws record whose nominal/negctrl rows its read-outs reproduce
RECORDS = {
    "b03b10b7": "sim/closed-loop-vref-mc/records/20261121-194338-b03b10b7-draws.csv",
    "1d814893": "sim/closed-loop-vref-mc/records/20261224-210624-ba3631ae-draws.csv",
}
PROBES = ("nominal_d0", "nominal_d1", "negctrl_d0", "negctrl_d1")
OP_TO_RECORD = [("fb", "fb_v"), ("sns1", "sns1_v"), ("sns2", "sns2_v"),
                ("vref", "vref_v"), ("det", "det_v"), ("i_mkfb", "i_mkfb_a")]

SYNTHETIC = """* header
* Generated for: point=@@POINT_LABEL@@ mode=@@MISMATCH_MODE@@
* corner=@@CORNER_LABEL@@ temp=@@TEMP_C@@C vdd=@@VDD@@V draw=@@DRAW_INDEX@@
* rndseed=@@SEED@@
.options rndseed=@@SEED@@
.nodeset v(fb)=@@FB_SEED@@ v(sns1)=@@SNS1_SEED@@ v(sns2)=@@SNS2_SEED@@ v(vref)=@@VREF_SEED@@
XM1 sns1 fb vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1
XQ1 sns1 sns1 vss vss npn13G2 Nx=1
XR2 sns2 cb2 sub! rppd w=2u l=82.7u m=1 b=0
XRPU vdd det sub! rhigh w=1u l=1411.3u m=1 b=0
XXTRIM tn0 cb3 sub! bandgap_trim
RS0 tn0 t001 {1e-3 + 1e12*(floor(trim_code/1))} m=1
.subckt bandgap_trim in out sub
.param trim_code=128
XRU1 in t001 sub rppd w=2u l=3.43u m=1 b=0
RU2 t001 out sub 1e3
.ends
.control
pre_osdi @@OSDI_DIR@@/psp103.osdi
op
print v(fb)
print v(sns1)
print v(sns2)
print v(vref)
print v(det)
print i(Vmkfb)
.endc
.end
"""
def banner(version: str) -> str:
    """What ngspice's `version` command prints into a batch log."""
    return f"******\n** ngspice-{version} : Circuit level simulation program\n** stand-in\n******\n"


RECORD_OP = ["2.491875e+00", "7.047874e-01", "7.065184e-01", "1.064120e+00", "8.503001e-03",
             "9.559805e-14"]


def synth_devices():
    return [("mos", "n.xm1.nsg13_hv_pmos", ("w", "l", "delvto", "factuo")),
            ("hbt", "q.xq1.qnpn13g2", ("area",)),
            ("res", "n.xr2.nr1", ("nsmm_rsh", "nsmm_w", "nsmm_l")),
            ("res", "n.xrpu.nr1", ("nsmm_rsh", "nsmm_w", "nsmm_l")),
            ("res", "n.xxtrim.xru1.nr1", ("nsmm_rsh", "nsmm_w", "nsmm_l"))]


def synth_log(drop=None, version="47"):
    lines = [f"v({n}) = {v}" for n, v in
             [("fb", RECORD_OP[0]), ("sns1", RECORD_OP[1]), ("sns2", RECORD_OP[2]),
              ("vref", RECORD_OP[3]), ("det", RECORD_OP[4])]]
    lines.append(f"i(vmkfb) = {RECORD_OP[5]}")
    rows = [f"@{d}[{p}] = 1.00000000000000000e+00" for _, d, ps in synth_devices() for p in ps]
    body = "\n".join(lines + [r for i, r in enumerate(rows) if i != drop]) + "\n"
    return (banner(version) if version else "") + body


def fake_ctx():
    row = {"fb_final_v": "2.5", "sns1_final_v": "0.7", "sns2_final_v": "0.7", "vref_final_v": "1.05"}
    seeds = {(c, str(t), "3.30"): row for c, t in
             (("typ", 27), ("bcs", -40), ("bcs", 125), ("wcs", -40), ("wcs", 125))}
    return {"seeds": seeds, "seed_csv": "x.csv", "seed": g.SEED, "pdk": "ihp-sg13g2",
            "pdk_root": "/pdk", "osdi_dir": "/pdk/osdi", "msense_w": "10u", "dut_sha": "core=1"}


def render_frozen(tree: str, point: str, draw: int, **overrides) -> tuple[str, list]:
    """The frozen tree's campaign deck for one draw, through the campaign's renderer."""
    ctx = {**fake_ctx(), "seeds": g.load_seeds(SEED_CSV), **overrides}
    deck = g.vm.render_deck((HERE / f"tb_closed_loop_vref_mc.{tree}.spice.tmpl").read_text(),
                            ctx, point, draw)
    return deck, g.mismatch_devices(deck)


def run_main(argv: list[str]) -> int:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return g.main(argv)


def write_csv(path: Path, rows: list[list[str]]) -> str:
    with path.open("w", newline="") as fh:
        csv.writer(fh, lineterminator="\n").writerows(rows)
    return str(path)


class DeviceTable(unittest.TestCase):
    def test_names_families_and_deck_order(self):
        deck = g.vm.render_deck(SYNTHETIC, fake_ctx(), "nominal", 0)
        self.assertEqual(g.mismatch_devices(deck), synth_devices())

    def test_unknown_wrapper_is_refused(self):
        deck = g.vm.render_deck(SYNTHETIC, fake_ctx(), "nominal", 0)
        with self.assertRaises(SystemExit):
            g.mismatch_devices(deck.replace("XXTRIM tn0 cb3 sub! bandgap_trim\n",
                                            "XC1 tn0 cb3 capa c=1f\n"))

    def test_unbalanced_subckt_is_refused(self):
        with self.assertRaises(SystemExit):
            g.mismatch_devices("XM1 a b c d sg13_hv_pmos w=1u l=1u\n.subckt x a b\n")

    def test_frozen_templates_cover_every_mismatch_device(self):
        for tree in RECORDS:
            deck, devices = render_frozen(tree, "nominal", 0)
            fams = [f for f, _, _ in devices]
            self.assertEqual((fams.count("mos"), fams.count("hbt"), fams.count("res")), (17, 3, 258))
            self.assertEqual(sum(len(p) for _, _, p in devices), 845)
            names = [d for _, d, _ in devices]
            for expected in ("q.xq2.qnpn13g2", "n.xxtrim.xru255.nr1", "n.xmkfb.nsg13_hv_nmos"):
                self.assertIn(expected, names)

    def test_frozen_templates_differ_only_in_the_amplifier_resize(self):
        old = (HERE / "tb_closed_loop_vref_mc.b03b10b7.spice.tmpl").read_text().splitlines()
        new = (HERE / "tb_closed_loop_vref_mc.1d814893.spice.tmpl").read_text().splitlines()
        self.assertEqual(len(old), len(new))
        changed = [(a, new[i]) for i, a in enumerate(old) if a != new[i]]
        self.assertEqual([a.split()[0] for a, _ in changed], ["XMN1", "XMN2", "XMN3", "XMN4"])
        self.assertTrue(all("w=10u l=1u" in a and "w=40u l=4u" in b for a, b in changed))

    def test_frozen_templates_are_their_git_trees(self):
        for tree in RECORDS:
            spec = f"{tree}:{TEMPLATE_IN_TREE}"
            try:
                shown = subprocess.run(["git", "-C", str(g.REPO_ROOT), "show", spec],
                                       capture_output=True, check=True).stdout
            except (OSError, subprocess.CalledProcessError):
                self.skipTest(f"{spec} is not in this checkout's history")
            self.assertEqual(shown, (HERE / f"tb_closed_loop_vref_mc.{tree}.spice.tmpl").read_bytes())


class ReadoutBlock(unittest.TestCase):
    def test_block_sits_after_the_campaign_prints_and_leaves_the_deck_intact(self):
        deck = g.vm.render_deck(SYNTHETIC, fake_ctx(), "nominal", 0)
        devices = synth_devices()
        out = g.append_readout(deck, devices, RUN_ID)
        i = out.index("\n" + g.READOUT_BEGIN + "\n") + 1
        j = out.rfind("\n.endc") + 1
        self.assertEqual(out[:i], deck[:deck.rfind("\n.endc") + 1])
        self.assertEqual(out[j:], ".endc\n.end\n")
        self.assertIn("print i(Vmkfb)\n", out[:i])
        lines = out[i:j].splitlines()
        self.assertEqual((lines[0], lines[6:9]),
                         (g.READOUT_BEGIN, ["echo readout_run_id " + RUN_ID, "version", "set numdgt=17"]))
        self.assertEqual(len(lines), 9 + len(devices))
        prints = lines[9:]
        self.assertEqual(prints[2:4], ["print @n.xr2.nr1[nsmm_rsh] @n.xr2.nr1[nsmm_w] @n.xr2.nr1[nsmm_l]",
                                        "print @n.xrpu.nr1[nsmm_rsh] @n.xrpu.nr1[nsmm_w] "
                                        "@n.xrpu.nr1[nsmm_l]"])
        self.assertEqual(prints[0], "print @n.xm1.nsg13_hv_pmos[w] @n.xm1.nsg13_hv_pmos[l] "
                         "@n.xm1.nsg13_hv_pmos[delvto] @n.xm1.nsg13_hv_pmos[factuo]")
        self.assertEqual(prints[1], "print @q.xq1.qnpn13g2[area]")
        self.assertEqual(g.campaign_part(out), deck)

    def test_block_is_removed_whatever_follows_the_control_block(self):
        head, rest = SYNTHETIC.split(".subckt bandgap_trim", 1)
        subckt, control = ".subckt bandgap_trim" + rest.split(".control", 1)[0], \
            ".control" + rest.split(".control", 1)[1]
        moved = g.vm.render_deck(head + control + subckt, fake_ctx(), "nominal", 0)
        self.assertLess(moved.index("\n.endc"), moved.index("\n.subckt"))
        self.assertEqual(g.campaign_part(g.append_readout(moved, synth_devices(), RUN_ID)), moved)
        tampered = g.append_readout(moved, synth_devices(), RUN_ID).replace("set numdgt=17", ".options gmin=1")
        with self.assertRaises(SystemExit):
            g.campaign_part(tampered)

    def test_deck_without_control_block_is_refused(self):
        with self.assertRaises(SystemExit):
            g.append_readout("* no control here\n.end\n", synth_devices(), RUN_ID)
        with self.assertRaises(SystemExit):
            g.campaign_part("* no block here\n")

    def test_canonical_deck_hash_ignores_host_paths_and_dut_sha(self):
        for tree in RECORDS:
            template = (HERE / f"tb_closed_loop_vref_mc.{tree}.spice.tmpl").read_text()
            ctx = {**fake_ctx(), "seeds": g.load_seeds(SEED_CSV)}
            hashes = {g.canonical_deck_sha256(template, {**ctx, "pdk_root": root,
                                                         "osdi_dir": f"{root}/osdi", "dut_sha": sha},
                                              "nominal", 0)
                      for root, sha in (("/opt/pdk", "core=1"), ("/pdk", "core=2"), ("/", "x"))}
            self.assertEqual(len(hashes), 1)

    def test_lib_chain_follows_indented_includes(self):
        with tempfile.TemporaryDirectory() as td:
            models = Path(td)
            (models / "corner.lib").write_text(".LIB a\n  .include a_mod.lib\n.ENDL a\n"
                                               ".LIB b\n.include b_mod.lib\n.ENDL b\n")
            (models / "a_mod.lib").write_text(".include parm.lib\n")
            (models / "b_mod.lib").write_text("x")
            (models / "parm.lib").write_text("y")
            (models / "unused.lib").write_text("z")
            chain = g.lib_chain(models, f'.lib "{models}/corner.lib" a\n')
        self.assertEqual(sorted(chain), ["a_mod.lib", "b_mod.lib", "corner.lib", "parm.lib"])

    def test_lib_chain_reads_quoted_paths_holding_spaces(self):
        with tempfile.TemporaryDirectory() as td:
            models = Path(td) / "IHP PDK"
            models.mkdir()
            (models / "corner.lib").write_text('.include "a mod.lib"\n')
            (models / "a mod.lib").write_text("x")
            chain = g.lib_chain(models, f'.lib "{models}/corner.lib" a\n')
        self.assertEqual(sorted(chain), ["a mod.lib", "corner.lib"])

    def test_lib_chain_refuses_an_incomplete_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            models = Path(td)
            (models / "corner.lib").write_text(".include gone.lib\n")
            for card in (f'.lib "{models}/corner.lib" a\n',  # an include is missing
                         f'.lib "{models}/absent.lib" a\n',  # the library itself is
                         f".lib {models}/two words.lib a\n"):  # unquoted space
                with self.subTest(card), self.assertRaisesRegex(SystemExit, "incomplete library inventory"):
                    g.lib_chain(models, card)


class RenderParse(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = Path(self._td.name)
        (self.td / "tb.spice.tmpl").write_text(SYNTHETIC)
        self.deck, self.prov, self.csv = (self.td / n for n in ("d.spice", "d.json", "d.csv"))

    def tearDown(self):
        self._td.cleanup()

    def render(self, pdk_root="/pdk", dut_sha="core=1"):
        return run_main(["render", "nominal", "--draw", "0", "-o", str(self.deck),
                         "--provenance", str(self.prov), "--template", str(self.td / "tb.spice.tmpl"),
                         "--seed-csv", str(SEED_CSV), "--pdk-root", pdk_root, "--dut-sha", dut_sha])

    def parse(self, log_text, *extra, run_id=None):
        run_id = run_id or json.loads(self.prov.read_text())["run_id"]
        log_text = f"readout_run_id {run_id}\n" + log_text
        log = self.td / "d.log"
        log.write_text(log_text)
        return run_main(["parse", "--deck", str(self.deck), "--log", str(log),
                         "--provenance", str(self.prov), "--csv", str(self.csv), *extra])

    def test_render_then_parse(self):
        self.assertEqual(self.render(), 0)
        meta = json.loads(self.prov.read_text())
        self.assertEqual((meta["point"], meta["draw_index"], meta["seed"]), ("nominal", 0, 20260909))
        self.assertEqual(meta["sections"], {"hbt": "hbt_typ_mismatch", "mos": "mos_tt_mismatch",
                                            "res": "res_typ_mismatch"})
        self.assertEqual((meta["deck"]["n_values"], meta["deck"]["tree"]), (14, None))
        self.assertIn(".options rndseed=20260909\n", self.deck.read_text())
        self.assertEqual(self.parse(synth_log()), 0)
        with self.csv.open(newline="") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[0], g.CSV_HEADER)
        self.assertEqual([(r[0], r[1], r[2]) for r in rows[1:]],
                         [(f, d, p) for f, d, ps in synth_devices() for p in ps])
        meta = json.loads(self.prov.read_text())
        self.assertEqual([meta["op"][k] for k, _ in OP_TO_RECORD], RECORD_OP)
        self.assertEqual(meta["op"]["status"], "PASS")
        self.assertEqual((meta["engine"]["version"], meta["platform"]["machine"]),
                         ("ngspice-47", g.platform.machine()))
        self.assertEqual(meta["engine"]["banner"], banner("47").strip())
        self.assertIn("\nversion\n", self.deck.read_text())

    def test_records_the_installed_revision_from_either_marker_location(self):
        root = self.td / "pdk"
        (root / "ihp-sg13g2").mkdir(parents=True)
        real_lib_chain = g.lib_chain
        g.lib_chain = lambda *_: {}
        self.addCleanup(setattr, g, "lib_chain", real_lib_chain)

        def recorded():
            self.assertEqual(self.render(pdk_root=str(root)), 0)
            return json.loads(self.prov.read_text())["pdk"]

        self.assertIsNone(recorded()["fetched_version"])
        # Neither version is the repository pin, so the pin cannot stand in.
        (root / ".fetched-version").write_text("9.8.7\n")
        pdk = recorded()
        self.assertEqual(pdk["fetched_version"], "9.8.7")
        self.assertNotEqual(pdk["pinned_release_tag"], "v9.8.7")
        (root / "ihp-sg13g2" / ".fetched-version").write_text("6.5.4\n")
        self.assertEqual(recorded()["fetched_version"], "6.5.4")

    def test_parse_refuses_a_deck_from_another_draw(self):
        self.render()
        other = self.td / "other.spice"
        self.assertEqual(run_main(["render", "nominal", "--draw", "1", "-o", str(other),
                                   "--template", str(self.td / "tb.spice.tmpl"), "--seed-csv", str(SEED_CSV),
                                   "--pdk-root", "/pdk"]), 0)
        with self.assertRaises(SystemExit):
            run_main(["parse", "--deck", str(other), "--log", str(self.td / "no.log"),
                      "--provenance", str(self.prov), "--csv", str(self.csv)])
        with self.assertRaises(SystemExit):
            g.deck_header("* no header\n")

    def test_parse_refuses_a_missing_or_unexpected_value(self):
        self.render()
        with self.assertRaises(SystemExit):
            self.parse(synth_log(drop=4))
        with self.assertRaises(SystemExit):
            self.parse(synth_log() + "@n.bogus.nr1[nsmm_l] = 1.00000000000000000e+00\n")

    def test_parse_refuses_a_log_that_does_not_name_one_engine(self):
        self.render()
        for log in (synth_log(version=None), synth_log() + banner("42")):
            with self.assertRaisesRegex(SystemExit, "version banners"):
                self.parse(log)
        self.assertFalse(self.csv.exists())

    def test_unsolved_draw_is_fail(self):
        self.render()
        self.assertEqual(self.parse(synth_log() + "Simulation interrupted\n"), 0)
        self.assertEqual(json.loads(self.prov.read_text())["op"]["status"], "FAIL")

    def test_deck_hash_is_the_same_from_another_host_layout(self):
        # "/pdk" also occurs inside the template's literal "sim/pdk.json" comment.
        (self.td / "tb.spice.tmpl").write_text("* see sim/pdk.json\n" + SYNTHETIC)
        hashes = set()
        for root in ("/opt/pdk", "/pdk", "/Users/me/pdk"):
            self.render(pdk_root=root, dut_sha=f"core={root}")
            hashes.add(json.loads(self.prov.read_text())["deck"]["campaign_deck_sha256"])
        self.assertEqual(len(hashes), 1)

    def test_parse_refuses_another_runs_deck_or_log(self):
        self.render()
        first_deck, first_prov = self.deck.read_text(), self.prov.read_text()
        first_id = json.loads(first_prov)["run_id"]
        # Same point, draw, seed and devices from another template: only the content differs.
        (self.td / "tb.spice.tmpl").write_text(SYNTHETIC.replace("w=10u l=1u", "w=40u l=4u"))
        self.render()
        second_id = json.loads(self.prov.read_text())["run_id"]
        self.assertNotEqual(first_id, second_id)
        self.prov.write_text(first_prov)  # the newer deck beside the older sidecar
        with self.assertRaisesRegex(SystemExit, "is not the deck"):
            self.parse(synth_log())
        self.deck.write_text(first_deck)  # matching deck and sidecar, the other run's log
        for log_id in (second_id, "f" * 32):
            with self.assertRaisesRegex(SystemExit, "is not the log"):
                self.parse(synth_log(), run_id=log_id)
        with self.assertRaisesRegex(SystemExit, "is not the log"):
            self.parse(f"readout_run_id {second_id}\n" + synth_log())  # two identifiers
        self.assertFalse(self.csv.exists())
        self.assertEqual(self.prov.read_text(), first_prov)
        self.assertEqual(self.parse(synth_log()), 0)

    def test_render_refusals(self):
        with self.assertRaises(SystemExit):
            run_main(["render", "nominal", "--draw", "0", "-o", str(self.deck), "--template",
                      str(self.td / "missing.tmpl"), "--seed-csv", str(SEED_CSV), "--pdk-root", "/pdk"])
        with self.assertRaises(SystemExit):
            run_main(["render", "nominal", "--draw", "0", "-o", str(self.deck), "--template",
                      str(self.td / "tb.spice.tmpl"), "--seed-csv", str(self.td / "missing.csv"),
                      "--pdk-root", "/pdk"])
        with mock.patch.dict(os.environ), self.assertRaises(SystemExit):
            os.environ.pop("PDK_ROOT", None)
            run_main(["render", "nominal", "--draw", "0", "-o", str(self.deck), "--template",
                      str(self.td / "tb.spice.tmpl"), "--seed-csv", str(SEED_CSV)])


class Compare(unittest.TestCase):
    ROWS = [["mos", "n.xm1.nsg13_hv_pmos", "delvto", "1.00000000000000000e-03"],
            ["mos", "n.xm1.nsg13_hv_pmos", "w", "9.99999999999999998e-06"],
            ["hbt", "q.xq1.qnpn13g2", "area", "1.10000000000000000e+00"],
            ["res", "n.xr1.nr1", "nsmm_rsh", "0.00000000000000000e+00"]]

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def two(self, other: list[list[str]], header=("family", "device", "param", "value")):
        a = write_csv(self.td / "a.csv", [list(header)] + self.ROWS)
        b = write_csv(self.td / "b.csv", [list(header)] + other)
        return g.compare(a, b, 1e-12, 10)

    def test_same(self):
        code, text = self.two([r[:] for r in self.ROWS])
        self.assertEqual((code, text.splitlines()[-1]), (0, "verdict: SAME"))
        self.assertIn("within rtol: 4/4   differing: 0", text)

    def test_differ(self):
        rows = [r[:] for r in self.ROWS]
        rows[0][3] = "1.01000000000000000e-03"
        rows[2][3] = "1.20000000000000000e+00"
        code, text = self.two(rows)
        self.assertEqual((code, text.splitlines()[-1]), (1, "verdict: DIFFER"))
        self.assertIn("within rtol: 2/4   differing: 2", text)
        self.assertIn("mos          2          1   1.000000e-05   9.900990e-03", text)
        self.assertIn("hbt          1          1   1.000000e-01   8.333333e-02", text)
        self.assertIn("n.xm1.nsg13_hv_pmos[delvto]: A=1.0000000000e-03 B=1.0100000000e-03 "
                      "|A-B|=1.000e-05 rel=9.901e-03", text)
        a = write_csv(self.td / "a.csv", [g.CSV_HEADER] + self.ROWS)
        b = write_csv(self.td / "b.csv", [g.CSV_HEADER] + rows)
        self.assertEqual(g.compare(a, b, 1e-3, 10)[0], 1)
        self.assertEqual(g.compare(a, b, 0.1, 10)[0], 0)

    def test_zero_against_zero_and_a_wider_tolerance(self):
        rows = [r[:] for r in self.ROWS]
        rows[3][3] = "-0.00000000000000000e+00"
        code, text = self.two(rows)
        self.assertEqual(code, 0)
        self.assertEqual([line.split() for line in text.splitlines() if line.startswith("res ")],
                         [["res", "1", "0", "0.000000e+00", "0.000000e+00"]])

    def test_not_comparable(self):
        code, text = self.two(self.ROWS[:-1])
        self.assertEqual(code, 2)
        self.assertIn("verdict: NOT COMPARABLE", text)
        self.assertIn("1 only in A", text)

    def test_refuses_a_non_readout_csv(self):
        a = write_csv(self.td / "a.csv", [["x", "y"], ["1", "2"]])
        with self.assertRaises(SystemExit):
            g.compare(a, a, 1e-12, 10)
        with self.assertRaises(SystemExit):
            g.compare(write_csv(self.td / "b.csv", [g.CSV_HEADER] + self.ROWS + [self.ROWS[0][:]]),
                      write_csv(self.td / "c.csv", [g.CSV_HEADER] + self.ROWS), 1e-12, 10)
        with self.assertRaises(SystemExit):
            g.compare(write_csv(self.td / "d.csv", [g.CSV_HEADER]),
                      write_csv(self.td / "e.csv", [g.CSV_HEADER]), 1e-12, 10)


    def test_cli_exit_status_separates_invalid_input_from_a_difference(self):
        good = write_csv(self.td / "a.csv", [g.CSV_HEADER] + self.ROWS)
        other = [r[:] for r in self.ROWS]
        other[0][3] = "2.0"
        cases = {"differ": ([g.CSV_HEADER] + other, 1),
                 "header": ([["x", "y"], ["1", "2"]], 3),
                 "value": ([g.CSV_HEADER, ["mos", "d", "w", "abc"]], 3),
                 "short row": ([g.CSV_HEADER, ["mos", "d"]], 3),
                 "surplus field": ([g.CSV_HEADER] + self.ROWS[:2] + [self.ROWS[2][:3] + ["1", "25"]]
                                   + self.ROWS[3:], 3),
                 "blank row": ([g.CSV_HEADER] + self.ROWS + [[]], 3),
                 "empty": ([g.CSV_HEADER], 3)}
        for name, (rows, code) in cases.items():
            with self.subTest(name):
                self.assertEqual(run_main(["compare", good, write_csv(self.td / "b.csv", rows)]), code)
        self.assertEqual(run_main(["compare", good, str(self.td / "missing.csv")]), 3)


class RunScript(unittest.TestCase):
    def test_refuses_a_destination_holding_an_earlier_run(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            out.mkdir()
            old = out / "readout_nominal_d0.readout.csv"
            old.write_text("older run\n")
            for name in ("psp103.osdi", "r3_cmc.osdi"):
                (Path(td) / name).write_text("")
            env = {**os.environ, "PDK_ROOT": td, "SG13G2_OSDI_DIR": td, "NGSPICE": "false"}
            r = subprocess.run(["bash", str(HERE / "run_readout.sh"), "nominal", "0", "-o", str(out)],
                               env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 4, r.stderr)
            self.assertEqual([p.name for p in out.iterdir()], [old.name])
            self.assertEqual(old.read_text(), "older run\n")

    def test_of_two_concurrent_calls_exactly_one_gets_the_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            for name in ("psp103.osdi", "r3_cmc.osdi"):
                (td / name).write_text("")
            # A slow python3 holds each caller between the destination check and its first
            # write, so both are past the check before either has rendered.
            bindir = td / "bin"
            bindir.mkdir()
            (bindir / "python3").write_text(f'#!/bin/sh\nsleep 1\nexec "{sys.executable}" "$@"\n')
            # A stand-in ngspice: echoes the deck's run id and solves to the deck's marked vref.
            (td / "log").write_text(synth_log())
            (bindir / "ngspice").write_text(
                '#!/bin/sh\n[ "$1" = -n ] || exit 0\n'
                "sed -n 's/^echo readout_run_id /readout_run_id /p' \"$3\"\n"
                "v=$(sed -n 's/^\\* marked vref //p' \"$3\")\n"
                f'sed "s/^v(vref) = .*/v(vref) = $v/" "{td}/log"\n')
            for tool in bindir.iterdir():
                tool.chmod(0o755)
            env = {**os.environ, "PDK_ROOT": tmp, "SG13G2_OSDI_DIR": tmp,
                   "NGSPICE": str(bindir / "ngspice"), "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
            out = td / "out"
            calls = {}
            for vref in ("1.125000e+00", "1.250000e+00"):
                template = td / f"{vref}.tmpl"
                template.write_text(f"* marked vref {vref}\n" + SYNTHETIC)
                calls[vref] = subprocess.Popen(
                    ["bash", str(HERE / "run_readout.sh"), "nominal", "0", "--template", str(template),
                     "--seed-csv", str(SEED_CSV), "-o", str(out)],
                    env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            errors = {vref: p.communicate(timeout=60)[1] for vref, p in calls.items()}
            self.assertEqual(sorted(p.returncode for p in calls.values()), [0, 4], errors)
            winner = next(v for v, p in calls.items() if p.returncode == 0)
            meta = json.loads((out / "readout_nominal_d0.provenance.json").read_text())
            self.assertEqual((meta["op"]["vref"], Path(meta["deck"]["template"]).name),
                             (winner, f"{winner}.tmpl"))
            self.assertIn(f"* marked vref {winner}\n", (out / "readout_nominal_d0.spice").read_text())


    def test_ngspice_cannot_see_files_in_the_destination_or_the_callers_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            for name in ("psp103.osdi", "r3_cmc.osdi"):
                (td / name).write_text("")
            out = td / "out"
            out.mkdir()
            shadow = "sg13g2_hbt_mod_mismatch.lib"
            for d in (out, td):
                (d / shadow).write_text("* a model file that must not reach the solve\n")
            # A stand-in ngspice that lists its working directory into the log, then fails.
            (td / "ngspice").write_text("#!/bin/sh\nls -A\nexit 1\n")
            (td / "ngspice").chmod(0o755)
            template = td / "tb.tmpl"
            template.write_text(SYNTHETIC)
            # Relative PDK and output paths must survive the change of directory.
            env = {**os.environ, "PDK_ROOT": ".", "SG13G2_OSDI_DIR": ".", "NGSPICE": str(td / "ngspice")}
            r = subprocess.run(["bash", str(HERE / "run_readout.sh"), "nominal", "0", "--template",
                                str(template), "--seed-csv", str(SEED_CSV), "-o", "out"],
                               cwd=td, env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertEqual((out / "readout_nominal_d0.log").read_text().split(),
                             ["readout_nominal_d0.spice"])
            self.assertIn(f"pre_osdi {td.resolve()}/psp103.osdi", (out / "readout_nominal_d0.spice").read_text())

    def test_ngspice_gets_no_user_setting_that_redirects_the_model_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            for name in ("psp103.osdi", "r3_cmc.osdi"):
                (td / name).write_text("")
            (td / ".spiceinit").write_text(f"set sourcepath = ( {td} $sourcepath )\n")
            # A stand-in ngspice that reports what could steer its model search, then fails.
            (td / "ngspice").write_text(
                '#!/bin/sh\necho "args=$*"\necho "input_dir=${NGSPICE_INPUT_DIR-unset}"\n'
                'echo "scripts=${SPICE_SCRIPTS-unset}${SPICE_LIB_DIR-unset}"\n'
                '[ "$HOME" -ef . ] && echo home=rundir\nls -A "$HOME"\nexit 1\n')
            (td / "ngspice").chmod(0o755)
            template = td / "tb.tmpl"
            template.write_text(SYNTHETIC)
            env = {**os.environ, "PDK_ROOT": tmp, "SG13G2_OSDI_DIR": tmp, "NGSPICE": str(td / "ngspice"),
                   "HOME": tmp, "NGSPICE_INPUT_DIR": tmp, "SPICE_SCRIPTS": tmp, "SPICE_LIB_DIR": tmp}
            r = subprocess.run(["bash", str(HERE / "run_readout.sh"), "nominal", "0", "--template",
                                str(template), "--seed-csv", str(SEED_CSV), "-o", str(td / "out")],
                               env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertEqual((td / "out" / "readout_nominal_d0.log").read_text().splitlines(),
                             ["args=-n -b readout_nominal_d0.spice", "input_dir=unset",
                              "scripts=unsetunset", "home=rundir", "readout_nominal_d0.spice"])

    def test_runs_and_records_the_engine_the_callers_relative_path_selects(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            for name in ("psp103.osdi", "r3_cmc.osdi"):
                (td / name).write_text("")
            # Two stand-in engines. The first on PATH is reached only from the caller's directory.
            for name, version in (("local-bin", "42"), ("later-bin", "47")):
                (td / name).mkdir()
                (td / f"{version}.log").write_text(synth_log(version=version))
                (td / name / "ngspice").write_text(
                    "#!/bin/sh\nsed -n 's/^echo readout_run_id /readout_run_id /p' \"$3\"\n"
                    f'cat "{td}/{version}.log"\n')
                (td / name / "ngspice").chmod(0o755)
            template = td / "tb.tmpl"
            template.write_text(SYNTHETIC)
            env = {**os.environ, "PDK_ROOT": tmp, "SG13G2_OSDI_DIR": tmp,
                   "PATH": os.pathsep.join(["local-bin", str(td / "later-bin"), os.environ["PATH"]])}
            env.pop("NGSPICE", None)
            for i, chosen in enumerate((None, "local-bin/ngspice")):
                r = subprocess.run(["bash", str(HERE / "run_readout.sh"), "nominal", "0", "--template",
                                    str(template), "--seed-csv", str(SEED_CSV), "-o", f"out{i}"],
                                   cwd=td, env={**env, **({"NGSPICE": chosen} if chosen else {})},
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                meta = json.loads((td / f"out{i}" / "readout_nominal_d0.provenance.json").read_text())
                self.assertEqual(meta["engine"]["version"], "ngspice-42")
                self.assertIn("engine=ngspice-42 ", r.stdout)

    def test_refuses_an_osdi_path_with_whitespace_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            osdi = td / "IHP PDK"
            osdi.mkdir()
            for name in ("psp103.osdi", "r3_cmc.osdi"):
                (osdi / name).write_text("")
            env = {**os.environ, "PDK_ROOT": tmp, "SG13G2_OSDI_DIR": str(osdi), "NGSPICE": "false"}
            r = subprocess.run(["bash", str(HERE / "run_readout.sh"), "nominal", "0", "-o", str(td / "out")],
                               env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 3, r.stderr)
            self.assertIn("whitespace", r.stderr)
            self.assertFalse((td / "out").exists())
            with self.assertRaisesRegex(SystemExit, "whitespace"):
                run_main(["render", "nominal", "--draw", "0", "-o", str(td / "deck.spice"),
                          "--pdk-root", tmp, "--osdi-dir", str(osdi)])


class CommittedResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = HERE / "results"
        cls.meta = {}
        for tree in RECORDS:
            for probe in PROBES:
                path = cls.results / tree / f"readout_{probe}.provenance.json"
                cls.meta[(tree, probe)] = json.loads(path.read_text())
                cls.meta[(tree, probe)]["_csv"] = path.with_name(f"readout_{probe}.readout.csv")
        cls.record_rows = {}
        for tree, record in RECORDS.items():
            with (g.REPO_ROOT / record).open(newline="") as fh:
                for row in csv.DictReader(fh):
                    cls.record_rows[(tree, row["point"], int(row["draw_index"]))] = row

    def test_every_probe_of_both_trees_is_committed(self):
        self.assertEqual(len(self.meta), 8)
        for (tree, probe), meta in self.meta.items():
            point, draw = probe.rsplit("_d", 1)
            self.assertEqual((meta["point"], meta["draw_index"]), (point, int(draw)))
            self.assertEqual(meta["seed"], g.SEED + int(draw))
            self.assertEqual(meta["mismatch_mode"], "mismatch" if point == "nominal" else "negctrl")
            self.assertEqual((meta["deck"]["tree"], meta["deck"]["n_values"]), (tree, 845))
            self.assertEqual(meta["deck"]["n_devices"], {"mos": 17, "hbt": 3, "res": 258})

    def test_still_bound_to_the_frozen_template(self):
        for (tree, probe), meta in self.meta.items():
            with self.subTest(tree=tree, probe=probe):
                template = HERE / f"tb_closed_loop_vref_mc.{tree}.spice.tmpl"
                self.assertEqual(meta["deck"]["template_sha256"], g.sha256_file(template))
                self.assertEqual(meta["deck"]["seed_csv"], str(SEED_CSV.relative_to(g.REPO_ROOT)))
                _, devices = render_frozen(tree, meta["point"], meta["draw_index"])
                ctx = {**fake_ctx(), "seeds": g.load_seeds(SEED_CSV)}
                self.assertEqual(g.canonical_deck_sha256(template.read_text(), ctx, meta["point"],
                                                         meta["draw_index"]),
                                 meta["deck"]["campaign_deck_sha256"])
                with meta["_csv"].open(newline="") as fh:
                    rows = list(csv.reader(fh))
                self.assertEqual(rows[0], g.CSV_HEADER)
                self.assertEqual([(r[0], r[1], r[2]) for r in rows[1:]],
                                 [(f, d, p) for f, d, ps in devices for p in ps])
                self.assertEqual(len(rows) - 1, meta["deck"]["n_values"])

    def test_op_values_reproduce_the_fleet_record(self):
        for (tree, probe), meta in self.meta.items():
            record = self.record_rows[(tree, meta["point"], meta["draw_index"])]
            with self.subTest(tree=tree, probe=probe):
                self.assertEqual([meta["op"][k] for k, _ in OP_TO_RECORD],
                                 [record[v] for _, v in OP_TO_RECORD])
                self.assertEqual((meta["op"]["status"], record["status"]), ("PASS", "PASS"))

    def test_control_does_not_vary_with_the_seed(self):
        for tree in RECORDS:
            with self.subTest(tree=tree):
                a = self.meta[(tree, "negctrl_d0")]["_csv"].read_bytes()
                self.assertEqual(a, self.meta[(tree, "negctrl_d1")]["_csv"].read_bytes())
                code, text = g.compare(str(self.meta[(tree, "negctrl_d0")]["_csv"]),
                                       str(self.meta[(tree, "negctrl_d1")]["_csv"]), 1e-12, 10)
                self.assertEqual((code, text.splitlines()[-1]), (0, "verdict: SAME"))
                with self.meta[(tree, "negctrl_d0")]["_csv"].open(newline="") as fh:
                    control = {(r["device"], r["param"]): r["value"] for r in csv.DictReader(fh)}
                self.assertEqual({v for (d, p), v in control.items() if p == "delvto"},
                                 {"0.00000000000000000e+00"})
                for param in ("factuo", "area", "nsmm_rsh", "nsmm_w", "nsmm_l"):
                    self.assertEqual({v for (d, p), v in control.items() if p == param},
                                     {"1.00000000000000000e+00"})

    def test_second_seed_moves_every_mismatch_value(self):
        for tree in RECORDS:
            with self.subTest(tree=tree):
                code, text = g.compare(str(self.meta[(tree, "nominal_d0")]["_csv"]),
                                       str(self.meta[(tree, "nominal_d1")]["_csv"]), 1e-12, 3)
                self.assertEqual((code, text.splitlines()[-1]), (1, "verdict: DIFFER"))
                self.assertIn("within rtol: 0/845   differing: 845", text)
                code, text = g.compare(str(self.meta[(tree, "nominal_d0")]["_csv"]),
                                       str(self.meta[(tree, "negctrl_d0")]["_csv"]), 1e-12, 3)
                self.assertEqual((code, text.splitlines()[-1]), (1, "verdict: DIFFER"))
                self.assertIn("within rtol: 0/845   differing: 845", text)

    def test_the_resize_moves_only_xmn1_4(self):
        a = str(self.meta[("b03b10b7", "nominal_d0")]["_csv"])
        b = str(self.meta[("1d814893", "nominal_d0")]["_csv"])
        code, text = g.compare(a, b, 1e-12, 20)
        self.assertEqual(code, 1)
        self.assertIn("within rtol: 829/845   differing: 16", text)
        listed = [line.split()[0] for line in text.splitlines() if line.startswith("  n.")]
        self.assertEqual(len(listed), 16)
        self.assertEqual(sorted({name.split(".")[1] for name in listed}),
                         ["xmn1", "xmn2", "xmn3", "xmn4"])
        old = g.load_readout(a)
        new = g.load_readout(b)
        for i in (1, 2, 3, 4):
            dev = f"n.xmn{i}.nsg13_hv_nmos"
            self.assertAlmostEqual(new[(dev, "delvto")][1] / old[(dev, "delvto")][1], 0.25, places=9)
            self.assertAlmostEqual(new[(dev, "factuo")][1] - 1, (old[(dev, "factuo")][1] - 1) / 4, places=12)
            self.assertAlmostEqual(new[(dev, "w")][1] - 40e-6, old[(dev, "w")][1] - 10e-6, places=15)
            self.assertAlmostEqual(new[(dev, "l")][1] - 4e-6, old[(dev, "l")][1] - 1e-6, places=15)


if __name__ == "__main__":
    unittest.main()
