#!/usr/bin/env python3
"""Reproduce the characterization figures from the committed CSVs and reports.

    python3 -I measurements/2026-12-26-trim-reaim-characterization-report/spotcheck.py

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

# --- Record paths quoted by this report (audited commit 43369827) ------------
# Current: run on the resized amplifier (issue #957).
VREF_PVT = "closed-loop-vref-pvt/records/20261224-200936-2cdf67d1"
PSRR_SCH = "closed-loop-psrr/records/20261224-193044-632df2cd"
IQ = "closed-loop-iq/records/20261224-205122-10ba387a"
STARTUP_TTR = "startup-time-to-release/records/20261224-210055-d339b3e1"
UNTRIMMED_MC = "closed-loop-vref-mc/records/20261224-210624-ba3631ae"
YIELD_REPORT = "closed-loop-vref-mc/records/20261224-210638-ba3631ae-yield-report.json"
# Stale: run on the pre-resize amplifier or a superseded extraction.
PSRR_PEX = "closed-loop-psrr-pex/records/20261004-030337-5553d523"
STARTUP = "closed-loop-startup/records/20261118-082945-3e600d97"
STARTUP_TRIP_PEX = "startup-trip-point-pex/records/20260905-033740-fe97115"
TRIM_COVERAGE = "trim-coverage/records/20261030-061206-03e62489"
TRIM_MC = "closed-loop-vref-trim-mc/records/20261030-162252-3158d1b9"
BOXTC_TRIM = "closed-loop-vref-boxtc-trim/records/20261001-043806-729d889-boxtc"
VREF_PVT_PEX_PRETRIM = "closed-loop-vref-pvt-pex/records/20260905-114438-8abe2aa"
VREF_PVT_BOXTC = "closed-loop-vref-pvt-boxtc/records/20261116-024010-dc056b4c"
VREF_PVT_BOXTC_PRETRIM_SCH = "closed-loop-vref-pvt-boxtc/records/20260921-194249-77820fc-boxtc"
VREF_PVT_BOXTC_PRETRIM_PEX = "closed-loop-vref-pvt-pex-boxtc/records/20260921-195122-77820fc-boxtc"
BOXTC_PRETRIM_AIDSFREE = "closed-loop-vref-boxtc-pretrim-aidsfree/records/20261002-125922-d770c09-boxtc"
LOOP_GAIN = "loop-gain-phase-margin/records/20261003-180919-2addad0"

print("=== current: resized amplifier ===")
sc.vref_pvt(VREF_PVT)
sc.psrr_sch_all(PSRR_SCH)
for r in sc.rows(PSRR_SCH + ".csv"):
    if r["status"] != "PASS":
        print(f"PSRR@DC miss: {r['corner_label']}/{r['temp_c']}C/{r['vdd_v']}V {float(r['psrr_dc_db']):.2f} dB")
sc.supply_grid([VREF_PVT, IQ, PSRR_SCH, STARTUP_TTR])
sc.iq(IQ)
sc.iq_signed_grade(IQ)
r = sc.rows(STARTUP_TTR + ".csv")
rt = [float(x["release_time_us"]) for x in r if x["status"] == "PASS"]
print(f"startup time-to-release: {len(rt)}/{len(r)} PASS; max {max(rt):.0f} us; above 100 us: {sum(t > 100 for t in rt)}")
for x in sc.rows(UNTRIMMED_MC + ".csv"):
    print(f"untrimmed MC {x['corner_label']} {x['temp_c']}C: {x['status']} n_pass {int(float(x['n_pass']))}/{int(float(x['n_draws']))}, "
          f"mean {float(x['mean_vref_v']):.6f} V, 3sigma/mean {float(x['three_sigma_over_mean_pct']):.2f}%")
d = sc.rows(UNTRIMMED_MC + "-draws.csv")
mm = [x for x in d if x["point"] != "negctrl"]
ok = [float(x["vref_v"]) for x in mm if x["status"] == "PASS"]
print(f"untrimmed MC mismatch draws: {len(ok)}/{len(mm)} converged; outside [0.882, 1.218] V: {sum(not 0.882 <= v <= 1.218 for v in ok)}")
print(f"deterministic control: {sorted({x['vref_v'] for x in d if x['point'] == 'negctrl' and x['status'] == 'PASS'})}")
sc.yield_report(YIELD_REPORT)
sc.trim_mc(TRIM_MC + "-draws", TRIM_MC)
sc.spec_envelopes({
    "output-reference-nominal": VREF_PVT,
    "psrr-dc": PSRR_SCH,
    "iq": IQ,
    "startup": STARTUP_TTR,
})

print("=== STALE: pre-resize amplifier or superseded extraction ===")
sc.psrr_pex(PSRR_PEX)
sc.startup(STARTUP, STARTUP_TTR, STARTUP_TRIP_PEX)
sc.trim_coverage(TRIM_COVERAGE + "-analysis", TRIM_COVERAGE)
sc.boxtc_trim(BOXTC_TRIM)
sc.vref_pvt_boxtc(VREF_PVT_BOXTC)
sc.pretrim_history(VREF_PVT_PEX_PRETRIM + "-tc", VREF_PVT_BOXTC_PRETRIM_SCH,
                   VREF_PVT_BOXTC_PRETRIM_PEX, BOXTC_PRETRIM_AIDSFREE)
sc.loop_gain(LOOP_GAIN)
