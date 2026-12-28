# closed-loop-vref-boxtc-trim

Post-trim **box-method temperature-coefficient bench** (issue #229) — the
post-trim TC re-measurement DR-0011's ±0.5% trimmed budget obligates:
*"a post-trim TC re-measurement bounding the trim-induced TC degradation
(DR-0011's ±0.5% budget carries ~0.17% headroom for it — an estimate to
verify, not a measurement)"*.

It is [`../closed-loop-vref-pvt-boxtc/`](../closed-loop-vref-pvt-boxtc/README.md)'s
claim re-pointed at the trim-bearing core with a trim-code axis, on the
same 8-temperature grid and the same box formula. The DUT is R1 base
`l=37.2u` + the 255-unit ladder (subcircuit copied device-for-device
from `design/netlist/bandgap_trim.spice`), the code swept per point via
the subcircuit-local `.param trim_code`.

### Method: .op grid + per-corner transient validation

The grid points run as `.nodeset`-seeded `.op` draws (the
[`../closed-loop-vref-mc/`](../closed-loop-vref-mc/README.md) technique;
intermediate temperatures fall back to the nearest seeded temperature —
the `.nodeset` is a Newton hint, not an acceptance criterion). One full
transient validation point per process corner (code 128, 27 °C, 3.30 V —
200 µs ramp, 3 ms hold, the #222 settledness convention) must agree with
the same point's `.op` to ≤ 0.1 mV; that tran↔op equivalence is the
bench's own internal cross-check (this netlist's aids-free tran and `.op`
were verified to agree to 5 significant figures during bring-up — see
"Solver options" below), and the `*_tranval_*` rows in each record's
parsed CSV re-demonstrate it per corner inside the committed evidence: a
`*_tranval_*` row PASSes only if it settled (|vref(3 ms) − vref(2 ms)| ≤
1 mV) **and** |`vref_3ms_v` − `vref_op_v`| ≤ 0.1 mV, with the `.op` value
it was compared against (`vref_op_v`) and the difference (`vref_op_delta_v`)
in the row.

### Solver options (one deliberate deviation from the #222 bench)

`rshunt=1e9` / `gmin=1e-9` — the pre-trim bench's convergence aids — are
**dropped** here (`reltol=5e-3` + `tran 50n`, the #149 timestep-stiffness
pair, are kept). The aids assume a circuit with a handful of
high-impedance nodes; the ladder adds 254 interior series nodes, and at
1 GΩ ‖ 1 nS each they leak a measured ~0.55 µA out of the output branch:
at code 128 / typ / 27 °C the settled transient reads 1.01206 V **with**
the aids vs 1.04728 V without — a 37 mV artifact (and the pre-trim
circuit itself reads 2.2 mV high at 125 °C with them, A/B-tested by
stripping the aids from the committed #222 snapshot netlist). Without the
aids, this bench's settled transient agrees with a plain `.op` of the
same netlist to 5 significant figures (verified at typ/27 °C and
typ/125 °C) — that tran↔op equivalence is the bench's own internal
cross-check, and its code-128 rows are what `sim/trim-coverage/`'s `.op`
rows reproduce at the shared points.

## Why a code axis — and what the ±1-code gate does and does not bound

The core's one knob sets both the output level and the TC (the R1/R2
ratio is the PTAT gain), so the post-trim TC cannot be read off the
pre-trim bench: it has to be measured through the ladder, per code. That
is the code axis.

The gated band is ±1 code around the schematic default (128) because the
gate is a **local sensitivity check, not a population claim**. What it
bounds: the box-TC change a **1-code mis-aim of the trim itself** causes —
±½ LSB of quantization plus the chord-fit aim error (bounded <~0.4 LSB by
`sim/trim-coverage/`'s measured full-scale curvature) — on deterministic
corners, against DR-0011's headroom for trim-induced TC drift. The gate
number is under "Claim gate" below.

What it does **not** bound: the trim-induced TC of a real population. This
section used to say it did, from the premise that the mismatch
population's errors are PTAT-shaped, so a correctly-trimmed die sits at
**its own** TC-null whatever `code*` it lands on, hence within ~1 code of
the default. Measured, that premise is false: a 1-point trim **converts
the non-PTAT part of a die's level error into post-trim drift**, +0.0577
%/code across the population against the +0.0775 %/code deterministic
detuning slope — see
[`spec/decision-records/0013-second-trim-degree-of-freedom.md`](../../spec/decision-records/0013-second-trim-degree-of-freedom.md),
and the note atop
[`../../design/bandgap_trim_network.md`](../../design/bandgap_trim_network.md)
marking its §2–§3 TC-null premise superseded. A trimmed die lands at its
own `code*` tens of codes from 128: the committed trim-domain MC records
span codes **90…229** (as built,
`../closed-loop-vref-trim-mc/records/20260930-232155-affdefe`) and
**94…175** (resized core, re-aimed rule,
`../closed-loop-vref-trim-mc/records/20261030-162252-3158d1b9`). The
±1-code gate therefore says nothing about the TC those dies carry.

The population-level evidence is the trim-domain MC,
[`../closed-loop-vref-trim-mc/`](../closed-loop-vref-trim-mc/README.md):
it trims each die with its own `code*` and gates 3σ of the maximum
temperature deviation at 0.5 %. On the resized, re-aimed core it measures
0.89–0.94 % and **fails** that line
([`spec/decision-records/0019-core-resize-and-reaimed-trim.md`](../../spec/decision-records/0019-core-resize-and-reaimed-trim.md)).
This bench does not re-litigate that: the gate cap below and
`TRIM_BUDGET_PCT` in `sim/harness/trim_mc_klt.py` both still derive from
DR-0011, unchanged.

| code | grid | role |
|---|---|---|
| 127, 128, 129 | full corner × supply × 8 temps | the ±1-code local sensitivity around the default code — **the claim gate** |
| 0, 64, 192, 255 | `{typ, bcs, wcs}` × 3.30 V × 8 temps | the TC-vs-code sensitivity slope and its saturation — reported, ungated. These rows are where the +0.0775 %/code deterministic detuning slope DR-0012 and DR-0013 quote is read from; real trimmed dies sit across this range (90…229 as built, 94…175 resized and re-aimed), not inside the ±1-code band |

**Claim gate**: the worst ±1-code box-TC delta vs the code-128 baseline,
over the full corner/supply grid, × the 98 °C span from the 27 °C trim
point, must stay inside the ~0.175% headroom DR-0011's budget table
carries for trim-induced TC drift (0.5% − 0.20% TC drift − 0.125%
quantization) — i.e. a delta cap of 0.175 % × 10⁴ / 98 °C = **17.86
ppm/°C**, the value every record's `-trimdtc.csv` has carried in its
`gate_ppm_c` column. It is the local bound above, not a bound on a
trimmed population. (This paragraph used to say "~18.75 ppm/°C"; the
runner never computed that figure, and `sim/harness/README.md` quotes the
18.75 spelling in its precision table. The gate is unchanged — #973
corrected the prose to the enforced value.)
`records/<record-id>-trimdtc.csv` carries each group's delta and gate
status.

## Grid

Codes {127, 128, 129} × `{typ, bcs, wcs, sf, fs}` × 8 temperatures ×
`{2.97, 3.30, 3.63} V` (360 points, the gated near-band) + codes
{0, 64, 192, 255} × `{typ, bcs, wcs}` × 3.30 V × 8 temperatures (96
points, the ungated far-code slope bounds) — 456 `.op` points — plus the
5 transient validation points: 461 points. (The code axis is the
multiplier: 3.8× the pre-trim boxtc bench's 120.) The grid is the
request plan in `sim/harness/boxtc_trim_klt.py` (`shard_plan()`); the
`TRIM_CODES` scoping knob of the legacy `run_pvt_sweep.sh` went with that
script — a scoped re-run is a smaller `shard_plan()`.

## What this testbench claims, and what it does not

**It claims**: `vref`'s box-method TC
(`1e6·(vmax − vmin)/(165·vref(27 °C))` over the 8-point grid's sampled
extrema) per (corner, code, supply) group, through the real closed loop
with the real ladder at each code, and the ±1-code box-TC delta vs the
code-128 baseline — the local sensitivity bound under "Why a code axis",
not the trim-induced TC of a trimmed population. NOT a claim against a
different target — the ratified TC row (< 50 ppm/°C target) is unchanged
by this record.

**It does not** run mismatch draws (deterministic sections only — the
per-die trimmed spread, and with it the trim-induced TC of a real
population, is the trim-domain MC's claim,
[`../closed-loop-vref-trim-mc/`](../closed-loop-vref-trim-mc/README.md))
and is pre-layout, like every `closed-loop-*` experiment here.

## Pass/fail criteria

Identical to `../closed-loop-vref-pvt-boxtc/`'s four criteria (startup
released, loop closed, not railed, settled) — a point that is not a
genuine settled closed-loop operating point contributes no `vref` to its
group's box, disclosed as `n_pass < n_grid` in
`records/<record-id>-boxtc.csv` and justified from this record's own
committed flanking points, never a scratch re-run.

## Cold start (the `klt sim` harness, issue #973)

```bash
export PDK_ROOT=/path/to/ihp-open-pdk   # parent of ihp-sg13g2/
export PDK=ihp-sg13g2
sim/tools/build-osdi.sh                 # one-time
sim/closed-loop-vref-boxtc-trim/run_klt_sim.sh --sanity   # one local .op vs the anchor
sim/closed-loop-vref-boxtc-trim/run_klt_sim.sh --batch    # the 461-point grid, on the fleet
KLT_SIM_WORK=<work dir> sim/closed-loop-vref-boxtc-trim/run_klt_sim.sh --record
```

Requires ngspice plus the OSDI models (the sanity point) and a reachable
batch fleet (the grid); the `.nodeset` seeds come from the newest
`sim/closed-loop-startup/records/*.csv`. Writes append-only evidence under
`records/<record-id>.{md,csv,-report.json}` with the per-point logs and
netlist snapshots in the artifact store
(`manifests/artifacts/closed-loop-vref-boxtc-trim-<record-id>.manifest.json`),
plus the two companions `records/<record-id>-boxtc.csv` and
`records/<record-id>-trimdtc.csv` — see [`../README.md`](../README.md)
"Stored evidence". The legacy `run_pvt_sweep.sh` loop, its own transient
template and the `sim/trim-coverage` `.op` template it borrowed were
removed in #973 (see git history): all three still carried the
pre-resize amplifier, and a legacy writer cannot mint a record (DR-0015).

### How the grid is expressed

Mechanics: [`../harness/boxtc_trim_klt.py`](../harness/boxtc_trim_klt.py);
the decision record is [`../harness/README.md`](../harness/README.md).

- **54 `.op` requests + 5 transient requests, one `klt sim --batch-set`.**
  The code rides `corners.params.trim_code` (a top-level `.param` in the
  body) and the temperature rides `corners.temperature_c` natively inside a
  *seed-temperature variant*. The supply and the `.nodeset` seeds are baked
  into the body because the seeds differ per (process, supply, seed
  temperature), and the runner image's single `models.lib` carries one
  process per request (klayout-tools#2668) — so one request per (process,
  supply, seed temperature): 45 for the near band, 9 for the far codes.
- **The seed-temperature variants are the legacy mapping, kept.** The
  startup seed grid is {-40, 27, 125} °C; the legacy runner seeded -20/0 °C
  from the -40 °C row and 75/100 °C from the 125 °C row. Three variants per
  (process, supply) reproduce that exactly (-40/-20/0, 27/50, 75/100/125)
  instead of collapsing the whole 8-point grid onto one seed.
- **The transient validation points** are 5 single-corner requests with the
  legacy fixture unchanged: the PWL ramp is the convergence path (no
  `.nodeset`), `reltol=5e-3` + `tran 50n 3m`, no `rshunt`/`gmin`, no `klu`
  (the 27 °C corner is not the hot one issue #469 re-solved).
- **Verdicts.** Every `.op` point is graded by the closed-loop verdict
  (startup released, loop closed, fb not railed — the one copy in
  `sim/harness/enrich_pvt_report.py`); every `*_tranval_*` point by the
  tran↔op gate above. A non-converged solve stays a FAIL row with its
  diagnostic. `--record` derives the companions before publishing and
  installs them with the primary record under one id, or publishes nothing.
  The companions are ports of the legacy awk blocks: the
  committed `-boxtc.csv` / `-trimdtc.csv` of record `20261001-043806-729d889`
  regenerate byte for byte from the module (`test_boxtc_trim_klt.py`), and
  the box span is shared with `sim/harness/boxtc_companion.py` rather than
  restated.
- **Precision.** `.op` values arrive as `print` output at 7 significant
  figures, the same as the legacy `.op` scrape; the transient `.meas`
  values at 6, the same as the legacy `.meas`. The derived `dvsns_v`,
  `vref_settle_delta_v` and `vref_op_delta_v` are differences of reported
  operands.

### Sanity anchor

`--sanity` runs one local `.op` at typ/27 °C/3.30 V/code 128 and requires
`vref_v` within ±0.5 mV of `ANCHOR_VREF_V` before any grid is dispatched
(`sim/harness/sanity_anchors.py`, issue #458). The anchor is **measured on
the resized amplifier**: 1.048814 V. Through record `20261001-043806-729d889`
it was 1.047278 V, the pre-resize amplifier (issue #303 moved it +1.5 mV;
issue #957 re-stamped the sibling benches the same way). The tolerance is
the bench's unchanged band. A host whose ngspice cannot load the SG13G2
OSDI models sets `KLT_SIM_SANITY_BACKEND=batch` (still one point).

The transient path is gated **after** the campaign rather than before it:
the anchor's own transient twin is grid request `tran-typ-3p30-s27`, and
`boxtc_trim_klt.py validate` (run at the end of `--batch`, and repeated by
`record`) refuses to mint a record unless the report holds all 461 expected
identities and that point's measurements are finite, settled, and inside the
0.1 mV gate against the matching `.op` point. A broken transient fixture therefore never
reaches a record, and costs five fleet jobs, not the grid.

### Nodeset provenance

The `.nodeset` values are the `fb_final_v` / `sns1_final_v` /
`sns2_final_v` / `vref_final_v` columns of the newest
`sim/closed-loop-startup` record at preparation time
(`sim/harness/klt_sim_preamble.sh`'s `klt_sim_newest_seed_csv`: newest by
filename, companions skipped). Each record states which seed record it
used and **which amplifier that record simulated** — read from the startup
experiment's body template at the seed record's own commit, never assumed.
`--batch` writes this, the amplifier cards, `MSENSE` width and the request
and body hashes to `binding.json` in the work directory (`--sanity` never
does). The merge checks each shard's submission identity against it, and
`--record` checks the report and every simulated deck against it.
For the #973 re-run that is `20261118-082945-3e600d97`, which simulated
the **pre-resize** amplifier. Its seeds sit within 0.2 % of the resized
amplifier's operating point (typ/27 °C/3.30 V, code 128: seed `fb`
2.49682 V against a settled 2.496376 V, seed `vref` 1.04728 V against
1.048814 V), which is what a Newton initial guess is for. Nothing accepts a point on the strength of its seed: every grid
point is re-graded by the closed-loop verdict and the transient points
(ramped from 0 V, unseeded) pin the `.op` to 0.1 mV.

### Amplifier geometry

`boxtc_trim_klt.py prepare` refuses to write a request if either body
template's `XMTAIL`, `XMP1`–`XMP4` or `XMN1`–`XMN4` card differs from
`design/netlist/bandgap_amp.spice` in model or parameters (node names are
not compared: the bench rewires the amplifier's ports). The record's
**Devices** field restates those cards as bound at preparation time, and
`--record` refuses a report whose simulated decks carry anything else.
For a *stored* record CI's DUT freshness check does not read the snapshots
(they are in the artifact store), so the check to make on a new record is
the one the #973 pull request makes: fetch every snapshot the manifest
names and compare the nine cards against the netlist.
