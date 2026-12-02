#!/usr/bin/env python3
"""Evidence-format and freshness checker for sg13g2-bandgap.

    python3 .github/scripts/check_evidence_formats.py
    python3 .github/scripts/check_evidence_formats.py --require-append-only

`sim/README.md` (evidence-record convention) and `layout/README.md` (DRC/LVS/PEX
reports) are the authoritative conventions; this script is their enforcement. It
is deliberately independent of the code that *writes* evidence (each
experiment's `run_pvt_sweep.sh`, and `klt` itself) — a checker that reused the
producer's own rendering could not notice the producer drifting away from the
convention.

Stdlib only, no venv, no PDK, no `klt`, no ngspice: this runs on a bare runner in
seconds and never mints evidence (per `CLAUDE.md`, `sim/` results are deliberate,
append-only evidence — CI checks their *shape*, it does not produce them).

What is checked
---------------

**A. `sim/<slug>/` experiment structure** — a `README.md` (the documented
cold-start invocation), at least one `run_*.sh`, and a `testbench/` holding at
least one netlist or template.

**B. `sim/<slug>/records/<record-id>.md` + `.csv`** —

- the filename is a well-formed `<YYYYMMDD>-<HHMMSS>-<short-sha>`, the `.csv`
  sibling exists, and the `# Record <record-id>` heading repeats it exactly;
- the required record fields are present and non-empty (`REQUIRED_FIELDS`), plus
  at least one netlist-provenance field (`Netlist provenance` or `Devices`);
- the `Timestamp / author` field carries a UTC ISO-8601 timestamp;
- `netlist-snapshots/<record-id>/` and `corners/<record-id>/` exist and are
  non-empty, and every per-point filename in them parses under the corner-id
  grammar in `sim/README.md` (`<process>_<temp>c_<supply>v`). A record minted
  after DR-0015 (issue #379) instead has `manifests/artifacts/<slug>-<record-id>
  .manifest.json` naming those same logs and snapshots in the artifact store,
  and must **not** also commit them; the grammar and the three-view agreement
  below are then checked against the manifest's names;
- **the three per-point views agree**: the set of corner ids named by the raw
  logs, by the netlist snapshots, and by the CSV's own
  `corner_label`/`temp_c`/`vdd_v` columns are identical — a record cannot claim
  a PVT point it has no netlist or no log for, and cannot silently drop one;
- **the headline matches the data**: `- **Result**: N/M points PASS` is checked
  against the CSV, where `M` is the row count and `N` the number of rows whose
  `status` column reads `PASS`. This is the anti-overclaim check — a record
  cannot say 45/45 while its own parsed data says otherwise.

**C. `layout/<cell>/` DRC/LVS/extract/PEX/ERC reports** — each report parses, carries
`schema_version` / `status` / `provenance.deck.content_hash` / `klt_version`,
uses a known status vocabulary, is internally consistent (a `clean` DRC has zero
violations; a `match` LVS has zero mismatches), and — for DRC — enumerates its
deck coverage gaps, which the evidence ladder requires to travel with the
verdict rather than be dropped from it. ERC reports (`erc_report.json`, `klt
erc` — which applies no deck and pins its rule source by the spec file's own
content hash instead) swap the deck hash for a spec hash and are consistency
checked on their own two status fields (`status`, the antenna roll-up, and
`erc_status`, the connectivity roll-up T1 item 11 actually grades).

**D. Freshness ("staleness is failure")** — every report records the sha256 of
the input it was produced from. Those recorded hashes are re-derived from the
committed files and must match: a report produced against a superseded GDS (or a
PEX netlist that no longer matches its own report) is stale evidence, and stale
evidence fails. Known-stale reports may be waived only through
`layout/evidence-freshness-waivers.json`, which requires a tracking issue and
records the exact stale hash — so a waiver **self-expires**: once the evidence is
regenerated the recorded hash no longer matches and the checker fails until the
waiver is deleted.

**D2. `sim/` DUT freshness** — the same rule, applied to simulation evidence. A
record has no recorded input hash, but it ships something better: the per-point
netlist snapshots it actually simulated. So each experiment's **newest** record
is compared, device by device, against the committed `design/**` netlist that
record names as its own provenance — a measurement produced against a
superseded DUT is stale evidence no matter how honest its prose. Only models
and parameters are compared, never node names (a testbench legitimately rewires
the DUT's ports), and a netlist that merely *adds* parameters still matches (a
PEX-sourced device carries `as`/`ad`/`ps`/`pd` the schematic does not).
A **mask option** is resolved before the compare rather than compared: the
behavioural `RS<bit>` strap cards and the subcircuit call that select the trim
ladder's drawn code model a metal option, not silicon, so no extracted netlist
can hold them — they are excluded from the DUT signature while the ladder's own
255 units stay in it. That is the same convention
`layout/lvs_reference.py`'s `convert_with_metal_options` already applies to the
LVS reference, and it means *which* code is realised is guarded by LVS rather
than here; see the "mask-option resolution" comment block beside
`resolve_mask_options` (issue #275).
Known-stale records are waived through `sim/evidence-freshness-waivers.json`,
which self-expires twice over: the recorded signature stops matching once the
record is re-run, and the waiver stops matching anything once a newer record is
appended.

**E. Append-only evidence** — nothing under `sim/*/records/`,
`sim/*/netlist-snapshots/` or `sim/*/corners/` may be modified or deleted
relative to the merge base. A correction is a new `<record-id>`, never an edit.

**F. Assembly-top leaf binding** — each top's `generate.py` does not redraw
its leaves: it `layout.read()`s the committed leaf GDS files and instances
them, so a top regenerated after an edited leaf silently stops matching its
own leaves while every report beside it stays fresh (found live in #573's
control experiment; issue #588). Each assembly generator therefore writes a
`leaf_inputs.json` sidecar beside its GDS recording the sha256 of every leaf
GDS it read, and this check re-derives each one. It fails when a leaf's hash
differs, when a listed leaf is missing, and when a top GDS has no sidecar at
all. Stale leaves are waived through the same
`layout/evidence-freshness-waivers.json` mechanism as section D (and
self-expire the same way). Deliberate limit, stated rather than hidden: the
sidecar binds the *leaves* only — a top whose own inter-cell routing has
drifted from its generator source is still caught only by re-running the
byte-deterministic generator, which CI does not do (`hygiene` stays
stdlib-only and klayout-free). A cell counts as an assembly top when its
`generate.py` calls `write_leaf_inputs_sidecar` (the hook in
`layout/_klayout_builder_base.py`), so a future assembly opts in by using the
same helper.

What is deliberately *not* checked: the prose inside a record field (a record is
a human/agent-written argument, not a form), and the pass/fail *verdict* of the
DRC/LVS reports. This repo's LVS legitimately reads `mismatch` today for reasons
documented in `layout/README.md`; CI's job is to keep that verdict honest and
fresh, not to demand a verdict the deck cannot yet produce.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

from _ci_common import Report, git_out
from _evidence_layout import check_layout
from _evidence_sim_freshness import check_sim_freshness, dut_signature, sha256_text, spice_instances
from _evidence_waivers import MANIFEST_DIR, RECORDS_DIR, SNAPSHOT_DIR

# Re-exported: callers and tests reach these as attributes of this module.
__all__ = [
    "check_layout",
    "check_sim_freshness",
    "dut_signature",
    "sha256_text",
    "spice_instances",
    "SNAPSHOT_DIR",
]

# --- sim/ convention constants (sim/README.md) -------------------------------

CORNERS_DIR = "corners"
#: DR-0015 date (`YYYYMMDD`). A record id on or after it must be a stored
#: record: the legacy committed-`corners/` shape may not mint new records.
ARTIFACT_STORE_CUTOFF = "20261023"

#: `<YYYYMMDD>-<HHMMSS>-<short-git-sha>`, e.g. `20260821-115433-5f66bd5`.
RECORD_ID_RE = re.compile(r"^(?P<date>\d{8})-(?P<time>\d{6})-(?P<sha>[0-9a-f]{7,40})$")

#: A top-level record field: `- **Name**: value`. Indented bullets continue the
#: field above rather than opening a new one.
FIELD_RE = re.compile(r"^- \*\*(?P<name>[^*]+?)\*\*:(?P<value>.*)$")

#: Present in every record committed to this repo, and required by
#: `sim/README.md`'s "Summary record format".
REQUIRED_FIELDS: tuple[str, ...] = (
    "Experiment",
    "Claim",
    "PDK",
    "ngspice",
    "Corner matrix run",
    "Result",
    "Links",
    "Timestamp / author",
)

#: At least one of these must be present: pre-layout records name the schematic
#: netlist they ran ("Netlist provenance"); the PEX records carry the same
#: provenance per device, under "Devices", because each device has a different
#: source (extracted vs. spliced-in schematic).
PROVENANCE_FIELDS: tuple[str, ...] = ("Netlist provenance", "Devices")

#: `- **Result**: 45/45 points PASS (...)`.
RESULT_RE = re.compile(r"^\s*(?P<passed>\d+)\s*/\s*(?P<total>\d+)\s+points?\s+PASS\b")

#: A UTC ISO-8601 instant, e.g. `2026-08-21T23:13:09Z`.
TIMESTAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")

# corner-id grammar: `<process>_<temp>c_<supply>v`, split on the last two
# underscores so `<process>` may itself carry an underscore-joined family
# prefix. SG13G2 ships per-device-family corner files with their own section
# vocabularies, so the process token vocabulary is deliberately open.
PROCESS_TOKEN_RE = re.compile(r"^[a-z][a-z0-9_]*$")
TEMP_TOKEN_RE = re.compile(r"^-?\d+(?:\.\d+)?c$")
SUPPLY_TOKEN_RE = re.compile(r"^\d+(?:\.\d+)?v$")

CSV_REQUIRED_COLUMNS: tuple[str, ...] = ("corner_label", "temp_c", "vdd_v", "status")
CSV_STATUS_VALUES = frozenset({"PASS", "FAIL"})

# --- append-only constants ---------------------------------------------------

APPEND_ONLY_RE = re.compile(
    r"^sim/[^/]+/(?:%s)/" % "|".join(re.escape(d) for d in (RECORDS_DIR, SNAPSHOT_DIR, CORNERS_DIR))
)


def parse_corner_id(corner_id: str) -> str | None:
    """Return an error message if `corner_id` violates the grammar, else None."""
    parts = corner_id.rsplit("_", 2)
    if len(parts) != 3:
        return "expected <process>_<temp>c_<supply>v"
    process, temp, supply = parts
    if not PROCESS_TOKEN_RE.match(process):
        return f"process token {process!r} is not lowercase alphanumeric"
    if not TEMP_TOKEN_RE.match(temp):
        return f"temperature token {temp!r} is not <number>c"
    if not SUPPLY_TOKEN_RE.match(supply):
        return f"supply token {supply!r} is not <number>v"
    return None


def parse_fields(text: str) -> dict[str, str]:
    """Read the `- **Name**: value` fields of a record, joining continuations."""
    fields: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        match = FIELD_RE.match(line)
        if match:
            current = match.group("name").strip()
            fields.setdefault(current, []).append(match.group("value").strip())
        elif current is not None and line.startswith("  "):
            fields[current].append(line.strip())
        elif not line.strip():
            continue
        else:
            current = None
    return {name: " ".join(v for v in values if v).strip() for name, values in fields.items()}


def corner_ids_from_csv(csv_path: Path, report: Report) -> tuple[list[str], int, int] | None:
    """Return (corner ids, pass count, row count) parsed from a record CSV."""
    with csv_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        report.fail(csv_path, "no data rows — a record must carry its parsed per-point data")
        return None
    missing = [c for c in CSV_REQUIRED_COLUMNS if c not in (rows[0].keys())]
    if missing:
        report.fail(csv_path, f"missing required column(s): {', '.join(missing)}")
        return None

    corner_ids: list[str] = []
    passed = 0
    for index, row in enumerate(rows, start=2):  # line 1 is the header
        status = (row["status"] or "").strip()
        if status not in CSV_STATUS_VALUES:
            report.fail(csv_path, f"line {index}: status {status!r} is not one of PASS/FAIL")
        if status == "PASS":
            passed += 1
        corner_ids.append(
            "{label}_{temp}c_{vdd}v".format(
                label=(row["corner_label"] or "").strip(),
                temp=(row["temp_c"] or "").strip(),
                vdd=(row["vdd_v"] or "").strip(),
            )
        )
    return corner_ids, passed, len(rows)


def stored_point_ids(
    manifest: Path, exp_prefix: str, record_id: str, report: Report
) -> tuple[set[str], set[str]]:
    """Corner ids of the logs and snapshots a stored record's manifest names."""
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        entries = data["entries"]
        names = [e["name"] for e in entries]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        report.fail(manifest, f"is not a readable artifact manifest: {exc!r}")
        return set(), set()
    ids: dict[str, set[str]] = {"log": set(), "spice": set()}
    for kind, sub in (("log", CORNERS_DIR), ("spice", SNAPSHOT_DIR)):
        prefix = f"{exp_prefix}/{sub}/{record_id}/"
        suffix = f".{kind}"
        for name in names:
            if isinstance(name, str) and name.startswith(prefix) and name.endswith(suffix):
                stem = name[len(prefix):-len(suffix)]
                problem = parse_corner_id(stem)
                if problem:
                    report.fail(manifest, f"{name}: corner id does not parse: {problem}")
                else:
                    ids[kind].add(stem)
        if not ids[kind]:
            what = "raw simulator logs" if kind == "log" else "netlist snapshots"
            report.fail(manifest, f"names no {what} under {prefix} -- a record must ship its {what}")
    return ids["log"], ids["spice"]


def legacy_point_ids(
    record_md: Path, corners_dir: Path, snapshots_dir: Path, report: Report
) -> tuple[set[str], set[str]]:
    """Corner ids of the committed logs and snapshots of a pre-DR-0015 record."""
    snapshot_ids: set[str] = set()
    log_ids: set[str] = set()
    if not corners_dir.is_dir():
        report.fail(record_md, f"no raw per-point logs at {corners_dir} (and no artifact manifest)")
    else:
        logs = sorted(corners_dir.glob("*.log"))
        if not logs:
            report.fail(corners_dir, "holds no *.log — a record must ship its raw simulator output")
        for log in logs:
            problem = parse_corner_id(log.stem)
            if problem:
                report.fail(log, f"corner id does not parse: {problem}")
            else:
                log_ids.add(log.stem)

    if not snapshots_dir.is_dir():
        report.fail(record_md, f"no per-point netlist snapshots at {snapshots_dir}")
    else:
        snapshots = sorted(snapshots_dir.glob("*.spice"))
        if not snapshots:
            report.fail(snapshots_dir, "holds no *.spice netlist snapshots")
        for snapshot in snapshots:
            problem = parse_corner_id(snapshot.stem)
            if problem:
                report.fail(snapshot, f"corner id does not parse: {problem}")
            else:
                snapshot_ids.add(snapshot.stem)
    return log_ids, snapshot_ids


def check_record(record_md: Path, experiment: Path, report: Report) -> None:
    record_id = record_md.stem
    report.checked += 1

    if not RECORD_ID_RE.match(record_id):
        report.fail(record_md, "filename is not a <YYYYMMDD>-<HHMMSS>-<short-sha> record id")
        return

    csv_path = record_md.with_suffix(".csv")
    if not csv_path.is_file():
        report.fail(record_md, f"no machine-readable sibling {csv_path.name}")

    text = record_md.read_text(encoding="utf-8")
    heading = text.splitlines()[0].strip() if text.strip() else ""
    if heading != f"# Record {record_id}":
        report.fail(record_md, f"first heading is {heading!r}, expected '# Record {record_id}'")

    fields = parse_fields(text)
    for name in REQUIRED_FIELDS:
        if name not in fields:
            report.fail(record_md, f"missing required field '- **{name}**:'")
        elif not fields[name]:
            report.fail(record_md, f"field '- **{name}**:' is empty")
    if not any(name in fields and fields[name] for name in PROVENANCE_FIELDS):
        report.fail(
            record_md,
            "no netlist-provenance field — needs one of: "
            + ", ".join(f"'- **{n}**:'" for n in PROVENANCE_FIELDS),
        )

    stamp = fields.get("Timestamp / author", "")
    if stamp and not TIMESTAMP_RE.search(stamp):
        report.fail(record_md, "'Timestamp / author' carries no UTC ISO-8601 instant (…Z)")

    snapshots_dir = experiment / SNAPSHOT_DIR / record_id
    corners_dir = experiment / CORNERS_DIR / record_id
    snapshot_ids: set[str] = set()
    log_ids: set[str] = set()

    manifest_md = experiment.parents[1] / MANIFEST_DIR / f"{experiment.name}-{record_id}.manifest.json"
    if manifest_md.is_file():
        # Stored record (DR-0015): the raw outputs live in the artifact store and
        # the manifest names them. A record is stored XOR legacy -- committed
        # bytes beside a manifest are the fallback that DR-0015 forbids.
        for committed in (corners_dir, snapshots_dir):
            if committed.exists():
                report.fail(
                    committed,
                    f"is committed beside its artifact manifest {manifest_md.name}; "
                    "a stored record's raw outputs must not also be in git",
                )
        log_ids, snapshot_ids = stored_point_ids(
            manifest_md, f"sim/{experiment.name}", record_id, report
        )
    else:
        if record_id[:8] >= ARTIFACT_STORE_CUTOFF:
            report.fail(
                record_md,
                f"record id dates from {ARTIFACT_STORE_CUTOFF} or later but has no artifact "
                f"manifest {manifest_md.name}; DR-0015 retired committed corners/ evidence "
                "for new records -- mint it with run_klt_sim.sh, not a legacy "
                "run_pvt_sweep.sh runner",
            )
        log_ids, snapshot_ids = legacy_point_ids(
            record_md, corners_dir, snapshots_dir, report
        )

    if log_ids and snapshot_ids and log_ids != snapshot_ids:
        _report_set_difference(report, record_md, "raw logs", log_ids, "netlist snapshots", snapshot_ids)

    if not csv_path.is_file():
        return
    parsed = corner_ids_from_csv(csv_path, report)
    if parsed is None:
        return
    csv_ids, passed, total = parsed

    duplicates = sorted({cid for cid in csv_ids if csv_ids.count(cid) > 1})
    if duplicates:
        report.fail(csv_path, f"duplicate corner id(s): {', '.join(duplicates)}")

    if log_ids and set(csv_ids) != log_ids:
        _report_set_difference(report, csv_path, "CSV rows", set(csv_ids), "raw logs", log_ids)

    result = fields.get("Result", "")
    match = RESULT_RE.match(result)
    if not match:
        report.fail(record_md, "'Result' does not start with '<passed>/<total> points PASS'")
        return
    claimed_pass = int(match.group("passed"))
    claimed_total = int(match.group("total"))
    if claimed_total != total:
        report.fail(
            record_md,
            f"'Result' claims {claimed_total} points but {csv_path.name} has {total} data rows",
        )
    if claimed_pass != passed:
        report.fail(
            record_md,
            f"'Result' claims {claimed_pass} PASS but {csv_path.name} has {passed} PASS row(s)",
        )


def _report_set_difference(
    report: Report, where: Path, left_name: str, left: set[str], right_name: str, right: set[str]
) -> None:
    only_left = sorted(left - right)
    only_right = sorted(right - left)
    detail = []
    if only_left:
        detail.append(f"only in {left_name}: {', '.join(only_left)}")
    if only_right:
        detail.append(f"only in {right_name}: {', '.join(only_right)}")
    report.fail(where, f"{left_name} and {right_name} disagree on PVT points — " + "; ".join(detail))


def check_sim_index(root: Path, report: Report) -> None:
    """Every sim/<dir>/ must be named in sim/README.md (issue #341)."""
    readme = root / "sim" / "README.md"
    if not readme.is_file():
        report.fail(readme, "missing — sim/README.md is the index of experiments")
        return
    text = readme.read_text(encoding="utf-8")
    for directory in sorted(p for p in (root / "sim").iterdir() if p.is_dir()):
        # Name-boundary match so `closed-loop-vref-pvt` is not satisfied by
        # `closed-loop-vref-pvt-pex`.
        if not re.search(rf"(?<![\w-]){re.escape(directory.name)}(?![\w-])", text):
            report.fail(
                directory.relative_to(root),
                "is not mentioned in sim/README.md — add it to the index of experiments",
            )


def check_sim(root: Path, report: Report) -> None:
    sim = root / "sim"
    if not sim.is_dir():
        report.fail(sim, "missing — sim/ is where this repo's evidence lives")
        return

    pdk_json = sim / "pdk.json"
    if not pdk_json.is_file():
        report.fail(pdk_json, "missing — every record must trace to a pinned PDK revision")
    else:
        try:
            pinned = json.loads(pdk_json.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            report.fail(pdk_json, f"is not valid JSON: {exc}")
        else:
            for key in ("source", "release_tag", "tarball_sha256"):
                if not pinned.get(key):
                    report.fail(pdk_json, f"missing or empty pin field {key!r}")

    check_sim_index(root, report)

    experiments = sorted(p for p in sim.iterdir() if p.is_dir() and (p / RECORDS_DIR).is_dir())
    if not experiments:
        report.fail(sim, "no experiment directory holds a records/ tree")
        return

    for experiment in experiments:
        rel = experiment.relative_to(root)
        if not (experiment / "README.md").is_file():
            report.fail(rel, "no README.md — an experiment must document its cold-start invocation")
        if not sorted(experiment.glob("run_*.sh")):
            report.fail(rel, "no run_*.sh cold-start entry point")
        testbench = experiment / "testbench"
        if not testbench.is_dir() or not any(testbench.iterdir()):
            report.fail(rel, "no testbench/ holding the netlist or generation template")

        records = sorted((experiment / RECORDS_DIR).glob("*.md"))
        if not records:
            report.fail(rel / RECORDS_DIR, "holds no *.md evidence records")
        for record_md in records:
            check_record(record_md, experiment, report)


# --- append-only -------------------------------------------------------------


def check_append_only(root: Path, base_ref: str, required: bool, report: Report) -> None:
    code, _ = git_out(root, "rev-parse", "--git-dir")
    if code != 0:
        message = "not a git checkout — append-only evidence check cannot run"
        report.fail("append-only", message) if required else report.note(f"SKIP: {message}")
        return

    code, base = git_out(root, "merge-base", base_ref, "HEAD")
    if code != 0 or not base:
        message = f"no merge base with {base_ref} — append-only evidence check cannot run"
        report.fail("append-only", message) if required else report.note(f"SKIP: {message}")
        return

    code, out = git_out(root, "diff", "--name-status", "--diff-filter=MDR", f"{base}...HEAD")
    if code != 0:
        message = f"git diff against {base[:12]} failed"
        report.fail("append-only", message) if required else report.note(f"SKIP: {message}")
        return

    offenders = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status, path = parts[0], parts[1]
        if APPEND_ONLY_RE.match(path):
            offenders.append(f"{status} {path}")
    for offender in sorted(offenders):
        report.fail(
            offender.split(" ", 1)[1],
            "committed evidence was modified or deleted relative to "
            f"{base_ref} ({offender.split(' ', 1)[0]}) — sim/ evidence is append-only; "
            "mint a new <record-id> instead",
        )
    if not offenders:
        report.note(f"append-only: no committed evidence changed since {base[:12]}")


# --- entry point -------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=None, help="repo root (default: this script's repo)")
    parser.add_argument("--base-ref", default="origin/main", help="append-only comparison base")
    parser.add_argument(
        "--require-append-only",
        action="store_true",
        help="fail (rather than skip) when the merge base cannot be resolved",
    )
    parser.add_argument("--skip-append-only", action="store_true", help="skip the git-based check")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[2]
    report = Report()

    check_sim(root, report)
    check_sim_freshness(root, report)
    check_layout(root, report)
    if not args.skip_append_only:
        check_append_only(root, args.base_ref, args.require_append_only, report)

    return report.finish(
        "evidence-format",
        f"OK: {report.checked} evidence artifact(s) checked under {root}",
    )


if __name__ == "__main__":
    raise SystemExit(main())
