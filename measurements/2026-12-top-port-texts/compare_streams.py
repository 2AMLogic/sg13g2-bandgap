#!/usr/bin/env python3
"""Before/after KLayout comparison of the SG13CMOS5L ``bandgap_top`` stream
(issue #937): prove the regenerated GDS differs from the pre-change one by
nothing but the three ``Metal1.text`` (8, 25) port texts.

Run from the repo root with the ``before`` stream extracted from git::

    git show <base>:layout/sg13cmos5l-bandgap_top/sg13cmos5l-bandgap_top.gds > /tmp/top_before.gds
    uv run --with klayout python3 measurements/2026-12-top-port-texts/compare_streams.py \\
        /tmp/top_before.gds layout/sg13cmos5l-bandgap_top/sg13cmos5l-bandgap_top.gds

Two independent passes over the same pair of files, because each can fail
where the other is blind:

1. ``kdb.LayoutDiff`` -- KLayout's own layout comparison (the engine behind
   its diff script), used as a boolean certificate: the pair as given must
   *differ*, and the ``after`` layout with the whole (8, 25) layer deleted
   must be *identical* to ``before`` in every respect the default flags
   compare (dbu, cell set and names, the layer table, instances, boxes,
   polygons, paths, texts with their details and orientation, properties).
   That is the stream-level form of the negative control "the after stream
   with just those three texts removed".
2. A per-cell, per-layer **census** -- multisets of every non-text shape
   (kind plus every hull/hole vertex), every text (string, position, size,
   orientation) and every instance (child cell, transform, array stride) --
   diffed element by element. This is what names the difference: pass 1
   only says whether two layouts are equal, and it does not depend on the
   order KLayout writes records in.

Exit 0 only when both passes agree: pass 1 as above, and pass 2's added set
exactly three (8, 25) texts in the top cell -- ``vdd``, ``vss`` and ``vref``,
each at the point of its (8, 2) counterpart -- with nothing removed. Prints
a JSON summary on stdout.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter

import klayout.db as kdb

TOP_CELL = "sg13cmos5l_bandgap_top"
PORT_TEXT_LAYER = (8, 25)  # Metal1.text -- what the PDK LVS runset reads
PIN_TEXT_LAYER = (8, 2)  # Metal1.pin -- what the curated deck reads
PORTS = ("vdd", "vss", "vref")


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _layer_key(layer: int, datatype: int) -> str:
    return f"{layer}/{datatype}"


PORT_TEXT_KEY = _layer_key(*PORT_TEXT_LAYER)
PIN_TEXT_KEY = _layer_key(*PIN_TEXT_LAYER)


# --------------------------------------------------------------------------- #
# Pass 1: kdb.LayoutDiff -- KLayout's own layout comparison
# --------------------------------------------------------------------------- #
def layout_diff_equal(a: kdb.Layout, b: kdb.Layout) -> bool:
    """``True`` when KLayout's own ``LayoutDiff`` finds the two layouts
    identical under its default flags."""
    return kdb.LayoutDiff().compare(a, b, False)


# --------------------------------------------------------------------------- #
# Pass 2: per-cell, per-layer census
# --------------------------------------------------------------------------- #
def _shape_key(shape: kdb.Shape) -> tuple:
    """Canonical, write-order-independent key for one non-text shape."""
    if shape.is_box():
        box = shape.box
        return ("box", box.left, box.bottom, box.right, box.top)
    kind = "path" if shape.is_path() else "polygon"
    poly = shape.polygon
    points = tuple((p.x, p.y) for p in poly.each_point_hull())
    holes = tuple(
        tuple((p.x, p.y) for p in poly.each_point_hole(i)) for i in range(poly.holes())
    )
    return (kind, points, holes)


def _text_key(shape: kdb.Shape) -> tuple:
    text = shape.text
    return (text.string, text.x, text.y, text.size, text.trans.to_s())


def _instance_key(ly: kdb.Layout, inst: kdb.Instance) -> tuple:
    return (
        ly.cell(inst.cell_index).name,
        inst.cplx_trans.to_s(),
        inst.is_regular_array(),
        inst.na,
        inst.nb,
        inst.a.x,
        inst.a.y,
        inst.b.x,
        inst.b.y,
    )


def census(ly: kdb.Layout) -> dict:
    """``dbu`` plus one multiset (a ``Counter``) each for the layer table,
    every non-text shape, every text and every instance, the last three keyed
    ``(cell, layer/datatype, ...)``."""
    shapes: Counter = Counter()
    texts: Counter = Counter()
    instances: Counter = Counter()
    for cell in ly.each_cell():
        for inst in cell.each_inst():
            instances[(cell.name, _instance_key(ly, inst))] += 1
        for index in ly.layer_indexes():
            info = ly.get_info(index)
            for shape in cell.shapes(index).each():
                key = (cell.name, _layer_key(info.layer, info.datatype))
                if shape.is_text():
                    texts[key + _text_key(shape)] += 1
                else:
                    shapes[key + _shape_key(shape)] += 1
    return {
        "dbu": ly.dbu,
        "layers": Counter(
            _layer_key(ly.get_info(i).layer, ly.get_info(i).datatype) for i in ly.layer_indexes()
        ),
        "shapes": shapes,
        "texts": texts,
        "instances": instances,
    }


def _delta(before: Counter, after: Counter) -> dict:
    return {
        "added": sorted((after - before).elements()),
        "removed": sorted((before - after).elements()),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: compare_streams.py <before.gds> <after.gds>", file=sys.stderr)
        return 2
    before_path, after_path = argv[1], argv[2]
    before, after = kdb.Layout(), kdb.Layout()
    before.read(before_path)
    after.read(after_path)

    # Pass 1.
    layouts_differ = not layout_diff_equal(before, after)
    stripped = kdb.Layout()
    stripped.read(after_path)
    port_layer = stripped.find_layer(*PORT_TEXT_LAYER)
    if port_layer is not None:
        stripped.delete_layer(port_layer)
    identical_without_port_layer = layout_diff_equal(before, stripped)

    # Pass 2.
    cb, ca = census(before), census(after)
    kinds = ("shapes", "texts", "instances", "layers")
    delta = {kind: _delta(cb[kind], ca[kind]) for kind in kinds}
    added_texts = delta["texts"]["added"]
    removed_is_empty = not any(delta[kind]["removed"] for kind in delta)
    nothing_else_added = (
        not any(delta[kind]["added"] for kind in ("shapes", "instances"))
        and delta["layers"]["added"] == [PORT_TEXT_KEY]
    )
    pin_points = {
        key[2]: (key[3], key[4]) for key in ca["texts"] if key[:2] == (TOP_CELL, PIN_TEXT_KEY)
    }
    census_only_port_texts = (
        removed_is_empty
        and nothing_else_added
        and all(key[:2] == (TOP_CELL, PORT_TEXT_KEY) for key in added_texts)
        and sorted(key[2] for key in added_texts) == sorted(PORTS)
        and all((key[3], key[4]) == pin_points.get(key[2]) for key in added_texts)
    )
    verdict = (
        census_only_port_texts
        and layouts_differ
        and identical_without_port_layer
        and cb["dbu"] == ca["dbu"]
    )

    summary = {
        "before": {"path": before_path, "sha256": sha256_of(before_path)},
        "after": {"path": after_path, "sha256": sha256_of(after_path)},
        "klayout_version": getattr(kdb, "__version__", None),
        "dbu": {"before": cb["dbu"], "after": ca["dbu"]},
        "cells": sorted(c.name for c in after.each_cell()),
        "census_totals_after": {k: sum(ca[k].values()) for k in kinds},
        "census_delta": delta,
        "klayout_layout_diff": {
            "before_vs_after_identical": not layouts_differ,
            "before_vs_after_without_port_text_layer_identical": identical_without_port_layer,
        },
        "only_delta_is_three_port_texts": verdict,
    }
    json.dump(summary, sys.stdout, indent=2, default=str)
    print()
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
