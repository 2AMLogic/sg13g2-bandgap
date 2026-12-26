#!/usr/bin/env python3
"""Solve-invariance test for the loop-gain bench (issue #970).

A companion to the #289 ripple gate (`solve_quality.py`), NOT a replacement:
`RIPPLE_MAX_DB`, the pass bar and `run_pvt_sweep.sh` are untouched. This tool
answers the question the ripple gate cannot -- when a sweep is rejected for
ripple, is the response a numerically corrupted solve (issue #271: a
property of the matrix's factorisation) or a real, narrow feature of the
circuit (a property of the circuit)?

THE TEST. The same deck is re-solved four ways that cannot change the
circuit's true small-signal response:

  klu      the KLU direct solver instead of SPARSE 1.3        (gating)
  nol      the 1e9 H `Lbreak` removed, `Vtest` alone bridging fb_src/fb_load
           -- T = v(fb_src)/v(fb_load) is the same ratio: Vtest is still
           the only connection between the two nodes, and it is a DC short
                                                                 (gating)
  twin_klu four sensing-only B-sources (`V=v(node)`) added -- the #271
           "probe" perturbation, electrically inert, a different matrix --
           under KLU                                    (gating)
  twin     the same B-sources under the base's own SPARSE + Lbreak solve
                                                           (diagnostic)

The gating variants are the numerically remedied solves: another
factorisation, or no 1e18-magnitude matrix entry, or a different matrix
under a remedied solver. The plain `twin` is NOT gated because that solve
can itself be the corrupted one (measured: the old-mirror attribution deck
reads 94.77 deg, its `klu`/`nol` 94.905 and its SPARSE twin 29.34) -- its
disagreement is reported, and flags #271's matrix-dependence in whichever
direction it shows up.

A corrupted solve moves under the gating changes (#271's anchor: 36.30 deg
under SPARSE+Lbreak, 95.49 under KLU and with no inductor, -42.59 with the
SPARSE twin). A physical response does not (the 40u/4u-mirror anchor of
issue #970: 11.2056 base, 11.2123 / 11.2123 / 11.2028 deg).

WHAT IS COMPARED, per variant against the base:
  * the printed op `v(fb_load)` (OP_TOL_V) and the 1 Hz gain (DCGAIN_TOL_DB);
  * max |dmag| and max |dphase| (phase folded to +-180) over
    INVARIANCE_BAND_HZ = 1 Hz .. 200 MHz: the ripple gate's band extended
    down to DC so the published DC gain and the crossover region are
    covered. Above 200 MHz the SPARSE + 1e9 H deck is numerically
    unreliable in BOTH classes (see the study README), so differences there
    are reported (`hf_max_dmag_db`) and not gated;
  * the published margin, read with the bench's own `find_crossover.awk`
    from both sweeps: same status, |dPM| <= PM_TOL_DEG, |dfc|/fc <=
    FC_TOL_REL.

THRESHOLDS sit in the gap between the two committed classes, the way #289
calibrated its own (test_solve_quality_invariance.py asserts the gap):
band max |dmag| 0.36 dB (physical) against >= 6.8 dB (corrupted); band max
|dphase| 2.5 deg against >= 93 deg; |dPM| 0.01 deg against >= 59 deg.

CLI:
    solve_quality_invariance.py check <deck.spice> [--work DIR] [--models DIR]
                                          [--ngspice BIN] [--label NAME]
                                          [--tsv-append FILE]
With `--tsv-append` one row per run (the base, then each variant) is
appended to FILE in TSV_COLUMNS order, header first when the file is new.

`<deck.spice>` is a standalone loop-gain deck (run_probe.sh --loop-gain
shape): exactly one `Lbreak fb_src brk <L>`, one `Vtest brk fb_load dc 0 ac
1 0`, one `ac dec ...`, one `wrdata <path> ...`, and `print v(fb_load)` in
its .control block. Prints one `base` line, one `variant` line each, the
tolerances and a final `CLASS` line; exit 0 when invariant, 1 when not, 2 on
a deck it cannot re-topologise or a failed run.

    solve_quality_invariance.py compare <base.ac.txt> <other.ac.txt> [--json]
the comparison alone over two existing sweeps (used by the replay tests).
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import solve_quality  # noqa: E402
from solve_quality import read_ac_txt  # noqa: E402

# name -> (inert twin B-sources, KLU solver, Lbreak dropped); gating variants
# are numerically remedied solves (another factorisation, or no 1e9 H entry),
# the plain twin is #271's perturbation under the base's own SPARSE + Lbreak
# solve and is reported only: THAT solve can itself be the corrupted one.
TSV_COLUMNS = (
    "label", "variant", "gating", "quality", "ripple_db", "reject_reason",
    "status", "crossover_hz", "pm_deg", "dc_gain_db", "n_crossings",
    "notch_db", "notch_hz", "op_delta_v", "dc_gain_delta_db",
    "band_max_dmag_db", "band_max_dphase_deg", "hf_max_dmag_db",
    "pm_delta_deg", "fc_delta_rel", "agree",
)

VARIANTS = {
    "klu": (False, True, False),
    "nol": (False, False, True),
    "twin_klu": (True, True, False),
}
DIAGNOSTIC_VARIANTS = {"twin": (True, False, False)}
INVARIANCE_BAND_HZ = (1.0, 2e8)
HF_BAND_HZ = 2e8
MAG_TOL_DB = 1.0
PHASE_TOL_DEG = 10.0
PM_TOL_DEG = 2.0
FC_TOL_REL = 0.05
OP_TOL_V = 1e-5
DCGAIN_TOL_DB = 0.01

LBREAK_RE = re.compile(r"^Lbreak fb_src brk (\S+)$")
VTEST_RE = re.compile(r"^Vtest brk fb_load dc 0 ac 1 0$")
AC_RE = re.compile(r"^\s*ac dec \d+ \S+ \S+\s*$")
WRDATA_RE = re.compile(r"^(\s*wrdata )(\S+)( loopgain_db loopgain_ph)\s*$")
OP_RE = re.compile(r"^(\s*)print v\(fb_load\)\s*$")
OPTIONS_RE = re.compile(r"^\.options .*$")
OP_PRINT_RE = re.compile(r"^v\(fb_load\) = (\S+)$", re.M)

TWIN_LINES = (
    "* invariance twin (issue #970): sensing only, infinite input impedance",
    "Btwin1 btwin1 0 V=v(fb_load)",
    "Btwin2 btwin2 0 V=v(fb_src)",
    "Btwin3 btwin3 0 V=v(sns1)",
    "Btwin4 btwin4 0 V=v(vref)",
)


class DeckError(Exception):
    """The deck is not this bench's loop-gain fixture."""


def _single(lines: list[str], pattern: re.Pattern[str], what: str) -> int:
    hits = [i for i, line in enumerate(lines) if pattern.match(line)]
    if len(hits) != 1:
        raise DeckError(f"need exactly one {what} line, found {len(hits)}")
    return hits[0]


def write_variant(base: Path, variant: str, work: Path) -> Path:
    """Emit `base` re-topologised as `variant` into `work`, wrdata redirected."""
    lines = base.read_text(encoding="utf-8").splitlines()
    i_lb = _single(lines, LBREAK_RE, "`Lbreak fb_src brk <L>`")
    i_vt = _single(lines, VTEST_RE, "`Vtest brk fb_load dc 0 ac 1 0`")
    _single(lines, AC_RE, "`ac dec ...`")
    i_wr = _single(lines, WRDATA_RE, "`wrdata <path> loopgain_db loopgain_ph`")
    _single(lines, OP_RE, "`print v(fb_load)`")
    i_opts = [i for i, line in enumerate(lines) if OPTIONS_RE.match(line)]
    if not i_opts:
        raise DeckError("need at least one `.options` line")
    ac_out = work / f"{variant}.ac.txt"
    lines[i_wr] = WRDATA_RE.sub(lambda m: f"{m.group(1)}{ac_out}{m.group(3)}", lines[i_wr])
    spec = {**VARIANTS, **DIAGNOSTIC_VARIANTS}.get(variant)
    if spec is None:
        raise DeckError(f"unknown variant {variant!r}")
    twin, klu, drop_l = spec
    if drop_l:
        lines[i_vt] = "Vtest fb_src fb_load dc 0 ac 1 0"
        del lines[i_lb]
    if twin:
        lines[i_vt + 1:i_vt + 1] = list(TWIN_LINES)
    if klu:
        lines[i_opts[0]] = lines[i_opts[0]].rstrip() + " klu"
    out = work / f"{variant}.spice"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def fold_phase(delta_deg: float) -> float:
    """Phase difference folded to (-180, 180]."""
    return (delta_deg + 180.0) % 360.0 - 180.0


def compare_sweeps(base_txt: Path, other_txt: Path) -> dict:
    """Compare two sweeps on the same `ac dec` grid (raises ValueError if not)."""
    a = read_ac_txt(base_txt)
    b = read_ac_txt(other_txt)
    if not a or not b:
        raise ValueError("empty sweep")
    if len(a) != len(b):
        raise ValueError(f"sweep lengths differ: {len(a)} vs {len(b)}")
    for fa, fb in zip(a, b):
        if abs(fa[0] - fb[0]) > 1e-9 * abs(fa[0]):
            raise ValueError(f"sweep grids differ at {fa[0]:.6e} vs {fb[0]:.6e}")
    lo, hi = INVARIANCE_BAND_HZ
    band = [(x, y) for x, y in zip(a, b) if lo <= x[0] <= hi]
    hf = [(x, y) for x, y in zip(a, b) if x[0] > HF_BAND_HZ]
    res = {
        "band_max_dmag_db": max(abs(x[1] - y[1]) for x, y in band),
        "band_max_dphase_deg": max(abs(fold_phase(x[2] - y[2])) for x, y in band),
        "hf_max_dmag_db": max([abs(x[1] - y[1]) for x, y in hf] or [0.0]),
        "dc_gain_delta_db": abs(a[0][1] - b[0][1]),
        "n_points": len(a),
    }
    return res


def crossover(ac_txt: Path) -> dict:
    """The bench's own find_crossover.awk, as a dict (status may be NONE)."""
    out = subprocess.run(["awk", "-f", str(HERE / "find_crossover.awk"), str(ac_txt)],
                         check=True, capture_output=True, text=True).stdout.split()
    if len(out) != 7:
        raise ValueError(f"find_crossover.awk printed {len(out)} fields for {ac_txt}")
    return {"status": out[0], "crossover_hz": float(out[1]), "pm_deg": float(out[2]),
            "dc_gain_db": float(out[3]), "n_crossings": int(out[4]),
            "notch_db": float(out[5]), "notch_hz": float(out[6])}


def margin_agrees(base: dict, other: dict) -> tuple[bool, float | None, float | None]:
    """(agrees, |dPM| or None, |dfc|/fc or None) on the published margin."""
    if base["status"] != other["status"]:
        return False, None, None
    if base["status"] != "FOUND":
        return True, None, None
    d_pm = abs(base["pm_deg"] - other["pm_deg"])
    d_fc = abs(base["crossover_hz"] - other["crossover_hz"]) / base["crossover_hz"]
    return d_pm <= PM_TOL_DEG and d_fc <= FC_TOL_REL, d_pm, d_fc


def classify(quality_ok: bool, invariant: bool | None) -> str:
    """Diagnostic class of a sweep under the gate + the invariance test.

    `invariant=None` means the test did not complete. `rejected-invariant`
    is what DR-0018 PROPOSES to publish as a resolved feature; until that
    record is ratified the #289 verdict (inconclusive, no margin) stands.
    """
    if quality_ok:
        return "gate-ok"
    if invariant is None:
        return "rejected-untested"
    return "rejected-invariant" if invariant else "rejected-corrupted"


def stage_models(models: Path | None, work: Path) -> None:
    """Symlink the PDK's sibling `sg13g2_*_mod.lib` files into `work`.

    The corner libs .include those wrappers by bare filename and ngspice
    resolves them relative to its CWD (same staging run_probe.sh does).
    """
    if models is None:
        return
    for lib in sorted(models.glob("*.lib")):
        link = work / lib.name
        if not link.exists():
            link.symlink_to(lib)


def default_models() -> Path | None:
    for env in ("SG13G2_NGSPICE_MODELS",):
        if os.environ.get(env):
            return Path(os.environ[env])
    root = os.environ.get("PDK_ROOT")
    pdk = os.environ.get("PDK", "ihp-sg13g2")
    if root:
        cand = Path(root) / pdk / "libs.tech/ngspice/models"
        if cand.is_dir():
            return cand
    return None


def run_deck(ngspice: str, deck: Path, work: Path, tag: str) -> tuple[Path, Path, float]:
    """Run one standalone deck from `work`; return (ac.txt, log, v(fb_load))."""
    log = work / f"{tag}.log"
    with log.open("w") as fh:
        rc = subprocess.run([ngspice, "-b", str(deck)], cwd=work, stdout=fh,
                            stderr=subprocess.STDOUT).returncode
    text = log.read_text(encoding="utf-8", errors="replace")
    if rc != 0:
        raise RuntimeError(f"ngspice exit {rc} on {deck.name} (see {log})")
    m = OP_PRINT_RE.search(text)
    if not m:
        raise RuntimeError(f"no `v(fb_load)` print in {log}")
    return work / f"{tag}.ac.txt", log, float(m.group(1))


def check(deck: Path, work: Path, models: Path | None, ngspice: str) -> tuple[bool, dict]:
    """Run base + variants; returns (invariant, summary dict)."""
    stage_models(models, work)
    base_txt = work / "base.ac.txt"
    lines = deck.read_text(encoding="utf-8").splitlines()
    i_wr = _single(lines, WRDATA_RE, "`wrdata <path> loopgain_db loopgain_ph`")
    lines[i_wr] = WRDATA_RE.sub(lambda m: f"{m.group(1)}{base_txt}{m.group(3)}", lines[i_wr])
    base_deck = work / "base.spice"
    base_deck.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ac, log, op_v = run_deck(ngspice, base_deck, work, "base")
    if ac.resolve() != base_txt.resolve():
        shutil.copyfile(ac, base_txt)
    quality_ok, ripple, reason = solve_quality.assess(read_ac_txt(base_txt))
    base_x = crossover(base_txt)
    summary = {"quality_ok": quality_ok, "ripple_db": ripple, "reason": reason,
               "op_v": op_v, "crossover": base_x, "variants": {}}
    print(f"base quality={'OK' if quality_ok else 'REJECT'} "
          f"ripple_db={'-' if ripple is None else f'{ripple:.4f}'} reason={reason} "
          f"status={base_x['status']} crossover_hz={base_x['crossover_hz']:.6e} "
          f"pm_deg={base_x['pm_deg']:.4f} dc_gain_db={base_x['dc_gain_db']:.4f} "
          f"n_cross={base_x['n_crossings']} notch_db={base_x['notch_db']:.4f} "
          f"notch_hz={base_x['notch_hz']:.6e}")
    invariant = True
    for variant in (*VARIANTS, *DIAGNOSTIC_VARIANTS):
        vdeck = write_variant(deck, variant, work)
        vac, vlog, vop = run_deck(ngspice, vdeck, work, variant)
        cmp = compare_sweeps(base_txt, vac)
        vx = crossover(vac)
        agrees, d_pm, d_fc = margin_agrees(base_x, vx)
        op_delta = abs(vop - op_v)
        row = dict(cmp)
        row.update({"op_delta_v": op_delta, "pm_deg": vx["pm_deg"],
                    "crossover_hz": vx["crossover_hz"], "n_crossings": vx["n_crossings"],
                    "notch_db": vx["notch_db"], "notch_hz": vx["notch_hz"],
                    "pm_delta_deg": d_pm, "fc_delta_rel": d_fc})
        row["agree"] = (op_delta <= OP_TOL_V and cmp["dc_gain_delta_db"] <= DCGAIN_TOL_DB
                        and cmp["band_max_dmag_db"] <= MAG_TOL_DB
                        and cmp["band_max_dphase_deg"] <= PHASE_TOL_DEG and agrees)
        row["gating"] = variant in VARIANTS
        invariant = invariant and (row["agree"] or not row["gating"])
        summary["variants"][variant] = row
        solver = re.search(r"Using (.+?) as Direct Linear Solver", vlog.read_text(errors="replace"))
        print(f"variant={variant} solver={solver.group(1) if solver else '?'} "
              f"op_delta_v={op_delta:.1e} dc_gain_delta_db={cmp['dc_gain_delta_db']:.5f} "
              f"band_max_dmag_db={cmp['band_max_dmag_db']:.4f} "
              f"band_max_dphase_deg={cmp['band_max_dphase_deg']:.2f} "
              f"hf_max_dmag_db={cmp['hf_max_dmag_db']:.2f} "
              f"pm_deg={vx['pm_deg']:.4f} pm_delta_deg={'-' if d_pm is None else f'{d_pm:.4f}'} "
              f"fc_delta_rel={'-' if d_fc is None else f'{d_fc:.2e}'} "
              f"agree={'yes' if row['agree'] else 'no'}")
    return invariant, summary


def append_tsv(path: Path, label: str, summary: dict) -> None:
    """Append the base row and one row per variant to `path` (TSV_COLUMNS)."""
    x = summary["crossover"]
    quality = "ok" if summary["quality_ok"] else "inconclusive"
    rows = [[label, "", "yes", quality, summary["ripple_db"], summary["reason"],
             x["status"], x["crossover_hz"], x["pm_deg"], x["dc_gain_db"],
             x["n_crossings"], x["notch_db"], x["notch_hz"],
             0, 0, 0, 0, 0, 0, 0, "yes"]]
    for name, row in summary["variants"].items():
        rows.append([label, name, "yes" if row["gating"] else "no", quality,
                     summary["ripple_db"], summary["reason"], x["status"],
                     row["crossover_hz"], row["pm_deg"], x["dc_gain_db"],
                     row["n_crossings"], row["notch_db"], row["notch_hz"],
                     row["op_delta_v"], row["dc_gain_delta_db"],
                     row["band_max_dmag_db"], row["band_max_dphase_deg"],
                     row["hf_max_dmag_db"], row["pm_delta_deg"], row["fc_delta_rel"],
                     "yes" if row["agree"] else "no"])
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8") as fh:
        if new:
            fh.write("\t".join(TSV_COLUMNS) + "\n")
        for r in rows:
            assert len(r) == len(TSV_COLUMNS), (len(r), r)
            fh.write("\t".join("" if c is None else
                               (f"{c:.6g}" if isinstance(c, float) else str(c))
                               for c in r) + "\n")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="run base + variants on a standalone deck")
    c.add_argument("deck", type=Path)
    c.add_argument("--work", type=Path, default=None)
    c.add_argument("--models", type=Path, default=None)
    c.add_argument("--ngspice", default="ngspice")
    c.add_argument("--label", default="", help="row label for --tsv-append")
    c.add_argument("--tsv-append", type=Path, default=None)
    p = sub.add_parser("compare", help="compare two existing sweeps")
    p.add_argument("base_txt", type=Path)
    p.add_argument("other_txt", type=Path)
    p.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "compare":
        try:
            res = compare_sweeps(args.base_txt, args.other_txt)
        except ValueError as exc:
            print(f"compare error: {exc}", file=sys.stderr)
            return 2
        if args.json:
            import json
            print(json.dumps(res, indent=1))
        else:
            print(" ".join(f"{k}={v:.4f}" if isinstance(v, float) else f"{k}={v}"
                           for k, v in res.items()))
        return 0
    work = args.work or Path(tempfile.mkdtemp(prefix="lg-invariance-"))
    work.mkdir(parents=True, exist_ok=True)
    models = args.models or default_models()
    try:
        invariant, summary = check(args.deck, work, models, args.ngspice)
    except (DeckError, RuntimeError, ValueError) as exc:
        print(f"solve_quality_invariance: {exc}", file=sys.stderr)
        return 2
    if args.tsv_append is not None:
        append_tsv(args.tsv_append, args.label, summary)
    quality_ok = summary["quality_ok"]
    print(f"tolerances: band {INVARIANCE_BAND_HZ[0]:g}-{INVARIANCE_BAND_HZ[1]:.0e} Hz, "
          f"mag {MAG_TOL_DB} dB, phase {PHASE_TOL_DEG} deg, pm {PM_TOL_DEG} deg, "
          f"fc {FC_TOL_REL:.0%}, op {OP_TOL_V:g} V, dc gain {DCGAIN_TOL_DB} dB")
    print(f"INVARIANCE {'OK' if invariant else 'FAIL'}")
    print(f"CLASS {classify(quality_ok, invariant)}")
    return 0 if invariant else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
