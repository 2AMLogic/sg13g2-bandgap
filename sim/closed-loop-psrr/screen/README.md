# closed-loop-psrr/screen — the amplifier sizing screen (issue #971, for #638)

Issue #638 needs an amplifier change that restores **PSRR @ DC > 60 dB** on
the 40u/4u mirror baseline. On `main` that baseline misses at 8 of 45 points
(record [`../records/20261224-193044-632df2cd.csv`](../records/20261224-193044-632df2cd.csv),
worst `bcs`/125 °C/3.63 V at 52.65478 dB). This directory is the screen that
selects the change: stage 1 (31 candidates at three binding corners), a
45-point grid for each finalist and for the as-built control, and for each
finalist the two sensitivity checks the issue asks for — the changed size
stepped, and seeded mismatch draws — at its worst corner. `design/` is
untouched; #638 applies the choice.

**Verdict (provisional).** Both finalists the partial screen named clear
the 45-point grid on every point that has run: `xmp34-w5` (`XMP3`/`XMP4`
w 10 µm → 5 µm) reads 66.69138 dB at its worst corner
`bcs`/125 °C/2.97 V (+6.69138 dB over the bound) and `xtail-w20` (`XMTAIL`
w 10 µm → 20 µm) 66.53744 dB there (+6.53744 dB), against the as-built's
52.65478 dB (−7.34522 dB). A third candidate added here, `xmp34-l2`, is
flat but weaker (+4.84624 dB) and carries DR-0017's instability caveat.
The recommendation is `xmp34-w5`, **provisional**: 8 grid points are still
to re-run, and the issue's two sensitivity checks (stepped size, seeded
mismatch draws) are generated but have not run (the job submitted for them
was cancelled) — acceptance criterion 3 is open.


Everything below was simulated on the batch fleet through `klt sim`
deck-list requests ([`requests/`](requests/)); nothing ran as a local grid.
The one local run is the issue's test-plan probe: one `ngspice -b` of the
as-built deck at `bcs`/125 °C/3.63 V before anything was submitted, reading
`psrr_dc_lin = 2.32949e-03` (52.65478 dB), the record's own cell.

## Method

**A deck is the bench, not a copy of it.** [`gen_screen.py`](gen_screen.py)
renders `../testbench/closed_loop_psrr.body.spice.tmpl` exactly as
[`../run_klt_sim.sh`](../run_klt_sim.sh) renders it for a corner — the same
`@@` tokens, node seeds from `sim/closed-loop-startup`'s newest record with
the 125 °C row baked as `sim/harness/gen_pex_batch_requests.py` bakes it for
the grid, the `XMSENSE` width read from the live startup netlist — rewrites
ONLY the named amp cards, and adds what the corner path adds for this bench:
the request template's four `.meas` cards, `.ac dec 30 1 1e9`, the three
corner `.lib` cards, the temperature and `.end`. The seed record is
`sim/closed-loop-startup/records/20261118-082945-3e600d97.csv`, whose body
still carries `XMN1`-`XMN4` at 10u/1u. That is checked, not assumed: every
deck is graded with `sim/harness/enrich_ac_report.py`'s own `enrich()` (the
record path's dB conversions, the op-match verdict against that record's
per-temperature row with the legacy 50 mV band, and startup-released /
loop-closed / fb-not-railed), and the as-built control reproduces the
committed record at the 44 grid points graded so far (one of 45 timed out) —
`psrr_dc_lin`, `fb_op_v` and `vref_op_v` identical to every printed digit
(0.00000 dB worst difference).

**Transport.** One `klt sim` deck-list request per stage, on the batch
fleet; the job ids, engine and worker PDK stamp are in
`results/<stage>.environment.json`. Each unit's deck and stdout sha256 (the
fleet report's) are columns of `results/<stage>.tsv` (tab-separated), one row per deck.
Raw logs and the per-draw decks are not committed (about 1,800 decks, as in
`sim/closed-loop-vref-mc`): every deck regenerates byte-for-byte from the
generator, which `test_gen_screen.py` checks for the committed
[`decks/`](decks/).

**Why these are not `records/`.** The freshness checker compares each
experiment's *newest* record against `design/netlist/bandgap_amp.spice`
(`check_evidence_formats.py`, D2). A proposal record under
`../records/` would become that newest record and fail D2 on landing, so a
waiver would be needed for evidence that is deliberately not the as-built
DUT. The grids therefore live here, with the record path's own columns and
grading, and `../records/` stays append-only and as-built.

**Pinned baseline.** The bench body and the amplifier and startup netlists
this study renders from and checks against are copies in [`inputs/`](inputs/),
taken as the screen ran them, so #638's changes to the live files do not move
the committed decks.

**Acceptance criterion 4** (each rendered deck's amplifier differs from
`bandgap_amp.spice` only in the named sizes; closed-loop node names and
mismatch sections aside) is `gen_screen.py check-decks`, run over every
rendered deck of every stage (1,914 decks, 0 problems) and again at
collection (`amp_cards_ok` column). It compares the instance set and each
instance's terminals, model and size parameters.

## 45-point grids

Fleet job `klt-sim-5d06403541cc` (c7i.4xlarge, ngspice 47, 180 decks). On
this attempt the runner was asked for a pool of 8 workers, which made every
unit 20–30× slower and timed 8 of the 180 out at 300 s (see *Reproduce*);
those 8 have not been re-run (the retry job, `klt-sim-b477cc5b96a3`, was
cancelled) and are marked `…` below. An errored deck's partial numbers
are not counted anywhere.

| candidate | change (µm) | graded points | at or below 60 dB | worst corner | worst PSRR @ DC (dB) | margin over 60 dB (dB) |
|---|---|---:|---:|---|---:|---:|
| `asbuilt` | as built | 44 of 45 | 7 | `bcs`/125 °C/3.63 V | 52.65478 | −7.34522 |
| `xmp34-w5` | XMP3, XMP4 w 10 → 5 | 42 of 45 | 0 | `bcs`/125 °C/2.97 V | 66.69138 | +6.69138 |
| `xtail-w20` | XMTAIL w 10 → 20 | 42 of 45 | 0 | `bcs`/125 °C/2.97 V | 66.53744 | +6.53744 |
| `xmp34-l2` | XMP3, XMP4 l 1 → 2 | 44 of 45 | 0 | `bcs`/125 °C/3.30 V | 64.84624 | +4.84624 |

The margin is the worst graded point against the ratified bound, unrounded
(`psrr_dc_lin` through the record path's own −20·log10).

Per-point DC PSRR (dB), each cell the three supplies 2.97 / 3.30 / 3.63 V:

`asbuilt`:

| corner | −40 °C | 27 °C | 125 °C |
|---|---|---|---|
| `typ` | 76.43 / 78.95 / 65.45 | 76.46 / 70.78 / 59.93 | 82.07 / 62.36 / … |
| `bcs` | 77.92 / 75.99 / 64.41 | 78.99 / 68.81 / 59.04 | 97.15 / 61.03 / 52.65 |
| `wcs` | 75.31 / 82.74 / 66.47 | 74.70 / 72.98 / 60.81 | 76.91 / 63.90 / 54.23 |
| `sf` | 77.23 / 77.73 / 65.17 | 77.71 / 70.01 / 59.70 | 87.17 / 61.86 / 53.20 |
| `fs` | 75.72 / 80.34 / 65.73 | 75.38 / 71.61 / 60.17 | 78.79 / 62.92 / 53.57 |

`xmp34-w5`:

| corner | −40 °C | 27 °C | 125 °C |
|---|---|---|---|
| `typ` | 73.50 / 74.62 / 78.10 | 70.75 / 72.60 / 80.83 | … / 69.98 / … |
| `bcs` | 73.21 / 74.06 / 76.68 | 70.46 / 72.00 / 78.37 | 66.69 / 69.16 / 90.55 |
| `wcs` | 73.72 / 75.07 / 79.35 | 70.97 / 73.08 / 83.16 | 67.30 / 70.34 / 91.76 |
| `sf` | 73.45 / 74.52 / 77.87 | 70.71 / 72.50 / 80.39 | 67.03 / 69.81 / … |
| `fs` | 73.53 / 74.70 / 78.30 | 70.79 / 72.70 / 81.24 | 67.11 / 70.06 / 90.93 |

`xtail-w20`:

| corner | −40 °C | 27 °C | 125 °C |
|---|---|---|---|
| `typ` | 73.35 / 74.22 / 76.72 | 70.58 / 72.14 / 78.32 | … / 69.49 / 93.35 |
| `bcs` | 73.04 / 73.58 / 75.22 | 70.26 / 71.46 / 76.01 | 66.54 / 68.64 / 81.64 |
| `wcs` | 73.59 / 74.74 / 78.07 | 70.82 / 72.69 / 80.54 | 67.18 / 70.00 / 132.99 |
| `sf` | 73.30 / 74.10 / 76.45 | 70.53 / 72.01 / 77.86 | 66.87 / … / 89.09 |
| `fs` | 73.39 / 74.32 / 76.97 | 70.62 / 72.26 / 78.74 | 66.97 / 69.61 / … |

`xmp34-l2`:

| corner | −40 °C | 27 °C | 125 °C |
|---|---|---|---|
| `typ` | 73.37 / 71.50 / 69.86 | 70.27 / 69.20 / 69.15 | 66.31 / 66.18 / 69.18 |
| `bcs` | 72.67 / … / 68.05 | 69.61 / 67.96 / 67.04 | 65.60 / 64.85 / 66.20 |
| `wcs` | 73.93 / 72.63 / 71.66 | 70.81 / 70.32 / 71.29 | 66.80 / 67.20 / 71.40 |
| `sf` | 73.09 / 71.02 / 69.21 | 70.02 / 68.73 / 68.39 | 66.07 / 65.69 / 68.06 |
| `fs` | 73.62 / 71.96 / 70.51 | 70.50 / 69.64 / 69.90 | 66.50 / 66.60 / 70.18 |

**What the grids say.**

- **The control is the record.** As built, the 44 graded points read
  `psrr_dc_lin`, `fb_op_v` and `vref_op_v` identical to
  `20261224-193044-632df2cd` at every printed digit, so the deck path and
  the harness's corner path measure the same thing.
- **`xmp34-w5` and `xtail-w20` clear every graded point with +6.5 to +6.7 dB
  to spare, and they move the problem rather than remove it.** The
  3.63 V/125 °C family that fails as built (52.65–54.23 dB) now reads
  81.6–133 dB — that is where their null sits — while the 2.97 V/125 °C
  family, 76.9–97.2 dB as built, drops to 66.5–67.3 dB and becomes the
  binding corner for every process. Their grids have the same floor
  everywhere else too: 70.3–70.8 dB at 27 °C/2.97 V against the as-built's
  74.7–79.0.
- **`xmp34-l2` is flat** — 64.85 to 73.93 dB over the whole grid, no null,
  every process at 125 °C within 1.2 dB — but carries +4.85 dB at its worst
  point and two marks against it: DR-0017's instability measurement for this
  change on the previous mirror, and `bcs`/−40 °C/3.30 V, where the seeded
  DC solve landed in a degenerate equilibrium (`vref_op_v` 0.641 V,
  `|sns1 − sns2|` 43 mV) and the deck's AC analysis did not finish in 300 s.
  The other three candidates converge at that point from the same seed.
- **The operating point does not move** for `xmp34-w5` and `xtail-w20`:
  `vref_op_v` 1.04498–1.05317 V (as built 1.04252–1.05199 V), `|sns1 − sns2|`
  under 0.05 mV, `det` released and `i(Vmkfb)` below a nanoamp at every
  point, `fb_op_v` within 1.4 mV of the startup record's reference (as built
  0.8 mV).

**A disclosed side effect: the HF notch.** `psrr_min_db` is the sweep's
weakest rejection, the closed-loop resonance near the loop crossover
(DR-0006, not the spec row). As built it reads −10.48 to −5.32 dB at
11.7–13.6 MHz; `xmp34-w5` −6.96 to −3.35 dB at the same frequencies;
`xtail-w20` −14.20 to −5.64 dB at 15.8–18.5 MHz (deeper, and moved up);
`xmp34-l2` −3.12 to −1.80 dB at 10.0–11.7 MHz. These are observations for
#970's stability method to read, not a stability verdict.



## Sensitivity at the worst corner

The grids' worst corner is `bcs`/125 °C/2.97 V for `xmp34-w5` and
`xtail-w20`, and `bcs`/125 °C/3.30 V for `xmp34-l2`. Two deck lists are
prepared and criterion-4-checked for those corners (`results/` gets a TSV
per list when each has run):

- **Changed size, stepped** (`pert`, 369 decks): the finalist's one changed
  size over ±20 % of its nominal in 1 % steps (41 points) — `xmp34-w5`'s
  w on `XMP3`/`XMP4` 4.0–6.0 µm, `xtail-w20`'s w on `XMTAIL` 16–24 µm,
  `xmp34-l2`'s l on `XMP3`/`XMP4` 1.6–2.4 µm — each at `bcs`/125 °C/2.97 V
  (worst for the first two), `bcs`/125 °C/3.30 V (worst for `xmp34-l2`) and
  `bcs`/125 °C/3.63 V (where the first two sit on their null).
- **Seeded mismatch draws** (`mc`, 1,272 decks): 200 draws per finalist at
  `bcs`/125 °C/2.97 V and at `bcs`/125 °C/3.30 V against the SG13G2
  `*_mismatch` sections (`hbt_bcs_mismatch` / `mos_ff_mismatch` /
  `res_bcs_mismatch`), `.options rndseed = 20261225 + i` at netlist level
  ahead of the `.lib` cards — the `sim/closed-loop-vref-mc` method — each
  corner with a parity duplicate of draw 0 (must read the same) and a
  negative control of 10 seeds plus one unseeded deck against the plain
  sections, which carry no `agauss()` (all 11 must read the same).

**Status: not run.** An earlier version of both lists (246 `pert` decks,
without the 3.30 V sweep), with the 8 grid re-run points, went to the fleet as
one 1,526-deck request (job `klt-sim-b477cc5b96a3`), which was
cancelled without a collected result. It waited for capacity: the fleet's shared vCPU
budget was oversubscribed for the whole session (every launch refused
`batch_no_capacity` for 10–40 minutes at a time; 22-hour-old launch
reservations held most of it). **Acceptance criterion 3 is open.** The
commands that finish it are in *Reproduce*; `collect` writes the two TSVs
and `summary` prints the tables. The committed
`requests/request-combined.json` now holds 1,649 decks (8 + 369 + 1,272) and
has not been submitted.

The size sensitivity measured so far is stage 1's coarse sweeps. At
`bcs`/125 °C/3.63 V one µm (20 %) either side of `xmp34-w5`'s null costs
26–29 dB (90.55 → 61.48 / 64.20 dB) and five µm (25 %) either side of
`xtail-w20`'s 22–23 dB (81.64 → 59.34 / 58.63 dB): both candidates are
null-tuned at that corner. At the 2.97 V corner that actually binds them,
stage 1 has one column, `fs`/125 °C/2.97 V, and there the sweeps are
monotonic and flat: 64.02, 65.50, 67.11, 68.85, 70.76, 72.93 dB for
`XMP3`/`XMP4` at 3, 4, 5, 6, 7, 8 µm, and 70.19, 66.97, 65.20, 64.12,
63.04 dB for `XMTAIL` at 15, 20, 25, 30, 40 µm. Nothing has been measured
about mismatch.



## Recommendation

**Provisional — `xmp34-w5`: `XMP3`/`XMP4` w 10 µm → 5 µm, with
`xtail-w20` as the equal alternative, and neither to be applied before the
mismatch check lands.**

- On the 45-point grids `xmp34-w5` clears every graded point with
  +6.69138 dB at its worst (`bcs`/125 °C/2.97 V, 66.69138 dB);
  `xtail-w20` is within 0.15 dB of that (66.53744 dB at the same corner).
  The margin between them is not a reason to choose.
- What separates them is the HF notch. `xmp34-w5` makes the closed-loop
  resonance *shallower* (−6.96 to −3.35 dB against the as-built's −10.48 to
  −5.32 dB, at the same 11.7–13.6 MHz); `xtail-w20` makes it *deeper* and
  moves it up (−14.20 to −5.64 dB at 15.8–18.5 MHz). A deeper closed-loop
  resonance near crossover is the direction DR-0017 recorded for the
  length scalings that then measured unstable, so of the two, `xtail-w20`
  is the one #970's loop solve should qualify first.
- `xmp34-l2` is **not** recommended despite being the only flat candidate:
  the smallest margin of the three (+4.84624 dB), DR-0017's instability
  measurement against exactly this change on the previous mirror, and a
  grid point (`bcs`/−40 °C/3.30 V) that
  did not converge from the harness's own seed.

**What this is conditional on.** Both remaining candidates are null-tuned
(stage 1), and the issue's acceptance criterion 3 — the stepped size and
the seeded mismatch draws at the worst corner — has not run (see above).
#638 should treat `xmp34-w5` as the selected *shape* of change and gate
its application on those two deck lists: if the worst corner's draws do
not stay above 60 dB, neither null-tuned candidate is robust enough and
the screen needs a different knob (in the stage-1 table the length changes,
`xmp34-l2` and `xmp34-l1p5`, are candidates to revisit). #970
owns the stability qualification.



## What this screen does not cover

- **Loop stability.** Nothing here is a phase margin. DR-0017's finding
  that `XMP3`/`XMP4` length scaling is unstable stands until #970's method
  re-measures it on this mirror; the HF columns below are closed-loop
  observations, not a stability verdict.
- **Iq, TC, startup and loop gain on the changed amplifier**: #638's
  apply-time gates. The decks show the finalists keep the operating point
  (`vref_op_v` within 3 mV of the as-built at every grid point, `det` low and
  `i(Vmkfb)` at the nanoamp level everywhere), which is not those benches.
- **Extraction.** Schematic only; the post-layout PSRR re-run is #638's.
- **Spec.** No limit, tolerance or `design/` file changed.

## Files

| file | what it is |
|---|---|
| [`gen_screen.py`](gen_screen.py) | renders the decks, writes the requests, grades the returned runs into the TSVs, prints the tables, checks criterion 4 |
| [`test_gen_screen.py`](test_gen_screen.py) | self-test (stdlib, no PDK): candidates, deck grammar and ids, stage layouts, the grading, and that the committed decks, requests and results are the generator's own |
| [`requests/`](requests/) | the deck-list requests: `screen` and `grid` as submitted; `pert`, `mc` and `combined` not yet run |
| [`results/<stage>.tsv`](results/) | one row per deck: candidate, corner, sections, seed, unit status, verdict, `psrr_dc_db` and the other record-path columns, `fb_seed_v`/`fb_ref_v`/`fb_delta_v`, `amp_cards_ok`, deck and stdout sha256 |
| [`results/<stage>.environment.json`](results/) | the fleet report's `klt` version, engine and `remote` block (job id, instance, worker PDK stamp) |
| [`inputs/`](inputs/) | the pinned bench body and netlists the decks are rendered from |
| [`decks/`](decks/) | representative decks in `${PDK_ROOT}` token form (the fleet copies differ only in that path) |

## Reproduce

```sh
source sim/env.sh
W=$(mktemp -d)
S=sim/closed-loop-psrr/screen/gen_screen.py
# The committed runs' startup record. `prepare` notes it in the manifest and
# `collect` grades against it; a retry must use the same one.
SEED=sim/closed-loop-startup/records/20261118-082945-3e600d97.csv
python3 $S prepare screen --work "$W" --seed-csv $SEED
python3 $S prepare grid   --work "$W" --seed-csv $SEED
python3 $S prepare pert   --work "$W" --seed-csv $SEED --corner bcs:125:2.97 --corner bcs:125:3.30 --corner bcs:125:3.63 --step-pct 1 --span-pct 20
python3 $S prepare mc     --work "$W" --seed-csv $SEED --corner bcs:125:2.97 --corner bcs:125:3.30 --n 200
python3 $S check-decks "$W"
run() {
  ( cd "$W" && klt sim request-$1.json --backend batch --wait-for-capacity 600 \
      --resume --format json -o artifacts/$1 > report-$1.json 2> klt-$1.log )
}
# from scratch: one request per stage
for stage in screen grid pert mc; do
  run $stage
  python3 $S collect $stage --work "$W"        # writes results/$stage.tsv
done
python3 $S summary                              # the tables above
```

To finish the committed results, run one combined request instead of the loop:
the grid's 8 errored units plus both sensitivity lists. `--retry` replaces only
the errored rows of `results/grid.tsv`, keeps the other 172, and records the
replaced units with their run under `retries` in
`results/grid.environment.json` (the `request` column also reads `combined`).
`collect` requires each report to name its fleet job and to hold exactly the
units of the request it is collected as.

```sh
python3 $S combine --work "$W"                  # writes $W/request-combined.json
run combined
python3 $S collect grid --work "$W" --run combined --retry
python3 $S collect pert --work "$W" --run combined
python3 $S collect mc   --work "$W" --run combined
python3 $S summary
```

On 2026-12-25 the fleet's shared vCPU budget was oversubscribed for most of
the session (launches refused `batch_no_capacity` for up to 40 minutes per
job); each request was resubmitted with `--resume` until it launched. The
runner's default deck pool is left alone on purpose: a request asking for
`max_workers` 8 on the 8-core `c7i.4xlarge` ran every unit 20–30× slower
(median 1.1 s → 41 s) and timed 8 of 180 units out at 300 s. The 8 errored
rows in `results/grid.tsv` are those timeouts, from job
`klt-sim-5d06403541cc`; they have not been re-run.
