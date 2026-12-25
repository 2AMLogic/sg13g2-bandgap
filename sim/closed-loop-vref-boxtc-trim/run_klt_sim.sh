#!/usr/bin/env bash
# sg13g2-bandgap -- closed-loop-vref-boxtc-trim (post-trim box-method TC, the
# evidence behind the ratified TC row) on the `klt sim` harness (issue #973,
# split from #946; the bench is issue #229).
#
#   sim/closed-loop-vref-boxtc-trim/run_klt_sim.sh --sanity   # two typ/27C/3.30V/code-128 points (an .op and a transient) vs the anchor
#   sim/closed-loop-vref-boxtc-trim/run_klt_sim.sh --batch    # the 461-point grid, on the fleet
#   sim/closed-loop-vref-boxtc-trim/run_klt_sim.sh --record   # mint evidence + the two TC companions (KLT_SIM_WORK=<batch dir>)
#
# The grid is 59 requests: 45 `.op` requests for the +/-1-code band {127, 128,
# 129} (5 processes x 3 supplies x 3 seed-temperature variants) and 9 for the
# far codes {0, 64, 192, 255} ({typ, bcs, wcs} x 3.30 V x 3 seed-temperature
# variants), each sweeping its temperatures and codes natively through
# `corners.temperature_c` / `corners.params.trim_code`, plus the 5 transient
# validation points. The supply and the .nodeset seeds are baked into a
# per-variant body (the seeds differ per variant); the runner image's single
# models.lib carries one process per request (klayout-tools#2668). The whole
# campaign goes to ONE `klt sim --batch-set`. Mechanics:
# sim/harness/boxtc_trim_klt.py.
#
# SANITY GATE. Before any grid is dispatched, two typ/27C/3.30V/code-128
# points must land on the anchor: the `.op` grid's vref and the transient
# fixture's settled vref, AND the two must agree to the bench's own 0.1 mV
# tran<->op gate (README "Method"). No grid is dispatched before both do. They
# run locally by default (two units). A host whose ngspice cannot load the
# SG13G2 OSDI models (ngspice < 44 against v0.4 modules, issue #416), or whose
# load makes the transient crawl, sets KLT_SIM_SANITY_BACKEND=batch: still TWO
# points, on the fleet, never a local grid.
#
# HOST SETUP, as in sim/trim-coverage/run_klt_sim.sh: a runner image whose klt
# differs from the host's needs KLT_SIM_SUBMIT_KLT (a wrapper running `uvx
# --from klayout-tools==X klt "$@"`). klt >= 0.8 wants the body's `.lib` paths
# under the SUBMITTING host's $PDK_ROOT (it rewrites them for the runner) --
# BATCH_LIB_ROOT, set by pex_runner.sh, no override needed. The OSDI paths sit
# in the body's `.control` block, which klt does not rewrite, so they always
# name the runner image's baked root, KLT_SIM_BATCH_OSDI_ROOT (default
# /opt/pdk).
#
# Fleet budget: each request is one fleet job, and the fleet is vCPU-budgeted,
# so the set keeps KLT_SIM_BOXTCT_MAX_IN_FLIGHT (default 4) requests in flight
# and waits out a capacity refusal per member. Raise it and the overflow is
# refused with `batch_no_capacity` rather than finishing sooner.
#
# Resumable: a per-request report that passed AND carries a matching
# submission identity (#332) is not re-submitted.
set -euo pipefail

# shellcheck disable=SC2034  # EXP/STEM are read by pex_runner.sh
EXP="closed-loop-vref-boxtc-trim"
STEM="closed_loop_vref_boxtc_trim"
KLT_SIM_BOXTCT_MAX_IN_FLIGHT="${KLT_SIM_BOXTCT_MAX_IN_FLIGHT:-4}"
source "$(dirname "${BASH_SOURCE[0]}")/../harness/pex_runner.sh"

BT_PY="${HARNESS_DIR}/boxtc_trim_klt.py"
BATCH_OSDI_ROOT="${KLT_SIM_BATCH_OSDI_ROOT:-/opt/pdk}"
klt_sim_newest_seed_csv || exit $?
# Sanity anchor: vref at typ/27C/3.30V, code 128, MEASURED on the resized
# amplifier (XMN1-XMN4 w=40u l=4u, design/netlist/bandgap_amp.spice since
# issue #303) when this bench was converted (issue #973): the .op grid reads
# 1.048814 V. Through record 20261001-043806-729d889 it was 1.047278 V, the
# pre-resize amplifier. The tolerance is the bench's unchanged sanity band.
# If this gate fails, the bench (PDK, models, seeds, a template), not the
# DUT, is wrong unless design/netlist/bandgap_amp.spice itself just changed.
ANCHOR_VREF_V="1.048814"
ANCHOR_TOL_V="0.0005"
SANITY_OP="op-near-typ-3p30-s27"
SANITY_TRAN="tran-typ-3p30-s27"

# XMSENSE's width from the live startup netlist, as every closed-loop bench does.
klt_sim_read_msense_width "design/netlist/bandgap_startup.spice"
IDENT_ARGS+=(--extra "${BT_PY}" --extra "${HARNESS_DIR}/boxtc_companion.py"
  --extra "${HARNESS_DIR}/enrich_pvt_report.py"
  --extra "${EXP_DIR}/testbench/${STEM}.tran.body.spice.tmpl"
  --extra "${EXP_DIR}/testbench/${STEM}.tran.request.json.tmpl"
  --extra "${SEED_CSV}" --declare "msense_w=${MSENSE_W}"
  --extra "${REPO_ROOT}/design/netlist/bandgap_core.spice"
  --extra "${REPO_ROOT}/design/netlist/bandgap_trim.spice"
  --extra "${REPO_ROOT}/design/netlist/bandgap_amp.spice"
  --extra "${REPO_ROOT}/design/netlist/bandgap_startup.spice")

# bt_prepare [EXTRA boxtc_trim_klt.py prepare ARGS ...]
# Fills every request + body variant (and refuses a body template whose
# amplifier cards are not those of design/netlist/bandgap_amp.spice).
bt_prepare() {
  python3 "${BT_PY}" prepare "$@" \
    --request-template "${EXP_DIR}/testbench/${STEM}.request.json.tmpl" \
    --body-template "${EXP_DIR}/testbench/${STEM}.body.spice.tmpl" \
    --tran-request-template "${EXP_DIR}/testbench/${STEM}.tran.request.json.tmpl" \
    --tran-body-template "${EXP_DIR}/testbench/${STEM}.tran.body.spice.tmpl" \
    --amp-netlist "${REPO_ROOT}/design/netlist/bandgap_amp.spice" \
    --work "${WORK}" --seed-csv "${SEED_CSV}" --msense-w "${MSENSE_W}"
}

bt_sanity() {
  local backend="${KLT_SIM_SANITY_BACKEND:-local}"
  local name
  if [[ "${backend}" == batch ]]; then
    # The two anchor points on the fleet: batch-shaped requests (baked PDK
    # root), through the grid's own writer, so no local corner bundle exists.
    bt_prepare --mode sanity --sanity-backend batch \
      --pdk "${PDK}" --batch-pdk-root "${BATCH_LIB_ROOT}" \
      --batch-osdi-root "${BATCH_OSDI_ROOT}" --provision "${BATCH_PROVISION_SCRIPT}"
    for name in "${SANITY_OP}" "${SANITY_TRAN}"; do
      ( cd "${WORK}" && "${KLT_SIM_SUBMIT_KLT:-${KLT_BIN}}" sim "request-${name}.json" --backend batch \
          --wait-for-capacity "${KLT_SIM_CAPACITY_WAIT_S:-600}" \
          --format json -o "artifacts-${name}" > "report-${name}.json" ) || true
    done
  else
    python3 "${HARNESS_DIR}/klt_corner_bundle.py" -o "${WORK}/sg13g2_corners.lib"
    bt_prepare --mode sanity --sanity-backend local \
      --osdi-dir "${OSDI_DIR}" --bundle "${WORK}/sg13g2_corners.lib"
    for name in "${SANITY_OP}" "${SANITY_TRAN}"; do
      ( cd "${WORK}" && "${KLT_BIN}" sim "request-${name}.json" --backend local --format json \
          -o "artifacts-${name}" > "report-${name}.json" ) || true
    done
  fi
  python3 "${HARNESS_DIR}/sanity_anchors.py" "${WORK}/report-${SANITY_OP}.json" \
    --anchor "vref_v=${ANCHOR_VREF_V}:${ANCHOR_TOL_V}" --mode "${backend}" \
    --hint "off this bench's typ/27C/3.30V code-128 .op on the resized amplifier (issue #973) -- the bench is wrong"
  python3 "${HARNESS_DIR}/sanity_anchors.py" "${WORK}/report-${SANITY_TRAN}.json" \
    --anchor "vref_3ms_v=${ANCHOR_VREF_V}:${ANCHOR_TOL_V}" --mode "${backend}" \
    --hint "off the same .op anchor: the transient fixture must settle onto it (issue #973) -- the bench is wrong"
  python3 "${BT_PY}" sanity-check "${WORK}/report-${SANITY_OP}.json" "${WORK}/report-${SANITY_TRAN}.json"
}

bt_batch() {
  klt_sim_require_provision || exit $?
  echo "run_klt_sim.sh: sanity gate before dispatch"
  bt_sanity

  bt_prepare --mode batch \
    --pdk "${PDK}" --batch-pdk-root "${BATCH_LIB_ROOT}" --batch-osdi-root "${BATCH_OSDI_ROOT}" \
    --provision "${BATCH_PROVISION_SCRIPT}"

  local sid kind label vdd seed req rep art body fbody frep decks codes temps
  si_set_reset
  while IFS=$'\t' read -r sid kind label vdd seed req rep art body fbody frep decks codes temps; do
    si_set_add "${req}" "${rep}" "${kind} ${label}/${vdd}V, seed ${seed}C: codes {${codes//,/ }} x {${temps//,/ }} C"
  done < "${WORK}/manifest.tsv"
  si_set_dispatch "${KLT_SIM_BOXTCT_SET_OUTDIR:-batch-set}" "${KLT_SIM_BOXTCT_MAX_IN_FLIGHT}" || true

  # Record-side fixup: repoint each report's decks at locally resolvable files.
  while IFS=$'\t' read -r sid kind label vdd seed req rep art body fbody frep decks codes temps; do
    sed "s|\"${BATCH_PDK_ROOT}/|\"${PDK_ROOT}/|g" "${WORK}/${body}" > "${WORK}/${fbody}"
    python3 "${HARNESS_DIR}/fixup_batch_report.py" "${WORK}/${rep}" \
      "${FIXUP_UNBOUND[@]}" --body "${WORK}/${fbody}" \
      --runner-pdk-root "${BATCH_PDK_ROOT}" --local-pdk-root "${PDK_ROOT}" \
      --decks-out "${WORK}/${decks}" -o "${WORK}/${frep}"
  done < "${WORK}/manifest.tsv"

  python3 "${BT_PY}" merge --manifest "${WORK}/manifest.tsv" --work "${WORK}" \
    --expect-grid "${WORK}/expected-grid.json" -o "${WORK}/report-merged.json"
  ( cd "${WORK}" && python3 "${BT_PY}" enrich "${WORK}/report-merged.json" \
      -o "${WORK}/report-enriched.json" )
  echo "run_klt_sim.sh: enriched report at ${WORK}/report-enriched.json"
  echo "                 mint evidence with: KLT_SIM_WORK=${WORK} run_klt_sim.sh --record"
}

bt_record() {
  python3 "${BT_PY}" spec "${EXP_DIR}/testbench/${STEM}.record-spec.json" \
    --msense-w "${MSENSE_W}" --work "${WORK}" --repo-root "${REPO_ROOT}" \
    --amp-netlist "${REPO_ROOT}/design/netlist/bandgap_amp.spice" -o "${WORK}/record-spec.json"
  # --allow-graded-fail: the record is published with whatever verdicts the
  # unchanged gates grade (the legacy record shipped 33 FAIL points); only a
  # publication error stops the mint.
  ( cd "${WORK}" && python3 "${HARNESS_DIR}/klt_sim_evidence.py" \
      --report "${WORK}/report-enriched.json" \
      --spec "${WORK}/record-spec.json" \
      --experiment "${EXP_DIR}" --allow-graded-fail )
  local csv
  # ids sort by timestamp: the last primary CSV is the record just minted
  # (every companion kind is skipped by the shared lookup).
  klt_sim_newest_record_csv "${EXP_DIR}/records" csv || exit $?
  python3 "${BT_PY}" companions "${csv}"
}

case "${MODE}" in
--sanity) bt_sanity ;;
--batch) bt_batch ;;
--record) bt_record ;;
esac
