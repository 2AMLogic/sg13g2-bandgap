#!/usr/bin/env bash
# sg13g2-bandgap -- closed-loop-offset (the deterministic input-referred-offset
# sensitivity bench, issue #88) on the `klt sim` harness (issue #972).
#
#   sim/closed-loop-offset/run_klt_sim.sh --sanity   # one typ/27C/3.30V/Vos=0 point vs the resized amplifier's anchor
#   sim/closed-loop-offset/run_klt_sim.sh --batch    # the 9-point grid, on the fleet
#   sim/closed-loop-offset/run_klt_sim.sh --record   # mint evidence from the enriched report (KLT_SIM_WORK=<batch dir>)
#
# The grid is three PAIRED PVT points (typ/27C/3.30V, wcs/-40C/2.97V,
# bcs/125C/3.63V), not a cross product: three requests, each sweeping the three
# Vos values natively through `corners.params.vos`. The supply and the
# temperature ride the request's own axes; the .nodeset seeds are baked into a
# per-point body (they differ per point). The runner image's single-models.lib
# carries one process per request (klayout-tools#2668). Mechanics:
# sim/harness/offset_klt.py. The legacy run_offset_check.sh loop and its
# tb_closed_loop_offset.spice.tmpl (whose inlined amplifier was the pre-resize
# w=10u l=1u one) were removed in #972; see git history.
#
# SANITY GATE. One local typ/27C/3.30V/Vos=0 point must land on the RESIZED
# amplifier's vref (1.048814 V -- the same value sim/closed-loop-psrr's wrapper
# re-stamped in #957); no grid is dispatched before it does. The superseded
# record 20261001-085731-e5507b2 read 1.047278 V on the pre-resize amplifier,
# which these cards through this same wrapper reproduce exactly. A host whose
# ngspice cannot load the SG13G2 OSDI models sets KLT_SIM_SANITY_BACKEND=batch:
# still ONE point, on the fleet, never a local grid.
#
# HOST SETUP, as in sim/trim-coverage/run_klt_sim.sh: a runner image whose klt
# differs from the host's needs KLT_SIM_SUBMIT_KLT (a wrapper running
# `uvx --from klayout-tools==X klt "$@"`). klt >= 0.8 wants the body's `.lib`
# paths under the SUBMITTING host's $PDK_ROOT (it rewrites them for the
# runner) -- BATCH_LIB_ROOT, set by pex_runner.sh, no override needed. The OSDI
# paths sit in the body's `.control` block, which klt does not rewrite, so they
# always name the runner image's baked root, KLT_SIM_BATCH_OSDI_ROOT (default
# /opt/pdk).
#
# Resumable: a per-request report that passed AND carries a matching submission
# identity (#332) is not re-submitted.
set -euo pipefail

# shellcheck disable=SC2034  # EXP/STEM are read by pex_runner.sh
EXP="closed-loop-offset"
STEM="closed_loop_offset"
source "$(dirname "${BASH_SOURCE[0]}")/../harness/pex_runner.sh"

OFFSET_PY="${HARNESS_DIR}/offset_klt.py"
BATCH_OSDI_ROOT="${KLT_SIM_BATCH_OSDI_ROOT:-/opt/pdk}"
# The startup record the .nodeset seeds come from, and the one the record
# spec's statement about which amplifier that record simulated was written
# for (its body carried the pre-resize XMN cards): a newer seed record needs
# that statement re-established, so --record refuses any other.
SEED_RECORD_ID="20261118-082945-3e600d97"
ANCHOR_VREF_V="1.048814"   # resized amplifier, typ/27C/3.30V/Vos=0 (issue #957)
ANCHOR_TOL_V="0.0005"
klt_sim_newest_seed_csv || exit $?

# XMSENSE's width from the live startup netlist, as every closed-loop bench does.
klt_sim_read_msense_width "design/netlist/bandgap_startup.spice"
IDENT_ARGS+=(--extra "${OFFSET_PY}" --extra "${SEED_CSV}" --declare "msense_w=${MSENSE_W}"
  --extra "${HARNESS_DIR}/enrich_pvt_report.py"
  --extra "${HARNESS_DIR}/submission_identity.py"
  --extra "${REPO_ROOT}/design/netlist/bandgap_core.spice"
  --extra "${REPO_ROOT}/design/netlist/bandgap_amp.spice"
  --extra "${REPO_ROOT}/design/netlist/bandgap_startup.spice")

offset_sanity() {
  local backend="${KLT_SIM_SANITY_BACKEND:-local}"
  local prep=(--mode sanity --sanity-backend "${backend}"
    --request-template "${EXP_DIR}/testbench/${STEM}.request.json.tmpl"
    --body-template "${EXP_DIR}/testbench/${STEM}.body.spice.tmpl"
    --work "${WORK}" --seed-csv "${SEED_CSV}" --msense-w "${MSENSE_W}")
  if [[ "${backend}" == batch ]]; then
    python3 "${OFFSET_PY}" prepare "${prep[@]}" \
      --pdk "${PDK}" --batch-pdk-root "${BATCH_LIB_ROOT}" \
      --batch-osdi-root "${BATCH_OSDI_ROOT}" --provision "${BATCH_PROVISION_SCRIPT}"
    ( cd "${WORK}" && "${KLT_SIM_SUBMIT_KLT:-${KLT_BIN}}" sim request.json --backend batch \
        --wait-for-capacity "${KLT_SIM_CAPACITY_WAIT_S:-600}" \
        --format json -o artifacts > report.json ) || true
  else
    python3 "${HARNESS_DIR}/klt_corner_bundle.py" -o "${WORK}/sg13g2_corners.lib"
    python3 "${OFFSET_PY}" prepare "${prep[@]}" \
      --osdi-dir "${OSDI_DIR}" --bundle "${WORK}/sg13g2_corners.lib"
    ( cd "${WORK}" && "${KLT_BIN}" sim request.json --backend local --format json \
        -o artifacts > report.json ) || true
  fi
  python3 "${HARNESS_DIR}/sanity_anchors.py" "${WORK}/report.json" \
    --anchor "vref_op_v=${ANCHOR_VREF_V}:${ANCHOR_TOL_V}" \
    --hint "off the resized amplifier's typ/27C/3.30V/Vos=0 value -- the bench is wrong"
}

offset_batch() {
  klt_sim_require_provision || exit $?
  echo "run_klt_sim.sh: sanity gate before dispatch"
  offset_sanity

  python3 "${OFFSET_PY}" prepare --mode batch \
    --request-template "${EXP_DIR}/testbench/${STEM}.request.json.tmpl" \
    --body-template "${EXP_DIR}/testbench/${STEM}.body.spice.tmpl" \
    --work "${WORK}" --seed-csv "${SEED_CSV}" --msense-w "${MSENSE_W}" \
    --pdk "${PDK}" --batch-pdk-root "${BATCH_LIB_ROOT}" --batch-osdi-root "${BATCH_OSDI_ROOT}" \
    --provision "${BATCH_PROVISION_SCRIPT}"

  local sid label vdd temp req rep art body fixed decks tags
  while IFS=$'\t' read -r sid label vdd temp req rep art body fixed decks tags; do
    si_shard "${req}" "${rep}" "${art}" "${label}/${vdd}V/${temp}C Vos {${tags}} (one fleet job)"
  done < "${WORK}/manifest.tsv"

  # Record-side fixup: repoint each report's decks at locally resolvable files.
  # The manifest's body column is the unbound fallback's destination: fixup
  # writes it from the regenerated body, only when --allow-unbound takes that
  # branch (#980); a bound shard never reads the regenerated one.
  while IFS=$'\t' read -r sid label vdd temp req rep art body fixed decks tags; do
    python3 "${HARNESS_DIR}/fixup_batch_report.py" "${WORK}/${rep}" \
      "${FIXUP_UNBOUND[@]}" --body "${WORK}/${body}" \
      --body-source "${WORK}/body-${sid}.spice" \
      --runner-pdk-root "${BATCH_PDK_ROOT}" --local-pdk-root "${PDK_ROOT}" \
      --runner-osdi-root "${BATCH_OSDI_ROOT}" \
      --decks-out "${WORK}/${decks}" -o "${WORK}/${fixed}"
  done < "${WORK}/manifest.tsv"

  python3 "${OFFSET_PY}" merge --manifest "${WORK}/manifest.tsv" --work "${WORK}" \
    --expect-grid "${WORK}/expected-grid.json" -o "${WORK}/report-merged.json"
  ( cd "${WORK}" && python3 "${OFFSET_PY}" enrich "${WORK}/report-merged.json" \
      -o "${WORK}/report-enriched.json" )
  echo "run_klt_sim.sh: enriched report at ${WORK}/report-enriched.json"
  echo "                 mint evidence with: KLT_SIM_WORK=${WORK} run_klt_sim.sh --record"
}

offset_record() {
  python3 "${OFFSET_PY}" spec "${EXP_DIR}/testbench/${STEM}.record-spec.json" \
    --work "${WORK}" --report "${WORK}/report-enriched.json" --seed-record-id "${SEED_RECORD_ID}" \
    -o "${WORK}/record-spec.json"
  ( cd "${WORK}" && python3 "${HARNESS_DIR}/klt_sim_evidence.py" \
      --report "${WORK}/report-enriched.json" \
      --spec "${WORK}/record-spec.json" \
      --experiment "${EXP_DIR}" )
  echo "run_klt_sim.sh: record minted under ${EXP_DIR}/records/"
}

case "${MODE}" in
--sanity) offset_sanity ;;
--batch) offset_batch ;;
--record) offset_record ;;
esac
