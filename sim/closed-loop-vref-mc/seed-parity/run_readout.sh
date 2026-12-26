#!/usr/bin/env bash
# sg13g2-bandgap -- per-device mismatch read-out for ONE closed-loop-vref-mc draw (issue #967).
#
#   sim/closed-loop-vref-mc/seed-parity/run_readout.sh POINT DRAW [--template TMPL] [--deck-tree REV]
#                                                         [--seed-csv CSV] [-o DIR]
#
# POINT is one of nominal|negctrl|bcs_n40|bcs_125|wcs_n40|wcs_125 and DRAW a campaign draw index
# (seed 20260909 + DRAW, run_klt_sim.sh's rule). The deck is that draw's campaign deck -- rendered
# by the campaign's own vref_mc_klt.render_deck; --template picks another tree's template, such as
# the two frozen copies in this directory, and --deck-tree names that tree in the provenance --
# with a read-out block appended (gen_readout_deck.py).
# ngspice -b then runs ONCE, locally: a single `.op` probe, which is all a dispatch host allows,
# and this script has no loop and no batch path. DIR (default: a new temp dir, printed) must not
# already hold any file of this point and draw, so a failed run can never be read beside an older
# run's results; use another DIR for a retry or for another tree. The deck file is created
# exclusively before anything is written, so of two concurrent calls only one gets the directory
# (the other exits 4). ngspice itself runs in a fresh temp dir holding only a copy of the deck,
# with that dir as HOME, a cleared environment (PATH, TMPDIR and LD_LIBRARY_PATH are kept) and
# -n, so neither a file in DIR or the caller's cwd nor a user .spiceinit or NGSPICE_INPUT_DIR
# can stand in for a PDK model file. DIR receives:
#
#   readout_<point>_d<draw>.spice            the deck that ran
#   readout_<point>_d<draw>.log              ngspice's raw output
#   readout_<point>_d<draw>.readout.csv      one row per (device, parameter), values as printed
#   readout_<point>_d<draw>.provenance.json  deck, PDK, OSDI, engine, platform and the six .op values
#
# One RESULT line summarises the run. Compare two read-outs (exit 0 same, 1 differ, 2 not
# comparable, 3 invalid input) with:
#   python3 sim/closed-loop-vref-mc/seed-parity/gen_readout_deck.py compare A.readout.csv B.readout.csv
#
# Environment: PDK_ROOT (source sim/env.sh), with sim/tools/build-osdi.sh's OSDI models built;
# ngspice on PATH (or NGSPICE=/path/to/ngspice), resolved from the caller's directory. No klt, no fleet access. The OSDI directory's
# path (SG13G2_OSDI_DIR) must hold no whitespace (exit 3).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${HERE}/../../.." && pwd)"
USAGE='usage: run_readout.sh POINT DRAW [--template TMPL] [--deck-tree REV] [--seed-csv CSV] [-o DIR]'
POINT="${1:?${USAGE}}"
DRAW="${2:?${USAGE}}"
shift 2

OUTDIR=""
GEN_ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --template|--deck-tree|--seed-csv)
      GEN_ARGS+=("$1" "${2:?run_readout.sh: $1 needs a value}")
      shift 2
      ;;
    -o)
      OUTDIR="${2:?run_readout.sh: -o needs a directory}"
      shift 2
      ;;
    *)
      echo "run_readout.sh: unknown argument '$1'" >&2
      exit 2
      ;;
  esac
done
[[ "${DRAW}" =~ ^[0-9]+$ ]] || { echo "run_readout.sh: DRAW must be an integer >= 0 (got '${DRAW}')" >&2; exit 2; }

if [[ -z "${PDK_ROOT:-}" ]]; then
  # shellcheck source=../../env.sh
  source "${REPO_ROOT}/sim/env.sh" >/dev/null
fi
: "${PDK_ROOT:?set PDK_ROOT to an open_pdks-shaped IHP-Open-PDK install (source sim/env.sh)}"
PDK="${PDK:-ihp-sg13g2}"
OSDI_DIR="${SG13G2_OSDI_DIR:-${PDK_ROOT}/${PDK}/libs.tech/ngspice/osdi}"
# ngspice splits a pre_osdi argument at a space, so the deck cannot name such a path.
if [[ "${OSDI_DIR}" =~ [[:space:]] ]]; then
  echo "run_readout.sh: the OSDI directory '${OSDI_DIR}' holds whitespace, which ngspice's pre_osdi cannot load -- after sourcing sim/env.sh, set SG13G2_OSDI_DIR to a path to the same binaries without it (e.g. a symlink)" >&2
  exit 3
fi
if [[ ! -f "${OSDI_DIR}/psp103.osdi" || ! -f "${OSDI_DIR}/r3_cmc.osdi" ]]; then
  echo "run_readout.sh: OSDI models missing in ${OSDI_DIR} -- run sim/tools/build-osdi.sh" >&2
  exit 3
fi
# Resolve the engine here: a relative name or PATH entry would pick another file from the run dir.
NGSPICE="$(type -P -- "${NGSPICE:-ngspice}")" \
  || { echo "run_readout.sh: no executable '${NGSPICE:-ngspice}' (set NGSPICE or PATH)" >&2; exit 3; }
[[ "${NGSPICE}" == /* ]] || NGSPICE="${PWD}/${NGSPICE}"
# ngspice runs from another directory, so the deck's paths must be absolute.
PDK_ROOT="$(cd "${PDK_ROOT}" && pwd)"
OSDI_DIR="$(cd "${OSDI_DIR}" && pwd)"

if [[ -z "${OUTDIR}" ]]; then
  OUTDIR="$(mktemp -d -t sg13g2-readout-XXXXXX)"
  echo "run_readout.sh: output dir ${OUTDIR}"
fi
mkdir -p "${OUTDIR}"
OUTDIR="$(cd "${OUTDIR}" && pwd)"
STEM="readout_${POINT}_d${DRAW}"
for f in "${OUTDIR}/${STEM}".{spice,log,readout.csv,provenance.json}; do
  if [[ -e "${f}" ]]; then
    echo "run_readout.sh: ${f} already exists -- pass -o with a directory that holds no ${STEM}.* file" >&2
    exit 4
  fi
done
# The check above can pass for two concurrent callers; this exclusive create (O_EXCL) cannot.
if ! ( set -C; : > "${OUTDIR}/${STEM}.spice" ) 2>/dev/null; then
  echo "run_readout.sh: cannot reserve ${OUTDIR}/${STEM}.spice (another run holds it, or ${OUTDIR} is not writable)" >&2
  exit 4
fi

python3 "${HERE}/gen_readout_deck.py" render "${POINT}" --draw "${DRAW}" --pdk "${PDK}" \
  --pdk-root "${PDK_ROOT}" --osdi-dir "${OSDI_DIR}" ${GEN_ARGS[@]+"${GEN_ARGS[@]}"} \
  -o "${OUTDIR}/${STEM}.spice"
# The solve must read the model libraries the sidecar hashed. ngspice resolves a library's
# bare-filename .include through its working directory, NGSPICE_INPUT_DIR and any sourcepath a
# .spiceinit sets, so it runs where there is nothing but a copy of the deck, without the
# caller's environment (HOME included) and, with -n, without reading a .spiceinit.
RUNDIR="$(mktemp -d -t sg13g2-readout-run-XXXXXX)"
trap 'rm -rf "${RUNDIR}"' EXIT
cp "${OUTDIR}/${STEM}.spice" "${RUNDIR}/"
NGSPICE_ENV=("PATH=${PATH}" "HOME=${RUNDIR}")
for v in TMPDIR LD_LIBRARY_PATH; do
  [[ -z "${!v+set}" ]] || NGSPICE_ENV+=("${v}=${!v}")
done
( cd "${RUNDIR}" && env -i "${NGSPICE_ENV[@]}" "${NGSPICE}" -n -b "${STEM}.spice" > "${OUTDIR}/${STEM}.log" 2>&1 ) \
  || { echo "run_readout.sh: ngspice failed (see ${OUTDIR}/${STEM}.log)" >&2; exit 1; }
python3 "${HERE}/gen_readout_deck.py" parse --deck "${OUTDIR}/${STEM}.spice" \
  --log "${OUTDIR}/${STEM}.log" --provenance "${OUTDIR}/${STEM}.provenance.json" \
  --csv "${OUTDIR}/${STEM}.readout.csv"
