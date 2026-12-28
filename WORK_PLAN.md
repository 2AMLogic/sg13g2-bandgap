# Work Plan

Current repository work state, generated from GitHub labels by the Guide role.

<!-- guide:plan-body:start -->
_Generated: 2026-12-28T02:52:40Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#933**: ci: retry the pinned loom-daemon download in the hygiene job *(held)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#278**: Re-run the five PEX experiments through the klt sim harness (the remaining half of #275) *(held)*
- **#381**: layout: regenerate bandgap_top with runset-recognizable devices, resolve the rppd property mismatch, and re-cite T1 items 4 and 11 *(held)*
- **#387**: Re-audit characterization report after PR #383 changed the layout PEX netlists *(held)*
- **#412**: T1 item 9 (testbenches shipped): finish the cold-start audit #310 left open — klt sim wrappers for Iq/Startup/Trim/PSRR, then attest item 9 *(held)*
- **#413**: T1 item 7 (post-layout verification): produce and cite a klt pex schematic-vs-extracted delta report for bandgap_top *(held)*
- **#638**: design: restore PSRR @ DC > 60 dB on the resized-mirror bandgap_amp (p12-w2 alone reads 54.2 dB), re-verify and re-run post-layout *(held)*
- **#946**: sim: re-run the eight amp-bound records made stale by the NMOS mirror resize (#303) and the fresh bandgap_top PEX (#436) *(held)*
- **#973**: sim: re-run closed-loop-vref-boxtc-trim on the resized-mirror bandgap_amp through klt sim *(held)*
- **#974**: sim: re-run loop-gain-phase-margin on the resized-mirror bandgap_amp through klt sim *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#380**: layout: make draw_hv_mos / draw_npn13g2 recognizable by the IHP PDK LVS runset (single-device runset-LVS fixtures)
- **#875**: design(sg13cmos5l): raise bandgap_amp DC gain for >60 dB PSRR @ DC (candidate a′ hits 63.88 dB / 45/45 pass, needs compensation and PR #435 reconciliation)
- **#932**: CI flake in hygiene when downloading the pinned loom-daemon for the Guide suites

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#986**: sim(loop-gain-phase-margin): wcs/125C/2.97V rejection is a real notch (PM 11.2°, stable), not a corrupted solve; add solve-invariance test + DR-0018 (proposed) (#970)

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#877**: feat(sg13cmos5l): compensate the mirror-loaded bandgap amplifier
- **#933**: ci: retry the pinned loom-daemon download in the hygiene job *(held)*

## Proposed

Issues carrying `loom:curated`.

- **#322**: Re-stamp SG13CMOS5L PDK pin from klayout-tools (IHP-Open-PDK dev f7bca326) *(curated)* *(held)*
- **#335**: sim: provision SG13CMOS5L pin on the permitted batch backend (Part of #322) *(curated)* *(held)*
- **#379**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact) *(curated)* *(held)*
- **#380**: layout: make draw_hv_mos / draw_npn13g2 recognizable by the IHP PDK LVS runset (single-device runset-LVS fixtures) *(curated)*
- **#387**: Re-audit characterization report after PR #383 changed the layout PEX netlists *(curated)* *(held)*
- **#638**: design: restore PSRR @ DC > 60 dB on the resized-mirror bandgap_amp (p12-w2 alone reads 54.2 dB), re-verify and re-run post-layout *(curated)* *(held)*
- **#698**: Re-run sim/sg13cmos5l-closed-loop-startup-pex against the parasitic-bearing sg13cmos5l-bandgap_top.pex.spice (post-#480) *(curated)* *(held)*
- **#875**: design(sg13cmos5l): raise bandgap_amp DC gain for >60 dB PSRR @ DC (candidate a′ hits 63.88 dB / 45/45 pass, needs compensation and PR #435 reconciliation) *(curated)*
- **#932**: CI flake in hygiene when downloading the pinned loom-daemon for the Guide suites *(curated)*
- **#970**: sim: loop-gain solve at wcs/125 °C/2.97 V is rejected on the 40u/4u-mirror bandgap_amp; qualify stability (blocks #638) *(curated)* *(held)*
- **#973**: sim: re-run closed-loop-vref-boxtc-trim on the resized-mirror bandgap_amp through klt sim *(curated)* *(held)*
- **#988**: Track SG13G2 PEX evidence refresh after the 0.10.9 pin bump (#947) *(curated)* *(held)*
- **#1002**: layout(sg13cmos5l): redraw bandgap_amp and bandgap_top for the compensated amplifier *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#993**: Return the simulation record path directly from the shell selector *(hermit)* *(held)*
- **#995**: Use the SG13G2 corner map to validate PEX merges *(hermit)* *(held)*
- **#1003**: Render the schematic DUT width once in the simulation harness *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 0 |
| Important | 9 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| Issues with open PRs | 0 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 4 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 2 |
| Curated | 13 |
| Architect / Hermit proposals | 3 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
