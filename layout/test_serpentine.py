#!/usr/bin/env python3
"""Self-test for the PDK-convention serpentine (issue #907): every folded
poly resistor this repo draws must come out so that the ``(w, l, b, ps)`` the
IHP LVS runset measures off it reproduce the schematic's straight-bar ``l``
under the PDK compact model, ``leff = (b+1)*l + (2/kappa*w + ps)*b``,
``kappa = 1.85``.

    python3 layout/test_serpentine.py

Stdlib only -- ``layout/serpentine.py`` imports no klayout, so the hygiene
job (bare python3) runs this. Each resistor's ``w``/``l`` are read off the
committed schematic netlists and its leg count off the generator that folds
it, so a change to either that broke the convention fails here rather than
in a PDK run.

Three layers, so a regression is caught wherever it shows:

1. The plan and the geometry (``layout/serpentine.py``): the model's ``leff``
   on the runset-reported parameters is the nominal within manufacturing-grid
   rounding; the geometry is the PCell's own construction (aligned stripes,
   ``w``-thick links beyond the stripe span, one bend per link); the
   x-footprint is the #173 fold's, unchanged, and every edge is on the grid.
   The runset's two geometry-reading steps are re-derived from the box list by
   ``serpentine.runset_res_params``, a pure-Python replica of
   ``calc_res_params`` validated against the pinned runset on the probe rows
   of ``sg13cmos5l-bandgap`` decision record 0026 and on this repo's streams.
2. Known-bad control: #173's construction -- full-height legs that already
   contain the corner squares -- reads ``l = h`` and misses the nominal, so a
   plan that drifted back to it cannot pass quietly.
3. Edge cases: parities, the straight bar, and plans that must be refused.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from serpentine import (  # noqa: E402
    GRID_NM,
    NM_PER_UM,
    fold_plan,
    model_leff_um,
    poly_res_core_geometry,
    runset_res_params,
)

ROOT = Path(__file__).resolve().parents[1]
GAP_MIN = 0.4  # RES_FOLD_GAP_UM, both layout/common*.py modules
TOL_REL = 1e-3  # the +-0.1 % the sibling port accepted (#286)
X0, Y0 = 100.0, 50.0

#: The #173 fold's pitch for each folded resistor -- the x-footprint every
#: committed layout's terminals and assembly routing are placed on.
PITCH_173 = {
    "sg13g2": {"R1": 2.40, "R2": 2.40, "RPU": 1.54, "RU1": 2.40},
    "sg13cmos5l": {"R1": 2.44, "R2": 2.40, "RPU": 1.54},
}
VARIANTS = (
    ("sg13g2", ("design/netlist/bandgap_core.spice", "design/netlist/bandgap_startup.spice"),
     ("layout/bandgap_core/generate.py", "layout/bandgap_startup/generate.py")),
    ("sg13cmos5l", ("design/sg13cmos5l/netlist/bandgap_core.spice",
                    "design/sg13cmos5l/netlist/bandgap_startup.spice"),
     ("layout/sg13cmos5l-bandgap_core/generate.py",
      "layout/sg13cmos5l-bandgap_startup/generate.py")),
)

_CARD = re.compile(r"^X(?P<name>\w+)\s+\S+\s+\S+\s+\S+\s+(?:rppd|rhigh)\s+(?P<params>.*)$")
_NOMINAL = re.compile(r"^(?P<name>[A-Z0-9]+)_W, (?P=name)_L\s*=\s*[\d.]+,\s*(?P<l>[\d.]+)\s*$")
_LEGS = re.compile(r"^(?P<name>[A-Z0-9]+)_LEGS\s*=\s*(?P<legs>\d+)\s*$")


def generator_lengths(*generators: str) -> dict[str, float]:
    """``name -> nominal l`` for every ``<NAME>_W, <NAME>_L`` pair in the generators."""
    lengths = {}
    for rel in generators:
        for line in (ROOT / rel).read_text(encoding="utf-8").splitlines():
            match = _NOMINAL.match(line)
            if match:
                lengths[match["name"]] = float(match["l"])
    return lengths


def schematic_cards(netlists, nominals) -> dict[str, tuple[float, float]]:
    """``name -> (w, nominal l)`` for every resistor card in the committed netlists.

    Two card shapes exist. A straight-bar card (``w=.. l=..``) carries the
    nominal ``l`` itself. A pre-folded card (``ps=.. w=.. l=.. b=N``, the
    ``(l, b, ps)`` restatement LVS pairs against) carries the per-leg stripe
    ``l``, so its nominal is the length its generator folds (``<NAME>_L``);
    :meth:`SerpentineTest.test_prefolded_cards_are_what_the_generators_draw`
    holds the card to that plan. Rounding the card's ``leff`` would not recover
    it: the grid residual can exceed 0.05 um (CMOS5L ``RPU``: 1411.374).
    Parameters are read by name, so their order on the card does not matter.
    """
    cards = {}
    for rel in netlists:
        for line in (ROOT / rel).read_text(encoding="utf-8").splitlines():
            match = _CARD.match(line)
            if not match:
                continue
            params = dict(tok.split("=", 1) for tok in match["params"].split() if "=" in tok)
            num = lambda key, default=None: (  # noqa: E731
                float(params[key].rstrip("u")) if key in params else default
            )
            w, l, b, ps = num("w"), num("l"), int(num("b", 0)), num("ps", 0.0)
            cards[match["name"]] = (w, nominals[match["name"]] if b > 0 else l)
    return cards


def generator_legs(*generators: str) -> dict[str, int]:
    """``name -> legs`` for every ``<NAME>_LEGS`` constant in the generators."""
    legs = {}
    for rel in generators:
        for line in (ROOT / rel).read_text(encoding="utf-8").splitlines():
            match = _LEGS.match(line)
            if match:
                legs[match["name"]] = int(match["legs"])
    return legs


def resistors() -> list[tuple[str, str, float, float, int, float]]:
    """``(variant, name, w, l, legs, pitch_173)`` for every folded resistor.

    The trim ladder's unit (``RU1``, one of 255 identical straight bars) is
    drawn with a literal ``legs=1`` rather than a ``*_LEGS`` constant.
    """
    out = []
    for variant, netlists, generators in VARIANTS:
        cards = schematic_cards(netlists, generator_lengths(*generators))
        legs = generator_legs(*generators)
        for name, pitch in PITCH_173[variant].items():
            out.append((variant, name, *cards[name], legs.get(name, 1), pitch))
    return out


RESISTORS = resistors()


def on_grid(value_um: float) -> bool:
    return round(value_um * NM_PER_UM) % GRID_NM == 0


def leff_rel(w: float, l: float, b: int, ps: float, nominal: float) -> float:
    return model_leff_um(w, l, b, ps) / nominal - 1.0


def fold_173(w: float, l: float, legs: int) -> dict:
    """The retired #173/#573 ``fold_plan``: ``legs*h + (legs-1)*g == l`` with
    ``g`` the smallest grid-aligned gap that divides evenly."""
    _, l_nm, gap_min_nm = (round(v * NM_PER_UM) for v in (w, l, GAP_MIN))
    gap_start = -(-gap_min_nm // GRID_NM) * GRID_NM
    for gap_nm in range(gap_start, gap_start + legs * GRID_NM, GRID_NM):
        remainder = l_nm - (legs - 1) * gap_nm
        if remainder > 0 and remainder % legs == 0:
            return {"leg_len_um": remainder // legs / NM_PER_UM, "gap_um": gap_nm / NM_PER_UM}
    raise AssertionError("no #173 fold")


class SerpentineTest(unittest.TestCase):
    def check_pcell_construction(self, w: float, l: float, legs: int) -> tuple[dict, dict, dict]:
        """Assert the PCell construction and its runset reading; return them."""
        plan = fold_plan(w, l, legs, GAP_MIN)
        geom = poly_res_core_geometry(X0, Y0, w, legs, plan)
        top = Y0 + plan["leg_len_um"]
        stripes, links = geom["core"][:legs], geom["core"][legs:]

        for stripe in stripes:
            self.assertAlmostEqual((stripe[1], stripe[3]), (Y0, top), places=9)
            self.assertAlmostEqual(stripe[2] - stripe[0], w, places=9)
        self.assertEqual(len(links), legs - 1)
        for i, link in enumerate(links):
            self.assertAlmostEqual(link[3] - link[1], w, places=9)
            self.assertAlmostEqual((link[0], link[2]), (stripes[i][0], stripes[i + 1][2]), places=9)
            self.assertAlmostEqual(link[1] if i % 2 == 0 else link[3], top if i % 2 == 0 else Y0, places=9)
        self.assertEqual(
            {round(stripes[i + 1][0] - stripes[i][2], 9) for i in range(legs - 1)},
            {plan["gap_um"]} if legs > 1 else set(),
        )
        self.assertGreaterEqual(plan["gap_um"], GAP_MIN)
        self.assertTrue(on_grid(plan["gap_um"]) and on_grid(plan["leg_len_um"]))

        rep = runset_res_params(geom, w, legs, plan)
        self.assertEqual((rep["w"], rep["b"]), (w, legs - 1))
        if legs > 1:
            self.assertAlmostEqual(rep["l"], plan["leg_len_um"] + w, places=9)
            self.assertAlmostEqual(rep["ps"], plan["gap_um"], places=9)
        else:
            self.assertAlmostEqual(rep["l"], l, places=9)
            self.assertEqual(rep["ps"], 0.0)

        for x_lo, y_lo, x_hi, y_hi in geom["core"]:
            for x in (x_lo, x_hi):
                self.assertTrue(on_grid(x - X0), (x, "off the manufacturing grid"))
            for y in (y_lo, y_hi):
                self.assertTrue(on_grid(y - Y0), (y, "off the manufacturing grid"))
        return plan, geom, rep

    def test_prefolded_cards_are_what_the_generators_draw(self):
        """Issue #1020: each CMOS5L card states the (l, b, ps) the runset reads
        off the drawn, on-grid fold, with leff within tolerance of nominal."""
        _, netlists, generators = VARIANTS[1]
        nominals, legs = generator_lengths(*generators), generator_legs(*generators)
        seen = set()
        for rel in netlists:
            for line in (ROOT / rel).read_text(encoding="utf-8").splitlines():
                match = _CARD.match(line)
                if not match:
                    continue
                name = match["name"]
                seen.add(name)
                with self.subTest(resistor=name):
                    params = dict(tok.split("=", 1) for tok in match["params"].split())
                    w, l, ps = (float(params[k].rstrip("u")) for k in ("w", "l", "ps"))
                    b = int(params["b"])
                    nominal, n = nominals[name], legs[name]
                    plan = fold_plan(w, nominal, n, GAP_MIN)
                    rep = runset_res_params(
                        poly_res_core_geometry(X0, Y0, w, n, plan), w, n, plan
                    )
                    self.assertAlmostEqual(l, rep["l"], places=9)
                    self.assertAlmostEqual(ps, rep["ps"], places=9)
                    self.assertEqual(b, rep["b"])
                    self.assertTrue(on_grid(l - w) and on_grid(ps))
                    self.assertLessEqual(abs(leff_rel(w, l, b, ps, nominal)), TOL_REL)
        self.assertEqual(seen, {"R1", "R2", "RPU"})

    def test_every_folded_resistor_reproduces_its_nominal(self):
        self.assertEqual([(v, n) for v, n, *_ in RESISTORS],
                         [("sg13g2", "R1"), ("sg13g2", "R2"), ("sg13g2", "RPU"), ("sg13g2", "RU1"),
                          ("sg13cmos5l", "R1"), ("sg13cmos5l", "R2"), ("sg13cmos5l", "RPU")])
        for variant, name, w, l, legs, pitch_173 in RESISTORS:
            with self.subTest(variant=variant, resistor=name):
                plan, geom, rep = self.check_pcell_construction(w, l, legs)
                top = Y0 + plan["leg_len_um"]

                self.assertLessEqual(abs(plan["leff_um"] - l) * NM_PER_UM, legs * GRID_NM / 2)
                self.assertLessEqual(abs(plan["leff_rel_err"]), TOL_REL)
                self.assertAlmostEqual(plan["reported_l_um"], rep["l"], places=9)
                self.assertLessEqual(abs(leff_rel(rep["w"], rep["l"], rep["b"], rep["ps"], l)), TOL_REL)

                self.assertAlmostEqual(plan["pitch_um"], pitch_173, places=9)
                self.assertAlmostEqual(plan["width_um"], (legs - 1) * pitch_173 + w, places=9)
                self.assertAlmostEqual(geom["leg_x"](legs - 1), X0 + (legs - 1) * pitch_173, places=9)
                end_b = (X0 + (legs - 1) * pitch_173, top if legs % 2 else Y0)
                self.assertEqual(geom["ports"], ((X0, Y0), end_b))
                if legs == 1:
                    self.assertEqual(geom["core"], [(X0, Y0, X0 + w, top)])
                    self.assertEqual((geom["y_bot"], geom["y_ext_top"]), (Y0, top))
                    self.assertEqual(plan["leff_rel_err"], 0.0)
                else:
                    self.assertEqual((geom["y_bot"], geom["y_ext_top"]), (Y0 - w if legs > 2 else Y0, top + w))
                    self.assertAlmostEqual(plan["height_um"], top + w - geom["y_bot"], places=9)

    def test_bbox_covers_the_links_beyond_the_stripes(self):
        plan = fold_plan(2.0, 82.7, 6, GAP_MIN)
        geom = poly_res_core_geometry(X0, Y0, 2.0, 6, plan)
        top = Y0 + plan["leg_len_um"]
        end_b_x = X0 + 5 * plan["pitch_um"]
        pad_a = (X0 - 0.1, Y0 - 0.5, X0 + 2.1, Y0)
        pad_b = (end_b_x - 0.1, Y0 - 0.5, end_b_x + 2.1, Y0)
        self.assertEqual(geom["bbox"](pad_a, pad_b), (X0 - 0.1, Y0 - 2.0, end_b_x + 2.1, top + 2.0))
        inside = (X0, Y0, X0 + 2.0, Y0 + 2.0)
        self.assertEqual(geom["bbox"](inside, inside), (X0, Y0 - 2.0, X0 + plan["width_um"], top + 2.0))

    def test_parities_report_stripe_plus_width(self):
        for legs, l in ((2, 60.0), (3, 100.0), (5, 300.0), (7, 400.0), (30, 1411.3)):
            with self.subTest(legs=legs):
                w = 2.0
                plan, geom, rep = self.check_pcell_construction(w, l, legs)
                self.assertLessEqual(abs(leff_rel(rep["w"], rep["l"], rep["b"], rep["ps"], l)), TOL_REL)
                self.assertLessEqual(abs(plan["leff_um"] - l) * NM_PER_UM, legs * GRID_NM / 2)
                top = Y0 + plan["leg_len_um"]
                self.assertEqual(geom["ports"][1], (X0 + (legs - 1) * plan["pitch_um"], top if legs % 2 else Y0))

    def test_known_bad_control_is_the_173_fold(self):
        # Legs of full height h with the links filling the gap INSIDE the legs'
        # y-extent, at the (h, gap) that construction drew for each resistor.
        for variant, name, w, l, legs, _ in RESISTORS:
            if legs == 1:
                continue
            with self.subTest(variant=variant, resistor=name):
                old = fold_173(w, l, legs)
                h, gap = old["leg_len_um"], old["gap_um"]
                lx = [X0 + i * (w + gap) for i in range(legs)]
                top = Y0 + h
                core = [(x, Y0, x + w, top) for x in lx]
                core += [((lx[i] + w, top - w, lx[i + 1], top) if i % 2 == 0 else (lx[i] + w, Y0, lx[i + 1], Y0 + w))
                         for i in range(legs - 1)]
                geom = {"core": core, "ports": ((X0, Y0), (lx[-1], top if legs % 2 else Y0))}
                rep = runset_res_params(geom, w, legs, {"pitch_um": w + gap, "leg_len_um": h})
                self.assertAlmostEqual(rep["l"], h, places=9)
                self.assertAlmostEqual(rep["ps"], gap, places=9)
                rel = leff_rel(w, rep["l"], rep["b"], rep["ps"], l)
                self.assertGreater(rel, TOL_REL)
                if name == "RPU":
                    self.assertAlmostEqual(rel, 0.024, delta=0.001)

    def test_impossible_plans_are_refused(self):
        for w, l, legs in ((2.0, 100.0, 0), (2.0, 20.0, 5), (-2.0, 100.0, 5)):
            with self.subTest(w=w, l=l, legs=legs), self.assertRaises(ValueError):
                fold_plan(w, l, legs, GAP_MIN)


if __name__ == "__main__":
    unittest.main()
