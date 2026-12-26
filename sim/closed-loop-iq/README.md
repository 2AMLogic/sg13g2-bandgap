# closed-loop-iq

Closed-loop **quiescent supply current (Iq)** characterization (issue #95,
follow-on to #58/#86/#88). Co-simulates `design/bandgap_core.sch` +
`design/bandgap_amp.sch` + `design/bandgap_startup.sch`
(`design/netlist/bandgap_core.spice` + `design/netlist/bandgap_amp.spice`
+ `design/netlist/bandgap_startup.spice`) in **one netlist**, wired exactly
as `design/bandgap_top.sch` specifies — the identical co-simulated topology
[`../closed-loop-startup/`](../closed-loop-startup/README.md) and
[`../closed-loop-vref-pvt/`](../closed-loop-vref-pvt/README.md) already use.
Those experiments' own claims are "does the assembled block start and close
the loop" (`closed-loop-startup`, 45/45 PASS) and "what DC value does `vref`
settle to" (`closed-loop-vref-pvt`, 45/45 PASS). This experiment's claim is
different again: **how much total current does the assembled block draw
from `vdd`, once settled, across the full PVT grid** — the last of the two
`spec/porting-plan.md` §6 draft-table rows (`vref`/TC, PSRR, supply, Iq,
startup — area is the only remaining gap, and is a layout-geometry metric,
out of `sim/`-testbench scope) with no `sim/` testbench coverage at all.

(That area gap is now covered outside `sim/`, exactly where this paragraph
says it belongs: see
[`measurements/2026-09-layout-area/`](../../measurements/2026-09-layout-area/README.md),
a reproducible `klt stats` measurement of every committed
`layout/<cell>/<cell>.gds`. It remains out of `sim/`-testbench scope — this
sentence is unchanged in substance, only cross-referenced.)

## Trim-bearing DUT refresh (issue #264)

**DUT.** The core netlist this bench inlines device-for-device is now
#229's trim-bearing `design/netlist/bandgap_core.spice`: `XR1` is segmented
to its `l=37.2u` base into node `tn0`, and the 255-unit binary-weighted
`bandgap_trim` ladder continues `tn0 -> cb3` (see
[`../../design/bandgap_trim_network.md`](../../design/bandgap_trim_network.md)).
The ladder subcircuit is copied into the template device-for-device with its
subcircuit-local `.param trim_code` pinned to the schematic default **128**;
there is no trim-code axis here — the code-swept benches are
[`../trim-coverage/`](../trim-coverage/README.md),
[`../closed-loop-vref-trim-mc/`](../closed-loop-vref-trim-mc/README.md) and
[`../closed-loop-vref-boxtc-trim/`](../closed-loop-vref-boxtc-trim/README.md).
At code 128 the ladder reproduces the pre-trim 511 µm summing resistor to
within 12 Ω of its measured 66.06 kΩ (0.018%, measured in
[`../core-open-loop-bias/`](../core-open-loop-bias/README.md)'s own refresh).

**Solver options — the aids are dropped, and for this bench that matters
twice over.** `rshunt=1e9` / `gmin=1e-9`, this bench's pre-trim convergence
aids, are **dropped**; `reltol=5e-3` + `tran 50n` (#149's timestep-stiffness
pair) are kept. Same deliberate deviation, same reason as
[`../closed-loop-vref-boxtc-trim/README.md`](../closed-loop-vref-boxtc-trim/README.md)
§"Solver options": the ladder adds 254 interior series nodes, and at
1 GΩ ‖ 1 nS each the aids leak a measured ~0.55 µA out of the output branch.
**On a quiescent-current bench a leak is not just an accuracy artifact — it
is the measurand**: a ~0.55 µA spurious shunt current is ~2% of this design's
whole ~28 µA Iq, and `.options rshunt` shunts every node in the circuit, so
an aids-bearing Iq number against a 700-node DUT would be measuring the
solver as much as the circuit. The honest cost of dropping them: the
convergence duty they carried through the early sub-1 V ramp instant now
rests on `reltol`/`tran` alone, so a point that does not converge is reported
as a FAIL point and never silently re-aided (this run: 45/45 PASS). The
template also carries the resident-vector `save` card the trim benches carry,
without which ngspice's default all-nodes × all-timesteps batch allocation
over this bench's 3 ms window trips its own startup memory check at ~700
nodes.

**What moved** — record `20261001-092257-4fe07ea` (trim-bearing, aids-free)
vs the superseded `20260830-133900-d83f7c4` (pre-trim, aids-bearing),
45/45 PASS both:

| quantity | pre-trim + aids | trim-bearing, code 128, aids-free |
|---|---|---|
| `iq_avg_a` @ `typ`/27 °C/3.30 V | 28.409 µA | **28.068 µA** (−0.34 µA, −1.2%) |
| `iq_avg_a` grid band | 19.877–42.163 µA | 19.577–41.777 µA |
| `iq_settle_delta_a` | 0 at all 45 points | 0 at all 45 points |
| `i_mkfb_a` band | 2.09–3.11 nA | 2.3 fA–183 pA |
| `dvsns_v` band | 1e−06–3.59e−04 V | 2.42e−04–6.46e−04 V |

Iq comes in **lower** across the whole grid, by roughly the 0.3–0.4 µA the
aids were adding — i.e. the trim ladder does not add quiescent current
(its 255 series segments carry the same single output-branch current the
monolithic `XR1` carried, and its strap devices are 1 mΩ/1 TΩ series
elements, not current paths). Every point stays below
`spec/porting-plan.md` §6's `< 50 µA` target, which this historical record
reports as context. The 19.98–42.37 µA band quoted in §"Historical results"
below comes from the first, pre-trim record.

## What this testbench claims, and what it does not

It claims: across the full temperature x supply x
HBT/MOS/resistor-process-corner PVT grid, through the real closed loop (no
ideal current-source/fixture standing in for the amplifier or the mirror
bias — the same "no fixture stands in for the servo loop" property
`../closed-loop-startup/README.md` established), the assembled block draws a
real, steady total current from `vdd`: confirmed by measuring `i(Vvdd)` at
two separated time points (`t=2ms` and `t=3ms`) and requiring
`|i(Vvdd)(3ms)-i(Vvdd)(2ms)| <= 100 nA` before trusting the reading — a
genuine settled quiescent current, not a still-slewing transient snapshot.
The headline measurement, `iq_avg_a`, is the signed average of `i(Vvdd)`
over the same `[2ms, 3ms]` window. It is negative while the supply delivers
current and ships with the sign `klt sim` graded it with. The two samples,
`iq_2ms_a` and `iq_3ms_a`, are reported as magnitudes; for a constant
current each equals the absolute value of the average.

`Vvdd` is not an added fixture — it is the same transient supply-ramp source
`../closed-loop-startup/` and `../closed-loop-vref-pvt/` already drive the
circuit with; this experiment simply reads the current it already carries
(`i(Vvdd)`), the same way `../closed-loop-startup/`'s own `Vmkfb` ammeter
reads a current without adding a new device to the circuit under test.

**Since issue #629 it does claim conformance — graded by the run itself.**
The spec table is ratified (`spec/decision-records/0007`; the `< 50 µA` Iq
row included), and the request template carries that bound as a limit on
`iq_avg_a` (`min` −5e-5 A, `spec_row iq`), so the run's own report grades
the row and the committed `records/<record-id>-report.json` is the citable
T1 item-5 envelope. The current envelope,
`records/20261127-000000-b092b294-report.json`, passes 45/45. Its rollup
names bcs/125 °C/3.63 V as the binding corner, with the signed average
−41.7771 µA and a margin of 8.2229 µA — the binding average minus the
lower limit, 16.4 % of 50 µA. See `records/<record-id>.csv` for the full
per-point table.

It also does not claim anything about loop stability/phase margin (see
[`../loop-gain-phase-margin/`](../loop-gain-phase-margin/README.md)),
PSRR (see [`../closed-loop-psrr/`](../closed-loop-psrr/README.md)),
`vref`/TC (see [`../closed-loop-vref-pvt/`](../closed-loop-vref-pvt/README.md)),
or offset/mismatch (see
[`../closed-loop-offset/`](../closed-loop-offset/README.md)).

## Why the same topology as `closed-loop-startup`/`closed-loop-vref-pvt`, and what's different

Reusing the proven co-simulated netlist (rather than inventing a different
bring-up path) is deliberate: `../closed-loop-startup/` already found and
fixed the numerical convergence problem this topology's `vdd` ramp hits at a
handful of PVT corners (see its own README "A real numerical finding"
section), and reusing its exact `rshunt=1e9 gmin=1e-9` aids here means this
experiment inherits that fix rather than rediscovering it. The only
differences from `../closed-loop-vref-pvt/`'s own template:

1. **The headline measurement is `i(Vvdd)`, not `v(vref)`** — this
   experiment adds `i_vdd_2ms`/`i_vdd_3ms`/`i_vdd_avg` measurements and
   drops the `v_vref_2ms`/`v_vref_3ms` ones (already covered by
   `../closed-loop-vref-pvt/`, out of this experiment's own scope).
2. **The settledness tolerance is expressed in amps, not volts**
   (`SETTLE_TOL_A = 100 nA` vs. `../closed-loop-vref-pvt/`'s
   `SETTLE_TOL_V = 1 mV`) — same discipline, different unit, chosen relative
   to this design's own measured Iq scale (tens of µA — 100 nA is well under
   1% of the smallest measured point).
3. **Iq sign convention.** `Vvdd` is an independent voltage source, so
   ngspice's passive sign convention reports `i(Vvdd)` negative while it
   delivers (rather than absorbs) current to the circuit. Records through
   `20261122-181711-c5b84561` report all three currents as magnitudes.
   Since #648 the report keeps `iq_avg_a` signed, as `klt sim` graded it
   against its limit, so its margin is `iq_avg_a - limits.min`; `iq_2ms_a`
   and `iq_3ms_a` carry no limit and are still reported as magnitudes.

Every other convention (device-for-device netlist copy, corner-label
vocabulary, `rshunt`/`gmin` convergence aids, `vdd` ramp shape, evidence-
record shape) is unchanged from `../closed-loop-vref-pvt/` — see that
experiment's and `../closed-loop-startup/`'s READMEs for the full account of
anything not repeated here.

## Pass/fail criteria

A point is `PASS` only if, at the end of the transient (`t=3ms`):

1. **Startup released**: `v(det) <= 0.2*vdd` and `|i(XMKFB)| <= 50 nA` — the
   same criteria `../closed-loop-startup/README.md` and
   `../closed-loop-vref-pvt/README.md` use (re-evaluated here at `t=3ms`).
2. **Loop closed**: `|sns1 - sns2| <= 20 mV` — same tolerance and rationale
   as `../closed-loop-startup/README.md`.
3. **Not railed**: `fb` sits strictly inside `(vss, vdd)`, at least 0.05 V
   from either rail — same criterion as `../closed-loop-startup/README.md`.
4. **Settled** (new to this experiment): `|i(Vvdd)(3ms) - i(Vvdd)(2ms)| <=
   100 nA` — confirms the reported Iq is a genuine settled quiescent value,
   not a still-slewing transient snapshot.

`ngspice` exiting non-zero, a model-load error, or any `.measure` coming
back empty also fails the point, same convention as every other testbench
in this tree.

## Corner coverage

Same corner-label vocabulary and section pairing as
[`../core-open-loop-bias/`](../core-open-loop-bias/README.md) and
[`../closed-loop-startup/`](../closed-loop-startup/README.md):

| label | `cornerHBT.lib` | `cornerMOShv.lib` | `cornerRES.lib` |
|-------|-----------------|-------------------|-----------------|
| `typ` | `hbt_typ`       | `mos_tt`          | `res_typ`       |
| `bcs` | `hbt_bcs`       | `mos_ff`          | `res_bcs`       |
| `wcs` | `hbt_wcs`       | `mos_ss`          | `res_wcs`       |
| `sf`  | `hbt_typ`       | `mos_sf`          | `res_typ`       |
| `fs`  | `hbt_typ`       | `mos_fs`          | `res_typ`       |

x temperature `{-40, 27, 125} °C` x supply `{2.97, 3.30, 3.63} V` = 45
points.

## Historical results (record `20260826-152134-9b7a6de`)

45/45 points PASS. Across all 45 points, the settled quiescent Iq
(`iq_avg_a`) ranges **19.98-42.37 µA**, rising with temperature (as expected
for a `VBE`-referenced bias network: the core's diode-connected `npn13G2`
legs draw more current as `VBE` and device characteristics shift with
temperature) and with supply (as expected for any resistively/mirror-set
bias current with finite output impedance). Every point settled exactly
(`iq_settle_delta_a` reads `0` at ngspice's own six significant figures for
every corner in this run — the `vdd` ramp is fully held flat from `200us` to
`3ms`, so nothing is still slewing by `2ms` already, matching
`../closed-loop-vref-pvt/`'s own independent finding for `vref`). As noted
above, this range happens to sit below `spec/porting-plan.md` §6's draft
`< 50 µA` target at every point in this run — offered as context, not as a
pass/fail claim (see "What this testbench claims" above).

## Results (record `20261127-000000-b092b294`)

The first record minted with the #648 generator. Until #646 the enrichment
pass rewrote `iq_avg_a` to a magnitude after `klt sim` had graded the limit
on the signed value, so the committed envelope paired `limits.min = -5e-5 A`
with `worst_case.value = +4.17771e-05 A` and a stored margin of 8.2229e-06 A
that those two do not re-derive (4.17771e-05 minus −5e-5 is 9.17771e-05).
This record ships the grade exactly as `klt sim` computed it.

45/45 points PASS over the same 45 (process, supply, temperature) triples
as every earlier record. Recomputed from the two CSVs, the grid is identical
to `20261122-181711-c5b84561` in every cell except the sign of `iq_avg_a`
(45 rows x 17 columns; the sign flips in all 45 rows and nothing else moves,
`i_mkfb_a` included). `|iq_avg_a|` still ranges 19.577-41.777 µA, with
2/45 points under the 20 µA stretch (wcs/-40 °C at 2.97 V and 3.30 V), and
`iq_settle_delta_a` reads 0 at all 45 points.

The signed grade, read from the committed report at all 45 corners:

- `iq_avg_a` is negative at every corner — ngspice's own sign for
  `i(Vvdd)`, visible in the stored logs' `.meas` lines — and `iq_2ms_a` /
  `iq_3ms_a` are nonnegative, each equal to `|iq_avg_a|` at six significant
  figures.
- The rollup carries `limits.min = -5e-5 A`. At every corner
  `iq_avg_a - limits.min` equals the stored margin; every margin is positive
  and every recorded status is `pass`.
- The binding corner is bcs/3.63 V/125 °C: signed value −4.17771e-05 A
  against the −5e-5 A lower limit, margin 8.2229e-06 A, status `pass`. It
  holds the grid's smallest margin and is the corner the rollup's
  `worst_case` names.

The run was one `klt sim --batch-set` of the 15 requests with 2 in flight
(`PEX_BATCH_MAX_IN_FLIGHT=2`, the November 22 record's dispatch): 45 fleet
jobs on spot instances, ngspice 47, 77-131 s elapsed per job, submitted
2026-11-26T23:36:42Z and complete by 23:57:49Z. 72 of the 90 stored objects
are byte-identical to the November 22 run's; the other 18 are ngspice logs
whose early-ramp `OSDI(debug)` warnings interleave in a different order.
The 39 recovered `singular_matrix` warnings fall on the same corners and
nodes as on November 22. `klt sim` warned that the request's conservative
serial job bound (`timeout_s` 1800 s x 3 units) exceeds the fleet's 3600 s
job ceiling; no job ran longer than 131 s. The current characterization
report's `spotcheck.py` re-derives the signed grade from the committed
report on every CI run.

## Re-run on the resized amplifier (issue #957)

Record `records/20261224-205122-10ba387a.md` (T1 item 5) re-runs this bench
with `XMN1`-`XMN4` at `w=40u l=4u` (`design/netlist/bandgap_amp.spice`,
PR #948; the replaced record `records/20261127-000000-b092b294.md` read
`w=10u l=1u`). Same request, corners, limits and solve options; 45 fleet
jobs (15 requests, 3 shards each) through `run_klt_sim.sh --batch`.

**45/45 PASS**, as in the replaced record, and `iq_avg_a` is negative at
every corner. The resized amplifier draws less: `|iq_avg_a|` reads
**18.95-40.41 µA** against 19.58-41.78 µA, a drop of 0.63-1.39 µA
(2.0-5.5 %) at every point. The worst margin to the −5e-5 A limit improves
from 16.4 % to 19.2 % (binding corner still bcs/3.63 V/125 °C at
−4.04112e-05 A). Against the 20 µA stretch, 3/45 points sit under it
(`wcs`/−40 °C at 2.97, 3.30 and 3.63 V; 19.58 µA was the lowest before,
18.95 µA now) where the replaced record had 2/45. `fb_v` moved −0.21 to
−0.78 mV and `dvsns_v` reads 0.107-0.361 mV against 0.242-0.646 mV.
`iq_settle_delta_a` is 0 at all 45 points. Reported as graded; no limit,
target or design value changed here.

## Running

```bash
export PDK_ROOT=/path/to/ihp-open-pdk
export PDK=ihp-sg13g2
sim/tools/build-osdi.sh              # one-time: build the OSDI models
sim/closed-loop-iq/run_klt_sim.sh --sanity    # one local typ/27C/3.30V corner vs the newest record
sim/closed-loop-iq/run_klt_sim.sh --batch     # the 45-point grid via `klt sim` on the batch fleet
sim/closed-loop-iq/run_klt_sim.sh --record    # mint records/ from the enriched report
```

`run_klt_sim.sh` is the cold-start path (issue #414, on the harness described in
`sim/harness/README.md`; it follows `../closed-loop-vref-pvt-boxtc/run_klt_sim.sh`).
`--sanity` is a single local corner and must land on the newest committed
record's `|iq_avg_a|` 2.70939e-05 A and `fb_v` 2.49638 V (the typ/27 °C/3.30 V
row of `records/20261224-205122-10ba387a`, re-stamped on the resized amplifier
in #957; through `records/20261127-000000-b092b294` they were 2.80682e-05 A /
2.49682 V, tolerances unchanged); `--batch` runs that gate first, then submits the grid as 15
requests (5 processes x 3 supplies, 3 temperatures each) and records the batch
job ids in the report's `environment.remote`; a partial grid is refused by the
shard merger and cannot be recorded. The DUT is the schematic, carried in
`testbench/*.body.spice.tmpl`; the request, record spec and the verdict pass
(`sim/harness/enrich_supply_bench_report.py`) are alongside. On a dispatch
host a multi-corner grid must go through `--batch`: `run_pvt_sweep.sh` (removed in #438) was deleted in #438 (recoverable from git history); there is no local grid runner.

See `sim/README.md` for the append-only `records/`/`corners/`/
`netlist-snapshots/` convention every experiment in this tree follows.

## Solve time under KLU (issues #489/#518; re-timed 2026-11-18, adopted)

Issue #469 adopted the KLU direct linear solver on
[`../closed-loop-vref-pvt-boxtc/`](../closed-loop-vref-pvt-boxtc/README.md)
after a measured 17× hot-corner win there (3643 s → 211 s on
typ/100 °C/2.97 V), and #488 then had to carve this bench's body out of the
cross-bench solver-options claim. #489 timed both corners under each solver
(its 2026-11-15 single-run table — sanity 133.9 s SPARSE / 168.8 s KLU, hot
249.6 s / 153.7 s, answers identical at 6 significant figures) and, because
those walls were taken one-run-per-setting on a contended dispatch host
during PR #501's review (load average 43–63 on 16 cores; an identical
re-run of the 133.9 s cell did not finish inside a 900 s cap), drew no
solver attribution from them and adopted nothing — every wall in that table
was disclaimed by its own README text. #518 closed the question with a
proper re-time, on the host class the 2026-11-17 operator ruling approved:
**one repo-script batch job on one dedicated sim-image fleet instance**
(m7i.4xlarge, 16 vCPU), every cell serial, 5–6 repeats per cell, each run's
solver confirmed from that run's own `Using … Direct Linear Solver` log
line and its answers checked against the committed CSV at 6 significant
figures. Method, caveats and per-run raw evidence:
[`../../measurements/2026-11-klu-retime/`](../../measurements/2026-11-klu-retime/README.md).

Engine wall, s (min / median / max of 5–6 serial repeats on that instance):

| corner | SPARSE 1.3 (default) | KLU | Δ(min) | verdict |
|---|---|---|---:|---|
| typ / 27 °C / 3.30 V (sanity) | 79.0 / 86.2 / 95.6 | 76.0 / 88.8 / 90.0 | 3.0 | not resolved (spread 16.6 / 14.0 > Δ) |
| typ / 125 °C / 2.97 V (hot) | 107.2 / 116.2 / 119.7 | 74.6 / 86.6 / 87.4 | 32.6 | **resolved: KLU wins, 1.44× (min), 1.34× (median)** |

Answer preservation: every run of the re-time landed on the committed
anchors at 6 significant figures (`fb_v` 2.49682 / 2.22558, `iq_avg_a`
2.80682e-05 / 3.62959e-05), and the `singular matrix` recovery diagnostic
the hot corner is known for occurred under both solvers (one warning per
hot-corner run, recovered, though on different internal trim nodes —
SPARSE flags `xxtrim.t231` and `xxtrim.t240`, KLU flags `xxtrim.t252` —
and under KLU only the 27 °C sanity corner emits one such warning per run
too, at `xxtrim.t254`, 10/10 runs across both benches, recovered; every
affected run grades `pass`). Run-to-run
spread on the fleet instance was itself ~10–20 % (see the measurement
README's caveats: the image's own execution environment, applied
identically to both solvers on interleaved passes), so only deltas that
exceed the spread — never absolute seconds — carry the verdict.

**Verdict: adopted (#518).** The hot corner's win is resolved with Δ ≫
spread, the 27 °C corner shows no resolved difference either way, and KLU
is answer-preserving — so the body template now pins
`.options reltol=5e-3 klu`, #488's cross-bench carve-out is reverted (all
three closed-loop supply benches pin KLU), and the committed grid was
re-run under the adopted deck through this bench's `run_klt_sim.sh`:
record `20261118-072122-3e600d97` marks 45/45 points PASS with every value
identical to `20261001-092257-4fe07ea` at 6 significant figures (the one
wiggling column is `i_mkfb_a`, a ~1e-15…1e-13 A noise-floor current: 33/45
points move by up to ~1.6% relative — no verdict reads it).
`timeout_s` stays 1800: no corner approached it under either solver.
