# Aggregated characterization report, 26 December 2026, trimmed-line update (T1 item 8)

At audited commit **`43369827`**, this report adds one thing to the earlier
[26 December report](../2026-12-26-characterization-report/README.md): the
**trimmed ±0.5% line now has a measurement on the resized amplifier**, from
issue #303's campaign, and it is **not met**. Every other figure is that
report's, on the same records. No simulation was run to write this report.

The three results that fail or are worse than wanted:

- **The trimmed line is unmet: 3σ is 0.89 to 0.94 %** against ±0.5 %.
- **PSRR @ DC misses 60 dB at 8 of 45 points**, all at 3.63 V, worst 52.65 dB
  (the replaced grid missed at 1 point, 59.685 dB).
- **The untrimmed mismatch yield is `insufficient_evidence`.** 6 of 7,200 draws
  timed out at 125 °C, so two of five measured points have fewer converged
  draws than the yield limits require.

No limit, target or design value changed. The box-method temperature
coefficient and the trim range and resolution have **no evidence on the
resized amplifier**. The earlier report stays in place as history.

## Verdict table

"Current" means the record ran on the resized amplifier. "Stale" means it did
not; a stale figure is history and supports no claim about this design.

| Spec row | Bound | Verdict | Binding result | Evidence |
|---|---|---|---|---|
| Output reference, nominal | 1.050 V | Measured, 45/45 in 0.882–1.218 V | 1.04252..1.05199 V | `sim/closed-loop-vref-pvt` `20261224-200936-2cdf67d1`, current |
| Output reference, untrimmed | ±16%, 3σ | **Insufficient evidence** (statistical) | 1195/1200 converged at bcs/125 °C | `sim/closed-loop-vref-mc` `20261224-210624-ba3631ae`, current |
| Output reference, trimmed | ±0.5% | **Unmet** (pre-layout, proposed code rule) | 3σ 0.890 / 0.942 / 0.911 % (typ / bcs / wcs) | `sim/closed-loop-vref-trim-mc` `20261030-162252-3158d1b9`, current |
| Trim | range ≥ ±15%, step ≤ 0.25% | **Not demonstrated** on this design | old: +29.22/−29.63%, 0.2347%/step | `sim/trim-coverage` `20261030-061206-03e62489`, stale |
| Temperature coefficient | < 50 ppm/°C (box) | **Not demonstrated** on this design | old box TC 38.62 ppm/°C worst | `sim/closed-loop-vref-boxtc-trim` `20261001-043806-729d889`, stale |
| PSRR @ DC | > 60 dB | **Fail**, 37/45 | 52.65 dB at bcs/125 °C/3.63 V | `sim/closed-loop-psrr` `20261224-193044-632df2cd`, current |
| Supply | 3.3 V ±10% | Swept at 2.97/3.30/3.63 V; PSRR fails at 3.63 V | 8 misses, all at 3.63 V | the current grids above and below |
| Iq | < 50 µA | Pass, 45/45 | 40.41 µA at bcs/125 °C/3.63 V | `sim/closed-loop-iq` `20261224-205122-10ba387a`, current |
| Startup | self-starting, < 1 ms | Pass, 45/45 (schematic) | 200 µs at one point, 100 µs at 44 | `sim/startup-time-to-release` `20261224-210055-d339b3e1`, current |

## Current results on the resized amplifier

**Output reference and endpoint TC.** 45/45 points pass. `vref` is 0.72 to
2.62 mV higher than on the old amplifier at every point. The endpoint TC is
−30.4 to −6.7 ppm/°C. Endpoint TC is not the box-method figure the spec row is
graded on.

**PSRR @ DC.** The eight misses, all at 3.63 V: typ/27 °C 59.93, typ/125 °C
53.37, bcs/27 °C 59.04, bcs/125 °C 52.65, wcs/125 °C 54.23, sf/27 °C 59.70,
sf/125 °C 53.20 and fs/125 °C 53.57 dB. At 2.97 V the same grid reads 74.7 to
97.2 dB. 24 of 45 points clear the 70 dB stretch.

**Iq.** 18.95 to 40.41 µA; 3 of 45 points are under the 20 µA stretch.

**Startup.** 45/45 pass. `wcs`/−40 °C/2.97 V releases at 200 µs; the other 44
points at 100 µs.

## Untrimmed mismatch campaign

N=1,200 at each of six points, trim code 128, seeds `20260909 + draw_index`,
300 s deck timeout. The negative control has zero spread (1.048814 V). None of
the 5,994 converged mismatch draws is outside 0.882–1.218 V. The other 6 timed
out and have no value: bcs/125 °C draws 47, 473, 484, 790, 826 and wcs/125 °C
draw 708.

| Mismatch point | Converged | 3σ/mean | 95% lower bound on sigma-to-spec |
|---|---:|---:|---:|
| nominal | 1200/1200 | 8.81% | 5.2137 |
| bcs, −40 °C | 1200/1200 | 7.66% | 5.9839 |
| bcs, 125 °C | **1195**/1200 | 10.90% | 4.1125 |
| wcs, −40 °C | 1200/1200 | 7.53% | 6.0429 |
| wcs, 125 °C | **1199**/1200 | 10.71% | 4.2622 |

Every lower bound computed from the converged draws is above 3. The yield
report nevertheless grades `insufficient_evidence`, because its limits require
1,200 converged draws per point, and its bounds at the two hot points are
conditional on the draws that converged.
[Campaign record](../../sim/closed-loop-vref-mc/records/20261224-210624-ba3631ae.md),
[yield report](../../sim/closed-loop-vref-mc/records/20261224-210638-ba3631ae-yield-report.json).

## Trimmed line on the resized amplifier

N=300 seeded draws per point, seeds `20260930 + draw_index`, 3.30 V only,
trimmed at 27 °C and verified at −40/27/125 °C, schematic (pre-layout). The
verify code is **not** DR-0011's plain rule: it is `code* + round(3.25 −
0.02·code*)`, which decision record 0019 **proposes** and nobody has ratified.

| Point | Converged | 3σ of max deviation | Failed draws filled at worst | Worst draw | Dies inside ±0.5 % |
|---|---:|---:|---:|---:|---:|
| typ mismatch | 300/300 | 0.890 % | 0.890 % | 1.65 % | 49.3 % |
| bcs mismatch | **297**/300 | 0.942 % | 1.005 % | 1.77 % | 50.8 % |
| wcs mismatch | **299**/300 | 0.911 % | 0.933 % | 1.76 % | 51.5 % |

The four unconverged draws each lost their 125 °C deck to a fleet-side
timeout. The negative control has zero spread and a worst deviation of
0.354 %. With the plain rule on the same resized amplifier
(`20261030-140458-19b1416e`), 3σ is 1.11 to 1.15 %.
[Campaign record](../../sim/closed-loop-vref-trim-mc/records/20261030-162252-3158d1b9.md),
[decision record 0019](../../spec/decision-records/0019-core-resize-and-reaimed-trim.md).

## Stale evidence

None of these ran on the current design.

| Experiment | Record | Why stale |
|---|---|---|
| `sim/trim-coverage` | `20261030-061206-03e62489` | trim coverage ran on the pre-resize amplifier |
| `sim/closed-loop-vref-boxtc-trim` | `20261001-043806-729d889` | box-method TC ran on the pre-resize amplifier (#946) |
| `sim/closed-loop-vref-pvt-boxtc` | `20261116-024010-dc056b4c` | 120-point box-method TC ran on the pre-resize amplifier |
| `sim/closed-loop-startup` | `20261118-082945-3e600d97` | self-start grid ran on the pre-resize amplifier |
| `sim/loop-gain-phase-margin` | `20261003-180919-2addad0` | loop stability ran on the pre-resize amplifier (#946) |
| `sim/closed-loop-psrr-pex` | `20261004-030337-5553d523` | the post-layout PSRR grid predates the current extraction |
| `sim/closed-loop-zout-pex` | `20261004-030338-5553d523` | the post-layout Zout record predates the current extraction |
| `sim/startup-trip-point-pex` | `20260905-033740-fe97115` | the startup trip-point PEX record predates the current extraction |
| `sim/closed-loop-vref-pvt-pex` | `20260905-114438-8abe2aa` | the PEX vref grid predates the current netlist (#275) |
| `sim/closed-loop-vref-pvt-pex-boxtc` | `20260921-195122-77820fc` | the PEX and pre-trim box-method records predate the current netlist (#275) |
| `sim/closed-loop-vref-boxtc-pretrim-aidsfree` | `20261002-125922-d770c09` | solver A/B on the pre-trim core, 2 corners |

Loop stability therefore has no current evidence, and no post-layout bench has
run on the current extraction. The last three PEX rows and the two
`closed-loop-psrr-pex`/`closed-loop-zout-pex` rows also predate the 0.10.9
re-mint of #947, under which the three folded resistors' cards moved from the
bend-blind lengths (`34.55U`, `79.9U`, `1407.86U`) to the bend-aware ones
(`37.224595U`, `82.743243U`, `1410.032973U`), within 0.09 % of their
schematic `l`. That change is a correction of the extracted card, not a
design change, and no PEX bench has been re-run on it.

## Signoff

Under the pinned `klayout-tools==0.10.9` grader (decision record 0018),
item 5 is **unmet** (PSRR
fails, and the temperature-coefficient and trim rows are gaps), item 6 is
**unmet** (`undersized_sample`: the yield report is insufficient; the trimmed
line has no item-6 envelope and remains a gap there),
item 1 is **met** on the existing export audit, and item 8 is **met** for this report.
Items 4 and 11 are also unmet on the LVS mismatch, and the T1 count stays at
5 of 11. Item 8 `met` means the report exists, is current and cites its evidence. It
does not mean the spec rows pass.
[Signoff verdict](../../manifests/sg13g2-bandgap.signoff.json)

## Reproducing the spot-check

```sh
python3 -I measurements/2026-12-26-trim-reaim-characterization-report/spotcheck.py
```

```text
=== current: resized amplifier ===
vref-pvt sch trim-bearing: 45/45 PASS; vref 1.04252..1.05199 V; vs 1.050 V: -0.71%..+0.19%; nominal typ/27C/3.30V 1.04881 V (-0.113%); max settle delta 0 V
vref-pvt sch trim-bearing endpoint TC: 15 groups; -30.4..-6.7 ppm/C; max |TC| 30.4; groups < 50: 15; groups < 20: 3
PSRR@DC sch trim-bearing: 52.655..97.153 dB; >60 dB: 37/45; >70 dB: 24/45; worst at bcs/125C/3.63V
PSRR@DC miss: typ/27C/3.63V 59.93 dB
PSRR@DC miss: typ/125C/3.63V 53.37 dB
PSRR@DC miss: bcs/27C/3.63V 59.04 dB
PSRR@DC miss: bcs/125C/3.63V 52.65 dB
PSRR@DC miss: wcs/125C/3.63V 54.23 dB
PSRR@DC miss: sf/27C/3.63V 59.70 dB
PSRR@DC miss: sf/125C/3.63V 53.20 dB
PSRR@DC miss: fs/125C/3.63V 53.57 dB
Supply grid actually swept by the current records: ['2.97', '3.30', '3.63']
Iq sch trim-bearing: 45/45 PASS; 18.95..40.41 uA; <50 uA: 45/45; <20 uA: 3/45; worst bcs/125C/3.63V; margin to 50 uA 19.2%; max settle delta 0 A
Iq signed grade: 45/45 corners re-derived (avg < 0, samples >= 0, margin = avg - limits.min); limits.min -5e-05 A; binding bcs/3.63V/125C: avg -4.04112e-05 A, margin 9.5888e-06 A, pass; rollup names a smallest-margin corner
startup time-to-release: 45/45 PASS; max 200 us; above 100 us: 1
untrimmed MC typ_mismatch 27C: PASS n_pass 1200/1200, mean 1.050300 V, 3sigma/mean 8.81%
untrimmed MC typ_negctrl 27C: PASS n_pass 1200/1200, mean 1.048814 V, 3sigma/mean 0.00%
untrimmed MC bcs_mismatch -40C: PASS n_pass 1200/1200, mean 1.049064 V, 3sigma/mean 7.66%
untrimmed MC bcs_mismatch 125C: FAIL n_pass 1195/1200, mean 1.045097 V, 3sigma/mean 10.90%
untrimmed MC wcs_mismatch -40C: PASS n_pass 1200/1200, mean 1.051606 V, 3sigma/mean 7.53%
untrimmed MC wcs_mismatch 125C: FAIL n_pass 1199/1200, mean 1.051089 V, 3sigma/mean 10.71%
untrimmed MC mismatch draws: 5994/6000 converged; outside [0.882, 1.218] V: 0
deterministic control: ['1.048814e+00']
item-6 nominal: 1200/1200 converged; 95% lower bound 5.2137; target 3 met=True
item-6 bcs_n40: 1200/1200 converged; 95% lower bound 5.9839; target 3 met=True
item-6 bcs_125: 1195/1200 converged; 95% lower bound 4.1125; target 3 met=True
item-6 wcs_n40: 1200/1200 converged; 95% lower bound 6.0429; target 3 met=True
item-6 wcs_125: 1199/1200 converged; 95% lower bound 4.2622; target 3 met=True
trim-MC nominal: N=300 draws, 300 converged (0 excluded); within +/-0.5% over -40..125C: 49.3%; 3*sigma(max_dev) 0.890%; worst draw 1.65%; seeds 20260930..20261229
trim-MC bcs: N=300 draws, 297 converged (3 excluded); within +/-0.5% over -40..125C: 50.8%; 3*sigma(max_dev) 0.942%; worst draw 1.77%; seeds 20260930..20261229
trim-MC wcs: N=300 draws, 299 converged (1 excluded); within +/-0.5% over -40..125C: 51.5%; 3*sigma(max_dev) 0.911%; worst draw 1.76%; seeds 20260930..20261229
trim-MC negctrl: N=300 draws, 300 converged (0 excluded); within +/-0.5% over -40..125C: 100.0%; 3*sigma(max_dev) 0.000%; worst draw 0.35%; seeds 20260930..20261229
trim-MC digest typ_mismatch: status FAIL, n_pass 300/300, frac_within_0p5 49.33%, 3sigma 0.890%
trim-MC digest typ_negctrl: status PASS, n_pass 300/300, frac_within_0p5 100.00%, 3sigma 0.000%
trim-MC digest bcs_mismatch: status FAIL, n_pass 297/300, frac_within_0p5 50.84%, 3sigma 0.942%
trim-MC digest wcs_mismatch: status FAIL, n_pass 299/300, frac_within_0p5 51.51%, 3sigma 0.911%
trim-MC nominal at the 27C trim point: max |dev_27c| 0.527%; draws with |dev_27c|<=0.5%: 297/300
item-5 envelope output-reference-nominal: pass; limits {'min': 0.882, 'max': 1.218}; worst 1.04252 at bcs/3.63V/125C (margin 0.16052); corners 45/45 pass
item-5 envelope psrr-dc: fail; limits {'max': 0.001}; worst 0.00232949 at bcs/3.63V/125C (margin -0.00132949); corners 37/45 pass
item-5 envelope iq: pass; limits {'min': -5e-05}; worst -4.04112e-05 at bcs/3.63V/125C (margin 9.5888e-06); corners 45/45 pass
item-5 envelope startup: pass; limits {'min': -5e-08, 'max': 5e-08}; worst 1.82995e-10 at bcs/3.63V/125C (margin 4.9817e-08); corners 45/45 pass
=== STALE: pre-resize amplifier or superseded extraction ===
psrr-pex vref_op (PEX trim-bearing, 27C/DC op only): 45/45 PASS; vref_op 1.03894..1.04950 V
PSRR@DC PEX trim-bearing: 60.001..99.507 dB; >60 dB: 45/45; >70 dB: 10/45; worst 60.0013 dB at bcs/125C/3.63V
PSRR@DC PEX trim-bearing, 2nd/3rd worst: 60.336, 60.502 dB
PSRR above-DC min (PEX trim-bearing): psrr_min_db 5.69..6.59 dB (HF notch, not the DC row)
startup sch trim-bearing: 45/45 PASS
startup time-to-release sch trim-bearing: 45/45 PASS; release_time_us values ['1.000000e+02', '2.000000e+02']; max 200 us (ladder step 100 us)
startup trip point PEX (2026-09-05): 45/45 PASS
trim-coverage: 15/15 groups PASS; range up +29.22..+29.72%, down -29.63..-30.12% (worst-case +29.22/-29.63); LSB 0.2309..0.2347 %/step; worst binary-weight deviation 0.2937%; monotonic in 15/15
trim-coverage points: 169/169 PASS
box TC trim-bearing, code 128: 15 groups; 20.2..38.6 ppm/C; < 20: 0; < 50: 15
box TC trim-bearing, code 128 worst: bcs_code128/3.63V 38.610
box TC trim-bearing, codes 127..129: 45 groups; 15.5..45.7 ppm/C; < 50: 45/45; < 20: 3/45
box TC trim-bearing worst near-band: bcs_code127/3.63V 45.695 (n_pass 8/8)
box TC groups with excluded points: 20 of 45 near-band groups have n_pass<n_grid (fs_code127/2.97V:7/8, fs_code127/3.30V:6/8, fs_code127/3.63V:7/8, fs_code128/2.97V:7/8, fs_code128/3.30V:7/8, fs_code129/2.97V:7/8, fs_code129/3.30V:7/8, fs_code129/3.63V:7/8, sf_code127/2.97V:7/8, sf_code127/3.30V:7/8, sf_code128/2.97V:7/8, sf_code128/3.30V:7/8, sf_code128/3.63V:7/8, sf_code129/2.97V:7/8, sf_code129/3.63V:7/8, typ_code128/2.97V:7/8, typ_code128/3.30V:7/8, typ_code128/3.63V:7/8, typ_code129/2.97V:7/8, typ_code129/3.30V:7/8)
box TC complete groups only: 25 groups; max 45.695
box-TC grid sch trim-bearing: 120/120 PASS; vref 1.04060..1.05052 V; vs 1.050 V: -0.90%..+0.05%; nominal typ/27C/3.30V 1.04728 V (-0.259%); max settle delta 1e-05 V
box TC trim-bearing 120-point grid, code 128: 15 groups, complete: 15/15; 20.20..38.62 ppm/C; < 20: 0; < 50: 15; worst 38.62 at bcs/3.63V
box TC trim-bearing 120-point grid endpoint TC: 15 groups; -37.3..-14.1 ppm/C; max |TC| 37.3
box TC trim-bearing 120-point grid extrema: vmin at 125 C in 15/15 groups; vmax at -20 C (bcs), 0 C (fs/sf/typ), 27 C (wcs)
PEX pre-trim endpoint TC (STALE): -17.6..15.5 ppm/C over 15 groups
sch pre-trim box TC (STALE): 15 groups; max 19.8 ppm/C at wcs/3.30V (n_pass 8/8)
PEX pre-trim box TC (STALE): 15 groups; max 20.1 ppm/C at bcs/3.63V (n_pass 8/8)
pre-trim aids-free A/B: 4 groups; header ['corner_label', 'vdd_v', 'n_pass', 'n_grid', 'vmin_v', 'vmin_temp_c']
    {'corner_label': 'bcs_aided', 'vdd_v': '3.63', 'n_pass': '2', 'n_grid': '2', 'vmin_v': '1.0433', 'vmin_temp_c': '125', 'vmax_v': '1.0464', 'vmax_temp_c': '0', 'vref_27c_v': '', 'box_tc_ppm_per_c': ''}
    {'corner_label': 'bcs_aidsfree', 'vdd_v': '3.63', 'n_pass': '8', 'n_grid': '8', 'vmin_v': '1.0411', 'vmin_temp_c': '125', 'vmax_v': '1.0443', 'vmax_temp_c': '0', 'vref_27c_v': '1.0442', 'box_tc_ppm_per_c': '18.515'}
    {'corner_label': 'typ_aided', 'vdd_v': '3.63', 'n_pass': '1', 'n_grid': '1', 'vmin_v': '1.048', 'vmin_temp_c': '125', 'vmax_v': '1.048', 'vmax_temp_c': '125', 'vref_27c_v': '', 'box_tc_ppm_per_c': ''}
    {'corner_label': 'typ_aidsfree', 'vdd_v': '3.63', 'n_pass': '8', 'n_grid': '8', 'vmin_v': '1.0456', 'vmin_temp_c': '125', 'vmax_v': '1.0474', 'vmax_temp_c': '27', 'vref_27c_v': '1.0474', 'box_tc_ppm_per_c': '10.705'}
loop-gain (supplementary, not a spec row): 45/45 PASS, 45 quality=ok rows
loop-gain phase margin: 45 rows with a crossover; min 83.5 deg
```
