#!/usr/bin/env python3
"""Check that a rendered bench deck carries design/netlist/bandgap_amp.spice.

usage: check_amp_cards.py <deck.spice> <bandgap_amp.spice> OUT_NODE IN_P_NODE IN_N_NODE

Every X* card of the netlist (XMTAIL, XMP1-4, XMN1-4: name, five nodes,
model, w, l, ng, m) must appear in the deck exactly once, with only the
three interface nodes renamed (the netlist's `out`, `in_p`, `in_n` are the
bench's fb/fb_src, sns2, sns1). Prints one line per device and exits 1 on
the first card that differs or is missing. Used by issue #970's study so the
"rendered deck matches design/" claim is checked, not asserted.
"""
from __future__ import annotations

import sys


def cards(text: str, node_map: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("X"):
            continue
        if " sg13_hv_" not in s:
            continue
        name, rest = s.split(" ", 1)
        if name in out:
            sys.exit(f"check_amp_cards.py: duplicate card {name}")
        nodes, params = rest.rsplit(" sg13_hv_", 1)
        mapped = [node_map.get(n, n) for n in nodes.split()]
        out[name] = " ".join(mapped) + " sg13_hv_" + params
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 6:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    deck, netlist = open(argv[1]).read(), open(argv[2]).read()
    node_map = {"out": argv[3], "in_p": argv[4], "in_n": argv[5]}
    want = cards(netlist, node_map)
    have = cards(deck, node_map)
    bad = 0
    for name, card in want.items():
        got = have.get(name)
        if got != card:
            print(f"MISMATCH {name}: deck {got!r} != netlist {card!r}")
            bad += 1
        else:
            print(f"match {name}: {card}")
    extra = sorted(set(have) - set(want))
    print(f"amp cards: {len(want) - bad} of {len(want)} match {argv[2]} "
          f"({len(extra)} other X cards in the deck: core, startup, ladder)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
