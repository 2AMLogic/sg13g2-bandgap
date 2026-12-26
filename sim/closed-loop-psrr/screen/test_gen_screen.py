#!/usr/bin/env python3
"""Self-test of gen_screen.py (issue #971). Stdlib only: no simulator, no PDK.

Guards what the screen's evidence rests on: every candidate is a w/l edit on
the amplifier's own cards and nothing else (acceptance criterion 4), the deck
grammar (ids, wrap, the mismatch seed ahead of the `.lib` cards), the stage
layouts and sizes, the record path's grading of a returned log, and that the
committed decks, requests and results are the generator's own.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import math
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gen_screen as g  # noqa: E402

SEEDS = g.load_seeds(str(g.newest_seed_csv(g.SIM)))
CTX = {"seeds": SEEDS, "seed_csv": "seed.csv", "msense_w": "10u",
       "osdi_dir": "/opt/pdk/ihp-sg13g2/libs.tech/ngspice/osdi",
       "models_dir": "/opt/pdk/ihp-sg13g2/libs.tech/ngspice/models"}


def deck(cand="asbuilt", corner="bcs", temp=125, vdd=3.63, **kw) -> str:
    return g.render_deck(CTX, corner, temp, vdd, g.parse_edits(g.CANDIDATES[cand]), **kw)


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*args)


class Candidates(unittest.TestCase):
    def test_every_candidate_is_amp_w_or_l_only(self):
        for name, spec in g.CANDIDATES.items():
            with self.subTest(candidate=name):
                self.assertNotIn("_", name)  # the deck-id grammar splits on _
                for (dev, param), value in g.parse_edits(spec).items():
                    self.assertIn(dev, g.AMP_DEVICES)
                    self.assertIn(param, ("w", "l"))
                    self.assertTrue(value.endswith("u"))
                if name in g.FINALISTS:
                    param, devs = g.CHANGED[name]
                    self.assertEqual(set(g.parse_edits(spec)), {(d, param) for d in devs})
                    self.assertEqual(len(set(g.parse_edits(spec).values())), 1)

    def test_as_built_deck_passes_criterion_4_with_closed_loop_nodes(self):
        text = deck()
        self.assertEqual(g.amp_card_problems(text, {}), [])
        self.assertIn("XMP4 fb pn vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1", text)

    def test_every_candidate_deck_differs_only_in_its_named_sizes(self):
        for name, spec in g.CANDIDATES.items():
            with self.subTest(candidate=name):
                text = deck(name)
                self.assertEqual(g.amp_card_problems(text, g.parse_edits(spec)), [])
                for (dev, param), value in g.parse_edits(spec).items():
                    card = next(l for l in text.splitlines() if l.startswith(dev + " "))
                    self.assertIn(f" {param}={value} ", card + " ")

    def test_criterion_4_refuses_unnamed_and_wrong_changes(self):
        edits = g.parse_edits(g.CANDIDATES["xmp34-w5"])
        text = deck("xmp34-w5")
        self.assertEqual(g.amp_card_problems(text, edits), [])
        stranger = text.replace("XMP1 d1 sns2 tail vdd sg13_hv_pmos w=20u",
                                "XMP1 d1 sns2 tail vdd sg13_hv_pmos w=40u")
        self.assertEqual(g.amp_card_problems(stranger, edits),
                         ["XMP1 w=40u differs from the netlist's 20u and is not a named change"])
        self.assertTrue(g.amp_card_problems(deck(), edits))  # as built carries no named edit
        self.assertTrue(g.amp_card_problems(
            text.replace("XMP3 pn pn vdd vdd sg13_hv_pmos w=5u", "XMP3 pn pn vdd vdd sg13_hv_pmos w=6u"), edits))
        self.assertTrue(g.amp_card_problems(
            text.replace("XMP3 pn pn vdd vdd sg13_hv_pmos w=5u l=1u", "XMP3 pn pn vdd vdd sg13_hv_pmos w=5u l=2u"), edits))
        gone = "\n".join(l for l in text.splitlines() if not l.startswith("XMN2 ")) + "\n"
        self.assertIn("XMN2 absent from the deck", g.amp_card_problems(gone, edits))

    def test_apply_edits_needs_one_card_per_edit(self):
        body = "XMN1 d1 d1 vss vss sg13_hv_nmos w=40u l=4u ng=1 m=1\n"
        self.assertEqual(g.apply_edits(body, {("XMN1", "w"): "10u"}),
                         "XMN1 d1 d1 vss vss sg13_hv_nmos w=10u l=4u ng=1 m=1\n")
        self.assertEqual(g.apply_edits(body, {}), body)
        for bad in ({("XMN1", "x"): "1u"}, {("XMP9", "w"): "1u"}):
            with self.subTest(edit=bad), self.assertRaises(SystemExit):
                g.apply_edits(body, bad)
        for spec in ("XMN1.w=wide", "XM1.w=10", "XMN1.w"):
            with self.subTest(spec=spec), self.assertRaises(SystemExit):
                g.parse_edits(spec)


class DeckGrammar(unittest.TestCase):
    def test_wrap_is_the_corner_path_s(self):
        text = deck(corner="fs", temp=-40, vdd=2.97)
        tail = text[text.index("* ---- screen wrap"):]
        self.assertTrue(tail.rstrip("\n").endswith(".end"))
        self.assertEqual([l for l in tail.splitlines() if l.startswith(".meas")],
                         [f".meas ac {n} find vm(vref) at={at}" for n, at in g.MEAS])
        self.assertIn("\n.ac dec 30 1 1e9\n", tail)  # dot form: a bare `ac` card is an OSDI instance
        self.assertIn(".options temp=-40 tnom=27", tail)
        hbt, mos, res = g.sections("fs", False)
        self.assertEqual([l for l in tail.splitlines() if l.startswith(".lib")],
                         [f'.lib "{CTX["models_dir"]}/{lib}" {sec}'
                          for lib, sec in zip(g.CORNER_LIBS, (hbt, mos, res))])
        self.assertIsNone(re.search(r"@@[A-Z0-9_]+@@", text))  # every token filled
        self.assertNotIn(".options rndseed", text)

    def test_mismatch_sections_and_netlist_level_seed(self):
        text = deck(corner="bcs", mismatch=True, rndseed=20261225)
        tail = text[text.index("* ---- screen wrap"):]
        hbt, mos, res = g.sections("bcs", True)
        self.assertEqual((hbt, mos, res), ("hbt_bcs_mismatch", "mos_ff_mismatch", "res_bcs_mismatch"))
        libs = [l for l in tail.splitlines() if l.startswith(".lib")]
        self.assertEqual(len(libs), 3)
        self.assertTrue(all(l.endswith(s) for l, s in zip(libs, (hbt, mos, res))))
        # The seed is read before any agauss() the .lib cards pull in.
        first_lib = next(i for i, l in enumerate(tail.splitlines()) if l.startswith(".lib"))
        seed_line = tail.splitlines().index(".options rndseed=20261225")
        self.assertLess(seed_line, first_lib)
        # Only the .lib sections and the seed differ from the plain deck.
        plain = deck(corner="bcs")
        strip = lambda t: [l for l in t.splitlines() if not l.startswith((".lib", ".options rndseed="))]  # noqa: E731
        self.assertEqual(strip(plain), strip(text))
        self.assertEqual(g.amp_card_problems(text, {}), [])

    def test_node_seeds_are_the_grid_s_baked_row(self):
        row = g.seed_row(SEEDS, "bcs", 3.63, "seed.csv")
        self.assertIn(f".nodeset v(fb)={row['fb_final_v']} v(sns1)={row['sns1_final_v']} "
                      f"v(sns2)={row['sns2_final_v']} v(vref)={row['vref_final_v']}", deck())
        self.assertEqual(row["temp_c"], "125")
        self.assertIn("Vvdd vdd 0 DC 3.63 AC 1 0", deck())


class Stages(unittest.TestCase):
    def prepared(self, stage, *extra, n=3, step=1, span=2):
        """`prepare` into a temp dir kept alive for the test; (manifest, dir)."""
        td = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(td, ignore_errors=True))
        quiet(g.main, ["prepare", stage, "--work", str(td), *extra, "--seed", "20261225",
                       "--n", str(n), "--step-pct", str(step), "--span-pct", str(span)])
        return json.loads((td / f"manifest-{stage}.json").read_text()), td

    def test_screen_is_every_candidate_at_three_corners_in_one_request(self):
        manifest, _ = self.prepared("screen")
        self.assertEqual(len(manifest), 1)
        self.assertEqual(len(manifest[0]["ids"]), 3 * len(g.CANDIDATES))
        self.assertEqual({(u["corner"], u["temp"], u["vdd"]) for u in manifest[0]["units"]},
                         set(g.SCREEN_CORNERS))

    def test_grid_is_45_points_per_candidate(self):
        manifest, _ = self.prepared("grid")
        self.assertEqual([m["stem"] for m in manifest], ["grid"])
        self.assertEqual(len(manifest[0]["ids"]), 45 * (1 + len(g.FINALISTS)))
        for cand in ("asbuilt",) + g.FINALISTS:
            mine = [u for u in manifest[0]["units"] if u["cand"] == cand]
            self.assertEqual(len(mine), 45)
            self.assertEqual({(u["corner"], u["temp"], u["vdd"]) for u in mine},
                             {(c, t, v) for c in g.PROCESS for t in g.TEMPS for v in g.VDDS})
        self.assertEqual([m["stem"] for m in self.prepared("grid", "--candidates", "asbuilt")[0]], ["grid"])

    def test_pert_steps_the_one_changed_size_and_its_ids_name_it(self):
        manifest, td = self.prepared("pert", "--corner", "bcs:125:3.63", "--corner", "fs:125:2.97")
        self.assertEqual(len(manifest), 1)
        units = manifest[0]["units"]
        self.assertEqual(len(units), len(g.FINALISTS) * 2 * 5)
        nominal = {"xmp34-w5": 5.0, "xtail-w20": 20.0, "xmp34-l2": 2.0}
        for cand in g.FINALISTS:
            for corner in ("bcs", "fs"):
                mine = [u for u in units if u["cand"] == cand and u["corner"] == corner]
                sizes = [g.width_of(u["spec"]) for u in mine]
                self.assertEqual(sizes, sorted(sizes))
                self.assertEqual(sizes[2], nominal[cand])
                self.assertEqual(sizes, [nominal[cand] * (1 + k / 100) for k in range(-2, 3)])
                self.assertEqual(mine[2]["tag"], g.CHANGED[cand][0] + f"{nominal[cand]:g}".replace(".", "p"))
        for u in units[:2] + units[-2:]:
            with self.subTest(unit=u["id"]):
                back = g.parse_unit_id(u["id"])
                self.assertEqual({k: back[k] for k in ("stage", "cand", "corner", "temp", "vdd")},
                                 {"stage": "pert", "cand": u["cand"], "corner": u["corner"],
                                  "temp": u["temp"], "vdd": u["vdd"]})
                self.assertEqual(g.edit_spec(back["edits"]), u["spec"])
                self.assertEqual(g.amp_card_problems((td / u["deck"]).read_text(), back["edits"]), [])

    def test_mc_layout_parity_and_negative_control(self):
        manifest, td = self.prepared("mc", "--corner", "bcs:125:3.63", "--corner", "fs:125:2.97")
        self.assertEqual([m["stem"] for m in manifest], ["mc"])
        per = 3 + 1 + g.NEGCTRL_DRAWS + 1
        self.assertEqual(len(manifest[0]["ids"]), len(g.FINALISTS) * 2 * per)
        for cand in g.FINALISTS:
            for corner in ("bcs", "fs"):
                units = [u for u in manifest[0]["units"] if u["corner"] == corner and u["cand"] == cand]
                self.assertEqual(len(units), per)
                draws = [u for u in units if re.search(r"_d\d{3}$", u["id"])]
                self.assertEqual([u["rndseed"] for u in draws], [20261225, 20261226, 20261227])
                self.assertTrue(all(u["mismatch"] for u in draws))
                rep = next(u for u in units if u["id"].endswith("_d000-rep"))
                self.assertEqual(rep["deck_sha256"], draws[0]["deck_sha256"])
                neg = [u for u in units if re.search(r"_neg\d{3}$", u["id"])]
                self.assertEqual(len(neg), g.NEGCTRL_DRAWS)
                self.assertTrue(all(not u["mismatch"] and u["rndseed"] is not None for u in neg))
                plain = next(u for u in units if u["id"].endswith("_plain"))
                self.assertIsNone(plain["rndseed"])
                # the plain sections carry no agauss(): the decks differ only in
                # their seed line, so the seed cannot move a byte of their output
                self.assertEqual({(td / u["deck"]).read_text().replace(f".options rndseed={u['rndseed']}\n", "")
                                  for u in neg + [plain]}, {(td / plain["deck"]).read_text()})
                self.assertEqual(g.amp_card_problems((td / plain["deck"]).read_text(), g.parse_edits(plain["spec"])), [])

    def test_refusals(self):
        for args in (("prepare", "grid", "--work", "unused", "--candidates", "nope"),
                     ("prepare", "mc", "--work", "unused"),
                     ("prepare", "pert", "--work", "unused", "--corner", "bcs:125:3.633",
                      "--candidates", "xmp34-w5"),
                     ("prepare", "pert", "--work", "unused", "--corner", "bcs:125:3.63", "--span-pct", "2.5"),
                     ("prepare", "pert", "--work", "unused", "--corner", "bcs:125:3.63",
                      "--candidates", "asbuilt")):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                quiet(g.main, list(args))

    def test_request_shape(self):
        manifest, td = self.prepared("grid", "--candidates", "asbuilt")
        req = json.loads((td / manifest[0]["request"]).read_text())
        self.assertEqual(req["backend"], "batch")
        self.assertEqual(req["engine"], "ngspice")
        self.assertEqual(req["models"], {"pdk": "ihp-sg13g2", "pdk_root": "/opt/pdk"})
        self.assertEqual(req["batch"]["capacity_wait_s"], 600)
        self.assertEqual(req["options"], {"timeout_s": g.UNIT_TIMEOUT_S})
        self.assertEqual([d["id"] for d in req["decks"]], manifest[0]["ids"])
        self.assertTrue(all(d["deck"].startswith("decks/") and d["timeout_s"] == g.UNIT_TIMEOUT_S
                            for d in req["decks"]))


class Grading(unittest.TestCase):
    LOG = ("Circuit: *\nv(fb) = {fb}\nv(sns1) = 5.853180e-01\nv(sns2) = 5.846720e-01\n"
           "v(vref) = 1.040610e+00\nv(det) = 1.820502e-02\ni(vmkfb) = 1.829953e-10\n"
           "Index   frequency       psrr_db\n0\t1.000000e+00\t5.265478e+01\n"
           "1\t1.079775e+00\t5.265478e+01\npsrr_dc_lin         =  2.32949e-03\n"
           "psrr_1khz_lin       =  2.32950e-03\npsrr_100khz_lin     =  2.35079e-03\n"
           "psrr_1mhz_lin       =  4.34205e-03\n")

    def grade(self, log_text):
        with tempfile.TemporaryDirectory() as td:
            log, dk = Path(td) / "stdout.bin", Path(td) / "deck.spice"
            log.write_text(log_text)
            dk.write_text(deck())
            return g.grade(log_text, log, dk, {"corner": "bcs", "temp": 125, "vdd": 3.63}, SEEDS)

    def test_record_value_from_a_log(self):
        out = self.grade(self.LOG.format(fb="2.926545e+00"))
        self.assertAlmostEqual(out["psrr_dc_db"], -20 * math.log10(2.32949e-3), places=6)
        self.assertAlmostEqual(out["psrr_dc_db"], 52.65478, places=4)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["verdict_problems"], "")
        self.assertEqual(out["psrr_min_db"], 52.65478)
        self.assertEqual(out["vref_op_v"], 1.040610)
        self.assertEqual(out["fb_seed_v"], 2.92711)
        self.assertEqual(out["fb_ref_v"], 2.92711)
        self.assertAlmostEqual(out["fb_delta_v"], abs(2.926545 - 2.92711), places=9)

    def test_op_far_from_its_reference_fails_the_point(self):
        out = self.grade(self.LOG.format(fb="2.800000e+00"))
        self.assertEqual(out["verdict"], "fail")
        self.assertEqual(out["verdict_problems"], "op_landed_far_from_seed")

    def test_cells(self):
        self.assertEqual([g.fmt(v) for v in (None, 1.0, 52.65478123, "x", 3)], ["", "1", "52.65478", "x", "3"])


class Committed(unittest.TestCase):
    def test_committed_decks_regenerate_byte_for_byte(self):
        decks = sorted((HERE / "decks").glob("*.spice"))
        self.assertTrue(decks)
        for path in decks:
            with self.subTest(deck=path.name):
                parts = g.parse_unit_id(path.stem)
                text = g.render_deck(CTX, parts["corner"], parts["temp"], parts["vdd"], parts["edits"])
                self.assertEqual(path.read_text(), text.replace("/opt/pdk/", "${PDK_ROOT}/"))
                self.assertEqual(g.amp_card_problems(path.read_text(), parts["edits"]), [])

    def test_committed_requests_are_the_prepared_ones(self):
        requests = sorted((HERE / "requests").glob("request-*.json"))
        self.assertTrue(requests)
        for req_path in requests:
            with self.subTest(request=req_path.name):
                req = json.loads(req_path.read_text())
                self.assertEqual(req["backend"], "batch")
                self.assertEqual(req["models"], {"pdk": "ihp-sg13g2", "pdk_root": "/opt/pdk"})
                self.assertEqual(req["batch"]["capacity_wait_s"], 600)
                self.assertEqual(req["options"], {"timeout_s": g.UNIT_TIMEOUT_S})
                self.assertEqual(len({d["id"] for d in req["decks"]}), len(req["decks"]))
                self.assertTrue(all(d["deck"] == f"decks/{d['id']}.spice" for d in req["decks"]))

    def test_committed_results_are_complete_and_on_spec(self):
        res = HERE / "results"
        # stage 1 and the grids are the screen's evidence; the two sensitivity
        # lists are evidence once they have run (the README says which ran)
        self.assertTrue((res / "screen.tsv").is_file() and (res / "grid.tsv").is_file())
        for stage in g.STAGES:
            path = res / f"{stage}.tsv"
            if not path.is_file():
                continue
            with self.subTest(stage=stage):
                with path.open(newline="") as fh:
                    rows = list(csv.DictReader(fh))
                self.assertEqual(list(rows[0]), list(g.ROWS))
                self.assertEqual(len({r["unit"] for r in rows}), len(rows))
                self.assertTrue(all(r["stage"] == stage for r in rows))
                # an errored deck (engine failure or timeout) is a row that says
                # so; its partial reading is never a pass or a fail
                self.assertTrue(all((r["unit_status"] == "pass") == (r["verdict"] in ("pass", "fail")) for r in rows))
                self.assertTrue(all(bool(r["verdict_problems"]) == (r["verdict"] != "pass") for r in rows))
                self.assertTrue(all(r["amp_cards_ok"] == "1" for r in rows))
                self.assertTrue(all(len(r["deck_sha256"]) == 64 and len(r["stdout_sha256"]) == 64 for r in rows))
                # the one stage-1 candidate that breaks the operating point is
                # the only graded-fail deck set in the screen
                self.assertEqual(sorted(r["unit"] for r in rows if r["verdict"] == "fail"),
                                 [f"screen_xmp4-l1p5_{c}_{t}c_{f'{v:.2f}'.replace('.', 'p')}v"
                                  for c, t, v in g.SCREEN_CORNERS] if stage == "screen" else [])
        with (res / "screen.tsv").open(newline="") as fh:
            screen = list(csv.DictReader(fh))
        self.assertEqual(len(screen), 3 * len(g.CANDIDATES))
        with (res / "grid.tsv").open(newline="") as fh:
            grid = list(csv.DictReader(fh))
        for cand in ("asbuilt",) + g.FINALISTS:
            self.assertEqual(sum(r["candidate"] == cand for r in grid), 45)
        # the as-built control is the committed record wherever it graded
        baseline = g.newest_record_csv(g.PSRR)
        with baseline.open(newline="") as fh:
            ref = {(r["corner_label"], r["temp_c"], r["vdd_v"]): r for r in csv.DictReader(fh)}
        graded = [r for r in grid if r["candidate"] == "asbuilt" and r["verdict"] == "pass"]
        self.assertGreaterEqual(len(graded), 40)
        for r in graded:
            q = ref[(r["corner"], r["temp_c"], r["vdd_v"])]
            self.assertAlmostEqual(float(r["psrr_dc_db"]), float(q["psrr_dc_db"]), delta=5e-6, msg=r["unit"])
            self.assertEqual(float(r["psrr_dc_lin"]), float(q["psrr_dc_lin"]), r["unit"])
        # every finalist's graded point is a real reading at a grid corner
        for cand in g.FINALISTS:
            mine = [r for r in grid if r["candidate"] == cand and r["verdict"] == "pass"]
            self.assertGreaterEqual(len(mine), 40)
            self.assertTrue(all(float(r["psrr_dc_db"]) > 60 for r in mine), cand)
            for r in mine:
                self.assertAlmostEqual(float(r["psrr_dc_db"]), -20 * math.log10(float(r["psrr_dc_lin"])), delta=2e-5)
        if (res / "mc.tsv").is_file():
            with (res / "mc.tsv").open(newline="") as fh:
                mc = list(csv.DictReader(fh))
            for cand in g.FINALISTS:
                mine = [r for r in mc if r["candidate"] == cand and r["verdict"] == "pass"]
                draws = [r for r in mine if re.search(r"_d\d{3}$", r["unit"])]
                self.assertGreaterEqual(len(draws), 100)
                seeds = [int(r["seed"]) for r in draws]
                self.assertEqual(seeds, list(range(seeds[0], seeds[0] + len(seeds))))
                self.assertTrue(all(r["mismatch"] == "1" and r["mos_section"].endswith("_mismatch") for r in draws))
                plain = {g.fingerprint(r) for r in mine if re.search(r"_neg\d{3}$|_plain$", r["unit"])}
                self.assertEqual(len(plain), 1)
                rep = next(r for r in mine if r["unit"].endswith("_d000-rep"))
                d0 = next(r for r in mine if r["unit"].endswith("_d000"))
                self.assertEqual(g.fingerprint(rep), g.fingerprint(d0))
                seeds = {g.fingerprint(r) for r in draws}
                self.assertGreater(len(seeds), len(draws) // 2)  # the seeds do move the draw
        if (res / "pert.tsv").is_file():
            with (res / "pert.tsv").open(newline="") as fh:
                pert = [r for r in csv.DictReader(fh) if r["verdict"] == "pass"]
            for cand in g.FINALISTS:
                mine = [r for r in pert if r["candidate"] == cand]
                self.assertGreaterEqual(len(mine), 41)
                nominal = g.pert_nominal(cand)
                self.assertIn(nominal, [g.width_of(r["edits"]) for r in mine])
                self.assertTrue(all(abs(g.width_of(r["edits"]) / nominal - 1) <= 0.2 + 1e-9 for r in mine))

    def test_summary_prints(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            g.main(["summary"])
        text = out.getvalue()
        for needle in ("## Stage 1", "## 45-point grids", "## Changed-size perturbation",
                       "## Seeded mismatch draws", "As-built control against record",
                       "distinct stdout digests (must be 1)" if (HERE / "results" / "mc.tsv").is_file()
                       else "not run: no results/mc.tsv"):
            self.assertIn(needle, text)
        if (HERE / "results" / "mc.tsv").is_file():
            self.assertIn("byte-identical", text)
            self.assertNotIn("NOT byte-identical", text)


if __name__ == "__main__":
    unittest.main()
