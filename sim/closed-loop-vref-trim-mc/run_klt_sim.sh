#!/usr/bin/env bash
# sg13g2-bandgap -- closed-loop-vref-trim-mc (the trim-domain mismatch Monte
# Carlo behind DR-0011's trimmed +/-0.5% line, kept by DR-0014) on the `klt sim`
# decks transport (issue #423, Part of #412).
#
#   sim/closed-loop-vref-trim-mc/run_klt_sim.sh --sanity   # 2 local decks vs the committed record
#   sim/closed-loop-vref-trim-mc/run_klt_sim.sh --batch    # N draws x 4 points x 6 decks, on the fleet
#   sim/closed-loop-vref-trim-mc/run_klt_sim.sh --record   # mint evidence (KLT_SIM_WORK=<batch dir>)
#
# KLT_SIM_N (default 300, >= 300 per the issue's Test Plan) and KLT_SIM_SEED
# (default 20260930) size the campaign. Each draw's six decks are the template
# the removed run_trim_mc.sh rendered (testbench/*.spice.tmpl, unchanged), shipped
# byte-for-byte by klt's `decks` requests; sim/harness/trim_mc_klt.py owns the
# rest. Two stages, because stage 2 depends on stage 1:
#   1. FIT     per (point, draw): codes 0/1/255 at 27 C        -> klt sim --batch-set
#   2. code*   computed HERE from the fit logs (the script's formula)
#   3. VERIFY  per (point, draw): code* at -40/27/125 C        -> klt sim --batch-set
#   4. assemble the per-draw CSV, digest and negative-control gate; a failed or
#      timed-out deck is a verify-FAIL row, a unit that never came back refuses
#      the whole record (a partial draw set is never recorded).
# KLT_SIM_CAMPAIGN selects the campaign (default `trim`, the above):
#   attrib  -- the controlled mismatch decomposition of the UNTRIMMED 27 C vref (issue #303):
#              20 variants x N draws x 1 deck (a group's mismatch off via mm_ok=0), one stage;
#              `--record` writes attribution/<id>.{md,csv} + <id>-draws.csv. KLT_SIM_LABEL names the
#              core in the record (as-built | resized).
#   trim    -- the trim-domain campaign (fit, code*, verify, assemble).
#   reaim   -- trim with the DR-0014 code-offset rule applied to code* (issue #303):
#              KLT_SIM_REAIM_RULE=<rule.json from `trim_mc_klt.py rule`>, KLT_SIM_FIT_FROM=<the
#              plain campaign's work dir>, whose fit stage is reused (same dies, same fit decks).
# The old run_trim_mc.sh looped `ngspice -b`; it was removed after 1e3baf2f; see git history.
#
# SANITY GATE. Two draw-0/code-0/27 C decks run on the local backend (two units,
# not a grid): negctrl must land on the committed record's fit0 (the gate: no
# mismatch draw, so it is deterministic across hosts); nominal is printed against
# its committed value but is informational -- a `.options rndseed` mismatch draw
# comes from the host's RNG, and the committed record was produced on another
# platform. A host whose ngspice cannot load the SG13G2 OSDI models sets
# KLT_SIM_SANITY_BACKEND=batch: still two units, on the fleet, never a local grid.
#
# A deck-list request refuses `--wait-for-capacity`; the capacity wait rides the
# request (batch.capacity_wait_s, KLT_SIM_CAPACITY_WAIT_S, default 1800). A
# refused or failed submit is reported and stops the run: there is NO local
# fallback. Re-run with the same KLT_SIM_WORK to resume (klt --resume skips units
# whose result tree already verifies).
#
# The prepare / submit / record steps are sim/harness/mc_runner.sh's, shared
# with closed-loop-vref-mc (issue #816); this script keeps its own
# configuration, sanity gate, two-stage orchestration and assemble call.
set -euo pipefail

# shellcheck disable=SC2034  # EXP is read by pex_runner.sh
EXP="closed-loop-vref-trim-mc"
# shellcheck disable=SC2034  # STEM is read by mc_runner.sh (mc_record)
STEM="trim_mc"
source "$(dirname "${BASH_SOURCE[0]}")/../harness/pex_runner.sh"

TEMPLATE="${EXP_DIR}/testbench/tb_closed_loop_vref_trim_mc.spice.tmpl"
SEED="${KLT_SIM_SEED:-20260930}"
BATCH_OSDI_ROOT="${KLT_SIM_BATCH_OSDI_ROOT:-/opt/pdk}"
# shellcheck disable=SC2034  # BATCH_OSDI_DIR is read by mc_runner.sh (mc_prepare)
BATCH_OSDI_DIR="${BATCH_OSDI_ROOT}/${PDK}/libs.tech/ngspice/osdi"
# Selects SEED_CSV (and TM_PY, N, CAPACITY_WAIT_S, SUBMIT_KLT, MSENSE_W): DUT_SHA follows.
# shellcheck source=mc_runner.sh
source "${HARNESS_DIR}/mc_runner.sh"
ANCHOR_CSV="${EXP_DIR}/records/20260930-232155-affdefe-draws.csv"   # the committed #229 record
ANCHOR_SEED=20260930
DUT_SHA="core=$(dut_git_sha design/netlist/bandgap_core.spice) trim=$(dut_git_sha design/netlist/bandgap_trim.spice) amp=$(dut_git_sha design/netlist/bandgap_amp.spice) startup=$(dut_git_sha design/netlist/bandgap_startup.spice) seeds=${SEED_CSV##*/}@$(dut_git_sha "${SEED_CSV#"${REPO_ROOT}/"}")"

tm_sanity() {
  local backend="${KLT_SIM_SANITY_BACKEND:-local}"
  rm -rf "${WORK}/artifacts-sanity"
  mc_prepare "${TM_PY}" --stage sanity --sanity-backend "${backend}" --seed "${ANCHOR_SEED}"
  ( cd "${WORK}" && "${SUBMIT_KLT}" sim request-sanity.json --backend "${backend}" \
      --format json -o artifacts-sanity > report-sanity.json ) || true
  python3 "${TM_PY}" check-sanity --artifacts "${WORK}/artifacts-sanity" \
    --anchor-csv "${ANCHOR_CSV}" --seed "${ANCHOR_SEED}"
}

tm_attrib() {
  echo "run_klt_sim.sh: sanity gate before dispatch"
  tm_sanity
  mc_prepare "${TM_PY}" --stage attrib ${KLT_SIM_VARIANTS:+--variants "${KLT_SIM_VARIANTS}"}
  mc_submit_stage attrib
  python3 "${TM_PY}" assemble-attrib --work "${WORK}" --artifacts "${WORK}/artifacts-attrib" \
    --seed "${SEED}" --n "${N}" --job-log "${WORK}/klt-stderr.log" \
    --draws-out "${WORK}/attrib-draws.csv" --report-out "${WORK}/attrib-report.json"
  echo "                 mint evidence with: KLT_SIM_CAMPAIGN=attrib KLT_SIM_WORK=${WORK} run_klt_sim.sh --record"
}

tm_attrib_mint() {
  local rid
  rid="$(date -u +%Y%m%d-%H%M%S)-$(git -C "${REPO_ROOT}" rev-parse --short HEAD)-attrib"
  mkdir -p "${EXP_DIR}/attribution"
  python3 "${TM_PY}" record-attrib --report "${WORK}/attrib-report.json" --template "${TEMPLATE}" \
    --records-dir "${EXP_DIR}/attribution" --record-id "${rid}" --label "${KLT_SIM_LABEL:-as-built}" \
    --template-rel "sim/closed-loop-vref-trim-mc/testbench/$(basename "${TEMPLATE}")" \
    --dut-sha "${DUT_SHA}" --seed "${SEED}" --timestamp "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  cp "${WORK}/attrib-draws.csv" "${EXP_DIR}/attribution/${rid}-draws.csv"
  echo "run_klt_sim.sh: per-draw data -> attribution/${rid}-draws.csv"
}

# tm_reaim: the trim campaign with DR-0014's code-offset rule applied to code*. The fit stage
# is REUSED from the plain campaign (KLT_SIM_FIT_FROM: same dies, same fit decks, same fit
# artifacts), so the only difference between the two records is the verify code.
tm_reaim() {
  : "${KLT_SIM_FIT_FROM:?KLT_SIM_FIT_FROM=<plain campaign work dir> is required}"
  : "${KLT_SIM_REAIM_RULE:?KLT_SIM_REAIM_RULE=<rule.json> is required}"
  [[ -d "${KLT_SIM_FIT_FROM}/artifacts-fit" ]] || { echo "run_klt_sim.sh: no fit stage in ${KLT_SIM_FIT_FROM}" >&2; exit 3; }
  echo "run_klt_sim.sh: sanity gate before dispatch"
  tm_sanity
  [[ -e "${WORK}/artifacts-fit" ]] || ln -s "${KLT_SIM_FIT_FROM}/artifacts-fit" "${WORK}/artifacts-fit"
  cp "${KLT_SIM_FIT_FROM}/manifest-fit.json" "${WORK}/manifest-fit.json"
  cp "${KLT_SIM_REAIM_RULE}" "${WORK}/rule.json"
  python3 "${TM_PY}" codes --work "${WORK}" --artifacts "${WORK}/artifacts-fit" --n "${N}" --rule "${WORK}/rule.json"
  mc_prepare "${TM_PY}" --stage verify --codes "${WORK}/codes.json"
  mc_submit_stage verify
  python3 "${TM_PY}" assemble --work "${WORK}" --artifacts "${WORK}/artifacts-verify" \
    --fit-artifacts "${WORK}/artifacts-fit" --template "${TEMPLATE}" --seed-csv "${SEED_CSV}" \
    --msense-w "${MSENSE_W}" --dut-sha "${DUT_SHA}" --pdk "${PDK}" \
    --local-pdk-root "${PDK_ROOT}" --local-osdi-dir "${OSDI_DIR}" \
    --seed "${SEED}" --n "${N}" --klt-version "${KLT_VERSION_DECL}" --job-log "${WORK}/klt-stderr.log" \
    --draws-out "${WORK}/draws.csv" --report-out "${WORK}/report-assembled.json"
  echo "run_klt_sim.sh: assembled report at ${WORK}/report-assembled.json"
  echo "                 mint evidence with: KLT_SIM_WORK=${WORK} KLT_SIM_N=${N} run_klt_sim.sh --record"
}

tm_batch() {
  klt_sim_require_provision || exit $?
  case "${KLT_SIM_CAMPAIGN:-trim}" in
  reaim) tm_reaim; return ;;
  attrib) tm_attrib; return ;;
  esac
  echo "run_klt_sim.sh: sanity gate before dispatch"
  tm_sanity

  mc_prepare "${TM_PY}" --stage fit
  mc_submit_stage fit
  python3 "${TM_PY}" codes --work "${WORK}" --artifacts "${WORK}/artifacts-fit" --n "${N}"
  mc_prepare "${TM_PY}" --stage verify --codes "${WORK}/codes.json"
  mc_submit_stage verify

  python3 "${TM_PY}" assemble --work "${WORK}" --artifacts "${WORK}/artifacts-verify" \
    --fit-artifacts "${WORK}/artifacts-fit" --template "${TEMPLATE}" --seed-csv "${SEED_CSV}" \
    --msense-w "${MSENSE_W}" --dut-sha "${DUT_SHA}" --pdk "${PDK}" \
    --local-pdk-root "${PDK_ROOT}" --local-osdi-dir "${OSDI_DIR}" \
    --seed "${SEED}" --n "${N}" --klt-version "${KLT_VERSION_DECL}" --job-log "${WORK}/klt-stderr.log" \
    --draws-out "${WORK}/draws.csv" --report-out "${WORK}/report-assembled.json"
  echo "run_klt_sim.sh: assembled report at ${WORK}/report-assembled.json"
  echo "                 mint evidence with: KLT_SIM_WORK=${WORK} KLT_SIM_N=${N} run_klt_sim.sh --record"
}

case "${MODE}" in
--sanity) tm_sanity ;;
--batch) tm_batch ;;
--record)
  if [[ "${KLT_SIM_CAMPAIGN:-trim}" == attrib ]]; then
    tm_attrib_mint   # its own record shape: a per-group decomposition, not a corner digest
  else
    mc_record "${TM_PY}" ${KLT_SIM_REAIM_RULE:+--rule "${KLT_SIM_REAIM_RULE}"}
  fi
  ;;
esac
