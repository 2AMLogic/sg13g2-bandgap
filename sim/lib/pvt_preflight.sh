#!/usr/bin/env bash
# Shared PVT-sweep preflight, sourced (not executed) from the top level of an
# experiment script (each sim/*/run_pvt_sweep.sh and the similar runners under
# sim/*/): checks the toolchain, resolves paths, stamps provenance, and defines
# the shared PVT grid and the four helpers below. Callers keep their own CSV
# header, per-point measurement extraction, pass/fail criteria and
# records/<id>.md narrative -- none of that is shared here on purpose.
#
# Caller contract:
#   - `set -euo pipefail` before sourcing: the PDK / ngspice / OSDI checks
#     below `exit 3` directly rather than returning a status.
#   - Set DUT_NETLIST to the DUT netlist path (repo-relative, usable as a git
#     pathspec) that DUT_GIT_SHA is derived from -- the one value that
#     legitimately differs between experiments, e.g.
#     design/netlist/bandgap_core.spice vs design/netlist/bandgap_startup.spice.
#   - Source this file directly from the experiment script's top level (not
#     from inside a function) so `${BASH_SOURCE[1]}` below resolves to the
#     calling script's own path.
#
# Provides on return:
#   SCRIPT_DIR, SIM_DIR, REPO_ROOT, EXPERIMENT_DIR -- path resolution
#   PDK_ROOT, PDK (via sim/env.sh); OSDI_DIR (OSDI models preflighted)
#   DUT_GIT_SHA, REPO_GIT_SHA, RECORD_ID, NGSPICE_VERSION
#   CORNERS_OUT, SNAPSHOTS_OUT, RECORDS_DIR (dirs created), CSV_OUT, MD_OUT
#   total=0, passed=0, failed_points=()
#   CORNER_LABELS, VDDS, TEMPS -- the shared PVT sweep grid
#   MOS_SECTION_OF, RES_SECTION_OF, HBT_SECTION_OF -- corner-label -> PDK
#     corner-lib section maps
#   dut_git_sha(), alias_dut_git_shas(), run_pvt_point(), write_pvt_summary()
#     -- each with its own header below

if [[ -z "${DUT_NETLIST:-}" ]]; then
  echo "pvt_preflight.sh: DUT_NETLIST must be set before sourcing this file." >&2
  exit 3
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[1]}")" && pwd)"
SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${SIM_DIR}/.." && pwd)"
EXPERIMENT_DIR="${SCRIPT_DIR}"

# shellcheck source=/dev/null
source "${SIM_DIR}/env.sh"

if [[ -z "${PDK_ROOT:-}" || ! -d "${PDK_ROOT}/${PDK}/libs.tech/ngspice" ]]; then
  echo "run_pvt_sweep.sh: no resolvable ${PDK:-ihp-sg13g2} install -- see sim/env.sh output above." >&2
  exit 3
fi

if ! command -v ngspice >/dev/null 2>&1; then
  echo "run_pvt_sweep.sh: ngspice not found on PATH." >&2
  exit 3
fi

# Every PVT-sweep testbench instantiates OSDI-backed compact models, so fail
# here with an actionable message rather than logs full of "Unable to find
# definition of model".
if ! "${SIM_DIR}/tools/build-osdi.sh" --check >/dev/null 2>&1; then
  echo "run_pvt_sweep.sh: OSDI device models missing or not loadable." >&2
  echo "run_pvt_sweep.sh: run  sim/tools/build-osdi.sh  first (see sim/README.md)." >&2
  "${SIM_DIR}/tools/build-osdi.sh" --check >&2 || true
  exit 3
fi
OSDI_DIR="${SG13G2_OSDI_DIR:-${PDK_ROOT}/${PDK}/libs.tech/ngspice/osdi}"

# dut_git_sha PATH
#   Prints PATH's most recent commit's short SHA (PATH is a repo-relative git
#   pathspec, resolved against REPO_ROOT), or "unknown" if PATH has no git
#   history or git itself fails. Callers stamping a second/third provenance
#   file (bandgap_amp, bandgap_startup, a layout GDS) call this instead of
#   re-deriving DUT_GIT_SHA's one-liner inline.
dut_git_sha() {
  git -C "${REPO_ROOT}" log -1 --format=%h -- "$1" 2>/dev/null || echo unknown
}

# alias_dut_git_shas LABEL=PATH [LABEL=PATH ...]
#   Sets DUT_CORE_GIT_SHA="${DUT_GIT_SHA}" -- the alias every multi-DUT caller
#   needs, since DUT_GIT_SHA/DUT_NETLIST refer to the core schematic in every
#   co-simulation experiment -- then DUT_<LABEL>_GIT_SHA="$(dut_git_sha PATH)"
#   for each LABEL=PATH pair given, e.g.
#   `alias_dut_git_shas AMP=design/netlist/bandgap_amp.spice
#   STARTUP=design/netlist/bandgap_startup.spice`.
alias_dut_git_shas() {
  DUT_CORE_GIT_SHA="${DUT_GIT_SHA}"
  local pair label path
  for pair in "$@"; do
    label="${pair%%=*}"
    path="${pair#*=}"
    printf -v "DUT_${label}_GIT_SHA" '%s' "$(dut_git_sha "${path}")"
  done
}

DUT_GIT_SHA="$(dut_git_sha "${DUT_NETLIST}")"
REPO_GIT_SHA="$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || echo unknown)"
RECORD_ID="$(date -u +%Y%m%d-%H%M%S)-${REPO_GIT_SHA}"

CORNERS_OUT="${EXPERIMENT_DIR}/corners/${RECORD_ID}"
SNAPSHOTS_OUT="${EXPERIMENT_DIR}/netlist-snapshots/${RECORD_ID}"
RECORDS_DIR="${EXPERIMENT_DIR}/records"
mkdir -p "${CORNERS_OUT}" "${SNAPSHOTS_OUT}" "${RECORDS_DIR}"

CSV_OUT="${RECORDS_DIR}/${RECORD_ID}.csv"
MD_OUT="${RECORDS_DIR}/${RECORD_ID}.md"

NGSPICE_VERSION="$(ngspice -v 2>&1 | sed -n '2p')"

total=0
passed=0
failed_points=()

# The shared PVT sweep grid (process corner x supply x temperature) and the
# corner-label -> PDK corner-lib section maps every experiment uses to build
# its per-point netlist. CORNER_LABELS: typ/bcs/wcs reuse the label the PDK
# itself assigns in cornerHBT.lib and cornerRES.lib, paired with the
# cornerMOShv.lib section of matching intent (tt / ff = best case / ss = worst
# case). sf and fs are the two skewed MOS corners, which cornerHBT.lib and
# cornerRES.lib have no counterpart for, so RES_SECTION_OF and HBT_SECTION_OF
# fall them back to the typical sections -- see
# sim/core-open-loop-bias/README.md for the full pairing rationale.
# Keep each map on one `declare -A` line: sim/harness/klt_corner_bundle.py
# parses them line by line to re-derive the `klt sim` corner table.
CORNER_LABELS=(typ bcs wcs sf fs)
VDDS=(2.97 3.30 3.63)
TEMPS=(-40 27 125)
declare -A MOS_SECTION_OF=( [typ]=mos_tt [bcs]=mos_ff [wcs]=mos_ss [sf]=mos_sf [fs]=mos_fs )
declare -A RES_SECTION_OF=( [typ]=res_typ [bcs]=res_bcs [wcs]=res_wcs [sf]=res_typ [fs]=res_typ )
# Only read by callers whose DUT includes a real bipolar device; callers
# without one never reference this map.
declare -A HBT_SECTION_OF=( [typ]=hbt_typ [bcs]=hbt_bcs [wcs]=hbt_wcs [sf]=hbt_typ [fs]=hbt_typ )

# run_pvt_point NETLIST LOG
#   Runs one ngspice batch invocation against NETLIST, logging to LOG, then
#   scans the log for the model-load-failure signature every PVT sweep treats
#   as a hard failure of the point (a missing/unloadable OSDI model does not
#   always produce a non-zero ngspice exit, so `rc` alone is not sufficient).
#   Sets on return (caller-visible, not local):
#     rc          -- ngspice's exit status
#     model_error -- 1 if the log matched a model-load-failure signature, else 0
#   Per-point measurement extraction and pass/fail criteria from LOG stay
#   with the caller.
run_pvt_point() {
  local netlist="$1"
  local log="$2"

  set +e
  ngspice -b "${netlist}" > "${log}" 2>&1
  rc=$?
  set -e

  model_error=0
  if grep -qiE "Unable to find definition of model|couldn't be loaded|Unknown model type" "${log}"; then
    model_error=1
  fi
}

# write_pvt_summary
#   Prints the "Wrote N/M PASS -> MD_OUT" summary line and, if any points
#   failed, prints the failed-point list to stderr and exits 1. Call it as
#   the last statement of each caller, once MD_OUT, passed, total and
#   failed_points are final.
write_pvt_summary() {
  echo "Wrote ${passed}/${total} PASS -> ${MD_OUT}"
  if [[ ${#failed_points[@]} -gt 0 ]]; then
    echo "FAILED POINTS: ${failed_points[*]}" >&2
    exit 1
  fi
}
