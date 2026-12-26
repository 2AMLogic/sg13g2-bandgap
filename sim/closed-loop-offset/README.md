# closed-loop-offset

Closed-loop **deterministic input-referred-offset sensitivity** check
(issue #88, follow-on to #86/#58) — an informal characterization of
offset/mismatch, the other item `design/README.md`'s issue #58 "Still not
attempted" list named alongside PSRR (see
[`../closed-loop-psrr/`](../closed-loop-psrr/README.md) for that one).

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

**What moved** — record `20261001-085731-e5507b2` (trim-bearing) vs the
superseded `20260830-132358-d83f7c4` (pre-trim), 9/9 PASS both:

| quantity | pre-trim | trim-bearing, code 128 |
|---|---|---|
| `dVref/dVos`, `typ` | 6.6801 V/V | 6.6790 V/V |
| `dVref/dVos`, `bcs` | 6.6564 V/V | 6.6500 V/V |
| `dVref/dVos`, `wcs` | 6.6927 V/V | 6.6817 V/V |
| `vref_op_v` at `Vos=0`, `typ` | 1.047338 V | 1.047278 V (−60 µV) |

The sensitivity this experiment exists to measure is the `R1/R2` ratio, and
the ladder at code 128 re-partitions `R1` without changing that ratio to the
third decimal: all three corners move by ≤0.011 V/V (≤0.17%), i.e. the same
0.018% `R1` step the open-loop bench measures, plus the second-order paths
§"Results" below already names. **Note the table in §"Results" below is the
older, pre-#134-retune record's reading** (`dVref/dVos ≈ 8.8`, `R1=694.5u`);
`sim/` evidence is append-only, so that section is left standing as its own
record's reading. The numbers above were the current ones until the
resized-amplifier re-run in the next section superseded that record.

## Resized-amplifier re-run (issue #972)

Record **`20261226-040618-1d814893`** re-runs this bench on the resized
amplifier and supersedes `20261001-085731-e5507b2`. It is the first record
of this experiment minted through the `klt sim` harness: the nine points
are three fleet jobs (`klt-sim-dedde6357400` typ, `klt-sim-1acf9362c0f4`
wcs, `klt-sim-38b79d20c3f2` bcs, one per PVT point, each sweeping the three
`Vos` values natively through `corners.params.vos`), and its per-point logs
and netlist snapshots are in the artifact store behind
`manifests/artifacts/closed-loop-offset-20261226-040618-1d814893.manifest.json`
(`klt artifact verify`: 18/18 ok). The legacy `run_offset_check.sh` loop
and `tb_closed_loop_offset.spice.tmpl` are removed; `run_klt_sim.sh` is the
runner. Build base `1d814893`.

**Amplifier geometry, checked on the stored bytes.** Every one of the nine
stored netlist snapshots was restored from the artifact store with
`klt artifact get --all` and its XMTAIL, XMP1-XMP4 and XMN1-XMN4 cards
compared against `design/netlist/bandgap_amp.spice` at the build base on
model name and every `w`/`l`/`ng`/`m` parameter: 9/9 match, XMN1-XMN4
`w=40u l=4u` (the same cards `origin/main` carries at `9eb78905`, so the
comparison holds on the merge base too). The committed body template is
held to the same cards by `sim/harness/test_offset_klt.py`, and the sanity
gate anchors on the resized amplifier's own typ/27C/3.30V `vref`.

**Known limit of this record's netlist snapshots.** Their `.lib` cards are
`${PDK_ROOT}`-relative, but their `pre_osdi` cards name the fleet runner's
`/opt/pdk/ihp-sg13g2/...`. To load one with a PDK installed elsewhere,
point those cards at your own root. The harness now repoints them
(`fixup_batch_report.py --runner-osdi-root`), so later records do not carry
the runner path. This record was minted before that fix, and before the
runner bound its seed citation to the submitted batch; its nine snapshots'
`.nodeset` values were checked against the cited record
`20261118-082945-3e600d97` and match.

**Seeds and which amplifier they came from.** The `.nodeset` values are
`../closed-loop-startup/`'s newest record `20261118-082945-3e600d97`, which
simulated the PRE-RESIZE amplifier (it predates `1a13e216`). They are an
initial guess only; nothing here is graded on distance from them. A fresh
startup run is allowed by #972 but was not needed and is not part of this
record.

**Harness equivalence, re-established for this bench.** No short-transient
substitution was used: the analysis is a native `.op` and the measurements
are `expr` reads of the node vectors, so the `../harness/README.md` `.meas
op` caveat does not apply. As a direct check, the pre-resize `w=10u l=1u`
XMN cards were run through this same wrapper and request at
typ/27C/3.30V/`Vos=0` (one local `.op`): `vref_op_v = 1.047277944982 V`,
`loop_err_v = 3.9398e-04 V`, against the superseded record's
`1.047278 V` / `3.940e-04 V` -- the legacy runner's own reading to all of
its printed digits. The conversion is therefore a pure change of runner;
the drift below is the amplifier's.

**Drift against `20261001-085731-e5507b2`** at matching conditions
(run from `sim/closed-loop-offset/`: `python3 ../harness/offset_klt.py
compare --old-csv records/20261001-085731-e5507b2.csv --new-csv
records/20261226-040618-1d814893.csv -o drift.md`). The table is computed
from the two CSVs, which both store 7 significant digits (`.6e`): `vref`
near 1 V resolves to 1 µV, so the slopes are quoted to four decimals. The
new record's report JSON keeps the simulator's extra digits (`set
numdgt=12`), which the table does not use. No
specification limit, pass criterion or device was retuned.

| point | Vos | old | new | `vref_op_v` old (V) | `vref_op_v` new (V) | drift (V) | `loop_err_v` old (V) | `loop_err_v` new (V) |
|---|---|---|---|---:|---:|---:|---:|---:|
| `typ_vos0` | 0 | PASS | PASS | 1.047278 | 1.048814 | +0.001536 | 3.940e-04 | 1.650e-04 |
| `typ_vospos` | +5 mV | PASS | PASS | 1.080555 | 1.082177 | +0.001622 | 4.162e-04 | 1.727e-04 |
| `typ_vosneg` | -5 mV | PASS | PASS | 1.013765 | 1.015213 | +0.001448 | 3.712e-04 | 1.570e-04 |
| `wcs_vos0` | 0 | PASS | PASS | 1.049141 | 1.050424 | +0.001283 | 2.988e-04 | 1.075e-04 |
| `wcs_vospos` | +5 mV | PASS | PASS | 1.082398 | 1.083766 | +0.001368 | 3.199e-04 | 1.142e-04 |
| `wcs_vosneg` | -5 mV | PASS | PASS | 1.015581 | 1.016777 | +0.001196 | 2.770e-04 | 1.006e-04 |
| `bcs_vos0` | 0 | PASS | PASS | 1.040612 | 1.042518 | +0.001906 | 6.460e-04 | 3.609e-04 |
| `bcs_vospos` | +5 mV | PASS | PASS | 1.073775 | 1.075773 | +0.001998 | 6.733e-04 | 3.729e-04 |
| `bcs_vosneg` | -5 mV | PASS | PASS | 1.007275 | 1.009088 | +0.001813 | 6.181e-04 | 3.484e-04 |

| point | `dVref/dVos` old (V/V) | `dVref/dVos` new (V/V) | drift (V/V) | drift |
|---|---:|---:|---:|---:|
| `typ` | 6.6790 | 6.6964 | +0.0174 | +0.26% |
| `wcs` | 6.6817 | 6.6989 | +0.0172 | +0.26% |
| `bcs` | 6.6500 | 6.6685 | +0.0185 | +0.28% |

**Coverage, failed and rejected solves.** Coverage is complete: the same
nine (PVT point, `Vos`) pairs as the superseded record, 9/9 PASS, none
missing, none failed, none rejected. The applied offset read back off the
`Vos` source (`vos_op_v`) equals the requested one at every point (the
three `Vos=0` rows read |`vos_op_v`| <= 8e-16 V). The loop closes tighter
on the resized mirror: `loop_err_v` is 0.10-0.37 mV against 0.28-0.67 mV,
as expected from the larger NMOS mirror's higher gain, and still more than
50x inside the 20 mV bound.

**Solve quality.** Four of the nine points -- all three `bcs` rows and
`wcs_vosneg` -- carry an informational `dc_homotopy_recovery` diagnostic
in the run's report: ngspice reached the operating point through dynamic
gmin stepping rather than a plain Newton solve. It recovered on every such
point -- the result is a converged `.op` that meets the loop-closure
criterion -- and it is a solver path, not a change to the circuit or the
criteria. The superseded record's own logs show the same behaviour (gmin
stepping on all three `bcs` rows plus `wcs_vospos`), so it belongs to this
bench's cold/hot rows far from their seeds, not to the harness or the
resize. The `bcs_vospos` log's OSDI debug warnings on the trim ladder's
`xru255` unit resistor (`V(i2,c) ... greater than specified by vmax`) are
likewise in the superseded record's log. The three `typ` rows and
`wcs_vos0`/`wcs_vospos` converged without any of it.

**Reading.** The offset sensitivity this experiment exists to measure
moves by +0.017 to +0.019 V/V (+0.26-0.28%) on the resized amplifier, and
`vref` at every point sits 1.2-2.0 mV higher. The sensitivity stays flat
across PVT to within 0.5%, so the qualitative conclusion of §"Results"
(that `vref` is ~6.7x an amplifier input offset, versus the 8.8x of the
older pre-#134-retune reading) is unchanged; only the coefficient's third
decimal moved.

## What this testbench claims, and what it does not

**It is explicitly NOT a Monte Carlo / statistical mismatch study.** Monte
Carlo mismatch infrastructure does not exist in this repo and is tracked
separately (issue #4 checklist item 6, currently N/A per #5) — this
experiment does not build it, invoke it, or produce any statistical
(sigma/yield) claim. What it claims instead, following the escape hatch
this issue's own Acceptance Criteria offers ("a sensitivity or
single-point mismatch check"): a **deterministic** DC voltage source
(`Vos`) is inserted in series with `bandgap_amp`'s inverting input
(`in_n`/`XMP2`'s gate only), modeling a generic amplifier
input-referred-offset voltage. Sweeping `Vos` to `{0, +5mV, -5mV}` at
three representative PVT points (not the full 45-point grid — see
"Scope" below) and comparing the resulting `vref` measures this design's
own **vref sensitivity to an amplifier input offset**
(`dVref/dVos`, dimensionless V/V) — a property of the *topology*, useful
regardless of what this specific amplifier's *actual* offset happens to
be (which is unknown without real mismatch data).

**It does not claim to predict this design's actual offset or mismatch
magnitude.** `±5 mV` is an arbitrarily chosen, round probe value — not
derived from `npn13G2`/PSP103 Pelgrom mismatch coefficients or any
layout-specific matching data, none of which this repo has without Monte
Carlo infrastructure. A future Monte Carlo pass (once that infrastructure
exists) is what would answer "what IS this design's actual offset/yield" —
this experiment answers the narrower, still-useful question "if there
were an offset of a given size, how much would it move `vref`", which the
Monte Carlo pass could then combine with a real mismatch distribution.

**It does not claim conformance to any ratified spec row** —
`spec/porting-plan.md` has no offset/mismatch target row at all (§6's
seven-row table covers TC, PSRR, supply, Iq, area, startup — no offset
line item), so there is nothing to compare against even informally.

## Scope: three points, not a PVT sweep

Unlike every other closed-loop experiment in this tree, this check runs
**3 PVT points x 3 `Vos` values = 9 runs**, not the full 45-point grid:
`typ`/27°C/3.30V (nominal), `wcs`/-40°C/2.97V (coldest, lowest supply —
`sim/closed-loop-startup/README.md`'s own worst-margin corner) and
`bcs`/125°C/3.63V (hottest, highest supply). This is a deliberate choice,
not a shortcut taken under time pressure: the issue's own Acceptance
Criteria explicitly describes this scope as "a sensitivity or
**single-point** mismatch check" — a handful of representative points is
enough to show the sensitivity coefficient is stable across PVT (it is —
see "Results" below), and a full 45-point x 3-`Vos` = 135-run sweep would
not change that qualitative conclusion, only cost 15x the runtime for
information this check does not claim to need (this is not a PVT-graded
pass/fail bar the way PSRR's own dB figures are).

## Offset probe method

`design/bandgap_amp.sch`'s own topology has a single differential input
pair (`MP1`/`MP2`, tail node `tail`, PMOS gates `in_p`/`in_n`) — the
standard place to model an op-amp-style input-referred offset is in
series with one of the two inputs. This testbench splits the shared
`sns1` node into `sns1` (unchanged — everything else this co-simulation
uses, including `bandgap_startup`'s own `XMSENSE` gate, stays on the real
`sns1`) and `sns1_amp` (the amp-only copy `XMP2`'s gate connects to
instead), bridged by `Vos sns1_amp sns1 dc @@VOS@@`. A `Vos = 0V` probe
reduces this to a plain wire, exactly reproducing
`../closed-loop-vref-pvt/`'s own unmodified topology — confirmed in this
run's own data (the `Vos=0` row at each PVT point matches that
experiment's already-committed `vref` value within ~0.1-0.2%: `typ`
1.1654 V here vs. 1.16677 V there, `wcs` 1.1403 V vs. 1.14161 V, `bcs`
1.2004 V vs. 1.20184 V — the small residual is expected, not a bug: this
check's `.op` is a `.nodeset`-seeded fixed-point solve, while
`../closed-loop-vref-pvt/` measures a full `vdd`-ramp transient at
`t=2ms`/`t=3ms`, so the two are independent numerical paths to (very
nearly) the same answer, not the same computation repeated; see
`records/<record-id>.csv`'s `vos_tag=0` rows against
`../closed-loop-vref-pvt/records/*.csv`).

`XMSENSE` (the startup circuit's sense device) is deliberately left on
the real `sns1`, not `sns1_amp` — `bandgap_startup` is not part of "the
amplifier" the offset probe models, and `design/bandgap_top.sch` itself
only wires the amplifier's own inputs to the sense nodes; sensing the
amp-internal offset-shifted copy of `sns1` for a device outside the
amplifier would not represent any real signal in this circuit.

## DC bias

Same `.nodeset`-seeding technique
[`../loop-gain-phase-margin/`](../loop-gain-phase-margin/README.md) and
[`../closed-loop-psrr/`](../closed-loop-psrr/README.md) both use, seeded
from `../closed-loop-startup/`'s own committed per-corner converged
transient endpoint for the **real** (`Vos=0`) circuit — a useful
Newton-Raphson initial-guess hint even for the `Vos != 0` runs, which are
*expected* to converge to a nearby but genuinely different equilibrium
(that shift is the effect under test).

## Pass/fail criteria

Deliberately **not** "`.op` landed near its `Vos=0` seed" — an offset
probe is supposed to move the operating point away from that seed, so
reusing `../closed-loop-psrr/`'s exact check would fail every non-zero
`Vos` point by design and prove nothing. Instead, a point is `PASS` only
if:

1. **`.op` converges** and every probed quantity comes back (`klt sim`
   grades the corner `pass`; through the legacy runner this was `ngspice`
   exit 0 with no model-load error).
2. **The loop is still genuinely closed around its own (possibly
   `Vos`-shifted) equilibrium**: `|v(sns2) - v(sns1_amp)| <= 0.02 V` —
   confirms the amplifier's own high gain is still forcing its two real
   inputs together despite the injected offset (i.e. this is a real
   closed-loop DC operating point, not a railed or divergent one). All 9
   points in this run land far inside this bound (worst case 0.68 mV,
   `loop_err_v` column) — more than an order of magnitude tighter than
   the 20 mV tolerance, consistent with the ~45-47 dB DC loop gain
   `../loop-gain-phase-margin/` independently measured for this design. On
   the resized mirror it is 0.16-0.37 mV (§"Resized-amplifier re-run").
3. **`vref` lands in a plausible in-range band** (`0.3 V <= vref <= vdd`)
   — not railed to a supply or to 0 V.

Since the `klt sim` conversion these three are the request's own
`limits` (`testbench/closed_loop_offset.request.json.tmpl`), unchanged in
value, so the run's own report grades them; `loop_err_v` is formed inside
the engine from the two node vectors rather than by subtracting two printed
values.

## Results (this repo's own committed record)

9/9 points PASS. `vref` sensitivity to the amplifier's own input-referred
offset is essentially flat across the three PVT points swept:

| corner (typ 27°C/3.30V etc.) | `dVref/dVos` (V/V) |
|-------------------------------|---------------------|
| `typ` / 27°C / 3.30V           | 8.79 |
| `wcs` / -40°C / 2.97V          | 8.80 |
| `bcs` / 125°C / 3.63V          | 8.78 |

**Cross-checked against a hand-derived physical estimate, not just
reported as-is.** This design's core (`design/bandgap_core.sch`) mirrors
the same current through `R2` (`XR2`, `l=82.7u`) and `R1` (`XR1`,
`l=694.5u`) via three identically-sized PMOS legs. To first order, the
loop forces `sns2 ≈ sns1 + Vos` (the amplifier's own effective input
error nulled around whatever offset is injected), so the mirrored current
shifts by approximately `Vos/R2`, and `vref` (which sits across `R1` from
the same mirrored current) shifts by approximately
`Vos * (R1/R2) = Vos * (694.5/82.7) = Vos * 8.40`. The measured
`dVref/dVos ≈ 8.78-8.80` is within ~5% of that estimate — close enough to
confirm the simulated sensitivity is a real, explicable circuit property
(the resistor ratio that also sets this design's PTAT gain), not a
testbench artifact, while the small residual (higher than the pure `R1/R2`
first-order estimate) is expected from the second-order paths the
back-of-envelope estimate ignores (the mirror legs' own finite output
impedance, `Q3`'s own `Vbe` shift, and the amplifier's own finite — not
infinite — DC gain).

**What this means in plain terms**: a 5 mV amplifier input offset would
move this design's `vref` by roughly 44 mV (`5mV * 8.79`) — a real, sizable
shift relative to `vref`'s own ~1.13-1.22 V nominal range (`sim/closed-loop-vref-pvt`'s
own committed band), underscoring why an untrimmed reference like this one
(no trim network — issue #9's explicit scope cut) is offset-sensitive, and
why a future Monte Carlo pass (once that infrastructure exists) is the
right way to learn whether this specific amplifier's *real* offset,
combined with this now-measured 8.8x sensitivity, is small enough to
matter for this design's eventual application.

## Running

```bash
export PDK_ROOT=/path/to/ihp-open-pdk
export PDK=ihp-sg13g2
sim/tools/build-osdi.sh                                      # one-time: build the OSDI models
sim/closed-loop-offset/run_klt_sim.sh --sanity               # one local corner, vs the sanity anchor
sim/closed-loop-offset/run_klt_sim.sh --batch                # the 9-point grid, on the batch fleet
KLT_SIM_WORK=<the --batch work dir> \
  sim/closed-loop-offset/run_klt_sim.sh --record             # mint evidence from the enriched report
```

`--batch` runs the sanity gate first, then submits the three requests to the
fleet (resumable: a shard whose report carries a matching submission
identity is not re-submitted, #332) and leaves an enriched report in its
work dir; `--record` stores the per-point logs and netlist snapshots in the
artifact store and writes `records/<id>.{md,csv}`, the `-report.json`
envelope and `manifests/artifacts/closed-loop-offset-<id>.manifest.json`
(`../README.md` "Stored evidence"). The grid is never run as a local
`ngspice -b` loop (`../harness/README.md`).

Requires a committed `../closed-loop-startup/records/*.csv` to exist (see
"DC bias" above) — already true in this repo; no separate
`closed-loop-startup` run is required first.

See `sim/README.md` for the append-only `records/`/`corners/`/
`netlist-snapshots/` convention every experiment in this tree follows —
this experiment follows the same shape, just with a smaller (9-point, not
45-point) corner matrix (see "Scope" above for why that is deliberate).
