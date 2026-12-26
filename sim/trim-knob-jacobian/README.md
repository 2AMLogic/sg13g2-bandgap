# trim-knob-jacobian

Deterministic **second-trim-knob Jacobian bench** (issue #267): the measured
`(level, drift)` column of each candidate second trim knob, on the real
trim-bearing closed loop, at the 27 °C trim point.

The 1-point R1 trim this block carries converts a die's 27 °C level error
into post-trim temperature drift — **+0.0775 %/code** deterministically
([`../closed-loop-vref-boxtc-trim/`](../closed-loop-vref-boxtc-trim/README.md))
and **+0.0577 %/code** across the mismatch population
([`../closed-loop-vref-trim-mc/`](../closed-loop-vref-trim-mc/README.md)).
#267 asks whether a *second* knob can break that coupling. That question is
not about area or decode: it is about each candidate knob's **column** in the
`(level, drift)` plane. Two knobs whose columns are parallel span **one**
degree of freedom between them no matter how much silicon the second one
costs, and the 2×2 solve for (level, drift) is singular. This bench measures
that column per candidate, so the evaluation in
[`../../design/bandgap_trim_second_knob.md`](../../design/bandgap_trim_second_knob.md)
rests on a measurement rather than on an argument.

## What this testbench claims, and what it does not

**It measures, per corner/supply group**, with
`L(k) = vref(k, 27 °C)`, `Dh(k) = vref(k, 125 °C) − vref(k, 27 °C)` and
`Dc(k) = vref(k, −40 °C) − vref(k, 27 °C)`, each knob `k`'s secant against
this run's own baseline point (`base`: code 128, no R2-branch element,
`gctat = ggain = 0` — the as-built core):

```
dlevel(k) = L(k)  − L(base)          ddrift(k) = Dh(k) − Dh(base)
ratio(k)  = ddrift(k) / dlevel(k)    <- the offset-to-drift conversion rate
```

| knob | what moves | what it stands for |
|---|---|---|
| **A** `trim_code` | the as-built 255-unit R1-side ladder's own decoded straps | the reference column — the knob #267's coupling is measured on |
| **B** R2-branch series `rppd` | an `rppd` segment of R1/R2's own `w=2u` class added in series with R2 (R2's card is never re-sized) | "a second ladder on R2 (or a joint R1/R2 code)" |
| **C** `gctat` | a behavioral VCCS `I = gctat·v(cb3)` from `vdd` into `vref`, i.e. a VBE/R CTAT current in the output branch, adding `(R1_eff/R_c)·VBE` to `vref` | "a VBE-offset / curvature trim" |
| **D** `ggain` | a behavioral VCCS `I = ggain·v(vref)`, which solves to `vref = (VBE + I·R1_eff)/(1 − ggain·R1_eff)` | a trim applied as a **scaling** of the whole reference (an output gain stage / VBE multiplier) — the "null the level without moving the PTAT gain" knob |

**It claims the columns, and the two first-principles predictions they
confirm**, against which each gate is set:

- `ratio_ptat = T(125 °C)/T(27 °C) − 1 = +0.326503`. Any knob that moves
  `vref` by rescaling a **VT-proportional** term must add drift equal to
  `level · ΔT/T`, because the volts it adds are themselves PTAT. Knobs A and
  B are both of that kind.
- `ratio_ctat = (VBE(125 °C) − VBE(27 °C))/VBE(27 °C)`, measured per group
  from this run's own `vbeq3` column (−0.1630…−0.1693). A knob that moves
  `vref` by adding a **VBE-proportional** term adds drift in the opposite
  direction — which is what makes it a second degree of freedom.

**It does NOT claim an implementation.** Knobs C and D are deliberately
**behavioral** — the same convention the ladder's own `1e-3`/`1e12` strap
cards already use to model a metal-option link rather than a drawn device.
They measure what a knob of that temperature *shape* does to the real loop,
which is what an architecture choice turns on; they do not model the branch
that would generate the current. That branch's area, quiescent current,
mismatch and PSRR cost are evaluation inputs in
[`../../design/bandgap_trim_second_knob.md`](../../design/bandgap_trim_second_knob.md),
not claims of this record. Knobs A and B move real PDK devices.

**It does not run mismatch draws** (deterministic corner sections only — the
per-die behaviour of any knob is a trim-domain MC's claim, as it is for the
as-built ladder) and is pre-layout, like every `closed-loop-*` and
`trim-*` experiment here.

## Why the knob settings are what they are

Every setting is sized to move the 27 °C level by about ±20 mV — roughly
8 LSBs of the as-built ladder: far above any solver noise, and small enough
to stay in the knob's linear regime. The run **verifies** that rather than
assuming it: knob A is two-sided (`a_lo`/`a_hi`, whose ratios must agree)
and knobs B/C/D carry a second point at twice the magnitude
(`*_ratio_2x`), because each of those three can only move the level in one
direction from a baseline that has no such element at all.

**R2 itself is never re-sized.** A drawn ladder on the R2 branch *adds*
series resistance, which is what knob B models, and keeping the committed
`XR2` card byte-identical at every point is also what keeps every netlist
snapshot's DUT signature identical — the invariant
`.github/scripts/check_evidence_formats.py`'s D2 freshness check enforces
on committed snapshots (a stored record's snapshots live in the artifact
store, where D2 cannot read them: see "Running the grid" below for how the
resized-amplifier re-run checked its own snapshots instead).

## Grid

`{typ, bcs, wcs, sf, fs}` × `{2.97, 3.30, 3.63} V` ×
`{−40, 27, 125} °C` × 9 knob points = **405 `.op` points**. The level leg of
every column is read at 27 °C (the 1-point trim temperature DR-0011
ratifies); the drift legs need the two end temperatures, so every knob point
runs at all three.

Method: one `.nodeset`-seeded `.op` per netlist — the
[`../trim-coverage/`](../trim-coverage/README.md) technique, with the seeds
read from [`../closed-loop-startup/`](../closed-loop-startup/README.md)'s own
most recent record: the `PASS` row of each process at 27 °C / 3.30 V (the
legacy loop took each (corner, temperature, supply) row; the temperature and
supply axes now ride the request, so one body per process serves the whole
27-point grid. The seed values are **not** uniform across that grid: at
`fs`/−40 °C/2.97 V the startup record's own row differs from the
27 °C / 3.30 V row by 360 mV on `fb` and 76 mV on the sense nodes.
Independence from the seed row was checked at one `typ` point only: see
"Running the grid").
The seeds are a convergence aid only: the operating point is solved on the
circuit the netlist carries. **Which** startup record the seeds came from, and which
amplifier that record simulated, is stated in each record's own
**Netlist provenance** field (the runner derives it from the seed record's
commit — it is read, not assumed): record `20261226-…`'s seeds came from
`closed-loop-startup` `20261118-082945-3e600d97`, which simulated the
**pre-resize** amplifier (`XMN1-XMN4 w=10u l=1u`), while every point of the
new record was solved on the resized cards its own snapshots carry.

Cross-check against committed evidence: the `base`-point `.op` at
typ/3.30 V/27 °C reproduces the settled value of the **same circuit** on
the same amplifier in [`../closed-loop-vref-pvt/`](../closed-loop-vref-pvt/README.md)
— 1.048814 V against that bench's record `20261224-200936-2cdf67d1`
(`vref_3ms` = 1.048810 V, the resized-amplifier re-run of issue #957), and
the runner's sanity gate pins it there before any grid is dispatched.

## Pass/fail criteria

Per point: the four shared criteria every PVT bench here applies (startup
released, loop closed, not railed, converged — `pvt_closed_loop_verdict`).

Per corner/supply group, all of:

| gate | threshold | what it establishes |
|---|---|---|
| `n_pass == n_grid` | — | no point of the group is missing |
| `\|a_dev_vs_pred_pct\|` | ≤ 5% | knob A's column IS the `ΔT/T` prediction — the coupling is a property of the knob's temperature shape, not of the ladder |
| `\|b_minus_a\|` | ≤ 0.02 | the R2-branch knob's column is **parallel** to knob A's ⇒ no second degree of freedom |
| `\|c_minus_a\|` | ≥ 0.30 | the CTAT knob's column is **independent** of knob A's ⇒ a real second degree of freedom |
| `c_ratio` | < 0 | and of the opposite sign, so the 2×2 is well conditioned |
| `\|c_lin_dev_pct\|` | ≤ 10% | the CTAT column is linear over 2× its magnitude |
| `\|d_ratio\|` | ≤ 0.05 | the scaling knob is **level-only**: it converts (almost) no offset into drift |

`records/<record-id>-jacobian.csv` carries every group's columns, both
predictions, the cold-side ratios, and the gate status.

### Measured (record `20261226-063030-9d6a83d5`, the resized amplifier; 402/405 PASS, 2/15 groups FAIL)

The current record, minted through `klt sim` on the batch fleet (issue #975).
Every point was solved with `XMN1-XMN4 w=40u l=4u`, the amplifier
`design/netlist/bandgap_amp.spice` has carried since issue #303.
**402/405 points PASS and 2/15 groups FAIL their gates** — three
points of the `fs` corner did not yield a closed-loop operating point and are
carried as the solver returned them (see "Drift" below); nothing was retuned or
re-seeded to turn them into passes.

| knob | `ratio` (13 complete groups) | prediction | verdict |
|---|---|---|---|
| A — R1 ladder | +0.3319 … +0.3352 | `ΔT/T` = +0.3265 (within 1.6–2.7%) | the reference column |
| B — R2-branch ladder | +0.3257 … +0.3297 | same `ΔT/T` | **parallel to A** (`b_minus_a` -0.0062 … -0.0055, i.e. ≤ 1.9% of A's own ratio) — **no new degree of freedom** |
| C — VBE/R CTAT injection | -0.1584 … -0.1506 | `ΔVBE/VBE` = -0.1693 … -0.1629 (within 6.4–7.6%) | **independent** (`c_minus_a` -0.4909 … -0.4853) |
| D — reference scaling | +0.0080 … +0.0119 | ≈ 0 (a scaling multiplies level and drift alike) | **level-only** |

Derived and reported in the same CSV: `tc_gain_level_neutral =
ratio_A − ratio_C` = **+0.4853 … +0.4909** — the drift a level-neutral
combination of knobs A and C buys per volt of knob-A authority, which is the
sizing input a real second knob needs.

#### Drift against the superseded record `20261002-131827-d770c09a`, and the non-PASS points

| over the 13 complete (corner, supply) groups | `20261002-131827-d770c09a` (pre-resize) | `20261226-063030-9d6a83d5` (resized) | Δ = new − old, per group |
|---|---|---|---|
| `ratio_A` | +0.3311 … +0.3348 | +0.3319 … +0.3352 | +0.0004 … +0.0009 |
| `ratio_A`, cold leg (−40 °C) | -0.2262 … -0.2245 | -0.2265 … -0.2251 | -0.0006 … -0.0003 |
| `ratio_B` | +0.3247 … +0.3291 | +0.3257 … +0.3297 | +0.0005 … +0.0010 |
| `b_minus_a` = `ratio_B − ratio_A` | -0.0064 … -0.0057 | -0.0062 … -0.0055 | -0.0000 … +0.0003 |
| `ratio_C` | -0.1584 … -0.1507 | -0.1584 … -0.1506 | +0.0000 … +0.0001 |
| `c_minus_a` = `ratio_C − ratio_A` | -0.4904 … -0.4847 | -0.4909 … -0.4853 | -0.0008 … -0.0003 |
| `ratio_D` | +0.0074 … +0.0112 | +0.0080 … +0.0119 | +0.0006 … +0.0008 |
| `tc_gain_level_neutral` = `ratio_A − ratio_C` | +0.4847 … +0.4904 | +0.4853 … +0.4909 | +0.0003 … +0.0008 |
| base `vref` at 27 °C, mV | +1046.3830 … +1050.5190 | +1047.8830 … +1051.9900 | +1.2050 … +1.8030 |
| base hot drift, % | -0.5777 … -0.3331 | -0.5110 … -0.2610 | +0.0634 … +0.0750 |

- Groups: `20261002-131827-d770c09a` 15/15 PASS, `20261226-063030-9d6a83d5` 13/15 PASS; FAIL: `fs`/2.97 V (25/27 points), `fs`/3.30 V (26/27 points).
- Coverage: both records carry the same 405 (corner, supply, temperature, knob) points; `20261226-063030-9d6a83d5` has 3 non-PASS points, `20261002-131827-d770c09a` none. No point is missing; the three below are reported as the solver returned them (not retuned, not re-seeded):

| point | T (°C) | VDD (V) | status | knob | `20261002-131827-d770c09a` `vref_v` | `20261226-063030-9d6a83d5` `vref_v` |
|---|---|---|---|---|---|---|
| `fs_base` | -40 | 2.97 | FAIL | base | `1.046672e+00` | `1.004023e-01` |
| `fs_a_hi` | -40 | 2.97 | FAIL | a_hi | `1.061779e+00` | `9.708038e-02` |
| `fs_a_lo` | 125 | 3.30 | FAIL | a_lo | `1.015861e+00` | `—` |

- The two FAIL groups are the two that contain them (an incomplete group is FAIL by `n_pass == n_grid`, its cells written as 0), so every range above is over the 13 complete groups; at the 13 matched conditions every column keeps its sign, its ordering and its verdict, and the largest per-group movement is the Δ range in the last column.


### Superseded: record `20261002-131827-d770c09a` (pre-resize amplifier, XMN1-XMN4 w=10u l=1u)

Kept as the audited bytes (`sim/` is append-only). Its figures, for
reference only — they are a measurement of the pre-#303 amplifier:

| knob | `ratio` (15 groups) | prediction | verdict |
|---|---|---|---|
| A — R1 ladder | +0.3311 … +0.3348 | `ΔT/T` = +0.3265 (within 1.4…2.5%) | the reference column |
| B — R2-branch ladder | +0.3247 … +0.3291 | same `ΔT/T` | **parallel to A** (`b_minus_a` −0.0064…−0.0057, i.e. ≤ 1.9% of A's own ratio) — **no new degree of freedom** |
| C — VBE/R CTAT injection | −0.1584 … −0.1507 | `ΔVBE/VBE` = −0.1693…−0.1630 (within 6.4…7.6%) | **independent** (`c_minus_a` −0.4904…−0.4847) |
| D — reference scaling | +0.0074 … +0.0112 | ≈ 0 (a scaling multiplies level and drift alike) | **level-only** |

`tc_gain_level_neutral` = **+0.4847…+0.4904** there. 405/405 PASS,
0/15 groups FAIL.

## Running the grid: `run_klt_sim.sh` (issue #975)

```bash
sim/trim-knob-jacobian/run_klt_sim.sh --sanity   # one typ/27C/3.30V base-knob point, vs the committed vref anchor
sim/trim-knob-jacobian/run_klt_sim.sh --batch    # the 405-point grid as 10 requests, on the fleet
KLT_SIM_WORK=<batch work dir> sim/trim-knob-jacobian/run_klt_sim.sh --record   # mint the record + its -jacobian.csv
```

A `--batch` run invalidates the work dir's completed report before it replaces
any artifact, so a retry that stops partway leaves nothing for `--record` to
publish until a later `--batch` completes. The two modes lock the work dir
against each other.

The dispatch hosts forbid `ngspice -b` loops, so the grid runs on the Spot
batch fleet through `klt sim`, in the [`../trim-coverage/`](../trim-coverage/run_klt_sim.sh)
pattern. The legacy `run_knob_jacobian.sh` (a hand-launched `ngspice -b`
loop carrying the pre-resize amplifier) was removed in #975; see git
history. Requires `klt`, the PDK (`sim/env.sh` resolves `PDK_ROOT`) and at
least one committed `sim/closed-loop-startup/records/*.csv` (the `.nodeset`
seeds).

The grid is **10 requests**: one body per process × two knob families, each
request sweeping the 3 × 3 temperature/supply grid natively
(`corners.temperature_c`; `corners.supply_v` alters the fixture's plain DC
source `Vvdd`) — 63 and 18 units per request. The `.nodeset` seed is baked
into each body (the `PASS` row of that process at 27 °C / 3.30 V), and the
runner image's single-models.lib carries one process per request
(klayout-tools#2668). On the knob axis:

- **Knobs A, C and D are numeric parameters of one circuit**, so the seven
  points `base, a_lo, a_hi, c_1, c_2, d_1, d_2` are seven `corners.params`
  rows (klayout-tools #3035) of ONE request — the body's top-level
  `.param trim_code / gctat / ggain`, which each row alters before its own
  `.op`. The ladder's own subcircuit-local `.param trim_code` is hoisted to
  the top level for that, the same klt-path deviation as `../trim-coverage/`.
- **Knob B is structural** — an `rppd` element added in series with R2, which
  no parameter of the as-built circuit can express (`base` IS the as-built
  core) — so it is a second body family per variant, whose two rows `b_1,
  b_2` alter that element's length (`corners.params.r2t_l`). R2's own card
  is byte-identical in both families.

**The seed row did not move the answer at the tested `typ` point.** The base knob at typ/−40 °C/2.97 V
was solved locally with three seed rows — the legacy per-point row
(−40 °C / 2.97 V), the runner's row (27 °C / 3.30 V), and each axis on its
own — and `vref`, `fb`, `sns1`, `sns2` and `VBE(Q3)` are identical to all six
digits `klt sim` prints in every case (`vref` = 1.048196 V). This says nothing
about other corners: **whether the seed choice plays a part in the three `fs`
failures is open.** The 10 requests
go to the fleet as one `klt sim --batch-set` with at most `KJ_MAX_IN_FLIGHT`
(default 3) members in flight:
a pending launch reserves up to 32 vCPU against the fleet's shared budget
while a request's units take seconds, so more members in flight reserve more
than the budget holds and refuse each other's launches.

Each point's knob is read back from the request family and the `params`
echo `klt sim` reports per corner (a corner whose echo names no knob point
is refused), the merge requires every shard's committed submission identity
(a verified submitted body; `KLT_SIM_ALLOW_UNBOUND_REPORTS` does not apply to
this bench), requires each shard report's `netlist_sha256` to be that body's
digest and every returned corner to sit on a requested `Vvdd` and temperature, binds the one seed record they were submitted with into the merged
report (which `--record` reads back), relabels it `<process>_<knob>` — the `corner_label`
grammar the committed records and `../tools/project_trim_strategies.py`
read — and the enrichment forms `dvsns_v` and re-grades the closed-loop
verdict. Mechanics: [`../harness/trim_knob_jacobian_klt.py`](../harness/trim_knob_jacobian_klt.py);
its self-test reproduces the superseded record's own `-jacobian.csv`
byte-for-byte from that record's rows, which is what makes the two digests
comparable cell for cell.

The **sanity gate** pins the base knob at typ/27 °C/3.30 V to the
resized-amplifier vref of [`../closed-loop-vref-pvt/`](../closed-loop-vref-pvt/README.md)
record `20261224-200936-2cdf67d1` (1.04881 V ± 0.5 mV; it was 1.04728 V on
the pre-resize cards) before any grid is dispatched.

Writes append-only evidence under `records/<record-id>.{md,csv,-jacobian.csv,-report.json}`
and `manifests/artifacts/trim-knob-jacobian-<record-id>.manifest.json`; the
per-point logs and netlist snapshots are in the fleet artifact store (issue
#379), so the record has **no** committed `corners/` or `netlist-snapshots/`
directory — see [`../README.md`](../README.md), "Stored evidence".

**The record and its `-jacobian.csv` publish under one id, or not at all.**
`--record` (`trim_knob_jacobian_klt.py record`) does three things in order:
first it reads every one of the 405 *simulated* decks back — the very snapshot
text `klt_sim_evidence.py` then stores, with no deck file reopened — with the format
checker's own `spice_instances` / `dut_signature` and refuses to publish
unless each carries `bandgap_core`, `bandgap_trim`, `bandgap_amp` and
`bandgap_startup` device for device (the D2 freshness check a stored record
otherwise escapes, moved in front of publication: a campaign of a superseded
DUT leaves nothing behind); then it derives the `-jacobian.csv` from the rows
the record CSV itself holds, and hands both to `emit`, which installs them
together. A FAIL — a point, a group, a gate — is published and reported,
never withheld. The same read-back then runs once more on the **stored**
snapshots (`verify-stored`: all 405 fetched with `klt artifact get`,
hash-verified against the manifest), so the check answers for the bytes in
the store, not only for the files the runner had in hand:

```bash
python3 sim/harness/trim_knob_jacobian_klt.py verify-stored trim-knob-jacobian <record-id> \
    --manifest manifests/artifacts/trim-knob-jacobian-<record-id>.manifest.json --repo-root .
klt artifact verify manifests/artifacts/trim-knob-jacobian-<record-id>.manifest.json
```

To replay a snapshot of record `20261226-063030-9d6a83d5`, restore the
snapshots and repoint a **working copy**. That record was minted before the
runner relocated OSDI paths, so its `pre_osdi` cards name the fleet image's
`/opt/pdk` (checked on `bcs_a_hi_-40c_2.97v.spice`; the same runner step
produced the others). With `PDK_ROOT` set (`source sim/env.sh`):

```bash
klt artifact get manifests/artifacts/trim-knob-jacobian-20261226-063030-9d6a83d5.manifest.json \
    --all --prefix sim/trim-knob-jacobian/netlist-snapshots/ -o <restore-dir>
cp -r <restore-dir> <replay-dir>
find <replay-dir> -name '*.spice' -exec sed -i \
    "s|^\([[:space:]]*pre_osdi[[:space:]]\+[\"']\?\)/opt/pdk/|\1${PDK_ROOT}/|" {} +
```

Edit only the copy: the restored files are the evidence, and an edited one no
longer matches its manifest digest. Any `${PDK_ROOT}` left in a snapshot must
also resolve to the reader's PDK.

```bash
python3 sim/harness/trim_knob_jacobian_klt.py compare \
    --new  sim/trim-knob-jacobian/records/<new>-jacobian.csv --new-record  sim/trim-knob-jacobian/records/<new>.csv \
    --old  sim/trim-knob-jacobian/records/20261002-131827-d770c09a-jacobian.csv \
    --old-record sim/trim-knob-jacobian/records/20261002-131827-d770c09a.csv
```

sets the new record beside the one it replaces, group by group at matching
conditions (an incomplete group or undefined secant shows `—` and enters no Δ
range) (the "Drift" table above is its output).
