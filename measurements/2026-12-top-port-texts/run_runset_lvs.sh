#!/usr/bin/env bash
# sg13g2-bandgap -- issue #937: the PDK's own LVS runset (ihp-sg13cmos5l
# libs.tech/klayout/tech/lvs/sg13cmos5l.lvs) on sg13cmos5l_bandgap_top, before
# and after the three Metal1.text (8/25) port texts, plus the diagnostics that
# attribute every mismatch the runset still reports. From the repo root, on a
# host with the pinned PDK:
#
#   measurements/2026-12-top-port-texts/run_runset_lvs.sh            # re-mint every report
#   measurements/2026-12-top-port-texts/run_runset_lvs.sh --check    # klt lvs --check every report
#
# Both modes end by asserting the results this directory's README.md records,
# so a re-mint that moved cannot pass quietly.
#
# Tool and inputs, identical on both sides of every pair:
#   - klt 0.10.9 (klayout-tools==0.10.9 from PyPI, via `uvx --from`, never the
#     host's dev build): the release the sibling port adopted for this fix
#     (2AMLogic/sg13cmos5l-bandgap #36), carrying the native-card conversion
#     for sg13cmos5l.lvs (klayout-tools#9448) and the zero-pin disclosure that
#     names the port-label layer (klayout-tools#9456 / #9438). Override with
#     KLT_CMD if that version is already resolved.
#   - the `klayout` application on PATH (or $KLT_KLAYOUT_BINARY), 0.30.2+.
#   - $PDK_ROOT/ihp-sg13cmos5l at sim/pdk-sg13cmos5l.json's pin (f7bca326…).
#     The runset's sha256 is asserted on every run, so another revision fails.
#   - `before` = the top GDS at $BASE (origin/main when #937 was built), read
#     out of git history; its sha256 is asserted too. `after` = the committed
#     layout/sg13cmos5l-bandgap_top/sg13cmos5l-bandgap_top.gds.
#
# Reports written here (re-mint overwrites; the runset engine records no
# timestamp, so an unchanged input re-mints byte-for-byte):
#   lvs_before.schematic.json   before x the committed runset reference      (negative control)
#   lvs_before.tied.json        before x the same, resistor bodies tied to vss (cause 3)
#   lvs_after.tied.json         after  x the same
#   lvs_after.no-nsd-marker.json  after, with the pnpMPA base nSD marker erased, x the tied
#                                reference                                          (cause 1 probe)
#   lvs_before.diag.json        before x the diagnostic reference             (isolating pair)
#   lvs_after.diag.json         after  x the diagnostic reference              (isolating pair)
# plus the cell's own lvs_report.runset.json (after x the committed reference).
#
# Exit: 0 every report re-minted / verified with the recorded results; 1 a
# precondition failed, a run produced no report, or a result moved.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "${HERE}/../.." && pwd)"
TOP_DIR="layout/sg13cmos5l-bandgap_top"
TOP_GDS="${TOP_DIR}/sg13cmos5l-bandgap_top.gds"
TOP_CELL="sg13cmos5l_bandgap_top"
RUNSET_REF="${TOP_DIR}/sg13cmos5l-bandgap_top.lvs_reference.runset.spice"
DIAG_REF="measurements/2026-12-top-port-texts/sg13cmos5l-bandgap_top.lvs_reference.diag.spice"

BASE="${BASE:-737772533309d6c90d46a2fe251e998c6ec01df7}"
BEFORE_SHA256="5d896a5d6edbc562c355815865cbc523b243238b58e709cae0033d739ec5187b"
KLT_PIN="0.10.9"
# sha256 of ihp-sg13cmos5l/libs.tech/klayout/tech/lvs/sg13cmos5l.lvs at the pinned revision.
RUNSET_HASH="sha256:0d91cb6e4c4aba974ffb07175614c183faab1cb8c6b7fab483e38d3cfcb5df5c"
RUNSET_REL="ihp-sg13cmos5l/libs.tech/klayout/tech/lvs/sg13cmos5l.lvs"
TAG="run_runset_lvs.sh[measurements/2026-12-top-port-texts]"

MODE="mint"
case "${1:-}" in
  "") MODE="mint" ;;
  --check) MODE="check" ;;
  *) echo "usage: $0 [--check]   (no other arguments)" >&2; exit 1 ;;
esac
[[ $# -le 1 ]] || { echo "usage: $0 [--check]" >&2; exit 1; }

: "${PDK_ROOT:?${TAG}: set PDK_ROOT to the root holding ihp-sg13cmos5l/ (sim/pdk-sg13cmos5l.json)}"
[[ -f "${PDK_ROOT}/${RUNSET_REL}" ]] || { echo "${TAG}: ${PDK_ROOT}/${RUNSET_REL} is missing" >&2; exit 1; }
for tool in uvx python3 git klayout; do
  command -v "${tool}" >/dev/null 2>&1 || { echo "${TAG}: ${tool} is not on PATH" >&2; exit 1; }
done
# shellcheck disable=SC2206  # deliberate word split: this is a command line, not one word.
KLT_CMD=(${KLT_CMD:-uvx --from "klayout-tools==${KLT_PIN}" klt})

SCRATCH="$(mktemp -d)"
trap 'rm -rf "${SCRATCH}"' EXIT

# stage_inputs: the pre-#937 stream out of git, the nSD-marker probe stream, and
# the diagnostic reference re-derived from the committed runset reference.
stage_inputs() {
  git -C "${REPO}" show "${BASE}:${TOP_GDS}" > "${SCRATCH}/before.gds"
  local have
  have="$(sha256sum "${SCRATCH}/before.gds" | cut -d' ' -f1)"
  [[ "${have}" == "${BEFORE_SHA256}" ]] \
    || { echo "${TAG}: ${TOP_GDS} at ${BASE} hashes ${have}, not the recorded pre-#937 stream" >&2; exit 1; }
  cp "${REPO}/${TOP_GDS}" "${SCRATCH}/after.gds"
  # The probe: the 40 nSD (7/0) walls of the ten pnpMPA base rings (four per
  # ring, 0.30 um wide) erased from a copy of the committed stream.
  uv run --with klayout python3 - "${SCRATCH}/after.gds" "${SCRATCH}/after.no-nsd-marker.gds" >&2 <<'PY'
import sys
import klayout.db as kdb
ly = kdb.Layout()
ly.read(sys.argv[1])
shapes = ly.cell("sg13cmos5l_bandgap_core").shapes(ly.find_layer(7, 0))
erased = 0
for shape in list(shapes.each()):
    if not shape.is_box():
        continue
    box = shape.box
    walls = {(300, 3320), (2800, 300)}
    if (box.right - box.left, box.top - box.bottom) in walls:
        shapes.erase(shape)
        erased += 1
assert erased == 40, erased
options = kdb.SaveLayoutOptions()
options.gds2_write_timestamps = False  # the probe must re-derive byte-for-byte
ly.write(sys.argv[2], options)
PY
  # The diagnostic reference: the committed card list with its three edits.
  {
    sed -n '1,/^\* committed bytes differ from the derivation\.$/p' "${REPO}/${DIAG_REF}"
    sed -n '/^\.subckt/,$p' "${REPO}/${RUNSET_REF}" \
      | sed -e '/^Qx1_/d' -e 's/x1\.sub!/vss/' -e 's/x3\.sub!/vss/' \
            -e 's/^Rx1_R2 .*/Rx1_R2 IN_P,SNS2 e2 vss rppd w=2u l=12.05u m=1 b=5 ps=0.4u/' \
            -e 's/^Rx1_R1 .*/Rx1_R1 vref e3 vss rppd w=2u l=38u m=1 b=15 ps=0.44u/' \
            -e 's/^Rx3_RPU .*/Rx3_RPU vdd det vss rhigh w=1u l=42.535u m=1 b=31 ps=0.54u/'
  } > "${SCRATCH}/diag.spice"
  cmp -s "${SCRATCH}/diag.spice" "${REPO}/${DIAG_REF}" \
    || { echo "${TAG}: ${DIAG_REF} differs from its derivation -- see its header" >&2; exit 1; }
}

cd "${REPO}"
stage_inputs

# request: the JSON document for one run, on stdout. $1 layout path, $2
# reference path, $3 "tie" to state the resistor-body tie in the request
# (klt lvs `hints.short_nets.nets`, klayout-tools#9731 -- applied to a work
# copy, the committed reference file itself is never edited), else "".
request() {
  local hints=""
  [[ "${3:-}" == "tie" ]] && hints='  "hints": {"short_nets": {"nets": [["vss", "x1.sub!", "x3.sub!"]]}},'
  cat <<REQ
{
  "schema": "klt.lvs.request/1",
  "engine": "klayout-runset",
  "layout": {"file": "$1", "top": "${TOP_CELL}"},
  "reference": {"netlist": "$2", "top": "${TOP_CELL}"},
${hints}
  "deck_file": "${PDK_ROOT}/${RUNSET_REL}"
}
REQ
}

# run: one compare. $1 report path (repo-relative), $2 layout, $3 reference,
# $4 tie flag, $5 the exit klt lvs is expected to return for this pair
# (0 = match, 3 = mismatch).
run() {
  local rc=0
  request "${2}" "${3}" "${4:-}" \
    | "${KLT_CMD[@]}" lvs - --expect-deck-hash "${RUNSET_HASH}" --format json -o "${1}" \
        > /dev/null 2> "${SCRATCH}/klt.err" || rc=$?
  [[ "${rc}" == "${5}" && -s "${1}" ]] \
    || { echo "${TAG}: $1: klt lvs exited ${rc} (expected ${5}); tail of stderr:" >&2; tail -20 "${SCRATCH}/klt.err" >&2; exit 1; }
  echo "${TAG}: minted $1 (klt lvs exit ${rc})" >&2
}

# verify: `klt lvs --check` one report. $1 report, $2 the layout to hand it when
# the report's own layout input is outside the repo ("" to use the recorded one).
verify() {
  local rc=0 extra=()
  [[ -n "${2}" ]] && extra=(--layout "${2}")
  "${KLT_CMD[@]}" lvs --check "${1}" "${extra[@]}" > /dev/null 2> "${SCRATCH}/klt.err" || rc=$?
  [[ "${rc}" == 0 ]] \
    || { echo "${TAG}: $1: klt lvs --check exited ${rc}; tail of stderr:" >&2; tail -20 "${SCRATCH}/klt.err" >&2; exit 1; }
  echo "${TAG}: fresh $1" >&2
}

D="measurements/2026-12-top-port-texts"
RUNS=(
  "lvs_before.schematic.json|${SCRATCH}/before.gds|${RUNSET_REF}||3|${SCRATCH}/before.gds"
  "lvs_before.tied.json|${SCRATCH}/before.gds|${RUNSET_REF}|tie|3|${SCRATCH}/before.gds"
  "lvs_after.tied.json|${TOP_GDS}|${RUNSET_REF}|tie|3|"
  "lvs_after.no-nsd-marker.json|${SCRATCH}/after.no-nsd-marker.gds|${RUNSET_REF}|tie|3|${SCRATCH}/after.no-nsd-marker.gds"
  "lvs_before.diag.json|${SCRATCH}/before.gds|${DIAG_REF}||3|${SCRATCH}/before.gds"
  "lvs_after.diag.json|${TOP_GDS}|${DIAG_REF}||0|"
)
for run in "${RUNS[@]}"; do
  IFS='|' read -r report layout reference tie expected override <<< "${run}"
  if [[ "${MODE}" == "mint" ]]; then
    run "${D}/${report}" "${layout}" "${reference}" "${tie}" "${expected}"
  else
    verify "${D}/${report}" "${override}"
  fi
done

# The cell's own report: after x the committed reference, from its own request
# document, minted and checked in the cell directory (its reference path is
# cell-relative).
(
  cd "${TOP_DIR}"
  rc=0
  if [[ "${MODE}" == "mint" ]]; then
    "${KLT_CMD[@]}" lvs lvs_request.runset.json --deck-file "${PDK_ROOT}/${RUNSET_REL}" \
        --expect-deck-hash "${RUNSET_HASH}" --format json -o lvs_report.runset.json \
        > /dev/null 2> "${SCRATCH}/klt.err" || rc=$?
    [[ "${rc}" == 3 && -s lvs_report.runset.json ]] \
      || { echo "${TAG}: lvs_report.runset.json: klt lvs exited ${rc} (expected 3)" >&2; tail -20 "${SCRATCH}/klt.err" >&2; exit 1; }
    echo "${TAG}: minted ${TOP_DIR}/lvs_report.runset.json (klt lvs exit 3)" >&2
  fi
  verify lvs_report.runset.json ""
)

# assert: the results README.md records, read off the reports themselves.
python3 - "${D}" "${TOP_DIR}/lvs_report.runset.json" "${SCRATCH}" <<'PY'
import json
import sys

d, cell_report, scratch = sys.argv[1:4]


def load(path):
    with open(path) as handle:
        return json.load(handle)


A, B = load(f"{d}/lvs_before.schematic.json"), load(cell_report)
C, D = load(f"{d}/lvs_before.tied.json"), load(f"{d}/lvs_after.tied.json")
G = load(f"{d}/lvs_after.no-nsd-marker.json")
I, H = load(f"{d}/lvs_before.diag.json"), load(f"{d}/lvs_after.diag.json")

rows = [
    ("before x committed reference", A),
    ("after  x committed reference (the cell's lvs_report.runset.json)", B),
    ("before x committed reference, bodies tied", C),
    ("after  x committed reference, bodies tied", D),
    ("after, pnpMPA base nSD marker erased, x committed reference, bodies tied", G),
    ("before x diagnostic reference", I),
    ("after  x diagnostic reference", H),
]
print(f"{'run':<78} {'status':<9} {'err':>3} {'devices m/l/r':>14} {'nets m/l/r':>11} {'pins m/l/r':>11}  error categories")
for label, r in rows:
    c = r["counts"]
    print(f"{label:<78} {r['status']:<9} {r['error_count']:>3} "
          f"{c['devices']['matched']:>4}/{c['devices']['layout']}/{c['devices']['reference']:<4} "
          f"{c['nets']['matched']:>4}/{c['nets']['layout']}/{c['nets']['reference']:<2} "
          f"{c['pins']['matched']:>4}/{c['pins']['layout']}/{c['pins']['reference']:<2}  {r['category_error_counts']}")


def pins(r):
    return r["counts"]["pins"]


def check(cond, what):
    if not cond:
        sys.exit(f"FAIL: {what}")


check(pins(A) == {"layout": 0, "reference": 3, "matched": 0}, "before: 0 layout pins")
check(A["category_counts"].get("pin.unmatched") == 3, "before: 3 pin.unmatched warnings")
check(any("extracted 0 pins" in w for w in A["warnings"]), "before: the #9438 zero-pin disclosure")
check(pins(B) == {"layout": 3, "reference": 3, "matched": 3}, "after: 3 of 3 pins")
check("pin.unmatched" not in B["category_counts"] and B["warnings"] == [], "after: no pin finding, no warning")
check(B["provenance"]["runset"]["strict_top_port_mode"] is True, "after: strict-port mode")
check("port.name_mismatch" not in B["category_counts"], "after: no port.name_mismatch")
check(B["device_census"]["layout"] == A["device_census"]["layout"], "the texts add no layout device")
check(G["device_census"]["layout"] == {**A["device_census"]["layout"], "pnpMPA": 3}, "probe: only pnpMPA is added")
check(D["counts"]["devices"]["matched"] == B["counts"]["devices"]["matched"] + 1
      and C["counts"]["devices"]["matched"] == A["counts"]["devices"]["matched"] + 1,
      "tying the resistor bodies pairs exactly one more device (RPU)")
check(G["device_census"]["layout"].get("pnpMPA") == 3, "probe: 3 pnpMPA once the base nSD marker is erased")
check(H["status"] == "match" and H["error_count"] == 0
      and H["counts"] == {"nets": {"layout": 13, "reference": 13, "matched": 13},
                          "devices": {"layout": 17, "reference": 17, "matched": 17},
                          "pins": {"layout": 3, "reference": 3, "matched": 3}},
      "after x diagnostic reference: match, 17/17, 13/13, 3/3")
check({(n["layout"], n["reference"]) for n in H["net_correspondence"] if n["pin"]}
      == {("vdd", "VDD"), ("vss", "VSS"), ("vref", "VREF")}, "after x diagnostic reference: pins paired by name")
check(H["provenance"]["runset"]["xref_log"] == [], "after x diagnostic reference: empty runset log")
check(I["status"] == "mismatch" and I["category_error_counts"] == {"port.name_mismatch": 3},
      "before x diagnostic reference: exactly 3 port.name_mismatch errors")
check(I["counts"]["devices"]["matched"] == 17 and I["counts"]["nets"]["matched"] == 13,
      "before x diagnostic reference: every device and net paired")
check(sorted(m["net"]["reference"] for m in I["mismatches"] if m["category"] == "port.name_mismatch")
      == ["VDD", "VREF", "VSS"], "before x diagnostic reference: the three ports")
check(H["environment"]["layout_sha256"] == B["environment"]["layout_sha256"]
      and I["environment"]["layout_sha256"] == A["environment"]["layout_sha256"],
      "the pair differs only in the stream")
check(H["environment"]["reference_sha256"] == I["environment"]["reference_sha256"],
      "the isolating pair shares one reference")
reports = [report for _, report in rows]
check(len({r["provenance"]["klt_version"] for r in reports}) == 1
      and len({r["provenance"]["runset"]["content_hash"] for r in reports}) == 1,
      "one klt version and one runset hash across every report")
print("all recorded results hold")
PY
