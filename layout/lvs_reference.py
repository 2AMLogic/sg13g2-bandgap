#!/usr/bin/env python3
"""Convert a schematic-derived reference netlist to `klt lvs`'s required
plain-element SPICE form -- issue #12.

``design/netlist/bandgap_core.spice``/``bandgap_startup.spice`` (landed by
#9) are written in **subckt-call** form (`XM1 d g s b sg13_hv_pmos w=10u
l=1u ...`), the same simulation-deck shape xschem/ngspice flows always
produce (see ``klt lvs``'s own docs, ``docs/cli/lvs.md`` "Netlist form").
`klt lvs` requires the **plain-element** form (`M1 d g s b pfet L=1U W=10U`)
and ships exactly one automatic converter for it
(`reference.form: "subckt-call"`) -- but that converter is **MOS-only**: it
identifies a MOS device call by an `l`/`w` parameter and hard-requires
exactly 4 terminals (`d g s b`), so it cannot represent this circuit's
3-terminal resistor calls (`rppd`/`rhigh`, which also carry `l`/`w` and are
therefore misdetected as malformed MOS calls -- "expected 4 terminals ...
found 3") or its parameter-only bipolar calls (`npn13G2`, which carry no
`l`/`w` at all and so pass through unconverted, corrupting the whole
netlist's topology into an unresolved-subcircuit hierarchy). Concretely
verified running `klt lvs` against both reference netlists as-is for this
issue -- see ``layout/README.md`` "LVS verification". **Filed generically
against `klayout-tools`** per `CLAUDE.md`'s friction protocol (the
converter's MOS-only scope is a tool limitation, not specific to this
design): https://github.com/2AMLogic/klayout-tools/issues (see this
issue's own filing for the exact number).

This script is this repo's own stand-in conversion (not itself a `klt`
capability) -- a small, deterministic, hand-verified transcription covering
exactly the five device models these two schematics use
(`sg13_hv_pmos`/`sg13_hv_nmos`/`npn13G2`/`rppd`/`rhigh`), each mapped to the
matching `klayout.db` built-in device element letter (`M`/`Q`/`R`) per
`NetlistSpiceReader`'s own recognised syntax (verified interactively against
the pip `klayout` package this repo already depends on -- see the module
docstring's own citations below for what each conversion drops and why).

Run from the repo root::

    python3 layout/lvs_reference.py

Output is byte-for-byte deterministic (plain text, no timestamps), so
re-running (after `design/netlist/*.spice` changes) leaves `git diff`
non-empty only when the source netlist actually changed.
"""

from __future__ import annotations

import os
import re

import serpentine

REPO_ROOT = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
)

# MOS device model -> klt's own EXTRACTION_DECK class name
# (klayout_tools.decks.sg13g2.EXTRACTION_DECK: nfet_class="nfet",
# pfet_class="pfet") -- matching this exactly is what lets NetlistComparer
# pair a layout-extracted device against a reference one of the same class.
_MOS_CLASS = {
    "sg13_hv_pmos": "pfet",
    "sg13_hv_nmos": "nfet",
}

#: A SPICE engineering suffix, as xschem writes them into the netlists this
#: script reads (`1u`, `35e-6`, `1.2k`). `M` is *milli* here, matching
#: ngspice's own case-insensitive suffix table -- these netlists carry no
#: mega-suffixed value, and none of the devices converted below would be
#: sanely expressed in megaohms/megametres if they did.
_SUFFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "g": 1e9}

_NUMBER_WITH_SUFFIX = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)([fpnumkg])(?![\w.])")


def _eng_eval(expr: str) -> float:
    """Evaluate a braced xschem parameter expression to a float in SI units.

    ``design/sg13cmos5l/netlist/bandgap_core.spice`` carries ``pnpMPA``'s
    size as *expressions*, not literals -- ``a={ 1u * 2u }``,
    ``p={ ( 1u + 2u ) * 2 }`` -- because ``pnpMPA``'s SPICE interface is
    emitter area/perimeter rather than ``w``/``l`` (confirmed against the
    device's own ``.subckt`` in ``sg13cmos5l_pnpMPA_mod.lib``, per DR-0004).
    Suffixed literals are expanded to plain floats and the arithmetic is
    evaluated with an **empty** builtins namespace -- the input is a file
    this repo generates from its own schematics, but there is no reason for
    this helper to be able to call anything.
    """
    expanded = _NUMBER_WITH_SUFFIX.sub(
        lambda m: repr(float(m.group(1)) * _SUFFIX[m.group(2).lower()]), expr
    )
    return float(eval(expanded, {"__builtins__": {}}, {}))  # noqa: S307


def _pnpmpa_a_p(params: dict[str, str]) -> tuple[float, float]:
    """``(emitter area in um^2, emitter perimeter in um)`` for one ``pnpMPA``
    call, from its own ``a=``/``p=`` parameters."""
    area_m2 = _eng_eval(params["a"].strip("{}"))
    perim_m = _eng_eval(params["p"].strip("{}"))
    return area_m2 * 1e12, perim_m * 1e6


def _parse_device_line(line: str) -> tuple[str, list[str], str, dict[str, str]]:
    """Split one ``X<name> node... model param=value...`` line.

    Brace-aware: xschem writes multi-token parameter *expressions* as
    ``a={ 1u * 2u }`` (see :func:`_eng_eval`), which a plain ``line.split()``
    would shred into five tokens. Braced groups are collapsed to one token
    first, so ``params["a"] == "{1u*2u}"``.
    """
    line = re.sub(r"\{([^}]*)\}", lambda m: "{" + m.group(1).replace(" ", "") + "}", line)
    tokens = line.split()
    instance = tokens[0][1:]  # drop leading "X"
    rest = tokens[1:]
    first_param_idx = next((i for i, t in enumerate(rest) if "=" in t), len(rest))
    positional = rest[:first_param_idx]
    params = dict(t.split("=", 1) for t in rest[first_param_idx:])
    model = positional[-1]
    nodes = positional[:-1]
    return instance, nodes, model, params


def _um(raw: str) -> str:
    """``"10u"`` -> ``"10U"`` (klayout's own micrometre-literal convention)."""
    value = raw.rstrip("uU")
    return f"{float(value):g}U"


def _element_name(instance: str, letter: str) -> str:
    """Prefix ``instance`` (already ``X``-stripped) with ``letter`` unless it
    already starts with it -- ``"M1"`` -> ``"M1"``, ``"1"`` -> ``"M1"``, the
    same idiom `klayout_tools.netlist_normalize._instance_name` uses for its
    own MOS-only conversion (see this module's docstring)."""
    return instance if instance[:1].upper() == letter else f"{letter}{instance}"


def _rppd_ohms(w_um: float, l_um: float) -> float:
    """Straight, single ``rppd`` resistance from the xschem symbol in both PDKs.

    The ``value=`` expressions in both xschem symbols agree:
    ``ihp-sg13g2/libs.tech/xschem/sg13g2_pr/rppd.sym`` (IHP-Open-PDK v0.3.0)
    and ``ihp-sg13cmos5l/libs.tech/xschem/sg13cmos5l_pr/rppd.sym``.
    With ``b=0`` and ``m=1``, they reduce to ``70.0e-6/w + 260.0*l/(w+6.0e-9)``
    with dimensions in metres.
    """
    w_m, l_m = w_um * 1e-6, l_um * 1e-6
    return 70.0e-6 / w_m + 260.0 * l_m / (w_m + 6.0e-9)


def _rhigh_ohms(w_um: float, l_um: float) -> float:
    """Straight, single ``rhigh`` resistance from the xschem symbol in both PDKs.

    The ``value=`` expressions in both xschem symbols agree:
    ``ihp-sg13g2/libs.tech/xschem/sg13g2_pr/rhigh.sym`` (IHP-Open-PDK v0.3.0)
    and ``ihp-sg13cmos5l/libs.tech/xschem/sg13cmos5l_pr/rhigh.sym``.
    With ``b=0`` and ``m=1``, they reduce to ``1.6e-4/w + 1360.0*l/(w-0.04e-6)``
    with dimensions in metres.
    """
    w_m, l_m = w_um * 1e-6, l_um * 1e-6
    return 1.6e-4 / w_m + 1360.0 * l_m / (w_m - 0.04e-6)


_RES_OHMS = {
    "rppd": _rppd_ohms,
    "rhigh": _rhigh_ohms,
}


def _require_formula_preconditions(
    model_lower: str, params: dict[str, str], line: str, allow_bends: bool = False
) -> None:
    """Require the straight, single resistor assumed by each symbol formula.

    Omitted parameters take the symbols' defaults. Numeric comparison also
    accepts equivalent spellings such as ``m=1.0``. ``allow_bends`` lifts only
    the ``b=0`` requirement (the caller then evaluates the formula at the
    bend-aware effective length); ``m=1`` is always required.
    """
    for name, allowed in (("b", "0"), ("m", "1")):
        if name == "b" and allow_bends:
            got = params.get("b", allowed)
            try:
                float(got)
            except ValueError:
                raise ValueError(
                    f"{model_lower} b={got} on line: {line} -- non-numeric "
                    "b= value on a symbol-formula resistor call"
                ) from None
            continue
        got = params.get(name, allowed)
        try:
            mismatch = float(got) != float(allowed)
        except ValueError:
            raise ValueError(
                f"{model_lower} {name}={got} on line: {line} -- non-numeric "
                f"{name}= value on a symbol-formula resistor call"
            ) from None
        if mismatch:
            raise ValueError(
                f"{model_lower} {name}={got} on line: {line} -- the symbol-formula "
                f"resistor path is transcribed for {name}={allowed} only; extend "
                "the formula before using it"
            )


def _res_element_line(
    instance: str,
    nodes: list[str],
    model_lower: str,
    params: dict[str, str],
    r_ohm: float,
    r_fmt: str,
) -> str:
    """Emit the two-terminal resistor with its model name for LVS class matching.

    SG13G2 uses six decimal places to keep R within the comparer's 1e-6
    relative tolerance. SG13CMOS5L references use one decimal place.
    """
    n1, n2, _sub = nodes
    return (
        f"{_element_name(instance, 'R')} {n1} {n2} {format(r_ohm, r_fmt)} "
        f"{model_lower} L={_um(params['l'])} W={_um(params['w'])}"
    )


def _convert_runset_device_line(
    instance: str, nodes: list[str], model: str, params: dict[str, str], pdk: str
) -> str:
    """Convert one device line to the PDK LVS runset's own SPICE dialect
    (`klt lvs` ``engine: "klayout-runset"``; issue #352 for SG13G2, #937 for
    SG13CMOS5L).

    The runset does its own extraction, so its device classes are the PDK's
    model names, not the curated deck's ``pfet``/``nfet``: MOS keep
    ``sg13_hv_pmos``/``sg13_hv_nmos`` with ``w``/``l``/``ng``/``m``; the HBT
    is a 4-terminal ``Q`` with the PDK testcases' ``npn13G2 le=900n we=70n``
    geometry, ``Nx`` emitters becoming ``m``; the lateral ``pnpMPA`` is a
    3-terminal ``Q`` whose ``a``/``p``/``m`` the runset's reader takes in
    metres (``rule_decks/custom_reader.lvs``, ``map_bjt_params``). Resistors
    keep the substrate as their third node, followed by the model and
    geometry -- ``l``/``w`` for SG13G2, and for SG13CMOS5L also the
    serpentine ``m``/``b``/``ps`` the runset extracts and compares exactly
    (``map_resistor_params``), carried verbatim from the schematic card.
    """
    model_lower = model.lower()
    if model_lower in _MOS_CLASS:
        d, g, s, b = nodes
        extra = " ".join(f"{k}={params[k]}" for k in ("ng", "m") if k in params)
        return (
            f"{_element_name(instance, 'M')} {d} {g} {s} {b} {model_lower} "
            f"w={params['w']} l={params['l']} {extra}".rstrip()
        )
    if model_lower == "npn13g2":
        c, b, e, s = nodes
        return (
            f"{_element_name(instance, 'Q')} {c} {b} {e} {s} npn13G2 "
            f"le=900.0n we=70.00n m={params.get('Nx', params.get('nx', '1'))}"
        )
    if model_lower == "pnpmpa":
        c, b, e = nodes
        area_um2, perim_um = _pnpmpa_a_p(params)
        return (
            f"{_element_name(instance, 'Q')} {c} {b} {e} {model} "
            f"a={area_um2 * 1e-12:g} p={perim_um * 1e-6:g} m={float(params.get('m', '1')):g}"
        )
    if model_lower in _RES_OHMS:
        # The runset's own SPICE reader delegate requires the 3-node
        # `R a b sub model` form (the substrate tie is kept) and no literal
        # value -- a bare number would be read as a node.
        n1, n2, sub = nodes
        card = f"{_element_name(instance, 'R')} {n1} {n2} {sub} {model_lower} "
        if pdk == "sg13cmos5l-runset":
            extra = " ".join(f"{k}={params[k]}" for k in ("w", "l", "m", "b", "ps") if k in params)
            return (card + extra).rstrip()
        return card + f"l={params['l']} w={params['w']}"
    raise ValueError(f"unrecognised device model {model!r} for the runset dialect")


def _convert_device_line(line: str, pdk: str) -> str:
    """Convert one already-fully-connected ``X<name> node... model
    param=value...`` device line to its plain-element ``klt lvs`` form.

    Factored out of :func:`convert` (issue #76) so :func:`flatten` can reuse
    the exact same per-device-model dispatch on a device line whose nodes
    have already been substituted through a parent subckt call's own
    connection map -- the two entry points differ only in *where* the node
    list comes from (the file's own line, unchanged, for :func:`convert`;
    a renamed copy for :func:`flatten`), never in how one device line is
    turned into a plain-element one.
    """
    instance, nodes, model, params = _parse_device_line(line)
    model_lower = model.lower()

    if pdk in ("sg13g2-runset", "sg13cmos5l-runset"):
        return _convert_runset_device_line(instance, nodes, model, params, pdk)

    if model_lower == "pnpmpa":
        # SG13CMOS5L's only bipolar device (DR-0004) -- a *three*-
        # terminal subckt call (C B E), unlike SG13G2's 4-terminal
        # npn13G2 below. `NetlistSpiceReader` accepts a 3-node
        # Q-element directly (verified interactively against the
        # pip `klayout` package: produces a PNPMPA-named class with
        # terminals C/B/E and AE/PE/... parameters). The schematic's
        # own `a`/`p` (emitter area/perimeter, the parameters
        # pnpMPA's model card is scaled by -- there is no w/l on
        # this device's SPICE line at all) are carried across as the
        # reader's own AE/PE, so a future deck that *does* recognise
        # this device class has real parameters to compare against.
        # Moot for today's compare: klt's curated sg13cmos5l
        # EXTRACTION_DECK declares `bipolars=()`.
        c, b, e = nodes
        area_um2, perim_um = _pnpmpa_a_p(params)
        # `m=` (SPICE's standard parallel-device multiplier -- issue
        # #73/DR-0005 rebuilt bandgap_core.sch's Q2 as 8 parallel
        # unit-area pnpMPA devices via `m=8` instead of one wide
        # emitter, so this is no longer always `1`) is carried
        # across as the reader's own `M=`, the same element
        # parameter `klayout.db.NetlistSpiceReader` already assigns
        # a device-multiplicity meaning to for every other device
        # class this converter emits (`M1 ... W=10U` implicitly
        # carries `M=1` by the reader's own default). Moot for
        # today's compare either way: klt's curated sg13cmos5l
        # EXTRACTION_DECK declares `bipolars=()`, so this device
        # class is not compared at all -- but the reference netlist
        # should still say what the schematic actually built.
        m = params.get("m", "1")
        return (
            f"{_element_name(instance, 'Q')} {c} {b} {e} {model_lower} "
            f"AE={area_um2:g}P PE={perim_um:g}U M={float(m):g}"
        )
    elif model_lower in _MOS_CLASS:
        d, g, s, b = nodes
        card = (
            f"{_element_name(instance, 'M')} {d} {g} {s} {b} "
            f"{_MOS_CLASS[model_lower]} "
            f"L={_um(params['l'])} W={_um(params['w'])}"
        )
        # `m=` parallel devices: the reader multiplies W by `M=`, so the
        # compare sees the whole array, not one unit. Omitted at 1 to keep
        # single-device cards (and the report hashes pinning them) unchanged.
        m = float(params.get("m", "1"))
        return card if m == 1 else f"{card} M={m:g}"
    elif model_lower == "npn13g2":
        # 4-terminal Q-element (C B E S) -- NetlistSpiceReader
        # accepts this directly (verified interactively: produces a
        # BJT4Transistor-style class with terminals C/B/E/S). `Nx`
        # (emitter stripe multiplicity) has no plain-element
        # counterpart and is dropped -- moot for this compare since
        # klt's sg13g2 EXTRACTION_DECK does not recognise bipolar
        # devices at all (see this file's module docstring).
        c, b, e, s = nodes
        return f"{_element_name(instance, 'Q')} {c} {b} {e} {s} {model_lower}"
    elif model_lower in _RES_OHMS:
        # SG13CMOS5L's resistor cards are (l, b, ps) serpentines (#914): the
        # formula is evaluated at the model-effective length
        # ``serpentine.model_leff_um`` (the straight-resistor length these
        # references always carried), and that length -- not the raw stripe
        # ``l`` -- is what the emitted ``L=`` reports, so regenerated
        # reference bytes keep their meaning. SG13G2 stays b=0 only.
        _require_formula_preconditions(
            model_lower, params, line, allow_bends=(pdk == "sg13cmos5l")
        )
        w_um = float(params["w"].rstrip("uU"))
        l_um = float(params["l"].rstrip("uU"))
        b = int(float(params.get("b", "0")))
        if b > 0:
            ps_um = float(params.get("ps", "0").rstrip("uU"))
            # Cards carry the stripe to 1 nm; the references carry the
            # model length to 0.1 um (the precision the circuit sizing is
            # quoted at), so round there rather than leak sub-0.1 um noise.
            l_um = round(serpentine.model_leff_um(w_um, l_um, b, ps_um), 1)
        r_ohm = _RES_OHMS[model_lower](w_um, l_um)
        r_fmt = ".1f" if pdk == "sg13cmos5l" else ".6f"
        return _res_element_line(
            instance, nodes, model_lower, {**params, "l": f"{l_um:.10g}u"}, r_ohm, r_fmt
        )
    else:
        raise ValueError(f"unrecognised device model {model!r} on line: {line}")


def convert(reference_path: str, pdk: str = "sg13g2") -> list[str]:
    """Convert one subckt-call reference netlist to plain-element lines.

    ``pdk`` selects the output dialect. Both plain-element dialects use
    the same resistor formulae, with six decimal places for SG13G2
    (the default) and one for SG13CMOS5L.
    """
    out: list[str] = [
        "* Auto-generated by layout/lvs_reference.py -- DO NOT EDIT BY HAND.",
        f"* Source: {os.path.relpath(reference_path, REPO_ROOT)}",
        "* Plain-element form for `klt lvs` (see this file's own module",
        "* docstring for why the subckt-call form above cannot be used",
        '* directly, and why klt\'s own `reference.form: "subckt-call"`',
        "* converter cannot handle this circuit's mixed MOS/BJT/resistor",
        "* device set either).",
    ]
    if pdk != "sg13g2":
        # Emitted only for a non-default PDK, deliberately: the SG13G2 pair's
        # own committed `lvs_report.json`s pin this file's exact bytes
        # (`environment.reference_sha256`, checked by
        # `.github/scripts/check_evidence_formats.py`), so adding a header
        # line to *their* output would mark two still-fresh, unrelated
        # reports stale for a cosmetic change. New PDKs get the provenance
        # line from the start.
        out.append(f"* PDK: {pdk}")
    with open(reference_path) as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line.startswith("X"):
                continue
            out.append(_convert_device_line(line, pdk))

    out.append(".end")
    return out


class _Merge:
    """Minimal union-find over SPICE node names."""

    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def find(self, node: str) -> str:
        self._parent.setdefault(node, node)
        while self._parent[node] != node:
            self._parent[node] = self._parent[self._parent[node]]
            node = self._parent[node]
        return node

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self._parent[rb] = ra

    def alias_map(self) -> dict[str, str]:
        """``node -> klt-extract's own merged-net spelling for its class``.

        A node in a class of one is left alone. A node shorted to others is
        renamed to the sorted, comma-joined union of every member's own
        upper-cased name -- the same convention
        :func:`_shared_connection_aliases` already reproduces for
        ``bandgap_top``'s merged pin aliases, and the one `klt extract`
        itself reports (``T001|T003|...|TN0`` in user-facing strings,
        comma-joined internally; see ``docs/cli/extract.md``, "Merged net
        labels"). Matching it is what keeps a correctly-merged net from
        reading back as a `NetlistComparer` name/identity conflict.
        """
        groups: dict[str, list[str]] = {}
        for node in self._parent:
            groups.setdefault(self.find(node), []).append(node)
        aliases: dict[str, str] = {}
        for members in groups.values():
            if len(members) <= 1:
                continue
            canonical = ",".join(sorted(m.upper() for m in members))
            for member in members:
                aliases[member] = canonical
        return aliases


#: Subcircuit whose ``RS<b>`` cards are **metal-option links**, not
#: fabricated devices -- see ``design/bandgap_trim_network.md`` section 4.
_METAL_OPTION_SUBCKTS = ("bandgap_trim",)

_STRAP_RE = re.compile(r"^RS(\d+)\s+(\S+)\s+(\S+)\s", re.IGNORECASE)
_PARAM_RE = re.compile(r"^\.param\s+(\w+)\s*=\s*([-+0-9.eE]+)\s*$", re.IGNORECASE)


def _resolve_metal_option_subckt(
    child: dict, node_map: dict[str, str], merge: _Merge
) -> list[str]:
    """Resolve one metal-option subcircuit call into its drawn instance.

    ``design/bandgap_trim.sch``'s eight ``RS0``-``RS7`` cards are
    **behavioural models of a mask option**, not devices: each is
    ``{1e-3 + 1e12*bit}`` -- 1 mOhm when its bit is 0 (link drawn, that
    binary group shorted out of the string) and 1 TOhm when its bit is 1
    (link cut, the group in circuit). ``design/bandgap_trim_network.md``
    section 4 states this explicitly, and ``layout/bandgap_core/
    generate.py`` draws exactly that: ``Metal2`` straps for the closed bits
    and no geometry at all for the open ones.

    A layout therefore realises **one** code, and its LVS reference has to
    be the netlist *of that code* -- which is what this does, reading the
    code from the subcircuit's own ``.param trim_code`` default rather than
    taking it as an argument (the layout's ``TRIM_CODE`` and this default
    are the same ratified number, and a mismatch between them should
    surface as an LVS failure, not be papered over by a flag here):

    * bit 0 (link drawn) -> ``merge.union`` the strap's two nodes, so the
      shorted nodes collapse to one net exactly as they do physically;
    * bit 1 (link cut) -> emit nothing, the group's units stay in series.

    Returns the child's own device lines with ports substituted through
    ``node_map`` (net *merging* is applied later, by the caller, because a
    merged class can reach into the parent too -- ``tn0`` is both the
    trim's ``in`` port and ``R1``'s end-B node).
    """
    code: int | None = None
    for line in child["lines"]:
        param = _PARAM_RE.match(line)
        if param and param.group(1).lower() == "trim_code":
            code = int(float(param.group(2)))
    if code is None:
        raise ValueError("metal-option subckt declares no `.param trim_code=` default")

    straps = 0
    for line in child["lines"]:
        strap = _STRAP_RE.match(line)
        if not strap:
            continue
        straps += 1
        bit = int(strap.group(1))
        if (code >> bit) & 1:
            continue  # link cut -- nothing drawn, group stays in circuit
        n1 = node_map.get(strap.group(2), strap.group(2))
        n2 = node_map.get(strap.group(3), strap.group(3))
        merge.union(n1, n2)
    if not straps:
        raise ValueError("metal-option subckt declares no RS<b> strap cards")

    out: list[str] = []
    for line in child["lines"]:
        if not line.startswith("X"):
            continue
        d_instance, d_nodes, d_model, d_params = _parse_device_line(line)
        renamed = [node_map.get(n, n) for n in d_nodes]
        param_str = " ".join(f"{k}={v}" for k, v in d_params.items())
        out.append(f"X{d_instance} {' '.join(renamed)} {d_model} {param_str}".strip())
    return out


def _apply_merge_aliases(device_lines: list[str], merge: _Merge, pdk: str) -> list[str]:
    """The final pass :func:`convert_with_metal_options` and :func:`flatten`
    share: resolve the completed net-merge aliases onto every device's nodes
    and emit each card in the selected LVS dialect through
    :func:`_convert_device_line`.

    Call it only once the caller has collected *every* device line and strap
    connection into ``merge``: a shorted class can reach out of the
    metal-option subckt into its parent (``tn0`` is both the trim's ``in``
    port and ``bandgap_core``'s own R1 end-B node), so aliasing any earlier
    would leave a parent device on the stale net name.
    """
    aliases = merge.alias_map()
    out: list[str] = []
    for line in device_lines:
        instance, nodes, model, params = _parse_device_line(line)
        renamed = [aliases.get(n, n) for n in nodes]
        param_str = " ".join(f"{k}={v}" for k, v in params.items())
        out.append(
            _convert_device_line(
                f"X{instance} {' '.join(renamed)} {model} {param_str}".strip(), pdk
            )
        )
    return out


def convert_with_metal_options(reference_path: str, pdk: str = "sg13g2") -> list[str]:
    """:func:`convert`, extended to a netlist carrying metal-option subckts.

    ``design/netlist/bandgap_core.spice`` stopped being a flat device list
    at issue #229: its top level now mixes nine real device calls with one
    **subcircuit** call (``XXTRIM tn0 cb3 sub! bandgap_trim``), and the
    called subcircuit's body is inlined in the same file. :func:`convert`
    cannot express that (every ``X`` line there must *be* a device, so the
    ``XXTRIM`` line raises on its unrecognised "model"), and :func:`flatten`
    cannot either (every top-level ``X`` line there must be a subckt call).
    This handles the mix: a top-level ``X`` line whose model names a parsed
    ``.subckt`` is expanded through
    :func:`_resolve_metal_option_subckt`, everything else goes straight to
    :func:`_convert_device_line` exactly as in :func:`convert`.

    The expansion is flat and un-prefixed, deliberately: ``bandgap_core``'s
    layout draws the ladder as 255 individually-recognised ``rppd`` devices
    in its **own** top cell (no sub-cell), so the layout side of the compare
    is flat and the reference has to be too. There is exactly one
    metal-option instance, so the child's own ``RU1``-``RU255`` instance
    names and ``t001``-``t254`` node names are kept verbatim -- the same
    "scope bare when only one instance owns the name" rule
    :func:`_internal_net_scopes` applies, and it also makes the reference's
    net names line up with the net labels ``generate.py`` draws.
    """
    top_lines, subckts = _parse_subckt_blocks(reference_path)
    out: list[str] = [
        "* Auto-generated by layout/lvs_reference.py -- DO NOT EDIT BY HAND.",
        f"* Source: {os.path.relpath(reference_path, REPO_ROOT)}",
        "* Plain-element form for `klt lvs`, with the metal-option trim",
        "* ladder (design/bandgap_trim.sch) resolved to the single code its",
        "* .param trim_code default selects -- see",
        "* convert_with_metal_options() and _resolve_metal_option_subckt()",
        "* for why an LVS reference for a mask-option block is per-code, and",
        "* layout/README.md 'Trim ladder layout' for the layout side.",
    ]
    if pdk != "sg13g2":
        out.append(f"* PDK: {pdk}")

    merge = _Merge()
    device_lines: list[str] = []
    for line in top_lines:
        if not line.startswith("X"):
            continue
        instance, nodes, model, _params = _parse_device_line(line)
        if model in subckts:
            if model not in _METAL_OPTION_SUBCKTS:
                raise ValueError(
                    f"{model!r} is a subckt call but not a known metal-option "
                    "subckt -- use flatten() for an ordinary hierarchy"
                )
            ports = subckts[model]["ports"]
            if len(nodes) != len(ports):
                raise ValueError(
                    f"{model}: call {instance!r} connects {len(nodes)} node(s) "
                    f"but the subckt declares {len(ports)} port(s)"
                )
            node_map = dict(zip(ports, nodes, strict=True))
            device_lines.extend(_resolve_metal_option_subckt(subckts[model], node_map, merge))
        else:
            device_lines.append(line)

    out.extend(_apply_merge_aliases(device_lines, merge, pdk))

    out.append(".end")
    return out


def _parse_subckt_blocks(path: str) -> tuple[list[str], dict[str, dict]]:
    """Split a hierarchical SPICE deck into its top-level lines and its
    named ``.subckt``/``.ends`` blocks (issue #76's flattening mode).

    ``design/sg13cmos5l/netlist/bandgap_top.spice`` is exactly this shape:
    a top-level circuit (three ``X`` subckt calls, no device lines of its
    own) followed by the three called subckts' own full bodies, expanded
    inline by xschem for readability (each own port list plus its own
    device lines) -- a normal, directly simulatable ngspice hierarchy, not
    yet flattened into one plain-element netlist. A commented-out
    ``**.subckt bandgap_top ...`` / ``**.ends`` pair also brackets the
    top-level calls in the file (xschem's own visual grouping); ``**`` is
    still a `*`-prefixed comment to SPICE, so it is skipped exactly like
    every other comment line here and never confused with a real block.

    Returns ``(top_lines, subckts)`` where ``top_lines`` is every non-blank,
    non-comment line outside any real (uncommented) ``.subckt`` block, and
    ``subckts`` maps each block's own name to
    ``{"ports": [...], "lines": [...]}`` (its own declared port list, in
    order, and its own raw device lines, both unprocessed).
    """
    top_lines: list[str] = []
    subckts: dict[str, dict] = {}
    current: str | None = None
    with open(path) as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("*"):
                continue
            lowered = line.lower()
            if lowered.startswith(".subckt"):
                tokens = line.split()
                name = tokens[1]
                current = name
                subckts[name] = {"ports": tokens[2:], "lines": []}
                continue
            if lowered.startswith(".ends"):
                current = None
                continue
            if lowered == ".end":
                continue
            if current is not None:
                subckts[current]["lines"].append(line)
            else:
                top_lines.append(line)
    return top_lines, subckts


def _shared_connection_aliases(
    calls: list[tuple[str, list[str], str]], subckts: dict[str, dict]
) -> dict[str, str]:
    """Canonical reference-side name for every top-level connecting net,
    reconciling issue #171's Cause B (the merged-pin-alias half of it).

    A top-level connecting net (e.g. ``bandgap_top.spice``'s ``fb``) is
    reached through *each* subckt call's own, positionally-matched port
    name -- ``bandgap_core``'s and ``bandgap_startup``'s own port at that
    position is itself named ``fb``, but ``bandgap_amp``'s is named ``out``
    (see this design's own port-order docstring in
    ``layout/bandgap_top/generate.py``). That is exactly the schematic-level
    fact ``layout/bandgap_top/generate.py`` draws as two *different* pin-name
    labels (``FB``, ``OUT``) landing on one physical net -- `klt extract`
    then reports that net under its own merged-alias convention (comma-
    joined internally, ``FB|OUT`` in every user-facing string --
    ``docs/cli/lvs.md``, ``mismatches[].net.layout``). Before this function,
    :func:`flatten` always emitted the bare top-level connecting name
    (``fb``) instead, so a net reached under two *different* local port
    names read back as a same-net, different-name pairing --
    `klayout.db.NetlistComparer`'s own ``net_mismatch`` callback, reported as
    a `topology`/``error`` "name/identity conflict" finding even though the
    pairing itself is correct (empirically confirmed against
    ``layout/bandgap_top/lvs_report.json`` -- see issue #171).

    This reproduces `klt extract`'s own merged-alias spelling from the
    schematic netlist alone (no GDS/layout data involved): for each
    connecting net, collect every subckt call's own *local* port name at the
    position that connects to it (upper-cased, since `NetlistSpiceReader`
    upper-cases every node name -- see this module's docstring), and alias
    it to the sorted, comma-joined union of those local names whenever more
    than one distinct spelling was used (matching every real merged-net
    example this design produces -- ``FB``/``OUT`` -> ``"FB,OUT"``,
    ``IN_N``/``SNS1`` -> ``"IN_N,SNS1"``, ``IN_P``/``SNS2`` ->
    ``"IN_P,SNS2"``, all three alphabetical here only because that is what
    each pair's own spelling happens to sort to, not because sort order was
    picked to match -- verified directly against a real `klt extract` run,
    not assumed). A net reached under exactly one local name across every
    call (``vdd``, ``vss``, ``vref``) is aliased to itself -- unchanged from
    :func:`flatten`'s prior behaviour.
    """
    local_names: dict[str, set[str]] = {}
    for _instance, call_nodes, subckt_name in calls:
        ports = subckts[subckt_name]["ports"]
        for port, node in zip(ports, call_nodes, strict=True):
            local_names.setdefault(node, set()).add(port.upper())
    return {
        node: node if len(names) <= 1 else ",".join(sorted(names))
        for node, names in local_names.items()
    }


def _internal_net_scopes(
    calls: list[tuple[str, list[str], str]], subckts: dict[str, dict]
) -> dict[tuple[str, str], str]:
    """``(instance, child-local net name) -> reference-side name`` for every
    net that is **not** one of its own subckt's declared ports (issue #171's
    Cause B, the instance-prefix half of it).

    A child's own internal net (e.g. ``bandgap_amp``'s ``tail``/``d1``/
    ``d2``/``pn``) has no top-level connecting name to inherit at all -- it
    only exists inside that one instance. `flatten()` used to scope *every*
    such net with an ``<instance>.`` prefix unconditionally, "so two
    children's identically-named internal nets... can never be merged by
    name" (this function's own prior docstring) -- a safety margin against a
    collision that has never actually happened in either PDK port this
    module serves (verified below, not assumed), at the cost of a
    hierarchy-prefix name/identity conflict against `klt extract`'s own
    genuinely-flat physical net names (``bandgap_top.gds`` is drawn as one
    flat composition -- see ``layout/bandgap_top/generate.py`` -- so its own
    internal nets carry no prefix at all: ``CB2``, not ``X1.CB2``).

    This keeps the safety margin but only where it is actually load-bearing:
    an internal net name is scoped bare (matching the layout's own physical
    naming) when exactly one instance in this composition owns it, and kept
    ``<instance>.``-prefixed -- the original, collision-safe behaviour --
    the moment two or more instances' own internal nets share a raw name
    (never observed in this design, but this function does not assume it
    can't happen elsewhere).
    """
    owners: dict[str, set[str]] = {}
    for instance, _call_nodes, subckt_name in calls:
        child = subckts[subckt_name]
        ports = set(child["ports"])
        for device_line in child["lines"]:
            if not device_line.startswith("X"):
                continue
            _d_instance, d_nodes, _d_model, _d_params = _parse_device_line(device_line)
            for node in d_nodes:
                if node not in ports:
                    owners.setdefault(node, set()).add(instance)
    return {
        (instance, node): node if len(instances) <= 1 else f"{instance}.{node}"
        for node, instances in owners.items()
        for instance in instances
    }


def flatten(top_path: str, pdk: str = "sg13cmos5l") -> list[str]:
    """Flatten a hierarchical top-level netlist (issue #76) to the same
    plain-element form :func:`convert` produces for a flat one.

    ``bandgap_top.spice`` has no device lines of its own -- only three
    subckt calls (``Xx1``/``Xx2``/``Xx3``, instantiating ``bandgap_core``/
    ``bandgap_amp``/``bandgap_startup``) -- so :func:`convert`'s per-line
    grammar (which expects every ``X`` line to *be* a device) cannot express
    it. This walks each top-level ``X`` call instead: looks up the called
    subckt's own body (parsed by :func:`_parse_subckt_blocks` from the same
    file, since ``bandgap_top.spice`` carries all three children's full
    definitions inline), builds that instance's own node-substitution map
    (its declared ports, positionally, to the actual nodes the top-level
    call connects them to), and re-emits each of the child's own device
    lines with its nodes substituted through that map before handing the
    result to :func:`_convert_device_line` -- the exact same per-device-
    model dispatch :func:`convert` uses, so a flattened and a flat netlist
    are converted identically device-line-by-device-line.

    Node names are canonicalised through two reconciliation passes (issue
    #171's Cause B) before substitution: :func:`_shared_connection_aliases`
    for a top-level connecting net reached under more than one local port
    name (reproducing `klt extract`'s own merged-pin-alias spelling), and
    :func:`_internal_net_scopes` for a child's own internal net (bare when
    no other instance's own internal net shares its raw name, ``<instance>.``-
    prefixed the moment one does -- see that function's own docstring for
    why the prior unconditional-prefix behaviour is not needed here).
    """
    top_lines, subckts = _parse_subckt_blocks(top_path)
    out: list[str] = [
        "* Auto-generated by layout/lvs_reference.py's flatten() -- DO NOT EDIT BY HAND.",
        f"* Source: {os.path.relpath(top_path, REPO_ROOT)} (flattened)",
        "* Plain-element form for `klt lvs`, expanded from a hierarchical",
        "* top-level netlist whose own X-calls are subckt instantiations,",
        "* not devices -- see flatten()'s own docstring.",
    ]
    if pdk != "sg13g2":
        out.append(f"* PDK: {pdk}")

    calls: list[tuple[str, list[str], str]] = []
    for line in top_lines:
        if not line.startswith("X"):
            continue
        instance, call_nodes, subckt_name, _params = _parse_device_line(line)
        child = subckts[subckt_name]
        ports = child["ports"]
        if len(call_nodes) != len(ports):
            raise ValueError(
                f"{subckt_name}: call {instance!r} connects {len(call_nodes)} "
                f"node(s) but the subckt declares {len(ports)} port(s)"
            )
        calls.append((instance, call_nodes, subckt_name))

    connection_aliases = _shared_connection_aliases(calls, subckts)
    internal_scopes = _internal_net_scopes(calls, subckts)

    merge = _Merge()
    device_lines: list[str] = []
    for instance, call_nodes, subckt_name in calls:
        child = subckts[subckt_name]
        ports = child["ports"]
        node_map = {
            port: connection_aliases[node] for port, node in zip(ports, call_nodes, strict=True)
        }
        if pdk == "sg13cmos5l-runset":
            # `sub!` is the SPICE global substrate, which the SG13CMOS5L
            # benches tie to ground (vss) and the layout draws as vss (the
            # pnpMPA collector rings). Scoped per instance it would be an
            # isolated terminal on RB and the other poly-resistor bodies.
            node_map["sub!"] = connection_aliases["vss"]
        for device_line in child["lines"]:
            if not device_line.startswith("X"):
                continue
            d_instance, d_nodes, d_model, d_params = _parse_device_line(device_line)
            renamed_nodes = [
                node_map.get(n, internal_scopes.get((instance, n), f"{instance}.{n}"))
                for n in d_nodes
            ]
            # Scope the device's own instance name too (not just its
            # internal nets): none of this design's three children happen
            # to reuse an instance name, but a flattener should not depend
            # on that -- see this function's own docstring.
            renamed_instance = f"{instance}_{d_instance}"
            param_str = " ".join(f"{k}={v}" for k, v in d_params.items())
            renamed_line = (
                f"X{renamed_instance} {' '.join(renamed_nodes)} {d_model} {param_str}".strip()
            )
            if d_model in subckts:
                # A *grandchild* subckt call (issue #272): since #229,
                # `bandgap_core` itself instantiates the metal-option trim
                # ladder, so flattening the assembly means flattening that
                # too. Only metal-option subckts are handled here --
                # anything else would need real nested-hierarchy support,
                # which this design does not have and should not grow
                # silently.
                if d_model not in _METAL_OPTION_SUBCKTS:
                    raise ValueError(
                        f"{d_model!r}: nested ordinary subckt call in {subckt_name} "
                        "-- flatten() handles only metal-option grandchildren"
                    )
                grand_ports = subckts[d_model]["ports"]
                device_lines.extend(
                    _resolve_metal_option_subckt(
                        subckts[d_model],
                        dict(zip(grand_ports, renamed_nodes, strict=True)),
                        merge,
                    )
                )
            else:
                device_lines.append(renamed_line)

    # Net merging is applied last, for the same reason
    # convert_with_metal_options() does it last: a shorted class can reach
    # out of the metal-option subckt into its parent (`tn0` is both the
    # trim's `in` port and `bandgap_core`'s own R1 end-B node).
    out.extend(_apply_merge_aliases(device_lines, merge, pdk))

    out.append(".end")
    return out


def _write(output_path: str, lines: list[str]) -> None:
    with open(output_path, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {output_path}")


def _flatten_runset(
    top_path: str, ports: list[str], pdk: str, top: str | None = None
) -> list[str]:
    """:func:`flatten` in the runset dialect, wrapped in a ``.subckt`` named
    for the top cell: the runset's ``align`` pairs the layout's top cell with
    a schematic *circuit* of the same name, which a bare device list lacks.
    ``ports`` are that circuit's declared ports, in the schematic's own
    order. ``top`` defaults to the netlist file's stem, which is the SG13G2
    layout cell's name; the SG13CMOS5L layout cell is prefixed
    ``sg13cmos5l_`` where its netlist is not."""
    top = top or os.path.splitext(os.path.basename(top_path))[0]
    body = flatten(top_path, pdk=pdk)
    assert body[-1] == ".end"
    first_device = next(i for i, ln in enumerate(body) if not ln.startswith("*"))
    return (
        body[:first_device]
        + [f".subckt {top} {' '.join(ports)}"]
        + body[first_device:-1]
        + [".ends", ".end"]
    )


#: Each variant's top cell -- the layout cell the runset's ``align`` pairs by
#: name with ``_flatten_runset``'s ``.subckt`` -- keyed by runset dialect.
#: Both equal the netlist file's stem on SG13G2; the SG13CMOS5L layout cell
#: carries its ``sg13cmos5l_`` prefix where its netlist does not.
_RUNSET_TOP_CELLS = {
    "sg13g2-runset": "bandgap_top",
    "sg13cmos5l-runset": "sg13cmos5l_bandgap_top",
}
#: ``.subckt bandgap_top vdd vss vref`` in both variants' top netlists: the
#: three external ports the runset's strict-port compare has to find named.
_TOP_PORTS = ["vdd", "vss", "vref"]


if __name__ == "__main__":
    # Only the SG13G2 core contains the metal-option trim ladder (#272).
    for pdk, convert_core in (
        ("sg13g2", convert_with_metal_options),
        ("sg13cmos5l", convert),
    ):
        design_dir = os.path.join(REPO_ROOT, "design")
        if pdk != "sg13g2":
            design_dir = os.path.join(design_dir, pdk)
        for cell, render in (
            ("bandgap_core", convert_core),
            ("bandgap_startup", convert),
            ("bandgap_amp", convert),
            ("bandgap_top", flatten),
        ):
            source = os.path.join(design_dir, "netlist", f"{cell}.spice")
            name = cell if pdk == "sg13g2" else f"{pdk}-{cell}"
            dest = os.path.join(REPO_ROOT, "layout", name, f"{name}.lvs_reference")
            _write(f"{dest}.spice", render(source, pdk=pdk))
            if cell == "bandgap_top":
                # The top's runset-dialect reference beside the curated one
                # (SG13G2: issue #352; SG13CMOS5L: issue #937).
                runset_pdk = f"{pdk}-runset"
                _write(
                    f"{dest}.runset.spice",
                    _flatten_runset(
                        source, _TOP_PORTS, runset_pdk, top=_RUNSET_TOP_CELLS[runset_pdk]
                    ),
                )
