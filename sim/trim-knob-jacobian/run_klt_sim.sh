#!/usr/bin/env bash
# sg13g2-bandgap -- trim-knob-jacobian (the second-trim-knob Jacobian bench
# of issue #267: each candidate second trim knob's measured (level, drift)
# column on the real trim-bearing closed loop) on the `klt sim` harness
# (issue #975, split from #946).
#
#   sim/trim-knob-jacobian/run_klt_sim.sh --sanity   # one typ/27C/3.30V base-knob point vs the committed vref anchor
#   sim/trim-knob-jacobian/run_klt_sim.sh --batch    # the 405-point grid as 10 requests, on the fleet
#   sim/trim-knob-jacobian/run_klt_sim.sh --record   # mint evidence from the enriched report (KLT_SIM_WORK=<batch dir>)
#
# The grid is one body per process x two knob families = 10 requests, each
# sweeping the 3 x 3 temperature/supply grid natively (corners.temperature_c;
# corners.supply_v over the fixture's plain DC source). The `main` family sweeps the seven
# numeric knob points (base, a_lo, a_hi, c_1, c_2, d_1, d_2) as
# `corners.params` rows of ONE request (the knob settings are top-level
# `.param`s in the body); the `b` family -- a real rppd element added in
# SERIES with R2, which no parameter of the as-built circuit can express --
# is a second body whose two rows alter that element's length. The .nodeset
# seed is baked into each body (the process's 27 C / 3.30 V row of the
# startup record: a convergence aid, see README.md "Grid"); the runner
# image's single-models.lib carries one process per request (klayout-tools#2668).
# Mechanics: sim/harness/trim_knob_jacobian_klt.py.
# The old run_knob_jacobian.sh looped `ngspice -b` and carried the
# pre-resize amplifier; it was removed in #975 -- see git history.
#
# SANITY GATE. One typ/27C/3.30V point at the base knob (code 128, no R2
# element, gctat = ggain = 0: the as-built core) must land on the committed
# vref of the SAME circuit on the resized amplifier -- closed-loop-vref-pvt's
# typ/27C/3.30V vref_3ms, 1.04881 V since issue #957 re-stamped it on
# XMN1-XMN4 w=40u l=4u (it was 1.04728 V on the pre-resize w=10u l=1u cards,
# which is what this experiment's superseded record 20261002-131827-d770c09a
# simulated). No grid is dispatched before it does. It runs locally by
# default (a single unit); a host whose ngspice cannot load the SG13G2 OSDI
# models sets KLT_SIM_SANITY_BACKEND=batch: still ONE point, on the fleet.
#
# HOST SETUP, as in sim/trim-coverage/run_klt_sim.sh: a runner image whose
# klt differs from the host's needs KLT_SIM_SUBMIT_KLT (a wrapper running
# `uvx --from klayout-tools==X klt "$@"`). The OSDI paths sit in the body's
# `.control` block, which klt does not rewrite, so they always name the
# runner image's baked root, KLT_SIM_BATCH_OSDI_ROOT (default /opt/pdk).
#
# The 10 requests go to the fleet as ONE `klt sim --batch-set` with at most
# KJ_MAX_IN_FLIGHT (default 3) in flight (sim/harness/submission_identity.sh's
# si_set_* trio, issue #402): each member waits out a capacity refusal
# (--wait-for-capacity, KLT_SIM_CAPACITY_WAIT_S) and the set re-submits a
# refused member up to KLT_SIM_CAPACITY_RETRIES times. Three, no more: a
# pending launch reserves up to 32 vCPU against the fleet's shared budget
# while a request's units take seconds, so too many in flight reserve more
# than the budget holds and the members refuse each other's launches.
#
# Resumable: a per-request report that passed AND carries a matching
# submission identity (#332) is not re-submitted.
set -euo pipefail

# shellcheck disable=SC2034  # EXP/STEM are read by pex_runner.sh
EXP="trim-knob-jacobian"
STEM="trim_knob_jacobian"
source "$(dirname "${BASH_SOURCE[0]}")/../harness/pex_runner.sh"

KJ_PY="${HARNESS_DIR}/trim_knob_jacobian_klt.py"
BATCH_OSDI_ROOT="${KLT_SIM_BATCH_OSDI_ROOT:-/opt/pdk}"
klt_sim_newest_seed_csv || exit $?
ANCHOR_VREF_V="1.04881"   # closed-loop-vref-pvt 20261224-200936-2cdf67d1 typ/27C/3.30V vref_3ms (resized amplifier)
ANCHOR_TOL_V="0.0005"
KJ_MAX_IN_FLIGHT="${KJ_MAX_IN_FLIGHT:-3}"

# XMSENSE's width from the live startup netlist, read without the WORK cache the
# other benches keep: this line runs before the campaign lock, so a refused
# invocation must write nothing. `record` reads the width itself.
# shellcheck source=../lib/msense_width.sh
source "${SIM_DIR}/lib/msense_width.sh"
read_msense_width "design/netlist/bandgap_startup.spice"
IDENT_ARGS+=(--extra "${KJ_PY}" --extra "${SEED_CSV}" --declare "msense_w=${MSENSE_W}"
  --extra "${HARNESS_DIR}/enrich_pvt_report.py"
  --extra "${HARNESS_DIR}/klt_sim_evidence.py" --extra "${HARNESS_DIR}/evidence_store.py"
  --extra "${HARNESS_DIR}/extraction_binding.py" --extra "${HARNESS_DIR}/submission_identity.py"
  --extra "${REPO_ROOT}/design/netlist/bandgap_core.spice"
  --extra "${REPO_ROOT}/design/netlist/bandgap_trim.spice"
  --extra "${REPO_ROOT}/design/netlist/bandgap_amp.spice"
  --extra "${REPO_ROOT}/design/netlist/bandgap_startup.spice")

kj_sanity() {
  local backend="${KLT_SIM_SANITY_BACKEND:-local}"
  local prep=(--mode sanity --sanity-backend "${backend}"
    --request-template "${EXP_DIR}/testbench/${STEM}.request.json.tmpl"
    --body-template "${EXP_DIR}/testbench/${STEM}.body.spice.tmpl"
    --work "${WORK}" --seed-csv "${SEED_CSV}" --msense-w "${MSENSE_W}")
  if [[ "${backend}" == batch ]]; then
    # One point on the fleet needs the batch-shaped request (baked PDK root):
    # trim_knob_jacobian_klt.py writes it with the --mode batch writer, so no
    # local corner bundle is rendered.
    python3 "${KJ_PY}" prepare "${prep[@]}" \
      --pdk "${PDK}" --batch-pdk-root "${BATCH_LIB_ROOT}" \
      --batch-osdi-root "${BATCH_OSDI_ROOT}" --provision "${BATCH_PROVISION_SCRIPT}"
    ( cd "${WORK}" && "${KLT_SIM_SUBMIT_KLT:-${KLT_BIN}}" sim request.json --backend batch \
        --wait-for-capacity "${KLT_SIM_CAPACITY_WAIT_S:-600}" \
        --format json -o artifacts > report.json ) || true
  else
    python3 "${HARNESS_DIR}/klt_corner_bundle.py" -o "${WORK}/sg13g2_corners.lib"
    python3 "${KJ_PY}" prepare "${prep[@]}" \
      --osdi-dir "${OSDI_DIR}" --bundle "${WORK}/sg13g2_corners.lib"
    ( cd "${WORK}" && "${KLT_BIN}" sim request.json --backend local --format json \
        -o artifacts > report.json ) || true
  fi
  python3 "${HARNESS_DIR}/sanity_anchors.py" "${WORK}/report.json" \
    --anchor "vref_v=${ANCHOR_VREF_V}:${ANCHOR_TOL_V}" \
    --hint "off the closed-loop-vref-pvt typ/27C/3.30V anchor on the resized amplifier -- the bench is wrong (or design/netlist/bandgap_amp.spice moved again)"
}

# One writer or reader of a work dir's campaign at a time: a dispatch replaces
# artifacts in place, so `--record` must not read them while it runs. The lock
# lives on fd 9 until this shell (and any client it spawned) exits.
kj_lock_campaign() {
  exec 9>"${WORK}/campaign.lock"
  python3 -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)' 2>/dev/null || {
    echo "run_klt_sim.sh: ${WORK} is in use by another --batch or --record" >&2
    exit 4
  }
}

kj_batch() {
  kj_lock_campaign
  klt_sim_require_provision || exit $?
  echo "run_klt_sim.sh: sanity gate before dispatch"
  kj_sanity

  # Invalidate the completed report BEFORE anything it refers to is overwritten:
  # a retry that stops partway leaves nothing for `--record` to publish.
  rm -f "${WORK}/report-merged.json" "${WORK}/report-enriched.json"

  python3 "${KJ_PY}" prepare --mode batch \
    --request-template "${EXP_DIR}/testbench/${STEM}.request.json.tmpl" \
    --body-template "${EXP_DIR}/testbench/${STEM}.body.spice.tmpl" \
    --work "${WORK}" --seed-csv "${SEED_CSV}" --msense-w "${MSENSE_W}" \
    --pdk "${PDK}" --batch-pdk-root "${BATCH_LIB_ROOT}" --batch-osdi-root "${BATCH_OSDI_ROOT}" \
    --provision "${BATCH_PROVISION_SCRIPT}"

  # shellcheck disable=SC2034  # rep/art are named in the manifest row the fixup loop reads
  local label family req rep fixed decks knobs
  si_set_reset
  while IFS=$'\t' read -r _sid label family req rep _art _body _fixed _decks knobs; do
    si_set_add "${req}" "${rep}" "${label} ${family} knobs ${knobs} (3 temps x 3 supplies)"
  done < "${WORK}/manifest.tsv"
  si_set_dispatch "${KJ_SET_OUTDIR:-batch-set}" "${KJ_MAX_IN_FLIGHT}" || true

  # Record-side fixup: repoint each report's decks at locally resolvable files.
  # Deliberately no FIXUP_UNBOUND / --body: every shard behind this bench's
  # evidence must have a verified submitted body, so a report with no committed
  # submission identity stops here (and again in `merge`).
  while IFS=$'\t' read -r _sid _label _family _req rep _art _body fixed decks _knobs; do
    python3 "${HARNESS_DIR}/fixup_batch_report.py" "${WORK}/${rep}" \
      --runner-pdk-root "${BATCH_PDK_ROOT}" --local-pdk-root "${PDK_ROOT}" \
      --runner-osdi-root "${BATCH_OSDI_ROOT}" \
      --decks-out "${WORK}/${decks}" -o "${WORK}/${fixed}"
  done < "${WORK}/manifest.tsv"

  python3 "${KJ_PY}" merge --manifest "${WORK}/manifest.tsv" --work "${WORK}" \
    --expect-grid "${WORK}/expected-grid.json" -o "${WORK}/report-merged.json"
  ( cd "${WORK}" && python3 "${KJ_PY}" enrich "${WORK}/report-merged.json" \
      -o "${WORK}/report-enriched.json" )
  echo "run_klt_sim.sh: enriched report at ${WORK}/report-enriched.json"
  echo "                 mint evidence with: KLT_SIM_WORK=${WORK} run_klt_sim.sh --record"
}

kj_record() {
  kj_lock_campaign
  # Every simulated deck is read back against the design netlists first (the
  # D2 freshness check a stored record escapes), so a campaign of a superseded
  # DUT publishes nothing. The record and its -jacobian.csv companion -- derived
  # from the rows the record CSV itself holds -- then publish under ONE id.
  # A FAIL (a point, a group, a gate) is published and reported, never withheld.
  rm -f "${WORK}/record-id.txt"
  ( cd "${WORK}" && python3 "${KJ_PY}" record "${WORK}/report-enriched.json" \
      --spec "${EXP_DIR}/testbench/${STEM}.record-spec.json" \
      --experiment "${EXP_DIR}" \
      --repo-root "${REPO_ROOT}" --record-id-out "${WORK}/record-id.txt" )
  # Then the STORED snapshots -- in the artifact store, where the format
  # checker cannot read them -- are restored hash-verified and checked again
  # with the checker's own parser and signature.
  local rid
  rid="$(<"${WORK}/record-id.txt")"
  python3 "${KJ_PY}" verify-stored "${EXP}" "${rid}" \
      --manifest "${REPO_ROOT}/manifests/artifacts/${EXP}-${rid}.manifest.json" \
      --repo-root "${REPO_ROOT}"
}

case "${MODE}" in
--sanity) kj_sanity ;;
--batch) kj_batch ;;
--record) kj_record ;;
esac
