#!/usr/bin/env python3
"""Build a closed-loop current-step transient deck from a PSRR probe deck.

usage: mktran.py <closed_loop_psrr probe deck> <step_a> <deck_out> <wrdata_out>

Issue #970's time-domain cross-check of the AC loop gain: the SAME closed
loop the PSRR bench simulates (bandgap_core + bandgap_amp + bandgap_startup,
fb not broken), a current step `Istep 0 fb pwl(...)` applied from 1 us to
3 us (1 ns edges), `tran 0.5n 5u 0 1n` from the deck's own `.nodeset`-seeded
operating point. The vdd AC stimulus is removed (DC only), the `.control`
block is replaced by `op` prints + the transient + one `wrdata` of fb, vref,
d1, d2, pn and tail. Nothing else in the deck changes.
"""
from __future__ import annotations

import re
import sys

def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    src, amp, deck_out, wrdata_out = argv[1], float(argv[2]), argv[3], argv[4]
    text = open(src, encoding="utf-8").read()
    text, n_vdd = re.subn(r"^Vvdd vdd 0 DC ([0-9.]+) AC 1 0$", r"Vvdd vdd 0 DC \1",
                          text, flags=re.M)
    if n_vdd != 1:
        sys.exit("mktran.py: the `Vvdd ... AC 1 0` stimulus line was not found")
    text, n_sub = re.subn(r"^Vsub sub! vss dc 0$",
                          "Vsub sub! vss dc 0\n"
                          "Istep 0 fb pwl(0 0 1u 0 1.001u %g 3u %g 3.001u 0 5u 0)"
                          % (amp, amp), text, flags=re.M)
    if n_sub != 1:
        sys.exit("mktran.py: the `Vsub` ground-reference line was not found")
    text, n_save = re.subn(r"^\.save .*$",
                           ".save v(fb) v(sns1) v(sns2) v(vref) v(det) i(Vmkfb) "
                           "i(Vvdd) v(d1) v(d2) v(pn) v(tail)", text, flags=re.M)
    if n_save != 1:
        sys.exit("mktran.py: the `.save` line was not found")
    control = """.control
pre_osdi @@OSDI_DIR@@/psp103.osdi
pre_osdi @@OSDI_DIR@@/psp103_nqs.osdi
pre_osdi @@OSDI_DIR@@/mosvar.osdi
pre_osdi @@OSDI_DIR@@/r3_cmc.osdi
op
print v(fb)
print v(sns1)
print v(sns2)
print v(vref)
print v(det)
print i(Vmkfb)
tran 0.5n 5u 0 1n
wrdata @@TRAN_OUT@@ v(fb) v(vref) v(d1) v(d2) v(pn) v(tail)
.endc
"""
    m = re.search(r"pre_osdi (\S+)/psp103\.osdi", text)
    if not m:
        sys.exit("mktran.py: the body's pre_osdi line was not found")
    control = control.replace("@@OSDI_DIR@@", m.group(1)).replace("@@TRAN_OUT@@", wrdata_out)
    text, n_ctl = re.subn(r"^\.control\n.*?^\.endc\n", control, text, flags=re.S | re.M)
    if n_ctl != 1:
        sys.exit("mktran.py: the body's `.control` block was not found")
    text = text.replace("* sg13g2-bandgap -- sim/closed-loop-psrr/attribution local probe (issue #631)\n",
                        "* sg13g2-bandgap -- closed-loop current-step transient (issue #970; "
                        "built by sim/loop-gain-phase-margin/invariance/mktran.py)\n"
                        "* step_a=%g A into fb, applied 1 us .. 3 us, tran 0.5n 5u 0 1n\n" % amp)
    open(deck_out, "w", encoding="utf-8").write(text)
    print(f"wrote {deck_out} (step_a={amp:g} A)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
