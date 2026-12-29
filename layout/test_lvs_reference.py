#!/usr/bin/env python3
"""Self-test for `lvs_reference.py`'s symbol-formula resistor guard (issue #582)
and the flattener's internal-net scoping (issue #846).

    python3 layout/test_lvs_reference.py

The IHP symbols include bend and multiplier terms. The plain-element
converter evaluates their formulae for straight, single resistors only
(``b=0``, ``m=1``). These cases check that guard, the model values at two
geometries each, the card format for each output dialect, and the rule that
scopes a child's own internal net by instance only once two instances share
its raw name.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lvs_reference as lvr

RHIGH_LINE = "XRPU vdd det sub! rhigh w=1u l=1411.3u {bm}"  # bandgap_top's RPU
RPPD_LINE = "XR1 vref tn0 sub! rppd w=2u l=37.2u {bm}"  # bandgap_core's R1
LINES = {"rhigh": RHIGH_LINE, "rppd": RPPD_LINE}
PDKS = ("sg13g2", "sg13cmos5l")


def _convert(line: str, pdk: str) -> str:
    return lvr._convert_device_line(line, pdk)


class ResistorGuardTest(unittest.TestCase):
    def assert_rejects(self, line: str, pdk: str, *substrings: str) -> None:
        with self.assertRaises(ValueError) as ctx:
            _convert(line, pdk)
        message = str(ctx.exception)
        for substring in substrings:
            self.assertIn(substring, message)

    def test_guard_rejects_bends_and_multipliers(self):
        # SG13G2 stays straight-only; SG13CMOS5L accepts b>0 (see the
        # serpentine test below) but still rejects m != 1 on both.
        invalid = {
            "sg13g2": {"b=1": "m=1 b=1", "m=2": "m=2 b=0"},
            "sg13cmos5l": {"m=2": "m=2 b=0", "m=2,b=1": "m=2 b=1"},
        }
        for pdk in PDKS:
            for model, template in LINES.items():
                for setting, bm in invalid[pdk].items():
                    with self.subTest(pdk=pdk, model=model, setting=setting):
                        expected = f"{model} {setting.split(',')[0]}", "on line:"
                        self.assert_rejects(template.format(bm=bm), pdk, *expected)

    def test_cmos5l_serpentine_cards_use_model_effective_length(self):
        # The committed SG13CMOS5L (l, b, ps) cards (#914, restated on the 5 nm
        # grid by #1020) convert at their model length to 0.1 um. R1/R2 give the
        # straight-length cards' lines; RPU's grid residual rounds to 1411.4.
        cards = {
            "XR1 vref e3 sub! rppd ps=0.44u w=2u l=38u m=1 b=15": (
                "R1 vref e3 83893.4 rppd L=647U W=2U"
            ),
            "XR2 sns2 e2 sub! rppd ps=0.4u w=2u l=12.05u m=1 b=5": (
                "R2 sns2 e2 11064.9 rppd L=85.1U W=2U"
            ),
            "XRPU vdd det sub! rhigh ps=0.54u w=1u l=42.535u m=1 b=31": (
                "RPU vdd det 1999643.3 rhigh L=1411.4U W=1U"
            ),
        }
        for card, expected in cards.items():
            with self.subTest(card=card):
                self.assertEqual(_convert(card, "sg13cmos5l"), expected)

    def test_non_numeric_b_m_fail_loudly(self):
        for pdk in PDKS:
            for param in ("b", "m"):
                with self.subTest(pdk=pdk, param=param):
                    line = RHIGH_LINE.format(bm=f"{param}={{unresolved}}")
                    expected = f"rhigh {param}=", line, "non-numeric"
                    self.assert_rejects(line, pdk, *expected)

    def test_accepts_explicit_b0_m1(self):
        line = RHIGH_LINE.format(bm="m=1 b=0")
        self.assertEqual(
            _convert(line, "sg13g2"), "RPU vdd det 1999501.666667 rhigh L=1411.3U W=1U"
        )
        self.assertEqual(
            _convert(line, "sg13cmos5l"), "RPU vdd det 1999501.7 rhigh L=1411.3U W=1U"
        )

    def test_accepts_absent_b_m(self):
        # Absent b/m default to the allowed values (the symbols' own defaults).
        accepted = (
            ("sg13cmos5l", "rppd"),
            ("sg13cmos5l", "rhigh"),
            ("sg13g2", "rhigh"),
        )
        for pdk, model in accepted:
            with self.subTest(pdk=pdk, model=model):
                _convert(LINES[model].format(bm=""), pdk)

    def test_accepts_float_spelled_b0_m1(self):
        # Float compare, not string compare: `1.0`/`0.0` are the allowed values.
        for pdk, model in (("sg13g2", "rhigh"), ("sg13cmos5l", "rppd")):
            with self.subTest(pdk=pdk, model=model):
                _convert(LINES[model].format(bm="m=1.0 b=0.0"), pdk)

    def test_mos_multiplier_is_preserved(self):
        # Parallel devices (the amplifier's m=12 MCOMP) must not collapse to
        # one unit in the curated reference.
        card = "XMCOMP out d1 out out sg13_hv_pmos w=10u l=5u ng=1 m={m} mm_ok=1"
        for pdk in PDKS:
            with self.subTest(pdk=pdk):
                single = "MCOMP out d1 out out pfet L=5U W=10U"
                self.assertEqual(_convert(card.format(m=1), pdk), single)
                self.assertEqual(_convert(card.format(m=12), pdk), single + " M=12")

    def test_runset_resistor_cards(self):
        # The runset reads a substrate node followed immediately by the model.
        self.assertEqual(
            _convert(RHIGH_LINE.format(bm=""), "sg13g2-runset"),
            "RPU vdd det sub! rhigh l=1411.3u w=1u",
        )
        self.assertEqual(
            _convert(RPPD_LINE.format(bm=""), "sg13g2-runset"),
            "R1 vref tn0 sub! rppd l=37.2u w=2u",
        )

    def test_cmos5l_runset_cards(self):
        # Issue #937: the runset compares w/l/ps/b/m exactly, so a card's own
        # values are carried verbatim instead of evaluated, and the lateral
        # pnpMPA's a/p are written in metres as its reader takes them.
        self.assertEqual(
            _convert(
                "XR1 vref e3 sub! rppd ps=0.44u w=2u l=38u m=1 b=15", "sg13cmos5l-runset"
            ),
            "R1 vref e3 sub! rppd w=2u l=38u m=1 b=15 ps=0.44u",
        )
        self.assertEqual(
            _convert(
                "XQ2 vss vss e2 pnpMPA a={ 1u * 2u } p={ ( 1u + 2u ) * 2 } m=8",
                "sg13cmos5l-runset",
            ),
            "Q2 vss vss e2 pnpMPA a=2e-12 p=6e-06 m=8",
        )
        self.assertEqual(
            _convert("XM1 sns1 fb vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1", "sg13cmos5l-runset"),
            "M1 sns1 fb vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1",
        )


class CommittedRunsetReferenceTest(unittest.TestCase):
    """Both variants' committed runset references are what the generator
    derives from the committed netlist, each wrapped for its layout's top
    cell name with the schematic's three ports (issues #352, #937)."""

    ROOT = Path(__file__).resolve().parents[1]
    CELLS = {"sg13g2-runset": "bandgap_top", "sg13cmos5l-runset": "sg13cmos5l_bandgap_top"}

    def test_committed_references_regenerate(self):
        for pdk, cell in self.CELLS.items():
            with self.subTest(pdk=pdk):
                design = self.ROOT / "design"
                if pdk != "sg13g2-runset":
                    design = design / pdk.removesuffix("-runset")
                lines = lvr._flatten_runset(
                    str(design / "netlist" / "bandgap_top.spice"), lvr._TOP_PORTS, pdk, top=cell
                )
                self.assertEqual(
                    [ln for ln in lines if not ln.startswith("*")][0],
                    f".subckt {cell} vdd vss vref",
                )
                name = cell if pdk == "sg13g2-runset" else "sg13cmos5l-bandgap_top"
                committed = self.ROOT / "layout" / name / f"{name}.lvs_reference.runset.spice"
                self.assertEqual(committed.read_text(), "\n".join(lines) + "\n")


    def test_cmos5l_poly_resistor_bodies_are_tied_to_vss(self):
        # RB's body must not be a single-use local net: the bench grounds
        # `sub!`, and the layout draws the substrate as vss.
        root = self.ROOT / "layout" / "sg13cmos5l-bandgap_top"
        cards = (root / "sg13cmos5l-bandgap_top.lvs_reference.runset.spice").read_text()
        bodies = {
            line.split()[0]: line.split()[3]
            for line in cards.splitlines()
            if line.startswith("R")
        }
        self.assertEqual(bodies["Rx2_RB"], "vss")
        self.assertEqual(set(bodies.values()), {"vss"})


class InternalNetScopeTest(unittest.TestCase):
    CALLS = [("i1", ["vdd"], "child_a"), ("i2", ["vdd"], "child_b")]
    SUBCKTS = {
        "child_a": {
            "ports": ["vdd"],
            "lines": ["XR1 same vdd rppd", "XR2 same priv_a rppd"],
        },
        "child_b": {
            "ports": ["vdd"],
            "lines": ["XR1 same vdd rppd", "XR2 same priv_b rppd"],
        },
    }

    def test_shared_name_is_scoped_per_instance_and_private_names_stay_bare(self):
        self.assertEqual(
            lvr._internal_net_scopes(self.CALLS, self.SUBCKTS),
            {
                ("i1", "same"): "i1.same",
                ("i2", "same"): "i2.same",
                ("i1", "priv_a"): "priv_a",
                ("i2", "priv_b"): "priv_b",
            },
        )


class ResistorFormulaTest(unittest.TestCase):
    def test_pin_rppd(self):
        self.assertEqual(round(lvr._rppd_ohms(1.0, 10.0), 6), 2654.493042)
        # bandgap_core R1
        self.assertEqual(round(lvr._rppd_ohms(2.0, 37.2), 6), 4856.535394)

    def test_pin_rhigh(self):
        self.assertEqual(round(lvr._rhigh_ohms(1.0, 10.0), 6), 14326.666667)
        # bandgap_top RPU
        self.assertEqual(round(lvr._rhigh_ohms(1.0, 1411.3), 6), 1999501.666667)


if __name__ == "__main__":
    unittest.main()
