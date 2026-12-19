#!/usr/bin/env bash
# Shared helpers for the PVT-sweep runners under sim/*/. Source it (do not
# execute it) from the experiment script's top level: sourcing only defines
# the five functions below and has no preconditions. Each header states what
# its function reads when called and what it sets for the caller.

# common_pvt_sed_args TEMP_C VDD CORNER_LABEL
#   Sets COMMON_SED_ARGS (caller-visible, not local) to the six `-e` clauses
#   shared by every PVT sweep's template-render `sed` call: @@PDK_ROOT@@,
#   @@PDK@@ and @@OSDI_DIR@@, read from the PDK_ROOT, PDK and OSDI_DIR
#   variables, plus @@TEMP_C@@, @@VDD@@ and @@CORNER_LABEL@@ from the
#   arguments. Call it once per point, right before the `sed`, and splice
#   `"${COMMON_SED_ARGS[@]}"` in next to the script's own `-e` clauses; the
#   order does not matter because every placeholder is a distinct literal.
#   Needs PDK_ROOT, PDK and OSDI_DIR set by call time. sim/lib/pvt_preflight.sh
#   provides them (PDK_ROOT/PDK via sim/env.sh, OSDI_DIR itself); a caller
#   that resolves all three itself need not source the preflight.
common_pvt_sed_args() {
  local temp_c="$1" vdd="$2" corner_label="$3"
  COMMON_SED_ARGS=(
    -e "s|@@PDK_ROOT@@|${PDK_ROOT}|g"
    -e "s|@@PDK@@|${PDK}|g"
    -e "s|@@OSDI_DIR@@|${OSDI_DIR}|g"
    -e "s|@@TEMP_C@@|${temp_c}|g"
    -e "s|@@VDD@@|${vdd}|g"
    -e "s|@@CORNER_LABEL@@|${corner_label}|g"
  )
}

# next_corner_id CORNER TEMP_C VDD
#   Increments the caller-visible counter `total` and sets the caller-visible
#   corner_id, netlist and log for the next PVT point:
#     corner_id = "${CORNER}_${TEMP_C}c_${VDD}v"
#     netlist   = "${SNAPSHOTS_OUT}/${corner_id}.spice"
#     log       = "${CORNERS_OUT}/${corner_id}.log"
#   That corner-id grammar (`<process>_<temp>c_<supply>v`, sim/README.md) is
#   the on-disk name every committed record references, so call it first in
#   the per-point loop body with the point's exact CORNER/TEMP_C/VDD values.
#   Needs `total` (initialised to 0), SNAPSHOTS_OUT and CORNERS_OUT set by
#   call time; sim/lib/pvt_preflight.sh sets all three.
next_corner_id() {
  local corner="$1" temp_c="$2" vdd="$3"
  total=$((total + 1))
  corner_id="${corner}_${temp_c}c_${vdd}v"
  netlist="${SNAPSHOTS_OUT}/${corner_id}.spice"
  log="${CORNERS_OUT}/${corner_id}.log"
}

# extract_measure NAME LOGFILE
#   Prints the value of ngspice's `.measure` line NAME in LOGFILE: the third
#   whitespace-delimited field of the first matching line (`<name> = <value>`
#   or `<name> = <value> at=...`). Needs only its arguments. NAME is spliced
#   into a `grep -E` pattern, so pass a literal `.measure` name.
#   A miss prints an empty string rather than failing: `|| true` stops a
#   non-converged corner (no `.measure` line printed) from aborting the whole
#   sweep under the caller's `set -euo pipefail`; the caller's own `-z` check
#   then records that point as FAIL.
extract_measure() {
  local name="$1" logfile="$2"
  grep -E "^${name}" "${logfile}" | head -1 | awk '{print $3}' || true
}

# extract_op_voltage NODE LOGFILE
#   Prints the `.op` voltage of node NODE from LOGFILE: the second `=`-delimited
#   field of the first matching `v(node) = <value>` line, spaces stripped.
#   Needs only its arguments. NODE is spliced into a `grep -E` pattern, so
#   pass a literal node name (e.g. `fb`, `fb_load`). A miss prints an empty
#   string for the same reason, and with the same effect, as extract_measure().
extract_op_voltage() {
  local node="$1" logfile="$2"
  grep -E "^v\(${node}\)" "${logfile}" | head -1 | awk -F'=' '{print $2}' | tr -d ' ' || true
}

# abs_diff A B
#   Prints |A - B|; `abs_diff X 0` is the plain absolute value of X. Needs
#   only its arguments.
abs_diff() {
  local a="$1" b="$2"
  awk -v a="${a}" -v b="${b}" 'BEGIN{d=a-b; print (d<0)?-d:d}'
}
