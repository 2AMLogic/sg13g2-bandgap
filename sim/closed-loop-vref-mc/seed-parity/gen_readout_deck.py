#!/usr/bin/env python3
"""Per-device mismatch read-out for ONE closed-loop-vref-mc draw (issue #967).

A recorded `(seed, draw_index)` reproduces a mismatch draw on Linux x86_64 but
did not on one macOS arm64 run (#440), and nothing recorded WHAT differed: the
random values the parse-time `agauss()`/`gauss()` expressions landed on, or the
solution of the same values. This tool records the first half, on the host
that runs it: the mismatch parameter of every instance in a rendered campaign
deck, read back from ngspice after the same `.op` the campaign runs. Someone on
another platform runs the same procedure and compares (`compare`).

Three steps, so the simulator is launched once, by run_readout.sh, never here:

    render POINT --draw N -o DECK
        The campaign deck for that draw, rendered by the campaign's own
        `vref_mc_klt.render_deck` (byte-for-byte what the fleet ran for the
        same tree and paths), plus a read-out block appended inside its
        `.control` after the campaign's six `print` lines: an `echo` of a fresh
        run identifier, `version`, `set numdgt=17` and one `print @<device>[<param>] ...`
        per mismatch-bearing instance. Nothing above the block is touched, so
        the draw and the `.op` are the campaign's. Also starts DECK's
        provenance JSON (deck, run identifier, PDK, OSDI).
    parse --deck DECK --log LOG
        Refused unless DECK is byte for byte the deck the provenance JSON
        describes and LOG carries that render's run identifier and one `version`
        banner (the recorded engine). Then:
        the ngspice log to one CSV row per (device, parameter), values as
        printed, plus the campaign's own six `.op` values and PASS/FAIL;
        completes the provenance JSON (engine, platform).
    compare A.csv B.csv
        Two read-outs joined on (device, parameter). Exit 0 same, 1 differ,
        2 not the same devices, 3 invalid input.

Which parameters: WRAPPERS below, taken from the PDK's own `*_mismatch`
libraries. The plain sections carry the same parameters as constants, so the
campaign's negative control reads out too. Instance names are ngspice's
(`<letter>.<call path>.<inner device>`, lowercased).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parents[1] / "harness"))  # sim/harness
import vref_mc_klt as vm  # noqa: E402
from seed_deck import load_seeds, newest_seed_csv, read_msense_width  # noqa: E402

LIVE_TEMPLATE = REPO_ROOT / "sim/closed-loop-vref-mc/testbench/tb_closed_loop_vref_mc.spice.tmpl"
STARTUP_NETLIST = "design/netlist/bandgap_startup.spice"
SEED = 20260909  # run_klt_sim.sh's KLT_SIM_SEED default; a draw's seed is SEED + draw_index
SCHEMA = "sg13g2-bandgap/seed-parity-readout/1"
CSV_HEADER = ["family", "device", "param", "value"]
EXIT_BAD_INPUT = 3  # compare: an input that is not a readable read-out CSV (1 means "values differ")
RUN_ID_ECHO = "echo readout_run_id "  # ngspice prints "readout_run_id <id>" into that run's log
RUN_ID_RE = re.compile(r"^readout_run_id ([0-9a-f]{32})\s*$", re.M)

# PDK wrapper subckt -> (inner instance, family, mismatch parameters). Sources:
# sg13g2_moshv_mod_mismatch.lib (Nsg13_hv_*: w, l, delvto, factuo),
# sg13g2_hbt_mod_mismatch.lib (Qnpn13G2: area = qarea),
# resistors_mod_mismatch.lib (NR1 in rppd/rhigh: nsmm_rsh, nsmm_w, nsmm_l).
WRAPPERS = {
    "sg13_hv_nmos": ("Nsg13_hv_nmos", "mos", ("w", "l", "delvto", "factuo")),
    "sg13_hv_pmos": ("Nsg13_hv_pmos", "mos", ("w", "l", "delvto", "factuo")),
    "npn13g2": ("Qnpn13G2", "hbt", ("area",)),
    "rppd": ("NR1", "res", ("nsmm_rsh", "nsmm_w", "nsmm_l")),
    "rhigh": ("NR1", "res", ("nsmm_rsh", "nsmm_w", "nsmm_l")),
}

READOUT_BEGIN = ("* ---- mismatch read-out (issue #967): appended by "
                 "sim/closed-loop-vref-mc/seed-parity/gen_readout_deck.py ----")
# What the `version` command prints: the banner between two lines of six asterisks.
BANNER_RE = re.compile(r"^\*{6}\n\*\* (ngspice-\d+\S*) :.*\n(?:\*\*.*\n)*?\*{6}$", re.M)
ROW_RE = re.compile(r"^@([a-z0-9_.]+)\[([a-z0-9_]+)\] = (-?\d+\.\d+e[+-]\d+)\s*$", re.M)
# The campaign template's three-line provenance header (draw = seed rule included).
HEADER_RE = re.compile(r"^\* Generated for: point=(\S+) mode=(\S+)\n"
                       r"^\* corner=\S+ temp=\S+C vdd=\S+V draw=(\d+)\n"
                       r"^\* rndseed=(\d+)$", re.M)


def deck_header(deck: str) -> tuple[str, str, int, int]:
    """(point, mismatch mode, draw index, seed) from a campaign deck's header."""
    m = HEADER_RE.search(deck)
    if not m:
        raise SystemExit("read-out: the deck does not carry the campaign template's provenance header")
    return m.group(1), m.group(2), int(m.group(3)), int(m.group(4))


# ----------------------------------------------------------------- the deck

def split_deck(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """Card lines outside any .subckt, and each .subckt NAME -> its card lines.
    Comments and dot-cards dropped; names lowercased."""
    top, defs, stack = [], {}, []
    for raw in text.splitlines():
        s = raw.strip()
        low = s.lower()
        if low.startswith(".subckt"):
            stack.append((s.split()[1].lower(), []))
        elif low.startswith(".ends"):
            if not stack:
                raise SystemExit("read-out: .ends without .subckt in the deck")
            name, body = stack.pop()
            defs[name] = body
        elif stack:
            stack[-1][1].append(s)
        else:
            top.append(s)
    if stack:
        raise SystemExit("read-out: unbalanced .subckt/.ends in the deck")

    def keep(lines: list[str]) -> list[str]:
        return [s for s in lines if s and not s.startswith(("*", "."))]
    return keep(top), {name: keep(body) for name, body in defs.items()}


def mismatch_devices(deck: str) -> list[tuple[str, str, tuple[str, ...]]]:
    """(family, ngspice instance name, parameters) for every mismatch-bearing
    instance of a rendered deck, in deck order. A wrapper this table does not
    know is an error, never a silently unread device."""
    top, defs = split_deck(deck)
    known = {k.lower(): v for k, v in WRAPPERS.items()}
    out: list[tuple[str, str, tuple[str, ...]]] = []

    def walk(lines: list[str], path: list[str]) -> None:
        for s in lines:
            if s[0] not in "xX":
                continue
            tokens = s.split()
            name = tokens[0].lower()
            model = next((t.lower() for t in tokens[1:] if t.lower() in known or t.lower() in defs), None)
            if model is None:
                raise SystemExit(f"read-out: {s!r} calls neither a known PDK wrapper nor a deck subckt")
            if model in known:
                inner, family, params = known[model]
                out.append((family, f"{inner[0].lower()}." + ".".join(path + [name, inner.lower()]), params))
            else:
                walk(defs[model], path + [name])

    walk(top, [])
    return out


def readout_block(devices: list[tuple[str, str, tuple[str, ...]]], run_id: str) -> list[str]:
    lines = [READOUT_BEGIN,
             "* Everything above is the campaign deck, unchanged. The commands below only print",
             "* the instance parameters the parse-time agauss()/gauss() draws landed on; numdgt is",
             "* set here, after the campaign's own prints, so those keep their recorded form.",
             "* The echo ties this run's log to this deck; version makes the engine that runs it",
             "* name itself there.",
             RUN_ID_ECHO + run_id,
             "version",
             "set numdgt=17"]
    lines += ["print " + " ".join(f"@{device}[{p}]" for p in params) for _f, device, params in devices]
    return lines


def append_readout(deck: str, devices: list[tuple[str, str, tuple[str, ...]]], run_id: str) -> str:
    if deck.count("\n.control") != 1 or deck.count("\n.endc") != 1:
        raise SystemExit("read-out: the campaign deck must carry exactly one .control/.endc pair")
    i = deck.rfind("\n.endc") + 1
    return deck[:i] + "\n".join(readout_block(devices, run_id)) + "\n" + deck[i:]


def campaign_part(readout_deck: str) -> str:
    """The rendered campaign deck out of a read-out deck: exactly the read-out
    block removed, whatever follows the .control block in the template."""
    marker = "\n" + READOUT_BEGIN + "\n"
    if readout_deck.count(marker) != 1:
        raise SystemExit("read-out: deck does not carry exactly one read-out block")
    i = readout_deck.index(marker) + 1
    j = readout_deck.rfind("\n.endc") + 1
    for line in readout_deck[i:j].splitlines():
        if line != "version" and not line.startswith(("*", RUN_ID_ECHO, "set numdgt=", "print @")):
            raise SystemExit(f"read-out: unexpected line inside the read-out block: {line!r}")
    return readout_deck[:i] + readout_deck[j:]


def canonical_deck_sha256(template: str, ctx: dict, point: str, draw: int) -> str:
    """sha256 of the campaign deck rendered with fixed placeholders where the
    template takes a host path or the DUT-sha comment: the same template, seed
    record and widths hash the same on every platform. Substituting at the
    template's own tokens leaves the deck's literal text alone, whatever the
    install path happens to spell."""
    canonical = {**ctx, "pdk_root": "${PDK_ROOT}", "osdi_dir": "${OSDI_DIR}", "dut_sha": "${DUT_GIT_SHA}"}
    return sha256_text(vm.render_deck(template, canonical, point, draw))


# ------------------------------------------------------------- provenance

def sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def git(*args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return r.stdout.strip()


def dut_sha_of(seed_csv: Path) -> str:
    """run_klt_sim.sh's DUT_SHA string (the deck header's provenance comment)."""
    def last(rel: str) -> str:
        return git("log", "-1", "--format=%h", "--", rel) or "unknown"
    return (f"core={last('design/netlist/bandgap_core.spice')} "
            f"amp={last('design/netlist/bandgap_amp.spice')} "
            f"startup={last(STARTUP_NETLIST)} "
            f"seeds={seed_csv.name}@{last(os.path.relpath(seed_csv, REPO_ROOT))}")


def lib_chain(models_dir: Path, deck: str) -> dict[str, str]:
    """sha256 of every model library the deck's .lib cards reach, following their
    .include lines (bare sibling filenames): the PDK text the draw was parsed from.
    A path may be quoted and then hold spaces. A card that cannot be parsed or a
    library that cannot be read is an error: a partial inventory would leave
    nothing to compare the models against."""
    path_token = r'''(?:"([^"\n]+)"|'([^'\n]+)'|([^"'\s]+))'''
    todo = []
    for card in re.findall(r"^[ \t]*\.lib\b.*$", deck, re.M | re.I):
        m = re.fullmatch(rf"\s*\.lib\s+{path_token}\s+\S+\s*", card, re.I)
        if not m:
            raise SystemExit(f"read-out: incomplete library inventory: cannot parse {card!r}")
        todo.append(Path(next(filter(None, m.groups()))))
    seen: dict[str, str] = {}
    while todo:
        path = todo.pop()
        if path.name in seen:
            continue
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise SystemExit(f"read-out: incomplete library inventory: cannot read {path}: "
                             f"{exc.strerror}") from exc
        seen[path.name] = hashlib.sha256(data).hexdigest()
        includes = re.findall(rf"^[ \t]*\.include[ \t]+{path_token}", data.decode(errors="replace"),
                              re.M | re.I)
        todo += [models_dir / next(filter(None, groups)) for groups in includes]
    return dict(sorted(seen.items()))


def fetched_version(pdk_root: Path, variant: str) -> str | None:
    """The installed revision from the fetch script's .fetched-version marker:
    the variant's own, else the install root's, else None."""
    for marker in (pdk_root / variant / ".fetched-version", pdk_root / ".fetched-version"):
        if marker.is_file():
            return marker.read_text().strip()
    return None


def osdi_version(path: Path) -> str | None:
    """The OSDI interface version a compiled model exports, or None if it cannot be read."""
    import ctypes
    try:
        lib = ctypes.CDLL(str(path))
        major = ctypes.c_uint32.in_dll(lib, "OSDI_VERSION_MAJOR").value
        minor = ctypes.c_uint32.in_dll(lib, "OSDI_VERSION_MINOR").value
    except (OSError, AttributeError, ValueError):
        return None
    return f"{major}.{minor}"


def osdi_models(deck: str) -> dict[str, dict]:
    out = {}
    for name in re.findall(r"^pre_osdi\s+(\S+)", deck, re.M):
        path = Path(name)
        out[path.name] = {"sha256": sha256_file(path), "osdi_version": osdi_version(path)}
    return out


def engine_of(log: str) -> dict[str, str]:
    """The engine that ran the deck, from the banner its own `version` command
    printed into the log. A separate `ngspice -v` could be another executable."""
    found = list(BANNER_RE.finditer(log))
    if len(found) != 1:
        raise SystemExit(f"read-out: the log carries {len(found)} ngspice version banners, not one")
    return {"name": "ngspice", "version": found[0].group(1), "banner": found[0].group(0)}


def relpath(path: Path) -> str:
    return os.path.relpath(path, REPO_ROOT) if path.is_relative_to(REPO_ROOT) else str(path)


# ------------------------------------------------------------------ render

def cmd_render(a: argparse.Namespace) -> None:
    if not a.pdk_root:
        raise SystemExit("render: --pdk-root or $PDK_ROOT must name the PDK install")
    if a.draw < 0:
        raise SystemExit("render: --draw must be >= 0")
    pdk_root = a.pdk_root.rstrip("/")
    osdi_dir = (a.osdi_dir or os.environ.get("SG13G2_OSDI_DIR")
                or f"{pdk_root}/{a.pdk}/libs.tech/ngspice/osdi").rstrip("/")
    if re.search(r"\s", osdi_dir):
        raise SystemExit(f"render: the OSDI directory {osdi_dir!r} holds whitespace, which ngspice's "
                         "pre_osdi cannot load -- set SG13G2_OSDI_DIR or --osdi-dir to a path without it")
    seed_csv = Path(a.seed_csv or newest_seed_csv(REPO_ROOT / "sim"))
    msense_w = a.msense_w or read_msense_width(REPO_ROOT / STARTUP_NETLIST)
    dut_sha = a.dut_sha or dut_sha_of(seed_csv)
    provenance = Path(a.provenance or str(Path(a.output).with_suffix("")) + ".provenance.json")
    template = Path(a.template).resolve()
    if not template.is_file():
        raise SystemExit(f"render: template {template} does not exist")
    if not seed_csv.is_file():
        raise SystemExit(f"render: seed record {seed_csv} does not exist")
    hbt_mos_res = vm.sections(a.point)
    ctx = {"seeds": load_seeds(seed_csv), "seed_csv": str(seed_csv), "seed": a.seed, "pdk": a.pdk,
           "pdk_root": pdk_root, "osdi_dir": osdi_dir, "msense_w": msense_w, "dut_sha": dut_sha}
    deck = vm.render_deck(template.read_text(), ctx, a.point, a.draw)
    devices = mismatch_devices(deck)
    run_id = uuid.uuid4().hex
    readout_deck = append_readout(deck, devices, run_id)
    libs_sha256 = lib_chain(Path(pdk_root) / a.pdk / "libs.tech/ngspice/models", deck)
    Path(a.output).write_text(readout_deck)

    pinned = json.loads((REPO_ROOT / "sim/pdk.json").read_text()).get("release_tag")
    meta = {
        "schema": SCHEMA,
        "run_id": run_id,
        "point": a.point,
        "mismatch_mode": vm.MODE_OF[a.point],
        "draw_index": a.draw,
        "seed": a.seed + a.draw,
        "sections": {"hbt": hbt_mos_res[0], "mos": hbt_mos_res[1], "res": hbt_mos_res[2]},
        "temp_c": vm.TEMP_OF[a.point],
        "vdd_v": vm.VDD,
        "deck": {
            "tree": a.deck_tree or (git("rev-parse", "--short", "HEAD")
                                    if a.deck_tree is None and template == LIVE_TEMPLATE else None),
            "rendered_by": git("rev-parse", "--short", "HEAD"),
            "template": relpath(template),
            "template_sha256": sha256_file(template),
            "seed_csv": relpath(seed_csv),
            "seed_csv_sha256": sha256_file(seed_csv),
            "msense_w": msense_w,
            "campaign_deck_sha256": canonical_deck_sha256(template.read_text(), ctx, a.point, a.draw),
            "readout_deck_sha256": sha256_text(readout_deck),
            "n_devices": {f: sum(1 for fam, _, _ in devices if fam == f) for f in ("mos", "hbt", "res")},
            "n_values": sum(len(p) for _, _, p in devices),
        },
        "pdk": {"root": pdk_root, "variant": a.pdk,
                "fetched_version": fetched_version(Path(pdk_root), a.pdk),
                "pinned_release_tag": pinned,
                "libs_sha256": libs_sha256},
        "osdi": {"dir": osdi_dir, "models": osdi_models(deck)},
    }
    provenance.write_text(json.dumps(meta, indent=2) + "\n")
    print(f"render: {a.output} ({meta['deck']['n_devices']}, {meta['deck']['n_values']} values); "
          f"provenance {provenance}")


# ------------------------------------------------------------------- parse

class _Log:
    """The one Results method vref_mc_klt.parse_draw reads: a unit's text, ran ok."""

    def __init__(self, text: str) -> None:
        self.text = text

    def unit(self, _uid: str) -> tuple[str, bool]:
        return self.text, True


def op_values(log: str, point: str, draw: int) -> dict:
    """The campaign's six prints and PASS/FAIL by the draws CSV's own rules
    (vref_mc_klt.parse_draw + closed_loop_ok)."""
    g = vm.parse_draw(_Log(log), point, draw)
    op = {k: g[k] for k in ("fb", "sns1", "sns2", "vref", "det", "i_mkfb")}
    op["status"] = "PASS" if g["ok"] and vm.closed_loop_ok(g) else "FAIL"
    return op


def read_text(path: str, what: str) -> str:
    try:
        return Path(path).read_text(errors="replace")
    except OSError as exc:
        raise SystemExit(f"read-out: cannot read the {what} {path}: {exc.strerror}") from exc


def cmd_parse(a: argparse.Namespace) -> None:
    deck_text = read_text(a.deck, "deck")
    meta = json.loads(read_text(a.provenance, "provenance"))
    if sha256_text(deck_text) != meta.get("deck", {}).get("readout_deck_sha256"):
        raise SystemExit(f"read-out: {a.deck} is not the deck {a.provenance} describes")
    campaign = campaign_part(deck_text)
    header = deck_header(campaign)
    stated = (meta["point"], meta["mismatch_mode"], meta["draw_index"], meta["seed"])
    if header != stated:
        raise SystemExit(f"read-out: deck {a.deck} is {header} but {a.provenance} describes {stated}")
    log = read_text(a.log, "log")
    if RUN_ID_RE.findall(log) != [meta.get("run_id")]:
        raise SystemExit(f"read-out: {a.log} is not the log of the run {a.provenance} describes "
                         f"(run identifier {meta.get('run_id')} expected exactly once)")
    devices = mismatch_devices(campaign)
    expected = [(d, p) for _, d, params in devices for p in params]
    found = [(m.group(1), m.group(2)) for m in ROW_RE.finditer(log)]
    if found != expected:
        missing = [f"{d}[{p}]" for d, p in expected if (d, p) not in found]
        extra = [f"{d}[{p}]" for d, p in found if (d, p) not in expected]
        raise SystemExit(f"read-out: the log does not carry the deck's {len(expected)} values: "
                        f"{len(missing)} missing (first {missing[:3]}), "
                        f"{len(extra)} unexpected ({extra[:3]})")
    values = {(m.group(1), m.group(2)): m.group(3) for m in ROW_RE.finditer(log)}
    engine = engine_of(log)
    meta["timestamp"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta["engine"] = engine
    meta["platform"] = {"system": platform.system(), "release": platform.release(),
                        "machine": platform.machine(), "node": platform.node()}
    meta["op"] = op_values(log, meta["point"], meta["draw_index"])
    with Path(a.csv).open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(CSV_HEADER)
        w.writerows([fam, d, p, values[(d, p)]] for fam, d, params in devices for p in params)
    Path(a.provenance).write_text(json.dumps(meta, indent=2) + "\n")
    print(f"RESULT point={meta['point']} draw={meta['draw_index']} seed={meta['seed']} "
          f"status={meta['op']['status']} vref_v={meta['op']['vref']} "
          f"deck_sha256={meta['deck']['campaign_deck_sha256'][:12]} "
          f"engine={meta['engine']['version']} n_values={len(expected)}")


# ----------------------------------------------------------------- compare

def load_readout(path: str) -> dict[tuple[str, str], tuple[str, float]]:
    """(device, param) -> (family, value), refusing anything but a read-out CSV."""
    with open(path, newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header != CSV_HEADER:
            raise SystemExit(f"compare: {path} is not a read-out CSV (header {header})")
        out = {}
        for row in reader:
            if len(row) != len(CSV_HEADER):
                raise SystemExit(f"compare: {path} line {reader.line_num} has {len(row)} fields, "
                                 f"not {len(CSV_HEADER)}")
            family, device, param, value = row
            key = (device, param)
            if key in out:
                raise SystemExit(f"compare: {path} repeats {device}[{param}]")
            out[key] = (family, float(value))
    if not out:
        raise SystemExit(f"compare: {path} holds no values")
    return out


def compare(a_path: str, b_path: str, rtol: float, show: int) -> tuple[int, str]:
    """(exit code, report): 0 same within rtol, 1 values differ, 2 not comparable.
    Invalid input raises; main() turns that into EXIT_BAD_INPUT."""
    a, b = load_readout(a_path), load_readout(b_path)
    only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    lines = [f"compare: A={a_path} B={b_path} rtol={rtol:g}",
             f"values: {len(a)} in A, {len(b)} in B, {len(set(a) & set(b))} joined, "
             f"{len(only_a)} only in A, {len(only_b)} only in B"]

    def fmt(keys: list[tuple[str, str]]) -> list[str]:
        return [f"{d}[{p}]" for d, p in keys[:show]]
    if only_a or only_b:
        lines += [f"  only in A: {fmt(only_a)}", f"  only in B: {fmt(only_b)}",
                  "verdict: NOT COMPARABLE (the two decks do not carry the same (device, parameter) set)"]
        return 2, "\n".join(lines)
    differing = []  # (device, param, a, b, |a-b|, rel)
    stats: dict[str, list] = {}  # family -> [n, n_differing, max|a-b|, max rel]
    for key, (family, x) in a.items():
        y = b[key][1]
        adiff = abs(x - y)
        rdiff = adiff / max(abs(x), abs(y)) if (x or y) else 0.0
        st = stats.setdefault(family, [0, 0, 0.0, 0.0])
        st[0] += 1
        st[2], st[3] = max(st[2], adiff), max(st[3], rdiff)
        if not math.isclose(x, y, rel_tol=rtol, abs_tol=0.0):
            differing.append((key[0], key[1], x, y, adiff, rdiff))
            st[1] += 1
    lines.append(f"within rtol: {len(a) - len(differing)}/{len(a)}   differing: {len(differing)}")
    lines.append("family      n  differing      max|A-B|         max rel")
    for family in sorted(stats):
        n, nd, ma, mr = stats[family]
        lines.append(f"{family:<8} {n:>5} {nd:>10}   {ma:.6e}   {mr:.6e}")
    lines += [f"  {d}[{p}]: A={x:.10e} B={y:.10e} |A-B|={ad:.3e} rel={rd:.3e}"
              for d, p, x, y, ad, rd in differing[:show]]
    if len(differing) > show:
        lines.append(f"  ... {len(differing) - show} more")
    lines.append(f"verdict: {'DIFFER' if differing else 'SAME'}")
    return (1 if differing else 0), "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("render", help="campaign deck + read-out block for one draw")
    r.add_argument("point", choices=vm.POINTS)
    r.add_argument("--draw", type=int, required=True)
    r.add_argument("-o", "--output", required=True, help="the read-out deck to write")
    r.add_argument("--provenance", help="JSON to start (default: <output stem>.provenance.json)")
    r.add_argument("--template", default=str(LIVE_TEMPLATE), help="campaign deck template")
    r.add_argument("--deck-tree", help="git tree the template comes from, recorded verbatim "
                   "(default: HEAD for the live template, else none)")
    r.add_argument("--seed", type=int, default=SEED)
    r.add_argument("--seed-csv", help="default: sim/closed-loop-startup's newest committed record")
    r.add_argument("--msense-w", help="default: XMSENSE's w= in the startup netlist")
    r.add_argument("--dut-sha", help="default: run_klt_sim.sh's DUT_SHA string")
    r.add_argument("--pdk", default=os.environ.get("PDK", "ihp-sg13g2"))
    r.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"))
    r.add_argument("--osdi-dir",
                   help="default: $SG13G2_OSDI_DIR, else <pdk-root>/<pdk>/libs.tech/ngspice/osdi")
    r.set_defaults(fn=cmd_render)

    p = sub.add_parser("parse", help="ngspice log -> read-out CSV + completed provenance")
    p.add_argument("--deck", required=True)
    p.add_argument("--log", required=True)
    p.add_argument("--provenance", required=True, help="the JSON render started")
    p.add_argument("--csv", required=True)
    p.set_defaults(fn=cmd_parse)

    c = sub.add_parser("compare", help="two read-out CSVs on (device, parameter)")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--rtol", type=float, default=1e-12, help="relative tolerance per value")
    c.add_argument("--show", type=int, default=10, help="differing values to list")
    c.set_defaults(fn=compare)

    a = ap.parse_args(argv)
    if a.cmd == "compare":
        try:
            code, text = compare(a.a, a.b, a.rtol, a.show)
        except (SystemExit, OSError, ValueError, TypeError, csv.Error) as exc:
            print(f"compare: invalid input: {exc}", file=sys.stderr)
            return EXIT_BAD_INPUT
        print(text)
        return code
    a.fn(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
