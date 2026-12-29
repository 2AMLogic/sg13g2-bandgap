# CI workflows

## `hygiene.yml`

Runs on every push to `main`, on every pull request, and on merge-group
commits (issue #614). It validates repo
structure/hygiene that already exists in this repo today — nothing more.

### The merge queue trigger

`on:` also declares `merge_group:` (no path filters, no branch narrowing) so
the job reports on the merge queue's trial-merge commit; the fleet's ruleset
tooling refuses to enable a queue whose required check cannot report there.
On a merge-group run the two base-diff gates (`check_evidence_formats.py
--require-append-only` and `check_report_regression.py
--require-regression-base`) take their comparison base from
`github.event.merge_group.base_sha` — `github.base_ref` is empty there, so
the `origin/main` default would diff against the live tip instead of the
queued base. An absent or empty `base_sha` fails the step explicitly; it
never falls through to the default or skips as a pass. `pull_request` and
`push` runs are unchanged (`origin/main`, as before). Ported from
sky130-comparator#332.

### What it checks

- **LVS tolerance scope** (record 0018) —
  `check_lvs_tolerance_scope.py` fails if an LVS report's
  `parameter_tolerance` absorbed anything but a folded resistor's `r`/`l_um`.
- **Pinned Guide shell suites** (issue #797) — every active
  `scripts/tests/test-guide-*.sh` path in `.loom/resync-ignore` (prefixed
  `.loom/`) is run with bash after installing a sha256-verified, pinned
  `loom-daemon` into the runner's temp dir (the receipt suite's guard-hook
  assertions need it). The pin list is the single source: an empty selection,
  a missing file or a nonzero exit fails the job. Expected-red upstream suites
  are not run.
- **`.github/scripts/test_install_pinned_binary.py`** — self-test of
  `install-pinned-binary.sh`, which the `hygiene` job uses to download the
  pinned daemon (issue #932). Against a loopback HTTP endpoint: a
  refused-then-serving connection is retried (the reported flake, `curl: (7)`)
  and then installs; persistent refusal or a checksum mismatch fails the job
  with nothing made executable, run or put on `PATH`; a checksum-verified
  binary whose `--version` fails was executed once from staging, and fails the
  job without replacing `DEST` or touching `PATH`. A bare `DEST` filename is
  resolved to the current directory, not searched on `PATH`. Stdlib only; no network beyond the loopback interface.
- **`.github/scripts/check-decision-records.sh`** — every file in
  `spec/decision-records/*.md` (other than `TEMPLATE.md` itself) has the
  structure `TEMPLATE.md` requires: a `# NNNN: <title>` heading, the
  `- **Status**:` / `- **Date**:` / `- **Decided by**:` metadata bullets,
  and the `## Context`, `## Decision`, `## Alternatives considered`,
  `## Consequences` section headers. A record missing any of these fails
  the job with the specific field/header that's missing.
- **`.github/scripts/check-repo-structure.sh`** — `design/`, `sim/`,
  `layout/`, and `measurements/` each exist and each contain a non-empty
  `README.md` starting with a `# ` heading, per this repo's directory
  convention. It does not check the *content* of those READMEs beyond that
  — an intentionally sparse "empty until the first work lands here"
  placeholder README (the current state of `layout/` and `measurements/`;
  `sim/README.md` now documents a real evidence-record convention as of
  #10, though nothing in this workflow enforces it yet — see below) passes.

- **`.github/scripts/test_check_evidence_formats.py`** — the evidence
  checker's own self-test. It builds synthetic evidence trees in a temp
  directory, injects one defect per case (an overclaiming `Result`
  headline, a dropped per-point log, a stale report hash, a waiver with no
  tracking issue, an edited committed record, …) and asserts the checker
  rejects each one, plus that an undamaged tree passes. Runs **before** the
  checker itself: a format checker that cannot fail is indistinguishable
  from no checker at all.
- **`sim/tools/test_gen_pex_netlist_body.py`** — self-test of the PEX
  netlist-body generator (#278): the committed extractions generate a
  closed 255-unit ladder chain.
- **`layout/test_serpentine.py`** — self-test of the PDK-convention
  serpentine (#907): for every folded poly resistor (R1/R2/RPU in both PDK
  variants, the trim unit) the `(w, l, b, ps)` the IHP LVS runset reports,
  re-derived from the drawn boxes, reproduce the schematic's `l` under the
  PDK compact model within grid rounding; the geometry is the PCell's own
  construction on the #173 x-footprint, and #173's fold is a known-bad
  control. Stdlib only; no klayout, PDK or klt.
- **`layout/test_lvs_reference.py`** — self-test of the LVS reference
  generator's resistor guard (#582) and internal-net scoping (#846).
  Stdlib only; no klayout.
- **`layout/test_sg13cmos5l_lvs_requests.py`** — the SG13CMOS5L amp and top
  LVS requests compare `rhigh` on `R`/`L`/`W` with its bulk on `vss`, and the
  committed amp verdict is `match` (#1002). Stdlib only.
- **`sim/loop-gain-phase-margin/tools/test_solve_quality.py`** — regression
  test of the loop-gain solve-quality gate (#289, wired in by #297). It
  replays committed corrupted and clean AC responses, read-only, through
  `solve_quality.py` and the `klt_trim_axis.py` recorder and asserts the
  corrupted ones are rejected and the clean ones accepted, so the guard
  against the 36.3° / 43.9° artifacts cannot rot silently.
- **`sim/harness/test_cmos5l_harness.py`** — self-test of the SG13CMOS5L
  `klt sim` conversion (#337): the pnpMPA/MOS/resistor corner mapping against
  the legacy `run_pvt_sweep.sh` maps, the generated sanity/batch request
  shapes for the full 45-point grid of the four `sim/sg13cmos5l-*`
  experiments, record columns and provenance through the real adapter, the
  legacy verdict formulas (failed/missing measurements, partial corner
  failure), and the runners' refusal to dispatch without the provisioning
  acknowledgement. No ngspice, PDK or network.
- **`sim/harness/test_harness_runners.py`** exercises the shell runners
  with fixture reports and a mock `klt`. It checks submission identity on
  resume, batch-set dispatch, PEX shard merging, schematic DUT selection,
  runner dependencies and AC startup seed selection.
- **`sim/harness/test_harness_transformers.py`** — self-test of the
  `klt sim` harness transforms (#297) on tiny temp-dir fixtures (including the #309 extraction-source binding capture/drift/publish checks): shard
  order/relabelling and recomputed counts (`merge_batch_shards.py`),
  runner-include and PDK-root rewriting (`fixup_batch_report.py`), PVT
  derived columns and closed-loop verdict boundaries
  (`enrich_pvt_report.py`), and corner-id formatting, 6-s.f. CSV cells,
  include inlining and `${PDK_ROOT}` redaction (`klt_sim_evidence.py`).
- **`sim/harness/test_tc_companions.py`** — self-test of the two
  temperature-coefficient companions: `boxtc_companion.py` (box method, #465)
  and `tc_companion.py` (endpoint method, #496). Each committed companion
  regenerates byte-for-byte from its module, the parts of each formula a
  correction would land on, the shared `pex_vref_runner.sh` seam (no bench
  re-types the formula; the two derivations stay separate), and the CLI's
  non-zero exit when a derivation omits every group (#510) — run as a real
  subprocess because the exit status is the contract (#746). No ngspice, PDK
  or network.
- **`.github/scripts/check_evidence_formats.py`** — the evidence-format and
  freshness gate. Five things, all headless and PDK-free:
  1. **`sim/` record format** — every `sim/<slug>/records/<record-id>.md`
     against the convention `sim/README.md` documents: record-id grammar,
     required fields, the `.csv` sibling, the corner-id grammar, and the
     agreement between the record's headline (`N/M points PASS`), its parsed
     CSV, its per-point netlist snapshots and its raw logs. A record cannot
     claim a PVT point it has no log for, and cannot claim a pass count its
     own data contradicts.
  2. **Append-only evidence** — nothing under `sim/*/records/`,
     `sim/*/netlist-snapshots/` or `sim/*/corners/` may be modified or
     deleted relative to the merge base. This is why the checkout uses
     `fetch-depth: 0`.
  3. **`layout/` report format and freshness** — each `*_report.json`
     parses, names its engine and its deck by content hash, is internally
     consistent (a `clean` DRC has zero violations; a `match` LVS has zero
     mismatches), enumerates its DRC coverage gaps, and — the "staleness is
     failure" rule — records input hashes that still match the committed
     GDS / reference netlist / extracted netlist. Known-stale reports are
     waived by name, with a tracking issue, in
     `layout/evidence-freshness-waivers.json`; see `layout/README.md`.
     Assembly tops are additionally bound to the leaf GDS files they
     embedded: each top's generator writes a `leaf_inputs.json` sidecar
     recording every leaf's sha256 (issue #588), and the checker fails on a
     stale leaf hash, a missing leaf, or a missing sidecar — waived through
     the same mechanism. Leaves only: stale top-level routing is caught by
     re-running the deterministic generator, not by CI.
  4. **`sim/` DUT freshness** — the same "staleness is failure" rule applied
     to simulation evidence. Each experiment's **newest** record is compared
     against the committed `design/**` netlist it names as its own
     provenance, using the per-point netlist snapshots the record already
     ships: the DUT's device set, models and parameters must still match.
     Node names are not compared (a testbench legitimately rewires the DUT's
     ports) and a netlist that only *adds* parameters — a PEX-sourced device
     carrying `as`/`ad`/`ps`/`pd` — still matches. Known-stale records are
     waived by name, with a tracking issue, in
     `sim/evidence-freshness-waivers.json`; see `sim/README.md`.

     D2 compares schematic device signatures only, so it cannot see parasitic
     changes. A newest **PEX** record is additionally checked for an
     `Extraction sources` binding (issue #309): repo-relative paths plus sha256
     digests captured when the bench was generated, each re-verified against
     the committed file (absent files, malformed hashes and escaping paths are
     rejected; a changed wire R / coupling C makes the record stale). Legacy
     PEX records with no binding are reported `UNBOUND` and need a narrow
     `extraction-sources` waiver until a genuine re-run; nothing is back-filled.

  It deliberately does **not** demand a particular DRC/LVS *verdict*. This
  repo's LVS legitimately reads `mismatch` today for reasons documented in
  `layout/README.md`; the job here is to keep that verdict honest and fresh,
  not to demand one the deck cannot yet produce. It also never *mints*
  evidence — `sim/` results are produced deliberately on a machine with the
  PDK, never by a CI robot.

- **`.github/scripts/test_check_report_dependencies.py`** then
  **`.github/scripts/check_report_dependencies.py`** (#315) — the
  characterization-report dependency gate. The report the block manifest
  actively cites for T1 item 8 carries a `dependencies.json` beside its
  envelope; the checker requires its audited DUT netlist hashes, per-row
  spec-table digests, quoted decision-record statuses and selected `sim/`
  records to still match the tree, each selected record to still be its
  experiment's newest, and every stale-evidence mark to be an honest,
  waiver-backed disclosure present in the report. Experiments outside the
  inventory, prose outside the spec table and superseded reports are not
  checked. See `manifests/README.md`.

- **`.github/scripts/test_check_design_source_dependencies.py`** then
  **`.github/scripts/check_design_source_dependencies.py`** (#324) — the
  item-1 stale-input gate. `manifests/evidence/design-sources.inventory.json`
  (beside the actively cited attestation) lists the audited in-scope
  schematic/symbol/netlist hashes, the export rcfile and the scope globs; the
  checker fails on a changed or missing input, an unaudited added cell, or an
  inventory/attestation mismatch. SG13CMOS5L and unrelated edits are ignored;
  a pass is not an export-equivalence proof and nothing is auto-refreshed.

- **`.github/scripts/test_check_spotcheck_outputs.py`** then
  **`.github/scripts/check_spotcheck_outputs.py`** (#516) — the spot-check
  output gate. Each `measurements/*-characterization-report/` README commits
  the stdout of its own `spotcheck.py` in the `## Reproducing the
  spot-check` section as the evidence that the report's quoted numbers match
  the committed CSVs; the checker re-runs every report's script (`python3
  -I`, exactly the command the README documents — stdlib CSV re-reads, never
  a simulator) and requires the committed block to match live stdout line
  for line, failing with a named-report unified diff on any drift. Line
  endings and a missing final newline are normalised; a changed digit is
  not. This is what keeps an edit to the shared
  `measurements/lib/spotcheck_common.py` (or a CSV re-mint, or a record
  repoint) from silently invalidating a historical report nobody re-reads.
  A report without a `spotcheck.py` is noted and skipped. Re-derivation
  only: it never mints evidence and never edits a README — when it fails,
  a human re-records honestly.

All of these are plain bash/python3 scripts (stdlib only, no venv, no
ngspice, no PDK), runnable locally the same way CI runs them:

```bash
.github/scripts/check-decision-records.sh
.github/scripts/check-repo-structure.sh
python3 .github/scripts/test_check_evidence_formats.py
python3 .github/scripts/test_install_pinned_binary.py
python3 sim/tools/test_gen_pex_netlist_body.py
python3 sim/loop-gain-phase-margin/tools/test_solve_quality.py
python3 sim/harness/test_harness_runners.py
python3 sim/harness/test_harness_transformers.py
python3 sim/harness/test_tc_companions.py
python3 sim/harness/test_cmos5l_harness.py
python3 .github/scripts/check_evidence_formats.py
python3 .github/scripts/test_check_report_dependencies.py
python3 .github/scripts/check_report_dependencies.py
python3 .github/scripts/test_check_design_source_dependencies.py
python3 .github/scripts/check_design_source_dependencies.py
python3 .github/scripts/test_check_spotcheck_outputs.py
python3 .github/scripts/check_spotcheck_outputs.py
```

### The `signoff-manifest` job

Added by #226. This is the one job that *does* run `klt` — in read-only
grading mode over committed envelope JSON. It installs a **pinned** upstream
[`klayout-tools`](https://github.com/2AMLogic/klayout-tools) PyPI release
(`==0.10.9`, the evidence standard of decision record 0018; a git build
reports a dev version that no longer satisfies an
exact pin, klayout-tools#2823), prints `klt --version`, and then:

- **`.github/scripts/test_check_signoff_manifest.py`** — the checker's own
  self-test, hermetic (stub `klt`, fixture tree, no network): an undamaged
  tree passes; a rotted committed report, a stale cited artifact, a pin that
  disagrees with its envelope, a missing verdict-of-record file, and `klt`
  crash/refused exits each fail.
- **`.github/scripts/check_signoff_manifest.py`** — re-runs
  `klt signoff --manifest manifests/sg13g2-bandgap.json --format json` and
  requires the committed verdict of record
  (`manifests/sg13g2-bandgap.signoff.json`, issue #4's replacement for its
  hand-maintained checkbox list) to be structurally identical to the fresh
  grade, and every pinned citation's `content_hash` to match both its
  envelope's recorded provenance and the sha256 of the committed artifact
  the envelope names. `klt`'s exit 3 ("graded, not yet T1") is a valid
  verdict — the block is honestly not at T1, and this job's purpose is to
  keep that statement fresh, not to force it green.
- **`layout/test_sg13cmos5l_pnp_contacts.py`** reads the committed CMOS5L
  core and top GDS with the KLayout Python bindings and checks raw PNP base
  and collector cuts for size, spacing, and active and Metal1 enclosure.

Bumping the pinned rev changes the governing checklist hash, the fresh
grade changes, and this job fails until the regenerated report is committed
in the same PR — the "checklist moved, re-read everything" discipline the
2026-09-17 item-11 incident made necessary fleet-wide. See
`manifests/README.md` for the full convention.

### What it does NOT check (known gaps)

This workflow validates hygiene of the artifacts that exist *today*. It
does **not** yet validate:

- Schematic/netlist content in `design/` (e.g. that `.sch` files netlist
  cleanly, or that symbols resolve against the SG13G2 PDK), nor that a
  committed netlist is fresh relative to its `.sch` source — the netlists
  carry no provenance hash of the schematic they came from, so the
  sha256-based freshness check used for `layout/` has nothing to compare
  against here.
- That an *older* `sim/` record is fresh. Only each experiment's newest
  record is freshness-checked (check 4 above); superseded records are kept,
  not regenerated, because `sim/` evidence is append-only.
- That a `sim/` record whose DUT is a **layout-extracted** netlist is fresh
  against that netlist. `layout/`'s own hash checks cover the extracted
  netlist itself; nothing yet ties a PEX record back to the extraction it
  consumed, and the checker says so out loud (`note: DUT freshness not
  checked: …`) rather than passing silently.
- That evidence a PR validated is still fresh **at merge time**. These checks
  run against the merge ref *as of the run*, and the branch ruleset does not
  require the branch to be up to date before merging — so a GDS-changing PR
  that merges after an evidence re-mint PR's last green run lands stale
  evidence with every check green (the `push: main` run is the backstop). See
  `layout/README.md` § "Merge-time staleness hazard" for the hazard, the #586
  / #576 collision that surfaced it (#587), and the re-mint PR's pre-push
  GDS re-check.
- Characterization/measurement data formats in `measurements/` — empty
  until tape-out (#15).
- Markdown style/lint (line length, table formatting, etc.) on `README.md`
  or `spec/`. This was considered (via `markdownlint-cli2`) but the
  default ruleset flags dozens of pre-existing, non-broken issues across
  this repo's prose docs (long lines in decision records, compact table
  formatting, code fences without a language tag) — adding it as-is would
  make the workflow fail on content nobody considers broken, and tuning a
  bespoke ruleset was judged out of scope for this pass. A future issue
  can add markdown linting with a repo-tuned config once someone wants to
  enforce a specific style.

#9 (schematic), #10 (testbenches), #11 (layout), #12 (DRC/LVS), and #14
(PEX) have all landed real artifacts, and evidence-format + freshness
validation for the `sim/` and `layout/` classes landed as part of #4's
checklist item 10 (see issue #16 for the original scoping discussion). Only
#15 (characterization report under `measurements/`) is still open; adding
the equivalent validation once it lands is follow-on work, not something
this workflow claims to do yet.

The first run of the freshness check against `main` found a real defect
rather than passing vacuously: both cells' `pex_extract_report.json` were
produced against a GDS superseded by PR #45. That is filed as **#56** and
waived by name in `layout/evidence-freshness-waivers.json` until the
re-extraction and PEX PVT re-run land.

The `sim/` DUT-freshness check (added later, for #4's item 5/7/9 evidence)
did the same on its first run, finding two defects that had been invisible:

- Eight SG13G2 experiments' newest records were produced against the
  `l=694.5u` `R1` that #134/PR #136 retuned to `l=511u` — a resize that moves
  `vref` ~12.8% at the nominal corner (#139/PR #140). Filed as **#141**.
- The SG13CMOS5L DR-0005 commit states it re-ran two PVT sweeps against the
  new `m=8` `Q2`, but the records it added carry the **pre**-DR-0005 `Q2`
  (`a={ 8u * 2u } m=1`) in their own netlist snapshots. Filed as **#142**.

Both sets are waived by name until fresh records land.

## `sticky-blocked.yml`

This workflow runs `./.loom/scripts/sticky-blocked.sh verify --repair` on
manual dispatch and on pushes to `main` that change the registry
(`.loom/sticky-blocked.json`), the repair script, or the workflow itself.
The registry covers closed tracker #4, which must retain `loom:curated` and
`loom:blocked`. A removed label can stay missing until the next qualifying
push or dispatch.

The job uses `contents: read` for checkout and `issues: write` to restore only
missing labels. To check the workflow locally, run
`bash .loom/scripts/tests/test-sticky-blocked.sh`. To run the repair in
Actions, use `gh workflow run sticky-blocked.yml --ref main` and check the
repair step in the run log. See the
[tracker #4 settle protocol](../../docs/tracker-4-settle-protocol.md) for the
commands and historical label events.
