#!/usr/bin/env python3
"""Generate ``sg13cmos5l-bandgap_startup.gds`` -- physical layout of
``design/sg13cmos5l/bandgap_startup.sch`` (the SG13CMOS5L port, issue #74).

Drawn with ``layout/common_sg13cmos5l.py``'s primitives, the same deliberate
fork of ``layout/common.py`` ``sg13cmos5l-bandgap_core`` uses (see that
module's docstring for the three reasons this port does not share the SG13G2
primitives). Two of them landed for this cell: ``draw_hv_nmos`` (the core is
all-PMOS, so CMOS5L had no NMOS footprint before #74) and ``draw_rhigh``
(the core's only resistor flavour is ``rppd``).

Run from the repo root::

    uv run --with klayout python3 layout/sg13cmos5l-bandgap_startup/generate.py

Output is byte-for-byte deterministic (GDSII header timestamps disabled via
``SaveLayoutOptions.gds2_write_timestamps = False``), so re-running leaves
``git diff`` empty.

Devices instantiated, one-to-one against
``design/sg13cmos5l/netlist/bandgap_startup.spice``:

    RPU    rhigh w=1u l=1411.3u          -- pull-up (vdd -> det)
    MSENSE sg13_hv_nmos w=10u l=0.5u     -- det pulled down once sns1 rises
    MKFB   sg13_hv_nmos w=2u l=0.5u      -- kicks fb down while det is high

Floorplan
---------

Two rows. ``RPU``'s 1411.3 um of ``rhigh`` is folded into ``RPU_LEGS``
serpentine legs (issue #173), a roughly square block anchored at ``X_RPU``
whose even leg count leaves both terminal pads on its bottom row: ``vdd``
(end A) on the left, ``det`` (end B) on the right. The two NMOS sit in the
bottom row just past the block's right edge, at ``X_MSENSE`` and
``X_MKFB``, so ``det`` -- the only net in this cell with more than two
members -- never travels the resistor's length::

    y=8    RPU  folded block at X_RPU        (vdd at the bottom-left pad,
                                              det at the bottom-right pad)
    y=3    ---- det lane ----------------------------
    y=0    sns1 tab | MSENSE (X_MSENSE) | MKFB (X_MKFB) | det tab

``vdd`` (``RPU``'s end-A pad), ``sns1`` (``MSENSE``'s gate) and ``fb``
(``MKFB``'s drain) are all cell ports whose only in-cell member is the
terminal they name, so each is a labelled pad with nothing to route.

Single-metal and planar: this cell's net graph is a path, so unlike
``bandgap_amp`` it fits the curated deck's one-metal/no-via stack
(klayout-tools#1417) directly. ``MSENSE``'s gate bar escapes left and
``MKFB``'s escapes right, so the two gate nets -- ``sns1`` and ``det`` --
never share a poly corridor. That is true of the device floorplan alone;
``fb``'s own boundary-port escape (added for the ``bandgap_top`` assembly,
see below) does cross ``det``'s horizontal Metal1 lane, and that one
crossing is resolved with a vertical poly underpass rather than a second
metal.

Current LVS/extraction status is tracked in ``layout/README.md`` "Cell:
``sg13cmos5l-bandgap_startup``" rather than restated here.

Boundary ports for ``bandgap_top`` assembly (issue #76)
---------------------------------------------------------

``vdd`` (``RPU``'s own end-A pad) already sits flush against the cell's own
left edge, and ``vss`` (the merged NMOS source rail) already runs along the
bottom of the NMOS row -- both double as their own boundary pads.
``sns1``/``fb`` did not -- each is an interior tab (``sns1`` the gate tab at
``X_SNS1_TAB``, ``fb`` ``MKFB``'s own drain pad). Both get a dedicated
:func:`boundary_port`:

* ``sns1`` -- straight down from its own tap to the bottom edge. The tap
  sits 2 um clear of the ``vss`` rail's own left edge, so the drop needs
  no crossing at all.
* ``fb`` -- ``MKFB``'s own drain pad sits directly above the ``vss`` rail
  (whose x-span includes the pad's own x-position), so a straight drop down
  would short ``fb`` to ``vss``. Instead it jogs *up* first, crossing
  ``det``'s horizontal lane at ``Y_DET_LANE`` on a vertical poly underpass
  (``Y_FB_UNDERPASS``) up to ``Y_FB_JOG`` -- clear of ``det``'s own tap
  column, which only reaches ``Y_DET_LANE`` -- then right to the cell's
  right edge.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common_sg13cmos5l import (  # noqa: E402
    L_GATPOLY,
    L_METAL1,
    Builder,
    boundary_port,
    draw_hv_nmos,
    draw_rhigh,
    pad_center_x,
    poly_tab,
    route_h,
    route_v,
)

TOP_CELL = "sg13cmos5l_bandgap_startup"
OUTPUT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "sg13cmos5l-bandgap_startup.gds"
)

#: Routing width for every Metal1 trunk -- same value, and same rationale, as
#: ``sg13cmos5l-bandgap_core``'s: the curated deck's ``metal1.width.1`` floor
#: is 0.16 um and ``metal1.space.1`` is 0.18 um, and 0.30 um clears the width
#: floor with ~2x margin.
TRUNK_W = 0.30

# Row centres (see the floorplan sketch in this module's docstring).
# Issue #173: Y_RPU is now the *bottom edge* of RPU's folded core
# (draw_rhigh's (x0, y0) is its lower-left corner post-fold), not a straight
# bar's centreline. Its two Metal1 terminal pads hang 0.5 um below it, down
# to y=7.5 -- still well clear of the det lane at y=3.
Y_RPU = 8.0
Y_DET_LANE = 3.0
Y_MOS = 0.0

#: How many serpentine legs ``RPU``'s 1411.3 um of ``rhigh`` conductor is
#: folded into (issue #173). Chosen to make the folded block roughly square
#: (``legs = sqrt(l / pitch)`` ~ 31.7), rounded to an **even** count: that
#: keeps both terminals on the block's bottom row (odd counts leave end B
#: on top -- see ``_draw_poly_res``) and therefore keeps this cell's
#: `vdd`/`det` escape topology unchanged in kind. Identical count, and
#: identical resulting geometry, to the SG13G2 port's own ``RPU`` -- the
#: two cells draw the same device. The pre-fold aspect ratio and the #573
#: grid-constrained fold are recorded in ``layout/README.md``.
RPU_LEGS = 32

# Device sizes, read from design/sg13cmos5l/netlist/bandgap_startup.spice.
RPU_W, RPU_L = 1.0, 1411.3
MSENSE_W, MSENSE_L = 10.0, 0.5
MKFB_W, MKFB_L = 2.0, 0.5

# Column origins. RPU starts at x=0; the two NMOS sit just past its right
# edge. The pre-fold placement and the #173 -> #573 fold migration are
# recorded in ``layout/README.md`` "Cell: ``sg13cmos5l-bandgap_startup``".
X_RPU = 0.0
X_MSENSE = 59.0
X_MKFB = 84.0
#: ``sns1`` gate tab, ~1.8 um left of ``MSENSE``'s own gate endcap. The ~3 um
#: step from the folded block's right edge (Metal1 pads reach 48.94) clears
#: this tab's own 0.7 um-wide GatPoly landing pad against RPU's own end-B
#: head poly (which ends at 48.84) with ~2.8 um to spare -- checked, because
#: a tighter placement would merge the two conductors outright.
X_SNS1_TAB = 52.0
#: ``det`` gate tab, ~2.3 um right of ``MKFB``'s own gate endcap -- clear of
#: ``MKFB``'s ``fb`` drain pad (which ends at x=85) by >2 um.
X_DET_TAB = 87.5

# -- boundary ports for bandgap_top assembly (issue #76) -- see this
# module's own docstring "Boundary ports for bandgap_top assembly".
Y_SNS1_PORT = -1.2
#: fb jogs up to this height before turning right to the cell's own edge --
#: above det's own horizontal lane at Y_DET_LANE=3, which spans the entire
#: x_rpu_det..X_DET_TAB run and therefore crosses fb's own column. That
#: crossing is resolved with a vertical poly underpass spanning
#: Y_FB_UNDERPASS, the same single-metal crossing technique
#: bandgap_amp/bandgap_core use, oriented across a horizontal metal lane
#: instead of a vertical one. The underpass's own landing pads
#: (0.5 um square, at y=2.0 and y=4.0) are each centred 1.0 um off det's
#: lane centreline (y=3.0) and 2.0 um apart from each other, clearing
#: `metal1.space.1`'s 0.18 um floor against that lane's own Metal1 by a
#: wide margin -- a tighter first attempt (pads 0.25 um from the lane) did
#: not.
Y_FB_JOG = 6.0
Y_FB_UNDERPASS = (2.0, 4.0)
#: Keeps its 3.4 um clearance past ``MKFB``'s own ``fb`` drain pad (which
#: ends at x=85, set by ``X_MKFB``).
X_FB_PORT = 88.4


def build() -> Builder:
    b = Builder(TOP_CELL)

    rpu = draw_rhigh(b, "RPU", RPU_W, RPU_L, X_RPU, Y_RPU, end_a_net="vdd",
                     end_b_net="det", legs=RPU_LEGS)
    msense = draw_hv_nmos(
        b, "MSENSE", MSENSE_W, MSENSE_L, X_MSENSE, Y_MOS, "sns1", "vss", "det"
    )
    mkfb = draw_hv_nmos(b, "MKFB", MKFB_W, MKFB_L, X_MKFB, Y_MOS, "det", "vss", "fb")

    ports = _route(b, rpu, msense, mkfb)
    return b, ports


def _route(b: Builder, rpu: dict, msense: dict, mkfb: dict) -> dict[str, tuple[float, float, float, float]]:
    """Wire every schematic net. Only ``det`` and ``vss`` need routing at
    all; ``vdd``/``sns1``/``fb`` are ports whose single in-cell member the
    device primitives have already labelled.

    Returns the ``{net: pad_box}`` boundary-port map (issue #76) covering
    all four of this cell's schematic ports."""

    # -- vss: MSENSE and MKFB source pads (both at the bottom of their own
    # footprint, draw_hv_nmos's mirrored orientation), merged by one Metal1
    # bar spanning the row. The pads carry their own "vss" Metal1.pin labels
    # already; this bar only makes the two one physically-connected shape.
    # Already flush with the cell's own bottom edge, so this rail doubles
    # as vss's own boundary pad (issue #76).
    src = msense["source_pad"]
    vss_pad = (src[0], src[1], mkfb["source_pad"][2], src[3])
    b.box(L_METAL1, *vss_pad)

    # -- det: RPU's right head -> MSENSE.drain -> MKFB.gate, via one
    # horizontal lane at Y_DET_LANE. The drop off RPU's head is centred on
    # that pad rather than on the bar's own axis, and the drop into
    # MSENSE's drain lands wholly inside that pad -- both for the reason
    # bandgap_core's first DRC run established (a stem that overhangs its
    # landing pad's edge makes the join a step, and `metal1.width.1` flags
    # the notch).
    x_rpu_det = pad_center_x(rpu["end_b_pad"])
    route_v(b, L_METAL1, x_rpu_det, Y_DET_LANE, rpu["end_b_pad"][1], width=TRUNK_W)
    # The lane starts at RPU's own drop column, left of the whole MOS
    # cluster, and stays clear of `sns1`'s own tab column (X_SNS1_TAB) --
    # that tab's Metal1 never rises above y=0.25, 2.75 um below this lane.
    route_h(b, L_METAL1, Y_DET_LANE, min(X_MSENSE, x_rpu_det), X_DET_TAB, width=TRUNK_W)
    route_v(b, L_METAL1, X_MSENSE, msense["drain_pad"][3], Y_DET_LANE, width=TRUNK_W)

    # MKFB's gate escapes right, out from under its own drain pad, to a tab
    # the det lane drops onto. poly_tab must land on field, never over
    # Activ: X_DET_TAB is 2.5 um right of MKFB's diffusion edge.
    route_h(b, L_GATPOLY, Y_MOS, mkfb["gate_box"][2], X_DET_TAB, width=TRUNK_W)
    poly_tab(b, X_DET_TAB, Y_MOS)
    route_v(b, L_METAL1, X_DET_TAB, Y_MOS, Y_DET_LANE, width=TRUNK_W)

    # -- sns1: MSENSE's gate, escaping left to a labelled tab. Without it the
    # net would extract as an anonymous `$N` -- the curated deck declares
    # `poly_label=None`, so a gate net can only be named through a Metal1
    # pad contacted to its poly (same gap bandgap_core's `fb` tap works
    # around, and the same one layout/README.md records for SG13G2's `det`).
    route_h(b, L_GATPOLY, Y_MOS, X_SNS1_TAB, msense["gate_box"][0], width=TRUNK_W)
    sns1_tab = poly_tab(b, X_SNS1_TAB, Y_MOS, net="sns1")
    # Boundary port (issue #76): straight down to the bottom edge, 2 um
    # clear of the vss rail's own left edge, so no crossing is needed.
    sns1_pad = boundary_port(b, "sns1", "bottom", Y_SNS1_PORT, X_SNS1_TAB)
    route_v(b, L_METAL1, X_SNS1_TAB, sns1_pad[3], sns1_tab[1], width=TRUNK_W)

    # Boundary port (issue #76): fb's own drain pad sits directly above the
    # vss rail, so it jogs up first, then right to the cell's own edge --
    # crossing det's own horizontal lane (Y_DET_LANE) on a vertical poly
    # underpass. See Y_FB_JOG/Y_FB_UNDERPASS above.
    x_fb = pad_center_x(mkfb["drain_pad"])
    fb_pad = boundary_port(b, "fb", "right", X_FB_PORT, Y_FB_JOG)
    route_v(b, L_METAL1, x_fb, mkfb["drain_pad"][3], Y_FB_UNDERPASS[0], width=TRUNK_W)
    poly_tab(b, x_fb, Y_FB_UNDERPASS[0])
    route_v(b, L_GATPOLY, x_fb, Y_FB_UNDERPASS[0], Y_FB_UNDERPASS[1], width=TRUNK_W)
    poly_tab(b, x_fb, Y_FB_UNDERPASS[1])
    route_v(b, L_METAL1, x_fb, Y_FB_UNDERPASS[1], Y_FB_JOG, width=TRUNK_W)
    route_h(b, L_METAL1, Y_FB_JOG, x_fb, fb_pad[0], width=TRUNK_W)

    # vdd's own boundary pad (issue #76): RPU's own end-A pad (the folded
    # block's bottom-left terminal) already sits flush with the cell's own
    # left edge, so it doubles as vdd's own boundary pad -- no new geometry
    # needed.
    vdd_pad = rpu["end_a_pad"]

    return {
        "vdd": vdd_pad,
        "vss": vss_pad,
        "sns1": sns1_pad,
        "fb": fb_pad,
    }


if __name__ == "__main__":
    builder, ports = build()
    builder.write(OUTPUT)
    print("ports:", {net: tuple(round(v, 3) for v in box) for net, box in ports.items()})
    print(f"wrote {OUTPUT}: bbox={builder.cell.dbbox()}")
