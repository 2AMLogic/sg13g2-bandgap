#!/usr/bin/env python3
"""The nodeset-seed contract shared by the seeded `klt sim` harnesses (issue #486).

`SEED_FIELDS` and `load_seeds` are one half of a two-sided substitution
contract. This side maps a committed seed CSV's record columns onto the
@@FB_SEED@@/@@SNS1_SEED@@/@@SNS2_SEED@@/@@VREF_SEED@@ deck tokens; the other
side is the deck templates themselves -- the committed `sim/*/testbench/*.tmpl`
files carrying those placeholders. A token added or renamed here must be
matched in every template that names it, so the per-bench harness modules
(trim_mc_klt, trim_coverage_klt, gen_pex_batch_requests, vref_mc_klt) import
both symbols from here instead of re-declaring them: silent drift would leave
an unsubstituted seed literal in a bench's deck -- a convergence aid quietly
dropped from a corner.

`seed_row` and `fill_deck` are the shared rendering half for trim_mc_klt,
vref_mc_klt and trim_coverage_klt, whose lookups are one idiom: an exact
(corner, temp, vdd) tuple match, None -> SystemExit. The supply rides in
pre-formatted (the MC harnesses' `VDD` string constant; trim_coverage_klt's
f"{vdd:.2f}" at its call site). gen_pex_batch_requests deliberately keeps its
own `seed_row` variant: it bakes the 125 C row with a 27 C fallback -- see its
recorded fs/125 singular-matrix rationale. cmos5l_klt, gen_pex_batch_requests
and trim_coverage_klt use `fill_deck` for both body and request templates.
pex_runner.sh uses it for local sanity bodies and requests. These request
renderers check for unresolved placeholders again after applying their
request overrides.

`seeded_body` is the one body mapping behind `body_text` in offset_klt and
trim_coverage_klt (issue #1007: two copies of the same substitutions could
drift, and the same corner would start from different voltages): an exact
two-decimal (label, temp, vdd) seed row, the OSDI root, the XMSENSE width and
the supply as written to the deck. Its arguments are the benches' eight, so
the alias keeps their call sites unchanged.
"""
from __future__ import annotations

import csv
import re
from collections.abc import Iterable
from pathlib import Path

SEED_FIELDS = (("@@FB_SEED@@", "fb_final_v"), ("@@SNS1_SEED@@", "sns1_final_v"),
               ("@@SNS2_SEED@@", "sns2_final_v"), ("@@VREF_SEED@@", "vref_final_v"))


def load_seeds(seed_csv: str) -> dict:
    with open(seed_csv, newline="") as fh:
        return parse_seeds(fh)


def parse_seeds(lines: Iterable[str]) -> dict:
    seeds: dict = {}
    for row in csv.DictReader(lines):
        if row["status"] == "PASS":
            seeds[(row["corner_label"], row["temp_c"], row["vdd_v"])] = row
    return seeds


def seed_row(seeds: dict, label: str, temp: int, vdd: str, seed_csv: str) -> dict:
    row = seeds.get((label, str(temp), vdd))
    if row is None:
        raise SystemExit(f"no PASS seed row for {label}/{temp}C/{vdd}V in {seed_csv}")
    return row


def newest_seed_csv(sim_dir: str | Path) -> Path:
    """The newest committed startup-seed record under sim_dir
    (`closed-loop-startup/records/*.csv`), skipping the TC companions a
    previous enrichment derived from it (`*-tc.csv`, `*-vs-schematic*` -- the
    same discovery set sim/harness/pex_ac_runner.sh uses). Record ids lead
    with a UTC timestamp, so the lexicographic tail IS the newest record
    (issues #486/#707: the deck generators' private glob copies retired)."""
    records = Path(sim_dir) / "closed-loop-startup" / "records"
    cands = sorted(p for p in records.glob("*.csv")
                   if "-tc.csv" not in p.name and "-vs-schematic" not in p.name)
    if not cands:
        raise SystemExit(f"seed_deck.py: no seed record in {records}")
    return cands[-1]


def read_msense_width(netlist_path: str | Path) -> str:
    """XMSENSE's w= (with its unit suffix) from the live startup netlist --
    the Python twin of sim/lib/msense_width.sh's `w=[0-9.]+u` parse (issues
    #105/#473/#707): same `^XMSENSE` anchor, same required u suffix, first
    w= on the line (the shell's `grep -oE | head -1`)."""
    text = Path(netlist_path).read_text(encoding="utf-8")
    m = re.search(r"^XMSENSE\s.*?\bw=([0-9.]+u)\b", text, re.M)
    if m is None:
        raise SystemExit(f"seed_deck.py: cannot parse XMSENSE w= from {netlist_path}")
    return m.group(1)


def fill_deck(text: str, mapping: dict[str, str], kind: str = "deck") -> str:
    for token, value in mapping.items():
        text = text.replace(token, value)
    # Regex, not text.split(): placeholders embedded inside a word or quote
    # (v(fb)=@@FB_SEED@@, temp=@@TEMP_C@@C, "@@PDK_ROOT@@/...") are just as
    # unfilled as standalone ones (issue #652).
    left = sorted(set(re.findall(r"@@[A-Z0-9_]+@@", text)))
    if left:
        raise SystemExit(f"{kind} template has unfilled placeholders: {left}")
    return text


def seeded_body(template: str, osdi: str, label: str, vdd: float, temp: int,
                msense_w: str, seeds: dict, seed_csv: str) -> str:
    """The seeded body for one (label, vdd, temp) point of offset_klt and
    trim_coverage_klt. The CSV lookup is the two-decimal `f"{vdd:.2f}"` the
    seed records key on (3.30); the deck's @@VDD@@ is the bare `f"{vdd}"`
    (3.3) -- two spellings on purpose (issue #1007)."""
    row = seed_row(seeds, label, temp, f"{vdd:.2f}", seed_csv)
    mapping = {"@@OSDI_DIR@@": osdi, "@@VDD@@": f"{vdd}", "@@MSENSE_W@@": msense_w}
    mapping.update({token: row[field] for token, field in SEED_FIELDS})
    return fill_deck(template, mapping, "body")
