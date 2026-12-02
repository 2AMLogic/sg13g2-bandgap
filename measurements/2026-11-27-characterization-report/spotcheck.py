#!/usr/bin/env python3
"""Reproduce the characterization figures from the committed CSVs and reports.

    python3 -I measurements/2026-11-27-characterization-report/spotcheck.py

Run from the repository root. Each output line names the quantity checked.
Nothing is simulated. The output at the audited commit is reproduced in the
report's "Spot-check output" section. The shared re-derivation bodies live in
measurements/lib/spotcheck_common.py; this file pins the record paths this
report quotes.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import spotcheck_common as sc

# --- Record paths quoted by this report (audited commit a1a3a3ef) ------------
VREF_PVT = "closed-loop-vref-pvt/records/20261122-181757-c5b84561"
PSRR_PEX = "closed-loop-psrr-pex/records/20261004-030337-5553d523"
PSRR_SCH = "closed-loop-psrr/records/20261122-182058-1d0308ad"
IQ = "closed-loop-iq/records/20261127-000000-b092b294"
STARTUP = "closed-loop-startup/records/20261118-082945-3e600d97"
STARTUP_TTR = "startup-time-to-release/records/20261122-183926-90e8e4dd"
STARTUP_TRIP_PEX = "startup-trip-point-pex/records/20260905-033740-fe97115"
TRIM_COVERAGE = "trim-coverage/records/20261030-061206-03e62489"
TRIM_MC = "closed-loop-vref-trim-mc/records/20261030-070305-03e62489"
BOXTC_TRIM = "closed-loop-vref-boxtc-trim/records/20261001-043806-729d889-boxtc"
UNTRIMMED_MC = "closed-loop-vref-mc/records/20261121-194338-b03b10b7"
YIELD_REPORT = "closed-loop-vref-mc/records/20261121-195500-b03b10b7-yield-report.json"
BASELINE_DRAWS = "closed-loop-vref-mc/records/20261104-201955-2a0f04d7-draws"
VREF_PVT_PEX_PRETRIM = "closed-loop-vref-pvt-pex/records/20260905-114438-8abe2aa"
VREF_PVT_BOXTC = "closed-loop-vref-pvt-boxtc/records/20261116-024010-dc056b4c"
VREF_PVT_BOXTC_PRETRIM_SCH = "closed-loop-vref-pvt-boxtc/records/20260921-194249-77820fc-boxtc"
VREF_PVT_BOXTC_PRETRIM_PEX = "closed-loop-vref-pvt-pex-boxtc/records/20260921-195122-77820fc-boxtc"
BOXTC_PRETRIM_AIDSFREE = "closed-loop-vref-boxtc-pretrim-aidsfree/records/20261002-125922-d770c09-boxtc"
LOOP_GAIN = "loop-gain-phase-margin/records/20261003-180919-2addad0"

sc.vref_pvt(VREF_PVT)
sc.psrr_pex(PSRR_PEX)
sc.psrr_sch_all(PSRR_SCH)
sc.supply_grid([VREF_PVT, IQ, PSRR_SCH, STARTUP, PSRR_PEX])
sc.iq(IQ)
sc.iq_signed_grade(IQ)
sc.startup(STARTUP, STARTUP_TTR, STARTUP_TRIP_PEX)
sc.trim_coverage(TRIM_COVERAGE + "-analysis", TRIM_COVERAGE)
sc.trim_mc(TRIM_MC + "-draws", TRIM_MC)
sc.boxtc_trim(BOXTC_TRIM)
sc.vref_pvt_boxtc(VREF_PVT_BOXTC)
sc.pretrim_history(VREF_PVT_PEX_PRETRIM + "-tc",
                   VREF_PVT_BOXTC_PRETRIM_SCH,
                   VREF_PVT_BOXTC_PRETRIM_PEX,
                   BOXTC_PRETRIM_AIDSFREE)
sc.untrimmed_mc(UNTRIMMED_MC + "-draws", UNTRIMMED_MC, VREF_PVT_PEX_PRETRIM)
sc.loop_gain(LOOP_GAIN)

sc.yield_report(YIELD_REPORT)
sc.draws_parity(UNTRIMMED_MC + "-draws", BASELINE_DRAWS)
sc.spec_envelopes({
    "output-reference-nominal": VREF_PVT,
    "psrr-dc": PSRR_SCH,
    "iq": IQ,
    "startup": STARTUP_TTR,
})
