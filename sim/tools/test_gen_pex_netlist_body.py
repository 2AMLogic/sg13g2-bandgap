#!/usr/bin/env python3
"""Self-test for gen_pex_netlist_body.py (issue #278). Stdlib only."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_pex_netlist_body as g  # noqa: E402


class GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pex = g.DEFAULT_PEX.read_text()
        cls.design = g.DEFAULT_DESIGN.read_text()
        cls.body = g.generate(cls.pex, cls.design)

    def cards(self, prefix: str) -> list[str]:
        return [
            ln for ln in self.body.splitlines() if ln.startswith(prefix) and not ln.startswith("*")
        ]

    def test_committed_extraction_generates_a_valid_chain(self) -> None:
        self.assertEqual(g.verify(self.body), [])

    def test_core_body_is_byte_stable(self) -> None:
        self.assertEqual(
            hashlib.sha256(self.body.encode()).hexdigest(),
            "d64b3a1a09166ef6a81326361e3f53ac9544be10f1dbd7af296b9319fe889c25",
        )

    def test_device_inventory(self) -> None:
        self.assertEqual(len(self.cards("XRU")), 255)
        self.assertEqual(
            sorted(c.split()[0] for c in self.cards("XM")),
            ["XM1", "XM2A", "XM2B", "XM3A", "XM3B", "XM3C"],
        )
        self.assertEqual(sorted(c.split()[0] for c in self.cards("XR2") + self.cards("XR1")), ["XR1", "XR2"])
        self.assertEqual(len(self.cards("XQ")), 3)
        self.assertFalse(self.cards("XXTRIM"))
        self.assertFalse(re.search(r"^RS\d", self.body, re.M | re.I))

    def test_hub_tags_are_read_off_the_cards(self) -> None:
        # M$4 (XM3A) drain/source hubs, straight from the committed card.
        m4 = next(c for c in self.pex.splitlines() if c.startswith("M$4 "))
        nd, _ng, ns, nb = m4.split()[1:5]
        xm3a = self.cards("XM3A")[0].split()
        self.assertEqual(xm3a[1:5], [nd.lower(), "fb", ns.lower(), nb.lower()])

    def test_tap_net_is_legal_and_renamed(self) -> None:
        cards = "\n".join(ln for ln in self.body.splitlines() if not ln.startswith("*"))
        self.assertNotIn("|", cards)
        self.assertNotIn("$", cards)
        self.assertIn("tn0__t0", cards)

    def test_wire_cards_preserved_except_unreferenced_hubs(self) -> None:
        src = len(g._wire_cards(self.pex))
        kept = len([ln for ln in self.body.split("* Wire parasitics\n", 1)[1].splitlines() if ln])
        m = re.search(r"(\d+) unreferenced hub legs dropped", self.body)
        self.assertEqual(kept + int(m.group(1)), src)

    def test_broken_ladder_is_detected(self) -> None:
        lines = self.body.splitlines()
        i = next(n for n, ln in enumerate(lines) if ln.startswith("XRU100 "))
        toks = lines[i].split()
        toks[2] = "vss"  # cut the chain after XRU100
        lines[i] = " ".join(toks)
        problems = g.verify("\n".join(lines))
        self.assertTrue(any("XRU100" in p for p in problems))

    def test_unmatched_device_is_an_error(self) -> None:
        bad = self.pex.replace("W=8U", "W=7U", 1)
        with self.assertRaises(g.GenerationError):
            g.generate(bad, self.design)


class TopGeneratorTests(unittest.TestCase):
    """The bandgap_top cell: three subckts flattened, merged label nets, the
    XMKFB drain split (issue #278's remaining half)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.pex = g.TOP_PEX.read_text()
        cls.design = g.TOP_DESIGN.read_text()
        cls.body = g.generate(cls.pex, cls.design, cell="top")

    def cards(self, prefix: str) -> list[str]:
        return [
            ln for ln in self.body.splitlines() if ln.startswith(prefix) and not ln.startswith("*")
        ]

    def test_committed_extraction_generates_a_valid_chain(self) -> None:
        self.assertEqual(g.verify(self.body), [])

    def test_device_inventory(self) -> None:
        self.assertEqual(len(self.cards("XRU")), 255)
        self.assertEqual(
            sorted(c.split()[0] for c in self.cards("XM")),
            [
                "XM1", "XM2A", "XM2B", "XM3A", "XM3B", "XM3C",
                "XMKFB", "XMN1", "XMN2", "XMN3", "XMN4",
                "XMP1", "XMP2", "XMP3", "XMP4", "XMSENSE", "XMTAIL",
            ],
        )
        self.assertEqual(
            sorted(
                c.split()[0]
                for c in self.cards("XR")
                if not c.split()[0].startswith("XRU")
            ),
            ["XR1", "XR2", "XRPU"],
        )
        self.assertEqual(len(self.cards("XQ")), 3)
        self.assertFalse(self.cards("XXTRIM"))
        self.assertFalse(re.search(r"^RS\d", self.body, re.M | re.I))

    def test_xrpu_is_rhigh(self) -> None:
        self.assertIn("rhigh", self.cards("XRPU")[0])

    def test_mkfb_drain_split(self) -> None:
        # XMKFB's own drain terminal moves onto the ammeter probe node and
        # Vmkfb bridges back to the extracted hub leg, + on the fb/net side
        # (the sign convention the hand templates established).
        xmkfb = self.cards("XMKFB")[0].split()
        self.assertEqual(xmkfb[1], "i_mkfb_probe")
        vmkfb = self.cards("Vmkfb")[0].split()
        self.assertEqual(vmkfb, ["Vmkfb", vmkfb[1], "i_mkfb_probe", "dc", "0"])
        self.assertEqual(vmkfb[1], "fb__t1")  # M$6's drain hub, aliased
        self.assertTrue(g.HUB_RE.match(vmkfb[1]))

    def test_merged_label_nets_are_legal_and_renamed(self) -> None:
        cards = "\n".join(ln for ln in self.body.splitlines() if not ln.startswith("*"))
        self.assertNotIn("|", cards)
        self.assertNotIn("$", cards)
        for alias in ("fb", "sns1", "sns2", "tn0"):
            self.assertIn(alias, cards)

    def test_mos_gate_fidelity_against_the_extraction(self) -> None:
        # M$5 is XMSENSE: gate IN_N|SNS1__t0 -> sns1__t0, straight off the card.
        m5 = next(c for c in self.pex.splitlines() if c.startswith("M$5 "))
        _nd, ng, _ns, _nb = m5.split()[1:5]
        xmsense = self.cards("XMSENSE")[0].split()
        self.assertEqual(xmsense[2], ng.lower().replace("in_n|sns1", "sns1"))

    def test_wire_cards_preserved_except_unreferenced_hubs(self) -> None:
        src = len(g._wire_cards(self.pex))
        kept = len([ln for ln in self.body.split("* Wire parasitics\n", 1)[1].splitlines() if ln])
        m = re.search(r"(\d+) unreferenced hub legs dropped", self.body)
        self.assertEqual(kept + int(m.group(1)), src)

    def test_top_body_is_byte_stable_without_core_parse(self) -> None:
        with patch.object(
            g, "_design", side_effect=AssertionError("unexpected core parse")
        ):
            body = g.generate(self.pex, self.design, cell="top")
        self.assertEqual(
            hashlib.sha256(body.encode()).hexdigest(),
            "7251f185bc7e55d50cf46e937da3d25f02d496285d1479e5450dfe392300e55f",
        )

    def test_mirror_is_resized_in_the_extraction(self) -> None:
        # M$1-M$4 are XMN1-XMN4 at issue #303's w=40u l=4u, read off the cards.
        for n, m in enumerate(("M$1", "M$2", "M$3", "M$4"), start=1):
            card = next(c for c in self.pex.splitlines() if c.startswith(m + " "))
            self.assertIn("nfet L=4U W=40U", card)
            self.assertEqual(self.cards(f"XMN{n}")[0].split()[-8:], [
                "w=40u", "l=4u", "ng=1", "m=1", "as=16p", "ad=16p", "ps=80.8u", "pd=80.8u",
            ])

    def test_folded_resistors_carry_the_schematic_l(self) -> None:
        # The DR-0018 pin's bend model (klayout-tools#9428) reads each
        # serpentine within 0.1 % of its card, not exactly: R1/R2/RPU extract
        # at 37.224595u/82.743243u/1410.032973u. Each is matched by (model,
        # W, terminal nets) and emitted at the schematic's l, and the header
        # records both lengths.
        for name, model, l, extracted in (
            ("XR1", "rppd", "37.2u", "37.224595u"),
            ("XR2", "rppd", "82.7u", "82.743243u"),
            ("XRPU", "rhigh", "1411.3u", "1410.032973u"),
        ):
            with self.subTest(name):
                card = self.cards(name)[0].split()
                self.assertEqual(card[4], model)
                self.assertIn(f"l={l}", card)
                self.assertNotIn(f"l={extracted}", card)
                self.assertIn(f"{name} l={l} (extracted L={extracted})", self.body)

    def test_resistor_length_beyond_the_bend_allowance_is_an_error(self) -> None:
        # R2's card at +/- 1 % of the schematic's 82.7u is outside the 0.2 %
        # allowance and fails; at +/- 0.12 % it is inside and is emitted at
        # the schematic's l -- the tightened allowance is a real gate, and
        # the committed 0.05 % residual has margin under it.
        r2 = "rppd r=10759.4482768 L=82.743243U W=2U"
        self.assertEqual(self.pex.count(r2), 1)
        for bad in ("L=81.8U", "L=83.6U"):
            with self.subTest(bad), self.assertRaisesRegex(g.GenerationError, "bend allowance"):
                g.generate(self.pex.replace(r2, f"rppd r=10759.4482768 {bad} W=2U"), self.design, cell="top")
        for ok in ("L=82.6U", "L=82.8U"):
            with self.subTest(ok):
                self.assertEqual(
                    g.verify(g.generate(self.pex.replace(r2, f"rppd r=10759.4482768 {ok} W=2U"), self.design, cell="top")),
                    [],
                )

    def test_resistor_allowance_uses_the_lvs_denominator(self) -> None:
        # `klt lvs` measures |a - b| / max(|a|, |b|). Against the committed
        # R2 extraction (82.743243u) a schematic l of 82.578u is 0.19971 %
        # that way and 0.20011 % relative to the schematic: LVS tolerates it,
        # so the generator must accept it too; 82.577u is outside for both.
        self.assertEqual(self.design.count("l=82.7u"), 1)
        accepted = self.design.replace("l=82.7u", "l=82.578u")
        body = g.generate(self.pex, accepted, cell="top")
        self.assertIn("XR2 l=82.578u (extracted L=82.743243u)", body)
        rejected = self.design.replace("l=82.7u", "l=82.577u")
        with self.assertRaisesRegex(g.GenerationError, "bend allowance"):
            g.generate(self.pex, rejected, cell="top")

    def test_lvs_requests_declare_the_same_design_tolerance(self) -> None:
        # The allowance above and the three SG13G2 LVS requests'
        # options.parameter_tolerance are one statement -- an extracted
        # folded resistor within this fraction of its schematic card is the
        # same device -- so they must not drift apart (issue #947).
        for cell in ("bandgap_core", "bandgap_startup", "bandgap_top"):
            with self.subTest(cell):
                request = json.loads(
                    (g.REPO_ROOT / "layout" / cell / "lvs_request.json").read_text()
                )
                self.assertEqual(request["options"]["parameter_tolerance"], g.RES_BEND_ALLOWANCE)

    def test_resistor_is_matched_by_terminal_nets(self) -> None:
        # R2's card on a net no schematic XR joins to finds no match: the
        # terminal nets, not (W, L), are the key.
        r2 = "X$137 IN_P|SNS2__t3 CB2__t0"
        self.assertEqual(self.pex.count(r2), 1)
        with self.assertRaisesRegex(g.GenerationError, "no schematic XR matches rppd w=2u on"):
            g.generate(self.pex.replace(r2, "X$137 DET__t9 CB2__t0"), self.design, cell="top")

    def test_suffixless_length_is_a_generation_error(self) -> None:
        for value in ("37.2", "4", "3.72e-05"):
            with self.assertRaises(g.GenerationError):
                g._len_um(value)


if __name__ == "__main__":
    unittest.main()
