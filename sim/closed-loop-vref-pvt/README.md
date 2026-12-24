# closed-loop-vref-pvt

Closed-loop **DC / `vref` characterization** (issue #86, follow-on to #58).
Co-simulates `design/bandgap_core.sch` + `design/bandgap_amp.sch` +
`design/bandgap_startup.sch` (`design/netlist/bandgap_core.spice` +
`design/netlist/bandgap_amp.spice` + `design/netlist/bandgap_startup.spice`)
in **one netlist**, wired exactly as `design/bandgap_top.sch` specifies —
the identical co-simulated topology
[`../closed-loop-startup/`](../closed-loop-startup/README.md) built for
issue #58. That experiment's own claim is "does the assembled block start
and close the loop" (45/45 PASS, no ideal feedback fixture anywhere). This
experiment's claim is different: **what DC value does `vref` actually
settle to, across the full PVT grid, and how does that value move with
temperature** — the two questions `design/README.md`'s issue #58 "Not
attempted" list named as open (`design/README.md`'s "What has and has not
been verified" section, updated by this issue).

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

**Solver options — the aids are dropped, and that is most of the delta
below.** `rshunt=1e9` / `gmin=1e-9`, this bench's pre-trim convergence aids,
are **dropped**; `reltol=5e-3` + `tran 50n` (#149's timestep-stiffness pair)
are kept. Same deliberate deviation, same reason as
[`../closed-loop-vref-boxtc-trim/README.md`](../closed-loop-vref-boxtc-trim/README.md)
§"Solver options": the aids assume a handful of high-impedance nodes, the
ladder adds 254 interior series ones, and at 1 GΩ ‖ 1 nS each they leak a
measured ~0.55 µA out of the output branch — a 37 mV settled-`vref` artifact
at code 128/typ/27 °C (1.01206 V with them vs 1.04728 V without), with the
pre-trim circuit itself reading 2.2 mV high at 125 °C with them. Keeping them
here would have made the repo's headline schematic `vref` table silently
wrong. The honest cost: the convergence duty they carried through the early
sub-1 V ramp instant now rests on `reltol`/`tran` alone, so a point that does
not converge is reported as a FAIL point and never silently re-aided (this
run: 45/45 PASS). The template also carries the resident-vector `save` card
the trim benches carry — with the ladder inlined the node count goes ~40 →
~700, and ngspice's default all-nodes × all-timesteps batch allocation over
this bench's 3 ms window trips its own startup memory check without it.

**What moved** — record `20261001-085908-e5507b2` (trim-bearing, aids-free)
vs the superseded `20260830-114117-931c0e2` (pre-trim, aids-bearing),
45/45 PASS both:

| quantity | pre-trim + aids | trim-bearing, code 128, aids-free |
|---|---|---|
| `vref_3ms_v` @ `typ`/27 °C/3.30 V | 1.04947 V | **1.04728 V** (−2.19 mV, −0.21%) |
| `vref_3ms_v` grid band | 1.04289–1.05541 V | 1.04060–1.05052 V |
| `vref_settle_delta_v` | 0 at all 45 points | 0 at all 45 points |
| informal TC (`-tc.csv`, endpoint method, 15 groups) | −14.4 … +18.1 ppm/°C | **−37.3 … −14.1 ppm/°C** |
| `vbeq3_3ms_v` band | 0.586042–0.789430 V | 0.585935–0.789291 V |
| `i_mkfb_a` band | 2.09–3.11 nA | 2.3 fA–183 pA |
| `dvsns_v` band | 1e−06–3.59e−04 V | 2.42e−04–6.46e−04 V |

**Read the TC row carefully — it is the one row with a disposition attached.**
The endpoint-method TC moves by about −25 ppm/°C, which is the same
direction and order as the independent, aids-free, trim-bearing box-TC
evidence #229 landed (`../closed-loop-vref-boxtc-trim/`, 20.2–45.7 ppm/°C
by the box method across the gated ±1-code band) — two separately-written
benches agreeing. Every group here is still inside `spec/porting-plan.md`
§6's `< 50 ppm/°C` target; the `< 20 ppm/°C` stretch is not met, and that
disposition is **#269**'s, not this refresh's: nothing in `spec/` is edited
here. #269 also names the right experiment to separate the two confounded
causes (aids removal vs. the ladder itself) — an aids-free re-run of the
**pre-trim** core, which is by construction not something this refresh can
produce.

**What this refresh does NOT move**: the post-layout grid. DR-0011's nominal
1.05048 V comes from [`../closed-loop-vref-pvt-pex/`](../closed-loop-vref-pvt-pex/README.md),
whose extracted DUT still carries the pre-trim geometry; its freshness waiver
stays in `../evidence-freshness-waivers.json` until a trim-bearing re-layout
exists. The schematic nominal above sits 0.30% below that post-layout
nominal. The numbers in §"Results summary" below predate even the #134 R1
retune (they read `vref` in the 1.13–1.22 V era) — `sim/` evidence is
append-only, so that section is left standing as its own record's reading.

## What this testbench claims, and what it does not

It claims: across the full temperature x supply x
HBT/MOS/resistor-process-corner PVT grid, through the real closed loop
(no ideal current-source/fixture standing in for the amplifier or the
mirror bias — the same "no fixture stands in for the servo loop" property
`../closed-loop-startup/README.md` established), `vref` settles to a real,
steady DC value: confirmed by measuring it at two separated time points
(`t=2ms` and `t=3ms`) and requiring `|vref(3ms)-vref(2ms)| <= 1 mV` before
trusting the reading — a genuine DC operating point, not a still-slewing
transient snapshot. It additionally computes an **informal** temperature
coefficient (TC) per process-corner/supply group via the endpoint method:

```
TC_ppm_per_C = 1e6 * (vref(125C) - vref(-40C)) / (165 * vref(27C))
```

(165 = 125 − (−40), the temperature span; `vref(27C)` is the reference used
to convert an absolute V/°C slope into the relative ppm/°C figure
`spec/porting-plan.md` §6's own draft target row uses.)

**Since issue #629 the nominal row is claimed — graded by the run itself.**
The spec table is ratified (`spec/decision-records/0007`, re-cast by
`0011`), and the request template now carries the Output-reference nominal
row's deterministic bound as a limit on `vref_3ms_v` ([0.882, 1.218] V —
the ±16 % window of the 1.050 V nominal, `spec_row
output-reference-nominal`), so the run's own report grades it and the
committed `records/<record-id>-report.json` is the citable T1 item-5
envelope (currently passing 45/45). The **endpoint-method TC companion
stays informal**: the ratified TC row (`< 50 ppm/°C`) is a box-method
figure this bench does not measure — see
[`../closed-loop-vref-pvt-boxtc/`](../closed-loop-vref-pvt-boxtc/README.md)
and the gap declaration in `manifests/sg13g2-bandgap.json`
(klayout-tools#7184). The endpoint computation finds **~349-376 ppm/°C**
across this run's 15 corner/supply groups (see
`records/<record-id>-tc.csv`) — reported as evidence, not a verdict
against the box-method row.

It also does not claim anything about loop stability/phase margin (see
[`../loop-gain-phase-margin/`](../loop-gain-phase-margin/README.md) for
that) or offset/mismatch (still deferred — see `design/README.md`'s updated
"Not attempted" list).

## Why the same topology as `closed-loop-startup`, and what's different

Reusing `closed-loop-startup`'s proven co-simulated netlist (rather than
inventing a different bring-up path) is deliberate: that experiment already
found and fixed the numerical convergence problem this topology's vdd ramp
hits at a handful of PVT corners (see its own README "A real numerical
finding" section), and reusing its exact `rshunt=1e9 gmin=1e-9` aids here
means this experiment inherits that fix rather than rediscovering it. Three
differences from `closed-loop-startup`'s own template:

1. **The vdd ramp holds to 3 ms instead of 2 ms** — one extra millisecond so
   `vref` can be measured at two separated points (`t=2ms` and `t=3ms`).
2. **`vref` is measured at both points**, and `run_pvt_sweep.sh` requires
   `|vref(3ms)-vref(2ms)| <= 1 mV` as an explicit "settled" pass criterion —
   `closed-loop-startup` never needed this, since its own claim was about
   loop closure and startup release, not the precision of a single
   accuracy number.
3. **This experiment additionally computes the TC summary** described
   above, which `closed-loop-startup`'s own record does not.

Every other convention (device-for-device netlist copy, corner-label
vocabulary, `rshunt`/`gmin` convergence aids, evidence-record shape) is
unchanged from `closed-loop-startup` — see that experiment's README for the
full account of anything not repeated here.

## Pass/fail criteria

A point is `PASS` only if, at the end of the transient (`t=3ms`):

1. **Startup released**: `v(det) <= 0.2*vdd` and `|i(XMKFB)| <= 50 nA` — the
   same criteria `../closed-loop-startup/README.md` uses (re-evaluated here
   at `t=3ms` instead of `2ms`).
2. **Loop closed**: `|sns1 - sns2| <= 20 mV` — same tolerance and rationale
   as `../closed-loop-startup/README.md`.
3. **Not railed**: `fb` sits strictly inside `(vss, vdd)`, at least 0.05 V
   from either rail — same criterion as `../closed-loop-startup/README.md`.
4. **Settled** (new to this experiment): `|vref(3ms) - vref(2ms)| <= 1 mV`
   — confirms the reported `vref` is a genuine DC value, not a still-moving
   transient snapshot.

`VBE(Q3)` (added by issue #133, see "VBE(Q3) measurement" below) is recorded
at every point but is **not** part of the pass/fail verdict above — it is a
decision-support quantity, not a new gate.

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

## Results summary (this repo's own committed record)

45/45 points PASS. Across all 45 points, `vref` ranges **1.134-1.215 V**
(closely matching `closed-loop-startup`'s own independently-measured
`vref` band at `t=2ms`, 1.134-1.215 V — expected, since both experiments
drive the identical topology through the identical ramp). Every point
settled exactly (`vref_settle_delta_v` reads `0` at ngspice's own six
significant figures for every corner in this run — the vdd ramp is fully
held flat from `200us` to `3ms`, so nothing is still slewing by `2ms`
already). The informal TC table (`records/<record-id>-tc.csv`, reproduced
in the record's own `.md`) reads 349-376 ppm/°C across the 15
corner/supply groups — see "What this testbench claims" above for why that
number is expected, not a target miss.

## Re-run on the resized amplifier (issue #957)

Record `records/20261224-200936-2cdf67d1.md` (T1 item 5) re-runs this bench
with `XMN1`-`XMN4` at `w=40u l=4u` (`design/netlist/bandgap_amp.spice`,
PR #948; the replaced record `records/20261122-181757-c5b84561.md` read
`w=10u l=1u`). Same request, corners, limits and solve options; 15 fleet
jobs through `run_klt_sim.sh --batch`.

**45/45 PASS**, as in the replaced record; every point settled
(`vref_settle_delta_v` = 0 at all 45) and `vref_3ms_v` stays inside
[0.882, 1.218] V. `vref_3ms_v` moved **+0.72 to +2.62 mV** at every point
(new range 1.04252-1.05199 V against 1.04060-1.05052 V; `typ`/27 °C/3.30 V
1.04881 V against 1.04728 V). The loop balances tighter: `dvsns_v` reads
0.107-0.361 mV against 0.242-0.646 mV. The informal endpoint TC
(`records/20261224-200936-2cdf67d1-tc.csv`) reads -30.4 to -6.7 ppm/°C
against -37.3 to -14.1 ppm/°C. Reported as graded; no limit, target or
design value changed here.

The 15 shards were collected on a resumed set (`KLT_SIM_SET_RESUME=1`):
the fleet provision script, a submission-identity input, changed on the
host while the first pass was in flight, so that pass's identities were
not committed. The resume re-attached to the same 15 job ids and wrote no
new launch.

## VBE(Q3) measurement (issue #133)

Alongside `vref`, this testbench also measures `v(cb3)` — Q3's
diode-connected base/collector node, which **is** `VBE(Q3)` directly, since
Q3's emitter is tied to `vss` (the 0 V reference) — at the same two time
points (`t=2ms`/`t=3ms`) and settledness convention `vref` uses. This is
decision-support evidence for the `#128` Output-reference escalation, which
traced the untrimmed `vref` accuracy gap to an unverified `VBE(Q3)≈0.75V`
sizing assumption in `design/bandgap_core.sch`'s own header (R1 was hand-sized
from that assumption, never a measured value) — see
`sim/closed-loop-vref-pvt/133-vbe-q3-r1-rederivation.md` for the re-derived R1 and the
untrimmed-accuracy-band question this measurement answers.

Latest committed record (`records/20260828-190552-4e4a2c8.md`): `VBE(Q3)` at
`t=3ms` ranges **0.5857 V (125 °C, worst case) to 0.7892 V (−40 °C, worst
case)** across the 45-point grid, settling at **0.70857 V** at the design's
own nominal corner (`typ`/27 °C/3.30 V) — 41.4 mV below the
`design/bandgap_core.sch` header's assumed 0.75 V, closely matching the `#128`
EE-key review's own independent re-derivation (`sns1 ≈ VBE(Q1)` at 0.7087 V,
a different corner point in that record but the same device family and
current).

## Running

```bash
export PDK_ROOT=/path/to/ihp-open-pdk
export PDK=ihp-sg13g2
sim/tools/build-osdi.sh                              # one-time: build the OSDI models
sim/closed-loop-vref-pvt/run_klt_sim.sh --sanity     # one local corner, vs the sanity anchor
sim/closed-loop-vref-pvt/run_klt_sim.sh --batch      # the 45-point grid, on the fleet (resumable)
sim/closed-loop-vref-pvt/run_klt_sim.sh --record     # mint the record from the merged report
```

The grid runs through the `klt sim` batch harness (`sim/harness/README.md`,
the #275 decision; wrapper added by issue #467), not the `run_pvt_sweep.sh`
shell loop that minted the records through 2026-10-01 — that script was
removed in #519 and is recoverable from git history only. Its `JOBS=N`
wall-clock knob has no successor here: the 45 points are no longer `ngspice`
processes on the invoking host at all. `--batch` dispatches through the shared
`pex_batch_dispatch` (one request per process x supply, merged before the
adapter) and inherits the harness's `--wait-for-capacity` handling; a
failed dispatch is reported, never re-run as a local grid. The local
`--sanity` corner (typ / 27 °C / 3.30 V) is gated on this bench's own
committed record's `vref_3ms_v` (1.04881 V ± 0.5 mV, the typ/27 °C/3.30 V row
of `records/20261224-200936-2cdf67d1`, re-stamped on the resized amplifier in
#957; through `20261122-181757-c5b84561` it was 1.04728 V, and
[`../closed-loop-vref-pvt-pex/`](../closed-loop-vref-pvt-pex/README.md) and
[`../closed-loop-vref-pvt-boxtc/`](../closed-loop-vref-pvt-boxtc/README.md)
still gate on that value) — the tolerance is unchanged.

See `sim/README.md` for the append-only `records/`/`corners/`/
`netlist-snapshots/` convention every experiment in this tree follows.
