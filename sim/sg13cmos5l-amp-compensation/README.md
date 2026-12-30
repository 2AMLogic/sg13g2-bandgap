# SG13CMOS5L amplifier compensation

The compensated schematic delivers 66.481 dB DC PSRR at the original failing
point, wcs / 2.970 V / 125 °C. Its Tian loop gain crosses unity at 791.5 kHz
with 66.94° phase margin. These are simulated schematic measurements at one
corner, of the earlier export `d605da8b…`. The current top export
(SHA-256 `2f0146b4…`) passed the full PVT grids (next section). The Vref
mismatch comparison is still incomplete and used the earlier export `bd2df78b…`.

## Full PVT grids on export `2f0146b4…` (2026-12-29/30)

Simulated, schematic, ngspice-47 on the Spot batch fleet, PDK `f7bca326`, top
export SHA-256
`2f0146b49f6b86404b5c14d241436d3a4dbd550995e6c0a7f9b92861c27d3646` (the
5 nm-grid `R1`/`R2`/`RPU` cards from #1020), fixtures at `545c489c`. No point
failed, errored or was inconclusive, and no limit changed.
[Per-corner values and job ids](results/2026-12-30-grid-points.csv)

| Check | Points | Limiting value and corner | Target |
| --- | ---: | --- | --- |
| DC PSRR | 45/45 | min 65.947 dB, bcs / 2.970 V / 125 °C | > 60 dB |
| Tian phase margin | 45/45 | min 66.64°, wcs / 2.970 V / −40 °C | > 0° |
| Tian unity crossing | 45/45 | 791.0 kHz (wcs / 2.970 V / 125 °C) to 1.200 MHz (bcs / 3.630 V / −40 °C) | reported |
| 1 µV pulse decay | 45/45 | largest late ripple 0.538 nVpp, wcs / 2.970 V / 125 °C; smallest early ripple 0.436 µVpp, bcs / 3.630 V / 125 °C | late < early |
| Vref | 45/45 | 1.19314 V (wcs / 2.970 V / 125 °C) to 1.20085 V (bcs / 3.630 V / −40 °C) | reported |
| Iq | 45/45 | max 41.282 µA, bcs / 3.630 V / 125 °C (8.718 µA margin) | < 50 µA |
| Endpoint TC | 15/15 | max 25.596 ppm/°C, bcs / 2.970 V | < 50 ppm/°C |
| Box TC | 15/15 | max 27.482 ppm/°C, bcs / 2.970 V | < 50 ppm/°C |
| Self-start release ratio | 45/45 | max 0.00886, wcs / 3.630 V / 125 °C | ≤ 0.2 |
| Self-start sense error | 45/45 | max 27.86 µV, wcs / 2.970 V / −40 °C | ≤ 20 mV |
| Feedback headroom | 45/45 | min 0.7016 V, bcs / 3.630 V / 125 °C | ≥ 0.05 V |
| Startup time | 45/45 | max 200 µs, typ / 2.970 V / −40 °C | < 1 ms |

`klt` warned `batch_ngspice_init_unverified` on every run except Vref: the
worker report does not confirm that ngspice applied `options.ngspice_init`. On
the Tian run it also warned `batch_runner_request_feature_unverified`: the
client could not check before launch that the runner image supports
`dual_injection`. The worker checks this at start, and all 45 points returned
the Tian measurements.

The submitting client was `klt 0.10.16.dev523+ga2ac7af09349` and the runner
reported `0.10.0`. Earlier submissions of these grids that the fleet refused for
capacity, or whose launch timed out, were cancelled and produced no results.

The 2026-12-27 grids measured the earlier export `bd2df78b…`
([values](results/2026-12-27-grid-points.csv)).

The committed layout does not yet implement this amplifier. The redraw is
tracked in [#1002](https://github.com/2AMLogic/sg13g2-bandgap/issues/1002).


## Same-seed Vref mismatch comparison (partial)

Both designs use identical per-sample seeds (request seed 20261113), the same
fixtures and PDK pin, and the same model sections. Rows use only the draws that
finished for both. The baseline DUT (SHA-256 `a054eb2d…`) is the pre-#877
schematic with `mm_ok=1`; the revised DUT is `bd2df78b…`, an export that predates
the current resistor cards. Both hashes are the same in all the collections. There are 3,605 of 5,400 pairs: 16 of the
18 rows have pairs and 7 have all 300. **3.630 V / 27 °C and 3.630 V / 125 °C
have no pair under `mos_tt_stat`.** The comparison is not complete.

σ is the sample standard deviation of Vref in mV. The ratio is revised σ over
baseline σ, with a 95 % percentile bootstrap interval that resamples draws as
pairs.

| Population | Supply, temperature | Paired draws of 300 | Baseline σ | Revised σ | Ratio [95 % interval] |
| --- | --- | ---: | ---: | ---: | --- |
| `mos_tt_mismatch` | 2.970 V, −40 °C | 300 | 51.513 | 23.319 | 0.453 [0.416, 0.493] |
| `mos_tt_mismatch` | 2.970 V, 27 °C | 300 | 50.663 | 26.925 | 0.531 [0.484, 0.586] |
| `mos_tt_mismatch` | 2.970 V, 125 °C | 300 | 51.731 | 33.468 | 0.647 [0.591, 0.705] |
| `mos_tt_mismatch` | 3.300 V, −40 °C | 131 | 45.181 | 24.084 | 0.533 [0.464, 0.612] |
| `mos_tt_mismatch` | 3.300 V, 27 °C | 300 | 50.353 | 25.493 | 0.506 [0.466, 0.551] |
| `mos_tt_mismatch` | 3.300 V, 125 °C | 300 | 51.828 | 30.801 | 0.594 [0.551, 0.645] |
| `mos_tt_mismatch` | 3.630 V, −40 °C | 300 | 48.559 | 24.201 | 0.498 [0.460, 0.541] |
| `mos_tt_mismatch` | 3.630 V, 27 °C | 96 | 51.159 | 26.840 | 0.525 [0.454, 0.607] |
| `mos_tt_mismatch` | 3.630 V, 125 °C | 150 | 53.258 | 31.069 | 0.583 [0.516, 0.655] |
| `mos_tt_stat` | 2.970 V, −40 °C | 300 | 15.723 | 15.849 | 1.008 [1.008, 1.008] |
| `mos_tt_stat` | 2.970 V, 27 °C | 207 | 20.401 | 20.582 | 1.009 [1.008, 1.009] |
| `mos_tt_stat` | 2.970 V, 125 °C | 245 | 27.299 | 27.563 | 1.010 [1.009, 1.010] |
| `mos_tt_stat` | 3.300 V, −40 °C | 186 | 15.080 | 15.175 | 1.006 [1.006, 1.007] |
| `mos_tt_stat` | 3.300 V, 27 °C | 152 | 20.154 | 20.320 | 1.008 [1.007, 1.009] |
| `mos_tt_stat` | 3.300 V, 125 °C | 279 | 28.045 | 28.313 | 1.010 [1.009, 1.010] |
| `mos_tt_stat` | 3.630 V, −40 °C | 59 | 15.870 | 15.957 | 1.005 [1.004, 1.006] |
| `mos_tt_stat` | 3.630 V, 27 °C | 0 | not measured | not measured | not measured |
| `mos_tt_stat` | 3.630 V, 125 °C | 0 | not measured | not measured | not measured |

Over the rows present, the revised design's σ is 0.45 to 0.65 times the
baseline's under MOS local mismatch, and every interval is below 1. Under the
global MOS section it is 1.005 to 1.010 times: slightly larger, with no
reduction. The comparison is between the two whole designs (mirror
connection, tail bias, compensation and NMOS size all differ), so it does not
show how much of the change comes from the 40 µm / 4 µm resize alone.

[Paired statistics](results/2026-12-29-mc-recovered-paired.csv),
[per-draw values](results/2026-12-29-mc-recovered-samples.csv),
[job ids and passing unit counts](results/2026-12-29-mc-recovered-jobs.csv).
No job that reported had a failed simulation. Every missing unit is one with no
fleet result, so all of them are outstanding.

The `recovered` files add four finished 150-unit jobs that the earlier
2026-12-29 collection had not included. All 3,455 pairs of that collection have
the same seeds and Vref values here. The 2026-12-27, 2026-12-28 and first
2026-12-29 files are earlier, smaller collections.

A later attempt on 2026-12-29 to run the remaining points added no results: the
fleet refused every launch for about 105 minutes (`batch_no_capacity` on the
shared vCPU budget, `batch_concurrency_cap` on the instance cap), and none of
the 20 jobs it submitted started.

| Still missing, of 300 per point | Baseline | Revised |
| --- | --- | --- |
| `mos_tt_stat` | 93 at 2.970 V / 27 °C; 150 at 3.630 V / 27 °C | 55 at 2.970 V / 125 °C; 114, 148 and 21 at 3.300 V / −40, 27 and 125 °C; 241, 300 and 300 at 3.630 V / −40, 27 and 125 °C |
| `mos_tt_mismatch` | 169 at 3.300 V / −40 °C | 204 at 3.630 V / 27 °C; 150 at 3.630 V / 125 °C |

### Collecting the jobs

The 2026-12-29 files merge finished jobs from more than one submission with
`collect.py`. For each of the four campaigns (baseline and revised, `mc` and
`mc-mos`), make a `run.py` directory holding the full request. Put each job's
`outputs/report.json` and `inputs/request.json` from the fleet's job bucket in a
directory named after the job id, then run:

```bash
python sim/sg13cmos5l-amp-compensation/collect.py RUN_DIR OUT_DIR JOBS/*
```

It skips jobs whose deck, DUT or model sections belong to another campaign. It
stops if a remaining job asks for a different analysis, measurement, model or
non-execution option, or for a point or seed that is not the campaign's, and if
model library hashes or a repeated draw's Vref differ between jobs. `RUN_DIR`
is only read. The collection goes to `OUT_DIR`, which must not exist, so an
earlier collection or a klt shard map is never replaced. Non-passing attempts
are kept in `OUT_DIR/failed-attempts.json` with their job id and diagnostics,
including draws that a later job recovered. It also lists the points still short
of 300 draws. Then recompute from the four collected directories:

```bash
python sim/sg13cmos5l-amp-compensation/mc_stats.py OUT_PREFIX \
  mos_tt_stat=MC_BASE,MC_REV mos_tt_mismatch=MC_MOS_BASE,MC_MOS_REV
```

The baseline DUT's netlist comments carry the paths of the checkout that first
exported it. Its bytes are stored with each baseline job as
`inputs/bandgap_top.spice` (in `run.py`'s wrapped form). Exporting `d4dab641`
elsewhere gives the same device cards but a different SHA-256.

Both populations also apply `cornerPNP.lib stat` (global) and
`cornerRES.lib res_stat` (local resistor). The PNP has no local mismatch model,
and the MoM capacitor spread is not involved since MCOMP is a MOS device.

## Circuit and comparison

The first-stage NMOS mirror has its diode on the MP2 side (`d2`). The MP1
drain (`d1`) drives MN3, which inverts from `d1` to `out`. This permits
Miller compensation around MN3 while preserving the top-level input polarity.
MCOMP uses twelve parallel HV PMOS devices of 10 µm × 5 µm each. Their gates
connect to `d1`, and their sources, drains and wells connect to `out`.
MPB (5 µm / 1 µm) and RB (1 µm × 1000 µm high-resistance poly) set the
independent tail bias. Lengthening RB from the original candidate's 719 µm
reduces its bias demand.

| Schematic at wcs / 2.970 V / 125 °C | DC PSRR | Unity crossing | Phase margin |
| --- | ---: | ---: | ---: |
| Committed design at `2518437f` | 55.249 dB | | |
| Downstream uncompensated (a′) | | 44.40 MHz | −69.41° |
| Compensated with MN1–MN4 at 10 µm / 1 µm | 66.171 dB | 772.4 kHz | 78.25° |
| Selected MN1–MN4 at 40 µm / 4 µm | 66.481 dB | 791.5 kHz | 66.94° |

The larger NMOS devices retain the same W/L and increase gate area sixteenfold.
They cost 11.31° of phase margin in this comparison. Their potential mismatch
benefit is not isolated by the comparison above. The capacitor uses the HV transistor model.
As a sensitivity check, reducing MCOMP multiplicity from 12 to 9 gave 63.73°
at 1.051 MHz. Increasing it to 15 gave 68.91° at 633.8 kHz. These two points bracket
±25% drawn compensation area at this corner. The screen does not cover the
n-well-to-substrate junction that MCOMP's well (tied to `out`, about 600 µm²
of gate area above it) adds on `out`: the simulated netlist has no such junction,
and extraction after the redraw (#1002) is what will include it. The statistical distribution of
capacitance remains uncharacterized.

## Measured operating points

| Selected DUT check | Process, supply, temperature | Result |
| --- | --- | --- |
| DC rail step | wcs, 2.970 V, 125 °C | Vref changed 47.416 µV between 2.920 V and 3.020 V |
| 1 µV rail pulse, 0.25 ns maximum step | wcs, 2.970 V, 125 °C | Vref ripple fell from 0.504 µVpp at 80–180 ns to 0.511 nVpp at 800–1000 ns. The uncompensated control grew from 96.78 mVpp to 1.578 Vpp. |
| Vref | typ, 3.300 V, 27 °C | 1.199017 V, maximum settling residual 0.298 nV |
| Endpoint and box TC | bcs, 2.970 V, −40 to 125 °C | 24.022 and 26.221 ppm/°C over 166 temperatures |
| Iq | bcs, 3.630 V, 125 °C | 41.330 µA, 8.670 µA below 50 µA at this point |
| Self-start and time | wcs, 2.970 V, −40 °C | Release ratio 0.000865, sense error 27.85 µV, feedback headroom 0.882 V, 1% settling time 198 µs including the supply ramp |

The pulse uses the intact closed loop. The two Tian AC passes retain its DC
operating point while separating amplifier drive from core feedback for AC
injection. The sweep covers 1 Hz to 10 GHz at 60 points per decade and
checks for gain returning above unity after the first falling crossing.
The DC figure uses two operating-point solves, one at each rail endpoint.
[Per-run scalar results and DUT hashes](results/2026-12-04-spot-checks.csv)

These spot checks are measurements of the earlier export `d605da8b…`. They were
not re-measured on `2f0146b4…`. The grid table above covers the current export
at the same process, supply and temperature points, but it does not repeat the
1 µV pulse comparison with the uncompensated control or the DC rail step's raw
Vref change.

## Reproduction

Use ngspice-47, xschem 3.4.7 and klt with series-injection Tian support
(measured with `0.9.2.dev111+g978f7464fae1`). The IHP-Open-PDK checkout
at `f7bca32694fe3d58be0cc7d9df4b9f5db7161a14` supplies both sibling PDK
trees. Build `psp103.osdi` and `r3_cmc.osdi` from that pin using
`sim/tools/build-osdi.sh`. The spot checks above were measured on the top
export with SHA-256
`d605da8be0eb7e1845b432d0fd4950ae46d6862247d36e8a9fe3e5f76dd83af5`.
The export then took the folded R1/R2/RPU cards from `main`, giving
SHA-256 `bd2df78b32ee9c6c95957c90e28b2938ec2e2c26e826373e0266b24c6ee6f453`.
The amplifier cards are unchanged. On 2026-12-27 two single-corner local
probes of this export at wcs / 2.970 V / 125 C gave 66.454 dB DC PSRR and
66.96 degrees phase margin at 790.9 kHz (per-unit timeout raised from 60 s to
240 s on a loaded host). The other figures above have not been re-measured on
it except as listed in the full-grid tables above.

`run.py` reads the current netlist by default, which is the export the
2026-12-29/30 grids measured. To repeat the earlier grids or the mismatch
comparison on `bd2df78b…`, export that file and pass it with `--dut`:

```bash
git show ce619c417c96874fbc7fa38ab7ea8e90cb252021:design/sg13cmos5l/netlist/bandgap_top.spice > /tmp/bandgap_top.bd2df78b.spice
```

From this repository's root, set `PDK_ROOT` to the combined PDK checkout and
`CM5_BENCH` to a clone of the downstream repository at the fixture revision.
Each invocation writes its deck, request, input hashes and klt envelope into a
new output directory. The runner reads its fixtures from the pinned git objects.
[Downstream benches at 545c489c](https://github.com/2AMLogic/sg13cmos5l-bandgap/tree/545c489c02c03edb604cb88dbd0d0b73ae965f46/sim)

```bash
source "$CM5_BENCH/sim/env.sh"
probe=sim/sg13cmos5l-amp-compensation/run.py
"$probe" tian "$CM5_BENCH" /tmp/cm5-tian-wcs --corner wcs 2.97 125
"$probe" pulse "$CM5_BENCH" /tmp/cm5-pulse-wcs --corner wcs 2.97 125
```

Add `--dut /tmp/bandgap_top.bd2df78b.spice` to use that earlier revision.
Omit `--corner` to submit a whole bench to the Spot fleet. Run `tian`,
`pulse`, `psrr`, `vref`, `iq` and `startup` at all 45 points and
`tc` at all 15 process/supply pairs. Each TC unit sweeps −40 to 125 °C.
Inspect the extremum and corner for each criterion, including the strict
requirements of DC PSRR >60 dB and Iq <50 µA.

To check the grading before submitting, export `CM5_BENCH` and run the
following in the Python environment that provides klt. The test uses the
pinned fixtures to generate all seven regression requests. It checks each
target at equality and one floating-point value on either side.

```bash
python sim/sg13cmos5l-amp-compensation/test_limits.py
```

The statistics script and the collector have self-tests on synthetic inputs.
They need neither the fixtures nor the PDK.

```bash
python sim/sg13cmos5l-amp-compensation/test_mc_stats.py
python sim/sg13cmos5l-amp-compensation/test_collect.py
```

For the same-seed comparison, submit `mc` for the selected top export and
for the committed baseline using `--dut BASELINE.spice`. This reuses the
downstream seed 20261113, 300 samples at each of nine voltage/temperature
pairs and the same PNP, MOS and resistor statistical sections. These
model global PNP and MOS variation and local resistor mismatch. To isolate
the effect of the NMOS resize, also compare the selected geometry with a
bench copy in which only XMN1–XMN4 are restored to 10 µm / 1 µm.
Use `mc-mos` on all three designs to replace the global MOS statistical
section with `mos_tt_mismatch`. For that comparison regenerate the baseline
from the original schematic using the same target-pin symbols, so every MOS
instance enables `mm_ok=1`. The PNP model supplies no local mismatch.
Report per-point Vref standard deviations and completed draw counts for each
population. The checked-in spot checks contain deterministic measurements only.
