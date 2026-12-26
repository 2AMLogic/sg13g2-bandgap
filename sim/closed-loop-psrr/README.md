# closed-loop-psrr

Closed-loop **small-signal AC power-supply-rejection (PSRR)** testbench
(issue #88, follow-on to #86/#58) — the measurement `design/README.md`'s
issue #58 "Still not attempted" list named as open, alongside offset/
mismatch (see [`../closed-loop-offset/`](../closed-loop-offset/README.md)
for that one). Co-simulates `design/bandgap_core.sch` +
`design/bandgap_amp.sch` + `design/bandgap_startup.sch` — the same three
DUTs, wired exactly as `design/bandgap_top.sch` specifies, that
[`../closed-loop-startup/`](../closed-loop-startup/README.md),
[`../closed-loop-vref-pvt/`](../closed-loop-vref-pvt/README.md) and
[`../loop-gain-phase-margin/`](../loop-gain-phase-margin/README.md) all
use — but, unlike `loop-gain-phase-margin`, does **not** break the `fb`
loop. PSRR is inherently a closed-loop measurement (how well the
already-closed loop rejects a disturbance injected on its own supply
rail), so this testbench injects an AC perturbation directly on `vdd`
instead, around a `.nodeset`-seeded DC operating point.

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

**Solver options.** Unchanged — this bench never carried the `rshunt=1e9` /
`gmin=1e-9` convergence aids the transient benches needed, so the ~0.55 µA
ladder-leak artifact that forced those benches to drop them (see
[`../closed-loop-vref-boxtc-trim/README.md`](../closed-loop-vref-boxtc-trim/README.md)
§"Solver options") never applied here. The `.nodeset` seeds this bench reads
from `../closed-loop-startup`'s newest record are this refresh's own
aids-free startup record, so the seeded operating point and the DUT agree.

**What moved** — record `20261001-085737-e5507b2` (trim-bearing) vs the
superseded `20260830-133912-d83f7c4` (pre-trim), 45/45 PASS both:

| quantity | pre-trim | trim-bearing, code 128 |
|---|---|---|
| DC PSRR grid band | 59.68–100.40 dB | 59.68–100.40 dB |
| `psrr_1mhz_db` grid band | 50.59–54.93 dB | 50.68–54.96 dB |
| worst-case PSRR anywhere in the sweep | 2.52–4.26 dB | **9.03–10.54 dB** |
| frequency of that worst case | 31.6–39.8 MHz | 31.6–36.9 MHz |
| `vref_op_v` @ `typ`/27 °C/3.30 V | 1.047339 V | 1.047278 V (−60 µV) |

**The one qualitatively new reading is the HF notch, and it moves in the
favorable direction**: the resonant minimum this design's rejection collapses
to near the loop crossover is ~6 dB shallower with the ladder in place
(2.5–4.3 dB → 9.0–10.5 dB), and its frequency drops slightly. The mechanism
is the same one that costs phase margin in
[`../loop-gain-phase-margin/`](../loop-gain-phase-margin/README.md)'s own
refresh (tracked in #271): 255 `rppd` segments bring 255 segment-to-substrate junction
capacitances onto the `vref`→`cb3` branch, which loads the output node and
damps the resonance. This is a **real, disclosed change in the measured HF
behavior of the DUT**, not a methodology artifact — and it is a change this
bench's claim is allowed to carry: DC PSRR, the number
`spec/porting-plan.md` §6's still-unratified `> 60 dB` draft target would be
read against, is unmoved to the second decimal. Read §"A real feature at
27°C/3.63V" and §"Results summary" below with the record ids in mind: those
sections read earlier records.

> **2026-10-03 (issue #271): the loop-gain corroboration above no longer
> holds; this bench's own reading stands.** The phase-margin "cost" the
> paragraph above cites (36.3° at `wcs`/125 °C/2.97 V) turned out to be a
> numerically corrupted AC solve in that bench. Clean solves of the same
> point read 92.9544–102.0614° across trim codes 0–255. See
> [`../loop-gain-phase-margin/README.md`](../loop-gain-phase-margin/README.md)
> §"Trim-code axis (issue #271)". So the loop-gain side offers **no
> independent support** for the ladder-loading mechanism named above. The
> HF-notch shift in *this* bench is unaffected and rests on its own data.
> Both records' sweeps are clean solves by the same solve-quality metric
> that flags the loop-gain artifact. Run over `corners/<record-id>/*.ac.txt`
> with `../loop-gain-phase-margin/tools/klt_trim_axis.py ripple-scan`, it
> finds at most 0.29 dB in `20260830-133912-d83f7c4` and at most 0.28 dB in
> `20261001-085737-e5507b2`, against ≥ 4.1 dB for every corrupted
> loop-gain solve. The shift is systematic across all 45 points, not
> isolated to one. The mechanism itself (segment junction capacitance
> loading `vref`) remains a plausible reading, not a measured one.

## What this testbench claims, and what it does not

It claims: across the full temperature x supply x
HBT/MOS/resistor-process-corner PVT grid, at the real closed-loop DC
operating point (verified per point — see "op landed near its seed"
below), the closed loop attenuates a small-signal `vdd` perturbation at
`vref` by **57.1-105.2 dB at DC**, degrading to a worst case of
**3.2-4.8 dB** (per-corner minimum across the full 1 Hz-1 GHz sweep) near
**31-40 MHz** — see `records/<record-id>.csv` for the full 45-point table
(columns `psrr_dc_db`, `psrr_min_db`/`psrr_min_freq_hz`, and three spot
values `psrr_1khz_db`/`psrr_100khz_db`/`psrr_1mhz_db`). PSRR never goes
negative anywhere in the swept range at any corner (i.e. `vref` ripple is
never larger than the injected `vdd` ripple) — see "Sign convention" for
why that is the expected, physically sane result for this convention, not
an assumption.

**Since issue #629 it does claim conformance — graded by the run itself.**
The spec table's `PSRR @ DC | > 60 dB` row is ratified
(`spec/decision-records/0007`), and the request template now carries it as
a limit on `psrr_dc_lin` (`max` 1e-3, `spec_row psrr-dc`), so the run's own
report grades the row and the committed `records/<record-id>-report.json`
is the citable T1 item-5 envelope. The current envelope fails honestly:
44/45 corners pass, the worst reading 59.685 dB at bcs/125 °C/3.63 V
(design issue **#631**) — this is a measured failure, not a missing
measurement. It still does not claim the design meets any offset/mismatch
target either (see `../closed-loop-offset/README.md` for that separate,
explicitly-informal characterization).

## Injection method

### Why inject on `vdd` directly, not a loop-break probe

`../loop-gain-phase-margin/` breaks the shared `fb` node with a
Middlebrook single-voltage-injection probe because *loop gain* is, by
definition, a property of the open-loop transfer function around the
loop — it has no meaning without first opening the loop somewhere. PSRR
is different: it is explicitly a **closed-loop** figure of merit — "how
much of the supply's own ripple survives, in this design's real operating
condition, feedback and all, at the output node". Breaking the loop to
measure it would answer a different, less useful question (open-loop
supply sensitivity, which says nothing about how the assembled,
self-regulating circuit behaves). So this testbench keeps `fb` a single,
unbroken node — exactly `../closed-loop-startup/`'s and
`../closed-loop-vref-pvt/`'s own topology — and instead injects the
disturbance at its true physical source: `Vvdd`'s own AC term
(`Vvdd vdd 0 dc @@VDD@@ ac 1 0`). `Vvss` (the ground/reference every node,
including `vref`, is ultimately measured against) stays at a separate,
unperturbed `dc 0` source — exactly the textbook PSRR setup: perturb the
rail under test, hold the reference rail still, read the ripple that
reaches the node of interest.

### DC bias: `.nodeset`, for the same reason `loop-gain-phase-margin` needs it

This circuit has (at least) two DC equilibria — the intended closed-loop
operating point and the degenerate all-off state
`design/bandgap_startup.sch` exists to kick the circuit out of (see
`../closed-loop-startup/README.md`). A bare `.op` with no bring-up and no
bias hint has no guaranteed way to land in the intended basin. Unlike
`loop-gain-phase-margin`, this testbench's own topology does not disrupt
`fb`'s fast dynamics (the loop is never split), so in principle a
transient bring-up analogous to `closed-loop-startup`'s vdd-ramp could
work here too — but `.nodeset`-seeding from `../closed-loop-startup/`'s
own most recent committed record is simpler, already proven, and
sufficient: it is (very nearly) the true answer for this exact corner, so
`.op`'s Newton-Raphson converges to it directly. `run_pvt_sweep.sh` (removed in #438) reads
`fb_final_v`/`sns1_final_v`/`sns2_final_v`/`vref_final_v` for the matching
`corner_label`/`temp_c`/`vdd_v` row out of that experiment's own most
recent committed record CSV (looked up by column name, exactly as
`../loop-gain-phase-margin/run_pvt_sweep.sh` does), and fails loudly (exit
3) if no such record exists.

### "op landed near its seed" — verified per point, not just trusted

`run_pvt_sweep.sh` (removed in #438) compares the resulting `v(fb)` against its own
`.nodeset` seed after `.op` converges and fails the point outright
(`|fb_op - fb_seed| > 0.05 V`) rather than silently reporting a PSRR curve
computed around the wrong equilibrium — the same tolerance and rationale
`../loop-gain-phase-margin/` uses for the identical check. All 45 points in
this run's own committed record pass this check (see
`records/<record-id>.csv`'s `fb_seed_v`/`fb_op_v` columns).

## Sign convention

**Derived, not assumed.** The testbench's `Vvdd` carries a 1 V∠0°
small-signal AC stimulus (`ac 1 0`) superimposed on its DC bias. Because
`0 dB = 20·log10(1)`, that stimulus magnitude is itself exactly 0 dB, so
the standard closed-loop PSRR definition —

```
PSRR(f) [dB] = 20*log10( |Δvdd(f)| / |Δvref(f)| )
```

— reduces, for this specific 1 V-magnitude stimulus, to
`PSRR(f) = -20*log10(|v(vref,f)|) = -db(v(vref))` directly (`ngspice`'s
`db()` operator is already `20*log10(|.|)` of its complex argument). This
is exactly what the testbench computes
(`let psrr_db = -db(v(vref))`). Under this convention, **a larger
`PSRR_dB` is better rejection** (less of the injected `vdd` ripple reaches
`vref`) — the conventional PSRR sense, and the same sense
`spec/porting-plan.md` §6's draft target (`> 60 dB`) uses, which is why no
extra sign flip or unit conversion is applied anywhere downstream of this
`.control` block.

**Verified empirically, not just derived analytically**: `vref` is a
linear combination of several supply-coupled paths in this circuit (the
three PMOS mirror legs' own drain-source modulation by `vdd`, the
amplifier's own supply-referred bias currents, and the closed-loop
correction those disturbances themselves induce through `fb`) — too many
interacting paths for a clean hand-derived closed-form sign proof the way
`../loop-gain-phase-margin/README.md`'s single-loop-break polarity
argument manages. Instead this convention is validated against two
independent, physically-motivated sanity checks, both of which hold at
every one of the 45 committed points:

1. **PSRR is never negative anywhere in the swept range.** A negative
   value under this convention would mean `vref`'s ripple is *larger* than
   the injected `vdd` ripple — net amplification of supply noise, which
   would be a red flag (either a real circuit problem or a sign error in
   this testbench). The worst point in this run's entire 45-corner x
   1 Hz-1 GHz sweep is `+3.2 dB` (`psrr_min_db`, wcs/-40°C/3.63V) — always
   attenuation, never amplification.
2. **PSRR degrades sharply near the loop's own independently-measured
   unity-gain crossover.** `../loop-gain-phase-margin/`'s own record
   (issue #86) measured this design's loop-gain unity-gain crossover at
   **41.5-53.3 MHz** across the same 45-point grid. This testbench's own
   worst-case (minimum) PSRR in every corner falls at **31-40 MHz**
   (`psrr_min_freq_hz` column) — the same decade, from a wholly
   independent AC analysis with a different injection point and a
   different `.control` block. This is exactly the expected physical
   picture: negative feedback is what suppresses a `vdd` disturbance's
   effect on `vref` at low frequency, and that suppression can only be as
   good as the loop's own gain, which collapses toward the same
   frequency band `loop-gain-phase-margin` already found the loop's own
   gain crosses 0 dB. Two independently-built testbenches agreeing on
   *where* this design's regulation runs out of headroom is strong
   corroboration that both are measuring the same real effect, under a
   sign convention that produces physically sane numbers.

## A real feature at 27°C/3.63V, not a bug: anomalously high DC PSRR at one bias point

Every process corner in this run shows an unusually high DC PSRR
specifically at **27°C, 3.63V** (e.g. `typ`: 84.8 dB vs. 57-68 dB at its
other two supply points; `fs`: 105.2 dB, the single highest value in the
whole grid). Inspecting the raw AC data explains why: at that one bias
point, `v(vref)`'s DC phase is close to **-180°**, vs. close to **0°** at
the same corner's 2.97V/3.30V points (see
`corners/<record-id>/*_27c_3.63v.ac.txt` vs. `*_27c_3.30v.ac.txt`). This
is the signature of a genuine sign change in the net `vdd`-to-`vref`
transfer function as `vdd` is swept from 3.30V to 3.63V at this one
temperature — i.e. a real zero of that transfer function sits somewhere
in that 0.33V window, where the multiple supply-coupled feedthrough paths
described in "Sign convention" above pass through a near-exact
cancellation. This produces an anomalously *good*, but fragile and
bias-point-specific, PSRR reading — not evidence that this design
achieves 80-105 dB PSRR generally (it plainly does not — the same
process corner reads 57-68 dB at its other two supply points). The
**worst-case per-corner DC value (57.1 dB)** and the **worst-case
across the full swept range (3.2 dB, near the loop crossover)** are the
figures that characterize this design's real PSRR; the 27°C/3.63V spike
is called out here so a future reader does not mistake it for the
design's typical behavior.

## Pass/fail criteria

A point is `PASS` only if:

1. **`.op` landed near its seed**: `|v(fb) - fb_seed| <= 0.05 V` — see
   "op landed near its seed" above.
2. **The `.ac` sweep produced data** — a PSRR curve to measure.

`ngspice` exiting non-zero or a model-load error also fails the point,
same convention as every other testbench in this tree. **This testbench
does not gate PASS/FAIL on the PSRR value itself** — no ratified spec
target exists to compare against (see "What this testbench claims, and
what it does not"), so `PASS` here means "a trustworthy PSRR measurement
was produced at the real closed-loop operating point", not "PSRR met some
bar".

## Corner coverage

Same corner-label vocabulary and section pairing as
[`../loop-gain-phase-margin/`](../loop-gain-phase-margin/README.md) and
[`../core-open-loop-bias/`](../core-open-loop-bias/README.md):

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

45/45 points PASS. DC PSRR **57.1-105.2 dB** across the grid (see "A real
feature at 27°C/3.63V" above for why the top of that range is a
bias-point-specific near-cancellation rather than typical behavior — most
corners/supplies read 57-70 dB). Worst-case PSRR anywhere in the full
1 Hz-1 GHz sweep, any corner: **3.2-4.8 dB**, always near **31-40 MHz** —
the same decade `../loop-gain-phase-margin/`'s independently-measured
41.5-53.3 MHz unity-gain crossover falls in (see "Sign convention" for why
that agreement matters). Spot values at 1 kHz/100 kHz/1 MHz (
`psrr_1khz_db`/`psrr_100khz_db`/`psrr_1mhz_db` columns) show the expected
monotonic-ish rolloff from the DC value toward the crossover-band minimum.

## Re-run on the resized amplifier (issue #957)

Record `records/20261224-193044-632df2cd.md` (T1 item 5) re-runs this bench
with `XMN1`-`XMN4` at `w=40u l=4u` (`design/netlist/bandgap_amp.spice`,
PR #948; the earlier record read `w=10u l=1u`). Same request, corners,
limits and solve options; 15 fleet jobs through `run_klt_sim.sh --batch`.

**37/45 PASS, 8 FAIL, 0 errored**, against the replaced record's 44/45
(`records/20261122-182058-1d0308ad.md`). All 8 misses are `psrr_dc_lin`
above the unchanged 1e-3 limit (60 dB) at 3.63 V:

| corner | 27 °C / 3.63 V (dB, old / new) | 125 °C / 3.63 V (dB, old / new) |
|---|---|---|
| `typ` | 100.40 / **59.93** | 60.47 / **53.37** |
| `bcs` | 87.80 / **59.04** | 59.68 / **52.65** (FAIL in both) |
| `wcs` | 92.56 / 60.81 | 61.64 / **54.23** |
| `sf`  | 86.94 / **59.70** | 60.04 / **53.20** |
| `fs`  | 91.16 / 60.17 | 60.99 / **53.57** |

At 2.97 V the resized amplifier reads 74.7-97.2 dB where the old one read
60.8-62.2 dB; at 3.30 V it is mixed (`typ`/27 °C 70.78 vs 66.07,
`typ`/125 °C 62.36 vs 77.19). The near-cancellation "A real feature at
27°C/3.63V" describes is no longer where it was: those five points now sit
at the limit. The sweep-wide minimum (`psrr_min_db`) moved from +9.0 to
+10.5 dB near 32-37 MHz to -10.5 to -5.3 dB near 12-14 MHz, and 1 MHz reads
46.3-52.5 dB against 50.6-55.0 dB. `vref_op_v` moved +0.7 to +2.6 mV.
Reported as graded; no limit, target or design value changed here.

## Running

```bash
export PDK_ROOT=/path/to/ihp-open-pdk
export PDK=ihp-sg13g2
sim/tools/build-osdi.sh              # one-time: build the OSDI models
sim/closed-loop-psrr/run_klt_sim.sh --sanity   # one local typ/27C/3.30V corner vs the newest record
sim/closed-loop-psrr/run_klt_sim.sh --batch    # the 45-point grid via `klt sim` on the batch fleet
sim/closed-loop-psrr/run_klt_sim.sh --record   # mint records/ from the enriched report

PSRR_VARIANT=p12-w2 sim/closed-loop-psrr/run_klt_sim.sh --batch  # same bench on a
                                    # bench-local PROPOSAL body from variants/
                                    # (issue #631): variant sanity anchors, variant
                                    # record spec; --record mints a record that
                                    # names the variant, never the as-built DUT
```

`run_klt_sim.sh` is the cold-start path (issue #415, on the harness described in
`sim/harness/README.md`; it is the schematic twin of
`../closed-loop-psrr-pex/run_klt_sim.sh`). `--sanity` is a single local corner
and must land on the newest committed record's `psrr_dc_db` 70.7773 dB (±0.1 dB)
and `vref_op_v` 1.048814 V (±2 mV) -- the typ/27C/3.30V row of
`records/20261224-193044-632df2cd.csv`, re-stamped on the resized amplifier in
#957 (through `records/20261122-182058-1d0308ad.csv` they were 66.0695 dB /
1.047278 V; the tolerances are unchanged); `--batch` runs that gate first, then submits
the grid as 15 requests (5 processes x 3 supplies, 3 temperatures each) and
records the batch job ids in the report's `environment.remote`; a partial grid is
refused by the shard merger and cannot be recorded. The DUT is the schematic,
carried in `testbench/closed_loop_psrr.body.spice.tmpl`; the request, record spec
and the verdict pass (`sim/harness/enrich_ac_report.py --kind psrr`) are
alongside. On a dispatch host a multi-corner grid must go through `--batch`:
`run_pvt_sweep.sh` (removed in #438) was deleted in #438 (recoverable from git history); there is no local grid runner.

**Point definition and the as-built header (#896).** The live
[as-built body](testbench/closed_loop_psrr.body.spice.tmpl) contains the DUT,
`.options`, and save list. The [request](testbench/closed_loop_psrr.request.json.tmpl)
contains the analysis and `.meas` definitions. See the schematic's
[M2/M3 decomposition rationale](../../design/bandgap_core.sch#L153-L205),
including the section that quantifies the electrical differences.

The as-built body still cites the retired `tb_closed_loop_psrr.spice.tmpl`
and `tb_closed_loop_vref.spice.tmpl`. Both templates are recoverable from git
history. The attribution generator reads the as-built body for all 17 archived
decks, including the `p12-w2` probe. The regression test compares the decks
byte-for-byte, including comments, after normalizing the `wrdata` path.
Issue #896 tracks the remaining as-built header update.

Requires a committed `../closed-loop-startup/records/*.csv` to exist (see
"DC bias: `.nodeset`" above) — already true in this repo; no separate
`closed-loop-startup` run is required first.

## Attribution: why DC PSRR misses at `bcs`/125 °C/3.63 V (issue #631)

[`attribution/`](attribution/) holds the local single-corner probe decks and
results that attribute the row's one miss (59.685 dB, 0.315 dB under the
> 60 dB bound) and screen bounded fixes. Headline: the limit is a
**near-cancellation** between the amp output-mirror's vdd feedthrough and
the loop-mediated supply terms, not a single leaking path — and the loop's
stability budget is spent, so the only bounded knob that improves every
binding corner is a wider amp input pair (`p12-w2`, XMP1/XMP2 20u/1u →
40u/1u: +2.7 dB loop gain, PM 51–55°, no corner regressed across twelve
probed PVT points). See [`attribution/README.md`](attribution/README.md)
for the ablation table, the PR #435 coordination numbers (`xmn435`: −7.0 dB
at `bcs`, +18 dB at `fs`/2.97 V) and the rejected-candidate screen;
[`spec/decision-records/0017-dc-psrr-bcs-125c-attribution.md`](../../spec/decision-records/0017-dc-psrr-bcs-125c-attribution.md)
is the decision record.

## Proposal variants (issue #631)

[`variants/`](variants/) carries bench-local PROPOSAL bodies — never the
as-built DUT — so a candidate can be grid-verified on the fleet before any
committed-design change (the carry rule issue #631 sets, after PR #435's
stuck shape). Each variant is three files: `<name>.body.spice.tmpl` (the
committed body with one bounded change, header-marked as a proposal),
`<name>.anchors.env` (its own typ/27C/3.30V sanity anchors) and
`<name>.record-spec.json` (so a minted record names the variant). Select
with `PSRR_VARIANT=<name>` (above). `p12-w2` is the first resident; the
fleet record it produced is
[`records/20261121-095519-80e1511e.md`](records/20261121-095519-80e1511e.md)
(45/45 points, worst 60.9884 dB at `bcs`/125 °C/3.63 V) with `variant` in
its Claim and Netlist-provenance fields. Applying it to `design/` is
tracked in [#638](https://github.com/2AMLogic/sg13g2-bandgap/issues/638).

## Sizing screen on the resized amplifier (issue #971)

[`screen/`](screen/) is the screen that selects the amplifier change #638
applies: 31 candidates at three binding corners, a 45-point grid for each
finalist and for the as-built control, and the stepped-size and seeded
mismatch checks the issue asks for — every deck a `klt sim` deck-list
request on the batch fleet, rendered from this bench's own body with only
the named amp cards rewritten and graded with this bench's own enricher.
The as-built control reproduces `records/20261224-193044-632df2cd` at every
printed digit, so the screen's grids are this bench's grid. Headline:
`XMP3`/`XMP4` w 10 µm → 5 µm and `XMTAIL` w 10 µm → 20 µm both clear every
graded point with about +6.6 dB to spare (worst `bcs`/125 °C/2.97 V);
the recommendation is provisional until the mismatch check lands. The grids
live under `screen/`, not `records/`: a proposal record there would become
the experiment's newest and fail the D2 freshness check against
`design/netlist/bandgap_amp.spice`. See [`screen/README.md`](screen/README.md).

See `sim/README.md` for the append-only `records/`/`corners/`/
`netlist-snapshots/` convention every experiment in this tree follows.
