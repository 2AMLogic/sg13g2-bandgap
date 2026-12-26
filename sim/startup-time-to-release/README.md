# startup-time-to-release

A direct follow-up to [`../closed-loop-startup/`](../closed-loop-startup/README.md),
filed against issue #4's T1 checklist item 5 ("Full PVT corner simulation vs
a ratified spec"). PR #128's EE-key review (the still-open spec-ratification
PR, #125) found that while `closed-loop-startup`, `closed-loop-vref-pvt` and
`closed-loop-iq` all prove the assembled block self-starts and settles across
the full PVT grid, **no committed testbench in this tree reports an explicit
time-to-release figure** to compare directly against the
"Startup: self-starting, < 1 ms" spec row (since ratified,
`spec/decision-records/0007`) — every prior testbench only checks the release
criteria
at one or two fixed checkpoints (`t=20us`/`t=2ms`), never asks "how fast".
This experiment is that missing measurement — and since issue #629 it is the
Startup row's T1 item-5 citation: the request carries the mkfb release
criterion at the spec's own 1 ms deadline as a limit on `i_mkfb_1000u_a`
(±50 nA, `spec_row startup`), so the run's own report anchors the < 1 ms
bound and the committed `records/<record-id>-report.json` is the citable
envelope (currently passing 45/45, worst 0.183 nA at bcs/125 °C/3.63 V,
every corner released by the first 100 µs checkpoint).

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

**Solver options — the aids are dropped.** `rshunt=1e9` / `gmin=1e-9`, this
bench's pre-trim convergence aids, are **dropped**; `reltol=5e-3` + `tran 50n`
(#149's timestep-stiffness pair) are kept. Same deliberate deviation, same
reason as
[`../closed-loop-vref-boxtc-trim/README.md`](../closed-loop-vref-boxtc-trim/README.md)
§"Solver options": the aids assume a handful of high-impedance nodes, the
ladder adds 254 interior series ones, and at 1 GΩ ‖ 1 nS each they leak a
measured ~0.55 µA out of the output branch (a 37 mV settled-`vref` artifact at
code 128/typ/27 °C). The convergence duty they carried through the early
sub-1 V ramp instant now rests on `reltol`/`tran` alone, so a point that does
not converge is reported as a FAIL point and never silently re-aided (this
run: 45/45 PASS). The template also carries the resident-vector `save` card
the trim benches carry — with the ladder inlined the node count goes ~40 →
~700 and ngspice's default all-nodes × all-timesteps batch allocation trips
its own startup memory check; every `.meas` card here names a saved vector.

**What moved** — record `20261001-085905-e5507b2` (trim-bearing, aids-free)
vs the superseded `20260904-184431-6fa83b4` (pre-trim, aids-bearing),
45/45 PASS both:

| quantity | pre-trim + aids | trim-bearing, code 128, aids-free |
|---|---|---|
| `release_time_us` | **100 µs at all 45 points** | **100 µs at all 45 points** |
| `det_2000u_v` band | 0.00257–0.1066 V | 0.00257–0.1080 V |
| `i_mkfb_2000u_a` band | 2.09–3.11 nA | 2.4 fA–183 pA |
| `fb_2000u_v` band | 2.08775–2.92639 V | 2.08839–2.92711 V |
| `dvsns_2000u_v` band | 1e−06–3.59e−04 V | 2.42e−04–6.46e−04 V |

**The headline claim is bit-for-bit unchanged**: the startup path still
releases by the 100 µs checkpoint at every point of the grid, with the same
suffix-of-PASS verdict string. The only column that moves by more than its
last digits is `i_mkfb_2000u_a`, and it moves *down* — the nA-scale floor in
the pre-trim column was the `rshunt` leak itself, not startup-path current,
and both columns are far inside the 50 nA release criterion. `dvsns` stays
1.5 orders of magnitude inside the 20 mV loop-closure tolerance.

## What this testbench claims, and what it does not

It claims: co-simulating `design/bandgap_core.sch` + `design/bandgap_amp.sch`
+ `design/bandgap_startup.sch` in one netlist (the identical DUT/fixture set
[`../closed-loop-startup/`](../closed-loop-startup/README.md) uses — see that
README for the full device inventory, not repeated here), sampled at a fixed
100us-resolution checkpoint ladder from `t=100us` to `t=1ms` (plus a coarser
`t=2ms` cross-check point), the earliest time at which the full closed-loop
release criteria (see "Pass/fail criteria" below) hold *and keep holding*
through the end of the simulated window, across the full temperature x
supply x HBT/MOS/resistor-process-corner PVT grid.

It does **not** claim conformance to the draft `< 1 ms` spec row — that row
is not ratified (#125), and per `CLAUDE.md`/`spec/README.md` this repo does
not compare evidence against an unratified number as if it were a pass/fail
gate. It reports the measured `release_time_us` per corner as data; anyone
evaluating it against the draft target (or the eventual ratified one) does
so downstream of this record, not inside it. It also inherits every scope
limit `closed-loop-startup` already documents (no AC/stability claim, no
Monte Carlo/mismatch claim, no PSRR/accuracy/Iq claim).

## Why fixed-time checkpoints, not a `WHEN`/crossing-search `.measure`

The obvious first design was a single `meas tran t_release WHEN v(det)=<thresh>
FALL=1` (find the time `det` falls through the release threshold). **Tried
first, and rejected — confirmed by direct test, not assumed**: at several PVT
corners, most visibly the design's own `typ`/27C/3.30V nominal point, `det`
and `i(XMKFB)` never rise above their release thresholds *at all* during the
`vdd` ramp (`det` peaks at ~0.48 V against the 0.66 V threshold at that
corner; `i(XMKFB)` peaks at ~4.3 nA against the 50 nA threshold — both well
inside the "already released" region for the entire simulated window). A
`FALL=1` search finds no crossing to report and fails with `measure ...
when(WHEN) : out of interval`; under `set -euo pipefail`-hardened error
handling that is recoverable per-point, but it means "released essentially
immediately" and "the testbench is broken" are indistinguishable from a bare
crossing-search failure alone. Fixed-time `AT=` sampling (`meas tran x find
v(y) at=<t>`, the same form every other testbench in this tree already uses
for its early/final checkpoints) has no such failure mode — it always
succeeds unless the transient itself did not converge that far — so this
testbench's `.control` block samples a ladder of `AT=` points instead. The
legacy `testbench/tb_startup_time_to_release.spice.tmpl`'s header carried the
same account (removed in #896; recoverable from git history).

**Practical consequence**: resolution is bucketed to the ladder's own 100us
step below 1ms, not an exact crossing instant. A reported `release_time_us`
of e.g. `100` means "already released by the first checkpoint, and stayed
released" — it does not mean release happened at exactly `t=100us`; it could
have been anywhere in `[0, 100us]` (or earlier still, during the `vdd` ramp
itself, which runs `0->200us`). This is a real, disclosed resolution limit,
not a hidden one — every citation of this experiment's numbers should carry
this caveat.

## `release_time_us` definition — a suffix-of-PASS rule, not "first PASS anywhere"

Each checkpoint (`100u, 200u, ..., 1000u, 2000u`) gets its own
`pvt_closed_loop_verdict()` evaluation (the same three-criteria check
`../closed-loop-startup/` uses, from `sim/lib/pvt_verdict_common.sh`) —
startup released, loop closed, not railed. `release_time_us` is the
**earliest checkpoint such that it and every later checkpoint through
`2000u` all PASS** — not merely the first checkpoint that happens to PASS.
This guards against misreporting a corner that transiently satisfies the
release criteria (e.g. a brief overshoot through the threshold band during
loop settling) and then regresses before genuinely settling. A corner whose
release criteria never reach that stable suffix within the 2ms simulated
window reports `NOT_RELEASED` and fails the point outright — same
`ngspice` non-convergence / model-load-error / missing-measurement failure
modes every other testbench in this tree uses, plus this one.

## Pass/fail criteria

A point is `PASS` only if `release_time_us` is found (a real value on the
checkpoint ladder, per the suffix-of-PASS rule above) within the 2ms
simulated window. The per-checkpoint release criteria are identical to
[`../closed-loop-startup/README.md`](../closed-loop-startup/README.md)'s own
"Pass/fail criteria" section (`v(det) <= 0.2*vdd` and `|i(XMKFB)| <= 50 nA`;
`|sns1-sns2| <= 20 mV`; `fb` at least `0.05 V` from either rail) — not
repeated here.

## Corner coverage

Identical grid to every other closed-loop experiment in this tree: process
corner `{typ, bcs, wcs, sf, fs}` (HBT x MOS-hv x resistor sections) x
temperature `{-40, 27, 125} °C` x supply `{2.97, 3.30, 3.63} V` = 45 points.
See [`../closed-loop-startup/README.md`](../closed-loop-startup/README.md)'s
own corner-label table for the section pairing, not repeated here.

## CSV columns

`records/<record-id>.csv` adds two columns beyond the usual
corner/PDK-section/temp/vdd/status set: `release_time_us` (this experiment's
own headline number, or `NOT_RELEASED`) and `checkpoint_verdicts` (a
semicolon-joined `<time>u:<PASS|FAIL|MISSING>` list across the full ladder,
so a reader can see the full trajectory, not just the final answer — e.g.
confirm a `PASS` point genuinely holds from its reported `release_time_us`
onward, or see exactly where a `NOT_RELEASED` point's criteria keep failing).
`det_2000u_v`/`i_mkfb_2000u_a`/`fb_2000u_v`/`dvsns_2000u_v` restate the final
(`t=2ms`) checkpoint's raw values, for direct cross-validation against
[`../closed-loop-startup/`](../closed-loop-startup/README.md)'s own
independently-committed `t=2ms` record (same DUT, same fixture, same
corner — the two experiments should agree to solver-noise precision; a
divergence would mean one of the two testbenches has a bug worth chasing).

**Two differences in a record minted by `run_klt_sim.sh`** rather than by the
legacy `run_pvt_sweep.sh` (deleted, #520 -- git history keeps the script, and
the committed records it minted still carry the old form), both cosmetic
rather than semantic:

- Every checkpoint's raw values are carried, not only the final one — the
  `klt sim` adapter writes one column per measurement the request asked for, so
  the CSV holds `det_<N>u_v`/`i_mkfb_<N>u_a`/`fb_<N>u_v`/`sns1_<N>u_v`/
  `sns2_<N>u_v` plus the derived `dvsns_<N>u_v` at all eleven checkpoints. The
  legacy CSV restated only `t=2ms`. `checkpoint_verdicts` still carries the
  trajectory in one cell, so the quick read is unchanged.
- `release_time_us` is rendered in the harness's six-significant-figure form
  (`1.000000e+02`, not `100`) because it is a quantity and that is how the
  adapter renders every quantity. `NOT_RELEASED` is still the literal string —
  it is categorical, and `checkpoint_verdicts` likewise rides through verbatim.

## Re-run on the resized amplifier (issue #957)

Record `records/20261224-210055-d339b3e1.md` (T1 item 5) re-runs this bench
with `XMN1`-`XMN4` at `w=40u l=4u` (`design/netlist/bandgap_amp.spice`,
PR #948; the replaced record `records/20261122-183926-90e8e4dd.md` read
`w=10u l=1u`). Same request, checkpoint ladder, corners, limits and solve
options; 45 fleet jobs (15 requests, 3 shards each) through
`run_klt_sim.sh --batch`.

**45/45 PASS**, as in the replaced record. From 200 µs on, every checkpoint
reads as before: `det_2000u_v` 2.57-106.9 mV, `fb_2000u_v` 2.088-2.927 V,
`det` and `fb` at 200/500/1000 µs within 1.2 mV of the old rows. One
`release_time_us` moved: `wcs`/−40 °C/2.97 V now fails its 100 µs
checkpoint (`sns1` 0.823 V against `sns2` 1.003 V there, where the old row
read 0.788 against 0.787) and releases at **200 µs** instead of 100 µs; the
other 44 rows still read 100 µs. At 100 µs the ramp is mid-rise and the
resized amplifier's `fb` trails the old one (0.40-1.11 V against
0.60-1.11 V across the grid). At the 2 ms checkpoint the typ/27 °C/3.30 V
row reads `det_2000u_v` 0.00852801 V and `fb_2000u_v` 2.49638 V against
0.00854001 V / 2.49682 V, and the sanity anchors are re-stamped on it.
Reported as graded; no limit, target or design value changed here.

The `fb_2000u_v` = 2.49682 V cross-validation with
[`../closed-loop-startup/`](../closed-loop-startup/README.md)'s own
`fb_final_v` anchor no longer holds exactly: that bench is not re-run here,
so the two read 0.44 mV apart until it is.

## Running

```bash
export PDK_ROOT=/path/to/ihp-open-pdk
export PDK=ihp-sg13g2
sim/tools/build-osdi.sh                                 # one-time: build the OSDI models
sim/startup-time-to-release/run_klt_sim.sh --sanity      # one local typ/27C/3.30V corner vs the newest record
sim/startup-time-to-release/run_klt_sim.sh --batch       # the 45-point grid via `klt sim` on the batch fleet
sim/startup-time-to-release/run_klt_sim.sh --record      # mint records/ from the enriched report
```

`run_klt_sim.sh` is the cold-start path (issue #468, on the harness described in
`sim/harness/README.md`; it follows [`../closed-loop-startup/run_klt_sim.sh`](../closed-loop-startup/run_klt_sim.sh)
and shares its driver, `sim/harness/pex_runner.sh` + `supply_bench_runner.sh`).
`--sanity` is a single local corner and must land on the newest committed
record's 2 ms values — `det_2000u_v` 0.00852801 V and `fb_2000u_v` 2.49638 V
(the typ/27 °C/3.30 V row of `records/20261224-210055-d339b3e1`, re-stamped on
the resized amplifier in #957; through `records/20261122-183926-90e8e4dd` they
were 0.00854001 V / 2.49682 V, tolerances unchanged);
`release_time_us` is deliberately **not** an anchor, because it reads `100` on
all 45 rows of that record (the ladder floor) and so would pass on a badly
wrong bench. `--batch` runs that gate first, then submits the grid as 15
requests (5 processes × 3 supplies, 3 temperatures each) and records the batch
job ids in the report's `environment.remote`; a partial grid is refused by the
shard merger and cannot be recorded. The DUT is the schematic, carried in
`testbench/startup_time_to_release.body.spice.tmpl`; the request (which is where
the checkpoint ladder is declared), the record spec and the verdict pass
(`sim/harness/enrich_supply_bench_report.py --bench startup_release`) are
alongside.

**On a dispatch host a multi-corner grid must go through `--batch`.**
The legacy `run_pvt_sweep.sh` -- the local `ngspice -b` grid this bench's
records were minted from -- is deleted (#520; git history keeps it as the
point-definition reference). It was already barred from minting evidence:
`.github/scripts/check_evidence_formats.py` refuses a record dated `20261023`
or later that carries no artifact manifest, and only the `klt sim` path
(`run_klt_sim.sh`) writes one.

See `sim/README.md` for the append-only `records/`/`corners/`/
`netlist-snapshots/` convention every experiment in this tree follows.
