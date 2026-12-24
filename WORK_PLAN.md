# Work Plan

Current repository work state, generated from GitHub labels by the Guide role.

<!-- guide:plan-body:start -->
_Generated: 2026-12-24T12:30:58Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#303**: design: resize the core against mismatch and re-aim the trim; ±4.5 % is declined (operator ruling 2026-10-08, T1 items 5 and 6)

## Important

`loom:important`; taken before unlabelled work.

- **#381**: layout: regenerate bandgap_top with runset-recognizable devices, resolve the rppd property mismatch, and re-cite T1 items 4 and 11 *(held)*
- **#436**: Re-layout and re-extract bandgap_top after NMOS mirror resize (PR #435); PEX generator self-test fails
- **#638**: design: apply the p12-w2 amp input-pair resize (XMP1/XMP2 40u/1u) to design/, re-verify TC/startup/stability/Iq, and re-run post-layout PSRR *(held)*
- **#879**: Route PR #877 amplifier verification to a batch submit worker *(held)*
- **#947**: layout: move the DR-0016 evidence pin to a klayout-tools release carrying the bend model (klayout-tools#9428) and re-mint the folded-resistor reports *(held)*
- **#957**: sim: re-run the five T1 item 5 and 6 benches on the resized amplifier for PR #948 *(held)*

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
- **#436**: Re-layout and re-extract bandgap_top after NMOS mirror resize (PR #435); PEX generator self-test fails
- **#875**: design(sg13cmos5l): raise bandgap_amp DC gain for >60 dB PSRR @ DC (candidate a′ hits 63.88 dB / 45/45 pass, needs compensation and PR #435 reconciliation)
- **#932**: CI flake in hygiene when downloading the pinned loom-daemon for the Guide suites

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#933**: ci: retry the pinned loom-daemon download in the hygiene job — closes #932

## Proposed

Issues carrying `loom:curated`.

- **#303**: design: resize the core against mismatch and re-aim the trim; ±4.5 % is declined (operator ruling 2026-10-08, T1 items 5 and 6) *(curated)*
- **#322**: Re-stamp SG13CMOS5L PDK pin from klayout-tools (IHP-Open-PDK dev f7bca326) *(curated)* *(held)*
- **#335**: sim: provision SG13CMOS5L pin on the permitted batch backend (Part of #322) *(curated)* *(held)*
- **#379**: Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact) *(curated)* *(held)*
- **#380**: layout: make draw_hv_mos / draw_npn13g2 recognizable by the IHP PDK LVS runset (single-device runset-LVS fixtures) *(curated)*
- **#387**: Re-audit characterization report after PR #383 changed the layout PEX netlists *(curated)* *(held)*
- **#436**: Re-layout and re-extract bandgap_top after NMOS mirror resize (PR #435); PEX generator self-test fails *(curated)*
- **#440**: Confirm seed-parity of closed-loop-vref-mc fleet draws against a local ngspice run *(curated)* *(held)*
- **#698**: Re-run sim/sg13cmos5l-closed-loop-startup-pex against the parasitic-bearing sg13cmos5l-bandgap_top.pex.spice (post-#480) *(curated)* *(held)*
- **#875**: design(sg13cmos5l): raise bandgap_amp DC gain for >60 dB PSRR @ DC (candidate a′ hits 63.88 dB / 45/45 pass, needs compensation and PR #435 reconciliation) *(curated)*
- **#932**: CI flake in hygiene when downloading the pinned loom-daemon for the Guide suites *(curated)*
- **#947**: layout: move the DR-0016 evidence pin to a klayout-tools release carrying the bend model (klayout-tools#9428) and re-mint the folded-resistor reports *(curated)* *(held)*
- **#957**: sim: re-run the five T1 item 5 and 6 benches on the resized amplifier for PR #948 *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#955**: Retire the tracker-state comment helper for closed tracker #4 *(hermit)* *(held)*
- **#959**: Retire the klt 0.5.0 batch mode from the sim harness probe (run_probe.sh --batch) *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 6 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 5 |
| Held, no other bucket | 9 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 13 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
