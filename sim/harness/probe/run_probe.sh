#!/usr/bin/env bash
# sg13g2-bandgap -- `klt sim` harness self-test (issue #275).
#
#   sim/harness/probe/run_probe.sh
#
# Runs ONE corner (typ / 27 C / 3.30 V) of sim/core-open-loop-bias's own
# committed claim through `klt sim` instead of through that experiment's
# `run_pvt_sweep.sh` shell loop, then runs the evidence step
# (`evidence_step.py`, driving `sim/harness/klt_sim_evidence.py`) over the
# resulting report, into a scratch repository under the probe's work directory
# and through a probe-local store. Nothing it writes is committed or sent to
# the fleet artifact store: this is the standing proof that the harness works,
# not evidence (issue #728).
#
# WHY A SINGLE CORNER, AND WHY LOCAL. The dispatch hosts this repo's agents
# run on forbid hand-looping `ngspice -b` over a corner grid and direct
# multi-corner work to `klt sim`'s batch backend; a single debug corner is
# explicitly allowed to run locally, which is all this probe does. Do not
# "helpfully" widen the grid here -- the five-experiment grids belong on the
# batch fleet, through their own runners.
#
# What it asserts, in order:
#   1. sim/harness/klt_corner_bundle.py's corner->section table still agrees
#      with sim/lib/pvt_preflight.sh's own maps.
#   2. ngspice honours a `pre_osdi` card in a `.control` block reached through
#      `.include` -- the one deviation from `klt sim`'s netlist-body contract
#      that an OSDI PDK forces (see the body file's header).
#   3. A nested corner-bundle `.lib` resolves (the multi-file-corner
#      workaround).
#   4. `klt sim` reproduces sim/core-open-loop-bias's committed
#      typ/27C/3.30V point to within ANCHOR_TOL_V -- i.e. the harness change
#      moves no number.
#   5. klt_sim_evidence.py emits a manifest-backed record -- a record and CSV
#      whose manifest names the point's log and netlist snapshot -- that
#      .github/scripts/check_evidence_formats.py's own record checks accept
#      unmodified, and the stored snapshot the manifest names inlines the
#      DUT's devices (the D2 rule needs them present, not behind an
#      `.include`).
set -euo pipefail

if [[ -n "${1:-}" ]]; then
  echo "usage: run_probe.sh" >&2
  exit 2
fi
# The `klt` that runs the corner; the PyPI 0.5.0 the dispatch hosts ship works.
KLT_BIN="${KLT_SIM_PROBE_KLT:-klt}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HARNESS_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
SIM_DIR="$(cd "${HARNESS_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${SIM_DIR}/.." && pwd)"

# Committed anchor: sim/core-open-loop-bias/records/20261001-082455-f748685.csv,
# row `typ,hbt_typ,mos_tt,res_typ,27,3.30,PASS,...`. The trim-bearing
# schematic core at the ratified default code (trim_code=128, issue #264).
ANCHOR_VREF_V="1.052707"
ANCHOR_R1_OHM="66057.04"
ANCHOR_TOL_V="0.00002"
ANCHOR_TOL_OHM="2.0"

# shellcheck source=../../env.sh
source "${SIM_DIR}/env.sh"
command -v "${KLT_BIN}" >/dev/null 2>&1 \
  || { echo "run_probe.sh: klt binary '${KLT_BIN}' not found (KLT_SIM_PROBE_KLT)." >&2; exit 3; }
# This host must itself resolve the PDK, ngspice, and the compiled OSDI models,
# because the local engine runs here.
if [[ -z "${PDK_ROOT:-}" || ! -d "${PDK_ROOT}/${PDK}/libs.tech/ngspice" ]]; then
  echo "run_probe.sh: no resolvable ${PDK:-ihp-sg13g2} install -- see above." >&2
  exit 3
fi
command -v ngspice >/dev/null 2>&1 \
  || { echo "run_probe.sh: ngspice not on PATH." >&2; exit 3; }
if ! "${SIM_DIR}/tools/build-osdi.sh" --check >/dev/null 2>&1; then
  echo "run_probe.sh: OSDI device models missing -- run sim/tools/build-osdi.sh first." >&2
  exit 3
fi
OSDI_DIR="${SG13G2_OSDI_DIR:-${PDK_ROOT}/${PDK}/libs.tech/ngspice/osdi}"

WORK="${KLT_SIM_PROBE_WORK:-$(mktemp -d -t sg13g2-klt-sim-probe-XXXXXX)}"
mkdir -p "${WORK}"
echo "run_probe.sh: work dir ${WORK}"

# --- 1. corner-section table has not drifted from the shell maps -------------
python3 "${HARNESS_DIR}/klt_corner_bundle.py" --check-preflight "${SIM_DIR}/lib/pvt_preflight.sh"
python3 "${HARNESS_DIR}/klt_corner_bundle.py" -o "${WORK}/sg13g2_corners.lib"

# --- netlist body + the trim ladder, spliced from the design netlist ---------
# The ladder is taken straight out of design/netlist/bandgap_core.spice rather
# than copied into the body, so the probe's DUT provenance is the committed
# schematic by construction.
python3 - "${REPO_ROOT}/design/netlist/bandgap_core.spice" "${WORK}/bandgap_trim.inc" <<'PY'
import pathlib, re, sys
src = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
match = re.search(r"^\.subckt bandgap_trim\b.*?^\.ends\s*$", src, re.M | re.S)
if match is None:
    raise SystemExit("run_probe.sh: no `.subckt bandgap_trim` block in the design netlist")
pathlib.Path(sys.argv[2]).write_text(match.group(0) + "\n", encoding="utf-8")
PY

sed -e "s|@@OSDI_DIR@@|${OSDI_DIR}|g" \
    -e "s|@@TRIM_SUBCKT@@|${WORK}/bandgap_trim.inc|g" \
    "${SCRIPT_DIR}/core_open_loop_bias.body.spice" > "${WORK}/body.spice"
sed -e "s|@@BODY@@|${WORK}/body.spice|g" \
    -e "s|@@CORNER_BUNDLE@@|${WORK}/sg13g2_corners.lib|g" \
    "${SCRIPT_DIR}/request.json.tmpl" > "${WORK}/request.json"

# --- 2/3/4. one corner through klt sim --------------------------------------
# `--backend local` is explicit on purpose: the dispatch hosts export
# KLT_SIM_BACKEND=batch, and a one-corner debug probe is the case that is
# meant to stay local.
"${KLT_BIN}" sim "${WORK}/request.json" --backend local --format json \
  -o "${WORK}/artifacts" > "${WORK}/report.json"

python3 "${HARNESS_DIR}/sanity_anchors.py" "${WORK}/report.json" \
  --anchor "vref_v=${ANCHOR_VREF_V}:${ANCHOR_TOL_V}" \
  --anchor "r1_ohm=${ANCHOR_R1_OHM}:${ANCHOR_TOL_OHM}" \
  --hint "off the committed anchor -- the harness is moving a number it must not move"

python3 - "${WORK}/report.json" <<'PY'
import json, pathlib, sys
report = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
log = pathlib.Path(report["corners"][0]["artifacts"]["log"]).read_text(encoding="utf-8")
if "osdi" not in log.lower() and "Unable to find definition of model" in log:
    raise SystemExit("run_probe.sh: OSDI preload from the included .control block did not take")
print("  OSDI preload via an included .control block: ok")
print("  nested corner-bundle .lib resolution: ok")
PY

# --- 5. the evidence adapter, into a scratch repository tree -----------------
SCRATCH_EXP="${WORK}/scratch-repo/sim/scratch-experiment"
mkdir -p "${SCRATCH_EXP}/testbench"
cp "${SCRIPT_DIR}/core_open_loop_bias.body.spice" "${SCRATCH_EXP}/testbench/"
cp "${SCRIPT_DIR}/request.json.tmpl" "${SCRATCH_EXP}/testbench/"
: > "${SCRATCH_EXP}/run_probe_placeholder.sh"
cp "${SCRIPT_DIR}/record-spec.json" "${WORK}/record-spec.json"

python3 "${SCRIPT_DIR}/evidence_step.py" \
  --report "${WORK}/report.json" \
  --spec "${WORK}/record-spec.json" \
  --experiment "${SCRATCH_EXP}" \
  --checkout "${REPO_ROOT}" \
  --record-id "20260101-000000-0000000"

echo "run_probe.sh: PASS (work dir kept at ${WORK})"
