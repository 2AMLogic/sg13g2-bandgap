# sim/harness — the corner-grid harness decision (issue #275)

Every one of this repo's 23 experiments runs its PVT grid through a
`run_pvt_sweep.sh` shell loop that invokes `ngspice -b` once per point: 45
points for the `.op`/AC benches, 120 for the box-TC transients at up to 600 s
each. **The dispatch hosts this repo's agents run on forbid that** — their
operating rules direct multi-corner work to `klt sim`'s batch backend
(`KLT_SIM_BACKEND=batch` is exported there) and single corners only to the
local engine. So the five PEX re-runs #275 asks for could not be started
until the harness question was answered, and the answer is shared by every
other sim issue on those hosts.

This directory is that answer, as working code rather than a plan.

<!-- toc -->
- [Decision: `klt sim` (option 1), with an adapter](#decision-klt-sim-option-1-with-an-adapter)
- [What is proven, and how to re-prove it](#what-is-proven-and-how-to-re-prove-it)
- [Reported precision: 6 s.f. through `.meas`, 7 through an `.op` print](#reported-precision-6-sf-through-meas-7-through-an-op-print)
- [The batch fleet: unblocked for the probe (issue #277)](#the-batch-fleet-unblocked-for-the-probe-issue-277)
- [Resuming batch shards: submission identity (issue #332)](#resuming-batch-shards-submission-identity-issue-332)
- [Upstream friction](#upstream-friction)
- [D2 and the mask option](#d2-and-the-mask-option)
- [Writing a new `klt sim` experiment](#writing-a-new-klt-sim-experiment)
<!-- /toc -->

## Decision: `klt sim` (option 1), with an adapter

#275 offered two options and a preference order. **Option 1 is adopted**: each
grid is expressed as a `klt sim` request (`corners`/`monte_carlo`), dispatched
by `klt sim` to whichever backend the host allows, and the returned JSON
report is translated into this repo's append-only evidence layout by a single
shared adapter. Option 2 (an operator-sanctioned run host for the existing
shell loops) is **not** adopted: it would buy one grid and leave the next
issue in the same position, and it is the opposite of where the hosts' own
rules point.

Three pieces, all in this directory:

| File | Role |
|---|---|
| `klt_corner_bundle.py` | Generates the single-file ngspice corner bundle `klt sim`'s one-`models.lib` request shape requires, from SG13G2's three per-device-family corner libraries. Also `--check-preflight`, which asserts the corner→section table has not drifted from `sim/lib/pvt_preflight.sh`'s own maps. |
| `klt_sim_evidence.py` | The adapter. `klt sim` report + a per-experiment record spec → `records/<id>.{md,csv}` + `corners/<id>/*.log` + `netlist-snapshots/<id>/*.spice`. Generic over experiments; all 23 can use it. |
| `probe/run_probe.sh` | The standing self-test: one corner end-to-end, plus five assertions (below). |

### Append-only publication and interruption recovery (issue #328)

The adapter never overwrites or mutates an existing record. Before writing it
validates the record id (letters, digits, `.`, `_`, `-`, `+`; no separators,
no `..`) and the corner-id uniqueness, rejects any pre-existing
`records/<id>.{csv,md}`, `corners/<id>/` or `netlist-snapshots/<id>/` (even if
only one of them exists), and checks that every corner's log and deck is
readable. It then reserves the id by exclusively creating an empty
`records/<id>.csv`, builds the whole bundle in a `.stage-<id>-*` temp dir
inside the experiment, re-verifies any extraction binding, renames the two
artifact directories and the `.md` into place, and last atomically replaces
the placeholder with the real CSV. The CSV is the commit marker: a record
exists if and only if its CSV is non-empty. Handled errors (including
Ctrl-C) remove only what that run created and release the id.

Several paths cannot be committed with one rename, so a hard kill (SIGKILL,
power loss) can leave: a `.stage-<id>-*` directory, a zero-byte
`records/<id>.csv`, and possibly published `corners/`, `netlist-snapshots/`
or `.md` for that id. Re-running with the same id then fails by design.
Recover by hand: confirm the CSV is empty, delete the leftovers for that id
(never anything for another id), and re-run; or just use a new `--record-id`.

The pure JSON/text transforms beside the adapter (`merge_batch_shards.py`,
`fixup_batch_report.py`, `enrich_pvt_report.py`) and the adapter's own
record-shaping helpers are unit-tested by `test_harness_transformers.py`
(stdlib `unittest`, tiny temp-dir fixtures, no ngspice or PDK). CI runs it in
`.github/workflows/hygiene.yml` (issue #297):
`python3 sim/harness/test_harness_transformers.py`.

`sim/harness/` deliberately holds no `records/` directory, which is what keeps
`.github/scripts/check_evidence_formats.py` from treating it as an
experiment. Nothing here is evidence.

### Why the adapter is not optional

`klt sim`'s report is a *response document*. Three things it does not give you
that this repo's evidence format requires, each of which the adapter does and
each of which CI would otherwise catch as a format failure:

1. **The corner id.** `klt sim` names a point `typ/3.300V/27C`; this repo's
   grammar is `<process>_<temp>c_<supply>v` (`typ_27c_3.30v`), and that
   spelling has to agree with the CSV's own `temp_c`/`vdd_v` cells or check C
   fails on a set difference.
2. **A self-contained netlist snapshot.** The deck `klt sim` generates only
   `.include`s the netlist body, so copying it verbatim would commit a
   snapshot holding *no device instances at all* — and D2 parses the
   snapshot's own text for the DUT's devices. It would not fail loudly; it
   would silently downgrade a hard freshness check to "snapshots inline none
   of its instances". The adapter splices every local `.include`/`.lib` in.
3. **No absolute host paths.** The same pass rewrites surviving PDK paths to
   `${PDK_ROOT}`-relative form, so a record does not pin one machine's
   directory layout. (`klt sim` applies the same discipline to its own
   `environment.models_lib` field — klayout-tools #1261/#1274.)

Everything *narrative* in a record — Claim, provenance, the corner-matrix
sentence — comes from a per-experiment spec JSON, never from the shared
adapter. The adapter owns the mechanics and the parts CI checks; each
experiment keeps its own argument.

## What is proven, and how to re-prove it

```bash
sim/harness/probe/run_probe.sh        # ~15 s, one corner, local
```

It runs one corner (typ / 27 °C / 3.30 V) of `sim/core-open-loop-bias`'s own
committed claim through `klt sim` and asserts, in order:

1. `klt_corner_bundle.py`'s corner→section table still matches
   `sim/lib/pvt_preflight.sh`.
2. ngspice honours a `pre_osdi` card in a `.control` block reached through
   `.include` — the one deviation from `klt sim`'s netlist-body contract an
   OSDI PDK forces (see below).
3. A nested corner-bundle `.lib` resolves.
4. The measured point reproduces `sim/core-open-loop-bias`'s committed
   `records/20261001-082455-f748685.csv` row to within 2 × 10⁻⁵ V. Measured
   when this landed: `vref` 1.05271 V against the record's 1.052707 V
   (**3 µV**), `r1_ohm` 66057.1 Ω against 66057.04 Ω (**0.06 Ω**). The
   harness moves no number.
5. `klt_sim_evidence.py`'s output satisfies `check_evidence_formats.py`'s own
   `check_record()`, and its snapshot inlines **all** of
   `design/netlist/bandgap_core.spice`'s instances (285 instances inlined, 0
   of the DUT's absent) with no absolute host path.

Point 4 is worth stating plainly because it is the only thing that makes the
harness swap safe: the `.op` claim is measured as a short transient plus
`.meas tran … at=40n` (ngspice implements no `.MEASURE OP` — there is no
sweep variable for a measurement to search over, and `klt sim` rejects a
`.meas op` card before it reaches the engine). That substitution is
numerically free here to five digits, which is the evidence for it. A bench
with real settling dynamics must re-establish that for itself rather than
inherit this result.

**Five digits is where the agreement was *checked*, not where either number
runs out.** The committed record carries seven significant figures and the
`klt sim` path reports six, so the comparison in point 4 cannot be tightened
past the coarser of the two no matter how well the two agree physically. That
one-digit difference is a property of the `.meas` print format, not of the
transient-for-`.op` substitution and not of the circuit — it would be there on
a bench with no settling dynamics at all. The two limits are separate and the
next section states the precision one on its own terms, because conflating
them would read the format ceiling as physics.

## Reported precision: 6 s.f. through `.meas`, 7 through an `.op` print

**Disposition: 6 significant figures is accepted for `klt sim` records.**
Recorded here *before* #278 mints its first grid through the adapter, so that
the first committed record is not where the question gets asked. The rest of
this section is the disclosure and the arithmetic behind that disposition.

### The delta

Both paths, same host, same corner (typ / 27 °C / 3.30 V), same engine
(ngspice 46):

| quantity | legacy `core-open-loop-bias/run_pvt_sweep.sh` (`.op` print; SG13CMOS5L twin removed in #443, recoverable from git history) | `klt sim` (`.meas`) | resolution lost |
|---|---|---|---|
| `vref_v` | `1.052707e+00` | `1.05271e+00` | 10 µV |
| `r1_ohm` | `6.605704e+04` | `6.60571e+04` | 0.1 Ω |

The two agree to every digit the coarser one reports. **This is a
report-format ceiling, not a physics limit, and not an error** — the solver
resolved the seventh figure in both runs; only one of the two extraction paths
can print it.

**The boundary is the extraction call, not the runner.** Seven figures is what
a bench gets when it scrapes the `.op` print block (`extract_op_voltage`, or a
bare `grep -E '^v\(…\)'`), as `core-open-loop-bias` does. A bench that reads
its columns through `extract_measure` (`sim/lib/pvt_sed_common.sh`) is reading
a `.measure` line — the same print path `klt sim` uses — and its committed
records are **already at 6 s.f. today**: `closed-loop-vref-pvt`,
`closed-loop-vref-pvt-pex`, `closed-loop-vref-pvt-boxtc`,
`closed-loop-vref-pvt-pex-boxtc`, `closed-loop-iq` and `closed-loop-startup`
among them (e.g. `closed-loop-vref-pvt/records/20261001-085908-e5507b2.csv`
carries `2.13713e+00`). Some benches mix the two per column —
`closed-loop-vref-boxtc-trim` reads its `.op` voltages as `expr` figures at
the same 7 figures and `.meas`-es its settled `vref` — so precision is a
property of each column, not of a bench.
For every `.meas`-extracted column, moving to `klt sim` changes nothing; the
one-digit loss applies only to columns that were `.op`-scraped.

### Where the digit goes

ngspice prints `.meas` results at a **fixed 6 significant figures**, and
`.options numdgt=N` does not widen them. That is reproducible in eleven lines
with no PDK and no models at all:

```
.options numdgt=10
V1 in 0 1
R1 in out 1k
R2 out 0 2.0001k
C1 out 0 1f
.control
tran 1n 10n
meas tran vout find v(out) at=5n     $ -> vout = 6.66678e-01   (6 s.f.)
print v(out)                         $ -> 6.666778e-01         (7 s.f.)
quit
.endc
```

The exact value is `2.0001/3.0001 = 0.666677777…`. So:

- It is **not** `klt_sim_evidence.py`. The adapter formats `.6e` and is
  faithful to its input.
- It is **not** `klt sim`'s JSON report, which carries exactly what `.meas`
  printed.
- It **is** the `.meas` card, which is the only measurement form `klt sim`'s
  request schema can express — there is no `print`/`wrdata`/rawfile extraction
  form. legacy `core-open-loop-bias/run_pvt_sweep.sh` (SG13CMOS5L twin removed in #443, recoverable from git history) got seven figures because it
  scrapes the `.op` print block (`grep -E '^v\(vref\)' | awk '{print $3}'`),
  and its derived columns are recomputed in `awk` at `%.6e` from those.

**The ceiling is invisible in the record's own formatting**, which is the part
worth stating loudly. The adapter's `.6e` emits a seven-digit field whose last
digit is a padding artifact of the print format: the probe's own output is
`1.052710e+00`, a trailing zero where the `.op` path had a `7`. Nothing about
the file announces that its last digit carries no information. That is exactly
why this is written down rather than left to be re-derived by whoever next
diffs a `klt sim` record against an `.op`-scraped one.

### Why 6 s.f. is accepted

Worst case the quantization is ±5 µV per endpoint on a volt-scale node, ±10 µV
on a difference of two. Against every live claim:

| Claim | Its own scale | 10 µV is |
|---|---|---|
| `vref` PVT spread vs DR-0011's **±0.5 %** trimmed budget | ±5.25 mV on a 1.05 V reference | 0.2 % of the budget |
| Box-method TC (`*-boxtc`, DR-0010, against the ratified < 50 ppm/°C row) | measured box drift **1.5–3.5 mV** over the 165 °C span (`closed-loop-vref-pvt-boxtc` 2026-09-21: 8.90 ppm/°C at the best corner, `fs`/2.97 V; 19.77 ppm/°C worst at `wcs`/3.30 V) | ≤ 0.06 ppm/°C of an 8.9–19.8 ppm/°C result, i.e. ≤ 0.7 % |
| The ±1-code box-TC **delta cap**, 17.86 ppm/°C (DR-0011's ~0.175 % budget headroom over the 98 °C span, via `closed-loop-vref-boxtc-trim`) | a difference of two box TCs | ≤ 0.12 ppm/°C, 0.7 % of the cap |
| Untrimmed core TC, 349–376 ppm/°C (DR-0011) | — | three orders of magnitude below |
| PSRR / Zout in dB | `psrr_dc_db` 61.3862, `zout_dc_db` 96.9533 | **already 6 s.f. in the committed records** — no change at all |

Two notes on that table, because they are the reason the disposition is safe
rather than merely convenient:

- **The box-TC evidence is already formed from 6-s.f. `.meas` values.**
  `closed-loop-vref-pvt-boxtc/run_pvt_sweep.sh` (removed in #438; see git history) read each point's settled
  `vref` through `extract_measure '^v_vref_3ms'` — a `.measure` line — so its
  per-point record carries `vref_3ms_v` at 6 s.f. (`1.04758e+00`), and
  `box_tc` is computed from those values. Reproducing the committed `typ`/2.97
  row from its printed operands (`vmax` 1.04902, `vmin` 1.04747, `v27`
  1.04901) gives `1e6 * (1.04902 - 1.04747) / (165 * 1.04901) = 8.9550`, the
  committed `8.955` to the last printed digit. So the DR-0010 claim already
  rests on exactly the ceiling `klt sim` imposes; the adapter adds **no new**
  precision limit to it. (`box_tc` is still formed before its own `%.5g`
  endpoint and `%.3f` TC rounding, so no further loss enters there.)
- **The quantization is not below the noise of the printed claim**, and this
  section does not pretend otherwise: ≤ 0.06 ppm/°C lands in `box_tc`'s
  **second** printed decimal (±0.058 on `8.955` spans 8.90–9.01, reaching the
  tenths), not its third — the last two printed digits of a `%.3f` box TC are
  inside the quantization. It is immaterial relative to the *claim gates*
  (≤ 0.7 % of the smallest measured TC, 0.6 % of the ±1-code delta cap), not
  relative to the last digits of the printout.

### What the disposition does not cover

- **A claim whose margin is within ~100× of 10 µV.** None exists today. If one
  is ever written, it must establish its own precision floor rather than
  inherit this disposition — the same rule point 4 above applies to the
  transient-for-`.op` substitution.
- **A measurement formed as a difference of two large, separately-`.meas`-ed
  numbers.** Relative precision there is set by what survives the subtraction,
  not by the 6 s.f. of each operand, and can be several digits worse. Prefer a
  derived `.meas … find par('…')` evaluated inside the engine, or recompute
  from a `.op`-style column, over subtracting two reported values.
- **Re-measuring an existing record and comparing at 7 s.f.** A
  `klt sim` re-run can only ever be checked against an `.op`-scraped record
  to six figures (and an `extract_measure` record was never finer than that); `probe/run_probe.sh`'s 2 × 10⁻⁵ V anchor tolerance is
  set with that in mind and must not be tightened below the ceiling.

Filed upstream as **klayout-tools#2681** (see Upstream friction below), which
asks for an extraction path not bounded by `.meas`'s print format — rawfile or
`print`-block extraction — and, failing that, for the ceiling to be stated in
the `measurements` contract and surfaced as a report field so a consumer can
pin it as provenance instead of discovering it by diff. If that lands, these
records can be re-minted at full solver precision with no change to any
request.

## The batch fleet: unblocked for the probe (issue #277)

**Status 2026-10-02: the blocker below is cleared.** 2AMLogic/2am#1885
merged (one pinned artifact: ngspice 46 + `ihp-sg13g2` 0.3.0 + compiled
PSP103/`r3_cmc`/`mosvar` OSDI), the rebaked AMI
`ami-0e40e3245f1923ac8` (`eda-batch-runner-20261002-9be0e73ca350`) is the
batch launch template's default (v4), and the one-corner probe then ran the
whole chain on the fleet itself, through a `run_probe.sh --batch` mode. That
mode was retired in #959: the experiment runners submit to the fleet
themselves, and the probe is local-only.

First green run (kept here as the acceptance record for #277): job
`klt-sim-de1e381c615c` on `i-030b9a8c0e4d2e98c` (c7i.8xlarge spot,
us-east-1b, that AMI, ngspice 46, job exit 0) reproduced
`sim/core-open-loop-bias`'s committed typ/27C/3.30V point to **3 µV** on
`vref` and **0.06 Ω** on `r1` — the same deltas the local engine gives — so
`ihp-sg13g2` resolves on a batch instance with loadable OSDI models and the
harness moves no number there either. The retired mode's mechanism was this:
the runner image pins klt 0.5.0, whose request schema cannot carry a multi-file corner bundle, so the batch request selected the
HBT corner PDK-relatively through `models` and added the other two families
as body-level `.lib` selection cards against the baked root. That bridge was
**single-corner-shaped by construction** (body cards cannot vary per
corner): the five-corner grids are expressed as the per-process /
per-process-per-supply sharded request sets the experiment runners own —
see "Status of the five PEX re-runs" below for that bridge and for the
correction to this section's earlier pin-bump-waits claim (0.5.0 *does*
carry per-section corner libraries; what it cannot do is span the PDK's
three per-family corner *files* in one request).

### The 120-point grid vs `BATCH_MAX_JOB_SECONDS` (disposition, #277 AC3)

The fleet's per-job ceiling stays **3600 s** (2am#1885 deliberately left it
alone, and nothing here asks for a raise). The 120-point box-TC transient
grid at up to 600 s per point is expressed as **`klt sim`'s fleet sharding**
(`hosts > 1`: one batch job per contiguous shard, merged deterministically),
never as one serial job. The arithmetic, anchored on the probe run's own
instance class: a job runs one ngspice per physical core (the job command
passes `--max-workers "$EDA_PHYSICAL_CORES"`), the observed class has 16
physical cores, so `hosts=2` runs 60 points per job in ⌈60/16⌉ = 4 waves —
≤ 2400 s wall, 20 min inside the ceiling. A smaller instance from the
diversified pool means more waves, so the rule for that grid is: choose the
shard count so ⌈points-per-shard / physical-cores⌉ × 600 s keeps headroom
under 3600 s, and if the acquired instance is smaller than expected, raise
the shard count — not the ceiling.

**What must not happen in the meantime:** nobody should "just run the grids"
by looping `ngspice -b` on a dispatch host, or by widening
`probe/run_probe.sh`'s one corner. That is the rule this whole directory
exists to respect.

One note for a future reader re-checking the fleet state above: a plain
`batch-fleet-provision.sh plan` run from a dispatch host reports the bucket,
launch template and AMI as **absent**, because it defaults to
`BATCH_ADMIN_PROFILE=2am-admin`, which has no credentials there. That is a false
negative — re-check with `--profile batch-runner-submit` before concluding the
fleet does not exist.

### History: what blocked the grids until 2026-10-02

The five grids were not re-run by #275's PR, and the five waivers in
`sim/evidence-freshness-waivers.json` were deliberately left in place,
because `klt sim --backend batch` could only run on a PDK already baked into
the batch fleet's AMI, and the SG13G2 PDK was not one of them. Checked
against the live fleet rather than inferred (2026-10-01, `klt`
0.6.0+gf0615edf6037):

| What | State then |
|---|---|
| Job bucket, launch template, security group, submit identity | **present** — `aws sts get-caller-identity --profile batch-runner-submit` resolves, the bucket lists, and it already holds prior `klt-sim-*` job trees. The fleet is real and has run `klt sim` before. |
| Pinned AMI | **present** — `eda-batch-runner-20260921-…` (`Component=eda-batch-runner`), 2026-09-21. |
| PDKs on that AMI | **`sky130A` + `gf180mcuD` only** — `2am`'s `infra/aws/batch-image-pins.env` pinned `PDK_VARIANTS="sky130A gf180mcuD"` under `BAKED_PDK_ROOT=/opt/pdk`. No `ihp-sg13g2`. |
| OSDI models on that AMI | **no bake step existed** — and SG13G2 needs one: IHP-Open-PDK v0.3.0 ships the PSP103/r3_cmc/mosvar Verilog-A *sources*, not compiled `.osdi` binaries. |
| Shipping the PDK as a job input instead | **not expressible** — `klayout_tools.sim_batch._build_batch_job_spec` ships exactly two inputs (the netlist's include closure and the request document); `models.pdk`/`models.pdk_root` are passed as *names* for the instance to resolve locally. There is no extra-inputs field (klayout-tools#2668). |

The remedy was a change to the fleet image spec in `2AMLogic/2am`, tracked
and closed as **#277**. The five grid re-runs themselves are **#278**, which
depends on #277 and carries the remaining template work (a PEX netlist-body
*generator*, the hub-tag renumbering, the illegal merged-tap-net name,
`XRU<n>` naming for D2, the transient `save` card, and #272's one-point
sanity anchor).

## Status of the five PEX re-runs (issue #278)

**Landed: the generator, for both cells.**
`sim/tools/gen_pex_netlist_body.py` turns each committed extraction plus
its design netlist into a complete body: hub tags read off each device
card, the merged tap net renamed to `tn0`, the 255 ladder units under
their `XRU<n>` names (D2), `XM*`/`XR*` names matched against the
schematic, the three bipolars spliced from the schematic, no
`XXTRIM`/`RS<bit>`. `--cell top` adds the assembled block (three subckts
flattened, gate/non-rail-terminal MOS matching across the amp and startup
devices, the `FB|OUT`/`IN_N|SNS1`/`IN_P|SNS2` merged label nets renamed
to `fb`/`sns1`/`sns2`, and the `Vmkfb` drain split every closed-loop
bench measures through). `--ammeter DEVICE:TERMINAL:NAME` cuts a 0 V
ammeter into any device terminal -- the only place a terminal can be cut
correctly -- which is how the core bench's per-leg currents exist at all.
It self-checks that each generated ladder is one closed 255-unit chain
(`sim/tools/test_gen_pex_netlist_body.py`, run in CI).

**Landed: the per-process batch bridge, and the grids through it.** The
correction this section owed its previous reader: the pinned klt 0.5.0
*does* carry `corners.process` per-section bundle entries (klayout-tools
#2538, in the v0.5.0 tag) -- but that feature selects multiple sections
of ONE `models.lib`, and SG13G2's corner set spans three per-device-family
*files*, which remains inexpressible on the runner (klayout-tools#2668:
`models` resolves on the executing host; a generated bundle cannot ride as
a job input). The grids therefore do NOT wait on the pin bump: each
experiment's `run_klt_sim.sh` widens that single-corner bridge
into a **per-process** (core bench) or **per-process-per-supply**
(closed-loop benches) set of `klt sim --backend batch` requests, sweeping
the temperature axis (and, where the fixture allows `alter`, the supply
axis) natively within each request, then merges the reports
deterministically (`sim/harness/merge_batch_shards.py`, the same
shard-merge contract `remote.hosts > 1` applies one level down; every merge
states its expected grid -- the SG13G2 PEX driver through
`pex_merge_shards.py`, which derives the axes from the request template
against `klt_corner_bundle.CORNER_SECTIONS` and the runner's `VDDS` and takes
only stems, supply
hints and order from the shard plan (#981), the other harnesses through
`--expect-process/--expect-supplies/--expect-temps` or `--expect-grid FILE`
-- and empty shards, unknown statuses, duplicate
identities, inconsistent counts and missing or unexpected points abort before
anything is written, issue #327; the adapter re-checks the embedded grid), fixes the
pulled-back decks' runner-side paths for the adapter
(`sim/harness/fixup_batch_report.py`), enriches each point with the
derived columns and the closed-loop verdict
(`sim/harness/enrich_pvt_report.py`,
`sim/harness/enrich_ac_report.py`), and mints one record through the
adapter. Each runner is resumable (a passing per-variant report is never
re-submitted) and gates the grid behind a one-local-corner sanity anchor
(#278's own sanity-gate item, `sim/harness/sanity_anchors.py` -- below).

Two ngspice findings this work established, recorded so the next bench
does not re-derive them (both verified on ngspice 46):

- **A resident-vector `.save` list disables `par('...')` in `.meas ...
  find`** -- ngspice rewrites the expression to an internal `pa_<n>`
  parameter and then cannot find it as a vector. The 3 ms benches need
  the `.save` card (issue #278 work item 3), so their derived columns are
  formed from reported operands by the enrichment pass; the 50 ns core
  bench skips the `.save` and keeps engine-side `par()` columns.
- **An `ac` analysis re-solves its DC operating point from the sources'
  DC values** -- a PWL source's DC value is its t=0 point, so a
  ramp-settled supply linearises AC around a *collapsed* point, not the
  settled equilibrium. A linear toy circuit cannot distinguish the two
  (the trap that hid this initially); the AC benches therefore stay
  `.nodeset`-seeded with the hand-transcribed templates' own seed
  provenance, and the enrichment checks the landed op against the seed.

**Waiver policy unchanged**: a waiver in
`sim/evidence-freshness-waivers.json` is deleted only when its own
experiment's re-run lands clean, never speculatively. `core-open-loop-
bias-pex`'s is deleted (45/45 PASS, record minted, checker green); the
rest follow their grids.

The pin bump remains worth doing -- it collapses the per-process sharding
into one five-corner request per experiment (the shape this directory's
recipe documents) -- but it is a simplification now, not a blocker.

## Resuming batch shards: submission identity (issue #332)

The five per-shard batch runners are resumable, but a saved report that
graded `pass` says nothing about which inputs produced it. `submission_identity.py`
(+ `submission_identity.sh`, sourced by the runners) binds each shard's report
to a hash of what was actually submitted: the exact request bytes, its local
include closure (the generated DUT body and the generated PEX body), the
templates/generators/provision script named with `--extra`, runner-side
references (`/opt/pdk/...`) as strings, and declared identities (klt version,
PDK name, batch PDK root).

* `begin` (before submitting) snapshots the closure into
  `report-X.submitted/` and writes a *pending* identity, which never
  authorises reuse. `commit` (after the submission returned a report) re-checks
  the inputs and atomically publishes `report-X.identity.json`.
* On resume, a matching identity reuses the shard without redispatch. A
  mismatch (changed template, request measurement/axis, body, extraction, or
  declared tool/PDK identity) or a missing sidecar (legacy report, or a run
  interrupted before commit) is **refused** (runner exit 4) with the changed
  inputs named. Remedies: a new `KLT_SIM_WORK`, or delete that shard's report to
  redispatch it. Explicit opt-ins: `KLT_SIM_REDISPATCH_STALE=1` (resubmit
  mismatched shards) and `KLT_SIM_ALLOW_UNBOUND_REPORTS=1` (reuse legacy
  reports, UNVERIFIED; fixup then falls back to the regenerated body).
* `fixup_batch_report.py` reads the DUT body and include closure from the
  verified snapshot, not from the regenerated `body-*.spice`, so a file edited
  after submission cannot change what a recorded measurement claims to have run.
  The runners hand it the regenerated body as `--body-source` beside the
  fallback's destination (`--body`, the `body-fixed-*.spice` name); fixup writes
  that copy only when the legacy opt-in takes the unbound branch, so a bound
  campaign writes no fallback deck (issue #980).

**Boundary.** The identity attests only to what is visible on the submitting
host at submission. It cannot attest to unrecorded remote changes: the runner
image, a klt build with an unchanged version string, or the PDK files behind
`/opt/pdk`. Only what the caller declares is covered; to invalidate across such
a change, use a new work dir. `ResumeIdentityTests` exercises this boundary
with a mock `klt` in [`test_harness_runners.py`](test_harness_runners.py).

## The `--sanity` anchor gate, once (issue #458)

Every runner above gates grid dispatch on the same decision: **one local
typ/27C/3.30V corner must land within an absolute tolerance of the
experiment's newest committed record before any grid is submitted.** That
decision has exactly one implementation,
[`sanity_anchors.py`](sanity_anchors.py), which the runners call as a CLI:

```bash
python3 sim/harness/sanity_anchors.py <report.json> \
    --anchor vref_v=1.052999:0.0002 --anchor r1_ohm=66123:10 \
    [--magnitude] [--mode local] [--hint "where the anchor came from"]
```

`name=value:tol` is the spelling the runners' own `ANCHORS` arrays already
used. Exit 0 with `sanity gate: PASS` is the only answer that permits a
dispatch; a non-pass grade, a corner count other than one, a measurement that
did not come back, or a value off its anchor lists every problem and exits
non-zero. `--magnitude` compares `|value|` with the anchor, which only the
supply benches need (ngspice's passive sign convention reports `i(Vvdd)`
negative while the supply delivers current); `--mode` labels the gate's lines
for a runner that gates in more than one place; `--hint` names the record or
issue each experiment's anchor came from. The gate reads a report and writes
no evidence, so it is not part of any record's provenance.

It was previously implemented six times -- five inline `python3 - <<'PY'`
heredocs in the runners plus `cmos5l_klt.py`'s tested `check_anchors()` -- and
the copies had drifted: a 0- or 2-corner report died with a raw `ValueError`,
a report with no `status` key died with a `KeyError`, only one copy printed the
corner diagnostics behind a non-pass grade, and only one compared magnitudes.
The surviving implementation keeps the strictest behaviour of each. Anchor
**values and tolerances were not touched** by the consolidation. Tests:
`AnchorTests` and `AnchorCallSiteTests` in
[`test_cmos5l_harness.py`](test_cmos5l_harness.py), which also assert that no
runner re-implements the comparison. The Monte Carlo draw-0 gate in
`trim_mc_klt.py` is a different decision (a committed draw, not a PVT corner)
and stays where it is.

## The box-method TC companion, once (issue #465)

The two box-TC benches -- `closed-loop-vref-pvt-boxtc` (schematic) and
`closed-loop-vref-pvt-pex-boxtc` (extracted) -- derive the same quantity the
same way from their minted record: per `(corner, vdd)` group, over the PASS
points of the 8-point temperature grid,

```
box_tc_ppm_per_c = 1e6 * (vref_3ms_max - vref_3ms_min) / (165 * vref_3ms(27 C))
```

written as an 11-column `records/<id>-boxtc.csv` companion. For the two
benches on the PEX runner seam that derivation has exactly one
implementation, [`boxtc_companion.py`](boxtc_companion.py), which the shared
shell seam calls as a CLI:

```bash
python3 sim/harness/boxtc_companion.py <records/id.csv> <records/id-boxtc.csv>
```

`pex_vref_runner.sh`'s `pex_boxtc_companion` picks the newest minted record
and invokes the module; each bench's `pex_record_companion` hook is a
one-line delegation to it. **The hook itself stays per-experiment**: it is
the per-bench seam that names the method, box or endpoint. The record pick
is not the hooks' own, though: both companion helpers take it from
`klt_sim_preamble.sh`'s `klt_sim_newest_record_csv`, the same lookup the
seeded benches' startup record comes through (`klt_sim_newest_seed_csv`).
It is newest by *filename*, never by mtime -- a fresh checkout stamps every
record at once, and the retired `ls -t | head -1` broke that tie on the
*oldest* record, whose companion then minted over the newest one's (issue
#836) -- and it skips every companion kind (`-boxtc.csv`, `-tc.csv`,
`-vs-schematic*`), so neither helper keeps a private input filter. The
endpoint-method benches delegate the same way to their own module:
[`tc_companion.py`](tc_companion.py) behind `pex_vref_runner.sh`'s
`pex_endpoint_tc_companion` (issue #496). The two
*methods* remain distinct derivations -- box = worst-case spread, endpoint
= two-point slope -- each with its own module, helper and companion file;
only the duplicated bodies were collapsed. Since #807 the two modules also
share what is not a derivation -- the grid constants, the CSV writer and the
loud two-path command line -- through `boxtc_companion.py`, which
`tc_companion.py` imports, so only the formulas and headers stay per-method.
One third *derivation* of the box method is known and stays:
`closed-loop-vref-boxtc-trim` buckets by `(corner x code, supply)` over
`.op` vref, which the `(corner, vdd)` companion above cannot express. Since
#973 it is `sim/harness/boxtc_trim_klt.py`, which imports this module's
`SPAN_C`, CSV writer and loud-empty refusal rather than restating them (the
bench's legacy awk body went with its `run_pvt_sweep.sh`), and
`TcCompanionSeamTests` checks it against the module on the same numbers.

It was previously implemented twice -- byte-identical 40-line
`python3 - <<'PY'` heredocs, one per bench, the second pasted in *after* the
shared driver existed. Both copies are live, and
[`../../spec/decision-records/0010-box-method-tc-evidence.md`](../../spec/decision-records/0010-box-method-tc-evidence.md)
ratifies their output as this row's TC evidence: pre-layout worst 19.765
ppm/°C (`wcs`/3.30 V), post-layout worst 20.137 ppm/°C (`bcs`/3.63 V) -- the
design sits *on* the 20 ppm/°C stretch line, so the number is decided at the
third decimal place, and the two benches are compared against each other
(`*-vs-schematic-boxtc.csv`). A correction to one copy would silently have
left the other bench reporting the old derivation. **No value, span, filter
or rounding was touched** by the consolidation: both committed companions
regenerate byte-identically from the module, which is the acceptance test and
is kept as a golden test. Tests: `TcCompanionGoldenTests`, `BoxTcFormulaTests`
and `TcCompanionSeamTests` in [`test_tc_companions.py`](test_tc_companions.py)
(`python3 sim/harness/test_tc_companions.py`), the last of which also asserts
that neither bench re-implements the formula and that the two TC companions
stay separate derivations.

## The endpoint-method TC companion, once (issue #496)

The two endpoint-TC benches -- `closed-loop-vref-pvt` (schematic) and
`closed-loop-vref-pvt-pex` (extracted) -- derive the same quantity the same
way from their minted record: per `(corner, vdd)` group, the two-point slope
over the -40 and 125 °C endpoints of the 165 °C grid,

```
tc_ppm_per_c = 1e6 * (vref_3ms(125 C) - vref_3ms(-40 C)) / (165 * vref_3ms(27 C))
```

written as a 6-column `records/<id>-tc.csv` companion. That derivation has
exactly one implementation, [`tc_companion.py`](tc_companion.py), which the
shared shell seam calls as a CLI:

```bash
python3 sim/harness/tc_companion.py <records/id.csv> <records/id-tc.csv>
```

`pex_vref_runner.sh`'s `pex_endpoint_tc_companion` picks the newest minted
record through the same shared filename-ordered lookup as the box helper
above (`klt_sim_newest_record_csv`, issue #836) and invokes the module; each
bench's `pex_record_companion` hook is a one-line delegation to it. The
companion is informal evidence on purpose -- no `status` column,
no `.md` sibling, not the ratified TC row the box method carries -- so
nothing validates it in CI, which is why the golden test is load-bearing.

It was previously implemented twice -- inline `python3 - <<'PY'` heredocs in
each bench's hook, re-rendering the record's values through Python floats.
That re-render was never exercised, and it diverged from the convention every
committed companion was minted under in three ways at once: `vdd_v` as `3.3`
instead of `3.30`, voltages re-rendered at 6 decimals instead of the record's
own 5, and CRLF line endings from `csv.writer`'s default. The convention is
**pass-through of the record's own strings** -- the legacy
`run_pvt_sweep.sh` minter echoed the record's fields verbatim and formatted
only `tc` -- so the module keys rows by the record's
`(corner_label, vdd_v, temp_c)` strings and passes every value but `tc`
through unchanged. **No committed evidence changed**: all six companions
regenerate byte-identically from the module, which is the acceptance test and
is kept as a golden test. Tests: `TcCompanionGoldenTests`,
`EndpointTcFormulaTests` and `TcCompanionSeamTests` in
[`test_tc_companions.py`](test_tc_companions.py), the last of which also
asserts that both endpoint benches delegate and that the two TC companions
stay separate derivations.

## SG13CMOS5L experiments on the harness (issue #337, Part of #322)

The four `sim/sg13cmos5l-*` experiments (core-open-loop-bias,
startup-trip-point, closed-loop-startup, closed-loop-startup-pex) have
`run_klt_sim.sh`, a request template, a bench body and a record spec each,
converted from their legacy `run_pvt_sweep.sh` loops (removed in #443, recoverable from git history) with the same grids and
measurements. The SG13CMOS5L-specific parts live in
[`cmos5l_klt.py`](cmos5l_klt.py) (corner mapping, request/body
instantiation, shard merge with an explicit expected grid, the legacy
verdicts) and [`cmos5l_runner.sh`](cmos5l_runner.sh)
(the shared runner body); the generic mechanics are reused unchanged
(`klt_sim_evidence.py`, `merge_batch_shards.py`, `fixup_batch_report.py`,
`submission_identity.*`). Since #481 the runner preamble itself is shared
too: [`klt_sim_preamble.sh`](klt_sim_preamble.sh) holds the mode check,
directory/klt/PDK/OSDI resolution, work-dir mint, batch defaults and
resume-safety scaffold that `pex_runner.sh` and `cmos5l_runner.sh` had
retyped; #702 added the `klt_sim_require_provision` batch-provision guard
and the `klt_sim_read_msense_width` XMSENSE-width read/cache to it as well,
and the batch defaults + resume scaffold keep their --batch-only
timing on the CMOS5L side. Since #503 the standalone batch submitter
`sim/loop-gain-phase-margin/run_klt_trim_axis.sh` sources it as well, passing
its documented per-script PDK-root override name
(`KLT_TRIM_AXIS_BATCH_PDK_ROOT`) to `klt_sim_batch_defaults`.
Every SG13CMOS5L-specific block stayed at its
call site. Two small shared-code changes:
`klt_corner_bundle.render_bundle` takes optional `libs`/`sections` for other
family sets (default unchanged), and `enrich_pvt_report.inject_baked_supply`
was factored out of `enrich` (behaviour unchanged, tested).

The corner mapping is **derived for CMOS5L** (pnpMPA from `cornerPNP.lib`'s
`typ/bcs/wcs`; MOS/resistor from the symlinked SG13G2 files), not borrowed
from SG13G2's HBT table -- see any of the four experiment READMEs for the
table. Status: converted and fixture-tested only; **no grid or batch job has
been run** (one sanity corner has, for `sg13cmos5l-core-open-loop-bias`:
issue #917 re-stamped its anchors on the installed target pin, and that
experiment's README says why), and `--batch` refuses until a
CMOS5L-provisioned runner image exists (`sim/pdk-sg13cmos5l.json`
`deferred_requirements.provisioning`). Tests:
`python3 sim/harness/test_cmos5l_harness.py`.

## Upstream friction

Per this repo's friction protocol (`CLAUDE.md`), each place `klt` was awkward
or missing a capability for this work is filed generically at
`2AMLogic/klayout-tools` rather than worked around silently:

| Gap | Worked around here by | Filed |
|---|---|---|
| No request field for an **engine preload command**. A PDK whose compact models are OSDI/Verilog-A must execute `pre_osdi` *before* the netlist is parsed; `klt sim`'s generated `.control` block emits only `alter`, the analysis, `write`, `quit`, with no extension point. | A `.control pre_osdi …` block in the netlist **body** — which the netlist-body contract documents as unsupported. Verified to work on ngspice 46; `run_probe.sh` asserts it keeps working. | klayout-tools#2666 |
| `models.lib` is a **single file**. A PDK that splits corner definitions across several per-device-family `.lib` files cannot be expressed; `corners.process[].sections` multiplexes sections *within* one file. | `klt_corner_bundle.py` synthesizes a bundle `.lib` whose sections are this repo's corner labels. | klayout-tools#2667 |
| The **batch backend ships only** the netlist's include closure and the request, so a grid can only run against a PDK pre-baked into the fleet image — there is no way to declare the model library (or preloadable model binaries) as job inputs. | Since 2026-10-02 the image bakes `ihp-sg13g2`+OSDI (2am#1885), and batch requests select real PDK files through `models`/body `.lib` cards, so no generated file needs shipping. The generated-bundle case remains inexpressible: the runner's klt 0.5.0 has no per-section corner libraries, so the five-corner grids wait on a pin bump past klayout-tools#2522. | klayout-tools#2668 |
| **Measurements are expressible only as `.meas` cards**, and ngspice prints `.meas` results at a fixed 6 significant figures that `.options numdgt=N` does not widen. There is no `print`/`wrdata`/rawfile extraction form, so reported precision is capped one digit below an `.op`-print scrape (the same ceiling this repo's `extract_measure`-based benches already sit at). | Nothing — the digit is unrecoverable through the request schema. Disclosed and dispositioned above ([Reported precision](#reported-precision-6-sf-through-meas-7-through-an-op-print)): 6 s.f. accepted, immaterial to every live claim. | klayout-tools#2681 |

A smaller one, noted but not filed because the body absorbs it cleanly: the
request `options` object is the *runner's* (timeout, artifacts, workers) and
has no SPICE-`.options` passthrough, so a solver setting like `reltol` is a
property of the netlist body rather than of the request.

## D2 and the mask option

The other decision #275 required. The layout realises **one** trim code (128)
by metal option, so a faithful post-layout netlist of it has no `trim_code`
parameter, no `XXTRIM` instance and no `RS0`-`RS7` cards: the closed straps
are real metal (wire resistance) and the open one is simply absent. Compared
against the unresolved schematic instance set, such a snapshot reads as
`<absent>` on 264 instances — even though the design did not change, only its
representation did.

**Disposition (b) is adopted**: `check_evidence_formats.py`'s D2 rule now
*resolves* the mask option before comparing, excluding the behavioural
`RS<bit>` strap cards and the subcircuit call from the DUT signature while
keeping the ladder's own 255 units in it. This is the same convention
`layout/lvs_reference.py`'s `convert_with_metal_options` already applies to
the LVS reference, so the two sides of the compare agree on what a
mask-option netlist *is*.

Disposition (a) — keeping a `.subckt bandgap_trim` shell with the behavioural
straps inside a PEX template — was rejected for the reason #275 itself names:
it would make the bench model a code the layout does not realise whenever
`trim_code != 128`, which is a trap set for the next reader.

What this deliberately stops checking, stated rather than left implicit: with
the strap cards out of the expected set, D2 no longer notices *which* code a
snapshot realises — the 255 units are geometrically identical and D2 compares
no node names. That axis is guarded by LVS instead, which is where it belongs:
`convert_with_metal_options` reads the realised code from the same
`.param trim_code` default the layout's own `TRIM_CODE` must agree with, so a
code mismatch surfaces as an LVS failure. D2's question is "is this the same
design?", not "is this the same mask option?".

Three self-test cases in `.github/scripts/test_check_evidence_formats.py`
hold that line: a code-fixed snapshot passes, a resized ladder unit is still
stale, and a subcircuit needs *both* signatures (`RS<bit>` cards **and** a
`.param trim_code=` default) before it is treated as a mask option, so an
ordinary subcircuit that happens to name a resistor `RS1` is not swallowed.

## Writing a new `klt sim` experiment

Four files, three of which are the experiment's own:

1. **Netlist body** (`sim/<exp>/testbench/*.body.spice`) — a circuit body: no
   `.lib`, no `.temp`/`.options temp=`, no analysis card, no `.end`. It *does*
   carry the `.control pre_osdi …` block (see Upstream friction) and any
   `.options` the bench needs, and every rail source it wants swept must be a
   named, alterable element.
2. **Request** (`sim/<exp>/testbench/*.request.json[.tmpl]`) — `corners`
   (`process` from `klt_corner_bundle.py`'s labels, `supply_v`,
   `temperature_c`), `analysis`, `measurements` (one `.meas` card per CSV
   column, including derived ones via `find par('…')`), and
   `options.keep_artifacts: true` — the adapter needs the per-corner log and
   deck, and will refuse to mint a record without them. Every column so
   measured arrives at **6 significant figures**, not more — read
   [Reported precision](#reported-precision-6-sf-through-meas-7-through-an-op-print)
   before setting a `pass_requires` threshold or a tolerance against one, and
   prefer a derived `.meas` over subtracting two reported values.
3. **Record spec** (`sim/<exp>/testbench/*.record-spec.json`) — the
   experiment's own narrative plus `pass_requires` (the measurements whose
   absence makes a point FAIL even when the solve converged) and
   `extra_columns`.
4. **Runner** (`sim/<exp>/run_klt_sim.sh`) — generates the bundle, substitutes
   the body/request paths, calls `klt sim`, calls the adapter. `probe/run_probe.sh`
   is the worked example. Gate the grid by calling
   [`sanity_anchors.py`](sanity_anchors.py) with this experiment's
   `--anchor name=value:tol` arguments — do **not** write a new comparison
   (issue #458: the same four steps had been written out six times and had
   drifted). The runner's job is to name the anchors, not to compare them.

`sim/harness/probe/` holds a complete instance of all four.
