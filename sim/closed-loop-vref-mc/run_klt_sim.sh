#!/usr/bin/env bash
# sg13g2-bandgap -- closed-loop-vref-mc (untrimmed-vref mismatch Monte Carlo) on the
# `klt sim` decks transport (issue #403, Part of #273).
#
#   sim/closed-loop-vref-mc/run_klt_sim.sh --sanity   # seed-parity probe: first KLT_SIM_PROBE draws
#   sim/closed-loop-vref-mc/run_klt_sim.sh --batch    # 6 points x N draws, on the fleet
#   sim/closed-loop-vref-mc/run_klt_sim.sh --record   # mint evidence (KLT_SIM_WORK=<batch dir>)
#
# KLT_SIM_N (default 300) and KLT_SIM_SEED (default 20260909, the removed run_mc.sh's) size the
# campaign. Each draw is the template the removed run_mc.sh rendered (testbench/*.spice.tmpl,
# unchanged), `.options rndseed = SEED + draw_index` included, shipped byte-for-byte
# by klt's `decks` requests; sim/harness/vref_mc_klt.py owns the rest, with the removed
# run_mc.sh's parse rules. That script looped `ngspice -b`; it was removed after 1e3baf2f; see git history.
#
# --sanity is the AC1 seed-parity probe (a few decks, never a grid): KLT_SIM_PROBE
# (default 3) nominal draws, backend KLT_SIM_SANITY_BACKEND (default batch), compared
# with the committed pre-trim record's draws at the same seeds.
#
# A deck-list request refuses `--wait-for-capacity`; the capacity wait rides the
# request (batch.capacity_wait_s, KLT_SIM_CAPACITY_WAIT_S, default 1800). A refused
# or failed submit is reported and stops the run: there is NO local fallback. Re-run
# with the same KLT_SIM_WORK to resume (klt --resume skips units whose result verifies).
#
# The prepare / submit / record steps are sim/harness/mc_runner.sh's, shared with
# closed-loop-vref-trim-mc (issue #816); this script keeps its own configuration,
# probe gate and assemble call.
set -euo pipefail

# shellcheck disable=SC2034  # EXP is read by pex_runner.sh
EXP="closed-loop-vref-mc"
# shellcheck disable=SC2034  # STEM is read by mc_runner.sh (mc_record)
STEM="closed_loop_vref_mc"
source "$(dirname "${BASH_SOURCE[0]}")/../harness/pex_runner.sh"

VM_PY="${HARNESS_DIR}/vref_mc_klt.py"
TEMPLATE="${EXP_DIR}/testbench/tb_closed_loop_vref_mc.spice.tmpl"
SEED="${KLT_SIM_SEED:-20260909}"
PROBE="${KLT_SIM_PROBE:-3}"
# shellcheck disable=SC2034  # BATCH_OSDI_DIR is read by mc_runner.sh (mc_prepare)
BATCH_OSDI_DIR="${BATCH_PDK_ROOT}/${PDK}/libs.tech/ngspice/osdi"
# Selects SEED_CSV (and TM_PY, N, CAPACITY_WAIT_S, SUBMIT_KLT, MSENSE_W): DUT_SHA follows.
# shellcheck source=mc_runner.sh
source "${HARNESS_DIR}/mc_runner.sh"
DUT_SHA="core=$(dut_git_sha design/netlist/bandgap_core.spice) amp=$(dut_git_sha design/netlist/bandgap_amp.spice) startup=$(dut_git_sha design/netlist/bandgap_startup.spice) seeds=${SEED_CSV##*/}@$(dut_git_sha "${SEED_CSV#"${REPO_ROOT}/"}")"

vm_sanity() {
  local backend="${KLT_SIM_SANITY_BACKEND:-batch}"
  local anchor_csv="${EXP_DIR}/records/20260909-232418-c9b83ab-draws.csv"   # the committed pre-trim record
  rm -rf "${WORK}/artifacts-probe"
  mc_prepare "${VM_PY}" --probe "${PROBE}" --probe-backend "${backend}"
  ( cd "${WORK}" && "${SUBMIT_KLT}" sim request-probe.json --backend "${backend}" \
      --format json -o artifacts-probe > report-probe.json ) || true
  python3 "${VM_PY}" check-probe --artifacts "${WORK}/artifacts-probe" \
    --anchor-csv "${anchor_csv}" --probe "${PROBE}"
}

vm_batch() {
  klt_sim_require_provision || exit $?
  mc_prepare "${VM_PY}"
  mc_submit_stage mc
  python3 "${VM_PY}" assemble --work "${WORK}" --artifacts "${WORK}/artifacts-mc" \
    --template "${TEMPLATE}" --seed-csv "${SEED_CSV}" --msense-w "${MSENSE_W}" \
    --dut-sha "${DUT_SHA}" --pdk "${PDK}" --local-pdk-root "${PDK_ROOT}" \
    --local-osdi-dir "${OSDI_DIR}" --seed "${SEED}" --n "${N}" \
    --klt-version "${KLT_VERSION_DECL}" --job-log "${WORK}/klt-stderr.log" \
    --draws-out "${WORK}/draws.csv" --report-out "${WORK}/report-assembled.json"
  echo "run_klt_sim.sh: mint evidence with: KLT_SIM_WORK=${WORK} KLT_SIM_N=${N} run_klt_sim.sh --record"
}

case "${MODE}" in
--sanity) vm_sanity ;;
--batch) vm_batch ;;
--record) mc_record "${VM_PY}" ;;
esac
