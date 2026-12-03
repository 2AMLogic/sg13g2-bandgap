# Work Plan

Current repository work state, generated from GitHub labels by the Guide role.

<!-- guide:plan-body:start -->
_Generated: 2026-12-03T01:34:11Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#786**: chore(loom): resync installed Loom to v0.20.70 *(held: champion merge-risk hold)*
- **#805**: ci: run pinned Guide shell suites in hygiene and test Step 5 receipt refusal *(held: champion critical-file hold)*
- **#826**: ci: run sticky-label repair on dispatch and qualifying pushes *(held: champion critical-file hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#303**: design: resize the core against mismatch and re-aim the trim; ±4.5 % is declined (operator ruling 2026-10-08, T1 items 5 and 6)

## Important

`loom:important`; taken before unlabelled work.

- **#414**: sim: add klt sim wrappers for closed-loop-iq and closed-loop-startup (Part of #412) *(held)*
- **#436**: Re-layout and re-extract bandgap_top after NMOS mirror resize (PR #435); PEX generator self-test fails *(held)*
- **#653**: Re-run closed-loop-iq for a re-derivable item-5 citation and update the record spec's magnitude Claim (post-#648) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#303**: design: resize the core against mismatch and re-aim the trim; ±4.5 % is declined (operator ruling 2026-10-08, T1 items 5 and 6)
- **#380**: layout: make draw_hv_mos / draw_npn13g2 recognizable by the IHP PDK LVS runset (single-device runset-LVS fixtures)
- **#738**: Retire scheduled sticky-label checks for closed tracker #4
- **#797**: Run the three pinned Guide shell suites in hygiene CI and test Step 5 receipt rejection
- **#835**: Condense the caller documentation in pvt_preflight.sh, msense_width.sh, and nodeset_seed.sh
- **#836**: Retire ls -t record selection in pex_vref_runner.sh onto a shared C-locale helper in klt_sim_preamble.sh
- **#837**: Condense the SG13G2 startup generator’s obsolete LVS and routing notes

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#839**: docs: condense sim/lib shell comments to per-helper contracts
- **#840**: fix: pick the TC companions' record by filename through the shared preamble lookup

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#786**: chore(loom): resync installed Loom to v0.20.70 *(held: champion merge-risk hold)*
- **#805**: ci: run pinned Guide shell suites in hygiene and test Step 5 receipt refusal — closes #797 *(held: champion critical-file hold)*
- **#826**: ci: run sticky-label repair on dispatch and qualifying pushes — closes #738 *(held: champion critical-file hold)*

## Proposed

Issues carrying `loom:curated`.

- **#303**: design: resize the core against mismatch and re-aim the trim; ±4.5 % is declined (operator ruling 2026-10-08, T1 items 5 and 6) *(curated)*
- **#322**: Re-stamp SG13CMOS5L PDK pin from klayout-tools (IHP-Open-PDK dev f7bca326) *(curated)* *(held)*
- **#335**: sim: provision SG13CMOS5L pin on the permitted batch backend (Part of #322) *(curated)* *(held)*
- **#379**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact) *(curated)* *(held)*
- **#380**: layout: make draw_hv_mos / draw_npn13g2 recognizable by the IHP PDK LVS runset (single-device runset-LVS fixtures) *(curated)*
- **#387**: Re-audit characterization report after PR #383 changed the layout PEX netlists *(curated)* *(held)*
- **#414**: sim: add klt sim wrappers for closed-loop-iq and closed-loop-startup (Part of #412) *(curated)* *(held)*
- **#436**: Re-layout and re-extract bandgap_top after NMOS mirror resize (PR #435); PEX generator self-test fails *(curated)* *(held)*
- **#440**: Confirm seed-parity of closed-loop-vref-mc fleet draws against a local ngspice run *(curated)* *(held)*
- **#653**: Re-run closed-loop-iq for a re-derivable item-5 citation and update the record spec's magnitude Claim (post-#648) *(curated)* *(held)*
- **#698**: Re-run sim/sg13cmos5l-closed-loop-startup-pex against the parasitic-bearing sg13cmos5l-bandgap_top.pex.spice (post-#480) *(curated)* *(held)*
- **#738**: Retire scheduled sticky-label checks for closed tracker #4 *(curated)*
- **#792**: Guide's WORK_PLAN receipt line drifts off the #15220 anchored shape, defeating the docs-only fast path *(curated)* *(held)*
- **#797**: Run the three pinned Guide shell suites in hygiene CI and test Step 5 receipt rejection *(curated)*

## Proposed (Architect / Hermit)

- **#738**: Retire scheduled sticky-label checks for closed tracker #4 *(hermit)*
- **#829**: Share the temporary-directory fixture across five sim harness test suites *(hermit)* *(held)*
- **#841**: Condense stale pre-fold floorplan and LVS notes in the SG13CMOS5L startup generator *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 3 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 7 |
| Held, no other bucket | 10 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 3 |
| Curated | 14 |
| Architect / Hermit proposals | 3 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
