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

**Verdict.** On the completed 45-point grids both finalists the partial
screen named clear every point: `xmp34-w5` (`XMP3`/`XMP4` w 10 µm → 5 µm)
reads 66.69138 dB at its worst corner `bcs`/125 °C/2.97 V (+6.69138 dB over
the bound) and `xtail-w20` (`XMTAIL` w 10 µm → 20 µm) 66.53744 dB there
(+6.53744 dB), against the as-built's 52.65478 dB (−7.34522 dB; 8 of its 45
points at or below 60 dB). `xmp34-l2` is flat but weaker (+4.84624 dB) and
has one point the bench's verdict fails. The recommendation is
**`xmp34-w5`**, now on the complete grid and on the stepped-size check at
the binding corner (every one of the 41 steps within ±20 % of the nominal
reads 64.52–69.13 dB there, none at or below 60 dB). The seeded mismatch
draws have run for five of the six finalist × corner points on the fleet
but are **not yet collected** — the sixth slice was reclaimed by Spot and
`collect` refuses a partial list — so the mismatch half of acceptance
criterion 3 is open (see *Sensitivity at the worst corner*).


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
committed record at all 45 grid points — `psrr_dc_lin`, `fb_op_v` and
`vref_op_v` identical to every printed digit (0.00000 dB worst difference).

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

## Stage 1: 31 candidates at three binding corners

Fleet job `klt-sim-606658956b34` (c7i.4xlarge, ngspice 47, 93 decks, 103 s).
DC PSRR in dB; `†` marks a deck the bench's verdict fails.

| candidate | change (µm) | `bcs`/125 °C/3.63 V | `fs`/125 °C/2.97 V | `typ`/27 °C/3.30 V |
|---|---|---:|---:|---:|
| `asbuilt` | as built | 52.65 | 78.79 | 70.78 |
| `xmp34-w5` | XMP3, XMP4 w 10 → 5 | 90.55 | 67.11 | 72.60 |
| `xmp34-w8` | XMP3, XMP4 w 10 → 8 | 55.92 | 72.93 | 78.09 |
| `xmp34-w20` | XMP3, XMP4 w 10 → 20 | 47.09 | 72.10 | 62.25 |
| `xmp34-l2` | XMP3, XMP4 l 1 → 2 | 66.20 | 66.50 | 69.20 |
| `xmp34-l1p5` | XMP3, XMP4 l 1 → 1.5 | 63.37 | 69.44 | 80.95 |
| `xmp34-w20-l2` | XMP3, XMP4 10/1 → 20/2 | 54.41 | 76.04 | 75.32 |
| `xmp34-w15-l1p5` | XMP3, XMP4 10/1 → 15/1.5 | 53.81 | 76.89 | 73.55 |
| `xmp34-l0p7` | XMP3, XMP4 l 1 → 0.7 | 48.34 | 80.02 | 63.76 |
| `xmp4-w9` | XMP4 w 10 → 9 | 54.49 | 77.78 | 77.36 |
| `xmp4-w11` | XMP4 w 10 → 11 | 51.86 | 73.03 | 65.59 |
| `xmp4-w12` | XMP4 w 10 → 12 | 51.64 | 67.65 | 64.08 |
| `xmp4-l1p5` | XMP4 l 1 → 1.5 | 57.09 † | 57.32 † | 50.28 † |
| `xtail-w5` | XMTAIL w 10 → 5 | 48.60 | 74.69 | 64.01 |
| `xtail-w20` | XMTAIL w 10 → 20 | 81.64 | 66.97 | 72.14 |
| `xtail-l1p5` | XMTAIL l 1 → 1.5 | 49.34 | 79.76 | 65.02 |
| `xtail-l2` | XMTAIL l 1 → 2 | 48.11 | 72.58 | 63.10 |
| `xtail-w20-l2` | XMTAIL 10/1 → 20/2 | 51.46 | 84.92 | 68.20 |
| `xtail-w5-l0p5` | XMTAIL 10/1 → 5/0.5 | 57.84 | 71.62 | 92.29 |
| `p12-w40` | XMP1, XMP2 w 20 → 40 | 54.19 | 75.60 | 73.65 |
| `p12-w60` | XMP1, XMP2 w 20 → 60 | 54.93 | 74.53 | 75.22 |
| `p12-w40-l2` | XMP1, XMP2 20/1 → 40/2 | 52.43 | 79.57 | 70.42 |
| `xmp34-w3` | XMP3, XMP4 w 10 → 3 | 54.31 | 64.02 | 63.93 |
| `xmp34-w4` | XMP3, XMP4 w 10 → 4 | 61.48 | 65.50 | 67.76 |
| `xmp34-w6` | XMP3, XMP4 w 10 → 6 | 64.20 | 68.85 | 80.59 |
| `xmp34-w7` | XMP3, XMP4 w 10 → 7 | 58.80 | 70.76 | 92.33 |
| `xtail-w15` | XMTAIL w 10 → 15 | 59.34 | 70.19 | 105.75 |
| `xtail-w25` | XMTAIL w 10 → 25 | 58.63 | 65.20 | 66.44 |
| `xtail-w30` | XMTAIL w 10 → 30 | 53.18 | 64.12 | 63.27 |
| `xtail-w40` | XMTAIL w 10 → 40 | 47.82 | 63.04 | 59.51 |
| `xmp34-w5-xtail-w20` | XMP3, XMP4 w → 5 and XMTAIL w → 20 | 49.67 | 63.14 | 60.84 |

All of [`feature/issue-638`](https://github.com/2AMLogic/sg13g2-bandgap/tree/c81f1450/sim/closed-loop-psrr/screen)'s
22 two-decimal readings reproduce (the `fs` column's second binding corner
included); the nine extra rows (`xmp34-w3/4/6/7`, `xtail-w15/25/30/40`,
`xmp34-w5-xtail-w20`) are added here.

**What the table says.**

- **Resizing `XMP4` alone is rejected on the operating point, not on PSRR.**
  One side of the `XMP3:XMP4` mirror changes, the output stage sources and
  sinks different currents, and the loop rebalances by offsetting the input
  pair: `|sns1 − sns2|` grows from 0.36 mV (as built, `bcs`/125 °C/3.63 V) to
  8.3 / 9.1 / 15.0 / 50.5 mV against the bench's 20 mV loop-closed band, and
  `vref_op_v` moves to 1.10549 / 0.98932 / 0.94382 / 1.37617 V from
  1.04252 V. The `xmp4-l1p5` decks fail the verdict at all three corners
  (`op_landed_far_from_seed; loop_not_closed`). Their PSRR at `bcs` is
  51.6–57.1 dB in any case.
- **Width on `XMP3`/`XMP4` or on `XMTAIL` is a null, not a gain.** At
  `bcs`/125 °C/3.63 V the vdd→vref residue passes through zero near
  w = 5 µm (`xmp34-w3` … `w8`: 54.31, 61.48, **90.55**, 64.20, 58.80,
  55.92 dB) and near w = 20 µm on the tail (`xtail-w15` … `w40`: 59.34,
  **81.64**, 58.63, 53.18, 47.82 dB). One µm either side of the first null
  costs 26–29 dB, five either side of the second 22–23 dB — the same
  near-cancellation DR-0017 attributes, now moved rather than shrunk. At
  `fs`/125 °C/2.97 V the same width sweeps are flat (64.0–72.9 dB and
  63.0–70.2 dB): the null does not travel with the corner, and both
  candidates read 12 dB *below* the as-built there (78.79 → 67.11 / 66.97).
- **Length on `XMP3`/`XMP4` levels the three corners.** `xmp34-l2` reads
  66.20 / 66.50 / 69.20 dB against the as-built's 52.65 / 78.79 / 70.78: it
  raises `bcs` by 13.6 dB, lowers the other two, and stays above 60 dB at all
  three. DR-0017 measured exactly this change unstable on the *previous* mirror (PM −16.5° at ×2 length, on a
  solve-quality-OK probe), so it is carried to the grid on PSRR alone and
  stability is left to #970. The 1.5 µm length (`xmp34-l1p5`, 63.37 / 69.44 /
  80.95) is also above 60 dB at all three; it is left off the grid because its
  lowest reading, 63.37 dB, is 2.8 dB under `xmp34-l2`'s lowest, 66.20 dB.
  `xmp34-l0p7` (48.34 at `bcs`) and the mixed 20/2 and 15/1.5 scalings (54.41,
  53.81) do not clear `bcs`.
- **`XMTAIL` length is the wrong direction at `bcs`** (48.11 / 49.34 dB at
  l = 2 / 1.5 µm, 51.46 at 20/2); `xtail-w5-l0p5` reads 57.84 / 71.62 / 92.29.
- **The input pair (#631's `p12-w2`) recovers 1.5 dB of a 7.3 dB shortfall
  at `bcs`**: 54.19 dB at 40 µm, 54.93 at 60 µm, 52.43 at 40/2. Rejected, as
  #638's own one-corner probe found.
- **The two widths together do not add**: `xmp34-w5-xtail-w20` reads
  49.67 / 63.14 / 60.84, worse than either alone.

Finalists to the grid: the issue's two, `xmp34-w5` and `xtail-w20`, and
`xmp34-l2` as the alternative that is not tuned to a null. These are the three
highest minima over the three corners in the table (67.11, 66.97 and
66.20 dB; next is `xmp34-w6` at 64.20). `xmp34-l1p5` has not run on the grid.

## 45-point grids

Fleet job `klt-sim-5d06403541cc` (c7i.4xlarge, ngspice 47, 180 decks). On
this attempt the runner was asked for a pool of 8 workers, which made every
unit 20–30× slower and timed 8 of the 180 out at 300 s (see *Reproduce*).
Those 8 were re-run on the fleet's default pool as the first eight decks of
job `klt-sim-1ae1e332e62e` (m6i.4xlarge, ngspice 47, the same worker PDK
stamp and engine as the original — `collect grid --retry` refuses the overlay
otherwise); all eight finished in 6.4–27 s, seven pass the bench's verdict
and the eighth, the `xmp34-l2` point below, fails it. In
`results/grid.tsv` the eight re-run rows carry `request = combined`, the
other 172 `grid`; `results/grid.environment.json` keeps the original job's
stamp and lists the retry job and its eight units under `retries`. An
errored or failed deck's partial numbers are not counted anywhere.

| candidate | change (µm) | graded points | at or below 60 dB | worst corner | worst PSRR @ DC (dB) | margin over 60 dB (dB) |
|---|---|---:|---:|---|---:|---:|
| `asbuilt` | as built | 45 of 45 | 8 | `bcs`/125 °C/3.63 V | 52.65478 | −7.34522 |
| `xmp34-w5` | XMP3, XMP4 w 10 → 5 | 45 of 45 | 0 | `bcs`/125 °C/2.97 V | 66.69138 | +6.69138 |
| `xtail-w20` | XMTAIL w 10 → 20 | 45 of 45 | 0 | `bcs`/125 °C/2.97 V | 66.53744 | +6.53744 |
| `xmp34-l2` | XMP3, XMP4 l 1 → 2 | 44 of 45 | 0 | `bcs`/125 °C/3.30 V | 64.84624 | +4.84624 |

The margin is the worst graded point against the ratified bound, unrounded
(`psrr_dc_lin` through the record path's own −20·log10). A candidate is
recommended only with all 45 points graded, valid and strictly above 60 dB;
`xmp34-l2` fails that on one point (`bcs`/−40 °C/3.30 V, `†` below).

Per-point DC PSRR (dB), each cell the three supplies 2.97 / 3.30 / 3.63 V
(`†` the deck ran but the bench's verdict failed: not a reading):

`asbuilt`:

| corner | −40 °C | 27 °C | 125 °C |
|---|---|---|---|
| `typ` | 76.43 / 78.95 / 65.45 | 76.46 / 70.78 / 59.93 | 82.07 / 62.36 / 53.37 |
| `bcs` | 77.92 / 75.99 / 64.41 | 78.99 / 68.81 / 59.04 | 97.15 / 61.03 / 52.65 |
| `wcs` | 75.31 / 82.74 / 66.47 | 74.70 / 72.98 / 60.81 | 76.91 / 63.90 / 54.23 |
| `sf` | 77.23 / 77.73 / 65.17 | 77.71 / 70.01 / 59.70 | 87.17 / 61.86 / 53.20 |
| `fs` | 75.72 / 80.34 / 65.73 | 75.38 / 71.61 / 60.17 | 78.79 / 62.92 / 53.57 |

`xmp34-w5`:

| corner | −40 °C | 27 °C | 125 °C |
|---|---|---|---|
| `typ` | 73.50 / 74.62 / 78.10 | 70.75 / 72.60 / 80.83 | 67.09 / 69.98 / 92.67 |
| `bcs` | 73.21 / 74.06 / 76.68 | 70.46 / 72.00 / 78.37 | 66.69 / 69.16 / 90.55 |
| `wcs` | 73.72 / 75.07 / 79.35 | 70.97 / 73.08 / 83.16 | 67.30 / 70.34 / 91.76 |
| `sf` | 73.45 / 74.52 / 77.87 | 70.71 / 72.50 / 80.39 | 67.03 / 69.81 / 99.46 |
| `fs` | 73.53 / 74.70 / 78.30 | 70.79 / 72.70 / 81.24 | 67.11 / 70.06 / 90.93 |

`xtail-w20`:

| corner | −40 °C | 27 °C | 125 °C |
|---|---|---|---|
| `typ` | 73.35 / 74.22 / 76.72 | 70.58 / 72.14 / 78.32 | 66.93 / 69.49 / 93.35 |
| `bcs` | 73.04 / 73.58 / 75.22 | 70.26 / 71.46 / 76.01 | 66.54 / 68.64 / 81.64 |
| `wcs` | 73.59 / 74.74 / 78.07 | 70.82 / 72.69 / 80.54 | 67.18 / 70.00 / 132.99 |
| `sf` | 73.30 / 74.10 / 76.45 | 70.53 / 72.01 / 77.86 | 66.87 / 69.31 / 89.09 |
| `fs` | 73.39 / 74.32 / 76.97 | 70.62 / 72.26 / 78.74 | 66.97 / 69.61 / 97.50 |

`xmp34-l2`:

| corner | −40 °C | 27 °C | 125 °C |
|---|---|---|---|
| `typ` | 73.37 / 71.50 / 69.86 | 70.27 / 69.20 / 69.15 | 66.31 / 66.18 / 69.18 |
| `bcs` | 72.67 / 70.25 † / 68.05 | 69.61 / 67.96 / 67.04 | 65.60 / 64.85 / 66.20 |
| `wcs` | 73.93 / 72.63 / 71.66 | 70.81 / 70.32 / 71.29 | 66.80 / 67.20 / 71.40 |
| `sf` | 73.09 / 71.02 / 69.21 | 70.02 / 68.73 / 68.39 | 66.07 / 65.69 / 68.06 |
| `fs` | 73.62 / 71.96 / 70.51 | 70.50 / 69.64 / 69.90 | 66.50 / 66.60 / 70.18 |

**What the grids say.**

- **The control is the record.** As built, all 45 points read
  `psrr_dc_lin`, `fb_op_v` and `vref_op_v` identical to
  `20261224-193044-632df2cd` at every printed digit, so the deck path and
  the harness's corner path measure the same thing — the re-run point
  (`typ`/125 °C/3.63 V, 53.36931 dB) included.
- **`xmp34-w5` and `xtail-w20` clear all 45 points with +6.5 to +6.7 dB
  to spare, and they move the problem rather than remove it.** The
  3.63 V/125 °C family that fails as built (52.65–54.23 dB) now reads
  81.6–133 dB — that is where their null sits — while the 2.97 V/125 °C
  family, 76.9–97.2 dB as built, drops to 66.5–67.3 dB and becomes the
  binding corner for every process. The three re-run points of each
  (`typ`/125 °C/2.97 V and two more at 3.30–3.63 V) land inside those
  families and move no worst corner: the minima stay `bcs`/125 °C/2.97 V at
  66.69138 and 66.53744 dB. Their grids have the same floor
  everywhere else too: 70.3–70.8 dB at 27 °C/2.97 V against the as-built's
  74.7–79.0.
- **`xmp34-l2` is flat** — 64.85 to 73.93 dB over the 44 graded points, no
  null, every process at 125 °C within 1.2 dB — but carries +4.85 dB at its
  worst point and two marks against it: DR-0017's instability measurement
  for this change on the previous mirror, and `bcs`/−40 °C/3.30 V, a
  persistent solve failure. On the re-run (27 s, the default pool) that
  deck completed and read the same degenerate equilibrium as before —
  `vref_op_v` 0.641 V against the as-built's 1.048 V, `|sns1 − sns2|` 43 mV
  against 0.12 mV — so the bench's verdict fails it
  (`op_landed_far_from_seed; loop_not_closed`) and its 70.25 dB is not a
  reading. The other three candidates converge at that point from the same
  seed. The first attempt's 300 s timeout there was the pool, not the deck:
  the AC analysis finishes; it is the operating point that is wrong.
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
`xtail-w20`, and `bcs`/125 °C/3.30 V for `xmp34-l2`; the eight re-run grid
points moved none of them. Two deck lists ran for those corners, in the same
fleet request as the grid retries ([`requests/request-combined.json`](requests/request-combined.json),
8 + 369 + 1,272 decks, job `klt-sim-1ae1e332e62e`, m6i.4xlarge, ngspice 47):

- **Changed size, stepped** (`pert`, 369 decks; `results/pert.tsv`): the
  finalist's one changed size over ±20 % of its nominal in 1 % steps (41
  points) — `xmp34-w5`'s w on `XMP3`/`XMP4` 4.0–6.0 µm, `xtail-w20`'s w on
  `XMTAIL` 16–24 µm, `xmp34-l2`'s l on `XMP3`/`XMP4` 1.6–2.4 µm — each at
  `bcs`/125 °C/2.97 V (worst for the first two), `bcs`/125 °C/3.30 V (worst
  for `xmp34-l2`) and `bcs`/125 °C/3.63 V (where the first two sit on their
  null). Step size 1 % of the nominal; 369 of 369 graded, 0 invalid or
  missing, 0 decks with amplifier cards off the netlist.
- **Seeded mismatch draws** (`mc`, 1,272 decks): 200 draws per finalist at
  `bcs`/125 °C/2.97 V and at `bcs`/125 °C/3.30 V against the SG13G2
  `*_mismatch` sections (`hbt_bcs_mismatch` / `mos_ff_mismatch` /
  `res_bcs_mismatch`), `.options rndseed = 20261225 + i` at netlist level
  ahead of the `.lib` cards — the `sim/closed-loop-vref-mc` method — each
  corner with a parity duplicate of draw 0 (must read the same) and a
  negative control of 10 seeds plus one unseeded deck against the plain
  sections, which carry no `agauss()` (all 11 must read the same). Seed
  20261225, 200 draws per point. **Run on the fleet, not yet collected**
  (status below).

### Changed size, stepped (`results/pert.tsv`)

| candidate | changed size | nominal (µm) | corner | -20 % | -10 % | -5 % | -2 % | -1 % | +0 % | +1 % | +2 % | +5 % | +10 % | +20 % |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `xmp34-w5` | w of XMP3, XMP4 | 5 | `bcs`/125 °C/2.97 V | 64.52 | 65.58 | 66.13 | 66.46 | 66.58 | 66.69 | 66.81 | 66.92 | 67.27 | 67.87 | 69.13 |
| `xmp34-w5` | w of XMP3, XMP4 | 5 | `bcs`/125 °C/3.30 V | 62.45 | 65.35 | 67.10 | 68.29 | 68.72 | 69.16 | 69.62 | 70.11 | 71.71 | 75.11 | 94.79 |
| `xmp34-w5` | w of XMP3, XMP4 | 5 | `bcs`/125 °C/3.63 V | 61.48 | 67.73 | 73.37 | 79.80 | 83.63 | 90.55 | 104.41 | 87.68 | 76.78 | 70.17 | 64.20 |
| `xtail-w20` | w of XMTAIL | 20 | `bcs`/125 °C/2.97 V | 69.98 | 68.01 | 67.22 | 66.80 | 66.67 | 66.54 | 66.41 | 66.29 | 65.93 | 65.39 | 64.47 |
| `xtail-w20` | w of XMTAIL | 20 | `bcs`/125 °C/3.30 V | 80.59 | 76.85 | 71.76 | 69.75 | 69.18 | 68.64 | 68.14 | 67.67 | 66.40 | 64.65 | 62.03 |
| `xtail-w20` | w of XMTAIL | 20 | `bcs`/125 °C/3.63 V | 61.51 | 68.58 | 76.88 | 102.76 | 88.44 | 81.64 | 77.88 | 75.27 | 70.29 | 65.58 | 60.37 |
| `xmp34-l2` | l of XMP3, XMP4 | 2 | `bcs`/125 °C/2.97 V | 68.51 | 66.82 | 66.16 | 65.82 | 65.71 | 65.60 | 65.50 | 65.40 | 65.11 | 64.68 | 63.95 |
| `xmp34-l2` | l of XMP3, XMP4 | 2 | `bcs`/125 °C/3.30 V | 78.68 | 68.91 | 66.58 | 65.49 | 65.16 | 64.85 | 64.55 | 64.26 | 63.47 | 62.35 | 60.58 |
| `xmp34-l2` | l of XMP3, XMP4 | 2 | `bcs`/125 °C/3.63 V | 67.60 | 84.26 | 71.03 | 67.80 | 66.96 | 66.20 | 65.51 | 64.88 | 63.25 | 61.13 | 58.18 |

Spread per window around the nominal (all steps inside the window):

| candidate | corner | window | valid steps | PSRR min–max (dB) | at or below 60 dB | invalid steps |
|---|---|---:|---:|---|---:|---|
| `xmp34-w5` | `bcs`/125 °C/2.97 V | ±1 % | 3 of 3 | 66.58–66.81 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/2.97 V | ±2 % | 5 of 5 | 66.46–66.92 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/2.97 V | ±5 % | 11 of 11 | 66.13–67.27 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/2.97 V | ±10 % | 21 of 21 | 65.58–67.87 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/2.97 V | ±20 % | 41 of 41 | 64.52–69.13 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.30 V | ±1 % | 3 of 3 | 68.72–69.62 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.30 V | ±2 % | 5 of 5 | 68.29–70.11 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.30 V | ±5 % | 11 of 11 | 67.10–71.71 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.30 V | ±10 % | 21 of 21 | 65.35–75.11 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.30 V | ±20 % | 41 of 41 | 62.45–94.79 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.63 V | ±1 % | 3 of 3 | 83.63–104.41 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.63 V | ±2 % | 5 of 5 | 79.80–104.41 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.63 V | ±5 % | 11 of 11 | 73.37–104.41 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.63 V | ±10 % | 21 of 21 | 67.73–104.41 | 0 | none |
| `xmp34-w5` | `bcs`/125 °C/3.63 V | ±20 % | 41 of 41 | 61.48–104.41 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/2.97 V | ±1 % | 3 of 3 | 66.41–66.67 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/2.97 V | ±2 % | 5 of 5 | 66.29–66.80 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/2.97 V | ±5 % | 11 of 11 | 65.93–67.22 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/2.97 V | ±10 % | 21 of 21 | 65.39–68.01 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/2.97 V | ±20 % | 41 of 41 | 64.47–69.98 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.30 V | ±1 % | 3 of 3 | 68.14–69.18 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.30 V | ±2 % | 5 of 5 | 67.67–69.75 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.30 V | ±5 % | 11 of 11 | 66.40–71.76 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.30 V | ±10 % | 21 of 21 | 64.65–76.85 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.30 V | ±20 % | 41 of 41 | 62.03–110.74 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.63 V | ±1 % | 3 of 3 | 77.88–88.44 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.63 V | ±2 % | 5 of 5 | 75.27–102.76 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.63 V | ±5 % | 11 of 11 | 70.29–102.76 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.63 V | ±10 % | 21 of 21 | 65.58–102.76 | 0 | none |
| `xtail-w20` | `bcs`/125 °C/3.63 V | ±20 % | 41 of 41 | 60.37–102.76 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/2.97 V | ±1 % | 3 of 3 | 65.50–65.71 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/2.97 V | ±2 % | 5 of 5 | 65.40–65.82 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/2.97 V | ±5 % | 11 of 11 | 65.11–66.16 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/2.97 V | ±10 % | 21 of 21 | 64.68–66.82 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/2.97 V | ±20 % | 41 of 41 | 63.95–68.51 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.30 V | ±1 % | 3 of 3 | 64.55–65.16 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.30 V | ±2 % | 5 of 5 | 64.26–65.49 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.30 V | ±5 % | 11 of 11 | 63.47–66.58 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.30 V | ±10 % | 21 of 21 | 62.35–68.91 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.30 V | ±20 % | 41 of 41 | 60.58–78.68 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.63 V | ±1 % | 3 of 3 | 65.51–66.96 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.63 V | ±2 % | 5 of 5 | 64.88–67.80 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.63 V | ±5 % | 11 of 11 | 63.25–71.03 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.63 V | ±10 % | 21 of 21 | 61.13–84.26 | 0 | none |
| `xmp34-l2` | `bcs`/125 °C/3.63 V | ±20 % | 41 of 41 | 58.18–96.01 | 7 | none |

**What the size steps say.**

- **At the corner that binds them, neither finalist is null-tuned.** Over
  the whole ±20 % sweep at `bcs`/125 °C/2.97 V `xmp34-w5` reads
  64.52–69.13 dB and `xtail-w20` 64.47–69.98 dB, both monotonic and gentle
  (about 0.1 dB per 1 % step), every step at or above 64.47 dB (+4.47 dB
  over the bound). Within ±10 % the spread is under 2.7 dB (65.58–67.87 and
  65.39–68.01 dB); within ±5 % under 1.3 dB.
- **The null is where stage 1 put it, at 3.63 V.** `xmp34-w5` at
  `bcs`/125 °C/3.63 V peaks at 104.41 dB (+1 %) and falls to 61.48 dB at
  −20 %; `xtail-w20` peaks at 102.76 dB (−2 %) and falls to 60.37 dB at
  +20 %. Those corners are not binding (81.6–133 dB on the grid), and the
  same steps at the binding corner move by under a seventh of that.
- **`xmp34-l2`'s length is the fragile one at its own worst corner**: at
  `bcs`/125 °C/3.30 V the sweep spans 60.58–78.68 dB, and at
  `bcs`/125 °C/3.63 V seven of the 41 steps read at or below 60 dB (58.18 dB
  at +20 %). The length change is not tuned to a null, but its margin
  thins by 4.3 dB over a 20 % length error at its worst corner, against
  2.1–2.2 dB for either width change at theirs.

### Seeded mismatch draws (`mc`): run, not collected

The 1,272-deck list does not fit the fleet's whole-job ceiling: about 1.5 %
of the seeded decks converge very slowly (four timed out at the unit's
300 s in the first job, one more passed at 249 s), and job
`klt-sim-1ae1e332e62e` was killed at the 3600 s ceiling after 686 units (the
8 grid retries, all 369 `pert` decks and 309 `mc` decks). The remaining 967
`mc` decks were re-issued as four single-job slices of the same request,
each its own `request-combined-mc<n>.json` in the work dir and each run on
the fleet's default pool:

| slice | decks | fleet job | outcome |
|---|---:|---|---|
| `combined` (first job) | 1,272 of which 309 ran | `klt-sim-1ae1e332e62e` | `xmp34-w5` at 2.97 V: 209 pass, 3 unit timeouts; at 3.30 V: 96 pass, 1 unit timeout; 963 `batch_job_timeout` |
| `combined-mc1` | 212 | `klt-sim-f7a09fa3fbd7` | `xtail-w20` at 2.97 V: 211 pass, 1 unit timeout |
| `combined-mc3` | 328 | `klt-sim-1af2cc0372a5` | `xmp34-w5` at 3.30 V, the rest: 114 pass, 2 unit timeouts; `xtail-w20` at 3.30 V: 211 pass, 1 unit timeout |
| `combined-mc4` | 215 | `klt-sim-762017cd84a1` | `xmp34-l2` at 2.97 V: 209 pass, 3 unit timeouts; the three `xmp34-w5` 2.97 V timeouts re-ran and timed out again |
| `combined-mc2` | 212 | `klt-sim-f7735ed93117` | `xmp34-l2` at 3.30 V (its worst corner): the Spot instance was reclaimed at 1,390 s (`state: interrupted`); nothing collected |

So five of the six finalist × corner points have a fleet report for every
deck — 1,060 decks graded or timed out, of which 1,050 pass and 10 are
outstanding unit timeouts — and the sixth, `xmp34-l2` at its worst corner, has none.
`collect mc` grades a stage only whole (it writes nothing while any deck
never came back, and `results/mc.tsv` must hold exactly
`request-mc.json`), so **no mismatch number is quoted here**: the draws'
spread, the count at or below 60 dB, the parity duplicate and the negative
control are all read from the table once it exists. **The mismatch half of
acceptance criterion 3 is open.** To finish it, restore the four earlier
reports and re-run `combined-mc2` (*Reproduce*, *Finishing the committed
run*).

The ten outstanding timeouts are decks to look at separately, and they are not
equally well established:

- **Four timed out twice** (the first job and a slice): `xmp34-w5` 2.97 V
  draws 55, 79, 88 and 3.30 V draw 6.
- **Six have one recorded unit timeout**, in the slice that ran them:
  `xmp34-w5` 3.30 V draw 116 (`mc3`); `xtail-w20` 2.97 V draw 46 (`mc1`) and
  3.30 V draw 119 (`mc3`); `xmp34-l2` 2.97 V draws 4, 55, 98 (`mc4`). Each is
  also in the first job's `unrecovered_ids`, which does not say the draw
  failed to solve there.

A mismatch draw that keeps the AC analysis from finishing in 300 s is an
invalid run to count, not a reading.

## Recommendation

**`xmp34-w5`: `XMP3`/`XMP4` w 10 µm → 5 µm, with `xtail-w20` the equal
alternative — selected on the grid and the size steps; not to be applied
before the mismatch check is collected.**

- On the complete 45-point grids `xmp34-w5` clears every point with
  +6.69138 dB at its worst (`bcs`/125 °C/2.97 V, 66.69138 dB, 0 of 45 at or
  below 60 dB, 0 invalid); `xtail-w20` is within 0.15 dB of that
  (66.53744 dB at the same corner, 0 of 45, 0 invalid). The margin between
  them is not a reason to choose.
- The stepped size backs both: at that binding corner every step within
  ±20 % of the nominal stays above 64.4 dB (`xmp34-w5` 64.52–69.13 dB,
  `xtail-w20` 64.47–69.98 dB, 41 of 41 steps graded each), so neither
  depends on landing exactly on its nominal width. Stage 1's sharp nulls
  are at 3.63 V, a corner that no longer binds.
- What separates them is the HF notch. `xmp34-w5` makes the closed-loop
  resonance *shallower* (−6.96 to −3.35 dB against the as-built's −10.48 to
  −5.32 dB, at the same 11.7–13.6 MHz); `xtail-w20` makes it *deeper* and
  moves it up (−14.20 to −5.64 dB at 15.8–18.5 MHz). A deeper closed-loop
  resonance near crossover is the direction DR-0017 recorded for the
  length scalings that then measured unstable, so of the two, `xtail-w20`
  is the one #970's loop solve should qualify first.
- `xmp34-l2` is **not** recommended, and now fails the issue's grid
  condition outright: one of its 45 points (`bcs`/−40 °C/3.30 V) is a
  persistent solve failure (a degenerate equilibrium the bench's verdict
  rejects), it has the smallest margin of the three (+4.84624 dB), its
  length sweep loses 4.3 dB of that margin over ±20 % at its worst corner
  and falls below 60 dB at 3.63 V, and DR-0017 measured exactly this change
  unstable on the previous mirror.

**What this is conditional on.** The seeded mismatch draws at the worst
corner have run for `xmp34-w5` and `xtail-w20` but are not collected
(*Sensitivity at the worst corner*): until `results/mc.tsv` exists and its
draws, parity duplicate and negative control read as the issue requires,
#638 should treat `xmp34-w5` as the selected *shape* of change and gate its
application on that table. If the worst corner's draws do not stay above
60 dB, neither candidate is robust enough and the screen needs a different
knob. #970 owns the stability qualification.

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
| [`requests/`](requests/) | the deck-list requests: `screen` and `grid` as submitted; `pert`, `mc` and `combined` as submitted for the retry and the two sensitivity lists (the `mc` list ran again as four work-dir slices of `combined`, not committed: they are `combined`'s `decks` minus the units the first job passed, rebuilt by `gen_screen.py slices`) |
| [`results/<stage>.tsv`](results/) | one row per deck: candidate, corner, sections, seed, unit status, verdict, `psrr_dc_db` and the other record-path columns, `fb_seed_v`/`fb_ref_v`/`fb_delta_v`, `amp_cards_ok`, deck and stdout sha256 |
| [`results/<stage>.environment.json`](results/) | the fleet report's `klt` version, engine and `remote` block (job id, instance, worker PDK stamp); `grid`'s also lists the retry job and its units under `retries`; a stage read from several jobs (`collect --run a,b`) adds `runs`, one remote block per job |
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
      --format json -o artifacts/$1 > report-$1.json 2> klt-$1.log )
}
# from scratch: one request per stage
for stage in screen grid pert; do
  run $stage
  python3 $S collect $stage --work "$W"        # writes results/$stage.tsv
done
# The 1,272-deck mc list does not finish within the fleet's 3,600 s whole-job
# ceiling as one job: six requests of 212 decks, one finalist x corner each.
PARTS=$(python3 $S split mc --work "$W")        # mc-1,...,mc-6
for part in ${PARTS//,/ }; do run $part; done
python3 $S collect mc --work "$W" --run "$PARTS"
python3 $S summary                              # the tables above
```

None of these passes `klt sim --resume`: `collect` refuses the units it
carries over (*What `collect` requires*). To re-read a job that was submitted
but whose report was lost, use `--attach` as below.

### Finishing the committed run

`results/grid.tsv` and `results/pert.tsv` are complete; only `mc` is left. Do
**not** run `combine` for this: it takes the errored rows of today's
`grid.tsv`, of which there are none, so it writes a 1,641-deck list that is
not the 1,649-unit list job `klt-sim-1ae1e332e62e` ran. `slices` rebuilds that
list from `requests/request-combined.json`, and the four slice requests from
it and the first job's recovered unit ids in `results/pert.environment.json`
(so do not re-collect `pert` first). All three `prepare` steps are needed,
because the combined list names grid and `pert` decks too:

```sh
# in the shell set up above (W, S, SEED; `prepare grid`, `pert`, `mc` as above)
python3 $S slices --work "$W"                   # 1649; 212, 212, 328, 215 decks
# restore the earlier reports and stdout: --attach launches and uploads nothing
attach() {
  ( cd "$W" && klt sim request-$1.json --backend batch --attach $2 \
      --format json -o artifacts/$1 > report-$1.json 2> klt-$1.log )
}
attach combined     klt-sim-1ae1e332e62e        # exit 4: it has errored units
attach combined-mc1 klt-sim-f7a09fa3fbd7
attach combined-mc3 klt-sim-1af2cc0372a5
attach combined-mc4 klt-sim-762017cd84a1
run combined-mc2                                # the one slice still to run
python3 $S collect mc --work "$W" \
    --run combined,combined-mc1,combined-mc2,combined-mc3,combined-mc4
python3 $S summary
```

On 2026-12-26 the four `attach` lines restored the reports, and `collect mc`
over them alone stopped on exactly the 212 `combined-mc2` units. Attaching
relies on the fleet still holding each job's outputs; once it does not, the
`mc` list has to be run again in full. The requests carry the submitting
host's `batch.provision_script_path`; change it if yours differs.

### What `collect` requires

Each report must name its fleet job and hold exactly the units of the request
it is collected as, and a report with two results for a unit is refused. Runs
pooled into one table (several `--run` labels, or a `--retry` over the
original) must report the same engine version and installed PDK (variant,
version, stamp and install digests) and show they executed the same model
files: the image's own on both, or staged models with equal worker digests,
with no model comparison reporting a mismatch. Missing evidence refuses like a
difference. So if the fleet image has changed since the earlier jobs,
`combined-mc2` cannot be pooled with them.

A job that was killed or failed also lists every deck it has no result for, as
an `error` placeholder (named in `unit_recovery.unrecovered_ids`, with no deck
hash). A placeholder is not an attempt: it never replaces another job's result,
and a deck with nothing else is reported as never come back. Two passing
results are refused only for a row being collected, so a control that several
retries re-ran does not block them.

A unit marked `resumed` (`klt sim --resume` carried it over from an earlier
run) is refused when it would contribute a row. The report puts it under the
new run's environment and records neither the job nor the environment that
produced it. Run that request again without `--resume`.

`--retry` replaces only the errored rows and records the replacing run and
its units under `retries` in the sidecar; a job the sidecar already names is
refused, so one attempt is never counted twice. Only one collector at a time
writes a results directory. Each sidecar records its table's digest
(`table_sha256`), so a retry refuses a table and sidecar that do not belong
together. Whenever it refuses, `collect` writes nothing.

The eight grid retries in the committed `results/grid.tsv` (`request` =
`combined`) replaced timeouts from job `klt-sim-5d06403541cc` with units of
job `klt-sim-1ae1e332e62e`.

On 2026-12-25 the fleet's shared vCPU budget was oversubscribed for most of
the session (launches refused `batch_no_capacity` for up to 40 minutes per
job); each request was resubmitted with `--resume` until it launched. The
runner's default deck pool is left alone on purpose: a request asking for
`max_workers` 8 on the 8-core `c7i.4xlarge` ran every unit 20–30× slower
(median 1.1 s → 41 s) and timed 8 of 180 units out at 300 s (job
`klt-sim-5d06403541cc`; since re-run, above).
