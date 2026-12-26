# Work Plan

Current repository work state, generated from GitHub labels by the Guide role.

<!-- guide:plan-body:start -->
_Generated: 2026-12-26T06:42:02Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#303**: design: resize the core against mismatch and re-aim the trim; ±4.5 % is declined (operator ruling 2026-10-08, T1 items 5 and 6)

## Important

`loom:important`; taken before unlabelled work.

- **#381**: layout: regenerate bandgap_top with runset-recognizable devices, resolve the rppd property mismatch, and re-cite T1 items 4 and 11 *(held)*
- **#638**: design: restore PSRR @ DC > 60 dB on the resized-mirror bandgap_amp (p12-w2 alone reads 54.2 dB), re-verify and re-run post-layout *(held)*
- **#879**: Route PR #877 amplifier verification to a batch submit worker *(held)*
- **#946**: sim: re-run the eight amp-bound records made stale by the NMOS mirror resize (#303) and the fresh bandgap_top PEX (#436) *(held)*
- **#947**: layout: move the DR-0016 evidence pin to a klayout-tools release carrying the bend model (klayout-tools#9428) and re-mint the folded-resistor reports
- **#971**: sim: grid and select the bandgap_amp PSRR fix on the 40u/4u baseline (blocks #638)
- **#973**: sim: re-run closed-loop-vref-boxtc-trim on the resized-mirror bandgap_amp through klt sim

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#973**: sim: re-run closed-loop-vref-boxtc-trim on the resized-mirror bandgap_amp through klt sim
- **#976**: Remove the retired run_probe.sh --batch claim left in sim/README.md
- **#980**: Generate fallback netlists only when batch report fixup uses them
- **#981**: Remove the shell argument round trip from SG13G2 shard merging

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#303**: design: resize the core against mismatch and re-aim the trim; ±4.5 % is declined (operator ruling 2026-10-08, T1 items 5 and 6)
- **#380**: layout: make draw_hv_mos / draw_npn13g2 recognizable by the IHP PDK LVS runset (single-device runset-LVS fixtures)
- **#875**: design(sg13cmos5l): raise bandgap_amp DC gain for >60 dB PSRR @ DC (candidate a′ hits 63.88 dB / 45/45 pass, needs compensation and PR #435 reconciliation)
- **#932**: CI flake in hygiene when downloading the pinned loom-daemon for the Guide suites
- **#967**: closed-loop-vref-mc: same seed gives different mismatch draws on macOS arm64 and on the fleet
- **#970**: sim: loop-gain solve at wcs/125 °C/2.97 V is rejected on the 40u/4u-mirror bandgap_amp; qualify stability (blocks #638)
- **#972**: sim: re-run closed-loop-offset on the resized-mirror bandgap_amp through klt sim
- **#975**: sim: re-run trim-knob-jacobian on the resized-mirror bandgap_amp through klt sim

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#979**: sim: record the per-device mismatch read-out for closed-loop-vref-mc seed parity (issue #967)

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#982**: chore(loom): resync installed Loom to v0.20.186

## Proposed

Issues carrying `loom:curated`.

- **#303**: design: resize the core against mismatch and re-aim the trim; ±4.5 % is declined (operator ruling 2026-10-08, T1 items 5 and 6) *(curated)*
- **#322**: Re-stamp SG13CMOS5L PDK pin from klayout-tools (IHP-Open-PDK dev f7bca326) *(curated)* *(held)*
- **#335**: sim: provision SG13CMOS5L pin on the permitted batch backend (Part of #322) *(curated)* *(held)*
- **#379**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact) *(curated)* *(held)*
- **#380**: layout: make draw_hv_mos / draw_npn13g2 recognizable by the IHP PDK LVS runset (single-device runset-LVS fixtures) *(curated)*
- **#387**: Re-audit characterization report after PR #383 changed the layout PEX netlists *(curated)* *(held)*
- **#638**: design: restore PSRR @ DC > 60 dB on the resized-mirror bandgap_amp (p12-w2 alone reads 54.2 dB), re-verify and re-run post-layout *(curated)* *(held)*
- **#698**: Re-run sim/sg13cmos5l-closed-loop-startup-pex against the parasitic-bearing sg13cmos5l-bandgap_top.pex.spice (post-#480) *(curated)* *(held)*
- **#875**: design(sg13cmos5l): raise bandgap_amp DC gain for >60 dB PSRR @ DC (candidate a′ hits 63.88 dB / 45/45 pass, needs compensation and PR #435 reconciliation) *(curated)*
- **#932**: CI flake in hygiene when downloading the pinned loom-daemon for the Guide suites *(curated)*
- **#947**: layout: move the DR-0016 evidence pin to a klayout-tools release carrying the bend model (klayout-tools#9428) and re-mint the folded-resistor reports *(curated)*
- **#967**: closed-loop-vref-mc: same seed gives different mismatch draws on macOS arm64 and on the fleet *(curated)*
- **#970**: sim: loop-gain solve at wcs/125 °C/2.97 V is rejected on the 40u/4u-mirror bandgap_amp; qualify stability (blocks #638) *(curated)*
- **#971**: sim: grid and select the bandgap_amp PSRR fix on the 40u/4u baseline (blocks #638) *(curated)*
- **#972**: sim: re-run closed-loop-offset on the resized-mirror bandgap_amp through klt sim *(curated)*
- **#973**: sim: re-run closed-loop-vref-boxtc-trim on the resized-mirror bandgap_amp through klt sim *(curated)*
- **#975**: sim: re-run trim-knob-jacobian on the resized-mirror bandgap_amp through klt sim *(curated)*

## Proposed (Architect / Hermit)

- **#976**: Remove the retired run_probe.sh --batch claim left in sim/README.md *(hermit)*
- **#980**: Generate fallback netlists only when batch report fixup uses them *(hermit)*
- **#981**: Remove the shell argument round trip from SG13G2 shard merging *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 7 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 4 |
| Issues with open PRs | 0 |
| In Progress (`loom:building`) | 8 |
| Held, no other bucket | 9 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 1 |
| Curated | 17 |
| Architect / Hermit proposals | 3 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
