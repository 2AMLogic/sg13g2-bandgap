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
import hashlib
import io
import json
import math
import re
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gen_screen as g  # noqa: E402

#: The startup record the committed decks and results were made with.
SEED_CSV = g.SIM / "closed-loop-startup" / "records" / "20261118-082945-3e600d97.csv"
SEEDS = g.read_seed_record(SEED_CSV)[1]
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
        quiet(g.main, ["prepare", stage, "--work", str(td), *extra, "--seed", "20261225", "--seed-csv", str(SEED_CSV),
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
                draws = [u for u in units if re.search(r"_d\d{3,}$", u["id"])]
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


class AmpCards(unittest.TestCase):
    def test_rewired_and_extra_devices_are_reported(self):
        good = deck()
        self.assertEqual(g.amp_card_problems(good, {}), [])
        xmp4 = next(ln for ln in good.splitlines() if ln.startswith("XMP4 "))
        extra = xmp4.replace("XMP4", "XMP5")
        for name, bad in (("gate to vdd", good.replace(xmp4, xmp4.replace(" fb pn ", " fb vdd "))),
                          ("parallel device in the block", good.replace(xmp4, f"{xmp4}\n{extra}")),
                          ("parallel device after it", good.replace(".end\n", f"{extra}\n.end\n"))):
            with self.subTest(name):
                self.assertNotEqual(bad, good)
                self.assertTrue(g.amp_card_problems(bad, {}))


class Grading(unittest.TestCase):
    LOG = ("Circuit: *\nv(fb) = {fb}\nv(sns1) = 5.853180e-01\nv(sns2) = 5.846720e-01\n"
           "v(vref) = 1.040610e+00\nv(det) = 1.820502e-02\ni(vmkfb) = 1.829953e-10\n"
           "Index   frequency       psrr_db\n0\t1.000000e+00\t5.265478e+01\n"
           "1\t1.079775e+00\t5.265478e+01\npsrr_dc_lin         =  2.32949e-03\n"
           "psrr_1khz_lin       =  2.32950e-03\npsrr_100khz_lin     =  2.35079e-03\n"
           "psrr_1mhz_lin       =  4.34205e-03\n")

    def grade(self, log_text):
        with tempfile.TemporaryDirectory() as td:
            return g.grade(log_text.encode(), deck().encode(), {"corner": "bcs", "temp": 125, "vdd": 3.63}, SEEDS)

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


def row_source_problems(rows, env, asked):
    """Rows of a table whose `request` is not the run its sidecar shows to have
    supplied them. `asked` maps a request label to the unit ids it submitted.

    A row a retry replaced belongs to the last retry that lists it. Any other
    row belongs to the last original run that asked for it and whose job has a
    result for it: a re-issued slice holds no unit an earlier job passed."""
    def has_result(run, uid):
        recovery = run["remote"].get("unit_recovery")
        if not recovery:
            return True
        return uid in recovery.get("recovered_ids", []) and uid not in recovery.get("unrecovered_ids", [])

    problems = []
    for row in rows:
        uid, label = row["unit"], row["request"]
        retried = [r for r in env.get("retries", []) if uid in r["units"]]
        if retried:
            runs = [run for run in retried[-1].get("runs", []) if has_result(run, uid)]
            # which of one retry's own requests held the unit is not committed
            supplied = [run["request"] for run in runs]
        else:
            supplied = [run["request"] for run in env["runs"]
                        if uid in asked.get(run["request"], ()) and has_result(run, uid)][-1:]
        if label not in supplied:
            problems.append(f"{uid}: row names {label!r}, the sidecar shows {supplied}")
    return problems


def committed_mc_requests():
    """label -> unit ids of the requests the committed mc jobs submitted,
    rebuilt from committed files."""
    with tempfile.TemporaryDirectory() as work:
        quiet(g.main, ["slices", "--work", work])
        return {path.stem.removeprefix("request-"): {d["id"] for d in json.loads(path.read_text())["decks"]}
                for path in Path(work).glob("request-*.json")}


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

    def test_pert_request_covers_each_finalist_s_worst_grid_corner(self):
        grid = [r for r in g.read(HERE / "results" / "grid.tsv") if r["verdict"] == "pass"]
        for name in ("pert", "combined"):
            ids = {d["id"] for d in json.loads((HERE / "requests" / f"request-{name}.json").read_text())["decks"]}
            for cand in g.FINALISTS:
                with self.subTest(request=name, candidate=cand):
                    w = min((r for r in grid if r["candidate"] == cand), key=lambda r: float(r["psrr_dc_db"]))
                    prefix = g.unit_id("pert", cand, w["corner"], int(w["temp_c"]), float(w["vdd_v"])) + "_"
                    self.assertEqual(sum(i.startswith(prefix) for i in ids), 41)

    def test_committed_results_are_complete_and_on_spec(self):
        res = HERE / "results"
        # all four stages ran, and each table and sidecar is committed evidence
        for stage in g.STAGES:
            path = res / f"{stage}.tsv"
            self.assertTrue(path.is_file() and path.with_suffix(".environment.json").is_file(), stage)
            with self.subTest(stage=stage):
                rows = g.read(path)
                self.assertEqual(list(rows[0]), list(g.ROWS))
                env = json.loads(path.with_suffix(".environment.json").read_text())
                self.assertEqual(env["table_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
                self.assertEqual(len({r["unit"] for r in rows}), len(rows))
                self.assertTrue(all(r["stage"] == stage for r in rows))
                # an errored deck (engine failure or timeout) is a row that says
                # so; its partial reading is never a pass or a fail
                self.assertTrue(all((r["unit_status"] == "pass") == (r["verdict"] in ("pass", "fail")) for r in rows))
                self.assertTrue(all(bool(r["verdict_problems"]) == (r["verdict"] != "pass") for r in rows))
                self.assertTrue(all(r["amp_cards_ok"] == "1" for r in rows))
                self.assertTrue(all(len(r["deck_sha256"]) == 64 and len(r["stdout_sha256"]) == 64 for r in rows))
                # coverage: a row for every requested candidate and PVT point.
                # What each one read (miss, bench failure, timeout) is the
                # measured outcome, which the summary reports.
                req = json.loads((HERE / "requests" / f"request-{stage}.json").read_text())
                self.assertEqual({r["unit"] for r in rows}, {d["id"] for d in req["decks"]})
                for r in rows:
                    if g.is_valid(r):
                        self.assertAlmostEqual(float(r["psrr_dc_db"]),
                                               -20 * math.log10(float(r["psrr_dc_lin"])), delta=5e-5)
        grid = g.read(res / "grid.tsv")
        # the as-built control is the cited record wherever it graded
        with g.CONTROL_RECORD.open(newline="") as fh:
            ref = {(r["corner_label"], r["temp_c"], r["vdd_v"]): r for r in csv.DictReader(fh)}
        for r in grid:
            if r["candidate"] == "asbuilt" and g.is_valid(r):
                q = ref[(r["corner"], r["temp_c"], r["vdd_v"])]
                self.assertAlmostEqual(float(r["psrr_dc_db"]), float(q["psrr_dc_db"]), delta=5e-6, msg=r["unit"])
                self.assertEqual(float(r["psrr_dc_lin"]), float(q["psrr_dc_lin"]), r["unit"])
        mc = g.read(res / "mc.tsv")
        # the stage ran as several jobs: every row names one of them
        runs = json.loads((res / "mc.environment.json").read_text())["runs"]
        jobs = [run["remote"]["job_id"] for run in runs]
        self.assertTrue(all(jobs) and len(jobs) == len(set(jobs)))
        env = json.loads((res / "mc.environment.json").read_text())
        self.assertEqual(row_source_problems(mc, env, committed_mc_requests()), [])
        grid_by_unit = {r["unit"]: r for r in grid}
        for point in sorted({(r["candidate"], r["corner"], r["temp_c"], r["vdd_v"]) for r in mc}):
            mine = [r for r in mc if (r["candidate"], r["corner"], r["temp_c"], r["vdd_v"]) == point]
            draws = [r for r in mine if g.DRAW_ID.search(r["unit"])]
            seeds = [int(r["seed"]) for r in draws]
            self.assertEqual(seeds, sorted(set(seeds)), point)
            self.assertTrue(all(r["mismatch"] == "1" and r["mos_section"].endswith("_mismatch") for r in draws))
            # the point is laid out as requested: its 200 draws, the parity
            # duplicate, the 10 seeded and the one unseeded control deck
            self.assertEqual(sorted(g.unit_tag(r["unit"]) for r in mine),
                             sorted([*[g.unit_tag(r["unit"]) for r in draws], "d000-rep", "plain",
                                     *[f"neg{i:03d}" for i in range(g.NEGCTRL_DRAWS)]]), point)
            # the unseeded control deck is the grid point's deck, and where
            # both read, they read the same
            plain = [r for r in mine if r["unit"].endswith("_plain")]
            self.assertEqual(len(plain), 1, point)
            twin = grid_by_unit[plain[0]["unit"].removesuffix("_plain").replace("mc_", "grid_", 1)]
            self.assertEqual(plain[0]["deck_sha256"], twin["deck_sha256"], point)
            if g.is_valid(plain[0]) and g.is_valid(twin):
                self.assertEqual(g.fingerprint(plain[0]), g.fingerprint(twin), point)
            # the controls that did read must hold; the summary names the rest
            control = {g.fingerprint(r) for r in mine
                       if (g.NEG_ID.search(r["unit"]) or r["unit"].endswith("_plain")) and g.is_valid(r)}
            self.assertLessEqual(len(control), 1, point)
            pair = [r for r in mine if r["unit"].endswith(("_d000", "_d000-rep")) and g.is_valid(r)]
            self.assertLessEqual(len({g.fingerprint(r) for r in pair}), 1, point)
            # the seeds do move the draw
            read = [r for r in draws if g.is_valid(r)]
            if len(read) > 1:
                self.assertGreater(len({g.fingerprint(r) for r in read}), len(read) // 2, point)
        for r in g.read(res / "pert.tsv"):
            nominal = g.pert_nominal(r["candidate"])
            self.assertLessEqual(abs(g.width_of(r["edits"]) / nominal - 1), 0.2 + 1e-9, r["unit"])

    def test_summary_prints(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            g.main(["summary"])
        text = out.getvalue()
        for needle in ("## Stage 1", "## 45-point grids", "## Changed-size perturbation",
                       "## Seeded mismatch draws", "As-built control against record",
                       "distinct readings (must be 1)"):
            self.assertIn(needle, text)
        self.assertNotIn("reads DIFFERENTLY", text)

    def test_a_row_attributed_to_a_job_without_its_result_is_reported(self):
        res = HERE / "results"
        rows = g.read(res / "mc.tsv")
        env = json.loads((res / "mc.environment.json").read_text())
        asked = committed_mc_requests()
        uid = "mc_xmp34-l2_bcs_125c_3p30v_d168"
        row = next(r for r in rows if r["unit"] == uid)
        self.assertEqual(row["request"], "combined-mc2")
        # the first job asked for the unit and lists it as unrecovered
        self.assertEqual(len(row_source_problems([{**row, "request": "combined"}], env, asked)), 1)
        # a first-job timeout that a slice re-ran is the slice's
        again = next(r for r in rows if r["unit"] == g.FIRST_JOB_TIMEOUTS[0])
        self.assertEqual(len(row_source_problems([{**again, "request": "combined"}], env, asked)), 1)


class Cli(unittest.TestCase):
    def test_every_help_path_formats(self):
        for cmd in ([], ["prepare"], ["collect"], ["combine"], ["summary"], ["check-decks"]):
            with self.subTest(cmd=cmd), self.assertRaises(SystemExit) as done:
                quiet(g.main, [*cmd, "--help"])
            self.assertEqual(done.exception.code, 0)


class Collect(unittest.TestCase):
    """`prepare`, a faked fleet report, `collect`."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.td = Path(td.name)

    def prepare(self, stage, *extra):
        quiet(g.main, ["prepare", stage, "--work", str(self.td), *extra])
        return json.loads((self.td / f"manifest-{stage}.json").read_text())[0]["units"]

    def reference(self, fb):
        """A newer startup record: every fb reference moved to `fb`."""
        with SEED_CSV.open(newline="") as fh:
            rows = list(csv.DictReader(fh))
        path = self.td / "newer.csv"
        with path.open("w", newline="") as fh:
            w = csv.DictWriter(fh, list(rows[0]))
            w.writeheader()
            w.writerows({**r, "fb_final_v": fb} for r in rows)
        return path

    def test_grading_uses_the_prepared_startup_record(self):
        units = self.prepare("screen", "--candidates", "asbuilt")
        self.report("screen", units)
        before = self.collect("screen").read_bytes()
        newer = self.reference("3.02711")
        with unittest.mock.patch.object(g, "newest_seed_csv", lambda sim: newer):
            self.assertEqual(self.collect("screen").read_bytes(), before)
        # the prepared record itself changing under the manifest is refused
        units = self.prepare("screen", "--candidates", "asbuilt", "--seed-csv", str(newer))
        self.report("screen", units)
        self.reference("3.1")
        with self.assertRaisesRegex(SystemExit, "changed since prepare"):
            self.collect("screen")

    def errored_grid(self):
        units = self.prepare("grid", "--candidates", "asbuilt")
        lost = [units[1]["id"]]
        self.report("grid", units, lambda uid: "timeout" if uid in lost else "pass")
        out = self.collect("grid")
        self.combined([u for u in units if u["id"] in lost])
        return out, lost

    def test_retry_without_the_original_provenance_writes_nothing(self):
        out, _ = self.errored_grid()
        env = out.with_suffix(".environment.json")
        table = out.read_bytes()
        for broken in ("{not json", "[]", "{}", None):
            with self.subTest(env=broken):
                env.unlink(missing_ok=True) if broken is None else env.write_text(broken)
                with self.assertRaisesRegex(SystemExit, "nothing written"):
                    self.collect("grid", "--run", "combined", "--retry")
                self.assertEqual(out.read_bytes(), table)

    def test_retry_recovers_from_a_failed_table_write(self):
        out, lost = self.errored_grid()
        table = out.read_bytes()
        real = g.publish

        def fail_on_table(path, text):
            if path.suffix == ".tsv":
                raise OSError("disk full")
            real(path, text)

        with unittest.mock.patch.object(g, "publish", fail_on_table), self.assertRaises(OSError):
            self.collect("grid", "--run", "combined", "--retry")
        self.assertEqual(out.read_bytes(), table)
        self.collect("grid", "--run", "combined", "--retry")
        env = json.loads(out.with_suffix(".environment.json").read_text())
        self.assertEqual(env["remote"]["job_id"], "job-grid")
        self.assertNotIn("previous", env)
        self.assertEqual([r["units"] for r in env["retries"]], [lost])

    def test_retry_after_an_interrupted_recollection_keeps_the_table_s_job(self):
        out, lost = self.errored_grid()  # job A's table and sidecar
        units = json.loads((self.td / "manifest-grid.json").read_text())[0]["units"]
        self.report("grid", units)
        path = self.td / "artifacts" / "grid" / "report.json"
        path.write_text(path.read_text().replace('"job-grid"', '"job-b"'))
        table, real = out.read_bytes(), g.publish

        def fail_on_table(path, text):
            if path.suffix == ".tsv":
                raise OSError("disk full")
            real(path, text)

        for _ in range(2):  # job B never reaches the table, however often
            with unittest.mock.patch.object(g, "publish", fail_on_table), self.assertRaises(OSError):
                self.collect("grid")
            self.assertEqual(out.read_bytes(), table)
        self.collect("grid", "--run", "combined", "--retry")
        env = json.loads(out.with_suffix(".environment.json").read_text())
        self.assertEqual(env["remote"]["job_id"], "job-grid")
        self.assertNotIn("previous", env)

    def test_retry_of_a_table_its_sidecar_does_not_describe_is_refused(self):
        out, _ = self.errored_grid()
        out.write_bytes(out.read_bytes().replace(b"\tgrid\t", b"\tother\t", 1))
        with self.assertRaisesRegex(SystemExit, "does not describe"):
            self.collect("grid", "--run", "combined", "--retry")

    def test_retry_on_other_models_or_engine_is_refused(self):
        out, _ = self.errored_grid()
        env = out.with_suffix(".environment.json")
        before = out.read_bytes(), env.read_bytes()
        path = self.td / "artifacts" / "combined" / "report.json"
        good = path.read_text()
        for label, old, new in (("engine", '"47"', '"46"'), ("pdk stamp", "a" * 64, "c" * 64),
                                ("pdk install", "b" * 64, "c" * 64), ("pdk version", '"0.3.0"', '"0.4.0"'),
                                ("pdk variant", '"pdk":', '"no_pdk":')):
            with self.subTest(label):
                self.assertIn(old, good)
                path.write_text(good.replace(old, new))
                with self.assertRaisesRegex(SystemExit, label):
                    self.collect("grid", "--run", "combined", "--retry")
                self.assertEqual((out.read_bytes(), env.read_bytes()), before)

    def test_retry_on_models_not_shown_to_be_the_original_s_is_refused(self):
        out, _ = self.errored_grid()
        env = out.with_suffix(".environment.json")
        before = out.read_bytes(), env.read_bytes()
        path = self.td / "artifacts" / "combined" / "report.json"
        good = json.loads(path.read_text())
        image = {"models_staged": True, "stamp_scope": "image"}
        closure = {"model_inputs_closure": {"count": 1, "sha256": "d" * 64}}
        mismatch = {"status": "mismatch"}
        cases = {"staged, mismatch": (image, {"pdk_stamp_comparison": mismatch}, {}),
                 "staged, digest the original lacks": (image, closure, {}),
                 "deck inputs": ({"stamp_scope": "image"}, {}, {}),
                 "scope unknown": ({"stamp_scope": None}, {}, {}),
                 "lib mismatch": ({}, {}, {"models_lib_comparison": mismatch}),
                 "stamp mismatch": ({}, {"pdk_stamp_comparison": mismatch}, {})}
        for label, (pdk, worker, remote) in cases.items():
            with self.subTest(label):
                report = json.loads(json.dumps(good))
                target = report["environment"]["remote"]
                target.update(remote)
                target["worker_environment"].update(worker)
                target["worker_environment"]["pdk"].update(pdk)
                path.write_text(json.dumps(report))
                with self.assertRaisesRegex(SystemExit, "cannot be overlaid"):
                    self.collect("grid", "--run", "combined", "--retry")
                self.assertEqual((out.read_bytes(), env.read_bytes()), before)

    def test_a_collection_during_a_retry_is_refused(self):
        out, lost = self.errored_grid()  # job A's table and sidecar
        real, refused = g.grade, []

        def collect_in_between(*args):
            if not refused:
                with self.assertRaisesRegex(SystemExit, "another collector") as done:
                    self.collect("grid")
                refused.append(done.exception)
            return real(*args)

        with unittest.mock.patch.object(g, "grade", collect_in_between):
            self.collect("grid", "--run", "combined", "--retry")
        self.assertEqual(len(refused), 1)
        env = json.loads(out.with_suffix(".environment.json").read_text())
        self.assertEqual(env["remote"]["job_id"], "job-grid")

    def test_a_startup_record_replaced_after_its_digest_is_not_parsed(self):
        newer = self.reference("2.92711")
        units = self.prepare("screen", "--candidates", "asbuilt", "--seed-csv", str(newer))
        self.report("screen", units)
        real = g.parse_seeds

        def replace_then_parse(lines):
            self.reference("3.02711")
            return real(lines)

        with unittest.mock.patch.object(g, "parse_seeds", replace_then_parse):
            row = g.read(self.collect("screen"))[0]
        self.assertEqual((row["fb_ref_v"], row["verdict"]), ("2.92711", "pass"))

    def test_two_results_for_one_unit_are_refused(self):
        units = self.prepare("screen", "--candidates", "asbuilt")
        self.report("screen", [*units, units[0]])
        with self.assertRaisesRegex(SystemExit, "more than one result"):
            self.collect("screen")
        self.assertFalse((self.td / "screen.tsv").exists())

    def sliced_mc(self):
        """An mc list the whole-job ceiling cut short: `cut` returned five
        decks, one cut off and one that timed out; two slices finished it."""
        units = self.prepare("mc", "--corner", "bcs:125:3.63", "--candidates", "xmp34-w5", "--n", "2")
        first, retry, rest = units[:5], [units[2], units[5]], units[6:]

        def request(label, members):
            (self.td / f"request-{label}.json").write_text(
                json.dumps({"decks": [{"id": u["id"]} for u in members]}))

        request("cut", [*first, units[5]])
        request("slice-a", retry)
        request("slice-b", rest)
        self.report("cut", [*first, units[5]], lambda uid: "timeout" if uid in {u["id"] for u in retry} else "pass")
        self.report("slice-a", retry, lambda uid: "timeout" if uid == retry[1]["id"] else "pass")
        self.report("slice-b", rest)
        return units, first, retry, rest

    def test_a_stage_read_from_several_runs(self):
        units, first, retry, rest = self.sliced_mc()
        out = self.collect("mc", "--run", "cut,slice-a,slice-b")
        rows = g.read(out)
        self.assertEqual([r["unit"] for r in rows], [u["id"] for u in units])
        # the deck that passed in a slice is that slice's; one no run passed is
        # the last run's error row
        self.assertEqual([r["request"] for r in rows],
                         ["cut"] * 2 + ["slice-a"] + ["cut"] * 2 + ["slice-a"] + ["slice-b"] * len(rest))
        self.assertEqual(rows[2]["verdict"], "pass")
        self.assertEqual((rows[5]["verdict"], rows[5]["unit_status"]), ("error", "timeout"))
        env = json.loads(out.with_suffix(".environment.json").read_text())
        self.assertEqual(env["remote"]["job_id"], "job-cut")
        self.assertEqual([r["remote"]["job_id"] for r in env["runs"]], ["job-cut", "job-slice-a", "job-slice-b"])
        # one label alone is the single-run shape, and a slice that does not
        # hold the whole list is refused as a run units never came back from
        with self.assertRaisesRegex(SystemExit, "never came back"):
            self.collect("mc", "--run", "slice-b")

    def unrecover(self, run, lost, listed=True):
        """Turn a report's units into the placeholders of a killed job."""
        path = self.td / "artifacts" / run / "report.json"
        rep = json.loads(path.read_text())
        for u in rep["units"]:
            if u["id"] in lost:
                u.update(status="error", deck_sha256=None, exit_code=None)
        if listed:
            rep["environment"]["remote"]["unit_recovery"] = {"unrecovered_ids": sorted(lost)}
        path.write_text(json.dumps(rep))

    def test_row_sources_follow_a_retry_record(self):
        units, first, retry, rest = self.sliced_mc()
        out = self.collect("mc", "--run", "cut,slice-a,slice-b")
        asked = {"cut": {u["id"] for u in [*first, units[5]]}, "slice-a": {u["id"] for u in retry},
                 "slice-b": {u["id"] for u in rest}}

        def problems():
            return row_source_problems(g.read(out), json.loads(out.with_suffix(".environment.json").read_text()), asked)

        self.assertEqual(problems(), [])
        lost = units[5]
        (self.td / "request-mc-recheck.json").write_text(json.dumps({"decks": [{"id": lost["id"]}]}))
        self.report("mc-recheck", [lost])
        self.collect("mc", "--run", "mc-recheck", "--retry")
        self.assertEqual(g.read(out)[5]["request"], "mc-recheck")
        self.assertEqual(problems(), [])
        # the replaced row can no longer be claimed by the run it replaced
        env = json.loads(out.with_suffix(".environment.json").read_text())
        stale = {**g.read(out)[5], "request": "slice-a"}
        self.assertEqual(len(row_source_problems([stale], env, asked)), 1)

    def test_an_unrun_placeholder_does_not_replace_a_unit_timeout(self):
        units = self.prepare("mc", "--corner", "bcs:125:3.63", "--candidates", "xmp34-w5", "--n", "2")
        ids = [u["id"] for u in units]
        (self.td / "request-left.json").write_text(json.dumps({"decks": [{"id": i} for i in ids]}))
        (self.td / "request-right.json").write_text(json.dumps({"decks": [{"id": i} for i in ids]}))
        # each job timed one draw out and never ran the other's
        for listed in (True, False):
            self.report("left", units, lambda uid: "timeout" if uid == ids[1] else "pass")
            self.report("right", units, lambda uid: "timeout" if uid == ids[2] else "pass")
            self.unrecover("left", {ids[2]}, listed)
            self.unrecover("right", set(ids) - {ids[2]}, listed)
            for order in ("left,right", "right,left"):
                with self.subTest(order=order, listed=listed):
                    rows = {r["unit"]: r for r in g.read(self.collect("mc", "--run", order))}
                    self.assertEqual([(rows[i]["unit_status"], rows[i]["request"]) for i in ids[1:3]],
                                     [("timeout", "left"), ("timeout", "right")])
        # a draw no job has a result for is still missing
        out = self.td / "mc.tsv"
        before = out.read_bytes()
        self.unrecover("left", {ids[2]})
        self.unrecover("right", set(ids))
        with self.assertRaisesRegex(SystemExit, "1 of .* never came back"):
            self.collect("mc", "--run", "left,right")
        self.assertEqual(out.read_bytes(), before)

    def test_a_rerun_control_does_not_block_a_retry(self):
        units = self.prepare("grid", "--candidates", "asbuilt")
        control, first, second = (units[i]["id"] for i in (0, 1, 7))
        self.report("grid", units, lambda uid: "timeout" if uid in (first, second) else "pass")
        out = self.collect("grid")
        before = g.read(out)
        by_id = {u["id"]: u for u in units}
        for label, uid in (("left", first), ("right", second)):
            members = [by_id[control], by_id[uid]]
            (self.td / f"request-{label}.json").write_text(
                json.dumps({"decks": [{"id": u["id"]} for u in members]}))
            self.report(label, members)
        self.collect("grid", "--run", "left,right", "--retry")
        after = {r["unit"]: r for r in g.read(out)}
        for old in before:
            if old["unit"] in (first, second):
                self.assertEqual(after[old["unit"]]["unit_status"], "pass")
            else:
                self.assertEqual(after[old["unit"]], old)
        # two passes for a row actually being replaced are still refused
        self.report("grid", units, lambda uid: "timeout" if uid == first else "pass")
        self.collect("grid")
        for label in ("left", "right"):
            (self.td / f"request-{label}.json").write_text(json.dumps({"decks": [{"id": first}]}))
            self.report(label, [by_id[first]])
        saved = out.read_bytes()
        with self.assertRaisesRegex(SystemExit, "passed in both"):
            self.collect("grid", "--run", "left,right", "--retry")
        self.assertEqual(out.read_bytes(), saved)

    def test_a_unit_that_passed_in_two_runs_is_refused(self):
        _, _, retry, rest = self.sliced_mc()
        # slice-b re-ran retry[0] too (it passed in slice-a) and also passed it
        both = [*rest, retry[0]]
        (self.td / "request-slice-b.json").write_text(
            json.dumps({"decks": [{"id": u["id"]} for u in both]}))
        self.report("slice-b", both)
        with self.assertRaisesRegex(SystemExit, "passed in both"):
            self.collect("mc", "--run", "cut,slice-a,slice-b")
        self.assertFalse((self.td / "mc.tsv").exists())

    def edit_report(self, run, change):
        path = self.td / "artifacts" / run / "report.json"
        rep = json.loads(path.read_text())
        change(rep["environment"])
        path.write_text(json.dumps(rep))

    def test_slices_without_a_shared_engine_and_models_are_refused(self):
        self.sliced_mc()
        out = self.collect("mc", "--run", "cut,slice-a,slice-b")
        env = out.with_suffix(".environment.json")
        before = out.read_bytes(), env.read_bytes()
        path = self.td / "artifacts" / "slice-a" / "report.json"
        good = path.read_text()

        def pdk(e):
            return e["remote"]["worker_environment"]["pdk"]

        for name, message, change in (
                ("engine", "engine", lambda e: e.update(engine_version="46")),
                ("stamp", "pdk stamp", lambda e: pdk(e).update(stamp_sha256="c" * 64)),
                ("no pdk", "pdk variant", lambda e: e["remote"].pop("worker_environment")),
                ("unproven", "executed model files", lambda e: pdk(e).pop("models_staged"))):
            with self.subTest(name):
                path.write_text(good)
                self.edit_report("slice-a", change)
                with self.assertRaisesRegex(SystemExit, message):
                    self.collect("mc", "--run", "cut,slice-a,slice-b")
                self.assertEqual((out.read_bytes(), env.read_bytes()), before)

    def test_a_retry_cannot_replay_a_run_already_read(self):
        self.sliced_mc()
        out = self.collect("mc", "--run", "cut,slice-a,slice-b")
        env = out.with_suffix(".environment.json")
        before = out.read_bytes(), env.read_bytes()
        # slice-a is the errored row's source; cut is its superseded attempt
        for label in ("slice-a", "cut"):
            with self.subTest(label), self.assertRaisesRegex(SystemExit, "produced the rows"):
                self.collect("mc", "--run", label, "--retry")
            self.assertEqual((out.read_bytes(), env.read_bytes()), before)

    def test_a_retry_cannot_replay_an_earlier_retry(self):
        units = self.prepare("grid", "--candidates", "asbuilt")
        lost = units[1]["id"]
        self.report("grid", units, lambda uid: "timeout" if uid == lost else "pass")
        out = self.collect("grid")
        self.combined([units[1]])
        self.report("combined", [units[1]], lambda uid: "timeout")
        self.collect("grid", "--run", "combined", "--retry")
        env = out.with_suffix(".environment.json")
        before = out.read_bytes(), env.read_bytes()
        with self.assertRaisesRegex(SystemExit, "produced the rows"):
            self.collect("grid", "--run", "combined", "--retry")
        self.assertEqual((out.read_bytes(), env.read_bytes()), before)

    def test_the_committed_runs_slices_rebuild(self):
        quiet(g.main, ["slices", "--work", str(self.td)])
        ids = {label: [d["id"] for d in json.loads((self.td / f"request-{label}.json").read_text())["decks"]]
               for label in ("combined", *g.MC_SLICES)}
        self.assertEqual({k: len(v) for k, v in ids.items()},
                         {"combined": 1649, "combined-mc1": 212, "combined-mc2": 212,
                          "combined-mc3": 328, "combined-mc4": 215})
        # with the first job's passes, the slices cover the mc list
        recovered = json.loads((g.HERE / "results" / "pert.environment.json").read_text())
        passed = set(g.recovered_ids(recovered)) - set(g.FIRST_JOB_TIMEOUTS)
        covered = [i for k in g.MC_SLICES for i in ids[k]]
        self.assertEqual(len(covered), len(set(covered)))
        self.assertEqual(set(covered), {i for i in ids["combined"] if i.startswith("mc_")} - passed)

    def test_resumed_units_are_refused(self):
        units, _, retry, _ = self.sliced_mc()
        out = self.collect("mc", "--run", "cut,slice-a,slice-b")
        env = out.with_suffix(".environment.json")
        before = out.read_bytes(), env.read_bytes()
        path = self.td / "artifacts" / "slice-a" / "report.json"
        rep = json.loads(path.read_text())
        rep["units"][0]["resumed"] = True  # retry[0]: slice-a's passed unit
        path.write_text(json.dumps(rep))
        with self.assertRaisesRegex(SystemExit, "were resumed"):
            self.collect("mc", "--run", "cut,slice-a,slice-b")
        self.assertEqual((out.read_bytes(), env.read_bytes()), before)

    def test_a_retry_from_a_resumed_unit_is_refused(self):
        out, lost = self.errored_grid()
        units = json.loads((self.td / "manifest-grid.json").read_text())[0]["units"]
        self.report("combined", [u for u in units if u["id"] in lost])
        path = self.td / "artifacts" / "combined" / "report.json"
        rep = json.loads(path.read_text())
        rep["units"][0]["resumed"] = True
        path.write_text(json.dumps(rep))
        env = out.with_suffix(".environment.json")
        before = out.read_bytes(), env.read_bytes()
        with self.assertRaisesRegex(SystemExit, "were resumed"):
            self.collect("grid", "--run", "combined", "--retry")
        self.assertEqual((out.read_bytes(), env.read_bytes()), before)

    def test_a_split_list_collects_whole(self):
        units = self.prepare("mc", "--corner", "bcs:125:3.63", "--candidates", "xmp34-w5", "--n", "2")
        quiet(g.main, ["split", "mc", "--work", str(self.td), "--size", "6"])
        by_id = {u["id"]: u for u in units}
        labels, covered = [], []
        for path in sorted(self.td.glob("request-mc-*.json")):
            label = path.stem.removeprefix("request-")
            ids = [d["id"] for d in json.loads(path.read_text())["decks"]]
            self.assertLessEqual(len(ids), 6)
            self.report(label, [by_id[i] for i in ids])
            labels.append(label)
            covered += ids
        self.assertGreater(len(labels), 1)
        self.assertEqual(covered, [u["id"] for u in units])
        out = self.collect("mc", "--run", ",".join(labels))
        self.assertEqual([r["unit"] for r in g.read(out)], covered)

    def test_a_slice_that_is_not_its_own_request_s_run_is_refused(self):
        self.sliced_mc()
        (self.td / "request-slice-b.json").write_text(json.dumps({"decks": [{"id": "other"}]}))
        with self.assertRaisesRegex(SystemExit, "is not a run of"):
            self.collect("mc", "--run", "cut,slice-a,slice-b")

    def test_a_log_replaced_during_collection_is_not_graded(self):
        units = self.prepare("screen", "--candidates", "asbuilt")
        self.report("screen", units)
        log = self.td / "artifacts" / "screen" / "stdout.bin"
        verified, real = log.read_bytes(), g.binding_problems

        def replace_after_check(*args):
            problems = real(*args)
            log.write_text(Grading.LOG.format(fb="2.800000e+00"))
            return problems

        with unittest.mock.patch.object(g, "binding_problems", replace_after_check):
            row = g.read(self.collect("screen"))[0]
        self.assertEqual((row["fb_op_v"], row["verdict"]), ("2.926545", "pass"))
        self.assertEqual(row["stdout_sha256"], hashlib.sha256(verified).hexdigest())

    def combined(self, units):
        """The retry request and its report."""
        (self.td / "request-combined.json").write_text(json.dumps({"decks": [{"id": u["id"]} for u in units]}))
        self.report("combined", units)

    def report(self, run, units, status=lambda uid: "pass"):
        out = self.td / "artifacts" / run
        out.mkdir(parents=True, exist_ok=True)
        (out / "stdout.bin").write_text(Grading.LOG.format(fb="2.926545e+00"))
        rows = [{"id": u["id"], "stdout": "stdout.bin", "deck_sha256": u["deck_sha256"],
                 "status": status(u["id"])} for u in units]
        pdk = {"variant": "ihp-sg13g2", "stamp_sha256": "a" * 64,
               "models_staged": False, "stamp_scope": "executed",
               "install": {"sha256": "b" * 64, "version": "0.3.0"}}
        environment = {"engine_version": "47",
                       "remote": {"job_id": f"job-{run}", "worker_environment": {"pdk": pdk}}}
        (out / "report.json").write_text(json.dumps({"units": rows, "environment": environment}))

    def collect(self, stage, *extra):
        out = self.td / f"{stage}.tsv"
        quiet(g.main, ["collect", stage, "--work", str(self.td), "--out", str(out), *extra])
        return out

    def test_a_report_from_another_seed_is_refused(self):
        args = ("--corner", "bcs:125:3.63", "--candidates", "xmp34-w5", "--n", "2")
        old = self.prepare("mc", *args, "--seed", "100")
        self.report("mc", old)
        new = self.prepare("mc", *args, "--seed", "200")
        self.assertEqual([u["id"] for u in old], [u["id"] for u in new])
        with self.assertRaisesRegex(SystemExit, "not the prepared decks"):
            self.collect("mc")
        self.assertFalse((self.td / "mc.tsv").exists())

    def test_edited_local_deck_and_wrong_stdout_hash_are_refused(self):
        units = self.prepare("screen", "--candidates", "asbuilt")
        self.report("screen", units)
        path = self.td / "artifacts" / "screen" / "report.json"
        good = path.read_text()
        rep = json.loads(good)
        rep["units"][0]["stdout_sha256"] = "0" * 64
        path.write_text(json.dumps(rep))
        with self.assertRaisesRegex(SystemExit, "stdout hash"):
            self.collect("screen")
        path.write_text(good)
        with (self.td / units[0]["deck"]).open("a") as fh:
            fh.write("* edited\n")
        with self.assertRaisesRegex(SystemExit, "local deck differs"):
            self.collect("screen")

    def test_retry_replaces_only_the_errored_rows(self):
        units = self.prepare("grid", "--candidates", "asbuilt")
        lost = [units[1]["id"], units[7]["id"]]
        self.report("grid", units, lambda uid: "timeout" if uid in lost else "pass")
        out = self.collect("grid")
        before = g.read(out)
        self.combined([u for u in units if u["id"] in lost])
        with self.assertRaisesRegex(SystemExit, "never came back"):  # a retry report alone
            self.collect("grid", "--run", "combined")
        self.collect("grid", "--run", "combined", "--retry")
        after = g.read(out)
        self.assertEqual([r["unit"] for r in after], [r["unit"] for r in before])
        for old, new in zip(before, after):
            if old["unit"] in lost:
                self.assertEqual((new["unit_status"], new["request"]), ("pass", "combined"))
            else:
                self.assertEqual(new, old)
        env = json.loads(out.with_suffix(".environment.json").read_text())
        self.assertEqual(env["remote"]["job_id"], "job-grid")
        self.assertEqual(env["table_sha256"], hashlib.sha256(out.read_bytes()).hexdigest())
        self.assertEqual([(r["remote"]["job_id"], r["units"]) for r in env["retries"]], [("job-combined", lost)])

    def test_retry_needs_a_report_of_the_named_run_with_a_job(self):
        out, lost = self.errored_grid()
        env = out.with_suffix(".environment.json")
        before = out.read_bytes(), env.read_bytes()
        retry = ("grid", "--run", "combined", "--retry")
        path = self.td / "artifacts" / "combined" / "report.json"
        good = json.loads(path.read_text())
        original = json.loads((self.td / "artifacts" / "grid" / "report.json").read_text())
        for message, report in (("is not a run of", original),
                                ("names no fleet job", {**good, "environment": {}}),
                                ("produced the rows", {**good, "environment": original["environment"]})):
            with self.subTest(message=message):
                path.write_text(json.dumps(report))
                with self.assertRaisesRegex(SystemExit, message):
                    self.collect(*retry)
                self.assertEqual((out.read_bytes(), env.read_bytes()), before)

    def test_a_missing_reference_point_is_refused(self):
        units = self.prepare("screen", "--candidates", "asbuilt")
        self.report("screen", units)
        rows = {k: v for k, v in SEEDS.items() if k != ("bcs", "125", "3.63")}
        with unittest.mock.patch.object(g, "parse_seeds", lambda lines: rows):
            with self.assertRaisesRegex(SystemExit, "no usable fb reference"):
                self.collect("screen")
        self.assertFalse((self.td / "screen.tsv").exists())


class Summary(unittest.TestCase):
    def summarize(self, stage, rows):
        with tempfile.TemporaryDirectory() as td:
            with (Path(td) / f"{stage}.tsv").open("w", newline="") as fh:
                w = csv.DictWriter(fh, g.ROWS, restval="", delimiter="\t")
                w.writeheader()
                w.writerows(rows)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                g.main(["summary", "--results", td])
            return out.getvalue()

    def test_mc_is_reported_per_supply(self):
        rows = []
        for vdd, db in (("2.97", 70), ("3.30", 55)):
            for tag in ("d000", "d001", "d000-rep", "neg000", "plain"):
                rows.append({"candidate": "xmp34-w5", "unit": f"mc_xmp34-w5_bcs_125c_{vdd}_{tag}",
                             "corner": "bcs", "temp_c": "125", "vdd_v": vdd, "verdict": "pass",
                             "psrr_dc_db": db, "fb_delta_v": 0})
        low, high = self.summarize("mc", rows).split("### ")[1:]
        self.assertIn("2.97 V", low)
        self.assertIn("at or below 60 dB: 0 of 2", low)
        self.assertIn("at or below 60 dB: 2 of 2", high)
        for block in (low, high):
            self.assertIn("reads identically", block)
            self.assertIn("2 graded of 2 decks against the plain sections, 1 distinct", block)

    def test_mc_statistics_leave_out_invalid_readings_and_count_them(self):
        base = {"candidate": "xmp34-w5", "corner": "bcs", "temp_c": "125", "vdd_v": "3.30", "fb_delta_v": 0}
        ok = dict(base, verdict="pass", unit_status="pass")
        rows = [dict(ok, unit="mc_x_d000", psrr_dc_db=52.65),
                dict(base, unit="mc_x_d001", verdict="fail", unit_status="pass",
                     verdict_problems="op_landed_far_from_seed", psrr_dc_db=80),
                dict(base, unit="mc_x_d002", verdict="fail", unit_status="pass",
                     verdict_problems="missing psrr_dc_lin", psrr_dc_db=""),
                dict(base, unit="mc_x_neg000", verdict="error", unit_status="timeout")]
        text = self.summarize("mc", rows)
        self.assertIn("mean 52.65 dB", text)
        self.assertIn("at or below 60 dB: 1 of 1", text)
        self.assertIn("1 bench failure (missing psrr_dc_lin)", text)
        self.assertIn("1 bench failure (op_landed_far_from_seed)", text)
        self.assertIn("INCOMPLETE, 11 required (invalid: 1 timeout)", text)
        self.assertIn("parity: not established", text)
        self.assertIn("no valid reading", self.summarize("mc", rows[1:]))

    def test_mc_lists_invalid_draws_with_ids_and_reasons(self):
        base = {"candidate": "xmp34-w5", "corner": "bcs", "temp_c": "125", "vdd_v": "3.30", "fb_delta_v": 0}
        rows = [dict(base, unit=f"mc_xmp34-w5_bcs_125c_3p30v_d{i:03d}", verdict="pass", unit_status="pass",
                     psrr_dc_db=66) for i in range(3)]
        rows.append(dict(base, unit="mc_xmp34-w5_bcs_125c_3p30v_d003", verdict="error", unit_status="timeout",
                         verdict_problems="timeout"))
        rows.append(dict(base, unit="mc_xmp34-w5_bcs_125c_3p30v_d004", verdict="fail", unit_status="pass",
                         verdict_problems="op_landed_far_from_seed", psrr_dc_db=61))
        for tag, db in (("d000-rep", 66), *[(f"neg{i:03d}", 70) for i in range(10)], ("plain", 70)):
            rows.append(dict(base, unit=f"mc_xmp34-w5_bcs_125c_3p30v_{tag}", verdict="pass", unit_status="pass",
                             psrr_dc_db=db))
        text = self.summarize("mc", rows)
        self.assertIn("draws: 5 attempted, 3 valid (invalid: 1 bench failure (op_landed_far_from_seed), "
                      "1 timeout)", text)
        self.assertIn("- invalid draws, not readings: `d003` timeout; `d004` bench failure (op_landed_far_from_seed)",
                      text)
        self.assertIn("min 66.00 dB (`d000`)", text)
        self.assertIn("| `xmp34-w5` | `bcs`/125 °C/3.30 V | 3 of 5 | 66.00–66.00 | 66.00 ± 0.00 | 0 of 3 | "
                      "`d003` (timeout), `d004` (bench failure) | identical | 11 of 11 decks, 1 distinct reading |",
                      text)
        self.assertIn("11 graded of 11 decks against the plain sections, 1 distinct readings (must be 1): "
                      "10 seeded and 1 unseeded, all read the same", text)

    def test_draws_past_999_are_counted(self):
        rows = [{"candidate": "xmp34-w5", "unit": f"mc_x_d{i:03d}", "corner": "bcs", "temp_c": "125",
                 "vdd_v": "3.30", "verdict": "pass", "psrr_dc_db": 55 if i >= 1000 else 70, "fb_delta_v": 0}
                for i in range(1200)]
        self.assertIn("at or below 60 dB: 200 of 1200", self.summarize("mc", rows))

    def test_a_fully_errored_sweep_and_grid_are_listed(self):
        pert = [{"candidate": "xmp34-w5", "corner": "bcs", "temp_c": "125", "vdd_v": "3.30", "verdict": "error",
                 "unit_status": "timeout", "edits": f"XMP3.w={w},XMP4.w={w}"} for w in ("4.95", "5", "5.05")]
        text = self.summarize("pert", pert)
        self.assertIn("`bcs`/125 °C/3.30 V | ±1 % | 0 of 3 (INCOMPLETE) | no valid reading", text)
        grid = [dict(r, verdict="error") for r in pert]
        self.assertIn("no valid reading | n/a | n/a | 3 timeout", self.summarize("grid", grid))

    def test_a_grid_miss_is_reported_not_rejected(self):
        rows = [{"candidate": "xmp34-w5", "corner": "bcs", "temp_c": "125", "vdd_v": "3.30", "verdict": "pass",
                 "psrr_dc_db": 59}]
        self.assertIn("1 of 1 graded", self.summarize("grid", rows))

    def test_pert_step_with_two_corners(self):
        rows = [{"candidate": "xmp34-w5", "corner": "bcs", "temp_c": "125", "vdd_v": vdd, "verdict": "pass",
                 "edits": f"XMP3.w={w},XMP4.w={w}", "psrr_dc_db": 70}
                for w in ("4.95", "5", "5.05") for vdd in ("2.97", "3.63")]
        self.assertIn("in steps of 1 %", self.summarize("pert", rows))


if __name__ == "__main__":
    unittest.main()
