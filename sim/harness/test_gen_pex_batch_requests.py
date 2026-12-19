#!/usr/bin/env python3
"""Self-test of sim/harness/gen_pex_batch_requests.py (issue #432). Stdlib only: no
simulator, no PDK -- the generated per-variant body/request are read back from a
temp dir. klt 0.8.x refuses an absolute runner-root `.lib` target in a body, so the
`.lib` cards must sit under the submitting host's PDK root while the OSDI path (in
`.control`, which klt does not rewrite) keeps the runner root.

Issue #818: the generator renders through seed_deck.fill_deck, so an unknown
placeholder in a body or request template is refused by name instead of riding
into every shard. Both modes' outputs are pinned byte-for-byte against what the
private substitution it replaced emitted for the same inputs."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_pex_batch_requests as gen
import klt_corner_bundle as bundle

RUNNER_ROOT = "/opt/pdk"
LIB_ROOT = "/home/u/pdk"
PDK = "ihp-sg13g2"
OSDI = f"{RUNNER_ROOT}/{PDK}/libs.tech/ngspice/osdi"
MODELS = f"{LIB_ROOT}/{PDK}/libs.tech/ngspice/models"
REQUEST = {"netlist": "@@BODY@@", "models": {"lib": "@@CORNER_BUNDLE@@"}, "corners": {}}
HEAD = ".control\npre_osdi @@OSDI_DIR@@/psp103.osdi\n.endc\n.include @@PEX_BODY@@\n"
# One request per process corner: the body carries its own fixed supply.
BODY_FIXED = HEAD + "Vdd vdd 0 3.30\n"
# One request per (process x supply): the supply rides in a per-variant body, ...
BODY_SUPPLY = HEAD + "Vdd vdd 0 @@VDD@@\n"
# ... as do the seed rows (--seed-csv).
BODY_SEEDED = BODY_SUPPLY + (
    "v(fb)=@@FB_SEED@@ v(sns1)=@@SNS1_SEED@@ v(sns2)=@@SNS2_SEED@@ v(vref)=@@VREF_SEED@@\n"
)
SUPPLIES = (2.97, 3.3)
# The (corner, supply) pairs a 125 C seed row exists for; every pair has a 27 C row.
HAS_125 = {("typ", 2.97), ("typ", 3.3), ("wcs", 3.3), ("fs", 2.97)}


def seed_csv_text() -> str:
    """One PASS row per (corner, supply, temperature). A value spells out its own
    row -- f"{temp}.{n:03d}", n counting (corner, supply, field) -- so the seed
    line of an emitted body says which temperature's row it baked."""
    lines = [("corner_label,hbt_section,mos_section,res_section,temp_c,vdd_v,status,"
              "fb_final_v,sns1_final_v,sns2_final_v,vref_final_v")]
    n = 0
    for label in bundle.CORNER_SECTIONS:
        for vdd in SUPPLIES:
            for temp in ("125", "27"):
                if temp == "125" and (label, vdd) not in HAS_125:
                    continue
                vals = [f"{temp}.{n + i:03d}" for i in range(4)]
                lines.append(f"{label},hbt_typ,mos_tt,res_typ,{temp},{vdd:.2f},PASS,{','.join(vals)}")
            n += 4
    return "\n".join(lines) + "\n"


def golden_body(rendered: str, where: str, mos: str, res: str) -> str:
    """A body as the private substitution emitted it: the filled template, then
    the per-process bridge comment and the two `.lib` cards."""
    return (
        rendered
        + "\n* Batch mode only (issue #278 per-process bridge): the two families the\n"
        "* request's single models.lib (klt 0.5.0 on the runner) cannot reach, as\n"
        '* selection-form `.lib` cards under the submitting host\'s PDK root (klt rewrites them). Same\n'
        "* CORNER_SECTIONS entry the request's models.lib selects the HBT family\n"
        f"* from. {where}\n"
        f'.lib "{MODELS}/cornerMOShv.lib" {mos}\n'
        f'.lib "{MODELS}/cornerRES.lib" {res}\n'
    )


def golden_request(body: Path, hbt: str) -> str:
    return json.dumps({
        "netlist": str(body),
        "models": {"pdk": PDK, "lib": "libs.tech/ngspice/models/cornerHBT.lib"},
        "corners": {"process": [hbt]},
        "backend": "batch",
        "batch": {"provision_script_path": "/p.sh"},
    }, indent=2) + "\n"


class GenPexBatchRequestsTests(unittest.TestCase):
    def run_gen(self, supplies=None, lib_root=LIB_ROOT, *, body=BODY_FIXED,
                request=REQUEST, seed_csv=None, provision="/p.sh",
                supply_word=None) -> Path:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        (tmp / "req.tmpl").write_text(json.dumps(request))
        (tmp / "body.tmpl").write_text(body)
        work = tmp / "work"
        work.mkdir()
        self.work = work
        argv = [
            "--request-template",
            str(tmp / "req.tmpl"),
            "--body-template",
            str(tmp / "body.tmpl"),
            "--lib-root",
            lib_root,
            "--provision-script",
            provision,
            "--pdk",
            PDK,
            "--work",
            str(work),
            "--osdi",
            OSDI,
        ]
        if supplies is not None:
            argv += ["--supplies", *map(str, supplies)]
        if seed_csv is not None:
            (tmp / "seeds.csv").write_text(seed_csv)
            argv += ["--seed-csv", str(tmp / "seeds.csv")]
        if supply_word is not None:
            argv += ["--supply-word", supply_word]
        old, sys.argv = sys.argv, ["gen_pex_batch_requests.py", *argv]
        try:
            gen.main()
        finally:
            sys.argv = old
        return work

    def test_lib_cards_use_lib_root_not_runner_root(self) -> None:
        work = self.run_gen()
        for label, (_, mos, res) in bundle.CORNER_SECTIONS.items():
            lines = (work / f"body-{label}.spice").read_text().splitlines()
            libs = [ln for ln in lines if ln.startswith(".lib ")]
            self.assertEqual(
                libs,
                [
                    f'.lib "{MODELS}/cornerMOShv.lib" {mos}',
                    f'.lib "{MODELS}/cornerRES.lib" {res}',
                ],
            )
            self.assertFalse([ln for ln in libs if RUNNER_ROOT in ln])

    def test_osdi_path_keeps_runner_root(self) -> None:
        text = (self.run_gen() / "body-typ.spice").read_text()
        self.assertIn(f"pre_osdi {OSDI}/psp103.osdi", text)

    def test_request_models_block_is_pdk_relative(self) -> None:
        work = self.run_gen()
        for label, (hbt, _, _) in bundle.CORNER_SECTIONS.items():
            req = json.loads((work / f"request-{label}.json").read_text())
            self.assertEqual(
                req["models"],
                {"pdk": PDK, "lib": "libs.tech/ngspice/models/cornerHBT.lib"},
            )
            self.assertEqual(req["corners"]["process"], [hbt])
            self.assertEqual(req["backend"], "batch")
            self.assertNotIn(RUNNER_ROOT, req["models"]["lib"])

    def test_per_supply_variants_all_avoid_runner_lib_target(self) -> None:
        work = self.run_gen(SUPPLIES, body=BODY_SUPPLY)
        bodies = sorted(work.glob("body-*.spice"))
        self.assertEqual(len(bodies), 2 * len(bundle.CORNER_SECTIONS))
        for body in bodies:
            libs = [
                ln for ln in body.read_text().splitlines() if ln.startswith(".lib ")
            ]
            self.assertEqual(len(libs), 2)
            for ln in libs:
                self.assertIn(f'"{LIB_ROOT}/', ln)
                self.assertNotIn(f'"{RUNNER_ROOT}/', ln)

    def test_per_process_output_matches_the_replaced_substitution(self) -> None:
        """Per-process mode against a fixed-supply body, byte-for-byte what the
        private substitution emitted for the same inputs."""
        rendered = f".control\npre_osdi {OSDI}/psp103.osdi\n.endc\n.include pex_body.inc\nVdd vdd 0 3.30\n"
        work = self.run_gen()
        self.assertEqual((work / "body-typ.spice").read_text(),
                         golden_body(rendered, "Corner: typ", "mos_tt", "res_typ"))
        self.assertEqual((work / "body-wcs.spice").read_text(),
                         golden_body(rendered, "Corner: wcs", "mos_ss", "res_wcs"))
        self.assertEqual((work / "request-typ.json").read_text(),
                         golden_request(work / "body-typ.spice", "hbt_typ"))
        self.assertEqual(len(list(work.glob("body-*.spice"))), len(bundle.CORNER_SECTIONS))
        self.assertEqual(len(list(work.glob("request-*.json"))), len(bundle.CORNER_SECTIONS))
        for f in work.iterdir():
            self.assertNotIn("@@", f.read_text(), f.name)

    def test_per_supply_output_matches_the_replaced_substitution(self) -> None:
        """Per-supply mode with seeds: the 125 C row is baked where one exists and
        the 27 C row is the fallback; the supply renders f"{vdd}" in the body and
        f"{vdd:.2f}" (3p30) in the shard id -- all as before the fill_deck switch."""
        work = self.run_gen(SUPPLIES, body=BODY_SEEDED, seed_csv=seed_csv_text())
        rendered = f".control\npre_osdi {OSDI}/psp103.osdi\n.endc\n.include pex_body.inc\nVdd vdd 0 3.3\n"
        self.assertEqual(
            (work / "body-typ-3p30.spice").read_text(),
            golden_body(rendered + "v(fb)=125.004 v(sns1)=125.005 v(sns2)=125.006 v(vref)=125.007\n",
                        "Corner: typ; supply: 3.3 V.", "mos_tt", "res_typ"))
        self.assertEqual(
            (work / "body-bcs-3p30.spice").read_text(),
            golden_body(rendered + "v(fb)=27.012 v(sns1)=27.013 v(sns2)=27.014 v(vref)=27.015\n",
                        "Corner: bcs; supply: 3.3 V.", "mos_ff", "res_bcs"))
        self.assertEqual((work / "request-typ-3p30.json").read_text(),
                         golden_request(work / "body-typ-3p30.spice", "hbt_typ"))
        self.assertEqual(len(list(work.glob("body-*.spice"))), 2 * len(bundle.CORNER_SECTIONS))
        self.assertEqual(len(list(work.glob("request-*.json"))), 2 * len(bundle.CORNER_SECTIONS))
        for label in bundle.CORNER_SECTIONS:
            for vdd in SUPPLIES:
                vid = "-" + f"{vdd:.2f}".replace(".", "p")
                text = (work / f"body-{label}{vid}.spice").read_text()
                temps = {ln.split("=", 1)[1].split(".", 1)[0]
                         for ln in text.splitlines() if ln.startswith("v(")}
                self.assertEqual(temps, {"125" if (label, vdd) in HAS_125 else "27"}, (label, vdd))
                self.assertIn(f"Vdd vdd 0 {vdd}\n", text)
                self.assertIn(f"* from. Corner: {label}; supply: {vdd} V.\n", text)
                self.assertNotIn("@@", text)
        for f in work.glob("request-*.json"):
            self.assertNotIn("@@", f.read_text(), f.name)
        # pex_vref_runner.sh / supply_bench_runner.sh name the supply differently.
        work = self.run_gen(SUPPLIES, body=BODY_SUPPLY, supply_word="ramp target")
        self.assertIn("* from. Corner: typ; ramp target: 2.97 V.\n",
                      (work / "body-typ-2p97.spice").read_text())

    def test_supply_spelling_does_not_change_the_shard_names(self) -> None:
        """3.3 and 3.30 are one supply: argparse's float and f"{vdd:.2f}" name
        the shard 3p30 either way, and both spellings write identical shard
        plans."""
        works = [self.run_gen(spelling, body=BODY_SUPPLY)
                 for spelling in (("3.3", "3.63"), ("3.30", "3.630"))]
        listings = [sorted(p.name for p in w.iterdir()) for w in works]
        self.assertEqual(listings[0], listings[1])
        self.assertEqual((works[0] / "manifest.tsv").read_text(),
                         (works[1] / "manifest.tsv").read_text())
        self.assertIn("request-typ-3p30.json", listings[0])
        self.assertIn("body-wcs-3p63.spice", listings[0])
        self.assertFalse([name for name in listings[0] if name.endswith(("-3p3.spice", "-3p6.spice"))])

    def test_shard_plan_records_process_supply_and_exact_stem(self) -> None:
        """Issue #924: the generator writes process, optional physical supply,
        and exact stem for every request it generates, including 3.005 whose
        Python two-decimal stem (3p00) disagreed with shell printf (3p01)."""
        per_process = self.run_gen()
        self.assertEqual(
            (per_process / "manifest.tsv").read_text().splitlines(),
            [f"{label}\t-\t{label}" for label in bundle.CORNER_SECTIONS],
        )

        per_supply = self.run_gen(SUPPLIES, body=BODY_SUPPLY)
        self.assertEqual(
            (per_supply / "manifest.tsv").read_text().splitlines(),
            [
                f"{label}\t{vdd}\t{label}-{f'{vdd:.2f}'.replace('.', 'p')}"
                for label in bundle.CORNER_SECTIONS
                for vdd in SUPPLIES
            ],
        )

        halfway = self.run_gen(("3.005",), body=BODY_SUPPLY)
        self.assertEqual(
            (halfway / "manifest.tsv").read_text().splitlines(),
            [f"{label}\t3.005\t{label}-3p00" for label in bundle.CORNER_SECTIONS],
        )
        self.assertTrue((halfway / "request-typ-3p00.json").is_file())
        self.assertIn("Vdd vdd 0 3.005\n", (halfway / "body-typ-3p00.spice").read_text())

    def test_reused_work_dir_replaces_and_clears_stale_shard_plan(self) -> None:
        """Re-running into a reused work dir replaces manifest.tsv with only
        the current invocation's rows; a failed run clears any prior plan."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        (tmp / "req.tmpl").write_text(json.dumps(REQUEST))
        (tmp / "body.tmpl").write_text(BODY_SUPPLY)
        work = tmp / "work"
        work.mkdir()

        def invoke(supplies, body_path=None):
            argv = [
                "--request-template", str(tmp / "req.tmpl"),
                "--body-template", str(body_path or (tmp / "body.tmpl")),
                "--lib-root", LIB_ROOT,
                "--provision-script", "/p.sh",
                "--pdk", PDK,
                "--work", str(work),
                "--osdi", OSDI,
                "--supplies", *map(str, supplies),
            ]
            old, sys.argv = sys.argv, ["gen_pex_batch_requests.py", *argv]
            try:
                gen.main()
            finally:
                sys.argv = old

        invoke(("2.97", "3.30", "3.63"))
        self.assertEqual(len((work / "manifest.tsv").read_text().splitlines()),
                         3 * len(bundle.CORNER_SECTIONS))
        invoke(("3.005",))
        self.assertEqual(
            (work / "manifest.tsv").read_text().splitlines(),
            [f"{label}\t3.005\t{label}-3p00" for label in bundle.CORNER_SECTIONS],
        )
        self.assertTrue((work / "request-typ-2p97.json").is_file())

        bad_body = tmp / "bad.tmpl"
        bad_body.write_text(BODY_SUPPLY + "@@UNKNOWN_TOKEN@@\n")
        with self.assertRaises(SystemExit):
            invoke(("3.30",), body_path=bad_body)
        self.assertFalse((work / "manifest.tsv").exists())

    def test_colliding_and_non_finite_supplies_are_refused(self) -> None:
        for name, supplies in (
            ("nan", ("nan",)),
            ("inf", ("inf",)),
            ("same-value-spellings", ("3.3", "3.30")),
            ("two-decimal-collision", ("3.001", "3.004")),
        ):
            with self.subTest(name):
                with self.assertRaises(SystemExit):
                    self.run_gen(supplies, body=BODY_SUPPLY)
                self.assertEqual(list(self.work.glob("request-*.json")), [])
                self.assertFalse((self.work / "manifest.tsv").exists())

    def test_unknown_body_token_is_refused(self) -> None:
        """A typo the private substitution left in every body (issue #818): the
        generator exits non-zero naming the token, so pex_runner.sh (set -e)
        never reaches a shard submission."""
        cases = {
            "typo-in-supply": ([SUPPLIES], {"body": BODY_SUPPLY.replace("@@VDD@@", "@@VDD_TYPO@@")},
                               ("@@VDD_TYPO@@",)),
            "unfixed-supply-per-process": ([None], {"body": BODY_SUPPLY}, ("@@VDD@@",)),
            "seeded-without-seed-csv": ([SUPPLIES], {"body": BODY_SEEDED},
                                        tuple(token for token, _ in gen.SEED_FIELDS)),
        }
        for name, (supplies, kwargs, named) in cases.items():
            with self.subTest(name):
                with self.assertRaises(SystemExit) as ctx:
                    self.run_gen(*supplies, **kwargs)
                self.assertIn("body template has unfilled placeholders", str(ctx.exception))
                for token in named:
                    self.assertIn(token, str(ctx.exception))
                self.assertEqual(list(self.work.glob("request-*.json")), [])

    def test_unknown_request_token_is_refused(self) -> None:
        request = {**REQUEST, "netlist": "@@BODY_TYPO@@"}
        with self.assertRaises(SystemExit) as ctx:
            self.run_gen(request=request)
        self.assertIn("request template has unfilled placeholders", str(ctx.exception))
        self.assertIn("@@BODY_TYPO@@", str(ctx.exception))
        self.assertEqual(list(self.work.glob("request-*.json")), [])

    def test_token_in_provision_path_is_refused_before_writing_requests(self) -> None:
        """The request guard re-runs on the emitted request (the cmos5l_klt
        shape), so a token riding in a generator argument is refused too."""
        with self.assertRaises(SystemExit) as ctx:
            self.run_gen(provision="/p/@@PROVISION2@@.sh")
        self.assertIn("request template has unfilled placeholders", str(ctx.exception))
        self.assertIn("@@PROVISION2@@", str(ctx.exception))
        self.assertEqual(list(self.work.glob("request-*.json")), [])


if __name__ == "__main__":
    unittest.main()
