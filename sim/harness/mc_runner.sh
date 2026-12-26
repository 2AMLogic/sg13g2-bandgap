# shellcheck shell=bash
# The Monte Carlo `klt sim` runner body (issue #816): the setup and the
# prepare / submit / record steps sim/closed-loop-vref-mc and
# sim/closed-loop-vref-trim-mc had re-typed. Source it AFTER pex_runner.sh,
# with TEMPLATE, SEED and BATCH_OSDI_DIR set. Sourcing sets TM_PY (both
# campaigns reach trim_mc_klt.py's stage-requests read and fail-closed
# check-batch-set), N,
# CAPACITY_WAIT_S, SUBMIT_KLT and SEED_CSV (sim/closed-loop-startup's newest
# committed record) and reads XMSENSE's width -- so DUT_SHA, which names
# SEED_CSV, is built after the source. KLT_SIM_MC_MAX_IN_FLIGHT (default 4)
# is how many of a stage's requests mc_submit_stage keeps on the fleet at
# once. Then mc_prepare PY [extra prepare
# args...], mc_submit_stage STAGE and mc_record PY, PY being the campaign's
# harness module. The campaign-specific parts (sanity/probe gate, assemble
# call, per-draw digest) stay in each runner. Deliberately outside the
# submission-identity scaffold -- no identity list, no shared dispatch entry
# -- because these runners ride klt's own --resume (test_harness_runners.py).

# --- shared setup ---------------------------------------------------------------
TM_PY="${HARNESS_DIR}/trim_mc_klt.py"
N="${KLT_SIM_N:-300}"
CAPACITY_WAIT_S="${KLT_SIM_CAPACITY_WAIT_S:-1800}"
SUBMIT_KLT="${KLT_SIM_SUBMIT_KLT:-${KLT_BIN}}"

# --- startup seed record --------------------------------------------------------
# sim/closed-loop-startup's newest committed record, where the seeded decks'
# .nodeset values come from: the shared, companion-filtered lookup (#739).
klt_sim_newest_seed_csv || exit $?

# XMSENSE's width from the live startup netlist, cached in the work dir so
# --record re-reads the value the --batch run dispatched with.
klt_sim_read_msense_width "design/netlist/bandgap_startup.spice"

# mc_prepare PY [extra <py> prepare args...]
# The prepare flags both campaigns take, from the sourcing runner's
# variables; the campaign's own flags ride the extra args (vref's --probe,
# trim's --stage).
mc_prepare() {
  local py="$1"; shift
  python3 "${py}" prepare --work "${WORK}" --template "${TEMPLATE}" \
    --seed-csv "${SEED_CSV}" --msense-w "${MSENSE_W}" --dut-sha "${DUT_SHA}" --pdk "${PDK}" \
    --local-pdk-root "${PDK_ROOT}" --local-osdi-dir "${OSDI_DIR}" \
    --batch-pdk-root "${BATCH_PDK_ROOT}" --batch-osdi-dir "${BATCH_OSDI_DIR}" \
    --provision "${BATCH_PROVISION_SCRIPT}" --capacity-wait-s "${CAPACITY_WAIT_S}" \
    --seed "${SEED}" --n "${N}" "$@"
}

# mc_submit_stage STAGE: submit the requests manifest-STAGE.json lists, in the
# order a request-STAGE-*.json glob expands to, as one fleet set, then the
# fail-closed check-batch-set guard on its report. The manifest is the
# membership: a reused work dir keeps an earlier preparation's request files,
# which the glob matched too (#881).
mc_submit_stage() {
  local stage="$1" rc=0 names request
  local -a requests=()
  names="$(python3 "${TM_PY}" stage-requests "${WORK}/manifest-${stage}.json")" || return $?
  if [[ -n "${names}" ]]; then
    while IFS= read -r request; do
      requests+=("${request}")
    done < <(printf '%s\n' "${names}") || return $?
  fi
  echo "run_klt_sim.sh: ${stage} stage -- ${#requests[@]} requests on the fleet"
  if [[ ${#requests[@]} -eq 0 ]]; then
    echo "run_klt_sim.sh: ${stage} stage: the manifest lists no requests; nothing to submit"
    return 0
  fi
  ( cd "${WORK}" && "${SUBMIT_KLT}" sim --batch-set "${requests[@]}" \
      --max-in-flight "${KLT_SIM_MC_MAX_IN_FLIGHT:-4}" \
      --resume --format json -o "artifacts-${stage}" > "report-${stage}.json" \
      2> >(tee -a klt-stderr.log >&2) ) || rc=$?
  # Unit-level failures (timeouts, engine errors) are FAIL rows (klt exit 4); a
  # request the fleet refused or never ran is a submit failure: report it,
  # never run it locally.
  python3 "${TM_PY}" check-batch-set "${WORK}/report-${stage}.json" "${rc}"
}

# mc_record PY [extra <py> spec args...]: fill the record spec and publish the record plus its per-draw
# CSV companion exclusively through the shared adapter.
mc_record() {
  local py="$1" rid
  shift
  rid="$(date -u +%Y%m%d-%H%M%S)-$(git -C "${REPO_ROOT}" rev-parse --short HEAD)"
  python3 "${py}" spec "${EXP_DIR}/testbench/${STEM}.record-spec.json" \
    --msense-w "${MSENSE_W}" --n "${N}" -o "${WORK}/record-spec.json" "$@"
  # Mismatch points may be graded FAIL (the 3-sigma claim gate fails at the
  # mismatch points, as in the committed records): --allow-graded-fail exits 0
  # once the record and its draw companion are published, while any collision
  # or publication error exits nonzero without overwriting existing files.
  ( cd "${WORK}" && python3 "${HARNESS_DIR}/klt_sim_evidence.py" \
      --report "${WORK}/report-assembled.json" --spec "${WORK}/record-spec.json" \
      --draws-csv "${WORK}/draws.csv" --allow-graded-fail \
      --experiment "${EXP_DIR}" --record-id "${rid}" )
  echo "run_klt_sim.sh: per-draw data -> records/${rid}-draws.csv"
}
