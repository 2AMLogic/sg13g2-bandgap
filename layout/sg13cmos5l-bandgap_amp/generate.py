#!/usr/bin/env python3
"""Generate ``sg13cmos5l-bandgap_amp.gds`` -- physical layout of
``design/sg13cmos5l/bandgap_amp.sch`` (the SG13CMOS5L port; issue #74, redrawn
for the compensated amplifier in issue #1002).

Run from the repo root::

    uv run --with klayout python3 layout/sg13cmos5l-bandgap_amp/generate.py

Output is byte-for-byte deterministic (GDSII header timestamps disabled), so
re-running leaves ``git diff`` empty.

Devices, one-to-one against ``design/sg13cmos5l/netlist/bandgap_amp.spice``:

    MTAIL sg13_hv_pmos 10u/1u   g=nb   s=vdd  d=tail
    MP1   sg13_hv_pmos 20u/1u   g=in_p s=tail d=d1
    MP2   sg13_hv_pmos 20u/1u   g=in_n s=tail d=d2
    MP3   sg13_hv_pmos 10u/1u   g=pn   s=vdd  d=pn
    MP4   sg13_hv_pmos 10u/1u   g=pn   s=vdd  d=out
    MN1   sg13_hv_nmos 40u/4u   g=d2   s=vss  d=d1
    MN2   sg13_hv_nmos 40u/4u   g=d2   s=vss  d=d2
    MN3   sg13_hv_nmos 40u/4u   g=d1   s=vss  d=out
    MN4   sg13_hv_nmos 40u/4u   g=d2   s=vss  d=pn
    MPB   sg13_hv_pmos  5u/1u   g=nb   s=vdd  d=nb
    RB    rhigh         1u/1000u  nb -- vss
    MCOMP sg13_hv_pmos 10u/5u m=12   g=d1  s=d=b=out

Floorplan (~108 x 86 um, bottom to top)
---------------------------------------

::

    y=81, 72   MCOMP, 6 x 2 units, its own NWell tied to out
    y=63.8     ================= vdd rail =========================
    y=63       MPB   MTAIL              MP4     MP3
    y=52       <in_p     MP1                       MP2      in_n>
    y=40             MN1          (vss trunk)          MN2
    y=30             MN3                               MN4
    y=1..26    RB, a 42-leg serpentine
    y=-0.8     ================= vss rail =========================

Routing on one metal
--------------------

The curated ``sg13cmos5l`` deck models one routing metal and no via
(klayout-tools#1417). Horizontal runs are ``Metal1``; the long vertical runs
in the field left and right of the devices are ``GatPoly`` risers, joined to a
track only where a :func:`poly_tab` puts a ``Cont``, plus one
:func:`poly_underpass` where ``out`` crosses MTAIL's drain drop. No riser or
underpass crosses ``Activ``. ``klt extract`` reports each net whole and
distinct (``extract_report.json``).

The wells
---------

Two ``NWell`` shapes. One holds every PMOS whose body is ``vdd``; MCOMP's body
is ``out``, so its twelve units sit in a second well, tapped to ``out``. NMOS
bodies and RB's bulk are the substrate, tied to ``vss`` by one p+ tap on the
``vss`` trunk.

``build()`` returns ``(Builder, ports)``, a ``{net: pad_box}`` map of the
cell's five schematic ports, for ``bandgap_top`` (issue #76).
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common_sg13cmos5l import (  # noqa: E402
    L_GATPOLY,
    L_METAL1,
    L_NWELL,
    Builder,
    boundary_port,
    draw_hv_nmos,
    draw_hv_pmos,
    draw_rhigh,
    draw_substrate_tap,
    draw_well_tap,
    pad_center_x,
    poly_tab,
    poly_underpass,
    route_h,
    route_v,
)

TOP_CELL = "sg13cmos5l_bandgap_amp"
OUTPUT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "sg13cmos5l-bandgap_amp.gds"
)

#: Metal1 trunk / GatPoly riser width: ~2x the 0.16 um ``metal1``/``gatpoly``
#: width floor.
TRUNK_W = 0.30

#: Width of a ``GatPoly`` bar that extends a device's gate over field (to a tap
#: column, a riser, or the neighbouring device's gate).
GATE_LINK_W = 1.0

# Device sizes, from design/sg13cmos5l/netlist/bandgap_amp.spice (um).
W_TAIL, W_IN, W_MIRROR, W_BIAS = 10.0, 20.0, 10.0, 5.0
L_PMOS = 1.0
W_NMOS, L_NMOS = 40.0, 4.0
W_COMP, L_COMP = 10.0, 5.0
W_RB, L_RB = 1.0, 1000.0
#: MCOMP is ``m=12``: drawn as COMP_COLS x COMP_ROWS unit devices in parallel.
COMP_COLS, COMP_ROWS = 6, 2
#: RB's fold count. Even, so both terminals come out on the block's bottom row.
#: Few enough bends that the curated deck's extracted ``L`` (which applies the
#: line-width delta inside the bend term, ~0.043 um per bend short of the PDK
#: model :mod:`serpentine` plans to) stays within the 0.2 % fold tolerance.
RB_LEGS = 42

# Row centres, bottom to top (see the floorplan sketch above).
Y_RB = 1.2  # RB's stripe span starts here (its heads sit just below)
Y_NA = 30.0  # MN3 / MN4
Y_NB = 40.0  # MN1 / MN2
Y_P2 = 52.0  # MP1 / MP2
Y_P1 = 63.0  # MPB / MTAIL / MP4 / MP3
Y_COMP = (72.0, 81.0)  # the two MCOMP rows

# Device column centres.
X_NL, X_NR = 20.0, 70.0  # NMOS 2x2: MN3/MN1 left, MN4/MN2 right
X_MP1, X_MP2 = 20.0, 70.0
X_MPB, X_MTAIL, X_MP4, X_MP3 = 8.0, 24.0, 58.0, 74.0
X_COMP = tuple(6.0 + 13.0 * i for i in range(COMP_COLS))

# Horizontal Metal1 tracks.
Y_VSS_RAIL = -0.77
Y_OUT_LO = 35.0  # out (from MN3) and pn (from MN4), between the NMOS rows
Y_D2 = 45.0
Y_D1 = 47.0
Y_C3 = 58.0  # out to MP4 / pn to MP3, between the PMOS rows
Y_NBT = 60.0

# Vertical GatPoly riser columns, outside every Activ.
X_R_NB, X_R_OUT, X_R_D1 = -9.0, -6.0, -3.0
X_R_D2, X_R_PN = 92.0, 94.0

# Gate taps.
X_NB_TAB = 15.0  # on the MPB<->MTAIL gate bar
X_PN_TAB = 66.0  # on the MP4<->MP3 gate bar
X_D2_TAB = 43.0  # on MN1's gate, in the gap between the NMOS columns
X_IN_P_TAB, X_IN_N_TAB = 4.0, 83.0

#: The vss trunk, in the gap between the two NMOS columns.
X_VSS_TRUNK = 45.0
#: The p+ substrate tie on that trunk, between the two NMOS rows: it joins the
#: substrate (every NMOS body and RB's bulk) to ``vss``.
Y_SUB_TAP = 33.5
#: The vertical Metal1 tie joining MCOMP's four ``out`` bars.
X_COMP_TIE = 78.5

# The cell's left and right edges, where the ports sit (issue #76).
X_LEFT, X_RIGHT = -12.0, 96.0

#: The vdd well's two n+ taps (issues #240, #1013): LU.a allows 20 um from any
#: p+ diffusion to a tie. Each rises on Metal1 into the vdd rail.
X_WELL_TAPS = ((17.2, 61.0), (67.5, 60.5))
#: MCOMP's own well is tied to ``out`` (its bulk in the schematic): three taps
#: between the two device rows, each dropping onto the lower row's source bar.
X_COMP_TAPS = ((13.0, 76.5), (38.5, 76.5), (64.0, 76.5))


def build() -> Builder:
    b = Builder(TOP_CELL)

    # -- RB ------------------------------------------------------------------
    rb = draw_rhigh(b, "RB", W_RB, L_RB, 0.0, Y_RB, "nb", "vss", legs=RB_LEGS)

    # -- NMOS 2x2 ------------------------------------------------------------
    n = {
        name: draw_hv_nmos(b, name, W_NMOS, L_NMOS, x, y, gate, "vss", drain)
        for name, x, y, gate, drain in (
            ("MN3", X_NL, Y_NA, "d1", "out"),
            ("MN4", X_NR, Y_NA, "d2", "pn"),
            ("MN1", X_NL, Y_NB, "d2", "d1"),
            ("MN2", X_NR, Y_NB, "d2", "d2"),
        )
    }

    # -- the vdd-well PMOS devices --------------------------------------------
    p = {
        name: draw_hv_pmos(b, name, w, L_PMOS, x, y, g, s, d, draw_nwell=False)
        for name, w, x, y, g, s, d in (
            ("MP1", W_IN, X_MP1, Y_P2, "in_p", "tail", "d1"),
            ("MP2", W_IN, X_MP2, Y_P2, "in_n", "tail", "d2"),
            ("MPB", W_BIAS, X_MPB, Y_P1, "nb", "vdd", "nb"),
            ("MTAIL", W_TAIL, X_MTAIL, Y_P1, "nb", "vdd", "tail"),
            ("MP4", W_MIRROR, X_MP4, Y_P1, "pn", "vdd", "out"),
            ("MP3", W_MIRROR, X_MP3, Y_P1, "pn", "vdd", "pn"),
        )
    }
    _shared_well(b, p.values())
    well_taps = [draw_well_tap(b, x, y, "vdd") for x, y in X_WELL_TAPS]

    # -- MCOMP: 12 units in their own well, body on ``out`` -------------------
    comp = [
        [
            draw_hv_pmos(b, f"MCOMP{row * COMP_COLS + col}", W_COMP, L_COMP, x, y,
                         "d1", "out", "out", draw_nwell=False)
            for col, x in enumerate(X_COMP)
        ]
        for row, y in enumerate(Y_COMP)
    ]
    _shared_well(b, [unit for row in comp for unit in row])
    comp_taps = [draw_well_tap(b, x, y, "out") for x, y in X_COMP_TAPS]

    ports = _route(b, rb, n, p, comp, well_taps, comp_taps)
    return b, ports


def _shared_well(b: Builder, devices) -> None:
    """One ``NWell`` over every listed device, so their bodies are one net."""
    wells = [d["nwell"] for d in devices]
    b.box(
        L_NWELL,
        min(w[0] for w in wells), min(w[1] for w in wells),
        max(w[2] for w in wells), max(w[3] for w in wells),
    )


def _mid(pad: tuple[float, float, float, float]) -> float:
    """Y centre of a terminal pad."""
    return (pad[1] + pad[3]) / 2


def _route(
    b: Builder, rb: dict, n: dict, p: dict, comp: list,
    well_taps: list, comp_taps: list,
) -> dict[str, tuple[float, float, float, float]]:
    """Wire every schematic net; return the ``{net: pad_box}`` port map.

    The rule throughout: horizontal runs are ``Metal1``, long vertical runs
    outside the devices are ``GatPoly`` risers, so a riser passes under every
    track it does not join."""

    def m1_h(y, x0, x1):
        route_h(b, L_METAL1, y, x0, x1, width=TRUNK_W)

    def m1_v(x, y0, y1):
        route_v(b, L_METAL1, x, y0, y1, width=TRUNK_W)

    def riser(x, y0, y1):
        route_v(b, L_GATPOLY, x, y0, y1, width=TRUNK_W)

    # -- vdd: the top PMOS row's source pads, one rail out to the right edge.
    src = p["MPB"]["source_pad"]
    vdd_pad = (src[0], src[1], X_RIGHT, src[3])
    b.box(L_METAL1, *vdd_pad)
    for (x, _), tap in zip(X_WELL_TAPS, well_taps):
        m1_v(x, tap[3], vdd_pad[3])

    # -- vss: a bottom rail, a trunk up the NMOS column gap onto each NMOS
    # row's source bar, and RB's far end dropping onto the rail.
    vss_pad = (0.0, Y_VSS_RAIL - 0.13, X_NR + W_NMOS / 2, Y_VSS_RAIL + 0.13)
    b.box(L_METAL1, *vss_pad)
    for left, right in (("MN3", "MN4"), ("MN1", "MN2")):
        a, z = n[left]["source_pad"], n[right]["source_pad"]
        b.box(L_METAL1, a[0], a[1], z[2], a[3])
    m1_v(X_VSS_TRUNK, Y_VSS_RAIL, _mid(n["MN1"]["source_pad"]))
    draw_substrate_tap(b, X_VSS_TRUNK, Y_SUB_TAP, "vss")
    end_b = rb["end_b_pad"]
    m1_v((end_b[0] + end_b[2]) / 2, Y_VSS_RAIL, end_b[1])

    # -- tail: MP1/MP2 sources merged, MTAIL's drain dropping onto them.
    a, z = p["MP1"]["source_pad"], p["MP2"]["source_pad"]
    b.box(L_METAL1, a[0], a[1], z[2], a[3])
    m1_v(X_MTAIL, a[3], p["MTAIL"]["drain_pad"][1])

    # -- d1: MP1.drain -> MN1.drain; MN3's gate and both MCOMP gate rows on
    # one riser.
    m1_v(X_MP1, n["MN1"]["drain_pad"][3], p["MP1"]["drain_pad"][1])
    _gate_link(b, Y_NA, X_R_D1, n["MN3"]["gate_box"][0])
    riser(X_R_D1, Y_NA, Y_COMP[-1])
    poly_tab(b, X_R_D1, Y_D1)
    m1_h(Y_D1, X_R_D1, X_MP1)
    for y, row in zip(Y_COMP, comp):
        _gate_link(b, y, X_R_D1, row[0]["gate_box"][0])
        for left, right in zip(row, row[1:]):
            _gate_link(b, y, left["gate_box"][2], right["gate_box"][0])

    # -- d2: MP2.drain -> MN2.drain; the MN4 and MN2 gates share a riser to
    # the right of the NMOS, MN1's gate is tapped in the column gap.
    m1_v(X_MP2, n["MN2"]["drain_pad"][3], p["MP2"]["drain_pad"][1])
    for name, y in (("MN4", Y_NA), ("MN2", Y_NB)):
        _gate_link(b, y, n[name]["gate_box"][2], X_R_D2)
    riser(X_R_D2, Y_NA, Y_NB)
    poly_tab(b, X_R_D2, Y_NB)
    m1_v(X_R_D2, Y_NB, Y_D2)
    _gate_link(b, Y_NB, n["MN1"]["gate_box"][2], X_D2_TAB)
    poly_tab(b, X_D2_TAB, Y_NB)
    m1_v(X_D2_TAB, Y_NB, Y_D2)
    m1_h(Y_D2, X_D2_TAB, X_R_D2)

    # -- out: MN3.drain -> port, riser -> MP4.drain (passing under the tail
    # drop) and the MCOMP array.
    out_pad = boundary_port(b, "out", "left", X_LEFT, Y_OUT_LO)
    x_mn3 = 2.0
    m1_v(x_mn3, n["MN3"]["drain_pad"][3], Y_OUT_LO)
    m1_h(Y_OUT_LO, out_pad[2], x_mn3)
    y_bar = _mid(comp[0][0]["drain_pad"])
    poly_tab(b, X_R_OUT, Y_OUT_LO)
    riser(X_R_OUT, Y_OUT_LO, y_bar)
    poly_tab(b, X_R_OUT, Y_C3)
    x_under = (X_MTAIL - 2.0, X_MTAIL + 2.0)
    m1_h(Y_C3, X_R_OUT, x_under[0])
    poly_underpass(b, Y_C3, *x_under, width=TRUNK_W)
    m1_h(Y_C3, x_under[1], X_MP4)
    m1_v(X_MP4, Y_C3, p["MP4"]["drain_pad"][1])

    # MCOMP's source and drain bars, tied together at the right-hand end.
    poly_tab(b, X_R_OUT, y_bar)
    m1_h(y_bar, X_R_OUT, comp[0][0]["drain_pad"][0])
    bars = []
    for row in comp:
        for key in ("drain_pad", "source_pad"):
            a, z = row[0][key], row[-1][key]
            b.box(L_METAL1, a[0], a[1], X_COMP_TIE, a[3])
            bars.append(_mid(a))
    m1_v(X_COMP_TIE, min(bars), max(bars))
    for (x, _), tap in zip(X_COMP_TAPS, comp_taps):
        m1_v(x, _mid(comp[0][0]["source_pad"]), tap[1])

    # -- pn: MN4.drain -> riser -> MP3.drain and the MP4<->MP3 gate bar.
    x_mn4 = 88.0
    m1_v(x_mn4, n["MN4"]["drain_pad"][3], Y_OUT_LO)
    m1_h(Y_OUT_LO, x_mn4, X_R_PN)
    poly_tab(b, X_R_PN, Y_OUT_LO)
    riser(X_R_PN, Y_OUT_LO, Y_C3)
    poly_tab(b, X_R_PN, Y_C3)
    m1_h(Y_C3, X_PN_TAB, X_R_PN)
    _gate_link(b, Y_P1, p["MP4"]["gate_box"][2], p["MP3"]["gate_box"][0])
    poly_tab(b, X_PN_TAB, Y_P1)
    m1_v(X_PN_TAB, Y_C3, Y_P1)
    m1_v(72.0, Y_C3, p["MP3"]["drain_pad"][1])

    # -- nb: MPB and MTAIL gates, MPB's drain, and down to RB's near end.
    _gate_link(b, Y_P1, p["MPB"]["gate_box"][2], p["MTAIL"]["gate_box"][0])
    poly_tab(b, X_NB_TAB, Y_P1, net="nb")
    drain = p["MPB"]["drain_pad"]
    b.box(L_METAL1, pad_center_x(drain), drain[1], X_NB_TAB, drain[3])
    m1_v(X_NB_TAB, Y_NBT, Y_P1)
    m1_h(Y_NBT, X_R_NB, X_NB_TAB)
    end_a = rb["end_a_pad"]
    poly_tab(b, X_R_NB, Y_NBT)
    riser(X_R_NB, _mid(end_a), Y_NBT)
    poly_tab(b, X_R_NB, _mid(end_a))
    m1_h(_mid(end_a), X_R_NB, end_a[0])

    # -- in_p / in_n: the input pair's gates, out to the two side edges.
    in_p_pad = boundary_port(b, "in_p", "left", X_LEFT, Y_P2)
    _gate_link(b, Y_P2, X_IN_P_TAB, p["MP1"]["gate_box"][0])
    poly_tab(b, X_IN_P_TAB, Y_P2, net="in_p")
    m1_h(Y_P2, in_p_pad[2], X_IN_P_TAB)

    in_n_pad = boundary_port(b, "in_n", "right", X_RIGHT, Y_P2)
    _gate_link(b, Y_P2, p["MP2"]["gate_box"][2], X_IN_N_TAB)
    poly_tab(b, X_IN_N_TAB, Y_P2, net="in_n")
    m1_h(Y_P2, X_IN_N_TAB, in_n_pad[0])

    return {
        "vdd": vdd_pad,
        "vss": vss_pad,
        "out": out_pad,
        "in_p": in_p_pad,
        "in_n": in_n_pad,
    }


def _gate_link(b: Builder, y: float, x0: float, x1: float) -> None:
    """A ``GATE_LINK_W``-tall ``GatPoly`` bar at ``y``, over field only."""
    route_h(b, L_GATPOLY, y, x0, x1, width=GATE_LINK_W)


if __name__ == "__main__":
    builder, ports = build()
    builder.write(OUTPUT)
    print("ports:", {net: tuple(round(v, 3) for v in box) for net, box in ports.items()})
    print(f"wrote {OUTPUT}: bbox={builder.cell.dbbox()}")
