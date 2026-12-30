# Work Log

Chronological record of completed work in this repository, maintained by the Guide role.

Entries are grouped by date, newest first. Each entry references a merged PR or closed issue.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)

## Entries

### 2026-12-30

- **Issue #1003** (closed): Render the schematic DUT width once in the simulation harness
- **PR #1032**: refactor(sim): render the schematic DUT width once in the simulation harness
- **Issue #993** (closed): Return the simulation record path directly from the shell selector
- **PR #1030**: refactor(sim): return the newest record path from the shell selector on stdout
- **Issue #995** (closed): Use the SG13G2 corner map to validate PEX merges
- **PR #1031**: refactor(sim): validate PEX merges against the SG13G2 corner map
- **Issue #1017** (closed): Share the trim and untrimmed Monte Carlo deck renderer
- **PR #1029**: refactor(sim): share the trim and untrimmed Monte Carlo deck renderer
- **Issue #1023** (closed): Group PSRR perturbation rows once and remove the unused pert_at lookup
- **PR #1028**: refactor(psrr-screen): group perturbation rows once and remove pert_at
- **Issue #1025** (closed): sim(sg13cmos5l): re-run the amplifier-compensation PVT grids on the 5 nm-grid resistor cards
- **PR #1026**: sim(sg13cmos5l): re-run the amplifier-compensation PVT grids on the 5 nm-grid resistor cards

### 2026-12-29

- **PR #1024**: sim(sg13cmos5l): add recovered MC jobs to the Vref mismatch comparison (16/18 rows)
- **Issue #1020** (closed): design(sg13cmos5l): restate R1/R2/RPU serpentine cards on the 5 nm grid
- **PR #1022**: design(sg13cmos5l): restate R1/R2/RPU serpentine cards on the 5 nm grid
- **PR #1021**: chore(loom): resync installed Loom to v0.20.203
- **Issue #1002** (closed): layout(sg13cmos5l): redraw bandgap_amp and bandgap_top for the compensated amplifier
- **PR #1016**: layout(sg13cmos5l): redraw bandgap_amp and bandgap_top for the compensated amplifier
- **PR #1018**: sim(sg13cmos5l): extend the same-seed Vref mismatch comparison (15/18 rows)
- **PR #877**: feat(sg13cmos5l): compensate the mirror-loaded bandgap amplifier
- **PR #1015**: chore(loom): resync installed Loom to v0.20.200
- **Issue #1013** (closed): Triage the native CMOS5L DRC findings on the well taps, poly resistors and Q2 array
- **PR #1014**: fix(layout): clear the 750 native CMOS5L DRC markers (#1013)
- **PR #1012**: chore(loom): resync installed Loom to v0.20.199

### 2026-12-28

- **PR #1011**: chore(loom): resync installed Loom to v0.20.196
- **Issue #1007** (closed): Consolidate offset and trim-coverage nodeset substitution in seed_deck.py
- **PR #1010**: refactor(sim/harness): consolidate offset and trim-coverage nodeset substitution in seed_deck.py
- **Issue #932** (closed): CI flake in hygiene when downloading the pinned loom-daemon for the Guide suites
- **PR #933**: ci: retry the pinned loom-daemon download in the hygiene job
- **Issue #1006** (closed): Write the trim-knob Jacobian fleet sanity request once
- **PR #1008**: refactor(sim/trim-knob-jacobian): render the fleet sanity request once (#1006)
- **Issue #268** (closed): sim: correct the box-TC trim bench's claim that the ±1-code gate bounds real trimmed dies
- **PR #1005**: docs(sim/closed-loop-vref-boxtc-trim): the ±1-code gate is a local sensitivity check, not a population bound

### 2026-12-26

- **Issue #303** (closed): design: resize the core against mismatch and re-aim the trim; ±4.5 % is declined (operator ruling 2026-10-08, T1 items 5 and 6)
- **PR #435**: spec: propose resized core and re-aimed one-point trim; trimmed 3σ measured 0.89–0.94 %
- **PR #998**: chore(loom): resync installed Loom to v0.20.187
- **Issue #994** (closed): Share the fleet shard binding check across offset and box-TC trim
- **PR #997**: refactor(sim/harness): share the fleet shard binding check across offset and box-TC trim (#994)
- **Issue #971** (closed): sim: grid and select the bandgap_amp PSRR fix on the 40u/4u baseline (blocks #638)
- **PR #996**: sim(closed-loop-psrr): collect the seeded mismatch screen; neither finalist keeps every draw above 60 dB at its worst corner (#971)
- **PR #992**: sim(closed-loop-psrr): complete the PSRR grids and stepped-size screen; collect a stage from several fleet jobs (#971)
- **Issue #975** (closed): sim: re-run trim-knob-jacobian on the resized-mirror bandgap_amp through klt sim
- **PR #985**: sim(trim-knob-jacobian): re-run the knob Jacobian on the resized amplifier through klt sim (#975)
- **Issue #980** (closed): Generate fallback netlists only when batch report fixup uses them
- **PR #991**: refactor(sim/harness): generate the unbound fallback body only when batch report fixup uses it (#980)
- **Issue #947** (closed): layout: move the DR-0016 evidence pin to a klayout-tools release carrying the bend model (klayout-tools#9428) and re-mint the folded-resistor reports
- **PR #989**: layout: move the evidence pin to klayout-tools 0.10.9 (record 0018), re-mint every report, design-tolerance compare on the folded resistors
- **Issue #967** (closed): closed-loop-vref-mc: same seed gives different mismatch draws on macOS arm64 and on the fleet
- **PR #979**: sim: record the per-device mismatch read-out for closed-loop-vref-mc seed parity (issue #967)
- **Issue #972** (closed): sim: re-run closed-loop-offset on the resized-mirror bandgap_amp through klt sim
- **PR #983**: sim: re-run closed-loop-offset on the resized amplifier through klt sim (issue #972)
- **Issue #976** (closed): Remove the retired run_probe.sh --batch claim left in sim/README.md
- **PR #990**: docs(sim): drop the retired run_probe.sh --batch claim from sim/README.md (issue #976)
- **PR #982**: chore(loom): resync installed Loom to v0.20.186
- **Issue #981** (closed): Remove the shell argument round trip from SG13G2 shard merging
- **PR #987**: refactor(sim/harness): merge PEX shards through a Python entry point (#981)
- **PR #978**: sim(closed-loop-psrr): amplifier sizing screen on the 40u/4u baseline -- stage 1, 45-point grids, sensitivity lists queued (#971)
- **PR #977**: sim: convert closed-loop-vref-boxtc-trim to the klt sim harness on the resized amplifier (issue #973, part 1: harness)

### 2026-12-25

- **PR #962**: sim: re-run the five T1 item 5/6 benches on the resized amplifier (issue #957)
- **Issue #957** (closed): sim: re-run the five T1 item 5 and 6 benches on the resized amplifier for PR #948
- **PR #968**: docs(sim): record cross-platform seed mismatch in closed-loop-vref-mc
- **PR #966**: sim: retire the single-record vsubs tie sensitivity script and its awk summariser
- **PR #969**: chore(loom): resync installed Loom to v0.20.184
- **PR #965**: chore: retire the tracker-state comment helper for closed tracker #4
- **PR #948**: layout: fresh bandgap_top PEX for the resized mirror, folded resistors keyed by terminal net
- **PR #964**: Retire run_probe.sh --batch and its klt 0.5.0 bridge
- **Issue #440** (closed): Confirm seed-parity of closed-loop-vref-mc fleet draws against a local ngspice run
- **Issue #961** (closed): Retire the single-record vsubs tie sensitivity script and its only-consumer awk summariser
- **Issue #955** (closed): Retire the tracker-state comment helper for closed tracker #4
- **Issue #436** (closed): Re-layout and re-extract bandgap_top after NMOS mirror resize (PR #435); PEX generator self-test fails
- **Issue #959** (closed): Retire the klt 0.5.0 batch mode from the sim harness probe (run_probe.sh --batch)

### 2026-12-24

- **PR #958**: chore(loom): resync installed Loom to v0.20.176

### 2026-12-23

- **PR #945**: Bump Repo Skills 0.29.20 -> 0.29.29

### 2026-12-22

- **PR #953**: fix: drop hard-coded point and job counts from PEX dispatch messages
- **Issue #951** (closed): Simplify PEX dispatch messages by dropping hard-coded point and job counts
- **PR #950**: fix: render PEX local sanity bodies through the shared deck renderer
- **PR #949**: chore(loom): resync installed Loom to v0.20.165
- **PR #943**: chore(loom): resync installed Loom to v0.20.164
- **Issue #944** (closed): Use the shared template renderer for PEX local sanity bodies

### 2026-12-21

- **PR #940**: docs: refresh the roadmap to 2026-12-21
- **PR #939**: fix(layout): name CMOS5L top ports on Metal1.text for the PDK runset
- **Issue #937** (closed): SG13CMOS5L bandgap_top: name the top ports on Metal1.text (8/25) beside Metal1.pin (8/2) so the PDK LVS runset's strict-port compare can match

### 2026-12-20

- **Issue #653** (closed): Re-run closed-loop-iq for a re-derivable item-5 citation and update the record spec's magnitude Claim (post-#648)

### 2026-12-19

- **PR #935**: chore(sim): remove five retired hand-transcribed PEX templates
- **Issue #727** (closed): Remove the five retired hand-transcribed legacy PEX templates (1,427 LOC)

### 2026-12-16

- **PR #930**: Bump Repo Skills 0.27.3 -> 0.29.20
- **PR #928**: chore(loom): resync installed Loom to v0.20.144
- **PR #927**: chore(loom): resync installed Loom to v0.20.136

### 2026-12-14

- **PR #926**: fix: drive PEX dispatch, fixup, and merge from generated shard plan
- **Issue #924** (closed): Use the generated PEX shard plan in dispatch, fixup, and merge
- **PR #923**: docs(guide): update comment-posting reference path in pinned skill
- **Issue #922** (closed): Update the pinned Guide link to the relocated comment-posting reference

### 2026-12-13

- **PR #921**: chore(loom): resync installed Loom to v0.20.125

### 2026-12-10

- **PR #919**: fix(sim): re-stamp CMOS5L open-loop sanity anchors on the target pin
- **PR #915**: feat(sg13cmos5l): restate R1/R2/RPU as (l, b, ps) serpentines for LVS pairing
- **Issue #902** (closed): chore(sim): update as-built PSRR body header that still cites retired tb_*.spice.tmpl templates
- **Issue #917** (closed): sim: sg13cmos5l-core-open-loop-bias --sanity anchors are out of tolerance on main
- **Issue #914** (closed): SG13CMOS5L: restate R1/R2/RPU cards as (l, b, ps) serpentines so LVS can pair them (from sg13cmos5l-bandgap#291)

### 2026-12-08

- **PR #910**: chore(loom): resync installed Loom to v0.20.112
- **PR #912**: fix(ci): unconsulted report-regression waivers are notes, not failures
- **PR #909**: fix(layout): draw the folded poly resistors in the PDK's serpentine convention
- **Issue #911** (closed): main is red: the three standing #907 LVS regression waivers fail check_report_regression on every diff that does not re-mint their reports
- **Issue #907** (closed): layout: the shared serpentine fold double-counts every bend under the PDK's serpentine model — redraw in the PCell's convention (finding from sg13cmos5l-bandgap#286)

### 2026-12-07

- **PR #906**: docs(guide): drop retired probe-protocol pointer from pinned files
- **PR #904**: chore(loom): resync installed Loom to v0.20.108
- **PR #903**: docs(psrr): reword stale tb_* citations; regenerate 17 probe decks
- **PR #898**: chore(sim): remove six retired schematic tb_*.spice.tmpl templates
- **PR #900**: chore(loom): resync installed Loom to v0.20.103
- **PR #901**: fix: share the PEX shard supply suffix across dispatch, fixup and merge
- **Issue #905** (closed): Pinned Guide surfaces keep the retired probe-protocol.md pointer: check-links goes red after the v0.20.108 resync
- **Issue #896** (closed): Remove the six retired SG13G2 schematic tb_*.spice.tmpl legacy templates (2,816 LOC): the kept "point-definition reference" has already drifted on two benches
- **Issue #899** (closed): Share PEX batch shard naming across dispatch, report fixup, and merge
- **Issue #829** (closed): Share the temporary-directory fixture across five sim harness test suites
- **PR #895**: chore(loom): resync installed Loom to v0.20.101

### 2026-12-06

- **PR #894**: test: share one TempDirCase across the sim harness suites
- **Issue #414** (closed): sim: add klt sim wrappers for closed-loop-iq and closed-loop-startup (Part of #412)
- **PR #890**: chore(loom): resync installed Loom to v0.20.95

### 2026-12-05

- **PR #888**: chore(loom): resync installed Loom to v0.20.92

### 2026-12-04

- **PR #886**: docs: pin second-knob note repro command to its evidence revision
- **PR #884**: fix: pass the vref Monte Carlo probe its pre-trim record by name
- **PR #883**: fix: select Monte Carlo batch requests from the stage manifest
- **Issue #885** (closed): Pin the trim design note’s reproduction command to its evidence revision
- **Issue #882** (closed): Use the fixed pre-trim reference only in the Vref Monte Carlo sanity probe
- **Issue #881** (closed): Use the Monte Carlo stage manifest to select batch requests on resume
- **Issue #792** (closed): Guide's WORK_PLAN receipt line drifts off the #15220 anchored shape, defeating the docs-only fast path
- **Issue #879** (closed): Route PR #877 amplifier verification to a batch submit worker
- **PR #876**: fix: publish MC draw companions exclusively in klt_sim_evidence
- **Issue #874** (closed): Publish Monte Carlo draw CSVs through the existing append-only record writer
- **PR #872**: chore(loom): resync installed Loom to v0.20.87
- **PR #869**: chore(loom): resync installed Loom to v0.20.86

### 2026-12-03

- **PR #868**: chore(loom): resync installed Loom to v0.20.84
- **PR #865**: chore(loom): resync installed Loom to v0.20.82
- **PR #863**: docs(layout): condense obsolete riser crossing notes in bandgap_top
- **Issue #862** (closed): Condense the obsolete riser crossing notes in the SG13G2 top generator
- **PR #858**: chore(loom): resync installed Loom to v0.20.78
- **PR #861**: fix: reuse staged-include matcher in trim-axis snapshot_text
- **Issue #860** (closed): Reuse the staged-include matcher so trim-axis snapshots preserve auxiliary netlists
- **PR #856**: fix: pick newest record in project_trim_strategies, drop dead bindings
- **Issue #853** (closed): Simplify project_trim_strategies.py: drop dead bindings, fix oldest-record pick, and hoist inner-loop parse
- **PR #855**: refactor: skip the core parse for top-cell PEX and share netlist assembly
- **Issue #852** (closed): Simplify gen_pex_netlist_body.generate(): drop dead bindings, unused top-cell parse, and duplicated header tail
- **PR #854**: fix: grade trim-axis reports against the prepared startup seed
- **Issue #849** (closed): Reuse the prepared startup seed when grading trim-axis runs
- **Issue #738** (closed): Retire scheduled sticky-label checks for closed tracker #4
- **PR #826**: ci: run sticky-label repair on dispatch and qualifying pushes
- **Issue #797** (closed): Run the three pinned Guide shell suites in hygiene CI and test Step 5 receipt rejection
- **PR #805**: ci: run pinned Guide shell suites in hygiene and test Step 5 receipt refusal
- **Issue #844** (closed): Share the staged netlist include rewrite so the batch probe accepts quoted paths
- **PR #847**: fix: share the staged-include rewrite so the batch probe accepts quoted paths
- **Issue #846** (closed): Derive LVS internal net scopes from the existing ownership map
- **PR #850**: refactor: derive LVS internal net scopes from the ownership map
- **Issue #836** (closed): Retire ls -t record selection in pex_vref_runner.sh onto a shared C-locale helper in klt_sim_preamble.sh
- **PR #840**: fix: pick the TC companions' record by filename through the shared preamble lookup
- **Issue #841** (closed): Condense stale pre-fold floorplan and LVS notes in the SG13CMOS5L startup generator
- **PR #845**: docs: condense stale pre-fold notes in CMOS5L startup generator
- **Issue #837** (closed): Condense the SG13G2 startup generator’s obsolete LVS and routing notes
- **PR #843**: docs(layout): condense SG13G2 startup generator's LVS/routing notes
- **Issue #835** (closed): Condense the caller documentation in pvt_preflight.sh, msense_width.sh, and nodeset_seed.sh
- **PR #839**: docs: condense sim/lib shell comments to per-helper contracts
- **Issue #834** (closed): Condense the caller documentation in pvt_verdict_common.sh
- **PR #838**: docs: condense pvt_verdict_common.sh comments to per-helper contracts
- **Issue #830** (closed): Render the remaining sim/harness request templates through seed_deck.fill_deck
- **PR #832**: fix: reject unfilled tokens in trim and PEX sanity requests

### 2026-12-02

- **Issue #708** (closed): Remove the unusable dpkg-deb recovery recipe from the Linux OSDI bootstrap
- **PR #833**: fix: explain how to install the missing OSDI extractor
- **PR #828**: test: detect Python verdict constant assignments with the AST
- **Issue #718** (closed): Simplify the Python verdict-constant guard with ast.Store
- **PR #825**: refactor: share the Monte Carlo klt-sim runner body and CLI plumbing
- **Issue #816** (closed): Consolidate remaining Monte Carlo klt-sim runner and harness plumbing
- **PR #824**: refactor(sim): render PEX batch bodies and requests through seed_deck.fill_deck
- **Issue #818** (closed): Use the shared template renderer for PEX batch decks and requests
- **PR #823**: docs: condense pvt_sed_common.sh comments to per-helper contracts
- **Issue #820** (closed): Condense the caller documentation in pvt_sed_common.sh
- **PR #817**: test: guard single-point runner's corner->section map against drift
- **Issue #814** (closed): Guard the single-point runner’s SG13G2 corner-to-section mapping against drift
- **PR #815**: refactor(sim): write trim-coverage's batch sanity point with the grid's batch writer
- **Issue #813** (closed): Retire inline batch-sanity heredoc from sim/trim-coverage/run_klt_sim.sh into trim_coverage_klt.py
- **Issue #810** (closed): TC companion seam test: bench-delegation assertIn is satisfied by the hook's comment, not only its call
- **PR #812**: test: assert TC bench delegation as a command line, not a comment
- **Issue #807** (closed): Share TC companion CLI/CSV plumbing and deduplicate method-symmetric companion tests
- **PR #811**: refactor: share the TC companion CSV/CLI plumbing and dedupe method-symmetric tests
- **PR #809**: Bump Repo Skills 0.26.1 -> 0.27.3
- **Issue #802** (closed): Share the final trim-net alias pass in the LVS reference generator
- **PR #806**: refactor: share the net-merge alias pass in LVS reference generation
- **Issue #796** (closed): guide-work-plan.sh verify-body does not validate its HASH argument
- **PR #803**: fix: validate HASH format in guide-work-plan verify-body
- **Issue #799** (closed): Hoist inline re-derivation blocks from the active characterization spotcheck into spotcheck_common.py
- **PR #800**: refactor: hoist inline re-derivation blocks from active spotcheck into spotcheck_common
- **Issue #798** (closed): Split check_evidence_formats.py into sibling layout and sim-freshness modules
- **PR #801**: refactor: split evidence checker into waiver, layout and sim-freshness modules
- **Issue #788** (closed): Keep the tracker-state test offline when its mock GitHub CLI cannot execute
- **PR #794**: fix: verify the tracker test mock before calling the helper
- **Issue #790** (closed): Simplify the append-only fixture so both valid-base tests catch a missed edit
- **PR #795**: test: require append-only diagnostics for the edited evidence CSV
- **PR #793**: fix(guide): refuse docs PR bodies with an off-shape WORK_PLAN receipt

### 2026-12-01

- **PR #776**: chore(loom): resync installed Loom to v0.20.59

### 2026-11-30

- **PR #780**: docs: record pin-skew Guide test suites as expected red in resync-ignore
- **PR #768**: test: split shell runner and submission identity tests into their own suite
- **Issue #777** (closed): Record that test-guide-docs-pinned-paths.sh is an expected red while the .loom/resync-ignore Guide pins stand
- **Issue #766** (closed): Move the shell-runner and submission-identity tests out of test_harness_transformers.py
- **Issue #755** (closed): Refresh the dispatch checkout’s Loom resolver so large defaults no longer break issue filing
- **PR #773**: chore: restate the unmet upstream gate on the Guide resync pins
- **PR #770**: chore: resync installed Loom surfaces
- **Issue #771** (closed): Re-evaluate the .loom/resync-ignore Guide pins — #754 is closed and the installed daemon is 0.20.37

### 2026-11-29

- **PR #752**: test(sim): move the TC companion tests into their own module
- **Issue #774** (closed): Record the #14785 open-PR-inventory drift (and one remote spelling) in the .loom/resync-ignore Guide-pin block
- **Issue #751** (closed): Move the temperature-coefficient companion tests out of the harness transformer suite

### 2026-11-27

- **Issue #767** (closed): Remove stale pre-fold floorplan notes from the SG13CMOS5L core generator
- **PR #769**: docs(layout): describe the folded CMOS5L core routing
- **Issue #764** (closed): Consolidate the nine LVS reference output calls
- **PR #765**: refactor: share the LVS writer and derive paths from cell names
- **Issue #758** (closed): Guide defers a WORK_LOG update when a plan retry returns to the committed snapshot
- **PR #762**: fix(guide): restore base WORK_PLAN region on same-tick retry
- **Issue #754** (closed): Update the installed Guide to emit a verifiable WORK_PLAN receipt on docs PRs
- **Issue #759** (closed): Read the representative trim Monte Carlo log from its producing stage
- **PR #760**: fix: index fit-stage results for failed draw-0 trim MC logs
- **PR #756**: fix(guide): persist the WORK_PLAN receipt across docs PR steps
- **Issue #745** (closed): Simplify the LVS resistor self-test with unittest subtests
- **PR #749**: refactor: express the LVS resistor self-test as unittest subtests
- **Issue #746** (closed): Test both TC companion CLIs directly and remove the duplicated exit checks
- **PR #750**: test(sim): assert TC companion exit codes at the script entry point
- **Issue #733** (closed): sim/harness: a merged batch report keeps one shard's diagnostic_counts and metrics
- **PR #747**: fix(sim): rebuild batch diagnostic and metric counts from every corner
- **Issue #739** (closed): Retire remaining enrich_supply_bench_report, sim/lib/, and shell seed-CSV stragglers across sim/
- **PR #741**: refactor(sim): retire the enricher tail, bench shell blocks and seed-CSV lookup onto shared helpers
- **PR #734**: sim(closed-loop-iq): record the grid with the signed graded average and re-cite item 5
- **PR #743**: fix(sim): select the AC benches' startup seed record by name and read it by header
- **Issue #740** (closed): pex_ac_runner.sh SEEDS_OF reads the startup seed record positionally; 73c420a2's msense_w-column drop strands closed-loop-psrr/-psrr-pex/-zout-pex
- **PR #737**: fix(sim): make pre_osdi paths under the PDK root portable in snapshots
- **Issue #735** (closed): klt_sim_evidence.py: netlist snapshots still carry absolute pre_osdi paths under the PDK root
- **PR #736**: fix(sim): keep the klt-sim probe's evidence step off the fleet store
- **Issue #728** (closed): sim/harness: run_probe.sh fails its assertion 5 on main and stores scratch objects in the fleet evidence store
- **PR #732**: fix(sim): hash seeded deck generation in PEX shard identities
- **Issue #729** (closed): sim/harness: the shard identity does not hash seed_deck.py, which renders the seeded runners' decks (#661's class)

### 2026-11-26

- **PR #730**: refactor(sim): share the anchor gate, deck fill and enricher tail
- **Issue #725** (closed): Remove leftover inline anchor gate and duplicate preflight, placeholder, and enricher-output helpers in sim/harness/
- **PR #726**: refactor(sim): reuse the shared corner tally in batch shard reports
- **Issue #722** (closed): Reuse the shared corner tally when merging batch shards
- **PR #724**: fix(sim): derive Iq settle delta before the magnitude rewrite
- **Issue #720** (closed): Keep the Iq settle delta independent of which time sample carries limits
- **Issue #723** (closed): Assign the Iq evidence refresh to a batch-authorized worker
- **PR #648**: fix: skip the magnitude rewrite for limit-graded supply-bench measurements
- **Issue #646** (closed): Item-5 iq citation pairs a signed limit with an enricher-magnitude value, so its bound is not re-derivable from the envelope

### 2026-11-25

- **PR #715**: refactor: share LVS resistor formulas across IHP PDKs
- **Issue #714** (closed): Remove unreachable flat-sheet fallback and duplicate resistor formula helpers in layout/lvs_reference.py
- **PR #711**: docs(layout): add unpinned-KLayout-runtime row to the friction table
- **Issue #700** (closed): Record klayout-tools#7824 (pinned klt does not pin its KLayout runtime) in layout/README.md's friction table

### 2026-11-24

- **PR #710**: refactor(sim): dedupe remaining seed_deck, pex_vref_runner, AC/probe parser, and preamble stragglers
- **Issue #707** (closed): Dedupe remaining seed_deck, pex_vref_runner, AC/probe parser, and preamble stragglers across sim/
- **PR #705**: fix(sim): catch missing batch-set reports with the no-local-fallback diagnostic
- **Issue #704** (closed): check-batch-set refuses a missing --batch-set report with a traceback instead of its no-local-fallback diagnostic
- **PR #703**: refactor(sim): dedupe the Monte Carlo klt-sim plumbing and preamble guards
- **Issue #702** (closed): Dedupe remaining Monte Carlo klt-sim plumbing and shared runner preamble guards
- **PR #699**: layout: regenerate sg13cmos5l-bandgap_top PEX with real wire R/C under the 0.8.0 pin
- **Issue #480** (closed): Regenerate real parasitic extraction for sg13cmos5l-bandgap_top (pex.spice carries no R/C)
- **PR #692**: test: catch multi-char augmented ops and name-first tuple targets in Python one-home guard
- **Issue #690** (closed): One-home guard (Python): multi-char augmented ops and name-first tuple targets escape the matcher
- **PR #689**: test: make Python one-home guard recursive and form-aware
- **Issue #688** (closed): One-home drift guard: Python pass still column-one-only and non-recursive (shell pass is now neither)
- **PR #664**: sim: source shared verdict constants in boxtc-pretrim-aidsfree run_one_point
- **Issue #660** (closed): Shell bench run_one_point.sh keeps a 5th unguarded copy of the four closed-loop verdict constants
- **PR #686**: chore(layout): remove the superseded one-point PEX probe
- **PR #684**: refactor(sim): dedupe gen_probe_deck onto shared harness and collapse resize variants
- **Issue #682** (closed): Deduplicate gen_probe_deck.py onto shared sim/harness modules and collapse per-instance _sub resize tables
- **Issue #656** (closed): Remove superseded one-point PEX probe (layout/bandgap_core/probe): its #275 stopgap condition is met

### 2026-11-23

- **PR #685**: test(sim): fail loudly when a harness source escapes the shell-closure regex
- **PR #683**: docs(sim): describe the pre-open refusal in the preserved-companion tests
- **PR #679**: refactor(sim): refuse empty TC companion derivations before opening output
- **PR #678**: fix: resolve nested-quote source paths in runner_shell_closure
- **PR #674**: fix(sim): make the schematic-DUT render source and record spec explicit flags
- **PR #665**: sim: drop logic-free psrr/zout summary wrappers, invoke db_summary_common.awk directly
- **Issue #681** (closed): TC companion preservation tests still document the removed write-and-restore mechanism
- **Issue #680** (closed): runner_shell_closure: line-start anchor is an unchecked assumption about how runners source harness scripts
- **Issue #675** (closed): Remove write-and-restore handling from both TC companion commands
- **Issue #670** (closed): Shared schematic-DUT helpers read DUT_TEMPLATE/RECORD_SPEC from the environment without binding them to the submission identity
- **Issue #663** (closed): EnricherIdentityCoverageTests' shell closure misses pex_runner.sh (source-line regex)
- **Issue #460** (closed): Remove two logic-free awk wrappers (zout_summary.awk, psrr_summary.awk) left behind by the klt sim conversion
- **PR #669**: fix(sim): state measured probe-fleet bounds in psrr attribution record
- **Issue #667** (closed): sim(psrr): tighten five claim-precision items in the #631 attribution bench and DR-0017
- **PR #673**: docs: correct klayout-tools#6974 status in closed-loop MC README
- **PR #651**: refactor: share the schematic-DUT setup and record mint across the six klt sim wrappers
- **PR #640**: Pass the untrimmed 3-sigma gate at N=1200: re-run the vref mismatch MC, re-mint the yield evidence, rotate the item-8 report
- **Issue #672** (closed): Declare item-6's negative control once a PyPI release carries the klayout-tools#6974 CSV-control fix (and correct the 'still unlanded' note)
- **Issue #671** (closed): Judge docs-only fast path is permanently NOT ELIGIBLE on gh 2.102.0 (unsupported `baseRepository` field)
- **Issue #650** (closed): Deduplicate schematic-DUT setup across 6 run_klt_sim.sh wrappers and share schematic_ac_main in pex_ac_runner.sh
- **Issue #635** (closed): Untrimmed MC 3-sigma gate fails at the 125 C corners (sigma LB 2.8845 / 2.8632 vs 3): size and run the follow-up campaign
- **PR #639**: sim(psrr): attribute the DC-PSRR miss at bcs/125C/3.63V and grid-verify the p12-w2 input-pair candidate (45/45 above 60 dB)
- **Issue #631** (closed): design: PSRR @ DC misses the > 60 dB row at bcs/125 C/3.63 V (59.685 dB schematic); attribute the limit and propose a bounded fix
- **PR #658**: docs(sim): document runner-function call shape and msense failure paths
- **PR #662**: fix: hash enrich_pvt_report.py in affected runners' submission identity
- **PR #659**: refactor: consolidate the closed-loop verdict constants, 3-criteria check and recount into enrich_pvt_report
- **PR #655**: refactor: dedupe klt_trim_axis.py onto the shared sim/harness modules
- **PR #649**: manifests: point the item-8 bullet at the pinned report and CI-check it
- **Issue #654** (closed): Document read_msense_width caller attribution and parse failures in shared runners
- **Issue #661** (closed): Submission identity does not hash enrich_pvt_report.py, which five enrichers now depend on
- **Issue #657** (closed): Consolidate closed-loop verdict constants, 3-criteria check, report recount, and dead/redundant code across sim/harness enrichers
- **Issue #652** (closed): Deduplicate klt_trim_axis.py onto shared sim/harness modules (CORNER_SECTIONS, seed_deck, klt_sim_evidence, provision default)
- **Issue #647** (closed): manifests/README.md item-8 paragraph links a superseded report: heading cites the pinned rotation, body still points at 2026-11-18

### 2026-11-22

- **PR #645**: Cite the four klt sim corner-matrix envelopes for T1 item 5, grading each row's bound in the run itself
- **PR #644**: test: fold TC golden append-only check into one byte-exact regeneration per fixture
- **Issue #629** (closed): T1 item 5 (corner verification): cite the klt sim corner-matrix envelopes per spec row and declare the row set, so the item grades on evidence instead of no_evidence
- **Issue #643** (closed): Compare TC companion fixtures byte-for-byte in one regeneration per fixture
- **PR #637**: fix: draw pnpMPA base-ring contacts by widening the wall to 0.30 um
- **Issue #633** (closed): sg13cmos5l-bandgap_top: pnpMPA base rings carry zero contacts (draw_pnpmpa cont_array underflow at w=1u l=2u) — the base tie does not exist as drawn

### 2026-11-21

- **PR #636**: Mint klt yield evidence for the untrimmed Output-reference MC line (T1 item 6)
- **Issue #630** (closed): T1 item 6 (Monte Carlo): produce and cite a klt yield report for the untrimmed Output-reference line, with a real negative control and the statistical row set declared
- **Issue #628** (closed): Rebase PR #383 (runset recognition layers, #380 + #387) onto current main: resolve 38 conflicts, regenerate layout, re-mint evidence, re-run the three PEX benches

### 2026-11-19

- **PR #596**: docs: document merge-time staleness hazard for layout evidence
- **Issue #587** (closed): Layout evidence can go stale against a concurrently-merged GDS change, and PR CI never re-checks it

### 2026-11-18

- **PR #624**: fix: end build-osdi.sh help at header terminator
- **Issue #623** (closed): build-osdi.sh -h prints 6 lines past the end of the header; sim/README.md has a stray short line
- **Issue #622** (closed): Post-merge: file the build-osdi.sh re-vendor follow-up for the 9 remaining consumer repos
- **PR #621**: build-osdi.sh: embed toolchain pins as JSON and add --print-pins
- **Issue #620** (closed): build-osdi.sh: carry the pins as embedded JSON and print them, so consumers stop restating them
- **PR #617**: ci: report hygiene's base-diff gates on merge_group commits (merge queue step 1)
- **PR #616**: fix: correct klu-retime README log claims and un-ignore measurements logs
- **Issue #615** (closed): measurements/2026-11-klu-retime README promises per-run ngspice.log files that .gitignore's *.log rule silently dropped
- **Issue #614** (closed): Merge queue: add the merge_group trigger to the required-check workflow(s)
- **PR #613**: sim: adopt the klu direct solver on both supply benches (measured 1.44x/1.36x hot-corner wins)
- **PR #612**: fix(layout): refresh bandgap_top leaf_inputs.json to the post-#572 core GDS hash
- **PR #611**: refactor: hoist shared git capture and waiver-file preamble into _ci_common
- **Issue #610** (closed): Dedupe .github/scripts: _git and the waiver-file loader are copied between check_report_regression and check_evidence_formats
- **PR #608**: fix: report a malformed leaf sidecar entry instead of crashing the evidence checker
- **Issue #607** (closed): main is red: bandgap_top leaf_inputs.json leaf binding stale after #588's hygiene run (non-waived STALE)
- **Issue #595** (closed): check_evidence_formats: malformed leaf_inputs.json entry crashes with KeyError instead of the intended failure report
- **PR #589**: fix(layout): put fold_plan's inter-leg gap on the 5 nm manufacturing grid
- **Issue #573** (closed): layout: cont.ongrid.1 x4 in bandgap_startup under the current sg13g2 deck
- **Issue #518** (closed): sim: re-time closed-loop-iq / closed-loop-startup under KLU on an uncontended host (#489 left the number undetermined)

- **PR #593**: layout: bind assembly tops to the leaf GDS hashes they embed via leaf_inputs.json
- **Issue #588** (closed): layout: bind bandgap_top.gds (and CMOS5L top) to the leaf GDS hashes it embedded — a stale leaf can hide in a committed top for weeks
- **PR #605**: fix: fail closed on non-integer per-class counts in report regression guard
- **PR #604**: fix(layout): cite #557, not #552, in bandgap_top's DRC waiver comment
- **PR #602**: docs: sync item-8 citation to the 2026-11-18 report and bandgap_top LVS prose to the committed 8-finding mint
- **PR #600**: ci: guard DRC/LVS re-mints against outcome regressions vs the merge base
- **PR #591**: fix(layout): land Metal1 on draw_npn13g2's base-contact Cont rows
- **Issue #601** (closed): check_report_regression: a non-integer per-class count is dropped silently, so the per-class comparison can read as a pass
- **Issue #598** (closed): Docs drift in layout/README.md and manifests/README.md: wrong klayout version on the DRC/ERC mints, stale characterization-report date and top-LVS finding count
- **Issue #594** (closed): Evidence ladder has no regression guard: a re-minted DRC/LVS report that gets worse passes every checker
- **Issue #584** (closed): layout: bandgap_top/drc_waivers.json _comment cites #552 (unrelated) where it means #557
- **Issue #572** (closed): layout: metal1.enclosing.cont.1 x18 in bandgap_core under the require_containment sg13g2 deck
- **PR #599**: docs: disclose the 0.8.0 deck's Offgrid/containment scope narrowing in DR-0016
- **PR #592**: test: pin _sg13g2_rppd_ohms at R1's (2u, 37.2u) in the lvs_reference self-test
- **PR #586**: layout: re-mint all committed layout evidence under the klt 0.8.0 pin (#561 step 2)
- **PR #583**: fix: enforce b=0/m=1 precondition of lvs_reference's formula resistor paths
- **PR #576**: fix(layout): raise TAP_NWELL_MARGIN_UM to the deck's 0.24um nwell.enclosing.nactiv.1 floor
- **Issue #597** (closed): DR-0016: disclose that the pinned 0.8.0 deck cannot see the containment rule families #572/#573 are filed against
- **Issue #590** (closed): lvs_reference self-test: _sg13g2_rppd_ohms is the one formula helper whose value is not pinned
- **Issue #582** (closed): lvs_reference.py: the PDK symbol-formula resistor paths silently assume b=0 and m=1
- **Issue #579** (closed): Rebase PR #576 (#571 tap-margin fix) onto post-#574 main: layout regen + evidence re-mint
- **Issue #571** (closed): layout: nwell.enclosing.nactiv.1 (amp 5, core 6, top 11) under the require_containment sg13g2 deck
- **Issue #561** (closed): Evidence backlog: 20 committed layout reports predate the DR-0016 evidence standard (klt 0.8.0)
- **PR #580**: layout: derive SG13G2 rppd reference values from the PDK's own rppd.sym formula (issue #561 step 1)
- **PR #578**: fix(layout): drop double-applied CORE_DX in bandgap_top vref column x
- **Issue #577** (closed): layout: bandgap_top's vref column double-applies CORE_DX (latent; harmless only while CORE_DX == 0)
- **PR #574**: fix(layout): enclose core/top Via1 landings in Metal2 at the deck's fixed 0.19 um
- **Issue #557** (closed): layout: remaining via1 end-cap/size defects in bandgap_core, bandgap_startup, bandgap_top under the current sg13g2 deck

### 2026-11-17

- **PR #569**: docs: correct rhigh trace narrative (schematic path, unmatched split)
- **PR #566**: layout: value SG13G2 rhigh reference from the PDK symbol formula, trace the 0.8.0 deck r delta
- **Issue #568** (closed): docs: two precision fixes in the #563 rhigh trace narrative (wrong schematic path, unmatched-finding attribution)
- **Issue #563** (closed): trace: bandgap_top rhigh X3_RPU `r` delta +4.2% (1999501.7 Ω layout vs 1919368.0 Ω reference) — the 1019th LVS error-severity finding
- **PR #565**: docs: root README status block matches committed DRC/LVS reports after the DR-0016 re-mint
- **PR #560**: evidence: re-mint bandgap_top LVS under pinned klt 0.8.0; add DR-0016 evidence standard
- **PR #559**: fix(layout): enclose bandgap_amp Via1 landings in Metal2 at the deck's fixed 0.19 um
- **Issue #564** (closed): docs: root README status block attributes bandgap_top's LVS mismatch to the 3 NPN13G2 devices — stale after the DR-0016 re-mint
- **Issue #558** (closed): tool drift: top-level LVS findings explode 10/4 -> 1023/1019 under klt 0.9.3 deck; signoff manifest ROTTED on main
- **Issue #556** (closed): layout: bandgap_amp has 12 Via1 shapes half outside Metal2 (metal2.enclosing.via1.1)
- **PR #554**: chore(loom): resync installed Loom to v0.19.1306
- **PR #550**: chore(sim): remove closed-loop-vref-pvt run_pvt_sweep.sh, superseded by run_klt_sim.sh twin
- **PR #546**: ci: gate characterization spot-check output blocks on live re-run
- **Issue #519** (closed): Remove closed-loop-vref-pvt run_pvt_sweep.sh: superseded by the new run_klt_sim.sh twin
- **Issue #516** (closed): No gate re-derives the characterization reports' committed "Spot-check output" blocks
- **PR #552**: fix(harness): companions remove the refused CSV instead of leaving it header-only
- **PR #551**: fix: derive boxtc-trim mint block's shared-grid literals from CORNER_LABELS/VDDS
- **PR #548**: fix: derive boxtc-trim mint block's grid cardinality from TEMPS
- **PR #547**: docs: source the 100 °C fleet-timing claim to the committed record
- **Issue #549** (closed): boxtc-trim mint block still restates two shared-grid cardinalities as literals ("5 transient validation points", the {typ,bcs,wcs,sf,fs} x {2.97,3.30,3.63} V grid)
- **Issue #544** (closed): Trim bench mint block still restates the TEMPS cardinality as "8-temperature grid" (sixth instance, missed by #530's table)
- **Issue #536** (closed): TC companions leave a header-only CSV on disk when main() refuses (#510 residual)
- **Issue #515** (closed): closed-loop-vref-pvt-boxtc README quotes a per-100 °C-point timing range the committed record cannot source
- **PR #543**: fix(sim): derive boxtc-trim record grid prose from array constants
- **PR #542**: docs: document batch PDK-root precedence in trim-axis env header; reflow harness README
- **Issue #530** (closed): The trim bench's array-valued constants (NEAR_CODES, FAR_CODES, FAR_CORNERS, FAR_VDDS, TEMPS count) are still restated as record prose
- **Issue #524** (closed): Docs nit: name the generic KLT_SIM_BATCH_PDK_ROOT in run_klt_trim_axis.sh's Environment header; re-wrap sim/harness/README.md:634

### 2026-11-16

- **PR #540**: refactor: hoist seed_row and fill_deck into seed_deck.py
- **PR #513**: chore(loom): resync installed Loom to v0.19.1302
- **Issue #487** (closed): render_deck() in the two MC harnesses carries 11 more byte-identical lines, and the 3-line half already has a factored helper in trim_coverage_klt
- **PR #538**: chore(sim): delete startup-time-to-release run_pvt_sweep.sh, superseded by run_klt_sim.sh
- **Issue #520** (closed): Remove startup-time-to-release run_pvt_sweep.sh: superseded by its run_klt_sim.sh twin

- **PR #535**: fix(harness): TC companions refuse an empty derivation instead of exiting 0
- **Issue #510** (closed): sim/harness: a TC companion that derives zero rows should be loud, not a header-only CSV
- **PR #529**: fix(sim): derive trim bench WORST_NEAR span label and headroom prose from constants
- **Issue #527** (closed): Two more box-TC record-prose literals in the trim bench sit outside #517's fix (headroom pct, WORST_NEAR span)
- **PR #526**: fix(sim): derive box-TC trim record span prose from span constants
- **Issue #517** (closed): The box span's prose restatements (165) sit outside #474's tripwire, including one that lands in minted evidence
- **PR #511**: docs: record cited_envelopes() full-consumption contract in its docstring
- **Issue #500** (closed): cited_envelopes()'s docstring does not record the full-consumption contract its generator conversion introduced
- **Issue #273** (closed): Finish the #264 refresh: closed-loop-vref-mc (1800 draws) and closed-loop-vref-pvt-boxtc (120 transient points)
- **PR #523**: refactor: route the standalone batch submitters through klt_sim_batch_defaults
- **PR #521**: refactor: share schematic_vref_main in the vref PEX runner
- **Issue #512** (closed): Dedupe sim wrapper leftovers after #465: endpoint-method TC companion and schematic_vref_main are each copy-pasted across two benches
- **Issue #503** (closed): run_klt_trim_axis.sh keeps a third copy of the batch provision-script default
- **PR #508**: evidence: trim-bearing 120-point box-TC record, retire the #273 waiver
- **PR #504**: test: tripwire the trim bench's awk box-TC copy to boxtc_companion
- **PR #501**: docs: record measured KLU-vs-SPARSE solve times for closed-loop-iq and closed-loop-startup
- **PR #494**: refactor: hoist the duplicated klt-sim runner preamble into one shared file
- **PR #482**: feat(sim): klt sim wrapper for startup-time-to-release, with a ladder enricher mode
- **Issue #489** (closed): Consider the KLU direct solver on the sibling klt sim benches that share the boxtc DUT
- **Issue #481** (closed): Hoist the duplicated klt-sim runner preamble shared by pex_runner.sh and cmos5l_runner.sh
- **Issue #474** (closed): A third box-method TC implementation survives #465: closed-loop-vref-boxtc-trim's awk copy
- **Issue #468** (closed): sim: add a klt sim wrapper for startup-time-to-release (Startup row)
- **Issue #402** (closed): sim: refresh closed-loop-vref-pvt-boxtc (120 points) via concurrent klt sim shard submission (Part of #273)
- **PR #509**: refactor: share the endpoint-method TC companion via sim/harness/tc_companion.py
- **PR #498**: refactor(sim): hoist SEED_FIELDS and load_seeds into one shared seed_deck module
- **PR #490**: refactor: drop last hand-rolled MSENSE parse; de-enumerate sim/lib caller headers
- **PR #499**: fix: yield cited_envelopes() lazily so walk diagnostics interleave with each caller's tail
- **Issue #496** (closed): sim/harness: factor the endpoint-method TC companion into a shared helper (and fix its vdd_v formatting)
- **Issue #486** (closed): Hoist the triplicated nodeset-seed loader and SEED_FIELDS token map into one harness module
- **Issue #473** (closed): Drop the last hand-rolled MSENSE-width parse and fix sim/lib/msense_width.sh's stale caller list
- **Issue #493** (closed): _ci_common.cited_envelopes() batches its diagnostics ahead of each caller's tail, reordering multi-problem failure output

### 2026-11-15

- **PR #495**: pex: share one vref DUT body template between the pex and pex-boxtc benches
- **PR #491**: sim: add the klt sim wrapper for closed-loop-vref-pvt
- **PR #488**: sim: adopt KLU direct solver on closed-loop-vref-pvt-boxtc (3643s -> 211s hot corner)
- **PR #492**: refactor: dedupe the manifest-to-envelope citation resolver into _ci_common
- **PR #479**: refactor(ci): fold two checkers into _ci_common's shared scaffolding
- **PR #476**: refactor: give the MC harness family one copy of its corner-section mapping
- **PR #485**: docs(layout): one complete SG13G2 build recipe, unique section headings
- **Issue #472** (closed): Dedupe the PEX vref DUT wrapper: closed_loop_vref_pvt_pex_boxtc.body.spice.tmpl is byte-identical to its sibling, and the harness already has the BODY_TEMPLATE override
- **Issue #467** (closed): sim: add a klt sim wrapper for closed-loop-vref-pvt (Output-reference nominal row)
- **Issue #469** (closed): sim: get the box-TC 100 C corner to solve inside the batch job limit (unblocks #402)
- **Issue #477** (closed): Dedupe .github/scripts: the two dependency checkers each carry the same manifest-to-envelope citation resolver
- **Issue #475** (closed): Dedupe .github/scripts: check_artifact_manifests.py re-grows _ci_common's Report, resolve_root and ls-files reader
- **Issue #478** (closed): layout/README.md: consolidate the three colliding "Reproducing" sections — neither SG13G2 recipe regenerates all four cells
- **Issue #463** (closed): Dedupe the Monte Carlo klt-sim harnesses: PDK corner-section maps, sections(), make_ctx() and load_seeds() re-typed instead of imported
- **PR #497**: docs: align README status, maturity ladder and measurements/ line with committed evidence
- **PR #505**: refactor: extract shared spotcheck bodies into measurements/lib/spotcheck_common.py
- **PR #506**: test: pin the shared PEX body-template contract in SetDispatchWiringTests
- **Issue #470** (closed): docs: bring the README status and maturity-ladder lines in line with the signoff verdict
- **Issue #484** (closed): Deduplicate the characterization reports' spotcheck.py: 186 of 201 lines are identical in all four copies
- **Issue #502** (closed): Harness tests do not pin the shared PEX body-template contract (#472 / PR #495)

### 2026-11-14

- **PR #471**: refactor(sim): one home for the box-method TC derivation
- **PR #466**: docs: roadmap as of 2026-11-13
- **PR #462**: sim: gate every grid dispatch through one anchor-check implementation
- **Issue #465** (closed): Dedupe the box-method TC companion: pex_record_companion() is byte-identical in two experiments, with a shared runner already sourced by both
- **Issue #458** (closed): Consolidate six copies of the --sanity anchor gate into one tested harness helper

### 2026-11-13

- **PR #461**: docs: drop seven converted experiments from sim/README.md unconverted list
- **PR #457**: sim: submit batch campaign shards concurrently via klt --batch-set
- **PR #456**: sim: drop two uncalled awk helpers from pvt_sed_common.sh
- **PR #455**: chore(sim): remove legacy run_trim_coverage.sh hand-launched ngspice loop
- **PR #453**: sim: record closed-loop-psrr 45-point batch grid
- **Issue #459** (closed): Remove seven converted experiments from the 'Still unconverted' list in sim/README.md
- **Issue #454** (closed): Remove dead is_new_max() and latest_records_csv() from sim/lib/pvt_sed_common.sh
- **Issue #452** (closed): Remove legacy run_trim_coverage.sh: superseded by run_klt_sim.sh
- **Issue #415** (closed): sim: add klt sim wrapper for schematic closed-loop-psrr (Part of #412)

### 2026-11-12

- **PR #451**: Bump Repo Skills 0.25.10 -> 0.26.1

### 2026-11-10

- **PR #450**: chore(sim): remove legacy run_mc.sh and run_trim_mc.sh ngspice loops
- **Issue #448** (closed): Remove legacy run_mc.sh / run_trim_mc.sh: superseded by run_klt_sim.sh
- **Issue #371** (closed): Live --batch run of the shared PEX runner driver (sim/harness/pex_runner.sh)

### 2026-11-07

- **PR #449**: Bump Repo Skills 0.25.1 -> 0.25.10

### 2026-11-06

- **PR #447**: ci: run orphaned harness self-tests in hygiene and guard against new orphans
- **PR #446**: chore(sim): delete 9 legacy run_pvt_sweep.sh superseded by run_klt_sim.sh
- **PR #445**: chore(sim): remove 4 SG13CMOS5L legacy run_pvt_sweep.sh runners
- **Issue #444** (closed): ci: run the three orphaned sim/harness self-tests in hygiene.yml, and guard against new orphans
- **Issue #443** (closed): Remove 4 SG13CMOS5L legacy run_pvt_sweep.sh runners (split from #438)
- **Issue #441** (closed): Classify the sg13cmos5l bandgap_amp netlist port-order drift (committed vs schematic)
- **Issue #438** (closed): Remove 13 legacy run_pvt_sweep.sh runners superseded by run_klt_sim.sh

### 2026-11-04

- **PR #439**: feat(sim): run closed-loop-vref-mc on the klt sim fleet with a trim-bearing record
- **Issue #403** (closed): sim: closed-loop-vref-mc klt sim monte_carlo seeding design and 1800-draw refresh (Part of #273)
- **Issue #299** (closed): signoff: bind T1 items 9 and 10 (and re-bind item 1) to audited artifacts (klayout-tools#2718 landed)

### 2026-11-01

- **PR #437**: Bump Repo Skills 0.24.7 -> 0.25.1

