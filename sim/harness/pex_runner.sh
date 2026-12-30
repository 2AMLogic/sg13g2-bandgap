# shellcheck shell=bash
# Shared driver for the PEX `klt sim` runners (issue #366): closed-loop-
# vref-pvt-pex, closed-loop-vref-pvt-pex-boxtc, closed-loop-psrr-pex,
# closed-loop-zout-pex and core-open-loop-bias-pex. Each experiment's
# run_klt_sim.sh keeps only its config and the steps that are genuinely its
# own (sanity anchors, enrichment, record companions) and sources this file.
#
# Source it, from the experiment's run_klt_sim.sh, AFTER setting
#   EXP    experiment directory name        STEM   testbench file stem
#   VDDS   (optional) per-supply body variants; leave unset when the bench
#          sweeps the supply natively (see pex_merge_shards.py). Any spelling of
#          a value names the same shards (3.3, 3.30): gen_pex_batch_requests.py
#          writes the shard plan (manifest.tsv), and dispatch, fixup, and merge
#          consume those rows directly (#924)
#   BODY_TEMPLATE  (optional) the body template -- defaults to the
#          experiment's own ${EXP_DIR}/testbench/${STEM}.body.spice.tmpl.
#          Set BEFORE sourcing to make the submission identity below hash
#          the override too (the shared-wrapper case, issue #472); the
#          schematic benches call pex_schematic_dut_setup (below) after
#          sourcing instead, which renders their WORK copy with the live
#          XMSENSE width, and the identity stays on their own committed
#          template
#   PEX_BATCH_MAX_IN_FLIGHT  (optional) submit --batch's per-variant requests
#          concurrently, as one `klt sim --batch-set` with this many in
#          flight, instead of one blocking `klt sim` per request (#402);
#          PEX_BATCH_SET_OUTDIR (default `batch-set`) names its output dir
# Sourcing validates the CLI mode (positional args pass through), resolves
# klt / the PDK / the OSDI models, and sets: MODE SCRIPT_DIR SIM_DIR REPO_ROOT
# HARNESS_DIR EXP_DIR KLT_BIN PDK_ROOT OSDI_DIR BATCH_PDK_ROOT BATCH_LIB_ROOT
# BATCH_PROVISION_SCRIPT IDENT_ARGS FIXUP_UNBOUND WORK CORNER_LABELS.
# Then the runner defines its anchors and a `case "${MODE}"` using the
# pex_* helpers below. No simulation is launched from here directly.

# The `klt sim` runner preamble below the mode check is shared with
# cmos5l_runner.sh (sim/harness/klt_sim_preamble.sh, issue #481): each block
# is a sourced function that returns non-zero, and this base -- which runs at
# source time, top level -- turns a failure into its `exit` here. Only what
# is genuinely PEX-runner-specific stays in this file: CORNER_LABELS,
# BATCH_LIB_ROOT, and the PEX --extra/--declare list appended to the shared
# IDENT_ARGS.
# shellcheck source=klt_sim_preamble.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/klt_sim_preamble.sh"

MODE="${1:-}"
klt_sim_mode "${MODE}" || exit $?

klt_sim_dirs "${BASH_SOURCE[1]}"

klt_sim_require_klt || exit $?

klt_sim_resolve_pdk || exit $?

klt_sim_require_osdi SG13G2_OSDI_DIR " -- run sim/tools/build-osdi.sh." || exit $?

# BATCH_LIB_ROOT is the root of the body's selection-form `.lib` cards. klt
# 0.8.x refuses an absolute runner path there ("not under $PDK_ROOT") and
# accepts one under the SUBMITTING host's $PDK_ROOT, which it rewrites for the
# runner -- so it is the local PDK root, never the runner's, and not overridable.
BATCH_LIB_ROOT="${PDK_ROOT}"
klt_sim_batch_defaults

# One body template for all three uses below -- the identity declaration's
# --extra, the sanity instantiation and the batch request generator.
# Default: the experiment's own per-stem committed template; an experiment
# whose DUT wrapper is byte-identical to a sibling's points the override at
# that shared template instead (issue #472).
BODY_TEMPLATE="${BODY_TEMPLATE:-${EXP_DIR}/testbench/${STEM}.body.spice.tmpl}"

# The schematic benches' record spec (#670): harness state, set unconditionally
# at source time and reset by pex_schematic_dut_setup -- a caller's exported
# RECORD_SPEC or _SCHEMATIC_RECORD_SPEC never reaches schematic_record_mint.
_SCHEMATIC_RECORD_SPEC="${EXP_DIR}/testbench/${STEM}.record-spec.json"

klt_sim_resume_scaffold
IDENT_ARGS+=(
  --declare "batch_lib_root=submitter-pdk-root"
  --extra "${EXP_DIR}/testbench/${STEM}.request.json.tmpl"
  --extra "${BODY_TEMPLATE}"
  --extra "${BATCH_PROVISION_SCRIPT}"
  --extra "${HARNESS_DIR}/klt_corner_bundle.py"
  --extra "${HARNESS_DIR}/seed_deck.py"
  --extra "${SIM_DIR}/tools/gen_pex_netlist_body.py")

klt_sim_work_dir "${MODE}" || exit $?

# The runner's process axis: the generator enumerates its shards in this
# order (klt_corner_bundle.CORNER_SECTIONS) and the merge checks the request
# template's own process axis against it.
CORNER_LABELS=(typ bcs wcs sf fs)

# pex_instantiate_body OSDI_DIR PEX_BODY_REF [KEY=VALUE ...]
# The body template with @@OSDI_DIR@@, @@PEX_BODY@@ and each @@KEY@@ (split at
# the first =) filled, through the shared renderer the batch bodies use
# (sim/harness/seed_deck.py fill_deck, issue #944): literal replacement, and
# an unfilled @@TOKEN@@ refuses the body before any engine sees it.
pex_instantiate_body() {
  python3 - "${HARNESS_DIR}" "${BODY_TEMPLATE}" "$@" <<'PY' || return $?
import pathlib, sys
harness, tmpl, osdi, body_ref, *kv = sys.argv[1:]
sys.path.insert(0, harness)
from seed_deck import fill_deck

mapping = {"@@OSDI_DIR@@": osdi, "@@PEX_BODY@@": body_ref}
for pair in kv:
    key, _, value = pair.partition("=")
    mapping[f"@@{key}@@"] = value
sys.stdout.write(fill_deck(pathlib.Path(tmpl).read_text(), mapping, "body"))
PY
}

# pex_sanity_local [CORNERS_JSON]  (needs body.spice in WORK)
# One local typ/27C corner: request.json -> report.json, both in WORK.
# CORNERS_JSON is merged over the request's `corners` (e.g. a fixed supply rail).
pex_sanity_local() {
  local extra="${1:-}"
  [[ -n "${extra}" ]] || extra='{}'
  python3 "${HARNESS_DIR}/klt_corner_bundle.py" -o "${WORK}/sg13g2_corners.lib"
  python3 - "${HARNESS_DIR}" "${EXP_DIR}/testbench/${STEM}.request.json.tmpl" "${WORK}/body.spice" \
    "${WORK}/sg13g2_corners.lib" "${WORK}/request.json" "${extra}" <<'PY' || return $?
import json, pathlib, sys
harness, tmpl, body, bundle, out, extra = sys.argv[1:]
sys.path.insert(0, harness)
from seed_deck import fill_deck

req = json.loads(fill_deck(pathlib.Path(tmpl).read_text(), {
    "@@BODY@@": body, "@@CORNER_BUNDLE@@": bundle}, "request"))
req["corners"]["process"] = ["typ"]
extra_corners = json.loads(extra)
# Check the caller's values before the fixed sanity temperature replaces one.
fill_deck(json.dumps(extra_corners), {}, "request")
req["corners"].update(extra_corners)
req["corners"]["temperature_c"] = [27]
pathlib.Path(out).write_text(fill_deck(json.dumps(req, indent=2), {}, "request") + "\n")
PY
  ( cd "${WORK}" && "${KLT_BIN}" sim request.json --backend local --format json \
      -o artifacts > report.json )
}

# pex_batch_dispatch [EXTRA gen_pex_batch_requests.py ARGS ...]
# The --batch body: provision check, the local sanity gate, per-variant
# requests (one per process x VDDS entry, or per process when VDDS is unset),
# fleet submission (resumable, #332), and the record-side report fixup that
# repoints decks at locally resolvable files (the runner's staged include and
# the image's baked PDK paths do not exist here, and the adapter would ship
# device-less snapshots), then the merge into WORK/report-merged.json. The
# merge states its grid independently of the shard plan (#327): the request
# template's processes and temperatures, VDDS (or, unset, the template's
# native supply rail), while the plan supplies only stems, supply hints and
# order (#981).
pex_batch_dispatch() {
  local label vdd stem extra desc
  local manifest="${WORK}/manifest.tsv"
  klt_sim_require_provision || exit $?
  # The gate: no grid before the local sanity anchor passes.
  echo "run_klt_sim.sh: sanity gate before dispatch"
  "${SCRIPT_DIR}/run_klt_sim.sh" --sanity

  local generator="${HARNESS_DIR}/gen_pex_batch_requests.py"
  local -a IDENT_ARGS=("${IDENT_ARGS[@]}" --extra "${generator}")
  local gen=(python3 "${generator}"
    --request-template "${EXP_DIR}/testbench/${STEM}.request.json.tmpl"
    --body-template "${BODY_TEMPLATE}"
    --lib-root "${BATCH_LIB_ROOT}" --provision-script "${BATCH_PROVISION_SCRIPT}"
    --pdk "${PDK}" --work "${WORK}"
    --osdi "${BATCH_PDK_ROOT}/${PDK}/libs.tech/ngspice/osdi")
  [[ -n "${VDDS[*]-}" ]] && gen+=(--supplies "${VDDS[@]}")
  rm -f "${manifest}"
  "${gen[@]}" "$@"
  if [[ ! -s "${manifest}" ]]; then
    echo "run_klt_sim.sh: generator wrote no shard plan at ${manifest}" >&2
    return 1
  fi

  # Each request's body includes the generated PEX body by its bare staged
  # name; klt stages the include closure from the body's own directory.
  #
  # PEX_BATCH_MAX_IN_FLIGHT set (the experiment opts in): the whole campaign
  # goes to one `klt sim --batch-set` with that many requests in flight at
  # once, so the shards run concurrently on the fleet rather than one fleet
  # round-trip after another (issue #402). Unset: the historical one-request-
  # at-a-time path, unchanged.
  if [[ -n "${PEX_BATCH_MAX_IN_FLIGHT:-}" ]]; then
    si_set_reset
  fi
  while IFS=$'\t' read -r label vdd stem extra <&3 || [[ -n "${label}${vdd}${stem}${extra}" ]]; do
    if [[ -z "${label}" || -z "${vdd}" || -z "${stem}" || -n "${extra}" ]]; then
      echo "run_klt_sim.sh: malformed shard plan row in ${manifest}" >&2
      return 1
    fi
    # What both paths call the request: its process, plus its physical supply
    # for a per-supply variant. Its points and fleet jobs are the request's
    # own (corners, remote.hosts) and are not restated here (#951).
    desc="${label}"
    [[ "${vdd}" == "-" ]] || desc="${label}/${vdd}V"
    if [[ -n "${PEX_BATCH_MAX_IN_FLIGHT:-}" ]]; then
      si_set_add "request-${stem}.json" "report-${stem}.json" "${desc}"
    else
      si_shard "request-${stem}.json" "report-${stem}.json" "artifacts-${stem}" "${desc}"
    fi
  done 3< "${manifest}"
  if [[ -n "${PEX_BATCH_MAX_IN_FLIGHT:-}" ]]; then
    si_set_dispatch "${PEX_BATCH_SET_OUTDIR:-batch-set}" "${PEX_BATCH_MAX_IN_FLIGHT}" || true
  fi

  # The regenerated body is only the unbound fallback's source: fixup writes
  # the fallback copy from it, at the sibling name it always had, when --allow-
  # unbound takes that branch (#980); a bound shard never reads it.
  while IFS=$'\t' read -r label vdd stem extra <&3 || [[ -n "${label}${vdd}${stem}${extra}" ]]; do
    if [[ -z "${label}" || -z "${vdd}" || -z "${stem}" || -n "${extra}" ]]; then
      echo "run_klt_sim.sh: malformed shard plan row in ${manifest}" >&2
      return 1
    fi
    python3 "${HARNESS_DIR}/fixup_batch_report.py" "${WORK}/report-${stem}.json" \
      "${FIXUP_UNBOUND[@]}" --body "${WORK}/body-fixed-${stem}.spice" \
      --body-source "${WORK}/body-${stem}.spice" \
      --runner-pdk-root "${BATCH_PDK_ROOT}" --local-pdk-root "${PDK_ROOT}" \
      --decks-out "${WORK}/decks-fixed-${stem}" \
      -o "${WORK}/report-${stem}-fixed.json"
  done 3< "${manifest}"

  local -a merge_args=(--request-template "${EXP_DIR}/testbench/${STEM}.request.json.tmpl"
    --work "${WORK}" --plan "${manifest}" -o "${WORK}/report-merged.json"
    --labels "${CORNER_LABELS[@]}")
  [[ -n "${VDDS[*]-}" ]] && merge_args+=(--supplies "${VDDS[@]}")
  python3 "${HARNESS_DIR}/pex_merge_shards.py" "${merge_args[@]}"
}

# pex_record_mint REPORT
# Mint evidence from REPORT. The adapter runs from WORK: the merged report's
# per-corner artifact paths are relative to the work dir the batch requests
# wrote into; the record's outputs go to the (absolute) experiment directory.
pex_record_mint() {
  # The generator's --sources-out file binds the record to the extraction it
  # was built from; klt_sim_evidence.py refuses an unbound PEX record.
  ( cd "${WORK}" && python3 "${HARNESS_DIR}/klt_sim_evidence.py" \
      --report "$1" \
      --extraction-sources "${WORK}/extraction-sources.json" \
      --spec "${EXP_DIR}/testbench/${STEM}.record-spec.json" \
      --experiment "${EXP_DIR}" )
}

# schematic_record_mint REPORT
# The schematic twin of pex_record_mint: same adapter call, same WORK-
# relative artifact paths, but no extraction to bind -- the DUT is the
# committed schematic, so there is no --extraction-sources.
schematic_record_mint() {
  ( cd "${WORK}" && python3 "${HARNESS_DIR}/klt_sim_evidence.py" \
      --report "$1" \
      --spec "${_SCHEMATIC_RECORD_SPEC}" \
      --experiment "${EXP_DIR}" )
}

# pex_schematic_dut_setup [--dut-template PATH] [--record-spec PATH]
#                         [EXTRA_IDENT_FILE ...]
# (Shared by the six schematic-DUT benches, issue #650 -- the block every one
# of them used to re-type after sourcing this file and its family runner.)
# XMSENSE's width from the live startup netlist (sim/lib/msense_width.sh,
# cached in WORK/msense_w.txt), the experiment's committed body template
# rendered with @@MSENSE_W@@ into WORK -- the post-source BODY_TEMPLATE
# override the header above documents, so the identity keeps hashing the
# committed template -- and the three schematic netlists plus each
# EXTRA_IDENT_FILE (the report enricher whose output the record binds to)
# appended to IDENT_ARGS. A render source other than the committed template
# (the PSRR bench's PROPOSAL variants, #631) is the explicit --dut-template
# flag, never an ambient DUT_TEMPLATE variable (#670), and rides the identity
# from here. --record-spec names the spec schematic_record_mint binds records
# with; unknown flags are refused. Call it AFTER sourcing this file and
# BEFORE the family runner's main.
pex_schematic_dut_setup() {
  local default_dut="${EXP_DIR}/testbench/${STEM}.body.spice.tmpl"
  local dut_template="${default_dut}"
  local extra_ident=()
  # Consumed by the render below; no family runner sees it (#1003).
  local MSENSE_W=""
  # Harness state, not caller environment (#670): the reset keeps an
  # inherited _SCHEMATIC_RECORD_SPEC (or one left by an earlier call) from
  # renaming minted evidence; --record-spec is the only override.
  _SCHEMATIC_RECORD_SPEC="${EXP_DIR}/testbench/${STEM}.record-spec.json"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --dut-template|--record-spec)
        # A missing, empty or dash-prefixed value is a swallowed flag, not
        # a path; a dash-leading filename is spelled ./-name.
        if [[ $# -lt 2 || -z "$2" || "$2" == -* ]]; then
          echo "pex_schematic_dut_setup: $1 needs a value (got '${2-}')" >&2
          return 2
        fi
        # Anchor to the caller's directory now: the mint later runs from WORK.
        local val="$2"
        [[ "${val}" == /* ]] || val="${PWD}/${val}"
        if [[ "$1" == "--dut-template" ]]; then
          dut_template="${val}"
        else
          _SCHEMATIC_RECORD_SPEC="${val}"
        fi
        shift 2
        ;;
      -*)
        echo "pex_schematic_dut_setup: unknown option $1" >&2
        return 2
        ;;
      *)
        extra_ident+=("$1")
        shift
        ;;
    esac
  done
  # XMSENSE's width from the live startup netlist, as every closed-loop bench does.
  # shellcheck source=../lib/msense_width.sh
  source "${SIM_DIR}/lib/msense_width.sh"
  ( cd "${REPO_ROOT}" && read_msense_width "design/netlist/bandgap_startup.spice" \
      && printf '%s' "${MSENSE_W}" > "${WORK}/msense_w.txt" )
  MSENSE_W="$(<"${WORK}/msense_w.txt")"
  BODY_TEMPLATE="${WORK}/body.spice.tmpl"
  sed "s|@@MSENSE_W@@|${MSENSE_W}|g" "${dut_template}" > "${BODY_TEMPLATE}"
  local f
  IDENT_ARGS+=(--extra "${REPO_ROOT}/design/netlist/bandgap_startup.spice"
    --extra "${REPO_ROOT}/design/netlist/bandgap_core.spice"
    --extra "${REPO_ROOT}/design/netlist/bandgap_amp.spice")
  # A non-default render source is bound to the identity here (#670): the
  # committed template already rides IDENT_ARGS from source time, and
  # re-adding it would trip submission_identity.py's duplicate --extra name.
  # Compare resolved files, so a relative spelling of the committed
  # template is still recognised as the default.
  if [[ "$(readlink -f -- "${dut_template}")" != "$(readlink -f -- "${default_dut}")" ]]; then
    IDENT_ARGS+=(--extra "${dut_template}")
  fi
  # ${arr[@]+...}: an empty array is unbound under set -u on Bash < 4.4.
  for f in ${extra_ident[@]+"${extra_ident[@]}"}; do IDENT_ARGS+=(--extra "${f}"); done
}
