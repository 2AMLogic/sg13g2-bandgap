#!/usr/bin/env bash
# sg13g2-bandgap -- solve-invariance study for the loop-gain bench (issue #970).
#
#   sim/loop-gain-phase-margin/invariance/run_study.sh [--only ac,fine,tran] [--steps 10n,100n,1u] [--work DIR]
#
# --only picks the stages (default ac); --steps picks the transient steps
# (default all three). The stages share one --work DIR, so the three slow
# transients can be launched concurrently, one invocation each.
#
# Reproduces every row of results/ from an empty scratch directory. Three
# standalone loop-gain decks at wcs/125 C/2.97 V, each pushed through
# tools/solve_quality_invariance.py check (the base + four variants, five
# `ngspice -b` runs each -- single corners, which is what a dispatch host
# allows; never widen this into a grid):
#
#   xmn435   the resized amplifier (XMN1-4 40u/4u), i.e. design/netlist/
#            bandgap_amp.spice as committed, rendered by closed-loop-psrr/
#            attribution/gen_probe_deck.py --loop-gain (the issue's rejected
#            probe). check_amp_cards.py verifies the rendered cards against
#            design/netlist/bandgap_amp.spice.
#   asbuilt  the pre-resize amplifier (XMN1-4 10u/1u) from the same generator.
#   np       the #271 corrupted control: the bench's own template rendered by
#            run_klt_trim_axis.sh --anchor (a klt sim body), wrapped standalone.
#
# fine     the dec-300 re-solve of xmn435 (the notch resolved);
# tran     the closed-loop current-step transients (10 nA, 100 nA, 1 uA into
#          fb; 5-9 min each) with ringdown.py's summaries.
# Token-path (${PDK_ROOT}) copies of every deck, the shape committed under
# decks/, land in ${WORK}/decks/.
#
# Environment: PDK_ROOT (source sim/env.sh) with the OSDI models built, ngspice
# with KLU compiled in, and klt for the np control's anchor render.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXPERIMENT_DIR="$(cd "${HERE}/.." && pwd)"
SIM_DIR="$(cd "${EXPERIMENT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${SIM_DIR}/.." && pwd)"
TOOL="${EXPERIMENT_DIR}/tools/solve_quality_invariance.py"
PROBE="${SIM_DIR}/closed-loop-psrr/attribution/gen_probe_deck.py"
AMP_NETLIST="${REPO_ROOT}/design/netlist/bandgap_amp.spice"
CORNER=(wcs 125 2.97)

ONLY="ac"
STEPS="10n 100n 1u"
WORK="${WORK:-}"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --only) ONLY="$2"; shift ;;
    --steps) STEPS="$2"; shift ;;
    --work) WORK="$2"; shift ;;
    *) echo "usage: run_study.sh [--only ac,fine,tran] [--steps 10n,100n,1u] [--work DIR]" >&2; exit 2 ;;
  esac
  shift
done
has() { [[ ",${ONLY}," == *",$1,"* ]]; }
WORK="${WORK:-$(mktemp -d -t sg13g2-lg-invariance-XXXXXX)}"
mkdir -p "${WORK}/decks" "${WORK}/ac" "${WORK}/tran"
echo "run_study.sh: work dir ${WORK} (stages: ${ONLY})"

# shellcheck source=../../env.sh
source "${SIM_DIR}/env.sh"
ngspice -v 2>&1 | head -2

# The PDK's corner libs .include their sibling sg13g2_*_mod.lib wrappers by
# bare filename; ngspice resolves those relative to its CWD, so every deck
# run outside the invariance tool's own work dir runs from a staged directory.
stage_models() {
  local d="$1"
  mkdir -p "${d}"
  for f in "${SG13G2_NGSPICE_MODELS}"/*.lib; do
    [[ -e "${d}/$(basename "${f}")" ]] || ln -s "${f}" "${d}/$(basename "${f}")"
  done
}

if has ac; then
# --- 1. the three base decks -------------------------------------------------
# shellcheck disable=SC2086
python3 "${PROBE}" --corner "${CORNER[0]}" --temp "${CORNER[1]}" --vdd "${CORNER[2]}" \
  --variant xmn435 --loop-gain -o "${WORK}/xmn435.spice"
# shellcheck disable=SC2086
python3 "${PROBE}" --corner "${CORNER[0]}" --temp "${CORNER[1]}" --vdd "${CORNER[2]}" \
  --variant asbuilt --loop-gain -o "${WORK}/asbuilt.spice"
# the issue's rejected probe, verbatim (gen_probe_deck.py --token-paths form)
# shellcheck disable=SC2086
python3 "${PROBE}" --corner "${CORNER[0]}" --temp "${CORNER[1]}" --vdd "${CORNER[2]}" \
  --variant xmn435 --loop-gain --token-paths -o "${WORK}/decks/xmn435_wcs_125c_2.97v.spice"
# shellcheck disable=SC2086
python3 "${PROBE}" --corner "${CORNER[0]}" --temp "${CORNER[1]}" --vdd "${CORNER[2]}" \
  --variant asbuilt --loop-gain --token-paths -o "${WORK}/decks/asbuilt_wcs_125c_2.97v.spice"

echo "--- rendered amplifier cards vs design/netlist/bandgap_amp.spice"
python3 "${HERE}/check_amp_cards.py" "${WORK}/xmn435.spice" "${AMP_NETLIST}" fb_src sns2 sns1

# --- 2. the #271 control: the bench's own np deck, wrapped standalone ---------
KLT_TRIM_AXIS_WORK="${WORK}/anchor" "${EXPERIMENT_DIR}/run_klt_trim_axis.sh" --anchor
python3 - "${WORK}/anchor/wcs_125c_2.97v_bench_np/body.spice" "${WORK}/np.spice" <<'PY'
import os, sys
body = open(sys.argv[1]).read()
pdk = os.environ["PDK_ROOT"]
wrap = """
.options temp=125
.control
op
print v(fb_load)
ac dec 30 1 1e9
let loopgain_db = db(v(fb_src)/v(fb_load))
let loopgain_ph = cph(v(fb_src)/v(fb_load))*180/PI
wrdata %s loopgain_db loopgain_ph
.endc
.end
""" % (sys.argv[2] + ".ac.txt")
open(sys.argv[2], "w").write(body + wrap)
open(sys.argv[2].replace("np.spice", "decks/np_wcs_125c_2.97v.spice"), "w").write(
    (body + wrap.replace(sys.argv[2] + ".ac.txt", "@@AC_OUT@@.ac.txt")).replace(pdk, "${PDK_ROOT}"))
print("wrote " + sys.argv[2])
PY

# --- 3. the invariance test on each base --------------------------------------
TSV="${WORK}/invariance-results.tsv"
rm -f "${TSV}"
for name in xmn435 asbuilt np; do
  echo "=== ${name}"
  rc=0
  python3 "${TOOL}" check "${WORK}/${name}.spice" --work "${WORK}/run_${name}" \
    --label "${name}" --tsv-append "${TSV}" | tee "${WORK}/run_${name}.txt" || rc=$?
  echo "exit=${rc}"
  for v in base klu nol twin_klu twin; do
    cp "${WORK}/run_${name}/${v}.ac.txt" "${WORK}/ac/${name}_${v}.ac.txt"
  done
done
cat "${TSV}"
fi

# --- the notch resolved on a dec-300 grid --------------------------------------
if has fine; then
  mkdir -p "${WORK}/fine"
  stage_models "${WORK}/fine"
  # shellcheck disable=SC2086
  python3 "${PROBE}" --corner "${CORNER[0]}" --temp "${CORNER[1]}" --vdd "${CORNER[2]}" \
    --variant xmn435 --loop-gain -o "${WORK}/fine/xmn435_dec30.spice"
  sed -e 's|^ac dec 30 1 1e9$|ac dec 300 1 1e9|' \
      -e "s|${WORK}/fine/xmn435_dec30.spice.ac.txt|${WORK}/ac/xmn435_fine.ac.txt|" \
      "${WORK}/fine/xmn435_dec30.spice" > "${WORK}/fine/xmn435_fine.spice"
  (cd "${WORK}/fine" && ngspice -b xmn435_fine.spice > xmn435_fine.log 2>&1) \
    || { echo "ngspice failed (see ${WORK}/fine/xmn435_fine.log)" >&2; exit 1; }
  python3 "${EXPERIMENT_DIR}/tools/solve_quality.py" check "${WORK}/ac/xmn435_fine.ac.txt" \
    | tee "${WORK}/ac/xmn435_fine.quality.txt"
  awk -f "${EXPERIMENT_DIR}/tools/find_crossover.awk" "${WORK}/ac/xmn435_fine.ac.txt" \
    | tee -a "${WORK}/ac/xmn435_fine.quality.txt"
fi

# --- closed-loop current-step transients ----------------------------------------
if has tran; then
  mkdir -p "${WORK}/tran"
  stage_models "${WORK}/tran"
  for step in ${STEPS}; do
    amp="$(awk -v s="${step}" 'BEGIN{print (s=="10n")?10e-9:(s=="100n")?100e-9:1e-6}')"
    tag="step_${step}"
    # shellcheck disable=SC2086
    python3 "${PROBE}" --corner "${CORNER[0]}" --temp "${CORNER[1]}" --vdd "${CORNER[2]}" \
      --variant xmn435 -o "${WORK}/tran/${tag}_psrr.spice"
    python3 "${HERE}/mktran.py" "${WORK}/tran/${tag}_psrr.spice" "${amp}" \
      "${WORK}/tran/${tag}.spice" "${WORK}/tran/${tag}.tran.txt"
    python3 "${HERE}/mktran.py" "${WORK}/tran/${tag}_psrr.spice" "${amp}" \
      "${WORK}/decks/${tag}_wcs_125c_2.97v.spice" "@@TRAN_OUT@@.tran.txt"
    sed -i "s|${PDK_ROOT}|\${PDK_ROOT}|g" "${WORK}/decks/${tag}_wcs_125c_2.97v.spice"
    echo "=== ${tag}"
    (cd "${WORK}/tran" && ngspice -b "${tag}.spice" > "${tag}.log" 2>&1) \
      || { echo "ngspice failed (see ${WORK}/tran/${tag}.log)" >&2; exit 1; }
    python3 "${HERE}/ringdown.py" "${WORK}/tran/${tag}.tran.txt" "${amp}" \
      --downsample 20 "${WORK}/tran/${tag}.every20.txt" | tee "${WORK}/tran/${tag}.ringdown.txt"
  done
fi

echo "run_study.sh: done; evidence under ${WORK}"
