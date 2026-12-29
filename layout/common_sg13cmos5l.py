"""Shared ``klayout.db`` drawing primitives for the **SG13CMOS5L** port's
``layout/sg13cmos5l-*/generate.py`` (issue #66, phase 3/4).

A deliberate **fork** of ``layout/common.py`` (this repo's SG13G2 primitives),
not an extension of it, for three reasons that make a single shared module
actively misleading rather than merely awkward:

1. **A different layer table.** The GDS numbers happen to coincide for the
   layers both PDKs share, but CMOS5L's table is genuinely smaller --
   ``Metal5``/``TopMetal2``/``TopVia2``/``Via4`` do not exist, and the
   HBT-specific layers ``common.py`` uses (``EmWind`` 33/0 for
   ``draw_npn13g2``) are *forbidden* in CMOS5L
   (``libs.tech/klayout/tech/lvs/rule_decks/cmos5l_forbidden_check.lvs``
   aborts LVS on them). Sharing a module would leave a forbidden-layer
   constant one careless import away.
2. **A different net-label layer.** ``klt``'s curated ``sg13cmos5l`` deck
   reads net names from ``Metal1.pin`` **(8, 2)**
   (``EXTRACTION_DECK.metal_labels=((8, 2),)``) and well names from
   ``NWell.pin`` **(31, 2)** (``well_label=(31, 2)``) -- *not* the
   ``Metal1.text``/``Metal2.text`` ``(8, 25)``/``(10, 25)`` pair the
   ``sg13g2`` deck reads and ``common.py`` therefore draws. A layout that
   labels the wrong layer extracts every net as an anonymous ``$N``, which
   is exactly the trap issue #20 already fell into once on the SG13G2 side.
   The one place ``(8, 25)`` is drawn here is a top-level *port*, which the
   PDK's own KLayout LVS runset reads from ``Metal1.text`` alone
   (:meth:`Builder.port_label`, issue #937); the curated deck ignores it.
3. **A different device set.** CMOS5L has no SiGe HBT at all (only
   ``pnpMPA``, per DR-0004 and ``design/sg13cmos5l/bandgap_core.sch``), so
   ``draw_npn13g2`` has no CMOS5L counterpart; the substrate-PNP footprint
   :func:`draw_pnpmpa` draws instead is a completely different stack
   (emitter p+ ``Activ`` in ``NWell``, n+ base ring inside the same well,
   p+ substrate collector ring outside it).

Every ``(layer, datatype)`` pair below is read directly from the resolved
**CMOS5L** technology's own layer-properties file
(``ihp-sg13cmos5l/libs.tech/klayout/tech/sg13cmos5l.lyp``, IHP release
v0.2.0 as installed at ``~/share/pdk/ihp-sg13cmos5l``), not copied from
``layout/common.py`` and not assumed identical to SG13G2's -- see
``layout/README.md`` "SG13CMOS5L layer numbers" for the read-off table.

Device dimensions are likewise read from CMOS5L's **own** PyCell sources
(``libs.tech/klayout/python/sg13cmos5l_pycell_lib/ihp/{pmosHV,pnpMPA,rppd}_code.py``)
and its own ``sg13cmos5l_tech.json`` ``techParams`` table, cited per
constant below. As with ``layout/common.py``, what these functions draw is
a *simplified representative* footprint -- correct layer stack, correct
device-defining dimensions, contacts and terminal pads -- not a
re-implementation of each PCell's full geometry (guard-ring corner
stitching, thermal pseudo-layers, per-contact arrays sized by the PCell's
own packing loop). See ``layout/README.md`` "What this layout is / is not".
"""

from __future__ import annotations

import klayout.db as kdb
from _klayout_builder_base import (  # noqa: F401
    BuilderBase,
    route_h,
    route_v,
)
from serpentine import fold_plan, poly_res_core_geometry

# --------------------------------------------------------------------------- #
# SG13CMOS5L GDS layer numbers, read from
# ihp-sg13cmos5l/libs.tech/klayout/tech/sg13cmos5l.lyp's own <name>/<source>
# entries (IHP release v0.2.0, ~/share/pdk/ihp-sg13cmos5l).
# --------------------------------------------------------------------------- #
L_ACTIV = (1, 0)
L_GATPOLY = (5, 0)
L_CONT = (6, 0)
L_NSD = (7, 0)
L_METAL1 = (8, 0)
# `klt`'s curated sg13cmos5l deck's own net-name layer:
# `klayout_tools.decks.sg13cmos5l.EXTRACTION_DECK.metal_labels == ((8, 2),)`
# ("Metal1.pin" in the .lyp table) -- deliberately different from the
# sg13g2 deck's (8, 25) "Metal1.text". Drawn here as *text only*, never as
# a box: CMOS5L's own PCells also place pin *rectangles* on this layer, a
# convention this simplified layout does not follow (it would add shapes
# `klt extract` reads as labels' host geometry for no benefit here).
L_METAL1_PIN = (8, 2)
# The PDK's own KLayout LVS runset's net-name layer: `metal1_text = labels(8, 25)`
# in ihp-sg13cmos5l/libs.tech/klayout/tech/lvs/rule_decks/layers_definitions.lvs
# (IHP-Open-PDK f7bca32694fe, sim/pdk-sg13cmos5l.json's pin) -- the layer point
# 2 above names as the one `layout/common.py` draws. The runset reads no text
# from (8, 2) (`metal1_pin = get_polygons(8, 2)` is a polygon layer, used only
# by the MoM capacitor derivations), so a top-level port its strict-port
# compare must see is named on both (:meth:`Builder.port_label`, issue #937);
# every leaf-internal net name stays on (8, 2) alone. Text only, like
# L_METAL1_PIN.
L_METAL1_TEXT = (8, 25)
L_PSD = (14, 0)
L_SALBLOCK = (28, 0)
L_NWELL = (31, 0)
# `EXTRACTION_DECK.well_label == (31, 2)` ("NWell.pin"), the deck's own
# well-net-naming layer -- the sg13g2 deck declares `well_label=None` and
# has no counterpart at all.
L_NWELL_PIN = (31, 2)
L_THICKGATEOX = (44, 0)
L_TEXT = (63, 0)
L_EXTBLOCK = (111, 0)
L_POLYRES = (128, 0)

LAYER_NAMES: dict[tuple[int, int], str] = {
    L_ACTIV: "Activ.drawing",
    L_GATPOLY: "GatPoly.drawing",
    L_CONT: "Cont.drawing",
    L_NSD: "nSD.drawing",
    L_METAL1: "Metal1.drawing",
    L_METAL1_PIN: "Metal1.pin",
    L_METAL1_TEXT: "Metal1.text",
    L_PSD: "pSD.drawing",
    L_SALBLOCK: "SalBlock.drawing",
    L_NWELL: "NWell.drawing",
    L_NWELL_PIN: "NWell.pin",
    L_THICKGATEOX: "ThickGateOx.drawing",
    L_TEXT: "TEXT.drawing",
    L_EXTBLOCK: "EXTBlock.drawing",
    L_POLYRES: "PolyRes.drawing",
}

# --------------------------------------------------------------------------- #
# CMOS5L process constants, read from
# libs.tech/klayout/python/sg13cmos5l_pycell_lib/sg13cmos5l_tech.json's own
# `techParams` table (the same table each PCell above reads at generate
# time), not from SG13G2's and not guessed.
# --------------------------------------------------------------------------- #
CNT_A = 0.16  # Cnt_a  -- contact size
CNT_B = 0.18  # Cnt_b  -- contact-to-contact space
CNT_C = 0.07  # Cnt_c  -- Activ enclosure of Cont
M1_C1 = 0.05  # M1_c1  -- Metal1 endcap over contact row
PSD_C = 0.18  # pSD_c  -- pSD enclosure of p+ Activ in NWell
PSD_I1 = 0.40  # pSD_i1 -- pSD enclosure of a PFET gate
NW_C1 = 0.62  # NW_c1  -- NWell enclosure of p+ Activ
GAT_C = 0.18  # Gat_c  -- GatPoly overlap of Activ (gate endcap)
TGO_A = 0.27  # TGO_a  -- ThickGateOx overlay over Activ
TGO_C = 0.34  # TGO_c  -- ThickGateOx overlay over GatPoly

#: Contact pitch used by :func:`cont_array` -- ``Cnt_a + Cnt_b``, the same
#: pitch CMOS5L's own ``contactArray()`` helper packs a contact row on.
CONT_PITCH = CNT_A + CNT_B


class Builder(BuilderBase):
    """``kdb.Layout``/cell/layer setup plus small box/label/text primitives.

    Micron-in, database-unit-out (``dbu = 0.001``, i.e. 1 nm -- matching
    ``sg13cmos5l.lyt``'s own ``<dbu>0.001</dbu>`` and `klt`'s
    ``decks.get_nominal_dbu("sg13cmos5l") == 0.001``), same convention as
    ``layout/common.py``'s own ``Builder``. ``__init__``/``_u``/``box``/
    ``write`` are inherited from :class:`_klayout_builder_base.BuilderBase`;
    ``ring``/``net_label``/``port_label``/``annotate`` are CMOS5L-specific.
    """

    def __init__(self, top_cell: str, layout: kdb.Layout | None = None) -> None:
        super().__init__(top_cell, LAYER_NAMES, layout=layout)

    def ring(
        self,
        layer: tuple[int, int],
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        width: float,
        open_top: bool = False,
    ) -> None:
        """Draw a rectangular ring whose *outer* edge is ``(x0, y0, x1, y1)``
        and whose walls are ``width`` microns thick, as four (or, with
        ``open_top``, three) separate boxes.

        ``open_top=True`` omits the top wall, leaving a gap an inner
        terminal's escape route can pass through without shorting to the
        ring -- what :func:`draw_pnpmpa` needs for the emitter Metal1 pad
        trapped inside the base/collector rings (CMOS5L's own ``pnpMPA``
        PCell closes both rings, because a PCell has no route to get out
        through; this layout has to).
        """
        self.box(layer, x0, y0, x0 + width, y1)  # left wall
        self.box(layer, x1 - width, y0, x1, y1)  # right wall
        self.box(layer, x0, y0, x1, y0 + width)  # bottom wall
        if not open_top:
            self.box(layer, x0, y1 - width, x1, y1)

    def net_label(self, text: str, x: float, y: float) -> None:
        """Place a net name on ``Metal1.pin`` (8, 2) -- the layer the curated
        ``sg13cmos5l`` deck's ``EXTRACTION_DECK.metal_labels`` actually reads
        for net naming. Must land on a real ``Metal1.drawing`` shape (the
        deck's ``connect(metals[0], metal_labels[0])``) to name anything."""
        idx = self._layers[L_METAL1_PIN]
        self.cell.shapes(idx).insert(kdb.Text(text, self._u(x), self._u(y)))

    def port_label(self, text: str, x: float, y: float) -> None:
        """Name a top-level external port on both net-name layers this layout
        is read through: :meth:`net_label`'s ``Metal1.pin`` (8, 2), which the
        curated ``sg13cmos5l`` deck reads, and ``Metal1.text`` (8, 25), which
        the PDK's own KLayout LVS runset reads (``metal1_text = labels(8, 25)``
        in ``rule_decks/layers_definitions.lvs``). Under ``"engine":
        "klayout-runset"`` a top named on 8/2 alone extracts with zero pins
        and strict-port mode fails an otherwise-correct compare with
        ``port.name_mismatch`` on every port (klayout-tools#9438, issue #937).
        The point must land on a real ``Metal1.drawing`` shape of the net, as
        for :meth:`net_label`. For the assembly's own ports only: leaf
        net names stay on 8/2 alone."""
        self.net_label(text, x, y)
        idx = self._layers[L_METAL1_TEXT]
        self.cell.shapes(idx).insert(kdb.Text(text, self._u(x), self._u(y)))

    def annotate(self, text: str, x: float, y: float) -> None:
        """Human-readable annotation on ``TEXT.drawing`` (63, 0) -- read by
        nothing in the DRC/LVS flow, drawn so the GDS is legible in a
        viewer (the same role ``layout/common.py``'s ``L_TEXT`` labels
        play)."""
        idx = self._layers[L_TEXT]
        self.cell.shapes(idx).insert(kdb.Text(text, self._u(x), self._u(y)))


def cont_array(b: Builder, x0: float, y0: float, x1: float, y1: float) -> None:
    """Fill ``(x0, y0)-(x1, y1)`` with ``Cnt_a``-sized contacts on a
    ``Cnt_a + Cnt_b`` pitch, centred in the box -- a simplified stand-in for
    CMOS5L's own ``contactArray()`` helper (``ihp/geometry.py``), which packs
    the same size/pitch but additionally switches to the wider ``Cnt_b1``
    spacing once the landing area is large enough. Draws nothing if the box
    cannot hold a single contact.
    """
    span_x, span_y = x1 - x0, y1 - y0
    nx = int((span_x + CNT_B + 1e-9) // CONT_PITCH)
    ny = int((span_y + CNT_B + 1e-9) // CONT_PITCH)
    if nx < 1 or ny < 1:
        return
    used_x = nx * CONT_PITCH - CNT_B
    used_y = ny * CONT_PITCH - CNT_B
    ox = x0 + (span_x - used_x) / 2
    oy = y0 + (span_y - used_y) / 2
    for i in range(nx):
        for j in range(ny):
            cx = ox + i * CONT_PITCH
            cy = oy + j * CONT_PITCH
            b.box(L_CONT, cx, cy, cx + CNT_A, cy + CNT_A)


# Well-tap geometry constants (issue #240). The CMOS5L counterpart of
# ``layout/common.py``'s own ``TAP_*`` block (its issues #155/#184 comment,
# q.v. for the SG13G2 per-device construction these values were proven on):
# an n+ well tie is one small ``Activ`` island covered by ``nSD`` (the
# deck-derived ``tap_nplus`` boolean klt's curated ``sg13cmos5l`` deck itself
# uses, klayout-tools#1414 -- ``nSD``-covered ``Activ`` inside ``NWell``),
# contacted through one ``Cont`` up to a ``Metal1`` pad the caller wires into
# the well's supply rail. Every floor is the same value in both decks'
# ``DECK`` lists (``activ.width.1`` 0.15 / ``activ.space.1`` 0.21 /
# ``metal1.width.1`` 0.16 / ``cont.width.1`` 0.16 -- the cmos5l DRC scripts
# are symlinks into the pinned sibling ``ihp-sg13g2`` checkout, see the deck
# module's own docstring), so the proven SG13G2 sizing transfers unchanged.
TAP_ACTIV_UM = 0.36  # tap island edge: 0.1296 um^2 >= native Act.d 0.122 um^2 (issue #1013)
TAP_IMPLANT_MARGIN_UM = 0.1  # nSD overhang past the Activ island on every side
TAP_CONT_UM = 0.16  # the one contact: = CNT_A / cont.width.1 floor
TAP_NWELL_MARGIN_UM = 0.1  # how far the shared NWell must extend past the nSD


def draw_well_tap(
    b: Builder,
    x0: float,
    y0: float,
    net: str,
) -> tuple[float, float, float, float]:
    """Draw one n+ well-tap island (issue #240) -- the ``Activ`` + ``nSD`` +
    ``Cont`` + ``Metal1``-pad construction ``klt``'s curated ``sg13cmos5l``
    deck recognises as ``tap_nplus`` (``nSD``-covered ``Activ`` inside
    ``NWell`` -- ``decks/sg13cmos5l.py``'s own derivation, klayout-tools
    #1414), labelled ``net`` on ``Metal1.pin`` (8, 2), and return the tap's
    own ``Metal1`` pad as an ``(x0, y0, x1, y1)`` box for the caller's
    routing pass.

    Why a standalone primitive rather than geometry inside
    :func:`draw_hv_pmos` (the SG13G2 side embeds its tap in
    ``draw_hv_mos``): every CMOS5L caller draws its PMOS row in one shared
    ``NWell`` (``draw_nwell=False`` + one caller-drawn well box), and a
    shared well needs one tap placed in the *floorplan's* field space --
    between devices, clear of every leg's own ``Activ``/``GatPoly``/
    ``ThickGateOx`` -- which a per-device drawing function cannot know. The
    caller contracts instead:

    * place the tap **inside** the shared ``NWell`` (the deck's tap
      derivation clips to the well: an ``nSD`` island outside every well is
      substrate doping, not a tap), with ``TAP_IMPLANT_MARGIN_UM`` +
      ``TAP_NWELL_MARGIN_UM`` of well past the ``nSD`` on every side;
    * keep it clear of every device's own geometry (``Activ`` by
      ``activ.space.1`` 0.21 um, and off the legs' ``ThickGateOx`` boxes --
      a tap is not a thick-oxide device, and keeping it off the marker
      keeps ``klt extract``'s ``voltage_domain_warnings`` silent for it);
    * wire the returned pad into the ``net`` supply rail with ordinary
      ``Metal1`` routing (a ``Metal1`` crossing over a ``GatPoly`` route is
      fine -- no ``Cont`` means no connection).
    """
    x_lo, x_hi = x0 - TAP_ACTIV_UM / 2, x0 + TAP_ACTIV_UM / 2
    y_lo, y_hi = y0 - TAP_ACTIV_UM / 2, y0 + TAP_ACTIV_UM / 2
    b.box(L_ACTIV, x_lo, y_lo, x_hi, y_hi)
    b.box(
        L_NSD,
        x_lo - TAP_IMPLANT_MARGIN_UM,
        y_lo - TAP_IMPLANT_MARGIN_UM,
        x_hi + TAP_IMPLANT_MARGIN_UM,
        y_hi + TAP_IMPLANT_MARGIN_UM,
    )
    half = TAP_CONT_UM / 2
    b.box(L_CONT, x0 - half, y0 - half, x0 + half, y0 + half)
    pad = (x_lo, y_lo, x_hi, y_hi)
    b.box(L_METAL1, *pad)
    b.net_label(net, x0, y0)
    return pad


def draw_substrate_tap(
    b: Builder,
    x0: float,
    y0: float,
    net: str,
) -> tuple[float, float, float, float]:
    """Draw one p+ substrate-tie island and return its ``Metal1`` pad.

    The substrate counterpart of :func:`draw_well_tap`: ``pSD``-covered
    ``Activ`` *outside* every ``NWell`` (the curated ``sg13cmos5l`` deck's
    ``tap_pplus``), one ``Cont`` and a ``Metal1`` pad labelled ``net``. It
    joins the deck's substrate global -- every NMOS body and poly-resistor
    bulk -- to ``net``. The caller keeps it clear of wells and devices and
    wires the pad into the ``net`` rail.
    """
    half_activ = TAP_ACTIV_UM / 2
    half_psd = half_activ + TAP_IMPLANT_MARGIN_UM
    half_cont = TAP_CONT_UM / 2
    pad = (x0 - half_activ, y0 - half_activ, x0 + half_activ, y0 + half_activ)
    b.box(L_ACTIV, *pad)
    b.box(L_PSD, x0 - half_psd, y0 - half_psd, x0 + half_psd, y0 + half_psd)
    b.box(L_CONT, x0 - half_cont, y0 - half_cont, x0 + half_cont, y0 + half_cont)
    b.box(L_METAL1, *pad)
    b.net_label(net, x0, y0)
    return pad


def draw_hv_pmos(
    b: Builder,
    name: str,
    w_um: float,
    l_um: float,
    x0: float,
    y0: float,
    gate_net: str,
    source_net: str,
    drain_net: str,
    draw_nwell: bool = True,
) -> dict:
    """Draw a simplified single-finger ``sg13_hv_pmos`` footprint.

    Layer stack taken from CMOS5L's own ``pmosHV_code.py`` ``genLayout()``:
    ``Activ`` (1/0) channel+source/drain, ``GatPoly`` (5/0) gate with a
    ``Gat_c`` (0.18 um) endcap past the diffusion, ``pSD`` (14/0) p+ implant
    enclosing the diffusion by ``pSD_c`` (0.18 um) and the gate by
    ``pSD_i1`` (0.40 um), ``NWell`` (31/0) enclosing the diffusion by
    ``NW_c1`` (0.62 um), and ``ThickGateOx`` (44/0) -- the layer that makes
    this the **HV** (thick-gate-oxide) flavour the schematic instantiates
    rather than the LV one -- sized per the PCell's own rule (the larger of
    its ``TGO_a``/``TGO_c`` overlays and the NWell extent).

    ``ThickGateOx`` is drawn deliberately, knowing `klt`'s curated
    ``sg13cmos5l`` deck does **not** model it: that deck's
    ``EXTRACTION_DECK.mos_flavours`` is empty (LV-only starter), so it binds
    this transistor to the plain ``pfet`` class regardless. Drawing the
    marker makes `klt` itself report the gap -- ``klt extract``/``klt drc``
    emit a ``voltage_domain_warnings`` entry for any MOS geometry
    overlapping a registered-but-unmodelled marker (44/0 is registered in
    ``decks.get_unmodeled_voltage_markers("sg13cmos5l")``) -- rather than
    hiding an HV device behind LV-looking geometry that reads clean. See
    ``layout/README.md`` "HV flavour: drawn, not modelled".

    ``draw_nwell=False`` suppresses the per-device well so a caller can draw
    one shared ``NWell`` across a matched mirror row instead (what
    ``sg13cmos5l-bandgap_core`` does for ``M1``/``M2``/``M3``): three
    separate wells would extract as three separate, unrelated body nets for
    a schematic that ties all three bodies to the same ``vdd``.

    Returns this device's terminal geometry for the caller's routing pass:
    ``source_pad``/``drain_pad`` (``(x0, y0, x1, y1)`` Metal1 boxes),
    ``gate_box`` (the drawn ``GatPoly`` rectangle), ``gate_y_lo``/
    ``gate_y_hi`` (the channel-length band a poly route may widen within),
    ``nwell`` (the well box, or the box a shared well must cover when
    ``draw_nwell=False``), and ``width``.
    """
    ext = 0.4  # source/drain diffusion extension past the gate edge
    x_lo, x_hi = x0 - w_um / 2, x0 + w_um / 2
    y_lo, y_hi = y0 - (l_um / 2 + ext), y0 + (l_um / 2 + ext)

    b.box(L_ACTIV, x_lo, y_lo, x_hi, y_hi)

    gate_box = (x_lo - GAT_C, y0 - l_um / 2, x_hi + GAT_C, y0 + l_um / 2)
    b.box(L_GATPOLY, *gate_box)

    # p+ implant: enclose the diffusion by pSD_c, the gate by pSD_i1.
    b.box(
        L_PSD,
        min(x_lo - PSD_C, gate_box[0] - PSD_I1),
        y_lo - PSD_C,
        max(x_hi + PSD_C, gate_box[2] + PSD_I1),
        y_hi + PSD_C,
    )

    nwell = (x_lo - NW_C1, y_lo - NW_C1, x_hi + NW_C1, y_hi + NW_C1)
    if draw_nwell:
        b.box(L_NWELL, *nwell)

    # ThickGateOx: max(TGO overlay, NWell extent), per pmosHV_code.py's own
    # "now check, if NWell is drawn bigger" branch.
    b.box(
        L_THICKGATEOX,
        min(x_lo - TGO_A, nwell[0]),
        min(y_lo - TGO_C, nwell[1]),
        max(x_hi + TGO_A, nwell[2]),
        max(y_hi + TGO_C, nwell[3]),
    )

    # Source (top) and drain (bottom) contact rows + Metal1 pads.
    source_pad = (x_lo, y_hi - (CNT_A + 2 * M1_C1), x_hi, y_hi)
    b.box(L_METAL1, *source_pad)
    cont_array(b, x_lo + CNT_C, y_hi - CNT_C - CNT_A, x_hi - CNT_C, y_hi - CNT_C)
    b.net_label(source_net, x0, (source_pad[1] + source_pad[3]) / 2)

    drain_pad = (x_lo, y_lo, x_hi, y_lo + (CNT_A + 2 * M1_C1))
    b.box(L_METAL1, *drain_pad)
    cont_array(b, x_lo + CNT_C, y_lo + CNT_C, x_hi - CNT_C, y_lo + CNT_C + CNT_A)
    b.net_label(drain_net, x0, (drain_pad[1] + drain_pad[3]) / 2)

    b.annotate(f"{name}(sg13_hv_pmos w={w_um}u l={l_um}u g={gate_net})", x0, y_hi + 0.8)
    return {
        "width": x_hi - x_lo,
        "source_pad": source_pad,
        "drain_pad": drain_pad,
        "gate_box": gate_box,
        "gate_y_lo": y0 - l_um / 2,
        "gate_y_hi": y0 + l_um / 2,
        "nwell": nwell,
    }


def draw_hv_nmos(
    b: Builder,
    name: str,
    w_um: float,
    l_um: float,
    x0: float,
    y0: float,
    gate_net: str,
    source_net: str,
    drain_net: str,
) -> dict:
    """Draw a simplified single-finger ``sg13_hv_nmos`` footprint (issue #74).

    Layer stack taken from CMOS5L's own ``nmosHV_code.py`` ``genLayout()``,
    which -- unlike ``pmosHV_code.py`` -- declares **only** ``Activ`` (1/0),
    ``GatPoly`` (5/0), ``Cont`` (6/0), ``Metal1`` (8/0) and ``ThickGateOx``
    (44/0): no implant marker and no well. That is not an omission in this
    transcription, it is how the PDK draws an NMOS. In SG13's layer scheme
    ``pSD`` (14/0) is the *only* drawn implant mask and n+ is its complement,
    and the NMOS body is the p-substrate itself, so an NMOS is
    ``Activ`` outside every ``NWell`` with no ``pSD`` over it. The curated
    ``sg13cmos5l`` deck models exactly that split ("NMOS = active outside
    nwell, PMOS = active inside nwell", ``decks/sg13cmos5l.py``'s own
    ``EXTRACTION_DECK`` comment), so drawing an implant here would be both
    wrong against the PCell and invisible to the extractor.

    **Source and drain are mirrored relative to :func:`draw_hv_pmos`** --
    source at the *bottom* of the footprint, drain at the *top*. Every NMOS
    in this port's two CMOS5L cells has its source on ``vss`` and its drain
    facing a PMOS above it (``bandgap_amp``'s four load/output devices,
    ``bandgap_startup``'s ``MSENSE``/``MKFB``), so the mirrored orientation
    puts a shared ``vss`` rail directly under the row and every drain
    connection on the side it has to travel to. The dict this returns keeps
    the same ``source_pad``/``drain_pad`` key names, so a caller reads the
    terminal it means rather than a y-position.

    ``ThickGateOx`` is drawn for the same reason :func:`draw_hv_pmos` draws
    it (see that function's docstring): the deck's ``mos_flavours`` is empty,
    so this binds to the plain ``nfet`` class regardless, but drawing the
    real marker makes `klt` report the unmodelled-HV gap itself instead of
    hiding an HV device behind LV-looking geometry.

    Returns the same shape :func:`draw_hv_pmos` does, minus ``nwell`` (this
    device has none): ``source_pad``/``drain_pad`` Metal1 boxes, ``gate_box``,
    ``gate_y_lo``/``gate_y_hi`` and ``width``.
    """
    ext = 0.4  # source/drain diffusion extension past the gate edge
    x_lo, x_hi = x0 - w_um / 2, x0 + w_um / 2
    y_lo, y_hi = y0 - (l_um / 2 + ext), y0 + (l_um / 2 + ext)

    b.box(L_ACTIV, x_lo, y_lo, x_hi, y_hi)

    gate_box = (x_lo - GAT_C, y0 - l_um / 2, x_hi + GAT_C, y0 + l_um / 2)
    b.box(L_GATPOLY, *gate_box)

    # ThickGateOx: TGO_a past the diffusion, TGO_c past the gate endcaps.
    # No NWell branch here (cf. draw_hv_pmos's "now check, if NWell is drawn
    # bigger" case) -- an NMOS has no well to be enclosed by.
    b.box(L_THICKGATEOX, x_lo - TGO_A, y_lo - TGO_C, x_hi + TGO_A, y_hi + TGO_C)

    # Drain (top) and source (bottom) contact rows + Metal1 pads.
    drain_pad = (x_lo, y_hi - (CNT_A + 2 * M1_C1), x_hi, y_hi)
    b.box(L_METAL1, *drain_pad)
    cont_array(b, x_lo + CNT_C, y_hi - CNT_C - CNT_A, x_hi - CNT_C, y_hi - CNT_C)
    b.net_label(drain_net, x0, (drain_pad[1] + drain_pad[3]) / 2)

    source_pad = (x_lo, y_lo, x_hi, y_lo + (CNT_A + 2 * M1_C1))
    b.box(L_METAL1, *source_pad)
    cont_array(b, x_lo + CNT_C, y_lo + CNT_C, x_hi - CNT_C, y_lo + CNT_C + CNT_A)
    b.net_label(source_net, x0, (source_pad[1] + source_pad[3]) / 2)

    b.annotate(f"{name}(sg13_hv_nmos w={w_um}u l={l_um}u g={gate_net})", x0, y_hi + 0.8)
    return {
        "width": x_hi - x_lo,
        "source_pad": source_pad,
        "drain_pad": drain_pad,
        "gate_box": gate_box,
        "gate_y_lo": y0 - l_um / 2,
        "gate_y_hi": y0 + l_um / 2,
    }


def pnpmpa_extent(w_um: float, l_um: float) -> dict[str, float]:
    """Half-extents of every ring in a ``pnpMPA`` footprint, computed with
    CMOS5L's **own** ``pnpMPA_code.py`` ``genLayout()`` formulae (variable
    names kept verbatim from that source so the two can be diffed):

    ``hact = l/2``/``wact = w/2`` (the emitter window -- note this makes the
    drawn emitter area exactly ``w * l``, matching the ``a={w*l}`` the
    schematic's own netlist passes), then ``wpsd = wact + 0.21``,
    ``w2act = wpsd + pSD_c``, ``dw2act = max(wact, 0.3)``, ``dh2act = 0.29``,
    ``wbulay = w2act + dw2act + 0.05``, ``wnwell = wbulay + 0.26``,
    ``w2psd = wnwell + 0.5``, ``d2psd = 0.75``, ``w3act = w2psd + 0.2``,
    ``d3act = 0.35`` (and the ``h*`` counterparts).

    ``wbulay``/``hbulay`` are retained as *dimension* intermediates only --
    CMOS5L's own PCell computes them and, unlike SG13G2's, draws **no**
    ``nBuLay`` shape, consistent with ``nBuLay`` (32/0) being on CMOS5L's
    LVS forbidden-layer list. Nothing in this module ever draws that layer.
    """
    wact, hact = w_um / 2, l_um / 2
    wpsd, hpsd = wact + 0.21, hact + 0.18
    w2act, h2act = wpsd + PSD_C, hpsd + PSD_C
    dw2act, dh2act = max(wact, 0.3), 0.29
    wbulay, hbulay = w2act + dw2act + 0.05, h2act + dh2act + 0.05
    wnwell, hnwell = wbulay + 0.26, hbulay + 0.26
    w2psd, h2psd = wnwell + 0.5, hnwell + 0.5
    w3act, h3act = w2psd + 0.2, h2psd + 0.2
    return {
        "wact": wact, "hact": hact,
        "wpsd": wpsd, "hpsd": hpsd,
        "w2act": w2act, "h2act": h2act, "dw2act": dw2act, "dh2act": dh2act,
        "wnwell": wnwell, "hnwell": hnwell,
        "w2psd": w2psd, "h2psd": h2psd, "d2psd": 0.75,
        "w3act": w3act, "h3act": h3act, "d3act": 0.35,
    }


def _pnp_ring_contacts(
    b: Builder, x0: float, y0: float, x1: float, y1: float, wall: float,
) -> None:
    """Pack the three contacted walls of an open-top Metal1 ring."""
    # The bottom row owns both corners. Start each side column at least
    # Cnt_b above the upper edge of any cut in that row, before centring.
    bottom_row_top = y0 + wall - CNT_C
    side_start = bottom_row_top + CNT_B
    cont_array(b, x0 + CNT_C, y0 + CNT_C, x1 - CNT_C, bottom_row_top)
    cont_array(b, x0 + CNT_C, side_start, x0 + wall - CNT_C, y1 - CNT_C)
    cont_array(b, x1 - wall + CNT_C, side_start, x1 - CNT_C, y1 - CNT_C)


def draw_pnpmpa(
    b: Builder,
    name: str,
    w_um: float,
    l_um: float,
    x0: float,
    y0: float,
    emitter_net: str,
    base_net: str,
    collector_net: str,
) -> dict:
    """Draw a simplified ``pnpMPA`` (substrate PNP) footprint.

    CMOS5L's only bipolar device -- there is no SiGe HBT in this PDK at all
    (see this module's docstring and DR-0004), so this has no
    ``layout/common.py`` counterpart to port; the stack is read from
    CMOS5L's own ``pnpMPA_code.py``:

    * **emitter** -- a ``w x l`` p+ ``Activ`` window (``pSD``-covered)
      inside the n-well, contacted to a Metal1 pad;
    * **base** -- an n+ ``Activ`` ring inside the *same* n-well (no ``pSD``
      over it; since issue #240 it carries an explicit ``nSD`` marker ring,
      see below), contacted to a Metal1 ring: the well itself is the base;
    * **collector** -- a p+ ``Activ`` ring **outside** the n-well
      (``pSD``-covered), i.e. a substrate tie: the p-substrate is the
      collector. This is why the schematic wires collector and base
      together to ``vss``.

    Both Metal1 rings are drawn ``open_top`` (see :meth:`Builder.ring`) so
    the emitter pad has an escape route; the ``Activ``/``pSD`` rings under
    them stay closed, as the PCell draws them.

    **What this footprint is not**: `klt`'s curated ``sg13cmos5l`` deck
    recognises no bipolar device class at all
    (``EXTRACTION_DECK.bipolars == ()``), so this geometry extracts as three
    unrelated diffusion nets rather than one ``pnpMPA`` device -- a
    documented deck-coverage gap, not a layout defect. See
    ``layout/README.md`` "LVS -- ``mismatch``, fully attributed".

    Returns ``emitter_pad``/``base_ring``/``collector_ring`` boxes plus the
    device's overall ``bbox`` for the caller's routing pass.
    """
    d = pnpmpa_extent(w_um, l_um)

    # -- emitter: p+ Activ window + pSD + contacts + Metal1 pad ------------
    b.box(L_ACTIV, x0 - d["wact"], y0 - d["hact"], x0 + d["wact"], y0 + d["hact"])
    b.box(L_PSD, x0 - d["wpsd"], y0 - d["hpsd"], x0 + d["wpsd"], y0 + d["hpsd"])
    cont_array(
        b,
        x0 - d["wact"] + CNT_C, y0 - d["hact"] + CNT_C,
        x0 + d["wact"] - CNT_C, y0 + d["hact"] - CNT_C,
    )
    emitter_pad = (
        x0 - d["wact"] + 0.02, y0 - d["hact"] + 0.02,
        x0 + d["wact"] - 0.02, y0 + d["hact"] - 0.02,
    )
    b.box(L_METAL1, *emitter_pad)
    b.net_label(emitter_net, x0, y0)

    # -- base: n+ Activ ring in the same NWell + Metal1 ring ---------------
    # Issue #633: the PCell formula's own wall, ``min(dw2act, dh2act) =
    # dh2act = 0.29`` um (``dw2act >= 0.3`` always, since it is
    # ``max(wact, 0.3)``), is 0.01 um too thin to land even one ``Cnt_a``
    # cut with ``Cnt_c`` Activ enclosure on both sides -- 0.16 + 2*0.07 =
    # 0.30 um -- so the three base contact arrays hit their fit
    # guard and drew **zero** base-ring contacts, leaving the well's base
    # diffusion disconnected from the ``vss`` Metal1 ring. Widen the wall
    # to that minimum legal landing, growing the ring
    # *outward*: the inner edge stays exactly where
    # :func:`pnpmpa_extent`'s PCell formulae put it (``w2act``/``h2act``,
    # keeping the ``PSD_C`` implant spacing to the emitter's ``pSD``), and
    # the outer edge moves at most 0.01 um deeper into the well's own
    # 0.31 um margin, leaving >= 0.30 um of well beyond the ring for every
    # instantiated size.
    pcell_wall = min(d["dw2act"], d["dh2act"])
    wall = max(pcell_wall, CNT_A + 2 * CNT_C)
    grow = wall - pcell_wall
    br_x0, br_y0 = (x0 - d["w2act"] - d["dw2act"] - grow,
                    y0 - d["h2act"] - d["dh2act"] - grow)
    br_x1, br_y1 = (x0 + d["w2act"] + d["dw2act"] + grow,
                    y0 + d["h2act"] + d["dh2act"] + grow)
    b.ring(L_ACTIV, br_x0, br_y0, br_x1, br_y1, wall)
    # The PCell represents n+ as the complement of pSD. Issue #240 added
    # this explicit implant so the deck recognises the active ring as a
    # well tap. Issue #633 supplies the cuts from that diffusion to Metal1.
    b.ring(L_NSD, br_x0, br_y0, br_x1, br_y1, wall)
    # The Metal1 ring sizes with the wall (the same -0.04 um inset pair the
    # collector ring below uses), so the single centred contact column each
    # wall now lands stays covered on both sides by ``M1_c1 = 0.05`` um of
    # metal -- the same endcap the collector ring's column has always had.
    base_ring_m1 = (br_x0 + 0.02, br_y0 + 0.02, br_x1 - 0.02, br_y1 - 0.02)
    b.ring(
        L_METAL1, *base_ring_m1,
        width=wall - 0.04, open_top=True,
    )
    _pnp_ring_contacts(b, br_x0, br_y0, br_x1, br_y1, wall)
    base_ring = (br_x0, br_y0, br_x1, br_y1)
    b.net_label(base_net, br_x0 + wall / 2, y0)

    # -- the well itself: the PNP's base region ----------------------------
    # The well takes its net name from the labelled Metal1 ring through
    # the contacts and n+ tap, so it needs no separate NWell.pin text.
    b.box(L_NWELL, x0 - d["wnwell"], y0 - d["hnwell"], x0 + d["wnwell"], y0 + d["hnwell"])

    # -- collector: p+ substrate ring outside the well ---------------------
    cr_x0, cr_y0 = x0 - d["w3act"] - d["d3act"], y0 - d["h3act"] - d["d3act"]
    cr_x1, cr_y1 = x0 + d["w3act"] + d["d3act"], y0 + d["h3act"] + d["d3act"]
    b.ring(
        L_PSD,
        x0 - d["w2psd"] - d["d2psd"], y0 - d["h2psd"] - d["d2psd"],
        x0 + d["w2psd"] + d["d2psd"], y0 + d["h2psd"] + d["d2psd"], d["d2psd"],
    )
    b.ring(L_ACTIV, cr_x0, cr_y0, cr_x1, cr_y1, d["d3act"])
    collector_ring_m1 = (cr_x0 + 0.02, cr_y0 + 0.02, cr_x1 - 0.02, cr_y1 - 0.02)
    b.ring(L_METAL1, *collector_ring_m1, width=d["d3act"] - 0.04, open_top=True)
    _pnp_ring_contacts(b, cr_x0, cr_y0, cr_x1, cr_y1, d["d3act"])
    collector_ring = (cr_x0, cr_y0, cr_x1, cr_y1)
    b.net_label(collector_net, cr_x0 + d["d3act"] / 2, y0)

    b.annotate(f"{name}(pnpMPA w={w_um}u l={l_um}u)", x0, cr_y1 + 0.8)
    return {
        "emitter_pad": emitter_pad,
        # ``*_ring`` are the Activ ring outlines; ``*_ring_m1`` are the
        # Metal1 rings drawn 0.02 um inside them (the PCell's own
        # Metal1-inside-Activ inset). A routing pass must strap against the
        # **_m1** boxes: a stub that stops at the Activ outline leaves a
        # 0.02 um Metal1 gap, which `klt drc` correctly flags as a
        # ``metal1.space.1`` notch rather than a connection (found exactly
        # that way on this cell's first DRC run).
        "base_ring": base_ring,
        "base_ring_m1": base_ring_m1,
        "collector_ring": collector_ring,
        "collector_ring_m1": collector_ring_m1,
        "bbox": collector_ring,
    }


# Poly-resistor head and mask constants (issue #1013), following the PDK's own
# ``rppd_code.py``/``rhigh_code.py`` construction and checked against the native
# ``sg13cmos5l_maximal.drc`` runset. The terminal head is exactly the stripe's
# width (no "dog-bone" overhang, which the runset reads as Sal.d), its contacts
# start exactly ``RES_SAL_CONT_UM`` past the silicide-blocked body (Sal.e, and
# Rppd.c/Rhi.d's min-and-max), and the implant/block masks are merged
# rectangles spanning the fold gaps rather than per-stripe shapes.
RES_SAL_CONT_UM = 0.2  # Sal_e / Rppd_c / Rhi_d: SalBlock to Cont
RES_HEAD_UM = RES_SAL_CONT_UM + CNT_A + CNT_C  # body edge to head end
RES_SAL_ENC_UM = 0.2  # Sal_c: SalBlock extension over GatPoly
RES_IMPLANT_ENC_UM = 0.18  # Rppd_b / Rhi_c: pSD (and nSD) enclosure of GatPoly
#: Metal1 terminal pad overhang past the stripe's sides. Metal only.
RES_PAD_X_MARGIN_UM = 0.2

#: Minimum drawn space between two adjacent serpentine legs (issue #173's
#: fold), identical in value and in reasoning to ``layout/common.py``'s
#: SG13G2 constant of the same name: the notch between two legs of one folded
#: resistor is an ordinary ``GatPoly`` space, and this deck's
#: ``gatpoly.space.1`` floor is the same 0.18 um -- 0.4 um clears it by
#: 0.22 um. A floor, not the drawn value:
#: :func:`~layout.serpentine.fold_plan` may widen it by a few nanometres
#: (on the 5 nm manufacturing grid, issue #573) to keep the x-footprint
#: exactly where the #173 fold drew it, while the stripe length is sized to
#: the PDK's serpentine model (issue #286 there, #907 here; see
#: :mod:`layout.serpentine`).
RES_FOLD_GAP_UM = 0.4


def draw_rppd(
    b: Builder,
    name: str,
    w_um: float,
    l_um: float,
    x0: float,
    y0: float,
    end_a_net: str,
    end_b_net: str,
    legs: int = 1,
) -> dict:
    """Draw a folded (serpentine) ``rppd`` poly resistor body -- see
    :func:`_draw_poly_res`, of which this is the ``flavor="rppd"`` case.

    Kept as its own named entry point (rather than callers passing a flavour
    string) because ``rppd`` is the only resistor ``bandgap_core`` uses and
    that cell's ``generate.py`` predates the ``rhigh`` flavour.
    """
    return _draw_poly_res(b, name, "rppd", w_um, l_um, x0, y0, end_a_net, end_b_net, legs)


def draw_rhigh(
    b: Builder,
    name: str,
    w_um: float,
    l_um: float,
    x0: float,
    y0: float,
    end_a_net: str,
    end_b_net: str,
    legs: int = 1,
) -> dict:
    """Draw a folded (serpentine) ``rhigh`` poly resistor body (issue #74).

    Same construction as :func:`draw_rppd` -- CMOS5L's ``rhigh`` and ``rppd``
    are both ``GatPoly``-bodied poly resistors sharing one PCell base class
    (``res_base_code.ResistorBase``) -- with **one** layer difference, read
    from ``rhigh_code.py``'s own layer block: it additionally carries
    ``nSD`` (7/0) over the marked body (``nsdover = techparams['Rhi_c']``),
    where ``rppd_code.py`` declares no ``nSD`` at all. That is the layer
    that physically distinguishes the two flavours, and it is the same
    ``rppd``-vs-``rhigh`` discriminator ``layout/common.py``'s SG13G2
    ``draw_poly_res`` already draws.

    As with ``rppd``, the curated ``sg13cmos5l`` deck recognises no resistor
    at all (``EXTRACTION_DECK.resistors == ()``), so the marker set here is
    drawn for fidelity to the PCell, not to satisfy an extractor -- and, as
    ``layout/README.md`` records for ``bandgap_core``, the unmodelled body
    is absorbed into interconnect and *shorts* its own two terminals
    (klayout-tools#1415). Folding does not change that: a serpentine is
    still one connected ``GatPoly`` region, so the same short is extracted
    before and after, and the deck gap stays exactly as visible as it was.
    """
    return _draw_poly_res(b, name, "rhigh", w_um, l_um, x0, y0, end_a_net, end_b_net, legs)


def _draw_poly_res(
    b: Builder,
    name: str,
    flavor: str,
    w_um: float,
    l_um: float,
    x0: float,
    y0: float,
    end_a_net: str,
    end_b_net: str,
    legs: int = 1,
) -> dict:
    """Draw a folded (serpentine) ``rppd``/``rhigh`` poly resistor body.

    Layer stack read from CMOS5L's own ``rppd_code.py``: ``GatPoly`` (5/0)
    is the physical conductor (its ``contpolylayer``), ``PolyRes`` (128/0)
    marks the resistive body (``bodypolylayer``), and ``pSD`` (14/0),
    ``SalBlock`` (28/0) and ``EXTBlock`` (111/0) are the implant/silicide-
    block/extraction markers over that body -- the same five layers, at the
    same GDS numbers, SG13G2's ``rppd`` uses.

    **Folded (issue #173).** ``legs`` is how many parallel vertical bars the
    ``l_um`` of conductor is bent into; ``legs=1`` is the degenerate straight
    bar. Drawn straight, ``R1`` (``l=647u``) and ``RPU`` (``l=1411.3u``) are
    0.65 mm / 1.4 mm bars that single-handedly set their cells' bounding
    boxes -- ``measurements/2026-09-layout-area/`` measured
    ``sg13cmos5l_bandgap_startup`` at **145:1** and the assembled
    ``sg13cmos5l_bandgap_top`` as 77.5% aspect-ratio whitespace.

    **In the PDK's convention (issue #907).** The fold does not re-size the
    device: the parameters the IHP LVS runset measures off it -- ``w``,
    ``l``, ``b``, ``ps`` -- reproduce the schematic's straight-bar ``l``
    under the PDK compact model's ``leff`` (:mod:`layout.serpentine` for the
    convention, the arithmetic and the measurement behind both, first made
    on this port's own sibling repo as ``sg13cmos5l-bandgap`` #286 / decision
    record 0026). #173's first fold conserved ``area / w`` instead, drawing
    full-height legs that already contained the corner squares, and the
    runset-plus-model path valued every bend twice: +5.0 % / +12.7 % /
    +2.4 % in ``leff`` for R1 / R2 / RPU, and with R1/R2 the ``dVbe`` gain
    ratio, the post-layout ``vref`` -2.66 % and TC 34 -> 124 ppm/degC of
    #32's delta there. The x-footprint is unchanged from #173's fold (the
    gap keeps the issue #573 grid-constrained rule); only the stripes'
    y-geometry moved. What folding changes is the resistor's parasitics
    and its matching (a compact block sees a far smaller across-die gradient
    than a 1.4 mm bar). The leg/link box arithmetic is the same
    construction ``layout/common.py``'s SG13G2 ``draw_poly_res`` uses --
    literally so, both calling the shared
    :func:`~layout.serpentine.poly_res_core_geometry` (issue #211), which
    keeps the two ports' resistor footprints comparable by construction
    rather than by convention.

    Geometry: ``legs`` vertical stripes, stripe ``i`` spanning
    ``x in [x0 + i*pitch, x0 + i*pitch + w_um]`` and
    ``y in [y0, y0 + leg_len]``, all over the same span, joined by
    ``w_um``-thick links alternating beyond the top end (even ``i``) /
    beyond the bottom end (odd ``i``), each spanning ``[x_i, x_{i+1} +
    w_um]`` -- ``rppd_code.py``'s own "res bend". ``(x0, y0)`` is the
    **lower-left corner of the stripes' own span**, not a bar centreline as
    in the pre-fold signature. Both free ends come out on the block's bottom
    row for an even ``legs``; an odd ``legs`` leaves end B on top.

    The un-marked ``GatPoly`` "head" at each free end -- the stripe's own
    width, ``RES_HEAD_UM`` long, carrying the contact array and the Metal1
    pad -- is drawn for fidelity to
    ``rppd_code.py``'s own head/body split, not (as on the SG13G2 side) to
    satisfy an extractor's two-terminal-polygon requirement.

    Returns ``end_a_pad``/``end_b_pad`` (Metal1 boxes), ``length``, the
    ``plan`` :func:`fold_plan` produced, and the drawn ``bbox``.
    """
    plan = fold_plan(w_um, l_um, legs, RES_FOLD_GAP_UM)
    geom = poly_res_core_geometry(x0, y0, w_um, legs, plan)
    leg_x = geom["leg_x"]
    core = geom["core"]
    y_top = geom["y_top"]

    for layer in (L_GATPOLY, L_POLYRES):
        for box in core:
            b.box(layer, *box)

    # Silicide block: the stripes' whole span as one rectangle, plus one per
    # row of bends. The fold gap (< 0.82 um) cannot hold two separately
    # enclosed masks (Sal.b/Sal.c), so they merge across it, as the PCell's do.
    sal = RES_SAL_ENC_UM
    b.box(L_SALBLOCK, x0 - sal, y0, x0 + plan["width_um"] + sal, y_top)
    for first_link, y_lo, y_hi in (
        (0, y_top, y_top + w_um + sal),  # top bends: even links
        (1, y0 - w_um - sal, y0),  # bottom bends: odd links
    ):
        links = range(first_link, legs - 1, 2)
        if links:
            b.box(
                L_SALBLOCK,
                leg_x(links[0]) - sal, y_lo,
                leg_x(links[-1] + 1) + w_um + sal, y_hi,
            )

    def _terminal(index: int, at_top: bool, net: str) -> tuple[float, float, float, float]:
        """Draw one free end's head + contact array + Metal1 pad; return the pad."""
        head_x0 = leg_x(index)
        head_x1 = leg_x(index) + w_um
        pad_x0 = head_x0 - RES_PAD_X_MARGIN_UM
        pad_x1 = head_x1 + RES_PAD_X_MARGIN_UM
        if at_top:
            head_y0, head_y1 = y_top, y_top + RES_HEAD_UM
            cont_y0, cont_y1 = head_y0 + RES_SAL_CONT_UM, head_y1 - CNT_C
            pad = (pad_x0, head_y0, pad_x1, head_y1 + 0.1)
        else:
            head_y0, head_y1 = y0 - RES_HEAD_UM, y0
            cont_y0, cont_y1 = head_y0 + CNT_C, head_y1 - RES_SAL_CONT_UM
            pad = (pad_x0, head_y0 - 0.1, pad_x1, head_y1)
        b.box(L_GATPOLY, head_x0, head_y0, head_x1, head_y1)
        cont_array(b, head_x0 + CNT_C, cont_y0, head_x1 - CNT_C, cont_y1)
        b.box(L_METAL1, *pad)
        b.net_label(net, (pad[0] + pad[2]) / 2, (pad[1] + pad[3]) / 2)
        return pad

    # End A is always leg 0's bottom. End B is the last leg's *free* end:
    # bottom for an even leg count (both terminals on the same row), top for
    # an odd one -- the links alternate, so the parity fixes which it is.
    end_a_pad = _terminal(0, at_top=False, net=end_a_net)
    end_b_pad = _terminal(legs - 1, at_top=(legs % 2 == 1), net=end_b_net)

    # Implant and extraction-block masks: one rectangle over body, bends and
    # heads. ``nSD`` is the one layer that distinguishes rhigh from rppd
    # (rhigh_code.py declares it; rppd_code.py does not), and Rhi.b wants it
    # identical to ``pSD``.
    enc = RES_IMPLANT_ENC_UM
    y_lo = min(y0 - RES_HEAD_UM - enc, geom["y_bot"] - RES_SAL_ENC_UM)
    y_hi = max(
        y_top + (RES_HEAD_UM + enc if legs % 2 == 1 else 0.0),
        geom["y_ext_top"] + RES_SAL_ENC_UM,
    )
    mask = (x0 - RES_SAL_ENC_UM, y_lo, x0 + plan["width_um"] + RES_SAL_ENC_UM, y_hi)
    mask_layers = [L_PSD, L_EXTBLOCK] + ([L_NSD] if flavor == "rhigh" else [])
    for layer in mask_layers:
        b.box(layer, *mask)

    annotate_y = max(y_top + (RES_HEAD_UM if legs % 2 == 1 else 0.0), geom["y_ext_top"]) + 0.6
    b.annotate(
        f"{name}({flavor} w={w_um}u l={l_um}u x{legs})",
        x0 + plan["width_um"] / 2,
        annotate_y,
    )
    # The masks reach past the core and the pads, so they bound the footprint too.
    drawn = geom["bbox"](end_a_pad, end_b_pad)
    bbox = (
        min(drawn[0], mask[0]),
        min(drawn[1], mask[1]),
        max(drawn[2], mask[2]),
        max(drawn[3], mask[3]),
    )
    return {
        "length": l_um,
        "end_a_pad": end_a_pad,
        "end_b_pad": end_b_pad,
        "plan": plan,
        "bbox": bbox,
    }


# --------------------------------------------------------------------------- #
# Routing primitives. **Metal1 and GatPoly only** -- the curated sg13cmos5l
# deck's extraction stack is `metals=((8, 0),)` with `vias=()`, i.e. it
# models exactly one routing metal and no via at all, so a Metal2 shape
# would be invisible to `klt extract` and any net routed through it would
# come back broken. (`layout/common.py`'s SG13G2 counterpart routes freely
# on Metal2/Via1 because that deck's stack declares them.) The consequence
# for `bandgap_core` is a strictly planar, single-metal floorplan -- see
# `layout/sg13cmos5l-bandgap_core/generate.py`'s own docstring.
#
# `GatPoly` is the second conductor this constraint leaves, and issue #74's
# cells use it as one: `bandgap_amp` is not planar at one metal, so it
# crosses `out` under the tail drop on a `poly_underpass` (below). That is a
# real crossing, not a workaround for the deck gap -- Metal1 and GatPoly are
# separate nets in the deck's connectivity, joined only through `Cont`.
# ``route_h``/``route_v`` are PDK-agnostic (issue #78); re-exported above
# from ``_klayout_builder_base`` so this module's own name stays stable.
# --------------------------------------------------------------------------- #


#: Side of the square ``Metal1`` landing pad :func:`poly_tab` places over its
#: contact. Deliberately larger than ``bandgap_core``'s own one-off ``fb``
#: tap pad (0.40 x 0.20): that pad is a *terminal* -- nothing is routed to
#: it -- whereas every tab below is a junction a ``TRUNK_W``-wide trunk lands
#: on. ``bandgap_core``'s first DRC run established the rule (``layout/
#: README.md``, SG13CMOS5L DRC finding 2): a trunk that overhangs its landing
#: pad's edge turns the join into a step and ``metal1.width.1`` flags the
#: notch, so the pad must be wider than the widest trunk that lands on it in
#: *both* axes. 0.50 um clears a 0.30 um trunk with 0.10 um to spare per side.
TAB_PAD_UM = 0.50

#: ``GatPoly`` enclosure of :func:`poly_tab`'s Metal1 pad. The curated deck
#: has no enclosure rule at all (its six rules are width/space on Activ,
#: GatPoly and Metal1 only), so this is drawn to CMOS5L's own ``Cnt_d``
#: (0.07 um, GatPoly enclosure of Cont) with margin rather than to a rule
#: `klt drc` would catch.
TAB_POLY_MARGIN_UM = 0.10


def poly_tab(
    b: Builder,
    x: float,
    y: float,
    net: str | None = None,
    pad: float = TAB_PAD_UM,
) -> tuple[float, float, float, float]:
    """Contact a ``GatPoly`` conductor to a ``Metal1`` landing pad at
    ``(x, y)``, returning that pad's box.

    The curated ``sg13cmos5l`` deck declares ``poly_label=None``, so a
    poly-only net can neither be *named* nor reach ``Metal1`` without one of
    these (the same gap ``bandgap_core``'s ``fb`` tap works around, and the
    same one ``layout/README.md`` already records for SG13G2's ``det``).
    Passing ``net`` also drops a ``Metal1.pin`` label on the pad.

    The caller is responsible for there being ``GatPoly`` at ``(x, y)`` --
    this draws its own small enclosing poly pad, but a tab placed off the
    conductor it means to contact silently creates an isolated stub.
    **Place tabs over field only**: poly-over-``Activ`` is a transistor
    gate, and a contact there would short a device's gate to its own
    channel region's implant.
    """
    half = pad / 2
    m = TAB_POLY_MARGIN_UM
    b.box(L_GATPOLY, x - half - m, y - half - m, x + half + m, y + half + m)
    b.box(L_CONT, x - CNT_A / 2, y - CNT_A / 2, x + CNT_A / 2, y + CNT_A / 2)
    metal_pad = (x - half, y - half, x + half, y + half)
    b.box(L_METAL1, *metal_pad)
    if net is not None:
        b.net_label(net, x, y)
    return metal_pad


def poly_underpass(
    b: Builder,
    y: float,
    x0: float,
    x1: float,
    width: float = 0.3,
) -> tuple[tuple[float, float, float, float], tuple[float, float, float, float]]:
    """Carry one net under another on ``GatPoly``, returning the two
    ``Metal1`` landing pads (left, right) a caller routes into.

    **Why this exists.** The curated ``sg13cmos5l`` deck models one routing
    metal and no via (``metals=((8, 0),)``, ``vias=()``,
    klayout-tools#1417), which is why ``bandgap_core`` is strictly planar.
    ``bandgap_amp`` is not a planar circuit at that constraint: it is a
    five-PMOS/four-NMOS OTA whose ``out`` node must reach both the tail
    device's gate (top row) and the second-stage NMOS drain (bottom row)
    across the tail device's own drain drop. A poly underpass -- the
    standard single-metal answer, and one this PDK's own layer stack
    supports -- resolves that crossing without a second metal: ``GatPoly``
    and ``Metal1`` are separate conductors in the deck's connectivity
    (joined only through ``Cont`` (6/0)), so a poly strip passing beneath a
    Metal1 trunk is a genuine crossing, not a short. Verified, not assumed:
    ``bandgap_amp``'s own ``klt extract`` run reports ``out`` as one net
    with the underpass in place.

    Draws the poly strip plus a :func:`poly_tab` at each end. **Must cross
    field only** -- see :func:`poly_tab`'s own warning; a poly underpass over
    ``Activ`` is a parasitic transistor, not a wire.
    """
    route_h(b, L_GATPOLY, y, x0, x1, width=width)
    return poly_tab(b, x0, y), poly_tab(b, x1, y)


# --------------------------------------------------------------------------- #
# Boundary-port-pad convention (issue #76). Every cell port gets a dedicated
# Metal1 pad drawn flush with one edge of the cell's own floorplan -- clear of
# every other net's routing, and returned to the caller as a plain
# ``{net: (x0, y0, x1, y1)}`` box -- rather than a parent assembly reaching
# into whatever internal device pad happens to carry the net (the "plausible
# but not correct" failure this issue's own analysis warns against: with one
# modelled metal and no via, routing into an interior pad can only be done by
# threading a corridor the cell never reserved, e.g. crossing straight through
# a PNP's own grounded-collector ring).
# --------------------------------------------------------------------------- #

#: Default pad footprint for a :func:`boundary_port` -- the same 0.50 um
#: :data:`TAB_PAD_UM` square every other landing pad in this module uses, so a
#: 0.30 um (``TRUNK_W``-class) stub always lands wholly inside it in both
#: axes, per the T-junction rule ``bandgap_core``'s first DRC run established
#: (see ``layout/README.md`` finding 2).
BOUNDARY_PORT_SIZE_UM = TAB_PAD_UM

#: Default inward extent (how far the pad reaches in from the cell's edge
#: toward the interior), same value as the pad's own width so the default
#: shape is a plain square.
BOUNDARY_PORT_DEPTH_UM = TAB_PAD_UM


def boundary_port(
    b: Builder,
    net: str,
    side: str,
    coord: float,
    pos: float,
    size: float = BOUNDARY_PORT_SIZE_UM,
    depth: float = BOUNDARY_PORT_DEPTH_UM,
) -> tuple[float, float, float, float]:
    """Draw a dedicated ``Metal1`` port pad flush with one edge of the
    cell's own floorplan, labelled ``net`` on ``Metal1.pin``, and return its
    box for the caller's own routing (a stub connecting the cell's existing
    internal net to this pad) and for a parent assembly's ``{net: pad_box}``
    map.

    ``side`` names which edge the pad's *outer* face sits flush against:

    * ``"left"``   -- outer face at ``x = coord``, pad extends ``+depth``
      to the right (into the cell); ``pos`` is the pad's centre y.
    * ``"right"``  -- outer face at ``x = coord``, pad extends ``-depth``
      to the left; ``pos`` is the pad's centre y.
    * ``"top"``    -- outer face at ``y = coord``, pad extends ``-depth``
      down; ``pos`` is the pad's centre x.
    * ``"bottom"`` -- outer face at ``y = coord``, pad extends ``+depth``
      up; ``pos`` is the pad's centre x.

    The caller is responsible for the pad's chosen edge/position being clear
    of every other net's drawn geometry -- this only draws the pad and its
    label, it does not check reachability (see each ``generate.py``'s own
    floorplan analysis for why its own choice of edge/position/crossings is
    safe, including which crossings need a :func:`poly_underpass`).
    """
    half = size / 2
    if side == "left":
        box = (coord, pos - half, coord + depth, pos + half)
    elif side == "right":
        box = (coord - depth, pos - half, coord, pos + half)
    elif side == "top":
        box = (pos - half, coord - depth, pos + half, coord)
    elif side == "bottom":
        box = (pos - half, coord, pos + half, coord + depth)
    else:
        raise ValueError(f"boundary_port: side must be left/right/top/bottom, got {side!r}")
    b.box(L_METAL1, *box)
    b.net_label(net, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    return box


def pad_center_x(pad: tuple[float, float, float, float]) -> float:
    """X centre of a returned terminal pad box."""
    return (pad[0] + pad[2]) / 2
