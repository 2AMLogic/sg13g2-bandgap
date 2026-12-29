# 0018: the evidence standard for layout/signoff evidence is the PyPI `klayout-tools==0.10.9` pin, the first release whose curated decks value a folded resistor through the bend model

- **Status**: proposed
- **Date**: 2026-12-26
- **Decided by**: Loom Builder (agent), issue #947

## Context

Record 0016 made the exact PyPI release `klayout-tools==0.8.0` the evidence
standard and named its natural bump point: "when the upstream gap is fixed
— that fix is the natural bump point, via the bump procedure above." Two
upstream fixes have landed since, and both bear on this block's evidence:

1. **The bend model** ([klayout-tools#9428], fixed by klayout-tools#9455).
   The 0.8.0 curated resistor classes value a serpentine as a straight bar
   of `area / W`. Issue #907 redrew every folded poly resistor in the PDK's
   own serpentine convention, sized to the PDK compact model, so under
   0.8.0 each extracts shorter than its schematic `l` by about its bend
   term: R1 −7.1 %, R2 −3.4 %, RPU −0.24 %. That produced the three waived
   `report-regression-waivers.json` entries, the two waived PEX anchors
   (`evidence-freshness-waivers.json`, the core/startup pairs deliberately
   kept as pre-#907 bytes), and the 10 % `RES_BEND_ALLOWANCE` that
   `sim/tools/gen_pex_netlist_body.py` needed to accept a fresh extraction
   at all (#436's option A). The fix is in `v0.10.1` and later.
2. **The containment and Offgrid rule families** (record 0016,
   "Consequences"). The 0.8.0 deck cannot observe `metal1.enclosing.cont.1`
   (#572) or `cont.ongrid.1` (#573), so the committed `clean` verdicts on
   those two cells were clean only within the deck's scope. Record 0016
   asked that a future bump "prefer a release whose deck carries the
   containment/Offgrid families".

The operator hold on PR #383 names the same condition from the other side: a
pinned release that contains klayout-tools#4445. `v0.10.9` contains that
merge commit; `v0.8.0` does not.

Measured comparison, one run per cell per pin on the committed GDS, the
committed references and (for the "same request" columns) the committed
requests, 2026-12-26. SG13G2 first; every count is
`error_count` / `mismatch_count` (LVS) or `status` / `violation_count`
(DRC), with `devices matched/layout` and `nets matched/layout`:

| Cell | DRC 0.8.0 → 0.10.9 | LVS, same request, 0.8.0 → 0.10.9 | LVS, 0.10.9 with this record's options |
| --- | --- | --- | --- |
| `bandgap_amp` | `clean`/0 → `clean`/0 | `match` 0/0, 9/9, 9/9 → same | unchanged (no folded resistor) |
| `bandgap_core` | `clean`/0 → `clean`/0 | `mismatch` 12/15, 261/263, 249/257 → 12/15, 261/263, 249/257 | `mismatch` **10**/15, 262/263, 251/257 |
| `bandgap_startup` | `clean`/0 → `clean`/0 | `mismatch` 4/7, 2/3, 2/5 → 4/7, 2/3, 2/5 | **`match` 0**/5, 3/3, 5/5 |
| `bandgap_top` | `clean`/0 → `clean`/0 | `mismatch` 10/14, 272/275, 252/261 → 10/14, 272/275, 252/261 | `mismatch` **4**/14, 275/275, 257/261 |
| `bandgap_top`, PDK runset | — | `mismatch` 808/808 → **552**/808 | unchanged |
| `bandgap_top`, ERC | `erc_status` `clean` → `clean` | | |
| `sg13cmos5l-bandgap_amp` | `clean`/0 → `clean`/0 | `mismatch` 7/8 → 7/8 | unchanged |
| `sg13cmos5l-bandgap_core` | `clean`/0 → `clean`/0 | `mismatch` 23/25 → 23/25 | unchanged |
| `sg13cmos5l-bandgap_startup` | `clean`/0 → `clean`/0 | `mismatch` 15/18 → 15/18 | unchanged |
| `sg13cmos5l-bandgap_top` | `clean`/0 → `clean`/0 | `mismatch` 14/16 → 14/16; runset 21/21 → 21/21; ERC `violations` (10 `erc.missing_tie`) → same, now run with `--deck sg13cmos5l` so `erc.supply_short` (and `.substrate`) is checked | unchanged |

Every extraction keeps its device counts. `bandgap_amp.pex.spice` re-mints
byte-identical; the other three SG13G2 netlists move only on the folded
resistors' cards (plus, in `bandgap_startup`, the wire parasitics, because
its committed netlist predated the #573/#907 folds, and in `bandgap_core`,
the extraction order):

| Device | Schematic `l` | 0.8.0 `L` | 0.10.9 `L` | Residual at 0.10.9 |
| --- | --- | --- | --- | --- |
| SG13G2 R1 | 37.2u | 34.55U (−7.1 %) | 37.224595U | +0.066 % |
| SG13G2 R2 | 82.7u | 79.9U (−3.4 %) | 82.743243U | +0.052 % |
| SG13G2 RPU | 1411.3u | 1407.86U (−0.24 %) | 1410.032973U | −0.090 % |
| SG13CMOS5L R2 | 85.1u | 82.3U | 85.143243U | +0.051 % |
| SG13CMOS5L R1 | 647u | 642.6U | 647.12973U | +0.020 % |
| SG13CMOS5L RPU | 1411.3u | 1407.86U | 1410.032973U | −0.090 % |

Three facts narrow the decision:

1. **The bend model is active but not exact.** The residual is the deck's
   generic bend term against the PDK compact model's own; it is largest on
   the resistor with the most bends (RPU, 31). Because `klt lvs` compares
   `r`/`l_um` exactly, the pin bump alone clears nothing on the curated
   LVS reports: that is the "same request" column above.
2. **`bandgap_core`'s R2 stays unpaired under any tolerance.** Controlled
   runs on a scratch copy of the reference (nothing committed): R2 pairs
   only when its reference `r` **and** `L` are set exactly equal to the
   layout values; with either alone, or with `options.parameter_tolerance`
   at 0.002 or 0.01, it stays `device.unmatched` and takes `CB2` and `VSS`
   with it. R1, same class and same kind of residual, pairs because both of
   its nets are reachable by topology through other devices. R2's `cb2` net
   has no other extracted terminal (its neighbours are the diode-connected
   `Q2`, a class this deck does not recognise), so the only route to it is
   through R2 itself, and the engine's pairing requires exact parameter
   equality there. `options.parameter_tolerance` is a snap-and-recompare of
   already-matched pairs and never reaches it. That is a tool gap, filed as
   [klayout-tools#11339]; not routed around here.
3. **The new deck sees the two classes record 0016 could not.** Every SG13G2
   DRC report's `coverage.checked` gains `cont.ongrid.1` and
   `metal1.enclosing.cont.1` (amp/core/top also `metal2.enclosing.via1.1`),
   `deck_scope` gains the Offgrid and the four upper-landing containment
   families, and every cell is still `clean`/0. The 0.8.0 deck's deck hash
   is `1c95db40…` (sg13g2) / `5a43b8eb…` (sg13cmos5l); 0.10.9's are
   `bcfa8067…` / `fabcfa52…`.

Not probed: 0.10.10 (released 2026-12-24, after the curation that measured
0.10.9), `bandgap_amp`'s ERC, and `klt pex`.

## Decision

**The evidence standard for every layout verdict and signoff grade in this
repo is the exact PyPI release `klayout-tools==0.10.9` — the same release
CI's `klayout-tools==` pin installs.** It supersedes record 0016's pin; the
rest of that record's procedure stands unchanged.

1. **The folded-resistor residual is a declared design tolerance of
   0.2 %.** The three SG13G2 `lvs_request.json` files carry
   `"options": {"parameter_tolerance": 0.002}`, and
   `gen_pex_netlist_body.py`'s `RES_BEND_ALLOWANCE` is the same number
   (tightened from 10 %; the self-test holds the two equal). One number, one
   statement: an extracted folded resistor within 0.2 % of its schematic
   card is the same device. "Within 0.2 %" means `klt lvs`'s relative
   difference, `|a - b| / max(|a|, |b|)` (the larger magnitude, not the
   schematic value), at or below 0.002; the generator computes the same
   fraction, so the two accept the same pairs. 0.2 % is the round number above the worst
   measured residual (0.09 %) with margin, and it is far inside the
   resistor's own process spread. Every absorbed parameter is disclosed in
   the report as a `device.parameter_tolerated` warning carrying both
   values, so a `match` reached through the tolerance is not
   indistinguishable from one where the numbers agreed.
   `klt lvs` applies `parameter_tolerance` to the whole compare, so the
   scope is enforced by `.github/scripts/check_lvs_tolerance_scope.py`: a
   tolerated parameter on anything but a folded resistor's `r`/`l_um` fails
   CI. So does a report whose detail entries do not account for every
   tolerated finding in `category_counts` (`--omit-mismatches`). Negative control: a scratch reference with straight unit `RU128` at
   3.435 µm against the drawn 3.430 µm keeps `bandgap_top` at 4 errors
   under the tolerance, and the checker rejects its report.
2. **`bandgap_startup`'s `rhigh` compare is scoped to `R`, `L`, `W`**, the
   scope `bandgap_top`'s request already declared for the same class. Not a
   weakening: the default compare adds `a`/`p`, which the bend model
   changes by construction (a bend-aware body has corner squares a
   straight-bar card does not state), and those two parameters are not what
   the card claims.
3. **The reference cards stay the schematic's.** No reference value is
   derived from the layout to make LVS pass. The residual is absorbed by a
   declared tolerance on the compare, not by editing what is compared
   against.
4. **`bandgap_core`'s R2 finding stays visible, unwaived.** With the
   tolerance, `bandgap_core` reads `mismatch`, 10 errors: the 4 of the
   permanent bipolar-recognition cause (3 `NPN13G2` `device.unmatched` plus
   their `topology` entry) and the 6 of R2's pairing gap (2
   `device.unmatched`, 4 `net.unmatched`), filed upstream as
   klayout-tools#11339. No regression entry is needed because nothing
   worsens against the merge base (12 → 10 errors, devices 261 → 262, nets
   249 → 251); the #907 entries self-expire and are deleted.
5. **Every affected report is re-minted in this PR**, per record 0016's
   procedure: all eight cells' DRC and LVS, the nine extractions (the
   SG13G2 PEX pairs, the three SG13CMOS5L leaf extracts and its top's plain
   and parasitic extracts), the two ERC reports, both PDK-runset LVS
   reports, the signoff verdict of record and the item-8 report it cites. Measured deltas beyond the tables above:
   - `bandgap_top`'s PDK-runset LVS keeps its 808 findings and drops from
     808 to 552 error-severity: the newer comparer reclassifies the 256
     `pin.unmatched` findings as warnings and renames `device.property`
     (5) to `device.connectivity` — the same reclassification the retired
     `0.9.3.dev663` mint showed and record 0016's runset note already
     records. Not a design change.
   - The signoff verdict stays **tier none, 5 of 11** (items 1, 2, 3, 8,
     10 `met`). Item 11 stays `unmet`/`lvs_did_not_pass` with `VDD`/`VSS`
     listed. That needs the SG13G2 ERC to be run with `--deck sg13g2`:
     without it 0.10.9 cannot decide substrate isolation
     (`substrate_isolation_undecidable`), rejects the ERC half and grades
     `check_failed`. With it `erc.supply_short.substrate` is checked, with
     zero findings, and the deck's resistor bodies are no longer counted as
     conductor. The item-2/3 DRC citation's `deck_scope` now carries the
     Offgrid and containment families, so #572's and #573's classes are
     measured by the pinned deck, at 0, on every cell — the follow-up
     record 0016 left open.
   - The item-8 report is re-issued as the 26 December 2026 dated report
     with the same records and the same figures: the five current records
     are schematic benches that consume no extraction, and none was
     re-run. Every post-layout record it cites was run against an earlier
     extraction and is disclosed stale for that reason. The re-minted
     netlists' own re-runs are tracked in #988 (with #278, #387 and #946).

### Scope extension to two SG13CMOS5L reports (2026-12-29, issue #1002)

The curated LVS requests of `sg13cmos5l-bandgap_amp` and
`sg13cmos5l-bandgap_top` also declare `parameter_tolerance: 0.002`, so both
reports join the scope checker's registry:

| Report | Folded resistors | Measured residual (`r`, `l_um`) |
|---|---|---|
| `sg13cmos5l-bandgap_amp` | `rhigh` `RB` | -0.18 % |
| `sg13cmos5l-bandgap_top` | `rhigh` `RB`, `RPU` | -0.18 %, -0.09 % |

The number is unchanged. `RB` is the compensated amplifier's 42-leg
serpentine; the extractor's bend term differs from the PDK compact model
(klayout-tools#11970). Its residual is above the 0.09 % this record was
sized on and leaves less margin under 0.2 %. `sg13cmos5l-bandgap_top` also
compares `rppd` on `R`, so the tolerance reaches those devices. None is
absorbed, none is listed, and the checker fails if one ever is.

## Alternatives considered

- **Keep 0.8.0 and the 10 % allowance** — leaves every folded resistor
  extracting 3–7 % short of its card, three waived LVS regressions and two
  waived PEX anchors in place, and the DRC evidence blind to two classes the
  layout is known to have carried markers in. Rejected: this is the bump
  point record 0016 named.
- **Bump the pin and leave the requests alone** — re-mints every report but
  clears nothing on the SG13G2 LVS reports (the "same request" column); the
  waivers would have to be re-pinned on a report that now carries a 0.07 %
  residual as an error. Rejected: a 0.07 % residual on a resistor is not a
  finding.
- **A waived finding instead of a tolerance** — keep the exact compare and
  waive `device.property` on the folded resistors. Rejected: it leaves
  `bandgap_startup` at `mismatch` for a residual nobody disputes and makes
  every future re-mint carry a waiver edit. The tolerance states the actual
  claim and is disclosed per parameter in the report.
- **A wider tolerance (1 %)** — absorbs the residual with ten times the
  margin and would also absorb a real card error of up to 1 % on a 255-unit
  ladder whose ratio is the trim step. Rejected; 0.2 % is the smallest round
  number that clears the measured worst case with margin.
- **Set the reference cards to the bend-aware values** — makes R2 pair and
  every residual vanish. Rejected: it derives the reference from the layout,
  which is the one thing an LVS reference must not be, and the issue's
   curation says so.
- **`hints.same_nets` to pair R2 by label** — hides the pairing gap from the
   report without fixing it. Rejected: the canary's job is to surface tool
   gaps, and the finding is now attributed and filed.
- **Pin 0.10.10** — two days newer than the release the curation probed;
  nothing measured on it. Rejected for this record; the next bump's
  candidate.

## Consequences

- Every committed layout report (29 of them) reads
  `provenance.klt_version` `0.10.9`; `grep -rho '"klt_version": "[^"]*"'
  layout/ | sort | uniq -c` is the check.
- The signoff verdict has to be re-graded on a clean, committed tree: the
  grader marks a citation `input_verified` only for an artifact it can
  re-hash from committed bytes, so a grade taken while the new item-8 report
  is still untracked differs from CI's by exactly that flag.
- `layout/evidence-freshness-waivers.json` and
  `layout/report-regression-waivers.json` are both empty for the first time
  since #907: the core/startup PEX pairs are minted against the current GDS,
  and no LVS report regresses.
- LVS verdicts on the curated deck: `bandgap_amp` and `bandgap_startup`
  `match`/0; `bandgap_top` `mismatch` on the bipolar-recognition cause
  only; `bandgap_core` `mismatch` on that cause plus R2's pairing gap
  (klayout-tools#11339). When that gap closes upstream, `bandgap_core`
  should drop to the same 4 errors as `bandgap_top` at the next bump.
- DRC `clean` on every cell is now a statement made by a deck that carries
  the Offgrid and containment families; record 0016's "clean within the
  deck's scope" caveat no longer applies to #572's and #573's classes.
  `deck_scope` in the signoff verdict remains the authoritative statement of
  what the citation covers.
- The three re-minted PEX netlists are the bytes every future PEX bench
  consumes. No PEX record has run on them; #988 tracks that, and the item-8
  report discloses it.
- `check_evidence_formats.py` reads the `{path, scope}` object form
  `netlist_path` takes at 0.10.9 (it already read that form for `reference`).
- The operator hold on PR #383 names a pinned release containing
  klayout-tools#4445. This pin is one. Whether that releases the hold is
  the operator's decision, not this record's.

[klayout-tools#9428]: https://github.com/2AMLogic/klayout-tools/issues/9428
[klayout-tools#11339]: https://github.com/2AMLogic/klayout-tools/issues/11339
