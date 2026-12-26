#!/usr/bin/env bash
# sg13g2-bandgap -- closed-loop-vref-pvt (schematic DUT) on the `klt sim`
# harness (issue #467, the bench behind the ratified Output-reference
# nominal row and the sanity anchor every other vref bench cites).
#
#   sim/closed-loop-vref-pvt/run_klt_sim.sh --sanity  # one local corner, vs this bench's own committed record
#   sim/closed-loop-vref-pvt/run_klt_sim.sh --batch   # the 45-point PVT grid, on the fleet (resumable)
#   sim/closed-loop-vref-pvt/run_klt_sim.sh --record  # mint evidence from the enriched report
#
# This is the schematic twin of sim/closed-loop-vref-pvt-pex/run_klt_sim.sh
# and shares its driver (sim/harness/pex_runner.sh + pex_vref_runner.sh's
# anchor check): the grid runs as 15 requests (5 processes x 3 supplies) of
# 3 temperatures each, merged deterministically before the adapter. The DUT
# is the schematic, carried verbatim in the body template, so there is no
# extraction and no generated body. The old run_pvt_sweep.sh (removed in
# #519; see git history) is kept as the point-definition reference only: it
# must not be run as a grid on a dispatch host.
#
# SANITY GATE. One local typ/27C/3.30V corner must land on this bench's own
# committed record's vref_3ms: same DUT, fixture, solver options and
# measurement as the committed grid, so the band is tight -- a miss means the
# wrapper, not the DUT, is wrong. The anchor is 1.04881 V since issue #957
# re-stamped it on the resized amplifier; it was 1.04728 V (20261001-085908-
# e5507b2 through 20261122-181757-c5b84561, all simulated XMN1-XM4 at
# w=10u l=1u).
#
# Resumable: a per-variant report that passed AND carries a matching
# submission identity (#332) is not re-submitted.
set -euo pipefail

EXP="closed-loop-vref-pvt"
STEM="closed_loop_vref_pvt"
VDDS=(2.97 3.30 3.63)
source "$(dirname "${BASH_SOURCE[0]}")/../harness/pex_runner.sh"
source "${HARNESS_DIR}/pex_vref_runner.sh"

# The schematic DUT: XMSENSE's width, the width-rendered WORK body
# template and the three netlists in the submission identity (issue #650).
pex_schematic_dut_setup

# Sanity anchor: this bench's own newest committed record, typ/27C/3.30V
# vref_3ms (trim-bearing). Re-stamped in issue #957 for the resized amplifier
# (XMN1-XM4 w=40u l=4u, design/netlist/bandgap_amp.spice): the pre-resize
# cards through this same wrapper reproduce the old 1.04728 V exactly, and
# the resized cards read 1.04881 V (+1.53 mV). Values only -- the tolerance
# is not widened, and closed-loop-vref-pvt-pex / -boxtc still gate on the
# pre-resize 1.04728 V because their DUTs are not re-run (#946, #278).
ANCHOR_VREF_V="1.04881"
ANCHOR_TOL_V="0.0005"

pex_record_companion() {
  # The endpoint-method derivation is shared with this bench's twin:
  # sim/harness/pex_vref_runner.sh's pex_endpoint_tc_companion (issue #496).
  pex_endpoint_tc_companion
}

schematic_vref_main
