# sim/ — PVT-cornered testbenches and evidence records

This directory holds ngspice testbenches and their results for the
sg13g2-bandgap fleet block, across **two PDK variants** as of issue #65:
SG13G2 (the original, flat `sim/<slug>/` layout below) and SG13CMOS5L (the
`sim/sg13cmos5l-<slug>/`-prefixed layout — see "Multiple PDK variants"
below). It follows the same evidence-record convention the fleet's more
mature ports (`gf180-bandgap`, `sky130-bandgap`) established, adapted where
this repo's own tooling forces a difference (noted explicitly below, not
silently). Per `CLAUDE.md`: **verification is the product, no claim without
a testbench**, and results here are **append-only evidence** — a re-run
mints a new, timestamped record; nothing under `records/`,
`netlist-snapshots/` or `corners/` is ever edited or deleted after it lands.
Raw logs are also kept **verbatim and uncompressed**, full `.op` dump
included — see "Append-only rule" below and
[`spec/decision-records/0009-sim-evidence-log-retention.md`](../spec/decision-records/0009-sim-evidence-log-retention.md).

## PDK pin

Every SG13G2 record in this tree is generated against the PDK revision
pinned in [`pdk.json`](pdk.json) (currently `IHP-Open-PDK` tag `v0.3.0`,
fetchable via `klayout-tools`' `scripts/fetch-ihp-sg13g2.sh` — the same
fetch `design/README.md` documents for schematic-entry work). SG13CMOS5L
is tracked separately in [`pdk-sg13cmos5l.json`](pdk-sg13cmos5l.json) — a
separate file, not a restructuring of `pdk.json`, because the two PDKs pin
differently (a tagged, checksummed tarball release for SG13G2 vs. a
commit-SHA pin plus tarball checksum for SG13CMOS5L, which ships in no
IHP-Open-PDK release yet — see that file's own `_comment`).

That file carries **two distinct SG13CMOS5L pins; do not conflate them**
(issue [#322](https://github.com/2AMLogic/sg13g2-bandgap/issues/322)):

- **Target/setup pin** (what a fresh environment should install):
  `IHP-GmbH/IHP-Open-PDK`, branch `dev`, commit
  `f7bca32694fe3d58be0cc7d9df4b9f5db7161a14`, subtree `ihp-sg13cmos5l/`,
  tarball sha256
  `5eb6f8a9b0b2ecc4fa08cc30627668406f85b1a97834f278036c43f0c0dbc70b`,
  matching `klayout-tools`' `scripts/fetch-ihp-sg13cmos5l.sh`
  (klayout-tools#2720, which re-pointed it from the now-archived standalone
  repo). Only the pin file/text was checked for consistency with that script;
  the tarball was not downloaded or hashed here. **No 45-point grid record
  in this tree was generated with this pin**. Single-corner records and probes
  were: [`sg13cmos5l-core-open-loop-bias`](sg13cmos5l-core-open-loop-bias/README.md)
  (issue #917) and the amplifier comparison
  [`sg13cmos5l-amp-compensation`](sg13cmos5l-amp-compensation/README.md) (#875).
- **Historical pin** (used for the original four SG13CMOS5L PVT experiments):
  the standalone `IHP-GmbH/ihp-sg13cmos5l`
  repository, branch `main`, commit
  `607e18d4bd9214a52575c194b4181ef449f9252f` (2026-08). Kept as
  provenance in the pin file's `historical_pin_used_by_existing_evidence`;
  historical records and their source citations are deliberately unchanged.

Setup for the target pin (planned, not yet exercised by this repo): run
`klayout-tools`' `scripts/fetch-ihp-sg13g2.sh`, then
`scripts/fetch-ihp-sg13cmos5l.sh`, which places `ihp-sg13cmos5l/` as a
**sibling** of `ihp-sg13g2/` under `pdks/ihp-open-pdk/` (the CMOS5L tree's
shared-device files are relative symlinks into that sibling) and refuses to
run without it. The OSDI models must then be **built from Verilog-A
source** (upstream removed the prebuilt capacitor `.osdi` objects). The
existing `sim/tools/build-osdi.sh` is SG13G2-oriented (models `psp103`,
`psp103_nqs`, `r3_cmc`, `mosvar`) and is not claimed to cover every CMOS5L
model. Upstream also reports `rf[n|p]mos_minW` is now 0.39 um; this repo's
CMOS5L schematics/layout reference no `rfnmos`/`rfpmos`, and any effect is
unmeasured.

**Outstanding for the original four experiment grids** (all tracked by #322, which
stays open): (1) provisioning of the pinned CMOS5L subtree, a compatible
SG13G2 sibling and compiled models on the permitted batch backend (the
fleet's batch image pin currently lists SG13G2 only, as observed
2026-10-12; no local-grid exception applies); (2) conversion of the four
CMOS5L experiments from their legacy `run_pvt_sweep.sh` loops (since removed, issue #443) to the
`sim/harness/` batch harness; (3) confirming the startup PEX deck/extraction
binding at the new pin. Then the four experiments are re-run as new
append-only evidence and compared with the old results. A record's own `## PDK`
field additionally states the exact `PDK_ROOT`/`ngspice -v` the run used, so
a later reader can tell whether their own environment matches without
re-deriving it from either pin file alone.

`source env.sh` resolves `PDK_ROOT`/`PDK` the same way `design/xschemrc`
does (env vars first, then the usual open_pdks install prefixes) — every
testbench's `run_*.sh` sources it, and an interactive `ngspice` session can
too, so nothing here can silently drift onto a different install than what a
script used. `PDK` defaults to `ihp-sg13g2`; every SG13CMOS5L testbench's own
cold-start invocation documents `export PDK=ihp-sg13cmos5l` explicitly.

## Multiple PDK variants (issue #65)

`design/`'s own multi-PDK convention (`design/sg13cmos5l/` as a sibling
subdirectory of the flat SG13G2 `design/*.sch`, see
`design/sg13cmos5l/README.md`'s "Placement decision") does **not** carry
over to `sim/` unchanged. `sim/`'s own CI enforcement
([`.github/scripts/check_evidence_formats.py`](../.github/scripts/check_evidence_formats.py))
discovers experiments by walking exactly **one level** under `sim/`
(`p in sim.iterdir() if (p / "records").is_dir()`) — a
`sim/sg13cmos5l/<slug>/records/` nesting (mirroring `design/`'s subdirectory
choice) would sit two levels deep and be silently invisible to that checker,
which would defeat the entire "mechanical enforcement" section below without
any error. So SG13CMOS5L experiments instead live **flat, directly under
`sim/`**, with the PDK variant folded into the slug's own name as a
`sg13cmos5l-` prefix (`sim/sg13cmos5l-core-open-loop-bias/`,
`sim/sg13cmos5l-startup-trip-point/`, `sim/sg13cmos5l-closed-loop-startup/`)
— every other convention in this file (the `README.md`/`run_*.sh`/
`testbench/`/`records/`/`corners/`/`netlist-snapshots/` shape, the
`<record-id>` grammar, the append-only rule) is unchanged and applies
identically to both PDK variants; only the top-level directory name and
which `pdk*.json` file a record traces to differ. A future third PDK variant
should follow the same `<pdk-variant>-<slug>/` prefix pattern, not a nested
subdirectory, for the same CI-visibility reason.

## Directory / naming convention

```
sim/
  README.md            this file — the authoritative convention
  pdk.json              pinned PDK revision (see "PDK pin" above)
  env.sh                 PDK_ROOT/PDK resolution, sourced by every testbench
  harness/               the `klt sim` corner-grid harness (issue #275) — NOT an
                          experiment: it holds no records/, so the format
                          checker skips it. See harness/README.md
  <experiment-slug>/     one directory per distinct claim under test
    README.md            testbench rationale, cold-start invocation, PDK pin,
                          and any device/model substitutions + why (required)
    testbench/
      tb_<name>.spice[.tmpl]   the testbench netlist or generation template
    run_*.sh              the cold-start entry point for this experiment
    netlist-snapshots/
      <record-id>/
        <corner-id>.spice    the exact generated netlist for that PVT point
    corners/
      <record-id>/
        <corner-id>.log      raw ngspice batch output for that PVT point
    records/
      <record-id>.md         append-only human-readable summary
      <record-id>.csv         append-only parsed/machine-readable data
```

- **`<experiment-slug>`** — short, kebab-case, one directory per distinct
  claim being tested (e.g. `core-open-loop-bias`), not per run.
- **`<record-id>`** — `<YYYYMMDD>-<HHMMSS>-<short-git-sha>` (UTC), e.g.
  `20260821-115433-5f66bd5`. A re-run mints a new `<record-id>`; nothing
  under an existing one is ever edited.
- **`<corner-id>`** — `<process>_<temp>c_<supply>v`, e.g. `typ_-40c_2.97v`,
  `bcs_27c_3.30v`, `wcs_125c_3.63v`. `<process>` names whichever PDK corner
  section(s) that testbench actually selected (see each testbench's own
  `README.md` — SG13G2 ships per-device-family corner files, `cornerHBT.lib`
  / `cornerMOShv.lib` / `cornerMOSlv.lib` / `cornerRES.lib` / `cornerCAP.lib`
  / `cornerDIO.lib`, each with its own section vocabulary — `hbt_typ`,
  `mos_ff`, `res_wcs`, ... — so which families and sections a given
  `<process>` label covers is testbench-specific, not fixed fleet-wide).
  SG13CMOS5L's `pnpMPA` devices (its bipolar family, in place of SG13G2's
  `npn13G2` HBT — see `spec/decision-records/0004-cmos5l-bipolar-device-selection.md`)
  are corner-swept from `cornerPNP.lib` instead of `cornerHBT.lib`, with
  section names `typ`/`bcs`/`wcs` (no `hbt_` prefix, and — like
  `cornerHBT.lib` — no skewed `sf`/`fs`-equivalent section, so every
  `CORNER_SECTIONS` in `sim/harness/cmos5l_klt.py` (formerly the removed
  `sim/sg13cmos5l-*/run_pvt_sweep.sh`) falls those two grid points back to
  `typ` the same way SG13G2's shared `HBT_SECTION_OF` map already does; see
  `sim/pdk-sg13cmos5l.json` `"bipolar_device_note"`). Every other device
  family's corner-lib section vocabulary (`cornerMOShv.lib`, `cornerRES.lib`,
  etc.) is literally shared between the two PDKs — same files, reached via
  symlink from the SG13CMOS5L install (see `sim/pdk-sg13cmos5l.json`
  `"relationship_to_ihp_sg13g2"`) — so `<process>` labels like `mos_tt`/
  `res_wcs` mean exactly the same thing in a `sim/sg13cmos5l-*/` corner-id as
  they do in a `sim/<slug>/` one.

### Deliberate deviation from the gf180-bandgap/sky130-bandgap layout: per-corner-point netlist snapshots

Those two sibling repos' harnesses snapshot **one** netlist per
`<record-id>` (corner selection happens at simulate time via their harness,
external to the netlist file). That is not available here: ngspice's `.lib
"<file>" <section>` directive takes a literal section name, not a
parameter-substitutable expression — confirmed by direct test, not assumed
(`.lib "..." {my_param}` fails with `section definition {my_param} not
found`). So a testbench here that sweeps SG13G2's per-device-family corner
files generates **one netlist per PVT point** and snapshots all of them
under `netlist-snapshots/<record-id>/<corner-id>.spice`, a subdirectory
rather than a single file. Everything else (the `<record-id>` grammar, the
append-only rule, the `corners/`/`records/` layout) is unchanged.

## Summary record format

Each `records/<record-id>.md` states: the experiment/claim under test, the
netlist provenance (schematic vs. extracted, and the exact `design/`
git sha), the PDK revision + ngspice version actually used, the full list of
corner-matrix points run, the pass/fail result per point (and overall),
links to the testbench/snapshots/logs, and a timestamp/author. See
`core-open-loop-bias/records/*.md` for a real example, or
`core-open-loop-bias/run_pvt_sweep.sh` for how one is generated.

Concretely, and enforced by
[`.github/scripts/check_evidence_formats.py`](../.github/scripts/check_evidence_formats.py)
(see "Mechanical enforcement" below):

- the first line is `# Record <record-id>`, repeating the filename exactly;
- these fields are present and non-empty, as `- **Name**: value` bullets —
  **Experiment**, **Claim**, **PDK**, **ngspice**, **Corner matrix run**,
  **Result**, **Links**, **Timestamp / author** — plus at least one
  netlist-provenance field: **Netlist provenance** (pre-layout records, which
  have one netlist) or **Devices** (the PEX records, where provenance is
  per-device because some devices are extracted and some are spliced in from
  the schematic);
- **Timestamp / author** carries a UTC ISO-8601 instant (`…Z`);
- **Result** opens with `<passed>/<total> points PASS`, and both numbers are
  checked against the record's own `.csv`. A record cannot claim 45/45 while
  its parsed data says otherwise;
- the `.csv` sibling exists, carries `corner_label`, `temp_c`, `vdd_v` and
  `status` columns, and every `status` reads `PASS` or `FAIL`;
- the corner ids named by the CSV rows, by `corners/<record-id>/*.log`, and by
  `netlist-snapshots/<record-id>/*.spice` are the **same set** — a record
  cannot claim a PVT point it has no netlist or no log for, and cannot quietly
  drop one.

## Append-only rule

`records/*.md`, `records/*.csv`, `netlist-snapshots/**` and `corners/**`
files are **never** edited or deleted after creation. A correction or a
re-run always mints a new `<record-id>`.

This is now enforced mechanically, not just by PR review: the checker below
diffs `sim/*/records/`, `sim/*/netlist-snapshots/` and `sim/*/corners/`
against the merge base and fails on any modification or deletion. Adding a
new `<record-id>` is always allowed; touching a landed one never is.

**Log verbosity is settled policy, not per-experiment taste** (issue #26,
[`spec/decision-records/0009-sim-evidence-log-retention.md`](../spec/decision-records/0009-sim-evidence-log-retention.md)):
`corners/<record-id>/*.log` is retained **verbatim and uncompressed**,
including the full `.op` operating-point + model-parameter dump. Do not drop
the `.op` card to shrink logs, do not gzip logs in the tree, and do not trim
selectively by corner — the dump is the only record of which resolved
compact-model parameters were actually in force, and the storage argument for
trimming does not survive measurement (the three `.op`-card experiments'
~111M of working-tree logs cost ~3.2 MiB of packed git history). That record
carries the measurements and two explicit thresholds for superseding it.

### Stored evidence: new `klt sim` runs keep their bytes out of git (issue #379)

[`spec/decision-records/0015-sim-evidence-artifact-store.md`](../spec/decision-records/0015-sim-evidence-artifact-store.md)
supersedes 0009 **for runs minted after it**. `klt_sim_evidence.py` (behind
every `sim/*/run_klt_sim.sh`) now stores a run's per-point logs and netlist
snapshots in the fleet artifact store with `klt artifact put` and commits only

- `manifests/artifacts/<exp>-<record-id>.manifest.json` — one entry per object
  (`sha256`, `size`, `uri` = `artifact:<key>`, and the `name` the file would
  have had: `sim/<exp>/corners/<record-id>/<pt>.log`,
  `sim/<exp>/netlist-snapshots/<record-id>/<pt>.spice`), and
- `records/<record-id>.md` + `.csv`; the `.md` gains a **Stored evidence**
  field listing name, size and sha256 per object, and
- `records/<record-id>-report.json` (issue #629) — the run's own `klt sim`
  report, host paths scrubbed, its request-declared `measurements[]` rollup
  re-aggregated over the merged grid so a request-level `limits` bound is
  graded over every corner. This is the citable envelope a `klt signoff`
  item-5 style citation names; see `manifests/README.md`.

Such a record has **no** `corners/<record-id>/` or
`netlist-snapshots/<record-id>/` directory, and CI fails if it does. Records
minted before the decision are *legacy*: their committed `corners/` and
`netlist-snapshots/` trees stay, are still required, and are still
append-only (history is not rewritten). The older `run_pvt_sweep.sh` writers
are legacy too and still commit bytes, so they **cannot mint new records**:
`.github/scripts/check_evidence_formats.py` fails any record whose id is dated
`20261023` or later and has no artifact manifest. Use the `klt sim` harness
(`run_klt_sim.sh`) for new evidence. An experiment that has only a legacy
runner is converted when a re-run is needed (file one issue per experiment
then). Still unconverted (every experiment without `run_klt_sim.sh`):
`core-open-loop-bias`, `loop-gain-phase-margin`,
`startup-core-handover`, `startup-trip-point`,
`startup-trip-point-pex`
(all `run_pvt_sweep.sh` writers; `loop-gain-phase-margin` also has a
`klt sim` trim-axis runner, `run_klt_trim_axis.sh`, but it stores no
artifact manifest and so is equally unable to mint new records), plus two
that use other runners and are equally unable to mint new records:
`closed-loop-vref-boxtc-pretrim-aidsfree` (`run_one_point.sh`).
`trim-knob-jacobian` left this list in #975: its `run_knob_jacobian.sh`
loop was replaced by `run_klt_sim.sh`, whose first stored record is the
resized-amplifier re-run.

The writer **fails closed**: with `$KLT_ARTIFACT_BROKER` unset, `klt`
lacking `artifact put` (it needs klayout-tools `7e3561f` or later), or an
unreachable broker, it exits nonzero and writes nothing under `sim/` or
`manifests/`. There is no flag that commits the bytes instead. Raw outputs
are staged in the git-ignored `.evidence-scratch/` at the repo root; a failed
put leaves them there for a retry. `python3 sim/harness/evidence_store.py
preflight` tells you before a long run whether a record could be stored.
Check a stored run's bytes from a fleet worker with
`klt artifact verify manifests/artifacts/<exp>-<record-id>.manifest.json`;
fetch one object with `klt artifact get <manifest>#<name> -o <out>`. The
broker URL is configuration (`$KLT_ARTIFACT_BROKER`) and is never written into
the repo. See [`manifests/artifacts/README.md`](../manifests/artifacts/README.md).

## DUT freshness ("staleness is failure")

Append-only keeps old evidence honest. It does **not** keep the *newest*
evidence current — when a design file changes, every record that predates the
change silently becomes a measurement of a circuit that no longer exists. The
evidence ladder treats that as a failure, not a footnote.

So each experiment's newest record is checked against the design it names:

- The record's `- **Netlist provenance**` / `- **Devices**` field names the
  committed `design/**` netlist(s) it ran against.
- Its per-point `netlist-snapshots/<record-id>/*.spice` are compared, device by
  device, against those netlists. The DUT's instance set, models and parameters
  must still match.
- **Node names are not compared** — a testbench legitimately rewires the DUT's
  ports into its own fixture nets. **Extra parameters are allowed** — a
  PEX-sourced device carries `as`/`ad`/`ps`/`pd` the schematic does not. What
  cannot differ is a device that was resized, re-modelled, added or dropped.
- Only the **newest** record per experiment is required to be fresh. Older
  records are superseded history and are kept, never regenerated.

- **A mask option is resolved, not compared** (issue #275). The trim ladder's
  drawn code is selected by metal option, so `design/netlist/bandgap_core.spice`
  models it behaviourally: eight `RS0`-`RS7` strap cards
  (`{1e-3 + 1e12*<bit>}` — 1 mΩ strap drawn, 1 TΩ strap absent) inside a
  `bandgap_trim` subcircuit with a `.param trim_code=` default. A *layout*
  realises one code, so a faithful post-layout netlist of it holds no
  `trim_code`, no `XXTRIM` call and no `RS<bit>` cards at all. The checker
  therefore excludes the strap cards and the subcircuit call from the DUT
  signature while keeping the ladder's own 255 units in it — the same
  convention `layout/lvs_reference.py`'s `convert_with_metal_options` applies to
  the LVS reference. **Which** code is realised is consequently guarded by LVS,
  not here: D2's question is "is this the same design?", not "is this the same
  mask option?". A code-fixed post-layout testbench must name its ladder units
  with the schematic's own `RU…` names, because that is what D2 keys on.

Schematic signatures cannot see parasitics: a changed wire resistor or coupling
capacitor leaves every device parameter untouched. A record whose DUT is a
layout-extracted netlist is therefore covered by a separate **extraction
binding** (issue #309), below. D2 itself still prints
`DUT freshness not checked: …` for a record that names no committed `design/`
netlist, rather than passing silently.

### PEX extraction binding

A newly minted PEX record carries a field naming every extraction source its
bench was generated from, with the content hash captured *at generation time*:

```
- **Extraction sources**: content hashes captured when the bench was generated ...
  - `layout/bandgap_top/bandgap_top.pex.spice` sha256:<64 hex>
  - `design/netlist/bandgap_top.spice` sha256:<64 hex>
```

Producing it: `python3 sim/tools/gen_pex_netlist_body.py --sources-out src.json
-o body.inc` hashes the exact bytes it generates from (extraction, design
netlist, plus any `--bind FILE` extras for benches that splice more blocks) and
fails if a source changes mid-generation. Then
`sim/harness/klt_sim_evidence.py --extraction-sources src.json …` re-verifies
the files still match, and refuses to publish a PEX experiment (`*-pex*`
directory, or `"pex": true` in the spec) without the binding. Hashes are never
computed after the fact for an old run.

The checker (`check_evidence_formats.py`) verifies, for each experiment's
**newest** PEX record: every path is repository-relative, inside the repo and
exists; every hash is a well-formed sha256 and equals the committed file's
current hash (a parasitic-only edit makes the record STALE even though D2
passes); at least one bound source is a `layout/**.pex.spice`. Stale bound
sources can be waived per source (check `extraction:<path>`) like any other
staleness. Superseded records are history and are not checked.

**Transition.** Records minted before this rule carry no binding and none is
invented for them (they are append-only). A *legacy* newest PEX record is
reported as `UNBOUND` and needs a narrow waiver in
[`evidence-freshness-waivers.json`](evidence-freshness-waivers.json) with check
`extraction-sources`, a tracking issue, and `recorded_hash` = sha256 of the
record `.md`. That waiver cannot cover any other check on the record or any
other record; it expires when a newer record lands (it then matches nothing) and
becomes an error once the record itself binds its sources. Waivers for the
seven current PEX experiments are tracked under #309; the genuine re-runs
(#278, #275) add the binding. Byte hashes are conservative: an
electrically equivalent regenerated extraction still requires a re-run or a
reviewed waiver.

Known-stale records are waived **by name** in
[`evidence-freshness-waivers.json`](evidence-freshness-waivers.json), the `sim/`
counterpart of `layout/evidence-freshness-waivers.json`. Each entry must name a
tracking issue and the exact stale device signature, and it self-expires two
ways: re-running the record changes the signature, and appending a newer record
makes the entry match nothing at all. Either way CI fails until the entry is
deleted — a waiver buys tracked, disclosed staleness, never silence.

## Mechanical enforcement

```bash
python3 .github/scripts/check_evidence_formats.py       # what CI runs
python3 .github/scripts/test_check_evidence_formats.py  # the checker's own self-test
python3 .github/scripts/check_artifact_manifests.py     # stored-run manifests (issue #379)
python3 .github/scripts/test_check_artifact_manifests.py
python3 sim/harness/test_evidence_store.py              # the writer fails closed
```

Stdlib only — no venv, no PDK, no ngspice, no `klt`. It runs on every push and
PR (`.github/workflows/hygiene.yml`) and covers five things: the record format
documented above, the append-only rule, the DUT-freshness rule above, the
freshness of the `layout/` DRC/LVS/PEX reports (see `layout/README.md`), and
index completeness — every `sim/<dir>/` must be named in §"Testbenches landed
so far" (issue #341). It is
the sg13g2 counterpart to
gf180-bandgap's `sim/check_records.py`, adapted to this repo's own convention
(per-point netlist-snapshot *directories*, `.md`+`.csv` record pairs).

**CI checks the shape of evidence; it never produces evidence.** Every record
under `sim/` is minted deliberately by a human or agent on a machine with the
PDK, the OSDI models and ngspice — never by a CI robot. The self-test runs
first in CI, because a format checker that cannot fail is indistinguishable
from no checker at all.

## Corner-grid harness: `run_pvt_sweep.sh` and `klt sim` (issue #275)

Two harnesses exist in this tree, but only one is an entry point:

- **`sim/<exp>/run_pvt_sweep.sh`** — the original: a serial bash loop invoking
  `ngspice -b` once per PVT point. Every record minted before the `klt sim`
  harness was minted this way. The scripts for the SG13G2 experiments that have a `run_klt_sim.sh` twin
  were deleted in #438 (recoverable from git history); the scripts that remain
  are the point-definition reference for benches with no twin yet and are
  **not** an entry point for new runs.
- **`klt sim` + `sim/harness/klt_sim_evidence.py`** — the entry point for every
  new run (decision record
  [0015](../spec/decision-records/0015-sim-evidence-artifact-store.md): the
  writer stores raw outputs in the artifact store and fails closed). The grid is expressed as a
  `klt sim` request document, dispatched to whichever backend the host allows
  (including 2am's Spot batch fleet), with the returned JSON report translated
  into the same `records/` + `corners/` + `netlist-snapshots/` quadruple by a
  shared adapter. Adopted by #275 because the AWS dispatch hosts this repo's
  agents run on forbid hand-looping `ngspice -b` over a corner grid.

A record says which harness produced it: the `klt sim` path adds a
`- **Harness**:` field naming the request and the backend. Read
[`harness/README.md`](harness/README.md) before writing a new `klt sim`
experiment — it carries the four-file recipe, the one-corner self-test
(`harness/probe/run_probe.sh`, which is local-only and reproduces a
committed record to 3 µV), the `klt sim` capability gaps this PDK runs
into and how they are worked around, and the batch-fleet status for
SG13G2 grids (its batch-fleet section, #277, and "Status of the five PEX
re-runs", #278).

## Spec ratification: which issue tracks it

No row of `spec/porting-plan.md` §6 is ratified, so **no record in this tree
claims conformance to a ratified spec row** — every experiment's README and
`run_pvt_sweep.sh` restates that disclaimer locally. The issue those
disclaimers cite is **#125** ("cut the spec-ratification PR", whose PR #128
is open and awaiting an operator ruling after two non-clean review-key
verdicts).

Earlier records and documents cite **#13** instead. #13 ("ratify the draft
target-spec table now, or defer") was closed `not planned` on 2026-08-27:
ratification no longer routes through a standalone operator-decision issue,
it flows through the two-key ratification mechanism (`ratification/`), which
#125 tracks. #13 is therefore a *closed, superseded* citation wherever it
still appears — **`sim/*/records/**` are append-only and were deliberately
left untouched**, so historical records still name #13; read those as
"ratification was open at record time", which remains true.

## Testbenches landed so far

**Read the per-experiment numbers quoted in this list as of the record that
was newest when each entry was written.** #229 replaced the core's monolithic
summing resistor with the segmented `XR1` + 255-unit `bandgap_trim` ladder,
and #264 re-ran the schematic-DUT experiments against that core at the
schematic default `trim_code=128` with the `rshunt=1e9`/`gmin=1e-9`
convergence aids dropped (they leak ~0.55 µA across the ladder's 254 interior
nodes — worth 37 mV of settled `vref` if left in). **The current numbers for
each refreshed experiment live in its own README's §"Trim-bearing DUT refresh
(issue #264)" section**, not in this index: nine experiments carry one
(`core-open-loop-bias`, `startup-core-handover`, `closed-loop-startup`,
`closed-loop-offset`, `closed-loop-psrr`, `loop-gain-phase-margin`,
`startup-time-to-release`, `closed-loop-vref-pvt`, `closed-loop-iq`),
`closed-loop-vref-mc` and `closed-loop-vref-pvt-boxtc` are tracked in #273,
and the five `*-pex` experiments wait on the trim-bearing re-layout (#272).
Their freshness waivers in
[`evidence-freshness-waivers.json`](evidence-freshness-waivers.json) name
whichever of those trackers owns them.


- **[`core-open-loop-bias/`](core-open-loop-bias/README.md)** — the bandgap
  core (three real `npn13G2` legs + the real `sg13_hv_pmos` mirror + both
  real `rppd` resistors), with the mirror biased open-loop from a
  diode-connected replica leg because no amplifier exists yet, swept across
  the full temperature x supply x HBT/MOS/resistor-process-corner PVT grid
  (45 points). First testbench to land (issue #10, as an ideal-primitive
  approximation); converted to real compact models by issue #22.
- **[`startup-trip-point/`](startup-trip-point/README.md)** — the startup
  circuit (`design/netlist/bandgap_startup.spice`): does it engage at cold
  start and release once the core is running, across the same PVT grid
  (45 points). Every device in that netlist is OSDI-gated, so this
  experiment could not exist at all before issue #22 — which makes it the
  end-to-end proof that the OSDI toolchain below works. Its records
  originally surfaced a real 125 °C worst-case margin observation (a
  cross-bench comparison against `core-open-loop-bias`'s own records); see
  its README.
- **[`startup-core-handover/`](startup-core-handover/README.md)** — the
  direct follow-on to that margin observation (issue #24): co-simulates
  `bandgap_core` + `bandgap_startup` in one netlist, sharing their real
  `sns1`/`fb` nodes, under a **transient** `vdd` ramp — settling what the
  cross-bench comparison above could only suggest. Confirmed (and
  substantially widened) the margin problem pre-fix, then confirmed the fix
  (widening `bandgap_startup`'s `XMSENSE`,
  [decision record 0003](../spec/decision-records/0003-startup-sense-nmos-resize.md))
  post-fix, across the same 45-point PVT grid.
- **[`core-open-loop-bias-pex/`](core-open-loop-bias-pex/README.md)** and
  **[`startup-trip-point-pex/`](startup-trip-point-pex/README.md)** — issue
  #14's post-layout (PEX) counterparts to the first two experiments above:
  same claims, same 45-point PVT grids, but the MOS devices' geometry comes
  from `klt extract --deck sg13g2 --parasitics` against the routed
  `layout/bandgap_core/bandgap_core.gds` /
  `layout/bandgap_startup/bandgap_startup.gds`, not the schematic. Both
  read the pre-layout (schematic-only) records above unchanged — this is
  new, additional evidence, not a replacement. Each README states in full
  what the extraction does and does not model (bipolar devices are still
  not recognised by the sg13g2 deck and remain schematic-sourced;
  resistor devices are now recognised and instantiated from the
  extraction as of issue #59, previously schematic-sourced too; wire
  parasitics are now non-zero and modelled as of issue #37 — see each
  experiment's own README for the up-to-date, full account rather than
  this summary). `startup-trip-point-pex`'s own
  cross-bench comparison against `core-open-loop-bias-pex` originally
  found that `layout/bandgap_startup.gds` still drew `XMSENSE` at the
  pre-decision-record-0003 `w=2u` (the schematic was widened to `w=10u`,
  the layout not yet regenerated to match) — reproducing decision record
  0003's exact same 4-point, 125 °C margin bug at the layout level. Issue
  #32 regenerated the layout with `XMSENSE` at the matching `w=10u`; the
  same cross-bench comparison against the corrected layout now clears at
  all 45 points — see that experiment's README for the full before/after
  writeup. **Both are leaf-cell, open-loop benches**: they cover
  `bandgap_core` and `bandgap_startup` individually, nothing closed-loop —
  see **[`closed-loop-vref-pvt-pex/`](closed-loop-vref-pvt-pex/README.md)**
  below for the assembled block's own post-layout evidence.
- **[`closed-loop-startup/`](closed-loop-startup/README.md)** — the first
  genuinely closed-loop testbench in this tree (issue #58): co-simulates
  `bandgap_core` + `bandgap_amp` + `bandgap_startup` in one netlist, wired
  exactly as `design/bandgap_top.sch` specifies, under the same transient
  `vdd` ramp `startup-core-handover` uses. Every prior testbench above
  substitutes an ideal diode-connected-replica current fixture for the
  mirror bias because no amplifier existed yet; this experiment removes
  that fixture entirely — the real amplifier now closes the loop
  dynamically. 45/45 PVT points confirm the assembled block self-starts and
  settles to a real closed-loop equilibrium (worst-corner `|sns1-sns2|`
  0.51 mV, `vref` in a 1.134-1.215 V band). Needed a solver convergence aid
  (`rshunt`/`gmin`) at a handful of corners during the transient's early,
  near-singular startup instant — see that experiment's README for the full
  account, including a latent `set -euo pipefail`-vs-`grep`-no-match
  fragility this experiment's `run_pvt_sweep.sh` fixes.
- **[`sg13cmos5l-core-open-loop-bias/`](sg13cmos5l-core-open-loop-bias/README.md)**,
  **[`sg13cmos5l-startup-trip-point/`](sg13cmos5l-startup-trip-point/README.md)**
  and **[`sg13cmos5l-closed-loop-startup/`](sg13cmos5l-closed-loop-startup/README.md)**
  — the SG13CMOS5L PDK variant's counterparts to `core-open-loop-bias`,
  `startup-trip-point` and `closed-loop-startup` above (issue #65, phase 2/4
  of the SG13CMOS5L port, issue #63), exercising
  `design/sg13cmos5l/bandgap_core.sch`/`bandgap_startup.sch`/`bandgap_amp.sch`
  (issues #64/#68) — a genuinely different core topology (grounded-collector
  `pnpMPA` legs, since SG13CMOS5L has no HBT — DR-0004 — vs. SG13G2's
  grounded-emitter `npn13G2`), not a re-parameterization of the SG13G2
  netlists. All three run at the same 45-point temperature x supply x
  process-corner grid (the 3.3V HV-flavor analog rail only — see
  `sim/pdk-sg13cmos5l.json` `"supply_rails"` for why the parent epic's "1.2V
  digital" framing does not apply to this analog-only block) and land
  45/45 PASS: `sg13cmos5l-core-open-loop-bias`'s open-loop `vref` ranges
  1.019-1.340 V across the grid (no ratified spec target yet — see
  `spec/porting-plan-sg13cmos5l.md`); the August `sg13cmos5l-closed-loop-startup`
  grid used the amplifier before compensation. Its worst-corner `|sns1-sns2|`
  was 93 uV (well inside its 20 mV bar) with `vref`
  in a 1.189-1.200 V band, and its `typ`/27 degC/3.3V point reproduces
  `design/sg13cmos5l/README.md`'s own informal single-corner check exactly
  (see that experiment's README "Cross-check" section). Historical note (old pin, 2026-08
  — see "PDK pin" above): the old standalone-repo install shipped its OSDI
  models prebuilt, and `build-osdi.sh --check` passed there; that does **not**
  hold for the current target pin, which needs a source build with unverified
  runtime compatibility (see `sim/pdk-sg13cmos5l.json` `"osdi_toolchain"`).
  Its own front-end device `.lib` files are symlinks into a sibling `ihp-sg13g2`
  checkout, a real install-shape gap filed at
  [`2AMLogic/klayout-tools#1406`](https://github.com/2AMLogic/klayout-tools/issues/1406)
  (see `sim/pdk-sg13cmos5l.json` `"sibling_checkout_requirement"`).
- **[`sg13cmos5l-closed-loop-startup-pex/`](sg13cmos5l-closed-loop-startup-pex/README.md)**
  — the SG13CMOS5L port's post-layout (PEX) counterpart to
  `sg13cmos5l-closed-loop-startup` above (issue #84, the last open item
  against parent issue #63's Acceptance Criteria after #81 assembled
  `layout/sg13cmos5l-bandgap_top/`). Top-level scope (all three leaf cells'
  14 MOS devices re-extracted from the one assembled GDS, not three
  separate per-leaf-cell PEX testbenches), same 45-point PVT grid and pass
  criteria as the pre-layout precedent, and lands 45/45 PASS with
  per-point results matching that precedent to 5-6 significant figures
  (expected: only junction geometry changed, no wire parasitics were
  added). **Materially weaker than the SG13G2 PEX pair above in one way**:
  no wire/metal parasitics are modelled at all, because
  `klt extract --deck sg13cmos5l --parasitics` fails outright — a deck
  registry-wiring bug distinct from (and found on top of) the
  already-known bipolar/resistor device-class gaps, filed generically as
  [klayout-tools#1440](https://github.com/2AMLogic/klayout-tools/issues/1440).
  See that experiment's README for the full account of what device
  geometry is extracted vs. what remains schematic-sourced.
- **[`closed-loop-vref-pvt/`](closed-loop-vref-pvt/README.md)** — closed-loop
  DC/`vref` characterization (issue #86, follow-on to #58): the same
  co-simulated `bandgap_core` + `bandgap_amp` + `bandgap_startup` topology
  `closed-loop-startup` uses, but measuring `vref`'s settled DC value (held
  and re-checked at both `t=2ms` and `t=3ms` to confirm it has genuinely
  stopped moving) instead of proving startup/loop-closure. 45/45 PVT points
  PASS; `vref` ranges 1.134-1.215 V, matching `closed-loop-startup`'s own
  independently-measured band. Also computes an informal temperature
  coefficient per process-corner/supply group (~349-376 ppm/°C, endpoint
  method) — not a claim against `spec/porting-plan.md` §6's still-unratified
  target row (#125); see that experiment's README for the full disclaimer
  and why that number is expected given this design has no trim network yet.
  Issue #133 added a `VBE(Q3)` probe to this same testbench (decision-support
  for the #128 Output-reference escalation): `VBE(Q3)` at the design's own
  nominal corner (`typ`/27°C/3.30V) measures 0.70857 V, 41.4 mV below the
  0.75 V sizing assumption `design/bandgap_core.sch`'s header derived R1
  from — see `sim/closed-loop-vref-pvt/133-vbe-q3-r1-rederivation.md` for the re-derived
  R1 and untrimmed-accuracy-band finding this measurement feeds.
- **[`closed-loop-vref-pvt-pex/`](closed-loop-vref-pvt-pex/README.md)** —
  the first **closed-loop** post-layout (PEX) experiment in this tree
  (issue #186, follow-on to #187): the same co-simulated
  `bandgap_core` + `bandgap_amp` + `bandgap_startup` topology
  `closed-loop-vref-pvt` uses, but with all 17 MOS + 3 resistor devices'
  geometry and real wire parasitics taken from
  `klt extract --deck sg13g2 --parasitics` against the routed, ASSEMBLED
  `layout/bandgap_top/bandgap_top.gds` instead of the schematic's as-drawn
  defaults (bipolar devices remain schematic-sourced — the sg13g2 deck
  still does not recognise them). 45/45 PVT points PASS; max `|Δvref|`
  across all 45 points vs. `closed-loop-vref-pvt`'s own current record is
  `1.67 mV` (out of ~1.05 V), every point moving in the same direction
  (up), consistent with the series-R IR-drop effect the leaf-level PEX
  pair above already shows — not a regression. Not a claim against
  `spec/porting-plan.md` §6's still-unratified target row (#125); see that
  experiment's own README for the full cross-bench writeup and what the
  extraction does and does not model.
- **[`loop-gain-phase-margin/`](loop-gain-phase-margin/README.md)** — the
  first small-signal AC stability testbench in this tree (issue #86,
  follow-on to #58): the loop is broken at the shared `fb` node with a
  Middlebrook-style single voltage-injection probe (a large break inductor
  plus a series AC source), and the resulting DC operating point is seeded
  via `.nodeset` from `closed-loop-startup`'s own committed per-corner
  transient endpoints (re-verified per point, not just trusted) since this
  loop-broken topology cannot reuse that experiment's own vdd-ramp bring-up
  directly (confirmed empirically — see that experiment's README). 45/45
  PVT points PASS: phase margin 43.9-117.1° and DC loop gain
  45.1-47.5 dB wherever a crossing is found, unity-gain crossover
  41.7-52.9 MHz — but gain margin is a much thinner story: 41/45 points'
  own resonant notch sits within a guard-banded ±1.0 dB of 0 dB (issue
  #146), one of which finds no crossing at all in a given re-run and PASSes
  via that guard band rather than a measured phase margin — see that
  experiment's own README "Pass/fail criteria" for why a bare crossing test
  was not robust to this corner grid's own solver noise. PSRR and
  offset/mismatch remain explicitly deferred past this issue — see
  `design/README.md`'s updated "Not attempted" list and #88, the follow-up
  issue this issue files.
- **[`closed-loop-psrr/`](closed-loop-psrr/README.md)** — closed-loop
  power-supply-rejection (issue #88, follow-on to #86/#58): unlike
  `loop-gain-phase-margin`, the `fb` loop is left fully closed (PSRR is
  inherently a closed-loop property) and a 1V/0deg small-signal AC
  perturbation is injected directly on `vdd` instead, around a DC
  operating point `.nodeset`-seeded from `closed-loop-startup`'s own
  committed per-corner transient endpoints (re-verified per point). 45/45
  PVT points PASS: DC PSRR 57.1-105.2 dB across the grid (the high end is
  a bias-point-specific near-cancellation at 27°C/3.63V — see that
  README), degrading to a worst case of 3.2-4.8 dB near 31-40 MHz, the
  same decade `loop-gain-phase-margin`'s independently-measured
  41.5-53.3 MHz unity-gain crossover falls in — two independently-built
  testbenches corroborating where this design's regulation runs out of
  headroom. Not a claim against `spec/porting-plan.md` §6's still-
  unratified `PSRR @ DC > 60 dB` draft target (#125).
- **[`closed-loop-psrr-pex/`](closed-loop-psrr-pex/README.md)** — the
  post-layout (PEX) counterpart to `closed-loop-psrr` above, and the first
  **frequency-domain** post-layout experiment in this tree (T1 tracker #4
  item 7): the same closed-loop AC injection and PSRR sign convention, but
  with all 17 MOS + 3 resistor devices' geometry and the whole block's wire
  parasitics taken from `klt extract --deck sg13g2 --parasitics` against the
  routed, assembled `layout/bandgap_top/bandgap_top.gds` (the same extraction
  `closed-loop-vref-pvt-pex` uses). 45/45 PVT points PASS. **At DC the layout
  costs under 2 dB** (`ΔPSRR(DC)` `−1.94 … +0.54 dB` at the 37 points outside
  the near-cancellation peaks; post-layout DC band 60.20-72.00 dB, every point
  still above 60 dB) — the 8 remaining points are the bias-point-specific
  near-cancellation peaks that experiment's README already documents, and they
  move by up to ±18.8 dB in both directions while staying ≥ 74.4 dB.
  **Above ~10 kHz it costs real rejection**: `−5.1 … −18.9 dB` at 100 kHz,
  `−15.8 … −19.2 dB` at 1 MHz, and the worst-case dip degrades by
  `−4.7 … −5.2 dB` at every point while moving down from 31.6-39.8 MHz to
  27.1-31.6 MHz — enough that all 45 post-layout points dip 0.8-2.1 dB
  *below* 0 dB near 30 MHz where the pre-layout netlist still rejected by
  2.5-4.3 dB. Same decade as `loop-gain-phase-margin`'s independently
  measured unity-gain crossover. Also quantifies (rather than assumes) its
  one new modelling choice — returning the extracted ground capacitances to
  `vss` instead of the transient benches' 1 TΩ DC tie, worth ~5-6 dB at
  100 kHz-1 MHz — in
  [`closed-loop-psrr-pex/vsubs-tie-sensitivity.md`](closed-loop-psrr-pex/vsubs-tie-sensitivity.md).
  Not a claim against any spec row (#125 still open); the sub-0 dB
  worst-case finding is tracked for follow-up as #191.
- **[`closed-loop-zout-pex/`](closed-loop-zout-pex/README.md)** — issue
  #191's independent confirmation testbench for `closed-loop-psrr-pex`'s
  own 27.1-31.6 MHz worst-case-PSRR dip above: the SAME closed-loop PEX
  netlist, stimulated at a different port (a 1A/0deg AC test current
  injected directly at `vref`, `vdd` left as a plain DC source) to measure
  closed-loop output impedance `Zout(f)` instead of PSRR. 45/45 PVT points
  PASS. **Clean null result for the loop-resonance hypothesis**: `Zout(f)`
  is strictly monotonically decreasing across the entire 1 Hz-1 GHz sweep
  at every one of the 45 points — no peaking anywhere near 27-31 MHz (or
  anywhere at all), including the 8 near-cancellation points. Since PSRR
  and Zout share the same closed-loop poles (differing only in injection
  port/numerator), this rules out a shared-pole loop resonance as the
  mechanism and points instead at a transmission-zero/feedthrough effect
  specific to the `vdd`-to-`vref` path (PSRR's own curve dips to a local
  minimum then recovers — a notch, not a monotonic rolloff). See
  `spec/decision-records/0006-post-layout-psrr-hf-resonance.md` for the
  full mechanism finding and the resulting design-response (accept as-is;
  no compensation capacitor warranted) and spec-row (deferred to the
  eventual ratification pass, #125) decisions.
- **[`closed-loop-offset/`](closed-loop-offset/README.md)** — a
  deterministic offset/mismatch sensitivity check (issue #88, follow-on
  to #86/#58), explicitly **not** a Monte Carlo/statistical claim itself
  (that infrastructure landed separately, issue #215 — see
  `closed-loop-vref-mc/` below): a
  ±5 mV DC probe in series with `bandgap_amp`'s inverting input, swept at
  three representative PVT points (not the full 45-point grid — a
  deliberate "single-point/sensitivity" scope). Result: `vref` sensitivity
  to an amplifier input offset (`dVref/dVos`) is ≈8.78-8.80 V/V, flat
  across PVT and within ~5% of a hand-derived `R1/R2` (≈8.40) first-order
  estimate — a real, explicable circuit property, not a testbench
  artifact.
- **[`closed-loop-iq/`](closed-loop-iq/README.md)** — closed-loop quiescent
  supply current (Iq) characterization (issue #95, follow-on to #86/#88):
  the same co-simulated `bandgap_core` + `bandgap_amp` + `bandgap_startup`
  topology `closed-loop-vref-pvt` uses, but measuring total `vdd` current
  (`i(Vvdd)`, held and re-checked at both `t=2ms` and `t=3ms` to confirm it
  has genuinely stopped moving) instead of `vref`'s DC value. 45/45 PVT
  points PASS on the newest record; since #629 the run grades the ratified
  `Iq < 50 µA` row itself, and that record (`20261127-000000-b092b294`)
  ships the graded `iq_avg_a` signed, so the envelope's value, limit and
  margin re-derive each other — see that experiment's README for the
  measured band and the sign convention.
- **[`startup-time-to-release/`](startup-time-to-release/README.md)** — a
  direct follow-up to `closed-loop-startup` (epic #4's T1 checklist item 5):
  PR #128's EE-key review found no committed testbench reports an explicit
  time-to-release figure to compare against the draft "Startup:
  self-starting, < 1 ms" spec row. The same three-DUT closed-loop assembly
  `closed-loop-startup` uses, but sampled at a fixed 100 us-resolution
  checkpoint ladder (`100u`...`1000u`, plus `2000u` for cross-validation)
  instead of one early/one final checkpoint, so the earliest checkpoint at
  which the full closed-loop release criteria hold *and keep holding*
  through the end of the simulated window can be read off directly (a
  suffix-of-PASS rule, not "first PASS anywhere" — see that experiment's
  README for why, including why a naive `WHEN`/`FALL=1` crossing-search
  `.measure` was tried first and rejected: several corners, most visibly the
  design's own `typ`/27C/3.30V nominal point, never drive `det`/`i(XMKFB)`
  above the release threshold at all, so a crossing search finds nothing to
  report). 45/45 PVT points PASS; every point releases by this experiment's
  very first checkpoint (100 us) — comfortably inside the draft `< 1 ms`
  target, with roughly 10x margin at this ladder's own resolution. The
  `t=2000u` checkpoint's raw values reproduce `closed-loop-startup`'s own
  independently-committed `t=2ms` record exactly, corner for corner. This is
  data for a future spec-row comparison (once ratification lands, #125) or
  the aggregated characterization report (#15), not a conformance claim
  against an unratified target.
- **[`closed-loop-vref-mc/`](closed-loop-vref-mc/README.md)** — the device
  **mismatch Monte Carlo** campaign `closed-loop-offset/` above explicitly
  deferred (issue #215, T1 tracker #4 checklist item 6): N≥300 seeded draws
  of `vref`'s closed-loop DC operating point against SG13G2's own
  `agauss()`-based statistical mismatch corner-lib sections
  (`hbt_typ_mismatch`/`mos_tt_mismatch`/`res_typ_mismatch` and their
  `bcs`/`wcs` siblings) at the nominal point plus the four required process
  corners (`bcs`/`wcs` x -40°C/125°C, 3.30V), combined with a deterministic
  **negative control** (the identical seed sequence replayed against the
  plain, non-mismatch sections) that this experiment's own driver hard-fails
  on if its spread is not exactly zero. Per-point mean/sigma/
  3sigma-over-mean%/min/max and the fraction of draws within ±1%/±0.5% of
  that point's own mean are reported as evidence **for** (not a ruling on)
  `spec/porting-plan.md` §6's still-unratified Output-reference row and the
  #150/#128 ratification escalation it feeds — no target row is edited by
  this experiment. See that README's "Evidence volume" section for why its
  `records/` carries one extra `-draws.csv` file beyond the
  `<record-id>.md`/`.csv`/`netlist-snapshots/`/`corners/` shape every other
  experiment here uses. Its [`seed-parity/`](closed-loop-vref-mc/seed-parity/README.md)
  sub-study (issue #967) mints no record: single local `.op` probes that read
  back the per-device mismatch values one seed produces, so that another
  platform can be compared with the committed Linux x86_64 read-outs.
- **[`closed-loop-vref-pvt-boxtc/`](closed-loop-vref-pvt-boxtc/README.md)**
  — the **box-method TC** measurement (issue #222) the two-key review of
  the TC row demanded: the same co-simulated closed-loop topology and a
  per-point netlist byte-identical to `closed-loop-vref-pvt`'s except the
  direct linear solver (this bench pins `klu`, measured answer-preserving —
  issue #469), swept on
  the 8-temperature grid {-40,-20,0,27,50,75,100,125} °C (120 points)
  instead of the official 3-point grid, so
  `(vmax−vmin)/(vref(27 °C)·165 °C)` reads the interior extremum the
  post-`R1=511 µm`-retune "frown" bows through — the extremum the endpoint
  method averages away (§4b of `measurements/2026-08-tc-retune/README.md`
  predicted exactly this from a scratch harness; this experiment makes it
  a committed testbench and cross-checks consistent with that table,
  every |Δ| < 1 ppm/°C at 3.30 V). 120/120 PASS — including the
  `wcs/0 °C` point the scratch harness could not converge, so §4b's
  bounding argument retires outright. Worst box corner
  **19.765 ppm/°C (`wcs`/3.30 V)**, ≈19.88 after a parabolic-vertex peak
  bound — the `< 20 ppm/°C` stretch's boundary, recorded in
  [`spec/decision-records/0010-box-method-tc-evidence.md`](../spec/decision-records/0010-box-method-tc-evidence.md).
  Ships the tree's second bounded-parallelism run knob (`JOBS=N`, default
  1, wall-clock-only — same contract `closed-loop-vref-mc`'s `--parallel`
  established) because the fine grid triples the official bench's point
  count; deliberately a sibling experiment so the official 45-point
  re-run cost is unchanged (see its README's "Why a sibling experiment").
- **[`closed-loop-vref-pvt-pex-boxtc/`](closed-loop-vref-pvt-pex-boxtc/README.md)**
  — the **post-layout (PEX) box-method TC** counterpart (issue #222's
  second build item): the same layout-extracted closed-loop topology and
  byte-identical per-point netlist `closed-loop-vref-pvt-pex` uses, on the
  same 8-temperature grid (120 points) — the first box-method numbers at
  the post-layout level (every prior box number was pre-layout and
  scratch-harness). 120/120 PASS, every group complete. Worst box corner
  **20.137 ppm/°C (`bcs`/3.63 V)** — just outside the `< 20 ppm/°C`
  stretch, and a *different corner* than pre-layout: post-layout `wcs`
  improves by −1.7…−2.0 ppm/°C while every other corner degrades by
  +1.4…+2.5 (per-group deltas in each record's
  `-vs-schematic-boxtc.csv`), flipping the binding corner from `wcs` to
  `bcs`. Feeds the same decision record (`0010`) and `README.md`'s
  TC-row status: stretch met by endpoint method at both levels; box
  method at the boundary — pre-layout just inside, post-layout just
  outside.
- **[`trim-coverage/`](trim-coverage/README.md)** — issue #229's
  deterministic trim-ladder coverage bench: does the committed trim network
  realize DR-0011's ratified Trim row (1-point at 27 °C, range, resolution,
  magnitude only) through the real closed loop. Evidence for the T1 trim
  items (#303); the per-code numbers live in its README and records.
- **[`closed-loop-vref-boxtc-trim/`](closed-loop-vref-boxtc-trim/README.md)** —
  issue #229's post-trim box-method TC bench: the
  `closed-loop-vref-pvt-boxtc` claim re-pointed at the trim-bearing core with
  a trim-code axis, bounding the trim-induced TC degradation DR-0011's
  trimmed budget obligates. On the `klt sim` harness since #973 (59
  requests: a `.nodeset`-seeded `.op` grid over the code × corner × supply
  × temperature axes plus 5 transient validation points; one record, two
  companions, `-boxtc.csv` and `-trimdtc.csv`).
- **[`closed-loop-vref-trim-mc/`](closed-loop-vref-trim-mc/README.md)** —
  issue #229's trim-domain device-mismatch Monte Carlo with a modeled 1-point
  27 °C trim: the trimmed-line evidence DR-0011's Output-reference row
  obligates. The trim-domain twin of `closed-loop-vref-mc`.
- **[`closed-loop-vref-boxtc-pretrim-aidsfree/`](closed-loop-vref-boxtc-pretrim-aidsfree/README.md)**
  — issue #269's focused A/B (not a full PVT grid): does dropping the
  `rshunt`/`gmin` convergence aids by itself, on the pre-trim core, explain
  the box-method TC jump #229 measured on the trim-bearing core, or does the
  trim ladder?
- **[`trim-knob-jacobian/`](trim-knob-jacobian/README.md)** — issue #267's
  second-trim-knob Jacobian bench: the measured `(level, drift)` column of
  each candidate second trim knob on the real trim-bearing closed loop at the
  27 °C trim point, asking whether a second knob can break the level-to-drift
  coupling of the 1-point R1 trim.

## OSDI device models: required setup, and how they are built here (issue #22)

SG13G2's PSP103.6 HV/LV-MOS models and its `r3_cmc`-based resistor models
(`rppd`, `rsil`, `rhigh`) are Verilog-A compact models. ngspice can only
instantiate them through OSDI-compiled shared libraries, and
`IHP-Open-PDK` `v0.3.0` (the release [`pdk.json`](pdk.json) pins) ships the
Verilog-A **sources** but no prebuilt `.osdi` binaries. A freshly-unpacked
PDK therefore has no `libs.tech/ngspice/osdi/` directory at all, and every
MOS and every resistor in `design/netlist/*.spice` fails to simulate. Only
the HBT family (`npn13G2`, a native VBIC level=9 model card) works without
this step.

**Cold-start setup — one command:**

```bash
export PDK_ROOT=/path/to/ihp-open-pdk   # parent dir containing ihp-sg13g2/
export PDK=ihp-sg13g2
sim/tools/build-osdi.sh                 # fetch pinned compiler, build models
sim/tools/build-osdi.sh --check         # verify only (models present + loadable)
```

`build-osdi.sh` is idempotent: it exits early if the models already build
and load, re-downloads nothing it has cached under
`~/.cache/sg13g2-bandgap` (override with `SG13G2_TOOLS_CACHE`), and writes
its output to `$PDK_ROOT/$PDK/libs.tech/ngspice/osdi/` — the location the
PDK's own `.spiceinit` and `install.py` use. Nothing it produces is
committed to this repo: `.osdi` files are platform-specific native shared
libraries, so they are *built*, never *vendored*, here. `sim/env.sh`
exports `SG13G2_OSDI_DIR` and warns when the models are missing, and each
`run_*.sh` preflights with `build-osdi.sh --check` before claiming a
result.

### The approach, and why the alternatives were rejected

**Chosen: compile the PDK's own Verilog-A sources with a checksum-pinned
prebuilt OpenVAF-Reloaded (`openvaf-r` `v24.0.1mob`).**

- The compact-model *code* that reaches the simulator is the PDK's own,
  byte for byte, from the tarball already `sha256`-pinned in `pdk.json`.
  The only third-party binary in the chain is the **compiler**, pinned by
  `sha256` against GitHub's own published release digest and re-verified on
  every run (`build-osdi.sh` deletes the download and exits non-zero on a
  mismatch, rather than compiling with an unverified toolchain).
- `openvaf-r` is not an arbitrary third-party pick: the PDK's own
  `libs.tech/verilog-a/openvaf-compile-va.sh` and
  `libs.tech/ngspice/install.py` both look for `openvaf-r` **first** and
  fall back to `openvaf` only if it is absent. This build uses the same
  flags (`-D__NGSPICE__`) and the same four-model list those scripts use,
  so what lands in `osdi/` is what the PDK intends ngspice to load.

**Rejected — build upstream OpenVAF 23.5.0 from source** (the version the
PDK's `versions.txt` names). That release ships zero binary assets
(re-verified 2026-08-21 via the GitHub releases API) and its last upstream
push was 2024-08; building it requires a patched LLVM of a specific major
version, which is a much larger and far less reproducible cold-start
dependency than a checksummed 60 MB compiler archive — and it would still
produce the *same* models from the *same* PDK sources. The reproducibility
this repo needs is "a cold-start agent gets identical `.osdi` behavior from
one documented command", which the pinned-compiler path satisfies with
strictly fewer moving parts.

**Rejected — vendor prebuilt `.osdi` binaries** (from a third party, or by
committing this machine's build). This is the supply-chain-worst option and
the one this repo should never take: a `.osdi` is an opaque native shared
library that ngspice `dlopen`s, so a subtly-wrong or hostile model would
pass every testbench here *looking* correct, and the evidence records would
silently inherit it. They are also per-OS/per-arch, so a committed binary
would be dead weight for most contributors. Building from the PDK's
auditable Verilog-A source keeps the model text reviewable.

### Verified, not asserted

The build is **deterministic**, checked by wiping both the compiler cache
and the output directory and rebuilding cold: the four `.osdi` files came
back byte-for-byte identical. On `macos-aarch64` with
`openvaf-r v24.0.1mob` against IHP-Open-PDK `v0.3.0` (2026-08-21) the
`sha256` sums were:

```
e91a2addddaf967874049d6e9c118be0da1c84e3ec88da669d78c1f84bc2df31  psp103.osdi
aee0280b0de1cb6dbb06b183f5868931a86b5278b5b88f70dd5d3da4e966f2f5  psp103_nqs.osdi
8e78a6d4af23fa978df660a40fe585bc1caf38fd36e6b25aea55795c5a4535dd  r3_cmc.osdi
ac2b43d50c720a1b060f5d4b11de0f00ff539fa433ca481fe9ec61c8bd0667d4  mosvar.osdi
```

Those sums are a convenience for confirming you built the same thing on the
same platform — they are **not** a portability claim: a different OS/arch
(or a different compiler pin) will legitimately produce different bytes,
which is exactly why the binaries are rebuilt rather than committed.

`sim/tools/build-osdi.sh --check` runs a real `ngspice -b` batch that
instantiates `sg13_hv_pmos`, `sg13_hv_nmos` and `rppd` against the PDK's
own `cornerMOShv.lib`/`cornerRES.lib` sections and fails loudly on
`Unable to find definition of model`, `Unknown model type`, or a missing
operating point. Both testbenches below run real OSDI-backed MOS and
resistor devices across the full PVT grid — see their records for the
evidence.

### Platform note (macOS, arm64)

The published OpenVAF-Reloaded macOS bundles carry a code signature that no
longer matches their own bytes (`codesign -v lib/libLLVM.dylib` →
`invalid signature (code or signature have been modified)`), so macOS
`SIGKILL`s `openvaf-r` the instant `dyld` maps the library — observed as a
silent exit `137` with no output whatsoever, which is easy to misread as
"the binary is broken". `build-osdi.sh` re-signs the bundled dylibs ad-hoc
(`codesign --force --sign -`) after the `sha256` check passes, which is
what makes the compiler runnable. This is a note for the next agent who
hits exit 137, not a security exception: the bytes are verified *before*
they are re-sealed.

This whole area is a genuine PDK-tooling gap, not a `klt`/`klayout-tools`
gap — `klt` resolves PDK *paths*; it does not compile or vendor simulator
device models. Per `CLAUDE.md`'s friction protocol, that means it belongs
here (issue #22), not on the `klayout-tools` tracker, which is exactly
where `design/README.md` already placed it.

### Platform note (linux, x86_64)

Verified working for the first time in issue #14, with a similar but
distinct fix needed: the pinned `openvaf-r-v24.0.1mob-linux-x86_64` release
ships `lib/libLLVM.so.21.1` as a **dangling symlink** to
`../../x86_64-linux-gnu/libLLVM.so.21.1` — unlike the macOS bundle (which
ships the real `dylib`), the Linux release assumes the *host* provides a
system-installed LLVM 21, which no current Ubuntu LTS ships as a package
(24.04/noble tops out at `libllvm20`).

As of [issue #31](https://github.com/2AMLogic/sg13g2-bandgap/issues/31),
`build-osdi.sh` handles this automatically — no manual pre-step required.
On `Linux/x86_64` it fetches and sha256-verifies the real
`libLLVM.so.21.1` from the official LLVM apt repository's `libllvm21`
package for `noble` (the same fetch-and-verify pattern already used for the
`openvaf-r` compiler tarball), unpacks it unprivileged with `dpkg-deb -x`
(no root or system install needed), and points `LD_LIBRARY_PATH` at it for
its own `openvaf-r` invocations only. The pin (package URL, sha256,
release codename) is embedded in `build-osdi.sh` itself, alongside the
`openvaf-r` asset pins; `sim/tools/build-osdi.sh --print-pins` prints them
as JSON. If the extracted library is absent from the cache and `dpkg-deb`
is missing from `PATH`, install the package that provides `dpkg-deb`
(`dpkg` on Debian/Ubuntu), then rerun `sim/tools/build-osdi.sh`.
