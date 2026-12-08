"""The PDK-convention serpentine for the IHP poly resistors (issue #907) --
planning and core geometry as pure arithmetic, no ``klayout``.

Why this module exists
----------------------
Until issue #907 the fold every ``rppd``/``rhigh`` resistor in this repo is
drawn with (``R1``/``R2`` in both PDK variants' ``bandgap_core``, ``RPU`` in
both ``bandgap_startup`` cells; issue #173, shared through #211) had *full-
height legs that already contain the corner squares*, with the links filling
the gap between two legs inside the legs' own y-extent. That conserves
``area / w`` exactly, but it is not the convention the IHP PDK's own
``rppd``/``rhigh`` PCells draw, and it is not the convention the PDK's LVS
runset and compact model agree on. Measured on the sibling port
(``sg13cmos5l-bandgap`` #286, decision record 0026, PDK pin ``f7bca326…``),
post-layout, **SIMULATED** on the Spot batch fleet:

* ``GeneralNTerminalExtractor.calc_res_params``
  (``tech/lvs/rule_decks/custom_extractor.lvs``) reports
  ``l = min(edge length adjacent to a port edge) + w`` once ``b > 0``,
  ``b = (corners of the resistor body not touching a port) / 4``,
  ``ps = min notch of the body``. On the #173 fold that ``l`` is the full
  leg height ``h`` -- the corner squares are inside it.
* ``resistors_mod.lib`` (``rppd`` and ``rhigh`` alike) values a fold as
  ``leff = (b+1)*l + (2/kappa*weff + ps)*b``, ``kappa = 1.85`` -- one bend
  term per link, on top of ``l``.

So every bend was counted twice, once inside ``l`` and once in the bend
term: +5.0 % / +12.7 % / +2.4 % in ``leff`` for R1 / R2 / RPU there, which
is the post-layout ``vref`` -2.66 % and TC 34 -> 124 ppm/degC of its #32
delta. All three PDK sources carry unchanged into SG13G2 (``ihp-sg13g2``'s
``custom_extractor.lvs``, ``resistors_mod.lib`` and
``sg13g2_pycell_lib/ihp/rppd_code.py`` / ``rhigh_code.py``), so the same
construction is drawn here.

``rppd_code.py`` / ``rhigh_code.py`` draw it differently: every stripe
spans the same ``[0, l_s]`` (their loop resets ``ypos1`` to the previous
stripe's own end), and each bend is a separate ``(2w + ps) x w`` link
placed *beyond* that span -- above the top end for an even link index,
below the bottom end for an odd one. The corner squares belong to the
link, not to ``l_s``. On probe drawings of exactly that construction the
pinned runset reports ``w`` as the stripe width, ``l = l_s + w``,
``b = stripes - 1`` and ``ps`` as the gap, at every parity. The PCell's own
``CbResCalc`` label uses ``l_s`` directly and therefore disagrees with the
runset-fed model by ``(b+1)*w / leff``; that is a PDK-internal
inconsistency, recorded in 0026, not resolved here.

This module plans *that* construction so the parameters the runset will
report reproduce the schematic's straight-bar nominal under the model::

    legs * (l_s + w) + (legs - 1) * (2/kappa * w + ps)  ==  l_nominal
    l_s = ( l_nominal - (legs - 1) * (2/kappa * w + ps) ) / legs - w

``l_s`` is rounded to the manufacturing grid (:data:`GRID_NM`), so every
stripe edge and the terminal head's Cont at the top end land on it; the
residual is at most ``legs * GRID_NM / 2`` and is returned as
``leff_rel_err`` for a test to assert rather than trust.

The x-footprint is deliberately the #173 fold's: the gap keeps the rule the
retired ``fold_plan`` applied since issue #573 (the smallest multiple of the
manufacturing grid at or above the floor for which ``l - (legs-1)*g`` divides
by ``legs``), so pitch, width and both terminals' x are exactly where #173
and #211 drew them and no assembly's routing moves. Only the stripes'
y-geometry does.

Ported by pinned reference from ``2AMLogic/sg13cmos5l-bandgap``'s
``layout/serpentine.py`` (commit ``7b29851``, decision record 0026), which
``sg13g2-bandgap#907`` names as the reference; it differs there in its gap
search (that repo's fold was never grid-constrained, issue #573 here) and in
rounding ``l_s`` to whole nanometres rather than to the grid.
"""

from __future__ import annotations

from itertools import pairwise

#: ``kappa`` of ``resistors_mod.lib``'s ``rppd`` and ``rhigh`` subcircuits:
#: the bend term is ``2/kappa * weff + ps``.
RES_SERP_KAPPA = 1.85

#: Nanometres per micron. Every quantity :func:`fold_plan` derives is
#: computed in integer nanometres -- the layout's own database unit
#: (``BuilderBase.__init__`` sets ``layout.dbu = 0.001``).
NM_PER_UM = 1000

#: The manufacturing grid, in nanometres. :func:`fold_plan` returns only gap
#: values and stripe lengths that are multiples of this, so every folded
#: stripe's pitch -- and with it each stripe's edges, the links beyond them
#: and the Cont boxes drawn on the terminal heads -- lands on the grid the
#: decks' ``*.ongrid`` DRC rules check (issue #573).
GRID_NM = 5


def _gap_nm(l_nm: int, legs: int, gap_min_nm: int) -> int:
    """The #173/#573 gap rule, kept so the x-footprint does not move.

    The smallest multiple of :data:`GRID_NM` at or above ``gap_min_nm`` for
    which ``(l_nm - (legs - 1) * g)`` divides by ``legs`` -- the search the
    retired ``fold_plan`` ran to keep the old fold's legs whole nanometres.
    The PCell construction does not need the divisibility (``l_s`` is rounded
    independently), but the pitch it produces is the one every committed
    resistor's terminals and assembly routing are placed on.
    """
    if legs == 1:
        return gap_min_nm
    gap_start_nm = -(-gap_min_nm // GRID_NM) * GRID_NM
    for gap_nm in range(gap_start_nm, gap_start_nm + legs * GRID_NM, GRID_NM):
        remainder = l_nm - (legs - 1) * gap_nm
        if remainder > 0 and remainder % legs == 0:
            return gap_nm
    raise ValueError(
        f"no multiple-of-{GRID_NM}nm gap >= {gap_min_nm / NM_PER_UM}um divides l={l_nm / NM_PER_UM}um "
        f"into {legs} whole-nm legs -- a grid-constrained search needs "
        f"l to be a multiple of {GRID_NM}nm whenever {legs} % {GRID_NM} == 0 "
        f"(l_nm={l_nm}, l % {GRID_NM} = {l_nm % GRID_NM})"
    )


def model_leff_um(
    w_um: float, l_um: float, b: int, ps_um: float, kappa: float = RES_SERP_KAPPA
) -> float:
    """``resistors_mod.lib``'s ``leff`` for a reported ``(w, l, b, ps)``, at
    ``weff == w`` (``dw_*_par`` is 0 in every ``stat`` corner section)."""
    return (b + 1) * l_um + b * (2.0 / kappa * w_um + ps_um)


def fold_plan(
    w_um: float,
    l_um: float,
    legs: int,
    gap_min_um: float,
) -> dict:
    """Plan a ``w_um x l_um`` resistor as a PDK-convention serpentine of
    ``legs`` aligned stripes -- see the module docstring for the convention
    and for the measured rule the arithmetic below uses.

    ``legs`` stripes, each ``l_s`` (:data:`leg_len_um`) long over the same
    span, on a horizontal pitch of ``w_um + ps`` (:data:`gap_um`), joined
    end-to-end by ``w_um``-thick links that alternate beyond the top end
    (even ``i``) and beyond the bottom end (odd ``i``). The result is one
    continuous conductor whose two free ends are stripe 0's bottom and (for
    an even ``legs``) stripe ``legs-1``'s bottom, or (odd ``legs``) its top.

    **Sizing.** The runset will report ``w``, ``l = l_s + w``, ``b = legs - 1``
    and ``ps = gap``, and the compact model values the device at
    ``leff = (b+1)*l + (2/kappa*w + ps)*b``. ``l_s`` is solved from
    ``leff == l_um`` and rounded to the manufacturing grid
    (:data:`GRID_NM`), so the residual ``leff - l_um`` is at most
    ``legs * GRID_NM / 2`` -- returned as ``leff_rel_err`` for
    ``layout/test_serpentine.py`` to bound, never hidden. ``legs=1`` is the
    degenerate straight bar: ``l_s == l_um``, no links, ``b = 0``, and the
    runset reports ``l`` unchanged.

    **The gap** is not solved: it is the retired #173/#573 rule's value
    (:func:`_gap_nm`), so ``pitch_um``, ``width_um`` and both terminals' x
    are exactly what every committed layout already has.

    Returns ``legs``, ``bends`` (``legs - 1``), ``leg_len_um`` (``l_s``),
    ``gap_um`` (``ps``), ``pitch_um``, ``width_um`` (the core's x-extent),
    ``height_um`` (its y-extent, links included), ``reported_l_um`` (what
    the runset writes as ``l``), ``nominal_um``, ``leff_um`` (the model's)
    and ``leff_rel_err`` (``leff / nominal - 1``).
    """
    if legs < 1:
        raise ValueError(f"legs must be >= 1, got {legs}")
    w_nm = int(round(w_um * NM_PER_UM))
    l_nm = int(round(l_um * NM_PER_UM))
    gap_min_nm = int(round(gap_min_um * NM_PER_UM))
    if w_nm <= 0 or l_nm <= 0:
        raise ValueError(f"w_um/l_um must be positive, got w={w_um} l={l_um}")

    gap_nm = _gap_nm(l_nm, legs, gap_min_nm)
    bends = legs - 1
    if legs == 1:
        leg_nm = l_nm
    else:
        # legs * (leg + w) + bends * (2/kappa * w + gap) = l, solved for leg.
        leg_exact_nm = (l_nm - bends * (2.0 / RES_SERP_KAPPA * w_nm + gap_nm)) / legs - w_nm
        leg_nm = int(round(leg_exact_nm / GRID_NM)) * GRID_NM
    if leg_nm <= 0:
        raise ValueError(
            f"{legs} legs of l={l_um}um gives a {leg_nm / NM_PER_UM}um stripe, which is not "
            f"longer than zero -- use fewer legs"
        )

    leff_nm = legs * (leg_nm + (w_nm if legs > 1 else 0)) + bends * (
        2.0 / RES_SERP_KAPPA * w_nm + gap_nm
    )
    return {
        "legs": legs,
        "bends": bends,
        "leg_len_um": leg_nm / NM_PER_UM,
        "gap_um": gap_nm / NM_PER_UM,
        "pitch_um": (w_nm + gap_nm) / NM_PER_UM,
        "width_um": ((legs - 1) * (w_nm + gap_nm) + w_nm) / NM_PER_UM,
        "height_um": (leg_nm + min(bends, 2) * w_nm) / NM_PER_UM,
        "reported_l_um": (leg_nm + (w_nm if legs > 1 else 0)) / NM_PER_UM,
        "nominal_um": l_nm / NM_PER_UM,
        "leff_um": leff_nm / NM_PER_UM,
        "leff_rel_err": (leff_nm - l_nm) / l_nm,
    }


def poly_res_core_geometry(
    x0: float,
    y0: float,
    w_um: float,
    legs: int,
    plan: dict,
) -> dict:
    """Compute a folded poly resistor's marked-core geometry -- the leg/link
    box arithmetic and bbox formula both ``layout/common.py``'s SG13G2
    ``draw_poly_res`` and ``layout/common_sg13cmos5l.py``'s SG13CMOS5L
    ``_draw_poly_res`` derive, byte-identically, from :func:`fold_plan`'s
    output (issue #211). Each caller still draws its own layer stack over
    ``"core"`` and its own terminal heads/contacts/labels -- only this pure
    geometry, with no ``Builder``/layer knowledge, is shared here.

    ``(x0, y0)`` is the lower-left corner of stripe 0 -- the lower-left
    corner of the stripes' own span, not a device-wide reference. ``w_um`` is
    a stripe's own width; ``legs`` is the fold count; ``plan`` is whatever
    :func:`fold_plan` returned for this resistor (this function reads its
    ``leg_len_um``, ``pitch_um`` and ``width_um`` only).

    The ``legs`` stripes all span ``y in [y0, y0 + leg_len]`` at
    ``x in [x0 + i*pitch, +w_um]``; link ``i`` (between stripes ``i`` and
    ``i+1``) is ``w_um`` thick and spans ``x in [x_i, x_{i+1} + w_um]``,
    placed beyond the top end for an even ``i`` and beyond the bottom end
    for an odd one -- ``rppd_code.py``'s own ``Box(xpos1, ypos1, xpos2,
    ypos2)`` for its "res bend".

    Returns a dict with:

    * ``"leg_x"`` -- ``i -> x0 + i*pitch``, stripe ``i``'s left edge (also
      each stripe's centreline x-position for a caller centering a contact
      on it).
    * ``"core"`` -- the marked core's box list: ``legs`` stripes followed by
      ``legs - 1`` alternating top/bottom links, in the same order the two
      callers historically built it in.
    * ``"y_top"`` -- ``y0 + leg_len_um``, the top of every stripe (a top-row
      terminal's head starts here; bottom-row heads start at ``y0``).
    * ``"y_bot"`` / ``"y_ext_top"`` -- the core's lowest and highest y,
      bottom and top links included (equal to ``y0`` / ``y_top`` for an
      unfolded ``legs == 1``).
    * ``"ports"`` -- each free end's ``(x, y)``: the left end of the edge a
      terminal head attaches to. End A is stripe 0's bottom; end B is the
      last stripe's bottom for an even ``legs`` and its top for an odd one.
    * ``"bbox"`` -- ``(end_a_pad, end_b_pad) -> (x0, y0, x1, y1)``, the drawn
      footprint's bounding box once a caller has drawn both terminal pads
      (each its own ``(x0, y0, x1, y1)`` box) -- widened to include this
      core's own extent in case a terminal pad sits fully inside it.
    """
    leg_len = plan["leg_len_um"]
    pitch = plan["pitch_um"]
    y_top = y0 + leg_len

    def leg_x(i: int) -> float:
        return x0 + i * pitch

    core: list[tuple[float, float, float, float]] = [
        (leg_x(i), y0, leg_x(i) + w_um, y_top) for i in range(legs)
    ]
    for i in range(legs - 1):
        if i % 2 == 0:  # link beyond the top end of stripes i / i+1
            core.append((leg_x(i), y_top, leg_x(i + 1) + w_um, y_top + w_um))
        else:  # link beyond the bottom end
            core.append((leg_x(i), y0 - w_um, leg_x(i + 1) + w_um, y0))
    y_bot = min(box[1] for box in core)
    y_ext_top = max(box[3] for box in core)

    def bbox(
        end_a_pad: tuple[float, float, float, float],
        end_b_pad: tuple[float, float, float, float],
    ) -> tuple[float, float, float, float]:
        return (
            min(end_a_pad[0], end_b_pad[0], x0),
            min(end_a_pad[1], end_b_pad[1], y_bot),
            max(end_a_pad[2], end_b_pad[2], x0 + plan["width_um"]),
            max(end_a_pad[3], end_b_pad[3], y_ext_top),
        )

    ports = ((x0, y0), (leg_x(legs - 1), y_top if legs % 2 == 1 else y0))
    return {
        "leg_x": leg_x,
        "core": core,
        "y_top": y_top,
        "y_bot": y_bot,
        "y_ext_top": y_ext_top,
        "ports": ports,
        "bbox": bbox,
    }


def runset_res_params(geom: dict, w_um: float, legs: int, plan: dict) -> dict:
    """Re-derive ``(w, l, b, ps)`` from :func:`poly_res_core_geometry`'s
    output the way ``calc_res_params`` reads the drawn body -- a pure-Python
    replica of the runset's two geometry-reading steps, so a test can check
    the convention without the PDK. Validated against the pinned SG13CMOS5L
    runset on the probe drawings of decision record 0026 (port's origin) and
    against this PDK's own ``sg13g2.lvs`` on this repo's streams (issue
    #907's before/after record):

    * ``w``: every body edge shared with a terminal head has the stripe
      width (the heads attach to the stripes' free ends only).
    * ``l``: the shortest merged-polygon edge meeting a port edge, ``+ w``
      once the body has bends. A stripe's outer edge runs on into the link
      beyond its far end; its inner edge stops at the stripe's own end.
    * ``b``: one bend per link; ``ps``: the gap between two stripes.
    """
    core = geom["core"]
    eps = 1e-9

    def union(spans):
        out = []
        for s0, s1 in sorted(spans):
            if out and s0 <= out[-1][1] + eps:
                out[-1][1] = max(out[-1][1], s1)
            else:
                out.append([s0, s1])
        return out

    def minus(a, b):
        out = []
        for s0, s1 in a:
            cuts = [s0, s1]
            for t0, t1 in b:
                if s0 < t0 + eps and t0 < s1 - eps:
                    cuts.append(t0)
                if s0 < t1 - eps and t1 < s1 - eps:
                    cuts.append(t1)
            cuts.sort()
            out += [
                [c0, c1] for c0, c1 in pairwise(cuts)
                if not any(t0 - eps <= c0 and c1 <= t1 + eps for t0, t1 in b)
            ]
        return out

    def side(x, y_touch, left):
        """The merged boundary's vertical edge at ``x`` on the side a box
        with its ``left``/other edge there presents, at ``y_touch``: what
        ``dev.edges`` carries once the boxes are one polygon -- a side another
        box abuts is interior and not an edge at all."""
        def spans(edge_index):
            return [
                (min(bx[1], bx[3]), max(bx[1], bx[3]))
                for bx in core
                if abs(bx[edge_index] - x) < eps
            ]

        mine, theirs = spans(0 if left else 2), spans(2 if left else 0)
        for s0, s1 in minus(union(mine), union(theirs)):
            if s0 - eps <= y_touch <= s1 + eps:
                return s1 - s0
        return 0.0

    raw = min(side(px, py, True) for px, py in geom["ports"])
    raw = min(raw, min(side(px + w_um, py, False) for px, py in geom["ports"]))
    bends = legs - 1
    gaps = {round(core[i + 1][0] - core[i][2], 9) for i in range(legs - 1)}
    return {
        "w": w_um,
        "l": raw + (w_um if bends > 0 else 0.0),
        "b": bends,
        "ps": min(gaps) if gaps else 0.0,
    }
