#!/usr/bin/env python3
"""Regression tests for the loop-gain solve-invariance test (issue #970).

Replays COMMITTED sweeps (read-only, no ngspice, no PDK) from
sim/loop-gain-phase-margin/invariance/results/ac/ through
tools/solve_quality_invariance.py: the two anchor classes the thresholds
were calibrated on -- the 40u/4u-mirror deck (ripple-rejected, INVARIANT:
a real notch) and the #271 control deck (ripple-rejected, NOT invariant: a
corrupted solve) -- plus the old-mirror attribution deck (gate-OK, invariant,
its SPARSE twin corrupted). Also exercises the variant writer on the
committed deck and the rendered-deck-vs-design/netlist card check.
Run:  python3 sim/loop-gain-phase-margin/tools/test_solve_quality_invariance.py
"""
from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
EXP = TOOLS.parent
STUDY = EXP / "invariance"
AC = STUDY / "results" / "ac"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(STUDY))
import check_amp_cards  # noqa: E402
import solve_quality as sq  # noqa: E402
import solve_quality_invariance as svi  # noqa: E402

GATING = tuple(svi.VARIANTS)
BASES = ("xmn435", "asbuilt", "np")
# design/netlist/bandgap_amp.spice @ 1a13e216 (XMN1-4 40u/4u), node names
# as the loop-gain deck carries them (out -> fb_src, in_p -> sns2, in_n -> sns1).
AMP_CARDS_1A13E216 = (
    "XMTAIL tail fb_src vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1",
    "XMP1 d1 sns2 tail vdd sg13_hv_pmos w=20u l=1u ng=1 m=1",
    "XMP2 d2 sns1 tail vdd sg13_hv_pmos w=20u l=1u ng=1 m=1",
    "XMP3 pn pn vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1",
    "XMP4 fb_src pn vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1",
    "XMN1 d1 d1 vss vss sg13_hv_nmos w=40u l=4u ng=1 m=1",
    "XMN2 d2 d2 vss vss sg13_hv_nmos w=40u l=4u ng=1 m=1",
    "XMN3 fb_src d1 vss vss sg13_hv_nmos w=40u l=4u ng=1 m=1",
    "XMN4 pn d2 vss vss sg13_hv_nmos w=40u l=4u ng=1 m=1",
)


def rows(base: str, variant: str) -> list[sq.Row]:
    return sq.read_ac_txt(AC / f"{base}_{variant}.ac.txt")


def tsv_rows() -> dict[tuple[str, str], dict[str, str]]:
    with (STUDY / "results" / "invariance-results.tsv").open(encoding="utf-8") as fh:
        return {(r["label"], r["variant"]): r for r in csv.DictReader(fh, delimiter="\t")}


def close(a: float, b: float, tol: float = 5e-4) -> bool:
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


class InvarianceReplay(unittest.TestCase):
    def test_committed_tsv_reproduces_from_the_sweeps(self):
        table = tsv_rows()
        self.assertEqual(len(table), 3 * 5)
        for base in BASES:
            base_x = svi.crossover(AC / f"{base}_base.ac.txt")
            base_row = table[(base, "")]
            self.assertEqual(float(base_row["pm_deg"]), base_x["pm_deg"])
            self.assertEqual(base_row["quality"],
                             "ok" if sq.assess(rows(base, "base"))[0] else "inconclusive")
            for variant in (*GATING, "twin"):
                row = table[(base, variant)]
                cmp = svi.compare_sweeps(AC / f"{base}_base.ac.txt", AC / f"{base}_{variant}.ac.txt")
                self.assertEqual(row["gating"], "yes" if variant in GATING else "no", (base, variant))
                for key in ("band_max_dmag_db", "band_max_dphase_deg", "hf_max_dmag_db",
                            "dc_gain_delta_db"):
                    self.assertTrue(close(float(row[key]), cmp[key]), (base, variant, key))
                other_x = svi.crossover(AC / f"{base}_{variant}.ac.txt")
                self.assertTrue(close(float(row["pm_deg"]), other_x["pm_deg"]), (base, variant))
                expected = (svi.margin_agrees(base_x, other_x)[0]
                            and cmp["band_max_dmag_db"] <= svi.MAG_TOL_DB
                            and cmp["band_max_dphase_deg"] <= svi.PHASE_TOL_DEG)
                self.assertEqual(row["agree"], "yes" if expected else "no", (base, variant))

    def test_resized_amp_is_rejected_by_the_gate_but_invariant(self):
        ok, ripple, reason = sq.assess(rows("xmn435", "base"))
        self.assertFalse(ok)
        self.assertEqual(reason, "ripple_exceeds_threshold")
        self.assertTrue(ripple > sq.RIPPLE_MAX_DB)
        base_x = svi.crossover(AC / "xmn435_base.ac.txt")
        self.assertEqual(base_x["status"], "FOUND")
        self.assertTrue(close(base_x["pm_deg"], 11.2056))
        for variant in GATING:
            cmp = svi.compare_sweeps(AC / "xmn435_base.ac.txt", AC / f"xmn435_{variant}.ac.txt")
            self.assertLessEqual(cmp["band_max_dmag_db"], svi.MAG_TOL_DB, variant)
            self.assertLessEqual(cmp["band_max_dphase_deg"], svi.PHASE_TOL_DEG, variant)
            agrees, d_pm, _ = svi.margin_agrees(base_x, svi.crossover(AC / f"xmn435_{variant}.ac.txt"))
            self.assertTrue(agrees, variant)
            self.assertLessEqual(d_pm, 0.05, variant)
        self.assertEqual(svi.classify(False, True), "rejected-invariant")

    def test_271_control_is_corrupted(self):
        self.assertFalse(sq.assess(rows("np", "base"))[0])
        base_x = svi.crossover(AC / "np_base.ac.txt")
        self.assertTrue(close(base_x["pm_deg"], 36.3046))
        remedies = [svi.crossover(AC / f"np_{v}.ac.txt")["pm_deg"] for v in GATING]
        self.assertTrue(all(close(p, 95.4904) for p in remedies), remedies)
        for variant in GATING:
            cmp = svi.compare_sweeps(AC / "np_base.ac.txt", AC / f"np_{variant}.ac.txt")
            self.assertGreater(cmp["band_max_dmag_db"], svi.MAG_TOL_DB, variant)
            self.assertGreater(cmp["band_max_dphase_deg"], svi.PHASE_TOL_DEG, variant)
            agrees, d_pm, _ = svi.margin_agrees(base_x, svi.crossover(AC / f"np_{variant}.ac.txt"))
            self.assertFalse(agrees, variant)
            self.assertGreater(d_pm, 50.0, variant)
        self.assertTrue(close(svi.crossover(AC / "np_twin.ac.txt")["pm_deg"], -42.5918))
        self.assertEqual(svi.classify(False, False), "rejected-corrupted")

    def test_old_mirror_attribution_deck_is_gate_ok_and_invariant(self):
        self.assertTrue(sq.assess(rows("asbuilt", "base"))[0])
        base_x = svi.crossover(AC / "asbuilt_base.ac.txt")
        for variant in GATING:
            cmp = svi.compare_sweeps(AC / "asbuilt_base.ac.txt", AC / f"asbuilt_{variant}.ac.txt")
            self.assertLessEqual(cmp["band_max_dmag_db"], svi.MAG_TOL_DB, variant)
            self.assertTrue(svi.margin_agrees(base_x, svi.crossover(AC / f"asbuilt_{variant}.ac.txt"))[0])
        cmp = svi.compare_sweeps(AC / "asbuilt_base.ac.txt", AC / "asbuilt_twin.ac.txt")
        self.assertGreater(cmp["band_max_dmag_db"], svi.MAG_TOL_DB)
        self.assertEqual(svi.classify(True, True), "gate-ok")

    def test_thresholds_sit_in_the_gap_between_the_classes(self):
        phys_mag = max(svi.compare_sweeps(AC / f"{b}_base.ac.txt", AC / f"{b}_{v}.ac.txt")["band_max_dmag_db"]
                       for b in ("xmn435", "asbuilt") for v in GATING)
        corr_mag = min(svi.compare_sweeps(AC / "np_base.ac.txt", AC / f"np_{v}.ac.txt")["band_max_dmag_db"]
                       for v in GATING)
        self.assertLess(phys_mag, 0.5)
        self.assertGreater(corr_mag, 10.0)
        self.assertTrue(phys_mag < svi.MAG_TOL_DB < corr_mag)
        phys_ph = max(svi.compare_sweeps(AC / f"{b}_base.ac.txt", AC / f"{b}_{v}.ac.txt")["band_max_dphase_deg"]
                      for b in ("xmn435", "asbuilt") for v in GATING)
        corr_ph = min(svi.compare_sweeps(AC / "np_base.ac.txt", AC / f"np_{v}.ac.txt")["band_max_dphase_deg"]
                      for v in GATING)
        self.assertLess(phys_ph, 2.5)
        self.assertGreater(corr_ph, 90.0)
        self.assertTrue(phys_ph < svi.PHASE_TOL_DEG < corr_ph)
        phys_pm = max(abs(svi.crossover(AC / f"{b}_base.ac.txt")["pm_deg"]
                          - svi.crossover(AC / f"{b}_{v}.ac.txt")["pm_deg"])
                      for b in ("xmn435", "asbuilt") for v in GATING)
        corr_pm = min(abs(svi.crossover(AC / "np_base.ac.txt")["pm_deg"]
                          - svi.crossover(AC / f"np_{v}.ac.txt")["pm_deg"]) for v in GATING)
        self.assertLess(phys_pm, 1.0)
        self.assertGreater(corr_pm, 50.0)
        self.assertTrue(phys_pm < svi.PM_TOL_DEG < corr_pm)

    def test_fine_grid_resolves_the_notch_the_gate_rejected(self):
        base, fine = rows("xmn435", "base"), rows("xmn435", "fine")
        self.assertEqual((len(base), len(fine)), (271, 2701))
        # Shared frequencies are the SAME solve, so the response agrees up to
        # the SPARSE + 1e9 H deck's own roundoff floor, which grows with
        # frequency (the inductor's matrix entry is jwL): measured at 0.003 dB
        # below 10 MHz, 0.03 dB at 10-30, 0.12 dB at 30-100, 0.75 dB at
        # 100-300 and whole dB above 500 MHz -- the noise region the study
        # README tells readers not to trust.
        for k in range(len(base)):
            self.assertEqual(base[k][0], fine[10 * k][0])
        diff = {k: abs(base[k][1] - fine[10 * k][1]) for k in range(len(base))}
        self.assertLess(max(d for k, d in diff.items() if base[k][0] <= 1e7), 0.01)
        self.assertLess(max(d for k, d in diff.items() if 1e7 < base[k][0] <= 3e7), 0.05)
        self.assertLess(max(d for k, d in diff.items() if 3e7 < base[k][0] <= 1e8), 0.2)
        self.assertLess(max(d for k, d in diff.items() if 1e8 < base[k][0] <= 3e8), 1.0)
        self.assertGreater(max(d for k, d in diff.items() if base[k][0] > 6e8), 1.0)
        mags = [r[1] for r in fine]
        notch = mags.index(min(mags))
        self.assertTrue(15.5e6 <= fine[notch][0] <= 15.8e6, fine[notch][0])
        self.assertLess(mags[notch], -50.0)
        k = min(range(len(base)), key=lambda i: base[i][1])
        self.assertTrue(1.4e7 <= base[k][0] <= 1.7e7)
        lo, hi = sorted((mags[10 * k - 1], mags[10 * k + 1]))
        self.assertTrue(lo - 1.0 <= base[k][1] <= hi + 1.0, (lo, base[k][1], hi))
        self.assertGreater(sq.ripple_db(base), sq.RIPPLE_MAX_DB)

    def test_classify_labels(self):
        self.assertEqual(svi.classify(True, False), "gate-ok")
        self.assertEqual(svi.classify(True, None), "gate-ok")
        self.assertEqual(svi.classify(False, None), "rejected-untested")
        self.assertEqual(svi.classify(False, True), "rejected-invariant")


class VariantWriter(unittest.TestCase):
    def setUp(self):
        self.deck = STUDY / "decks" / "xmn435_wcs_125c_2.97v.spice"
        self.base_lines = self.deck.read_text(encoding="utf-8").splitlines()

    def diff(self, variant: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            out = svi.write_variant(self.deck, variant, Path(tmp))
            lines = out.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), len(self.base_lines) - (1 if variant == "nol" else 0)
                             + (5 if variant.startswith("twin") else 0))
            return [l for l in lines if l not in self.base_lines]

    def test_klu_only_adds_the_solver_option(self):
        added = self.diff("klu")
        self.assertEqual(len(added), 2)
        self.assertTrue(all(l.startswith((".options", "wrdata ")) for l in added))
        self.assertTrue(any(l.endswith(" klu") for l in added))

    def test_nol_drops_the_inductor_and_bridges_with_vtest(self):
        added = self.diff("nol")
        self.assertIn("Vtest fb_src fb_load dc 0 ac 1 0", added)
        with tempfile.TemporaryDirectory() as tmp:
            out = svi.write_variant(self.deck, "nol", Path(tmp))
            text = out.read_text(encoding="utf-8")
            self.assertNotIn("Lbreak", text)
            self.assertNotIn("brk", text)
            self.assertEqual(text.count("Vtest fb_src fb_load dc 0 ac 1 0"), 1)
            with self.assertRaises(svi.DeckError):
                svi.write_variant(out, "nol", Path(tmp))

    def test_twins_add_four_sensing_sources(self):
        for variant, klu in (("twin", False), ("twin_klu", True)):
            added = self.diff(variant)
            self.assertEqual([l for l in added if l.startswith("Btwin")], list(svi.TWIN_LINES[1:]))
            self.assertEqual(any(l.endswith(" klu") for l in added), klu)
            self.assertEqual(len([l for l in added if l.startswith("wrdata ")]), 1)

    def test_wrdata_is_redirected_into_the_work_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            for variant in (*GATING, "twin"):
                text = svi.write_variant(self.deck, variant, Path(tmp)).read_text(encoding="utf-8")
                self.assertEqual(text.count(f"wrdata {tmp}/{variant}.ac.txt loopgain_db loopgain_ph"), 1)

    def test_fixture_mismatch_is_reported_not_guessed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.spice"
            p.write_text("Vvdd vdd 0 DC 2.97\n.end\n", encoding="utf-8")
            with self.assertRaises(svi.DeckError):
                svi.write_variant(p, "klu", Path(tmp))
            p.write_text(self.deck.read_text(encoding="utf-8").replace("Vtest brk fb_load dc 0 ac 1 0\n", ""),
                         encoding="utf-8")
            with self.assertRaises(svi.DeckError):
                svi.write_variant(p, "nol", Path(tmp))


class RenderedDeckMatchesDesign(unittest.TestCase):
    def test_committed_deck_carries_the_committed_amplifier(self):
        text = (STUDY / "decks" / "xmn435_wcs_125c_2.97v.spice").read_text(encoding="utf-8")
        have = check_amp_cards.cards(text, {})
        want = {c.split(" ", 1)[0]: c.split(" ", 1)[1] for c in AMP_CARDS_1A13E216}
        self.assertEqual({k: have[k] for k in want}, want)
        self.assertEqual(len(want), 9)

    def test_a_resized_card_is_caught(self):
        text = (STUDY / "decks" / "xmn435_wcs_125c_2.97v.spice").read_text(encoding="utf-8")
        have = check_amp_cards.cards(text.replace("XMN3 fb_src d1 vss vss sg13_hv_nmos w=40u",
                                                  "XMN3 fb_src d1 vss vss sg13_hv_nmos w=10u"), {})
        self.assertIn("w=10u", have["XMN3"])
        self.assertNotEqual(have["XMN3"], [c for c in AMP_CARDS_1A13E216 if c.startswith("XMN3 ")][0])

    def test_old_mirror_deck_is_the_pre_resize_amplifier(self):
        text = (STUDY / "decks" / "asbuilt_wcs_125c_2.97v.spice").read_text(encoding="utf-8")
        have = check_amp_cards.cards(text, {})
        for name in ("XMN1", "XMN2", "XMN3", "XMN4"):
            self.assertTrue(have[name].endswith("sg13_hv_nmos w=10u l=1u ng=1 m=1"), have[name])


if __name__ == "__main__":
    unittest.main(verbosity=2)
