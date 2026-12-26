#!/usr/bin/env python3
"""Generate a PEX netlist body for `bandgap_core` from its committed extraction.

Issue #278 (the remainder of #275). The five PEX experiments carried a
hand-transcribed copy of the extraction in each `.spice.tmpl`. #272's
trim-bearing re-extraction made that untenable (255 `rppd` ladder units, 533
wire resistors, 255 ground caps, 44 coupling caps instead of 9/7/9), and #275
says in as many words that the body must be *generated*. This is that
generator, for the `bandgap_core` cell. It is a pure text transform over two
committed files -- `layout/bandgap_core/bandgap_core.pex.spice` and
`design/netlist/bandgap_core.spice` -- needing no `klt`, ngspice or PDK.

It builds on `dump_pex_wire_parasitics.py` (which separates device cards from
wire parasitics) and handles the three traps #275 names:

1. **Hub tags are read off the cards, never assumed.** Every device terminal
   keeps the exact per-device hub node (`VREF__t0`, `SNS2__t2`, ...) its own
   extracted card carries, so a renumbering on re-extraction flows through
   with no template edit. Nothing here hard-codes a tag.
2. **The merged tap net is renamed to a legal node.** `klt extract` names the
   net the metal straps short together `T001|T003|...|T127|TN0`; `|` is not a
   legal ngspice node character. The group is renamed to its `tn0` member (the
   ladder's own input node in the schematic) -- in node names, hub names and
   instance names alike.
3. **Ladder units get the schematic's own `XRU<n>` names** (the instance names
   D2 keys on -- see `sim/harness/README.md` "D2 and the mask option"). The
   extraction names them `X$7`, `X$8`, ...; the mapping is derived from the
   `t001`-`t254` labels on their hub nodes. Within a tap-shorted group the
   assignment is a *permutation* (see "Permutation" below).

Other conversions, each one the same convention the existing templates apply:

* `M$n ... pfet L= W= AS= ...` becomes an `sg13_hv_pmos` subcircuit call named
  after the schematic's own `XM<leg>` by matching (drain net, W) against
  `design/netlist/bandgap_core.spice`. The extraction's `nd=vdd ns=<leg>`
  convention is the reverse of the schematic's `d=<leg> s=vdd`; PSP103 is
  symmetric under that exchange for AS=AD, PS=PD (true of every leg).
* `X$n ... rppd r= L= W=` becomes `X<name> a b bulk rppd w= l= m=1 b=0`. The
  card's own `r=` estimate is dropped: it is klt's `rsh*l/w` first-order
  figure, and the PDK subcircuit computes the real value (see the PEX
  experiments' READMEs). A standalone resistor's `l=` is the schematic's
  own, not the card's `L=`: the card is matched to its schematic `XR` by
  (model, W, terminal nets) and its `L` must sit within
  `RES_BEND_ALLOWANCE` of the schematic `l` ("Folded resistors" below).
* `XQ*` bipolars are NOT extracted -- klt's deck does not extract them yet --
  so they are spliced verbatim from the design netlist, on bare net names.
* Hub resistor legs that no device terminal references are dropped and
  counted in the output header rather than silently ignored.

Permutation
-----------
All 255 ladder units are geometrically identical. Where a ladder tap is
shorted into the merged net, a non-merged tap `tN` that sits between two
merged taps (e.g. `t002`, between `t001` and `t003`) is adjacent to two units,
and which of them is `XRU<N>` and which `XRU<N+1>` is not recoverable from the
extraction -- the two units are indistinguishable by construction. The
generator assigns them by a deterministic matching (extraction order). That is
electrically exact and D2-equivalent (D2 compares the instance set and device
parameters, not which of two identical resistors carries which name) but it is
a permutation, not a read-off, and the output header says so with the count.
`--check` (and the test) verify the assignment is a valid chain: every
`XRU<n>` b-terminal lands on the same net as `XRU<n+1>`'s a-terminal.

Folded resistors
----------------
Every folded resistor is drawn in the PDK's serpentine convention (#907) and
sized to the PDK's compact model, while its schematic card states a rounded
`l`. The DR-0018 pin (klayout-tools 0.10.9) carries the curated deck's bend
model (klayout-tools#9428, absent from the 0.8.0 pin DR-0016 named, which
valued a serpentine as a straight bar of area / W), so the extracted `L` now
sits within 0.1 % of the schematic's `l`: on the committed `bandgap_top`
extraction R1 reads `L=37.224595U` against `l=37.2u` (+0.07 %), R2
`82.743243U` against `82.7u` (+0.05 %) and RPU `1410.032973U` against
`1411.3u` (-0.09 %). The residual is the deck's generic bend term against
the PDK model's own, and it is not exact, so these cards are keyed like the
MOS legs -- (model, W, terminal nets), L not keyed -- and emitted at the
schematic's `l`, the length the layout was drawn to and the length the PDK
subcircuit values. The extracted `L` is still checked: a card whose `L` is
further than `RES_BEND_ALLOWANCE` from the schematic's `l` fails generation,
so a real length disagreement cannot hide behind the allowance. The ladder
units are untouched -- they are named by tap topology and their straight
3.43 u segments extract exactly.

`bandgap_top` (issue #278's remaining half) is the second cell. It adds, on
top of the same ladder/tap machinery:

* **Three subcircuits flattened.** `design/netlist/bandgap_top.spice` holds
  `bandgap_core`, `bandgap_amp` and `bandgap_startup`; the extraction is one
  flat deck for the assembled block, so the design inventory is flattened
  through the file's own `Xx1`/`Xx2`/`Xx3` instantiation lines before names
  are matched.
* **MOS matching by (gate, non-rail terminal set, model, W).** With the amp
  and startup devices in the pool, the core cell's (source-leg, W) key is no
  longer unique -- XM1 and XMSENSE are both sns1 10 u devices, distinguished
  only by which terminal of the pair is the gate. The key is D/S-order
  agnostic, which is also what makes the extractor's occasional drain/source
  reversal harmless (PSP103 is symmetric for AS=AD, PS=PD, true of every
  device here).
* **Merged label nets.** The top extraction reports `FB|OUT`, `IN_N|SNS1`
  and `IN_P|SNS2` as merged labels (the layout ties bandgap_amp's
  `out`/`in_n`/`in_p` pins onto the core/startup's `fb`/`sns1`/`sns2` nets --
  `layout/README.md` documents the derivation). They are renamed to the
  schematic names `fb`/`sns1`/`sns2`, the same convention the hand templates
  applied.
* **The XMKFB drain split.** Every closed-loop bench probes (or keeps, for
  topology parity) the startup circuit's contribution to the shared fb node
  through a 0 V ammeter in series with XMKFB's own drain terminal and its
  wire-parasitic hub leg, so the measured current is upstream of that leg's
  IR drop. The generator emits that split (`i_mkfb_probe` + `Vmkfb`) with
  the sign convention the hand templates established: + on the fb/net side,
  - on the device-drain side, so positive i(Vmkfb) is current flowing from
  fb into the device.

Usage:

    python3 sim/tools/gen_pex_netlist_body.py                    # core, stdout
    python3 sim/tools/gen_pex_netlist_body.py --cell top        # top, stdout
    python3 sim/tools/gen_pex_netlist_body.py -o body.inc
    python3 sim/tools/gen_pex_netlist_body.py --check           # verify only
    python3 sim/tools/gen_pex_netlist_body.py --sources-out src.json -o body.inc

`--sources-out` (issue #309) writes the repo-relative path and sha256 of every
file the body was generated from (the extraction, the design netlist, and any
`--bind` extras for benches that splice further blocks). The bytes hashed are
the bytes read for generation, and the files are re-hashed afterwards; a source
that changes mid-generation fails the run. Hand the JSON to
`sim/harness/klt_sim_evidence.py --extraction-sources` so the record binds the
extraction it consumed.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness"))
import dump_pex_wire_parasitics as dpw  # noqa: E402
import extraction_binding as xb  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PEX = REPO_ROOT / "layout" / "bandgap_core" / "bandgap_core.pex.spice"
DEFAULT_DESIGN = REPO_ROOT / "design" / "netlist" / "bandgap_core.spice"
TOP_PEX = REPO_ROOT / "layout" / "bandgap_top" / "bandgap_top.pex.spice"
TOP_DESIGN = REPO_ROOT / "design" / "netlist" / "bandgap_top.spice"

#: Merged label nets in the top extraction that are NOT the tap strap: the
#: layout ties bandgap_amp's `out`/`in_n`/`in_p` pins directly onto the
#: core/startup `fb`/`sns1`/`sns2` nets (design/netlist/bandgap_top.spice's
#: own `Xx2 sns2 sns1 vss fb vdd bandgap_amp` instance line; the derivation
#: is documented in layout/README.md). Renamed to the schematic names, the
#: same convention the hand templates established (issue #186's guidance).
TOP_LABEL_ALIASES = {
    "fb|out": "fb",
    "in_n|sns1": "sns1",
    "in_p|sns2": "sns2",
}

MODEL = {"pfet": "sg13_hv_pmos", "nfet": "sg13_hv_nmos"}
LADDER_UNITS = 255
HUB_RE = re.compile(r"^(?P<net>.+?)__t(?P<n>\d+)$", re.IGNORECASE)
TAP_RE = re.compile(r"^t(\d{3})$")

#: How far a folded resistor's extracted `L` may sit from the schematic's
#: `l` and still be emitted at the schematic's length. The bend-aware deck
#: of the DR-0018 pin reads each serpentine within 0.1 % of its card --
#: measured on the committed bandgap_top extraction at 0.07 % on R1, 0.05 %
#: on R2 and 0.09 % on RPU -- but not exactly (its generic bend term is not
#: the PDK model's own). 0.2 % is the next round number above the worst
#: measured residual with margin; it is the same design tolerance the three
#: SG13G2 `lvs_request.json` files declare as `options.parameter_tolerance`
#: (test_gen_pex_netlist_body.py holds the two equal), and it is far inside
#: the resistor's own process spread. Anything further is a real
#: disagreement between the drawn resistor and its schematic card and fails.
#: The fraction is `klt lvs`'s: |a - b| / max(|a|, |b|).
RES_BEND_ALLOWANCE = 0.002

_LEN_RE = re.compile(r"^([0-9.]+)(f|p|n|u|m|k|meg)$", re.IGNORECASE)
#: SPICE length suffix -> micrometres. A suffix is required: a bare number is
#: metres in SPICE, which neither the extraction nor the schematic writes.
_SUFFIX_UM = {"f": 1e-9, "p": 1e-6, "n": 1e-3, "u": 1.0, "m": 1e3, "k": 1e9, "meg": 1e12}


class GenerationError(Exception):
    """The extraction does not have the shape this generator knows."""


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------


def _params(tokens: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for tok in tokens:
        if "=" in tok:
            key, _, val = tok.partition("=")
            out[key.lower()] = val.lower()
    return out


def _split_hub(node: str) -> tuple[str, str]:
    """`T030__t1` -> (`t030`, `__t1`); a bare net -> (net, '')."""
    m = HUB_RE.match(node)
    if m:
        return m.group("net").lower(), f"__t{m.group('n')}"
    return node.lower(), ""


def _len_um(value: str) -> float:
    """`82.7u` -> 82.7; `150n` -> 0.15 (a SPICE length, in micrometres)."""
    m = _LEN_RE.match(value)
    if not m:
        raise GenerationError(f"not a SPICE length: {value!r}")
    return float(m.group(1)) * _SUFFIX_UM[m.group(2).lower()]


def _device_cards(pex_text: str) -> list[list[str]]:
    cards = []
    for card in dpw.dump(pex_text, devices=True, wires=False).splitlines():
        cards.append(card.split())
    return cards


def _wire_cards(pex_text: str) -> list[list[str]]:
    return [c.split() for c in dpw.dump(pex_text, devices=False, wires=True).splitlines()]


def _tap_groups(pex_text: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    """Map every `a|b|c` merged-net name found in the extraction to a legal alias.

    The alias is the group's `tn0` member when it has one (the ladder input,
    which is what the schematic calls the shorted node), the `extra` table's
    schematic name when one is declared for the group (the top cell's merged
    label nets), otherwise the members joined with `_`.
    """
    groups: dict[str, str] = dict(extra or {})
    for token in set(re.findall(r"[A-Za-z0-9$]+(?:\|[A-Za-z0-9$]+)+", pex_text)):
        members = token.lower().split("|")
        if token.lower() in groups:
            continue
        groups[token.lower()] = "tn0" if "tn0" in members else "_".join(members)
    return groups


def _apply_aliases(text: str, groups: dict[str, str]) -> str:
    for group, alias in sorted(groups.items(), key=lambda kv: -len(kv[0])):
        text = text.replace(group, alias)
        text = text.replace(group.replace("|", "_"), alias)
    return text


# --------------------------------------------------------------------------
# Design netlist (for names the extraction does not carry)
# --------------------------------------------------------------------------


def _res_key(model: str, w: str, a: str, b: str, groups: dict[str, str]) -> tuple:
    """`(model, W, terminal-net set)` of a resistor card, hub tags and merged
    labels resolved; terminal-order agnostic like the MOS key."""
    return (
        model.lower(),
        w,
        frozenset(_split_hub(_apply_aliases(t.lower(), groups))[0] for t in (a, b)),
    )


def _design(design_text: str, groups: dict[str, str] | None = None) -> dict:
    groups = groups or {}
    top = design_text.split(".subckt bandgap_trim", 1)[0]
    mos: dict[tuple[str, str], list[str]] = {}
    res: dict[tuple, list[tuple[str, str]]] = {}
    bipolars: list[str] = []
    for line in top.splitlines():
        tok = line.split()
        if not tok or line.startswith(("*", ".")):
            continue
        name = tok[0]
        p = _params(tok[1:])
        if name.upper().startswith("XM"):
            mos.setdefault((tok[1].lower(), p["w"]), []).append(name)
        elif name.upper().startswith("XR") and "rppd" in line:
            res.setdefault(_res_key(tok[4], p["w"], tok[1], tok[2], groups), []).append(
                (name, p["l"])
            )
        elif name.upper().startswith("XQ"):
            bipolars.append(line.strip())
    return {"mos": mos, "res": res, "bipolars": bipolars}


#: The top cell's subckt instantiations (design/netlist/bandgap_top.spice):
#: formal pin position -> the top-level net that pin is tied to. Extraction
#: nets are flat across the assembled block, so the design inventory has to
#: be flattened through exactly these lines before any name matching.
_TOP_SUBCKT_PINS = {
    "bandgap_core": ["vdd", "vss", "fb", "sns1", "sns2", "vref"],
    "bandgap_amp": ["in_p", "in_n", "vss", "out", "vdd"],
    "bandgap_startup": ["vdd", "vss", "sns1", "fb"],
}


def _flatten_top(design_text: str) -> tuple[list[str], list[str]]:
    """Flatten the top design's three subckts into extraction-shaped cards.

    Returns `(device_lines, bipolar_lines)` on top-level nets: XM/XR cards
    with every formal pin replaced by the net its `Xx<n>` instance line ties
    it to (internal nets keep their own names), plus the XQ cards (their
    nets are all top-level once bandgap_core is flattened). The
    `bandgap_trim` subckt is skipped -- the extraction realises code 128 as
    mask metal and carries no XXTRIM.
    """
    lines = design_text.splitlines()

    # The three instantiation lines (`Xx1 vdd vss fb sns1 sns2 vref
    # bandgap_core`, ...), each tying its subckt's formal pins to top-level
    # nets.
    instances: dict[str, list[str]] = {}
    for line in lines:
        tok = line.split()
        if len(tok) >= 2 and tok[-1] in _TOP_SUBCKT_PINS:
            instances[tok[-1]] = tok[1:-1]

    out_devices: list[str] = []
    out_bipolars: list[str] = []
    inside: str | None = None
    for line in lines:
        tok = line.split()
        if not tok or line.startswith("*"):
            continue
        low = tok[0].lower()
        if low == ".subckt":
            inside = tok[1] if tok[1] in _TOP_SUBCKT_PINS else None
            continue
        if low == ".ends":
            inside = None
            continue
        if inside is None or not low.startswith(("xm", "xr", "xq")):
            continue
        pinmap = dict(zip(_TOP_SUBCKT_PINS[inside], instances[inside]))
        nterm = 4 if low.startswith("xm") else 3
        nets = [pinmap.get(tok[i].lower(), tok[i].lower()) for i in range(1, 1 + nterm)]
        card = " ".join([tok[0], *nets, *tok[1 + nterm:]])
        out_devices.append(card)
        if low.startswith("xq"):
            out_bipolars.append(card)
    return out_devices, out_bipolars


# --------------------------------------------------------------------------
# Ladder-unit naming
# --------------------------------------------------------------------------


def _tap_numbers(node: str) -> set[int]:
    """The ladder tap indices a terminal's net stands for (t0 is `tn0`)."""
    base, _ = _split_hub(node)
    nums: set[int] = set()
    for member in base.split("|"):
        if member == "tn0":
            nums.add(0)
        elif member == "cb3":
            nums.add(LADDER_UNITS)
        else:
            m = TAP_RE.match(member)
            if m:
                nums.add(int(m.group(1)))
    return nums


def _match_units(units: list[tuple[str, str]]) -> list[tuple[int, bool]]:
    """Assign each extracted unit its schematic index k (1..255).

    Returns, per unit, `(k, swapped)`; unit `k` is `XRU<k>` joining tap
    `k-1` to tap `k`, and `swapped` says the extracted terminals are listed
    b-first. Kuhn's augmenting-path matching, in extraction order, so the
    result is deterministic.
    """
    candidates: list[list[tuple[int, bool]]] = []
    for a, b in units:
        ta, tb = _tap_numbers(a), _tap_numbers(b)
        cands = []
        for k in range(1, LADDER_UNITS + 1):
            if (k - 1) in ta and k in tb:
                cands.append((k, False))
            elif (k - 1) in tb and k in ta:
                cands.append((k, True))
        if not cands:
            raise GenerationError(f"ladder unit {a} -- {b} joins no adjacent taps")
        candidates.append(cands)

    owner: dict[int, int] = {}

    def augment(u: int, seen: set[int]) -> bool:
        for k, _ in candidates[u]:
            if k in seen:
                continue
            seen.add(k)
            if k not in owner or augment(owner[k], seen):
                owner[k] = u
                return True
        return False

    for u in range(len(units)):
        if not augment(u, set()):
            raise GenerationError("ladder units do not form a complete 1..255 chain")
    if sorted(owner) != list(range(1, LADDER_UNITS + 1)):
        raise GenerationError(f"ladder indices {sorted(owner)[:3]}... incomplete")
    result: list[tuple[int, bool]] = [(0, False)] * len(units)
    for k, u in owner.items():
        swapped = next(s for kk, s in candidates[u] if kk == k)
        result[u] = (k, swapped)
    return result


# --------------------------------------------------------------------------
# Generation
# --------------------------------------------------------------------------


def generate(
    pex_text: str,
    design_text: str,
    *,
    source: str = "",
    cell: str = "core",
    ammeters: dict[str, tuple[int, str]] | None = None,
) -> str:
    """Generate a PEX netlist body.

    `ammeters` maps a device name to `(terminal, voltmeter_name)`: that
    1-based terminal position of the emitted card is moved onto
    `<voltmeter_name>_p` and bridged back to its original net with a 0 V
    source named `<voltmeter_name>` -- the same drain-split the top cell
    applies to XMKFB, offered as a general mechanism so a bench can put its
    per-leg ammeters in series with exactly the DUT terminals it measures
    (`.meas ... find par('i(<voltmeter_name>)')`, the only current-measuring
    form ngspice's `.meas` accepts).
    """
    if cell not in ("core", "top"):
        raise GenerationError(f"unknown cell {cell!r}")
    is_top = cell == "top"
    ammeters = dict(ammeters or {})
    groups = _tap_groups(pex_text, TOP_LABEL_ALIASES if is_top else None)
    if is_top:
        flat_devices, bipolars = _flatten_top(design_text)
    else:
        design = _design(design_text, groups)
        bipolars = design["bipolars"]
    devices = _device_cards(pex_text)

    ladder_cards: list[list[str]] = []
    other_res: list[list[str]] = []
    mos_cards: list[list[str]] = []
    for card in devices:
        kind = card[0][0].upper()
        if kind == "M":
            mos_cards.append(card)
        elif kind == "X":
            ladder_cards.append(card)
        else:
            raise GenerationError(f"unexpected device card {card[0]}")

    # Split rppd/rhigh cards into the ladder's identical units (the most
    # common rppd geometry, 255 of them) and the standalone resistors.
    geoms: dict[tuple[str, str, str], list[list[str]]] = {}
    for card in ladder_cards:
        p = _params(card[4:])
        geoms.setdefault((card[4].lower(), p["w"], p["l"]), []).append(card)
    ladder_unit_geom = max(geoms, key=lambda g: len(geoms[g]))
    unit_cards = geoms.pop(ladder_unit_geom)
    for g_cards in geoms.values():
        other_res.extend(g_cards)
    if len(unit_cards) != LADDER_UNITS:
        raise GenerationError(
            f"expected {LADDER_UNITS} ladder units of one geometry, found {len(unit_cards)}"
        )

    assignment = _match_units([(c[1], c[2]) for c in unit_cards])
    perm_units = sum(1 for c in unit_cards if len(_tap_numbers(c[1]) | _tap_numbers(c[2])) > 2)

    out_cards: list[str] = []
    used_nodes: set[str] = set()

    def node(n: str) -> str:
        n = _apply_aliases(n.lower(), groups)
        used_nodes.add(n)
        return n

    def emit_mos(name: str, nd: str, ng: str, ns: str, nb: str, model: str, p: dict) -> None:
        card = (
            f"{name} {node(nd)} {node(ng)} {node(ns)} {node(nb)} {model} "
            f"w={p['w']} l={p['l']} ng=1 m=1 as={p['as']} ad={p['ad']} ps={p['ps']} pd={p['pd']}"
        )
        if name in ammeters:
            pos, vm = ammeters[name]
            if not 1 <= pos <= 4:
                raise GenerationError(
                    f"--ammeter {name}: terminal {pos} out of range 1..4 (net positions)"
                )
            toks = card.split()
            orignet = toks[pos]
            probe = f"{vm.lower()}_p"
            toks[pos] = probe
            card = " ".join(toks)
            out_cards.append(card)
            # + on the device-terminal (probe) side, - on the original net:
            # positive i(<vm>) reads as current flowing OUT of the device
            # terminal into its original net -- the orientation the
            # committed core-bench records report their per-leg currents in.
            out_cards.append(f"{vm} {probe} {orignet} dc 0")
        else:
            out_cards.append(card)

    # MOS legs, named from the design. Core cell: the (source-leg, W) key the
    # committed generator established. Top cell: (gate, non-rail terminal
    # set, model, W) -- with amp and startup devices in the pool the source
    # leg is no longer unique (XM1 and XMSENSE are both sns1 10 u), and the
    # gate is what separates them; D/S-order agnostic, so the extractor's
    # occasional drain/source reversal (symmetric under PSP103 for
    # AS=AD/PS=PD, true of every device here) cannot mis-key a match.
    if is_top:
        mos_inventory: dict[tuple, list[str]] = {}
        res_inventory: dict[tuple, list[tuple[str, str]]] = {}
        for line in flat_devices:
            tok = line.split()
            p = _params(tok[1:])
            name = tok[0]
            if name.upper().startswith("XM"):
                gate = _apply_aliases(tok[2].lower(), groups)
                nonrail = frozenset(
                    _apply_aliases(t.lower(), groups)
                    for t in (tok[1], tok[3])
                    if _apply_aliases(t.lower(), groups) not in ("vdd", "vss")
                )
                mos_inventory.setdefault(
                    (gate, nonrail, tok[5].lower(), p["w"]), []
                ).append(name)
            elif name.upper().startswith("XR"):
                res_inventory.setdefault(
                    _res_key(tok[4], p["w"], tok[1], tok[2], groups), []
                ).append((name, p["l"]))
        for card in mos_cards:
            nd, ng, ns, nb = card[1:5]
            p = _params(card[6:])
            gate = _split_hub(_apply_aliases(ng.lower(), groups))[0]
            nonrail = frozenset(
                _split_hub(_apply_aliases(t.lower(), groups))[0]
                for t in (nd, ns)
                if _split_hub(_apply_aliases(t.lower(), groups))[0] not in ("vdd", "vss")
            )
            key = (gate, nonrail, MODEL[card[5].lower()], p["w"])
            if not mos_inventory.get(key):
                raise GenerationError(
                    f"no schematic XM matches gate {gate} rails {sorted(nonrail)} "
                    f"{card[5].lower()} w={p['w']} ({card[0]})"
                )
            name = mos_inventory[key].pop(0)
            emit_mos(name, nd, ng, ns, nb, MODEL[card[5].lower()], p)
            if name == "XMKFB" and "XMKFB" not in ammeters:
                # Drain split: move XMKFB's drain onto the ammeter probe node
                # and bridge back to its extracted hub leg with Vmkfb (sign
                # convention: + on the fb/net side, so positive i(Vmkfb) is
                # current flowing from fb into the device -- the convention
                # the hand templates established and every closed-loop bench
                # measures).
                toks = out_cards[-1].split()
                drain_hub = toks[1]
                toks[1] = "i_mkfb_probe"
                out_cards[-1] = " ".join(toks)
                out_cards.append(f"Vmkfb {drain_hub} i_mkfb_probe dc 0")
    else:
        mos_inventory = design["mos"]
        res_inventory = design["res"]
        for card in mos_cards:
            nd, ng, ns, nb = card[1:5]
            p = _params(card[6:])
            leg = _split_hub(ns)[0]
            key = (leg, p["w"])
            if not mos_inventory.get(key):
                raise GenerationError(f"no schematic XM matches leg {leg} w={p['w']} ({card[0]})")
            name = mos_inventory[key].pop(0)
            emit_mos(name, nd, ng, ns, nb, MODEL[card[5].lower()], p)
    leftover = [n for names in mos_inventory.values() for n in names]
    if leftover:
        raise GenerationError(
            f"schematic XM cards never matched an extracted device: {leftover}"
        )

    # Standalone resistors, named from the design by (model, W, terminal
    # nets) -- the MOS legs' key, L not keyed -- and emitted at the
    # schematic's l once the extracted L is confirmed within the bend
    # allowance (RES_BEND_ALLOWANCE: the deck's bend model is approximate).
    carried: list[str] = []
    for card in other_res:
        p = _params(card[4:])
        key = _res_key(card[4], p["w"], card[1], card[2], groups)
        if not res_inventory.get(key):
            raise GenerationError(
                f"no schematic XR matches {card[4].lower()} w={p['w']} on {sorted(key[2])} "
                f"({card[0]})"
            )
        name, l_sch = res_inventory[key].pop(0)
        extracted, drawn = _len_um(p["l"]), _len_um(l_sch)
        # `klt lvs`'s own relative difference (record 0018): over the larger
        # magnitude, so LVS and this check accept the same length pairs.
        delta = abs(extracted - drawn) / max(abs(extracted), abs(drawn))
        if delta > RES_BEND_ALLOWANCE:
            raise GenerationError(
                f"{name}: extracted L={p['l']} is {delta:.2%} from the "
                f"schematic l={l_sch}, beyond the {RES_BEND_ALLOWANCE:.1%} bend allowance ({card[0]})"
            )
        if extracted != drawn:
            carried.append(f"{name} l={l_sch} (extracted L={p['l']})")
        out_cards.append(
            f"{name} {node(card[1])} {node(card[2])} {node(card[3])} {card[4].lower()} "
            f"w={p['w']} l={l_sch} m=1 b=0"
        )
    rleft = [n for names in res_inventory.values() for n, _ in names]
    if rleft:
        raise GenerationError(f"schematic XR cards never matched an extracted device: {rleft}")

    # Ladder units under the schematic's XRU<n> names.
    _ladder_model, w, l = ladder_unit_geom
    ladder_out: dict[int, str] = {}
    for card, (k, swapped) in zip(unit_cards, assignment):
        a, b = (card[2], card[1]) if swapped else (card[1], card[2])
        ladder_out[k] = f"XRU{k} {node(a)} {node(b)} vsubs {_ladder_model} w={w} l={l} m=1 b=0"
    out_cards.extend(ladder_out[k] for k in range(1, LADDER_UNITS + 1))

    # Wire parasitics: drop hub legs no device terminal uses.
    wire_out: list[str] = []
    dropped = 0
    for card in _wire_cards(pex_text):
        text = _apply_aliases(" ".join(card), groups)
        tok = text.split()
        if tok[0].startswith("r") and HUB_RE.match(tok[1]) and tok[1] not in used_nodes:
            dropped += 1
            continue
        wire_out.append(text)

    # Devices not in the extraction: bipolars from the schematic.
    out_cards.extend(bipolars)

    cell_name = f"bandgap_{cell}"
    source = source or f"layout/{cell_name}/{cell_name}.pex.spice"
    provenance = f"* from {source} and design/netlist/{cell_name}.spice"
    counts = f"* {len(mos_cards)} MOS legs, {len(other_res)} standalone"
    ladder_summary = f"{LADDER_UNITS} ladder units (XRU<n>), 3 spliced bipolars"
    if is_top:
        merged_note = "* Merged nets renamed: " + ", ".join(
            f"{g} -> {a}" for g, a in sorted(groups.items()) if len(g) > 20 or g in TOP_LABEL_ALIASES
        )
        lines = [
            "* PEX netlist body for bandgap_top -- GENERATED by sim/tools/gen_pex_netlist_body.py --cell top",
            f"{provenance} (three subckts, flattened). Do not edit; regenerate.",
            f"{counts} resistors, {ladder_summary}, 1 Vmkfb drain split;",
        ]
    else:
        merged_note = "* Merged tap net renamed: " + ", ".join(
            f"{g} -> {a}" for g, a in sorted(groups.items())
        )
        lines = [
            "* PEX netlist body for bandgap_core -- GENERATED by sim/tools/gen_pex_netlist_body.py",
            f"{provenance}. Do not edit; regenerate.",
            f"{counts} rppd, {ladder_summary};",
        ]
    res_note = []
    if carried:
        res_note = [
            (
                f"* Folded resistors carry the schematic's l; each extracted L is within the"
                f" {RES_BEND_ALLOWANCE:.1%} bend allowance (the deck's generic bend term is"
                " not the PDK model's own, klayout-tools#9428):"
            ),
            "* " + ", ".join(sorted(carried)) + ".",
        ]
    lines += [
        f"* {len(wire_out)} wire-parasitic cards kept, {dropped} unreferenced hub legs dropped.",
        merged_note,
        *res_note,
        f"* Ladder naming: {perm_units} units touch a tap-shorted group; where one tap sits",
        "* between two merged taps the two adjacent units are geometrically identical and",
        "* their XRU<n> names are a deterministic permutation, electrically exact and",
        "* D2-equivalent (see sim/tools/gen_pex_netlist_body.py, 'Permutation').",
        "* No XXTRIM and no RS<bit> cards: the realised trim code is mask metal.",
        "",
        "* Devices",
        *out_cards,
        "",
        "* Wire parasitics",
        *wire_out,
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Verification
# --------------------------------------------------------------------------


def verify(body: str) -> list[str]:
    """Return problems found in a generated body (empty list == clean)."""
    problems: list[str] = []
    cards = "\n".join(ln for ln in body.splitlines() if not ln.startswith("*"))
    if "|" in cards or "$" in cards:
        problems.append("body still contains `|` or `$` (illegal node characters)")
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    xru: dict[int, tuple[str, str]] = {}
    for line in body.splitlines():
        tok = line.split()
        if not tok or tok[0].startswith("*"):
            continue
        if tok[0].lower().startswith("r") and HUB_RE.match(tok[1]):
            parent[find(tok[1])] = find(tok[2])  # a hub leg is a wire: short it
        m = re.match(r"XRU(\d+)$", tok[0])
        if m:
            xru[int(m.group(1))] = (tok[1], tok[2])
    if sorted(xru) != list(range(1, LADDER_UNITS + 1)):
        problems.append("XRU names are not exactly 1..255")
        return problems
    for k in range(1, LADDER_UNITS):
        if find(xru[k][1]) != find(xru[k + 1][0]):
            problems.append(f"XRU{k} output is not on XRU{k + 1}'s input net")
    if find(xru[1][0]) != find("tn0"):
        problems.append("XRU1 input is not the tn0 net")
    if find(xru[LADDER_UNITS][1]) != find("cb3"):
        problems.append("XRU255 output is not the cb3 net")
    return problems


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--cell",
        choices=("core", "top"),
        default="core",
        help="which extraction to generate from (default: core)",
    )
    ap.add_argument("--pex", type=Path, default=None)
    ap.add_argument("--design", type=Path, default=None)
    ap.add_argument(
        "--ammeter",
        action="append",
        default=[],
        metavar="DEVICE:TERMINAL:NAME",
        help="split that device's 1-based terminal through a 0 V source NAME"
        " (repeatable; e.g. --ammeter XM1:3:Vm1)",
    )
    ap.add_argument(
        "--sources-out",
        type=Path,
        help="write the captured extraction-source hashes (JSON) for the record",
    )
    ap.add_argument(
        "--bind",
        action="append",
        default=[],
        type=Path,
        metavar="FILE",
        help="also bind this extra source file (repeatable; for benches that splice more blocks)",
    )
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--check", action="store_true", help="verify only, print nothing")
    args = ap.parse_args(argv)
    if args.pex is None:
        args.pex = TOP_PEX if args.cell == "top" else DEFAULT_PEX
    if args.design is None:
        args.design = TOP_DESIGN if args.cell == "top" else DEFAULT_DESIGN
    ammeters: dict[str, tuple[int, str]] = {}
    for spec in args.ammeter:
        try:
            dev, term, name = spec.split(":")
            ammeters[dev] = (int(term), name)
        except ValueError:
            print(f"gen_pex_netlist_body: bad --ammeter {spec!r}" " (want DEVICE:TERMINAL:NAME)", file=sys.stderr)
            return 2
    try:
        rel = args.pex.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        rel = args.pex.as_posix()
    try:
        entries, blobs = xb.capture([args.pex, args.design, *args.bind], REPO_ROOT)
        pex_rel = xb.rel_path(args.pex, REPO_ROOT)
        design_rel = xb.rel_path(args.design, REPO_ROOT)
    except xb.BindingError as exc:
        if args.sources_out:
            print(f"gen_pex_netlist_body: {exc}", file=sys.stderr)
            return 1
        entries, blobs, pex_rel, design_rel = [], {}, None, None
    # Generate from the exact bytes that were hashed, not from a second read.
    pex_text = blobs[pex_rel].decode() if pex_rel else args.pex.read_text()
    design_text = blobs[design_rel].decode() if design_rel else args.design.read_text()
    body = generate(pex_text, design_text, source=rel, cell=args.cell, ammeters=ammeters)
    problems = verify(body)
    for p in problems:
        print(f"gen_pex_netlist_body: {p}", file=sys.stderr)
    if problems:
        return 1
    if args.sources_out:
        try:
            xb.assert_unchanged(entries, REPO_ROOT)
        except xb.BindingError as exc:
            print(f"gen_pex_netlist_body: {exc}", file=sys.stderr)
            return 1
        xb.write_captured(entries, args.sources_out)
    if args.check:
        return 0
    if args.output:
        args.output.write_text(body)
    else:
        sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
