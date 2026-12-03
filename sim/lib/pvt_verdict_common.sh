#!/usr/bin/env bash
# Shared PVT closed-loop pass-criteria constants and verdict helpers for the
# sweep runners under sim/*/. Source it (do not execute it) from the
# experiment script's top level: sourcing only assigns the four constants
# below and defines the three functions. Nothing here reads another file's
# variables, so sim/lib/pvt_preflight.sh is not a prerequisite -- only
# tally_verdict needs the `passed`/`failed_points` state it initialises.
# Each header states what its helper needs when called and what it prints or
# sets for the caller; the per-experiment `.measure` extraction and the
# records/*.md narrative stay with the caller.
#
# The constants are the tolerances of three closed-loop criteria, all
# required at the end of the transient (fully ramped and settled):
#   1. Startup released: v(det) <= DET_RELEASE_FRAC*vdd (the release sense
#      sim/startup-trip-point and sim/startup-core-handover share) AND
#      |i(XMKFB)| <= I_MKFB_RELEASE_A, 1% of the ~5 uA/leg open-loop current.
#   2. Loop closed: |sns1 - sns2| <= DVSNS_CLOSE_V. Forcing these two nodes
#      equal is the amplifier's whole job, but a finite-gain single-stage OTA
#      cannot make them exactly equal, so this is a loop-closure tolerance,
#      not a spec claim: 20 mV is roughly 3x the ~0.4-7 mV residual of the
#      schematic's dev-time nominal check and generous against the ~55 mV
#      dVBE(Q1,Q2) swing -- loose enough for PVT-driven loop-gain variation,
#      tight enough that an unclosed loop (e.g. a polarity bug) fails it.
#   3. Not railed: fb at least FB_RAIL_MARGIN_V inside either supply rail. A
#      working negative-feedback servo finds a real interior equilibrium; a
#      positive-feedback/polarity-bug loop saturates to one supply instead.
# sim/harness/enrich_pvt_report.py re-grades the klt path with the same four
# values (pinned to this file by sim/harness/test_cmos5l_harness.py).
DET_RELEASE_FRAC="0.2"
I_MKFB_RELEASE_A="50e-9"
DVSNS_CLOSE_V="0.020"
FB_RAIL_MARGIN_V="0.05"

# pvt_closed_loop_verdict DET_V I_MKFB_A FB_V DVSNS_V VDD [SDELTA SDELTA_THRESH]
#   Prints PASS or FAIL to stdout for one PVT point from that point's measured
#   v(det), i(XMKFB), v(fb) and vdd plus DVSNS_V, the |sns1 - sns2| residual
#   the caller diffs itself. Needs only its arguments and the constants above.
#   The trailing pair is optional: omitted, sdelta and sdelta_thresh are both
#   empty and their comparison holds, leaving the three-criteria form above;
#   passed, a measured delta between two time points and that experiment's
#   own tolerance are ANDed in as a fourth, caller-local settledness claim
#   (the tolerance is not shared the way the four constants are, so its
#   rationale stays with the caller). Callers still do their own rc/
#   model_error/-z-emptiness FAIL checks first; this wraps only the awk.
pvt_closed_loop_verdict() {
  local det_v="$1" i_mkfb_a="$2" fb_v="$3" dvsns_v="$4" vdd="$5"
  local sdelta="${6:-}" sdelta_thresh="${7:-}"
  awk -v det_v="${det_v}" -v i_mkfb_a="${i_mkfb_a}" \
      -v vdd="${vdd}" -v det_frac="${DET_RELEASE_FRAC}" -v i_thresh="${I_MKFB_RELEASE_A}" \
      -v dvsns="${dvsns_v}" -v dvsns_thresh="${DVSNS_CLOSE_V}" \
      -v fb="${fb_v}" -v rail_margin="${FB_RAIL_MARGIN_V}" \
      -v sdelta="${sdelta}" -v sdelta_thresh="${sdelta_thresh}" \
    'BEGIN{
       i_abs = (i_mkfb_a < 0) ? -i_mkfb_a : i_mkfb_a;
       startup_released = (det_v <= det_frac*vdd) && (i_abs <= i_thresh);
       loop_closed = (dvsns <= dvsns_thresh);
       not_railed = (fb >= rail_margin) && (fb <= vdd - rail_margin);
       settled = (sdelta <= sdelta_thresh);
       ok = startup_released && loop_closed && not_railed && settled;
       print ok ? "PASS" : "FAIL";
     }'
}

# pvt_trip_point_verdict DET_ON FB_ON VTRIP DET_OFF FB_OFF VDD
#   Prints PASS or FAIL to stdout for one PVT point from that point's measured
#   det/fb with the startup engaged (DET_ON, FB_ON) and released (DET_OFF,
#   FB_OFF), its trip point VTRIP, and vdd. Needs only its arguments. Six
#   criteria, all required:
#     1. det_on  >= 0.8*vdd  -- engages at cold start (XRPU pulls det high)
#     2. fb_on   <= 0.1      -- ...and drives the mirror (fb held near 0 V)
#     3. vtrip   >  0        -- has a well-defined trip point (lower bound)
#     4. vtrip   <  vdd      -- has a well-defined trip point (upper bound)
#     5. det_off <= 0.2*vdd  -- disengages when the core is up (det low)
#     6. fb_off  >= 0.8*vdd  -- ...and releases the mirror (fb high)
#   sim/startup-trip-point/README.md ("What this testbench claims") owns the
#   rationale for the thresholds, not repeated here so the two cannot drift.
#   Callers still do their rc/model_error/-z-emptiness FAIL checks first;
#   this wraps only the final awk formula.
pvt_trip_point_verdict() {
  local det_on="$1" fb_on="$2" vtrip="$3" det_off="$4" fb_off="$5" vdd="$6"
  awk -v det_on="${det_on}" -v fb_on="${fb_on}" -v vtrip="${vtrip}" \
      -v det_off="${det_off}" -v fb_off="${fb_off}" -v vdd="${vdd}" \
    'BEGIN{
       ok = (det_on >= 0.8*vdd) && (fb_on <= 0.1) \
            && (vtrip > 0) && (vtrip < vdd) \
            && (det_off <= 0.2*vdd) && (fb_off >= 0.8*vdd);
       print ok ? "PASS" : "FAIL";
     }'
}

# tally_verdict VERDICT CORNER_ID
#   Increments the caller-visible counter `passed` if VERDICT is PASS, else
#   appends CORNER_ID to the caller-visible array `failed_points` (neither is
#   local, so the caller's own summary reads them after its loop). Needs
#   `passed=0` and `failed_points=()` initialised by call time, as
#   sim/lib/pvt_preflight.sh does; a runner that does not source the preflight
#   must set both itself. Call it once per point, after the verdict is fully
#   computed (by either helper above or the experiment's own formula) and
#   after corner_id is set; the CSV row `echo` after it stays the caller's.
tally_verdict() {
  local verdict="$1" corner_id="$2"
  if [[ "${verdict}" == "PASS" ]]; then
    passed=$((passed + 1))
  else
    failed_points+=("${corner_id}")
  fi
}
