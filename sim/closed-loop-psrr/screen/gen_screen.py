#!/usr/bin/env python3
"""Issue #971 (for #638): amplifier sizing screen on the 40u/4u mirror baseline.

Every number in screen/README.md comes from a deck-list `klt sim` request this
module writes, each run on the batch fleet (never a local `ngspice -b` loop):

  screen  stage 1: every candidate x 3 binding corners. The partial screen of
          feature/issue-638 c81f1450 re-run, plus the width points that map
          the null region around its two finalists.
  grid    the as-built control and each finalist x the full 45-point PVT grid.
  pert    each finalist at a named corner, its one changed size stepped
          (--step-pct of the nominal, over +-span-pct; 1 % steps over +-20 %).
  mc      each finalist at a named corner, --n seeded mismatch draws against
          SG13G2's `*_mismatch` sections (`.options rndseed=SEED+i` at netlist
          level, the sim/closed-loop-vref-mc method), a parity duplicate
          (draw 0 twice: must read the same) and a negative control (the
          first 10 seeds plus one unseeded deck against the plain sections,
          which carry no agauss(): all eleven must read the same).

A deck is the bench body
(inputs/, a copy pinned when the screen ran, as are the netlists) rendered as
run_klt_sim.sh renders it -- same @@ tokens, node seeds from
sim/closed-loop-startup's newest committed record with the 125 C row baked
exactly as sim/harness/gen_pex_batch_requests.py bakes it for the grid, the
XMSENSE width read from the pinned startup netlist -- with ONLY the named amp
cards rewritten, plus the wrap the corner path adds for this bench: the
request template's four `.meas` cards, the AC analysis, the three corner
`.lib` cards, the temperature and `.end`. `collect` grades each unit with
sim/harness/enrich_ac_report.py's own enrich(), so the dB conversions, the
op-match verdict and the closed-loop verdict are the record path's, not
re-derived here.

    source sim/env.sh
    W=$(mktemp -d)
    sim/closed-loop-psrr/screen/gen_screen.py prepare screen --work "$W"
    ( cd "$W" && klt sim --batch-set request-screen-*.json --max-in-flight 4 \\
        --wait-for-capacity 600 --format json -o artifacts ) 2> klt-stderr.log
    sim/closed-loop-psrr/screen/gen_screen.py collect screen --work "$W"

`collect` writes results/<stage>.tsv beside this file (one row per deck, the
fleet report's deck/stdout sha256 per unit included) and writes nothing when a
unit never came back or is not the deck prepared here (manifest, local bytes
and the report's deck hash must agree, as must a reported stdout hash and the
bytes graded). A deck whose engine run failed is an `error` row. `combine`
writes one request out of the grid's errored units and the pert and mc lists;
`collect --run combined` reads pert and mc from its report, and
`collect grid --retry --run combined` overlays the re-run units on the errored
rows of the existing results/grid.tsv, keeping every other row. A list the
fleet's whole-job ceiling cannot hold is run as several single-job requests
(`split` writes them), and `collect --run a,b,c` reads the stage from those
reports: each must be a run of its own request-<label>.json, and a unit several
returned is the one that passed, else the last run's; the placeholder a killed
job lists for a deck it has no result for does not count. A unit `klt sim --resume`
carried over from an earlier run is refused: its report does not say which job
or environment produced it.
`summary` prints the README's tables from those TSVs. `check-decks` re-runs
acceptance criterion 4 (each rendered deck's amplifier differs from the pinned
inputs/bandgap_amp.spice only in the named sizes) over a prepared work
dir, or over committed decks whose names are deck ids.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import fcntl
import hashlib
import io
import json
import math
import os
import re
import statistics
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PSRR = HERE.parent
SIM = PSRR.parent
sys.path.insert(0, str(SIM / "harness"))
from enrich_ac_report import enrich  # noqa: E402
from gen_pex_batch_requests import seed_row  # noqa: E402
from klt_corner_bundle import CORNER_LIBS, CORNER_SECTIONS  # noqa: E402
from seed_deck import (  # noqa: E402
    SEED_FIELDS, fill_deck, newest_seed_csv, parse_seeds, read_msense_width)

#: This study's baseline, pinned: copies of the bench body and the two netlists
#: as they were when the screen ran. #638 edits the live ones; the committed
#: decks must still regenerate and check against these.
INPUTS = HERE / "inputs"
TEMPLATE = INPUTS / "closed_loop_psrr.body.spice.tmpl"
AMP_NETLIST = INPUTS / "bandgap_amp.spice"
STARTUP_NETLIST = INPUTS / "bandgap_startup.spice"
#: Where the bench body's amplifier block starts and ends, and the closed
#: loop's names for the amplifier's ports.
AMP_BLOCK = ("* DUT -- design/netlist/bandgap_amp.spice", "* DUT -- design/netlist/bandgap_startup.spice")
AMP_NODE_MAP = {"in_p": "sns2", "in_n": "sns1", "out": "fb"}
AMP_INTERNAL_NODES = {"tail", "d1", "d2", "pn"}
#: The as-built record the control is compared with: the one the screen cites,
#: not the newest, so a later record (#638's) does not move the comparison.
CONTROL_RECORD = PSRR / "records" / "20261224-193044-632df2cd.csv"
PDK = "ihp-sg13g2"
PROCESS, TEMPS, VDDS = ("typ", "bcs", "wcs", "sf", "fs"), (-40, 27, 125), (2.97, 3.30, 3.63)
#: The amplifier's instances as design/netlist/bandgap_amp.spice names them.
AMP_DEVICES = ("XMTAIL", "XMP1", "XMP2", "XMP3", "XMP4", "XMN1", "XMN2", "XMN3", "XMN4")
#: closed_loop_psrr.request.json.tmpl's measurements and analysis (`kind` ac,
#: `args` dec 30 1 1e9), as the deck cards klt composes for a corner request.
#: The dot form matters: a bare `ac ...` line is an XSPICE/OSDI instance card
#: whose last token becomes a model name (ngspice: "unable to find definition
#: of model 1e9").
MEAS = (("psrr_dc_lin", "1"), ("psrr_1khz_lin", "1k"),
        ("psrr_100khz_lin", "100k"), ("psrr_1mhz_lin", "1meg"))
ANALYSIS = ".ac dec 30 1 1e9"
UNIT_TIMEOUT_S = 300
SPEC_LIMIT_DB = 60.0
STAGES = ("screen", "grid", "pert", "mc")
#: Unit ids of the seeded draws and of the negative control's seeded decks
#: (`d{draw:03d}` is at least three digits, more from draw 1000 on).
DRAW_ID, NEG_ID = re.compile(r"_d\d{3,}$"), re.compile(r"_neg\d{3,}$")

#: name -> "DEV.param=<um>[,...]" (widths/lengths in um; "" is the as-built amp).
#: Stage-1 candidates: c81f1450's table, then the width points added here to
#: map the null region around the two finalists it named.
CANDIDATES = {
    "asbuilt": "",
    "xmp34-w5": "XMP3.w=5,XMP4.w=5",
    "xmp34-w8": "XMP3.w=8,XMP4.w=8",
    "xmp34-w20": "XMP3.w=20,XMP4.w=20",
    "xmp34-l2": "XMP3.l=2,XMP4.l=2",
    "xmp34-l1p5": "XMP3.l=1.5,XMP4.l=1.5",
    "xmp34-w20-l2": "XMP3.w=20,XMP3.l=2,XMP4.w=20,XMP4.l=2",
    "xmp34-w15-l1p5": "XMP3.w=15,XMP3.l=1.5,XMP4.w=15,XMP4.l=1.5",
    "xmp34-l0p7": "XMP3.l=0.7,XMP4.l=0.7",
    "xmp4-w9": "XMP4.w=9",
    "xmp4-w11": "XMP4.w=11",
    "xmp4-w12": "XMP4.w=12",
    "xmp4-l1p5": "XMP4.l=1.5",
    "xtail-w5": "XMTAIL.w=5",
    "xtail-w20": "XMTAIL.w=20",
    "xtail-l1p5": "XMTAIL.l=1.5",
    "xtail-l2": "XMTAIL.l=2",
    "xtail-w20-l2": "XMTAIL.w=20,XMTAIL.l=2",
    "xtail-w5-l0p5": "XMTAIL.w=5,XMTAIL.l=0.5",
    "p12-w40": "XMP1.w=40,XMP2.w=40",
    "p12-w60": "XMP1.w=60,XMP2.w=60",
    "p12-w40-l2": "XMP1.w=40,XMP1.l=2,XMP2.w=40,XMP2.l=2",
    "xmp34-w3": "XMP3.w=3,XMP4.w=3",
    "xmp34-w4": "XMP3.w=4,XMP4.w=4",
    "xmp34-w6": "XMP3.w=6,XMP4.w=6",
    "xmp34-w7": "XMP3.w=7,XMP4.w=7",
    "xtail-w15": "XMTAIL.w=15",
    "xtail-w25": "XMTAIL.w=25",
    "xtail-w30": "XMTAIL.w=30",
    "xtail-w40": "XMTAIL.w=40",
    "xmp34-w5-xtail-w20": "XMP3.w=5,XMP4.w=5,XMTAIL.w=20",
}
#: The finalists, each one size on one device group: the two the partial
#: screen named (both sit on a sharp null at bcs/125C/3.63V) and the length
#: change with them: the three highest minima over the three stage-1 corners.
#: name -> (changed parameter, devices).
FINALISTS = ("xmp34-w5", "xtail-w20", "xmp34-l2")
CHANGED = {"xmp34-w5": ("w", ("XMP3", "XMP4")), "xtail-w20": ("w", ("XMTAIL",)),
           "xmp34-l2": ("l", ("XMP3", "XMP4"))}
SCREEN_CORNERS = (("bcs", 125, 3.63), ("fs", 125, 2.97), ("typ", 27, 3.30))
NEGCTRL_DRAWS = 10

ROWS = ("stage", "unit", "request", "candidate", "edits", "corner", "temp_c", "vdd_v",
        "hbt_section", "mos_section", "res_section", "mismatch", "seed", "unit_status",
        "exit_code", "verdict", "verdict_problems", "psrr_dc_db", "psrr_dc_lin",
        "psrr_1khz_db", "psrr_100khz_db", "psrr_1mhz_db", "psrr_min_db", "psrr_min_freq_hz",
        "fb_op_v", "sns1_op_v", "sns2_op_v", "vref_op_v", "det_op_v", "i_vmkfb_a",
        "fb_seed_v", "fb_ref_v", "fb_delta_v", "amp_cards_ok", "deck_sha256", "stdout_sha256")


# ----------------------------------------------------------------- candidates

def parse_edits(spec: str) -> dict[tuple[str, str], str]:
    """'XMP3.w=5,XMTAIL.l=0.5' -> {('XMP3','w'): '5u', ('XMTAIL','l'): '0.5u'}."""
    edits: dict[tuple[str, str], str] = {}
    for item in filter(None, spec.split(",")):
        dev_param, _, value = item.partition("=")
        dev, _, param = dev_param.partition(".")
        if dev not in AMP_DEVICES or param not in ("w", "l") or not re.fullmatch(r"\d+(\.\d+)?", value):
            raise SystemExit(f"gen_screen.py: bad edit {item!r} (want <amp device>.<w|l>=<um>)")
        edits[(dev, param)] = f"{value}u"
    return edits


def edit_spec(edits: dict[tuple[str, str], str]) -> str:
    return ",".join(f"{dev}.{param}={value.rstrip('u')}" for (dev, param), value in sorted(edits.items()))


def width_of(spec: str) -> float:
    """The first edit's value in um (a pert spec edits one size on 1-2 devices)."""
    return float(spec.split(",")[0].split("=")[1])


def apply_edits(text: str, edits: dict[tuple[str, str], str]) -> str:
    """Rewrite the named `param=` token of the named amp cards; each edit must
    land on exactly one card that already carries that param."""
    done: set[tuple[str, str]] = set()
    out = []
    for line in text.splitlines(keepends=True):
        name = line.split(" ", 1)[0]
        body = line.rstrip("\n")
        for (dev, param), value in edits.items():
            if dev != name:
                continue
            body, n = re.subn(rf"( {param}=)\S+", rf"\g<1>{value}", body)
            if n != 1 or (dev, param) in done:
                raise SystemExit(f"gen_screen.py: edit {dev}.{param} matched {n} params on its card")
            done.add((dev, param))
        out.append(body + "\n")
    if done != set(edits):
        raise SystemExit(f"gen_screen.py: edits {sorted(set(edits) - done)} found no card")
    return "".join(out)


def cards_of(lines: list[str]) -> list[list[str]]:
    """Tokens of each element line (comments, blanks and dot cards skipped)."""
    return [ln.split() for ln in lines if ln.strip() and ln.strip()[0] not in "*."]


def parse_card(tok: list[str]) -> tuple[list[str], list[str], dict[str, str]]:
    """(nodes, model and any other bare words after them, params)."""
    at = next((i for i, t in enumerate(tok) if t.startswith("sg13_hv_")), len(tok))
    rest = tok[at:]
    return (tok[1:at], [t for t in rest if "=" not in t],
            dict(t.split("=", 1) for t in rest if "=" in t))


def amp_card_problems(deck_text: str, edits: dict[tuple[str, str], str],
                      netlist_text: str | None = None) -> list[str]:
    """Acceptance criterion 4: the deck's amplifier is the pinned
    bandgap_amp.spice but for the named sizes. The deck's amplifier block must
    hold exactly the netlist's instances, each with the same terminals (ports
    renamed per AMP_NODE_MAP), model and parameters; nothing outside the block
    may carry an amplifier name or touch an amplifier internal node. The
    mismatch `.lib` sections are not the cards' and are not compared."""
    netlist = netlist_text if netlist_text is not None else AMP_NETLIST.read_text()
    dut = {t[0]: parse_card(t) for t in cards_of(netlist.splitlines())}
    lines = deck_text.splitlines()
    marks = [[i for i, ln in enumerate(lines) if ln.startswith(m)] for m in AMP_BLOCK]
    if any(len(m) != 1 for m in marks) or marks[0][0] > marks[1][0]:
        return ["the deck has no single amplifier block"]
    start, end = marks[0][0], marks[1][0]
    problems, seen = [], {}
    for tok in cards_of(lines[start:end]):
        if tok[0] not in dut:
            problems.append(f"unexpected instance {tok[0]} in the amplifier block")
        elif tok[0] in seen:
            problems.append(f"{tok[0]} appears twice")
        seen[tok[0]] = parse_card(tok)
    for tok in cards_of(lines[:start] + lines[end:]):
        if tok[0].upper() in {n.upper() for n in dut} or AMP_INTERNAL_NODES & set(tok[1:]):
            problems.append(f"{tok[0]} outside the amplifier block uses an amplifier name or node")
    problems += [f"edit {inst}.{key} names no netlist instance" for inst, key in edits if inst not in dut]
    for inst, (nodes, model, params) in dut.items():
        if inst not in seen:
            problems.append(f"{inst} absent from the deck")
            continue
        dnodes, dmodel, dparams = seen[inst]
        want_nodes = [AMP_NODE_MAP.get(n, n) for n in nodes]
        if dnodes != want_nodes:
            problems.append(f"{inst} terminals {dnodes} != {want_nodes}")
        if model != dmodel:
            problems.append(f"{inst} model {dmodel} != {model}")
        for key in sorted(set(params) | set(dparams)):
            want, got = params.get(key), dparams.get(key)
            edit = edits.get((inst, key))
            if edit is not None:
                if got != edit:
                    problems.append(f"{inst} {key}={got} != named edit {edit}")
            elif got != want:
                problems.append(f"{inst} {key}={got} differs from the netlist's {want} "
                                "and is not a named change")
    return problems


# ------------------------------------------------------------------- rendering

def sections(corner: str, mismatch: bool) -> tuple[str, str, str]:
    suffix = "_mismatch" if mismatch else ""
    return tuple(s + suffix for s in CORNER_SECTIONS[corner])


def render_deck(ctx: dict, corner: str, temp: int, vdd: float, edits: dict, *,
                mismatch: bool = False, rndseed: int | None = None) -> str:
    """The bench body rendered for one point, the candidate's card edits, and
    the corner path's wrap. ctx: osdi_dir, models_dir, seeds, seed_csv, msense_w."""
    row = seed_row(ctx["seeds"], corner, vdd, ctx["seed_csv"])  # the grid's 125 C row
    mapping = {"@@OSDI_DIR@@": ctx["osdi_dir"], "@@VDD@@": f"{vdd}", "@@MSENSE_W@@": ctx["msense_w"]}
    mapping.update({token: row[field] for token, field in SEED_FIELDS})
    text = apply_edits(fill_deck(TEMPLATE.read_text(), mapping, "body"), edits)
    hbt, mos, res = sections(corner, mismatch)
    wrap = ["* ---- screen wrap (issue #971): what sim/closed-loop-psrr's corner path adds",
            "* for this bench -- its request template's .meas cards and AC analysis, the",
            "* three corner .lib cards, the temperature, .end ----"]
    wrap += [f".meas ac {name} find vm(vref) at={at}" for name, at in MEAS]
    wrap.append(ANALYSIS)
    if rndseed is not None:
        # Netlist level, BEFORE the .lib cards: the mismatch models express
        # per-device variation as agauss() params evaluated once at parse
        # time (sim/closed-loop-vref-mc/README.md, "Method").
        wrap.append(f".options rndseed={rndseed}")
    wrap += [f'.lib "{ctx["models_dir"]}/{lib}" {sec}' for lib, sec in zip(CORNER_LIBS, (hbt, mos, res))]
    wrap += [f".options temp={temp} tnom=27", ".end", ""]
    return text.rstrip("\n") + "\n\n" + "\n".join(wrap)


def unit_id(stage: str, cand: str, corner: str, temp: int, vdd: float, tag: str = "") -> str:
    vid = f"{vdd:.2f}".replace(".", "p")
    return "_".join(filter(None, (stage, cand, corner, f"{temp}c", f"{vid}v", tag)))


def parse_unit_id(uid: str) -> dict:
    """The deck id grammar back into its parts (candidate names carry no _)."""
    parts = uid.split("_")
    if len(parts) < 5 or parts[0] not in STAGES or parts[1] not in CANDIDATES:
        raise SystemExit(f"gen_screen.py: {uid!r} is not a screen deck id")
    out = {"stage": parts[0], "cand": parts[1], "corner": parts[2],
           "temp": int(parts[3].rstrip("c")), "vdd": float(parts[4].rstrip("v").replace("p", ".")),
           "tag": "_".join(parts[5:])}
    edits = parse_edits(CANDIDATES[out["cand"]])
    if out["stage"] == "pert":
        param, devs = CHANGED.get(out["cand"], (None, None))
        if len(parts) != 6 or param is None or not parts[5].startswith(param):
            raise SystemExit(f"gen_screen.py: {uid!r} is not a pert deck id")
        edits = {(dev, param): parts[5][1:].replace("p", ".") + "u" for dev in devs}
    out["edits"] = edits
    return out


def corner_arg(text: str) -> tuple[str, int, float]:
    m = re.fullmatch(r"(typ|bcs|wcs|sf|fs):(-?\d+):(\d\.\d\d)", text)
    if not m:
        raise SystemExit(f"gen_screen.py: bad --corner {text!r} (want <process>:<temp C>:<vdd V>)")
    return m.group(1), int(m.group(2)), float(m.group(3))


def pert_values(cand: str, step_pct: float, span_pct: float) -> list[tuple[str, dict]]:
    """(tag, edits) for the finalist's one changed size at each step, in um.
    The tag spells the parameter and its value so a deck id names its sizes."""
    param, devs = CHANGED.get(cand, (None, None))
    if param is None:
        raise SystemExit(f"gen_screen.py: --stage pert needs a finalist with one changed size ({cand})")
    nominal = float(parse_edits(CANDIDATES[cand])[(devs[0], param)].rstrip("u"))
    steps = int(round(span_pct / step_pct))
    if abs(steps * step_pct - span_pct) > 1e-9:
        raise SystemExit("gen_screen.py: --span-pct must be a whole multiple of --step-pct")
    out = []
    for k in range(-steps, steps + 1):
        value = f"{round(nominal * (1 + k * step_pct / 100), 4):g}"
        out.append((f"{param}{value.replace('.', 'p')}", {(dev, param): f"{value}u" for dev in devs}))
    return out


def stage_units(a: argparse.Namespace) -> list[dict]:
    """Every deck of one stage: {id, cand, corner, temp, vdd, edits, tag, mismatch, rndseed}."""
    units: list[dict] = []

    def add(cand, corner, temp, vdd, edits, tag="", mismatch=False, rndseed=None):
        units.append({"id": unit_id(a.stage, cand, corner, temp, vdd, tag), "cand": cand,
                      "corner": corner, "temp": temp, "vdd": vdd, "edits": edits, "tag": tag,
                      "mismatch": mismatch, "rndseed": rndseed})

    cands = a.candidates.split(",")
    unknown = [c for c in cands if c not in CANDIDATES]
    if unknown:
        raise SystemExit(f"gen_screen.py: unknown candidate(s) {unknown}; have {sorted(CANDIDATES)}")
    if a.stage == "screen":
        for cand in cands:
            for corner, temp, vdd in SCREEN_CORNERS:
                add(cand, corner, temp, vdd, parse_edits(CANDIDATES[cand]))
    elif a.stage == "grid":
        for cand in cands:
            for corner in PROCESS:
                for vdd in VDDS:
                    for temp in TEMPS:
                        add(cand, corner, temp, vdd, parse_edits(CANDIDATES[cand]))
    elif a.stage == "pert":
        for cand in cands:
            for tag, edits in pert_values(cand, a.step_pct, a.span_pct):
                for spec in a.corner:
                    corner, temp, vdd = corner_arg(spec)
                    add(cand, corner, temp, vdd, edits, tag=tag)
    elif a.stage == "mc":
        for cand in cands:
            edits = parse_edits(CANDIDATES[cand])
            for spec in a.corner:
                corner, temp, vdd = corner_arg(spec)
                for draw in range(a.n):
                    add(cand, corner, temp, vdd, edits, tag=f"d{draw:03d}", mismatch=True, rndseed=a.seed + draw)
                add(cand, corner, temp, vdd, edits, tag="d000-rep", mismatch=True, rndseed=a.seed)
                for draw in range(NEGCTRL_DRAWS):
                    add(cand, corner, temp, vdd, edits, tag=f"neg{draw:03d}", rndseed=a.seed + draw)
                add(cand, corner, temp, vdd, edits, tag="plain")
    else:
        raise SystemExit(f"gen_screen.py: unknown stage {a.stage!r}")
    ids = [u["id"].lower() for u in units]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise SystemExit(f"gen_screen.py: duplicate deck ids (case-insensitive): {dup}")
    return units


def read_seed_record(path: Path) -> tuple[dict, dict]:
    """(identity, rows) of a startup record. The file is read once, so the
    digest names the very bytes the references are parsed from. The identity
    is its path (relative to sim/ when under it) and digest."""
    path = path.resolve()
    name = path.relative_to(SIM).as_posix() if path.is_relative_to(SIM) else str(path)
    data = path.read_bytes()
    identity = {"name": name, "sha256": hashlib.sha256(data).hexdigest()}
    return identity, parse_seeds(io.StringIO(data.decode(), newline=""))


def batch_context(batch_pdk_root: str, seed_csv: str | None = None) -> dict:
    seed_csv = str(seed_csv or newest_seed_csv(SIM))
    reference, seeds = read_seed_record(Path(seed_csv))
    return {"seeds": seeds, "seed_csv": seed_csv, "seed_identity": reference,
            "msense_w": read_msense_width(STARTUP_NETLIST),
            "osdi_dir": f"{batch_pdk_root}/{PDK}/libs.tech/ngspice/osdi",
            "models_dir": f"{batch_pdk_root}/{PDK}/libs.tech/ngspice/models"}


def prepare(a: argparse.Namespace) -> None:
    work = Path(a.work).resolve()
    (work / "decks").mkdir(parents=True, exist_ok=True)
    ctx = batch_context(a.batch_pdk_root, a.seed_csv)
    reference = ctx["seed_identity"]
    units = stage_units(a)
    for u in units:  # refuse before any fleet time is spent
        fb_reference(ctx["seeds"], u["corner"], u["temp"], u["vdd"])
    manifest, groups = [], {}
    for u in units:
        rel = f"decks/{u['id']}.spice"
        text = render_deck(ctx, u["corner"], u["temp"], u["vdd"], u["edits"],
                           mismatch=u["mismatch"], rndseed=u["rndseed"])
        problems = amp_card_problems(text, u["edits"])
        if problems:
            raise SystemExit(f"gen_screen.py: {u['id']}: {problems}")
        (work / rel).write_text(text)
        u.update(deck=rel, spec=edit_spec(u["edits"]),
                 deck_sha256=hashlib.sha256(text.encode()).hexdigest())
        # One fleet job per request: each stage is one list. The fleet's shared
        # vCPU budget admits few jobs at once, so fewer, larger lists get
        # through sooner than one job per candidate (the pool runs the units).
        # The runner's default pool is left alone on purpose: asking for
        # max_workers 8 on the 8-core c7i.4xlarge made every unit 20-30x
        # slower (median 1.1 s -> 41 s, 8 timeouts at 300 s).
        key = (a.stage,)
        groups.setdefault(key, []).append(u)
    for key, members in groups.items():
        stem = "-".join(k.replace(".", "p") for k in key)
        req = {"engine": "ngspice",
               "decks": [{"id": u["id"], "deck": u["deck"], "timeout_s": UNIT_TIMEOUT_S} for u in members],
               "options": {"timeout_s": UNIT_TIMEOUT_S}, "backend": "batch",
               "models": {"pdk": PDK, "pdk_root": a.batch_pdk_root},
               "batch": {"provision_script_path": a.provision, "capacity_wait_s": a.capacity_wait_s}}
        (work / f"request-{stem}.json").write_text(json.dumps(req, indent=2) + "\n")
        manifest.append({"request": f"request-{stem}.json", "stem": stem, "ids": [u["id"] for u in members],
                         "seed_csv": reference,
                         "units": [{k: u[k] for k in ("id", "cand", "spec", "corner", "temp", "vdd", "tag",
                                                        "mismatch", "rndseed", "deck", "deck_sha256")}
                                   for u in members]})
    (work / f"manifest-{a.stage}.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"prepared {len(units)} {a.stage} decks in {len(manifest)} requests under {work} "
          f"(seeds {Path(ctx['seed_csv']).name})")


# -------------------------------------------------------------------- collect

def _report_for(artifacts: Path, stem: str) -> tuple[Path, dict]:
    """A batch-set member's report lives at <artifacts>/<stem>/report.json; a
    single-request run's at <artifacts>/report.json. Either way the unit
    paths inside are relative to the report's own directory."""
    for path in (artifacts / stem / "report.json", artifacts / "report.json"):
        if path.is_file():
            return path.parent, json.loads(path.read_text())
    raise SystemExit(f"gen_screen.py: no report for {stem} under {artifacts}")


_GRADED = ("psrr_dc_db", "psrr_dc_lin", "psrr_1khz_db", "psrr_100khz_db", "psrr_1mhz_db",
           "psrr_min_db", "psrr_min_freq_hz", "fb_op_v", "sns1_op_v", "sns2_op_v", "vref_op_v",
           "det_op_v", "i_vmkfb_a", "fb_seed_v")


def fb_reference(seed_rows: dict, corner: str, temp: int, vdd: float) -> float:
    """The startup record's fb voltage at exactly this PVT point. Without it
    the enricher falls back to a much wider tolerance, so none is an error."""
    ref = seed_rows.get((corner, f"{temp:g}", f"{vdd:g}")) or seed_rows.get((corner, f"{temp:g}", f"{vdd:.2f}"))
    try:
        value = float(ref["fb_final_v"]) if ref else math.nan
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise SystemExit(f"gen_screen.py: the startup record has no usable fb reference at "
                         f"{corner}/{temp}C/{vdd:.2f}V -- nothing written")
    return value


def grade(log_bytes: bytes, deck_bytes: bytes, spec: dict, seed_rows: dict) -> dict:
    """One unit through enrich_ac_report.enrich: the record path's dB
    conversions, op-match verdict and closed-loop verdict, unchanged. The
    enricher reads files, so it gets private copies of the bytes the caller
    verified and hashed, never the originals a second time."""
    with tempfile.TemporaryDirectory() as td:
        log, deck = Path(td) / "stdout.bin", Path(td) / "deck.spice"
        log.write_bytes(log_bytes)
        deck.write_bytes(deck_bytes)
        return _grade(log_bytes.decode("utf-8", errors="replace"), log, deck, spec, seed_rows)


def _grade(log_text: str, log: Path, deck: Path, spec: dict, seed_rows: dict) -> dict:
    vdd = spec["vdd"]
    meas = []
    for name, _ in MEAS:  # the log's own .meas lines, 6 s.f. as klt prints them
        hit = re.search(rf"^{name}\s*=\s*([-+0-9.eE]+)\s*$", log_text, re.M)
        if hit:
            meas.append({"name": name, "value": float(hit.group(1))})
    corner = {"corner_id": f"{spec['corner']}/{vdd:.2f}V/{spec['temp']}C", "process": spec["corner"],
              "temperature_c": spec["temp"], "status": "pass", "measurements": meas,
              "artifacts": {"log": str(log), "deck": str(deck)}}
    fb_ref = fb_reference(seed_rows, spec["corner"], spec["temp"], vdd)
    enriched = enrich({"corners": [corner]}, "psrr", seed_rows)["corners"][0]
    values = {m["name"]: m.get("value") for m in enriched.get("measurements", [])}
    out = {k: values.get(k) for k in _GRADED}
    out["fb_ref_v"] = fb_ref
    if out["fb_op_v"] is not None:
        out["fb_delta_v"] = abs(out["fb_op_v"] - out["fb_ref_v"])
    out["verdict"] = enriched["status"]
    out["verdict_problems"] = ";".join(d.get("message", "") for d in enriched.get("diagnostics", []))
    return out


def fmt(v) -> str:
    if v is None:
        return ""
    return f"{v:.7g}" if isinstance(v, float) else str(v)


def binding_problems(spec: dict, unit: dict, deck_bytes: bytes | None, log_bytes: bytes) -> list[str]:
    """Why a returned unit is not evidence for the prepared deck. A unit id does
    not change with --seed, so the id alone binds nothing."""
    local = None if deck_bytes is None else hashlib.sha256(deck_bytes).hexdigest()
    problems = []
    if local != spec["deck_sha256"]:
        problems.append("the local deck differs from the manifest")
    if unit.get("deck_sha256") != spec["deck_sha256"]:
        problems.append("the report ran a different deck than the one prepared")
    if unit.get("stdout_sha256") not in (None, hashlib.sha256(log_bytes).hexdigest()):
        problems.append("the reported stdout hash is not that of the bytes graded")
    return problems


def prepared_reference(manifest: list) -> tuple[dict, dict]:
    """(identity, rows) of the startup record `prepare` used -- never the
    newest one at collection time, which may have moved."""
    ref = manifest[0].get("seed_csv")
    if not ref:
        raise SystemExit("gen_screen.py: the manifest names no startup record -- re-run prepare")
    path = SIM / ref["name"]
    identity, rows = read_seed_record(path) if path.is_file() else ({}, {})
    if identity.get("sha256") != ref["sha256"]:
        raise SystemExit(f"gen_screen.py: startup record {ref['name']} is missing or changed since prepare "
                         "-- nothing written")
    return ref, rows


def stamp_of_table(stamp, table_sha: str) -> dict | None:
    """The provenance that describes the table with this digest: the sidecar's
    own, or, when a publish stopped before replacing the table, the one it
    carries as `previous`."""
    for candidate in (stamp, stamp.get("previous") if isinstance(stamp, dict) else None):
        if isinstance(candidate, dict) and candidate.get("table_sha256") == table_sha:
            return {k: v for k, v in candidate.items() if k != "previous"}
    return None


def publish_pair(table: Path, text: str, env_path: Path, stamp: dict) -> None:
    """Replace a table and its sidecar. The sidecar names the table's digest.
    Until the table is in place it also carries the old table's provenance, so
    an interruption at any point leaves a pair that `stamp_of_table` resolves."""
    previous = None
    if table.is_file() and env_path.is_file():
        try:
            previous = stamp_of_table(json.loads(env_path.read_text()),
                                      hashlib.sha256(table.read_bytes()).hexdigest())
        except ValueError:
            pass  # an unreadable sidecar describes nothing to keep
    stamp = {**stamp, "table_sha256": hashlib.sha256(text.encode()).hexdigest()}
    pending = {**stamp, "previous": previous} if previous else stamp
    publish(env_path, json.dumps(pending, indent=2, sort_keys=True) + "\n")
    publish(table, text)
    if previous:
        publish(env_path, json.dumps(stamp, indent=2, sort_keys=True) + "\n")


def model_identity(stamp: dict) -> dict:
    """The engine and installed PDK a run executed with. Decks name libraries
    by path, so their hashes do not change when the installed models do."""
    remote = stamp.get("remote")
    worker = remote.get("worker_environment") if isinstance(remote, dict) else None
    pdk = (worker.get("pdk") if isinstance(worker, dict) else None) or {}
    install = pdk.get("install") or {}
    return {"engine": stamp.get("engine"), "pdk variant": pdk.get("variant"),
            "pdk stamp": pdk.get("stamp_sha256"), "pdk install": install.get("sha256"),
            "pdk version": install.get("version")}


def model_evidence_problems(was: dict, now: dict) -> list[str]:
    """Why two runs cannot be shown to have executed the same model files.
    The installed tree's stamp covers that only when the job ran the tree's
    own files. Staged models need the worker's digest of them from both runs;
    any model comparison that reports a mismatch rules the overlay out."""
    problems, evidence = [], []
    for stamp in (was, now):
        remote = stamp.get("remote") if isinstance(stamp.get("remote"), dict) else {}
        worker = remote.get("worker_environment") or {}
        for block, key in ((remote, "models_lib_comparison"), (worker, "pdk_stamp_comparison"),
                           (worker, "staged_model_comparison")):
            if (block.get(key) or {}).get("status") == "mismatch":
                problems.append(f"{key} reports a mismatch")
        pdk = worker.get("pdk") or {}
        staged, scope = pdk.get("models_staged"), pdk.get("stamp_scope")
        if staged is False and scope == "executed":
            evidence.append(("installed", None))
        elif staged is True and (worker.get("model_inputs_closure") or {}).get("sha256"):
            evidence.append(("staged", worker["model_inputs_closure"]["sha256"]))
        else:
            evidence.append(None)
    if None in evidence or evidence[0] != evidence[1]:
        problems.append("executed model files are not shown to be the same")
    return problems


def executed(rep: dict) -> dict:
    """A report's environment in the shape of a table sidecar."""
    environment = rep.get("environment") or {}
    return {"engine": environment.get("engine_version"), "remote": environment.get("remote")}


def require_same_models(job: str, was: dict, now: dict, other: str) -> None:
    """Refuse to pool two runs not shown to share the engine, the installed PDK
    and the executed model files. Missing evidence refuses like a difference."""
    a, b = model_identity(was), model_identity(now)
    differ = [k for k in a if a[k] is None or a[k] != b[k]]
    if differ:
        raise SystemExit(f"gen_screen.py: job {job} cannot be shown to run {other}'s {', '.join(differ)} "
                         f"({[b[k] for k in differ]} against {[a[k] for k in differ]}) -- nothing written")
    unproven = model_evidence_problems(was, now)
    if unproven:
        raise SystemExit(f"gen_screen.py: job {job} cannot be overlaid on or pooled with {other}: {'; '.join(unproven)} "
                         "-- nothing written")


def consumed_jobs(stamp: dict) -> set:
    """Every fleet job a sidecar already took results from: the original run,
    each of its slices, and every retry. A unit a job returned was weighed when
    that job was read, so reading it again is the same attempt, not a new one."""
    entries = [stamp, *stamp.get("runs", [])]
    for retry in stamp.get("retries", []):
        entries += [retry, *retry.get("runs", [])]
    return {e["remote"]["job_id"] for e in entries
            if isinstance(e.get("remote"), dict) and e["remote"].get("job_id")}


def original_stamp(env_path: Path, table_bytes: bytes, table: Path, reference: dict) -> dict:
    """The provenance of the table a retry is about to overlay, validated
    before any row is replaced."""
    try:
        stamp = json.loads(env_path.read_text())
    except (OSError, ValueError) as exc:
        raise SystemExit(f"gen_screen.py: --retry needs the original run's {env_path}: {exc} -- nothing written")
    stamp = stamp_of_table(stamp, hashlib.sha256(table_bytes).hexdigest())
    if stamp is None:
        raise SystemExit(f"gen_screen.py: {env_path} does not describe {table} as it is -- nothing written")
    if not (isinstance(stamp, dict) and isinstance(stamp.get("remote"), dict) and stamp["remote"].get("job_id")
            and isinstance(stamp.get("retries", []), list)):
        raise SystemExit(f"gen_screen.py: {env_path} does not identify the original run -- nothing written")
    if stamp.get("seed_csv", reference) != reference:
        raise SystemExit(f"gen_screen.py: the original rows were graded against {stamp['seed_csv']}, not "
                         f"{reference}; prepare with --seed-csv -- nothing written")
    return stamp


def run_identity(work: Path, label: str, rep: dict) -> str:
    """The fleet job id of a report that really is request-<label>.json's run:
    it names a job and holds exactly that request's units."""
    remote = (rep.get("environment") or {}).get("remote")
    job = remote.get("job_id") if isinstance(remote, dict) else None
    if not job:
        raise SystemExit(f"gen_screen.py: the {label} report names no fleet job -- nothing written")
    path = work / f"request-{label}.json"
    if not path.is_file():
        raise SystemExit(f"gen_screen.py: no {path.name} under {work} to match the report to -- nothing written")
    asked = {d["id"] for d in json.loads(path.read_text())["decks"]}
    returned = [u["id"] for u in rep.get("units", [])]
    repeated = sorted({i for i in returned if returned.count(i) > 1})
    if repeated:
        raise SystemExit(f"gen_screen.py: the report of job {job} has more than one result for "
                         f"{repeated[:3]} -- nothing written")
    if set(returned) != asked:
        raise SystemExit(f"gen_screen.py: the report of job {job} is not a run of {path.name} "
                         "-- nothing written")
    return job


def executed_units(rep: dict) -> dict[str, dict]:
    """The report's units a job actually has a result for. `klt sim` also lists
    every deck a killed or failed job never ran, or left no verified record
    of, as an `error` placeholder: named in `unit_recovery.unrecovered_ids`,
    and without the deck hash an executed unit carries. That is no attempt."""
    remote = (rep.get("environment") or {}).get("remote")
    recovery = remote.get("unit_recovery") if isinstance(remote, dict) else None
    unrecovered = set((recovery or {}).get("unrecovered_ids", []))
    return {u["id"]: u for u in rep.get("units", [])
            if u["id"] not in unrecovered and u.get("deck_sha256") is not None}


def publish(path: Path, text: str) -> None:
    """Whole-file replace: a failed write leaves the previous file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, newline="")
    os.replace(tmp, path)


@contextlib.contextmanager
def output_lock(directory: Path):
    """One collector per results directory, held from reading the table a
    retry overlays until the new pair is published. The lock is on the
    directory itself, so it leaves no file behind."""
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory, os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"gen_screen.py: another collector is writing under {directory} "
                             "-- nothing written; run this again when it has finished")
        yield
    finally:
        os.close(fd)


def retry_base(path: Path, table: bytes | None, manifest: list) -> list[dict]:
    """The rows a retry overlays: the same decks as the prepared stage."""
    if table is None:
        raise SystemExit(f"gen_screen.py: --retry needs the original results at {path}")
    base = list(csv.DictReader(io.StringIO(table.decode(), newline=""), delimiter="\t"))
    prepared = {u["id"]: u["deck_sha256"] for e in manifest for u in e["units"]}
    if {r["unit"]: r["deck_sha256"] for r in base} != prepared or len(base) != len(prepared):
        raise SystemExit(f"gen_screen.py: {path} does not hold the prepared decks -- nothing written")
    return base


def collect(a: argparse.Namespace) -> None:
    out = Path(a.out) if a.out else HERE / "results" / f"{a.stage}.tsv"
    with output_lock(out.parent):
        _collect(a, out)


def _collect(a: argparse.Namespace, out: Path) -> None:
    work = Path(a.work).resolve()
    manifest = json.loads((work / f"manifest-{a.stage}.json").read_text())
    table_bytes = out.read_bytes() if a.retry and out.is_file() else None
    base = retry_base(out, table_bytes, manifest) if a.retry else []
    wanted = {r["unit"] for r in base if r["unit_status"] != "pass"}
    if a.retry and not wanted:
        raise SystemExit(f"gen_screen.py: {out} has no errored row to retry")
    reference, seed_rows = prepared_reference(manifest)
    env_path = out.with_suffix(".environment.json")
    original = original_stamp(env_path, table_bytes, out, reference) if a.retry else None
    # The fleet runs that hold the stage: `--run` names one or more labels, each a
    # request-<label>.json under the work dir with a report of its own (a list the
    # fleet's whole-job ceiling cut into several single jobs); without it, the
    # one run per manifest entry. Every run must be a run of its own request.
    labels = list(dict.fromkeys(a.run.split(","))) if a.run else [e["stem"] for e in manifest]
    runs: dict[str, tuple[Path, dict, dict[str, dict]]] = {}
    for label in labels:
        rep_dir, rep = _report_for(Path(a.artifacts).resolve(), label)
        run_identity(work, label, rep)
        runs[label] = (rep_dir, rep, executed_units(rep))
    wanted_ids = [s["id"] for e in manifest for s in e["units"] if not a.retry or s["id"] in wanted]
    # A unit several runs have a result for (one that errored and was re-run) is
    # the one that passed, else the last run's; two passing results are refused
    # as in one report. Only the rows being collected are chosen between: a
    # report may hold other decks, such as a control several retries re-ran.
    home: dict[str, tuple[str, dict]] = {}
    for label, (_, _, by_id) in runs.items():
        for uid, u in by_id.items():
            if uid not in wanted_ids:
                continue
            if uid in home and home[uid][1].get("status") == "pass" and u.get("status") == "pass":
                raise SystemExit(f"gen_screen.py: {uid} passed in both {home[uid][0]} and {label} "
                                 "-- nothing written")
            if uid not in home or home[uid][1].get("status") != "pass":
                home[uid] = (label, u)
    # Only the runs that supply a row are pooled, so only they are held to a
    # common engine and models: the original's on a retry, else the first run's.
    supplying = {home[uid][0] for uid in wanted_ids if uid in home}
    contributing = [label for label in labels if label in supplying]
    # A unit `--resume` carried over sits under this report's environment, not
    # the one of the job that ran it, and names neither.
    cached = [uid for uid in wanted_ids if uid in home and home[uid][1].get("resumed")]
    if cached:
        raise SystemExit(f"gen_screen.py: {len(cached)} {a.stage} units were resumed from an earlier run, whose "
                         f"job and environment the report does not record (first: {cached[:3]}) -- nothing "
                         "written; run their request again without --resume")
    if a.retry:
        used = consumed_jobs(original)
        for label in contributing:
            job = runs[label][1].get("environment", {}).get("remote", {}).get("job_id")
            if job in used:
                raise SystemExit(f"gen_screen.py: job {job} produced the rows being retried, or an earlier "
                                 "attempt at them -- nothing written")
            require_same_models(job, original, executed(runs[label][1]), "the original")
    else:
        for label in contributing[1:]:
            first, rep = runs[contributing[0]][1], runs[label][1]
            require_same_models(rep["environment"]["remote"]["job_id"], executed(first), executed(rep),
                                f"job {first['environment']['remote']['job_id']}")
    env = runs[contributing[0]][1].get("environment") if contributing else None
    rows, missing, refused = [], [], []
    for entry in manifest:
        specs = [s for s in entry["units"] if not a.retry or s["id"] in wanted]
        for spec in specs:
            label, u = home.get(spec["id"], (None, None))
            rep_dir = runs[label][0] if label else Path(a.artifacts).resolve()
            log = rep_dir / u["stdout"] if u and u.get("stdout") else None
            if u is None or log is None or not log.is_file():
                missing.append(spec["id"])
                continue
            deck = work / spec["deck"]
            log_bytes = log.read_bytes()
            deck_bytes = deck.read_bytes() if deck.is_file() else None
            problems = binding_problems(spec, u, deck_bytes, log_bytes)
            if problems:
                refused.append(f"{spec['id']}: {'; '.join(problems)}")
                continue
            # the runner's report carries no stream digest (null on this image);
            # hash the collected stream here so the row names the bytes graded
            stdout_sha = hashlib.sha256(log_bytes).hexdigest()
            g = grade(log_bytes, deck_bytes, spec, seed_rows)
            if u.get("status") != "pass":
                g.update(verdict="error",
                         verdict_problems=";".join(d.get("code", "") for d in u.get("diagnostics", [])))
            hbt, mos, res = sections(spec["corner"], spec["mismatch"])
            rows.append({
                "stage": a.stage, "unit": spec["id"], "request": label or entry["stem"],
                "candidate": spec["cand"],
                "edits": spec["spec"], "corner": spec["corner"], "temp_c": spec["temp"],
                "vdd_v": f"{spec['vdd']:.2f}", "hbt_section": hbt, "mos_section": mos, "res_section": res,
                "mismatch": int(spec["mismatch"]), "seed": spec["rndseed"] if spec["rndseed"] is not None else "",
                "unit_status": u.get("status"), "exit_code": u.get("exit_code"),
                "deck_sha256": u.get("deck_sha256"), "stdout_sha256": stdout_sha,
                "amp_cards_ok": int(not amp_card_problems(deck_bytes.decode(), parse_edits(spec["spec"]))),
                **g})
    if refused:
        raise SystemExit(f"gen_screen.py: {len(refused)} {a.stage} units are not the prepared decks "
                         f"(first: {refused[:3]}) -- nothing written")
    if missing:
        total = len(wanted) if a.retry else sum(len(e["units"]) for e in manifest)
        raise SystemExit(f"gen_screen.py: {len(missing)} of {total} {a.stage} units never came back "
                         f"(first: {missing[:3]}) -- nothing written; run their request again")
    cells = {r["unit"]: [fmt(r.get(k)) for k in ROWS] for r in rows}
    table = [cells.get(r["unit"]) or [r[k] for k in ROWS] for r in base] if a.retry else list(cells.values())
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
    writer.writerow(ROWS)
    writer.writerows(table)
    stamp = {"klt": (env or {}).get("klt_version"), "engine": (env or {}).get("engine_version"),
             "remote": (env or {}).get("remote")}
    if len(runs) > 1 or a.retry:  # several jobs, or a retry: name each request, in --run order
        stamp["runs"] = [{"request": label, "remote": runs[label][1].get("environment", {}).get("remote")}
                         for label in runs]
    if a.retry:  # the original run's stamp stays; say which run replaced which rows
        stamp = {**original, "retries": [*original.get("retries", []), {**stamp, "units": [r["unit"] for r in rows]}]}
    else:
        stamp["seed_csv"] = reference
    publish_pair(out, buf.getvalue(), env_path, stamp)
    bad = [r for r in rows if r["unit_status"] != "pass"]
    what = f"replaced {len(rows)} of {len(table)} rows in" if a.retry else f"wrote {len(rows)} rows ->"
    print(f"{what} {out} ({len(bad)} engine failures)")


#: Draws the first combined job (klt-sim-1ae1e332e62e) returned as unit
#: timeouts. Its other recovered mc units passed.
FIRST_JOB_TIMEOUTS = ("mc_xmp34-w5_bcs_125c_2p97v_d055", "mc_xmp34-w5_bcs_125c_2p97v_d079",
                      "mc_xmp34-w5_bcs_125c_2p97v_d088", "mc_xmp34-w5_bcs_125c_3p30v_d006")

#: The finalist x corner points each re-issued slice of the mc list covered.
MC_SLICES = {
    "combined-mc1": ("xtail-w20_bcs_125c_2p97v",),
    "combined-mc2": ("xmp34-l2_bcs_125c_3p30v",),
    "combined-mc3": ("xmp34-w5_bcs_125c_3p30v", "xtail-w20_bcs_125c_3p30v"),
    "combined-mc4": ("xmp34-w5_bcs_125c_2p97v", "xmp34-l2_bcs_125c_2p97v"),
}


def recovered_ids(node) -> list:
    """The `unit_recovery.recovered_ids` of a killed job, wherever the sidecar
    nests it."""
    if isinstance(node, dict):
        if "recovered_ids" in node:
            return node["recovered_ids"]
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            found = recovered_ids(child)
            if found:
                return found
    return []


def slices(a: argparse.Namespace) -> None:
    """Rebuild the requests the committed run submitted, from committed files:
    the historical combined list, and its mc slices (the combined list's mc
    decks the first job did not pass, by point)."""
    work = Path(a.work).resolve()
    text = (HERE / "requests" / "request-combined.json").read_text()
    req = json.loads(text)
    recovered = recovered_ids(json.loads((HERE / "results" / "pert.environment.json").read_text()))
    if not recovered:
        raise SystemExit("gen_screen.py: results/pert.environment.json lists no recovered units")
    passed = set(recovered) - set(FIRST_JOB_TIMEOUTS)
    (work / "request-combined.json").write_text(text)
    for label, points in MC_SLICES.items():
        decks = [d for d in req["decks"] if d["id"] not in passed
                 and any(d["id"].startswith(f"mc_{point}_") for point in points)]
        (work / f"request-{label}.json").write_text(json.dumps({**req, "decks": decks}, indent=2) + "\n")
        print(f"{label}: {len(decks)} decks")


def split(a: argparse.Namespace) -> None:
    """A prepared stage's request as several, each small enough to be one job."""
    work = Path(a.work).resolve()
    req = json.loads((work / f"request-{a.stage}.json").read_text())
    if a.size < 1:
        raise SystemExit("gen_screen.py: --size must be at least 1")
    labels = []
    for start in range(0, len(req["decks"]), a.size):
        label = f"{a.stage}-{len(labels) + 1}"
        decks = req["decks"][start:start + a.size]
        (work / f"request-{label}.json").write_text(json.dumps({**req, "decks": decks}, indent=2) + "\n")
        labels.append(label)
    print(",".join(labels))


def combine(a: argparse.Namespace) -> None:
    """One fleet request: the grid's errored units, then the pert and mc lists."""
    work = Path(a.work).resolve()
    errored = {r["unit"] for r in read(Path(a.grid_results)) if r["unit_status"] != "pass"}
    reqs = {s: json.loads((work / f"request-{s}.json").read_text()) for s in ("grid", "pert", "mc")}
    retry = [d for d in reqs["grid"]["decks"] if d["id"] in errored]
    if len(retry) != len(errored):
        raise SystemExit("gen_screen.py: an errored grid unit is not in the prepared grid")
    req = {**reqs["grid"], "decks": retry + reqs["pert"]["decks"] + reqs["mc"]["decks"]}
    (work / "request-combined.json").write_text(json.dumps(req, indent=2) + "\n")
    print(f"combined {len(retry)} grid retries, {len(reqs['pert']['decks'])} pert and "
          f"{len(reqs['mc']['decks'])} mc decks -> {work / 'request-combined.json'}")


# -------------------------------------------------------------------- summary

def read(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def fnum(row: dict, key: str) -> float:
    return float(row[key]) if row.get(key) not in (None, "") else math_nan()


def math_nan() -> float:
    return float("nan")


#: The cells two decks must share to count as the same reading.
READING = ("psrr_dc_db", "psrr_1khz_db", "psrr_100khz_db", "psrr_1mhz_db", "fb_op_v", "sns1_op_v",
           "sns2_op_v", "vref_op_v", "det_op_v", "i_vmkfb_a", "psrr_min_db", "psrr_min_freq_hz", "verdict")


def fingerprint(row: dict) -> tuple:
    """A deck's graded reading as printed in its row (logs carry wall-clock
    stamps, so byte equality of streams is not the test)."""
    return tuple(row.get(k) for k in READING)


def is_valid(row: dict) -> bool:
    """A reading that may enter a statistic: the bench verdict passed (it
    carries no spec limit, so a miss passes) and the number is finite."""
    return row["verdict"] == "pass" and math.isfinite(fnum(row, "psrr_dc_db"))


def failure_kind(row: dict) -> str:
    if row["verdict"] == "error":
        return "timeout" if row.get("unit_status") == "timeout" else "engine error"
    if row["verdict"] != "pass":
        return f"bench failure ({row.get('verdict_problems') or 'unspecified'})"
    return "no finite reading"


def failures(rows: list[dict]) -> str:
    kinds = [failure_kind(r) for r in rows if not is_valid(r)]
    return ", ".join(f"{kinds.count(k)} {k}" for k in sorted(set(kinds))) or "none"


def tally(rows: list[dict]) -> dict:
    return {v: sum(r["verdict"] == v for r in rows) for v in sorted({r["verdict"] for r in rows})}


OFFSETS = (-20, -10, -5, -2, -1, 0, 1, 2, 5, 10, 20)
WINDOWS = (1, 2, 5, 10, 20)


def pert_step(rows: list[dict]) -> float:
    """The perturbation step in % of the nominal: the closest spacing of the
    distinct sizes within one candidate's sweep at one corner."""
    sweeps: dict[tuple, set] = {}
    for r in rows:
        sweeps.setdefault((r["candidate"], r["corner"], r["temp_c"], r["vdd_v"]), set()).add(width_of(r["edits"]))
    steps = []
    for (cand, *_), sizes in sweeps.items():
        ordered = sorted(sizes)
        steps += [100 * (hi - lo) / pert_nominal(cand) for lo, hi in zip(ordered, ordered[1:])]
    return min(steps) if steps else math_nan()


def pert_nominal(cand: str) -> float:
    param, devs = CHANGED[cand]
    return float(parse_edits(CANDIDATES[cand])[(devs[0], param)].rstrip("u"))


def pert_at(rows: list[dict], cand: str, corner: tuple, value: float) -> float:
    hit = [r for r in rows if r["candidate"] == cand and (r["corner"], r["temp_c"], r["vdd_v"]) == corner
           and abs(width_of(r["edits"]) - value) < 1e-6]
    return fnum(hit[0], "psrr_dc_db") if hit and is_valid(hit[0]) else math_nan()


def pert_cell(rows: list[dict], cand: str, corner: tuple, value: float) -> str:
    hit = [r for r in rows if r["candidate"] == cand and (r["corner"], r["temp_c"], r["vdd_v"]) == corner
           and abs(width_of(r["edits"]) - value) < 1e-6]
    if not hit:
        return "n/a"
    return f"{fnum(hit[0], 'psrr_dc_db'):.2f}" if is_valid(hit[0]) else failure_kind(hit[0]).split(" (")[0]


def summary(a: argparse.Namespace) -> None:
    res = Path(a.results)
    if (res / "screen.tsv").is_file():
        rows = read(res / "screen.tsv")
        print("## Stage 1: DC PSRR (dB) per candidate and binding corner\n")
        print("| candidate | change (µm) | " + " | ".join(f"`{c}`/{t} °C/{v:.2f} V" for c, t, v in SCREEN_CORNERS) + " |")
        print("|---|---|" + "---:|" * len(SCREEN_CORNERS))
        for cand in dict.fromkeys(r["candidate"] for r in rows):
            cells = []
            for corner, temp, vdd in SCREEN_CORNERS:
                hit = [r for r in rows if r["candidate"] == cand and r["corner"] == corner
                       and r["temp_c"] == str(temp) and r["vdd_v"] == f"{vdd:.2f}"]
                if not hit:
                    cells.append("n/a")
                elif is_valid(hit[0]):
                    cells.append(f"{fnum(hit[0], 'psrr_dc_db'):.2f}")
                elif math.isfinite(fnum(hit[0], "psrr_dc_db")) and hit[0]["verdict"] == "fail":
                    cells.append(f"{fnum(hit[0], 'psrr_dc_db'):.2f} †")
                else:
                    cells.append(failure_kind(hit[0]))
            print(f"| `{cand}` | {CANDIDATES[cand] or 'as built'} | " + " | ".join(cells) + " |")
        print(f"\n† not a valid reading (bench failure). Invalid stage-1 decks: {failures(rows)}")
        print(f"\nverdicts over all stage-1 decks: {tally(rows)}; amp-card check: "
              f"{sum(r['amp_cards_ok'] == '1' for r in rows)}/{len(rows)} decks clean")
    if (res / "grid.tsv").is_file():
        rows = read(res / "grid.tsv")
        print("\n## 45-point grids\n")
        print("| candidate | points | at or below 60 dB | worst corner | worst PSRR @ DC (dB) | margin over 60 dB (dB) | invalid points |")
        print("|---|---:|---:|---|---:|---:|---|")
        # Only valid readings are graded; the other rows are counted by cause.
        graded = [r for r in rows if is_valid(r)]
        for cand in dict.fromkeys(r["candidate"] for r in rows):
            mine = [r for r in graded if r["candidate"] == cand]
            allrows = [r for r in rows if r["candidate"] == cand]
            if mine:
                worst = min(mine, key=lambda r: fnum(r, "psrr_dc_db"))
                w = fnum(worst, "psrr_dc_db")
                cells = (f"`{worst['corner']}`/{worst['temp_c']} °C/{worst['vdd_v']} V | {w:.5f} | "
                         f"{w - SPEC_LIMIT_DB:+.5f}")
            else:
                cells = "no valid reading | n/a | n/a"
            print(f"| `{cand}` | {len(allrows)} | "
                  f"{sum(fnum(r, 'psrr_dc_db') <= SPEC_LIMIT_DB for r in mine)} of {len(mine)} graded | "
                  f"{cells} | {failures(allrows)} |")
        print("\nPer-point DC PSRR (dB), worst five per candidate:\n")
        for cand in dict.fromkeys(r["candidate"] for r in rows):
            mine = sorted((r for r in graded if r["candidate"] == cand), key=lambda r: fnum(r, "psrr_dc_db"))
            print(f"- `{cand}`: " + "; ".join(f"`{r['corner']}`/{r['temp_c']} °C/{r['vdd_v']} V {fnum(r, 'psrr_dc_db'):.3f}"
                                            for r in mine[:5]))
        baseline = CONTROL_RECORD
        if baseline.is_file():
            with baseline.open(newline="") as fh:
                ref = {(r["corner_label"], r["temp_c"], r["vdd_v"]): r for r in csv.DictReader(fh)}
            mine = {(r["corner"], r["temp_c"], r["vdd_v"]): r for r in graded if r["candidate"] == "asbuilt"}
            both = [k for k in mine if k in ref]
            if both:
                d_db = max(abs(fnum(mine[k], "psrr_dc_db") - float(ref[k]["psrr_dc_db"])) for k in both)
                d_fb = max(abs(fnum(mine[k], "fb_op_v") - float(ref[k]["fb_op_v"])) for k in both)
                d_vref = max(abs(fnum(mine[k], "vref_op_v") - float(ref[k]["vref_op_v"])) for k in both)
                print(f"\nAs-built control against record `{baseline.stem}` ({len(both)} graded points): "
                      f"max |Δ PSRR @ DC| {d_db:.5f} dB, max |Δ fb_op| {d_fb * 1e6:.1f} µV, "
                      f"max |Δ vref_op| {d_vref * 1e6:.1f} µV.")
    for stage, title in (("pert", "Changed-size perturbation"), ("mc", "Seeded mismatch draws")):
        if not (res / f"{stage}.tsv").is_file():
            print(f"\n## {title}\n\nnot run: no results/{stage}.tsv\n")
    if (res / "pert.tsv").is_file():
        rows = read(res / "pert.tsv")  # errored sweeps stay listed
        print("\n## Changed-size perturbation\n")
        print("PSRR @ DC (dB) at offsets of the finalist's one changed size from its nominal, in steps of "
              f"{pert_step(rows):g} %:\n")
        print("| candidate | changed size | nominal (µm) | corner | " + " | ".join(f"{k:+d} %" for k in OFFSETS) + " |")
        print("|---|---|---:|---|" + "---:|" * len(OFFSETS))
        for cand in dict.fromkeys(r["candidate"] for r in rows):
            nominal = pert_nominal(cand)
            for corner in dict.fromkeys((r["corner"], r["temp_c"], r["vdd_v"]) for r in rows if r["candidate"] == cand):
                cells = [pert_cell(rows, cand, corner, nominal * (1 + k / 100)) for k in OFFSETS]
                ch = CHANGED[cand]
                print(f"| `{cand}` | {ch[0]} of {', '.join(ch[1])} | {nominal:g} | `{corner[0]}`/{corner[1]} °C/{corner[2]} V | "
                      + " | ".join(cells) + " |")
        print("\nSpread per window around the nominal (all steps inside the window):\n")
        print("| candidate | corner | window | valid steps | PSRR min–max (dB) | at or below 60 dB | invalid steps |")
        print("|---|---|---:|---:|---|---:|---|")
        for cand in dict.fromkeys(r["candidate"] for r in rows):
            for corner in dict.fromkeys((r["corner"], r["temp_c"], r["vdd_v"]) for r in rows if r["candidate"] == cand):
                mine = [r for r in rows if r["candidate"] == cand and (r["corner"], r["temp_c"], r["vdd_v"]) == corner]
                nominal = pert_nominal(cand)
                for window in WINDOWS:
                    inside = [r for r in mine if abs(width_of(r["edits"]) / nominal - 1) <= window / 100 + 1e-9]
                    vals = [fnum(r, "psrr_dc_db") for r in inside if is_valid(r)]
                    span = f"{min(vals):.2f}–{max(vals):.2f}" if vals else "no valid reading"
                    short = "" if len(vals) == len(inside) else " (INCOMPLETE)"
                    print(f"| `{cand}` | `{corner[0]}`/{corner[1]} °C/{corner[2]} V | ±{window:g} % | "
                          f"{len(vals)} of {len(inside)}{short} | {span} | "
                          f"{sum(v <= SPEC_LIMIT_DB for v in vals)} | {failures(inside)} |")
    if (res / "mc.tsv").is_file():
        print("\n## Seeded mismatch draws\n")
        mc_summary(read(res / "mc.tsv"))


def unit_tag(unit: str) -> str:
    """The part of a deck id after its PVT point: `d012`, `neg003`, `plain`."""
    return unit.split("_", 5)[-1]


def mc_point(mine: list[dict]) -> dict:
    """One finalist x corner point of the mc table, split into its parts. A
    row is an attempt (the collector writes none without one); a valid draw
    is a reading. Parity and the negative control compare the graded
    readings, not the streams: ngspice stamps each analysis with the wall
    clock."""
    draws = [r for r in mine if DRAW_ID.search(r["unit"])]
    graded = [r for r in draws if is_valid(r)]
    neg = [r for r in mine if NEG_ID.search(r["unit"]) or r["unit"].endswith("_plain")]
    ran = [r for r in neg if is_valid(r)]
    seeded = [r for r in ran if NEG_ID.search(r["unit"])]
    plain = [r for r in ran if r["unit"].endswith("_plain")]
    pair = [r for suffix in ("_d000", "_d000-rep") for r in mine if r["unit"].endswith(suffix)]
    if len(pair) == 2 and all(is_valid(r) for r in pair):
        parity = "identical" if fingerprint(pair[0]) == fingerprint(pair[1]) else "DIFFERENT"
    else:
        parity = None
    return {"draws": draws, "graded": graded, "invalid": [r for r in draws if not is_valid(r)],
            "neg": neg, "ran": ran, "seeded": seeded, "plain": plain, "parity": parity,
            "readings": len({fingerprint(r) for r in ran})}


def mc_table(groups: dict[tuple, list[dict]]) -> None:
    """The candidate x corner points side by side, never pooled: what each
    one's draws read and whether its controls held."""
    print("| candidate | corner | valid draws | PSRR @ DC over valid draws (dB) | mean ± sd (dB) | at or below 60 dB | invalid draws | parity | negative control |")
    print("|---|---|---:|---|---|---:|---|---|---|")
    for (cand, corner, temp, vdd), mine in groups.items():
        p = mc_point(mine)
        vals = [fnum(r, "psrr_dc_db") for r in p["graded"]]
        spread = f"{min(vals):.2f}–{max(vals):.2f}" if vals else "no valid reading"
        mean = (f"{statistics.fmean(vals):.2f} ± {statistics.stdev(vals):.2f}" if len(vals) > 1
                else (f"{vals[0]:.2f} ± n/a" if vals else "n/a"))
        below = f"{sum(v <= SPEC_LIMIT_DB for v in vals)} of {len(vals)}"
        bad = (", ".join(f"`{unit_tag(r['unit'])}` ({failure_kind(r).split(' (')[0]})" for r in p["invalid"])
               or "none")
        control = (f"{len(p['ran'])} of {len(p['neg'])} decks, {p['readings']} distinct "
                   f"reading{'s' if p['readings'] != 1 else ''}")
        if len(p["ran"]) < NEGCTRL_DRAWS + 1:
            control += ", INCOMPLETE"
        print(f"| `{cand}` | `{corner}`/{temp} °C/{vdd} V | {len(vals)} of {len(p['draws'])} | {spread} | {mean} | "
              f"{below} | {bad} | {p['parity'] or 'not established'} | {control} |")


def mc_summary(rows: list[dict]) -> None:
    """One block per candidate and PVT point: draws, completeness and controls
    are never pooled across points."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["candidate"], r["corner"], r["temp_c"], r["vdd_v"]), []).append(r)
    mc_table(groups)
    for (cand, corner, temp, vdd), mine in groups.items():
        p = mc_point(mine)
        draws, graded, vals = p["draws"], p["graded"], [fnum(r, "psrr_dc_db") for r in p["graded"]]
        print(f"### `{cand}` at `{corner}`/{temp} °C/{vdd} V\n")
        if draws:
            first = draws[0]
            print(f"- draws: {len(draws)} attempted, {len(vals)} valid (invalid: {failures(draws)}), "
                  f"seeds {first['seed']}–{draws[-1]['seed']} (`.options rndseed={first['seed']} + i`), "
                  f"sections `{first['hbt_section']}` / `{first['mos_section']}` / `{first['res_section']}`")
        if p["invalid"]:
            print("- invalid draws, not readings: " + "; ".join(
                f"`{unit_tag(r['unit'])}` {failure_kind(r)}" for r in p["invalid"]))
        if draws and not vals:
            print("- PSRR @ DC over the valid draws: no valid reading")
        if vals:
            q = statistics.quantiles(vals, n=100) if len(vals) > 1 else [vals[0]] * 99
            sd = f"{statistics.stdev(vals):.2f} dB" if len(vals) > 1 else "n/a"
            low = min(graded, key=lambda r: fnum(r, "psrr_dc_db"))
            print(f"- PSRR @ DC over the valid draws: mean {statistics.fmean(vals):.2f} dB, sd {sd}, "
                  f"median {statistics.median(vals):.2f} dB, min {min(vals):.2f} dB (`{unit_tag(low['unit'])}`), "
                  f"max {max(vals):.2f} dB, 5th/95th percentiles {q[4]:.2f} / {q[94]:.2f} dB")
            print(f"- draws at or below 60 dB: {sum(v <= SPEC_LIMIT_DB for v in vals)} of {len(vals)}; "
                  f"verdicts over all draws {tally(draws)}; max |fb_op − fb_ref| "
                  f"{max((d for r in graded if math.isfinite(d := fnum(r, 'fb_delta_v'))), default=math.nan):.4f} V")
        if p["parity"] is None:
            print("- parity: not established (draw 0 or its duplicate is missing or invalid)")
        else:
            print(f"- parity: draw 0 under a second unit id reads {'identically' if p['parity'] == 'identical' else 'DIFFERENTLY'}")
        line = (f"- negative control: {len(p['ran'])} graded of {len(p['neg'])} decks against the plain sections, "
                f"{p['readings']} distinct readings (must be 1)")
        if len(p["ran"]) < NEGCTRL_DRAWS + 1:
            line += f"; INCOMPLETE, {NEGCTRL_DRAWS + 1} required (invalid: {failures(p['neg'])})"
        if len(p["ran"]) == NEGCTRL_DRAWS + 1:
            line += (f": {len(p['seeded'])} seeded and {len(p['plain'])} unseeded, "
                     + ("all read the same" if p["readings"] == 1 else "they differ"))
        if p["plain"]:
            line += f"; deterministic value here {fnum(p['plain'][0], 'psrr_dc_db'):.5f} dB"
        print(line + "\n")


# ----------------------------------------------------------------------- main

def check_decks(a: argparse.Namespace) -> None:
    decks: list[tuple[Path, dict]] = []
    for path in a.paths:
        p = Path(path)
        if p.is_dir():
            manifests = sorted(p.glob("manifest-*.json"))
            if manifests:  # a prepared work dir
                decks += [(p / u["deck"], parse_edits(u["spec"]))
                          for m in manifests for e in json.loads(m.read_text()) for u in e["units"]]
            else:  # a directory of committed decks
                decks += [(d, parse_unit_id(d.stem)["edits"]) for d in sorted(p.glob("*.spice"))]
        else:
            decks.append((p, parse_unit_id(p.stem)["edits"]))
    bad = 0
    for deck, edits in decks:
        problems = amp_card_problems(deck.read_text(), edits)
        bad += bool(problems)
        if problems or a.verbose:
            print(f"{'FAIL' if problems else 'ok  '} {deck}: {edits or 'as built'} {problems}")
    print(f"check-decks: {len(decks)} decks, {bad} with amp cards off the netlist beyond their named sizes")
    if bad or not decks:
        raise SystemExit(1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("prepare", help="render the decks and write the decks request(s)")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("--work", required=True)
    p.add_argument("--candidates", default=None, help="default: every candidate (screen), "
                    "as-built control + the finalists (grid), the finalists (pert, mc)")
    p.add_argument("--corner", action="append", help="<process>:<temp C>:<vdd V>; repeatable (pert, mc)")
    p.add_argument("--step-pct", type=float, default=1.0, help="pert: size step, %% of the finalist's nominal")
    p.add_argument("--span-pct", type=float, default=20.0, help="pert: half-range, %% of the nominal")
    p.add_argument("--n", type=int, default=200, help="mc: mismatch draws per corner")
    p.add_argument("--seed", type=int, default=20261225, help="mc: first `.options rndseed`")
    p.add_argument("--seed-csv", default=None, help="startup record to seed from and grade against "
                   "(default: the newest)")
    p.add_argument("--batch-pdk-root", default=os.environ.get("KLT_SIM_BATCH_PDK_ROOT", "/opt/pdk"))
    p.add_argument("--provision", default=os.path.expanduser(os.environ.get(
        "KLT_BATCH_PROVISION_SCRIPT", "~/GitHub/2am/infra/aws/batch-fleet-provision.sh")))
    p.add_argument("--capacity-wait-s", type=int, default=600)
    p.set_defaults(fn=prepare)

    p = sub.add_parser("collect", help="grade a returned fleet run into results/<stage>.tsv")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("--work", required=True)
    p.add_argument("--artifacts", default=None, help="default: <work>/artifacts")
    p.add_argument("--out", default=None)
    p.add_argument("--run", default=None, help="read <artifacts>/<run>/report.json (e.g. combined) "
                   "instead of the stage's own; comma-separate several labels when the list ran as "
                   "several jobs, each a request-<label>.json under --work")
    p.add_argument("--retry", action="store_true", help="replace only the errored rows of the existing results")
    p.set_defaults(fn=collect)

    p = sub.add_parser("combine", help="one request: the grid's errored units plus the pert and mc lists")
    p.add_argument("--work", required=True)
    p.add_argument("--grid-results", default=str(HERE / "results" / "grid.tsv"))
    p.set_defaults(fn=combine)

    p = sub.add_parser("split", help="write a prepared stage as single-job requests; prints their labels")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("--work", required=True)
    p.add_argument("--size", type=int, default=212, help="decks per request (212: one mc point at --n 200)")
    p.set_defaults(fn=split)

    p = sub.add_parser("slices", help="rebuild the committed run's combined request and its mc slices")
    p.add_argument("--work", required=True)
    p.set_defaults(fn=slices)

    p = sub.add_parser("summary", help="print the README tables from results/*.tsv")
    p.add_argument("--results", default=str(HERE / "results"))
    p.set_defaults(fn=summary)

    p = sub.add_parser("check-decks", help="acceptance criterion 4 over prepared or committed decks")
    p.add_argument("paths", nargs="+", help="a prepared work dir (reads its manifest-*.json) or deck files named by deck id")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(fn=check_decks)

    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        defaults = {"screen": ",".join(CANDIDATES), "grid": ",".join(("asbuilt",) + FINALISTS),
                    "pert": ",".join(FINALISTS), "mc": ",".join(FINALISTS)}
        a.candidates = a.candidates or defaults[a.stage]
        if a.stage in ("pert", "mc") and not a.corner:
            raise SystemExit(f"gen_screen.py: --stage {a.stage} needs --corner <process>:<temp>:<vdd>")
    if a.cmd == "collect" and a.artifacts is None:
        a.artifacts = str(Path(a.work).resolve() / "artifacts")
    a.fn(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
