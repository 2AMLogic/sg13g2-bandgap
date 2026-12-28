#!/usr/bin/env python3
"""Turn a `klt sim` corner-sweep report into this repo's evidence records.

Issue #275. `klt sim` is the corner-grid harness this repo is moving to (see
`sim/harness/README.md` for the decision and the batch-fleet status); its JSON
report is a *response document*, not evidence in this repo's sense. This
module is the adapter between the two, and it is deliberately generic over
experiments: every one of the 23 `sim/*` experiments emits the same
append-only quadruple, so there is exactly one translation to write.

    klt sim report.json                 ->  sim/<exp>/records/<id>.csv
    + per-corner artifacts/             ->  sim/<exp>/records/<id>.md
                                            manifests/artifacts/<exp>-<id>.manifest.json
                                            (bytes in the artifact store, not in git:
                                            sim/<exp>/corners/<id>/<pt>.log
                                            sim/<exp>/netlist-snapshots/<id>/<pt>.spice)

Issue #379: the raw logs and netlist snapshots of a *new* run are stored with
`klt artifact put` (`evidence_store.py`); git keeps the manifest, the CSV and
the Markdown record, whose "Stored evidence" field lists each object's name,
size and sha256. The writer fails closed -- no broker, no `klt artifact put`
or an unreachable broker exits nonzero having written nothing under `sim/` or
`manifests/` -- and has no option that commits the bytes instead. Records
minted before #379 keep their committed `corners/` and `netlist-snapshots/`
trees (DR-0015; history is not rewritten).

Three things the translation is not allowed to fudge, because
`.github/scripts/check_evidence_formats.py` checks all three (see
`sim/README.md` § "Summary record format"):

1. **The corner id.** `klt sim` names a point `typ/3.300V/27C`; this repo's
   grammar is `<process>_<temp>c_<supply>v` (`typ_27c_3.30v`), and the
   supply/temperature spellings must match the CSV's own `vdd_v`/`temp_c`
   cells exactly or check C fails on a set difference. :func:`corner_id`
   derives all three from one place.

2. **The netlist snapshot must be self-contained.** The deck `klt sim`
   generates (`corner.cir`) only `.include`s the netlist body, so the
   snapshot it would copy verbatim holds *no device instances at all* -- the
   D2 freshness rule parses the snapshot's own text for the DUT's devices and
   would report "snapshots inline none of its instances", silently
   downgrading a hard freshness check to a note. :func:`inline_deck` splices
   every local `.include`/`.lib` into the snapshot, recursively, so the
   committed artifact is the full deck that ran.

3. **PDK references in snapshots are portable.** The same
   `inline_deck` rewrites PDK model paths on `.include`, `.lib` and
   `pre_osdi` cards to the `${PDK_ROOT}`-relative form used by `sim/env.sh`.
   (`klt sim`'s own report does this for its `environment.models_lib` field
   too -- klayout-tools #1261/#1274, the same concern.)

Everything *narrative* in a record -- the Claim, the Devices/provenance
paragraph, the corner-matrix sentence -- is per-experiment prose and comes
from a spec JSON next to the experiment, never from this module. The adapter
owns the mechanics and the parts CI checks; the experiment owns its own
argument.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_store as es  # noqa: E402
import extraction_binding as xb  # noqa: E402
import merge_batch_shards as mbs  # noqa: E402

#: Relative-path forms `inline_deck` leaves alone: a model library under the
#: PDK is referenced, never inlined (it is megabytes, host-resolved, and
#: already pinned by identity in `sim/pdk.json` plus the report's own
#: `environment.models_lib_sha256`).
PDK_ROOT_PLACEHOLDER = "${PDK_ROOT}"

_INCLUDE_RE = re.compile(r'^\s*\.include\s+"?([^"\s]+)"?\s*$', re.IGNORECASE)
_LIB_RE = re.compile(r'^\s*\.lib\s+"?([^"\s]+)"?(?:\s+(\S+))?\s*$', re.IGNORECASE)
_PRE_OSDI_RE = re.compile(
    r"""^\s*pre_osdi\s+(?:"([^"]+)"|'([^']+)'|([^\s"']+))(?=\s|$)""", re.IGNORECASE
)
_PDK_PLACEHOLDER_RE = re.compile(r"^\$(\{PDK_ROOT\}|PDK_ROOT)(/|$)")
_SECTION_RE = r'^\s*\.lib\s+{section}\s*$'
_ENDL_RE = r'^\s*\.endl(\s+{section})?\s*$'


def corner_id(corner: dict) -> tuple[str, str, str, str]:
    """`klt sim` corner -> (repo corner id, corner_label, temp_c, vdd_v).

    The three cell spellings are returned alongside the id so the CSV row and
    the `corners/`/`netlist-snapshots/` filenames are minted from one
    derivation -- check C compares the two sets and a drift between them is
    exactly the failure that would produce.
    """
    label = corner.get("process") or "nom"
    temp = corner.get("temperature_c")
    temp_cell = f"{temp:g}" if isinstance(temp, (int, float)) else str(temp)
    supplies = corner.get("supply_v") or {}
    if len(supplies) != 1:
        raise SystemExit(
            "klt_sim_evidence.py: this repo's corner-id grammar carries exactly one "
            f"supply token, but corner {corner.get('corner_id')!r} sweeps "
            f"{len(supplies)} rail(s): {sorted(supplies)}"
        )
    vdd_cell = f"{next(iter(supplies.values())):.2f}"
    return f"{label}_{temp_cell}c_{vdd_cell}v", label, temp_cell, vdd_cell


def _pdk_relative(path: str, pdk_root: str | None) -> str:
    if pdk_root and os.path.isabs(path):
        try:
            rel = os.path.relpath(path, pdk_root)
        except ValueError:
            return path
        if not rel.startswith(os.pardir):
            return f"{PDK_ROOT_PLACEHOLDER}/{rel}"
    return path


def _is_pdk_ref(raw_path: str, target: Path | None, pdk_root: str | None) -> bool:
    """True for the external PDK reference forms `inline_deck` permits.

    Exactly two forms are recognised (issue #333); every other path must
    resolve to a readable local file or the snapshot is refused:

    * a literal `${PDK_ROOT}` / `$PDK_ROOT` prefix (an already-relocatable
      card, e.g. from a re-processed deck), and
    * a path that resolves under the configured `pdk_root` (the form `klt`
      and `fixup_batch_report.py` emit after repointing `/opt/pdk`).
    """
    if _PDK_PLACEHOLDER_RE.match(raw_path):
        return True
    return bool(
        pdk_root and target and str(target).startswith(os.path.abspath(pdk_root) + os.sep)
    )


def _chain(seen: tuple[Path, ...], extra: str | None = None) -> str:
    parts = [str(p) for p in seen]
    if extra:
        parts.append(extra)
    return " -> ".join(parts)


def _read_lines(path: Path, seen: tuple[Path, ...]) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(
            f"klt_sim_evidence.py: unreadable deck/include {path} "
            f"(chain: {_chain(seen)}): {exc}"
        ) from None


def inline_deck(
    deck_path: Path,
    pdk_root: str | None,
    *,
    _depth: int = 0,
    _seen: tuple[Path, ...] = (),
) -> list[str]:
    """Read a generated corner deck and return it with local includes spliced in.

    A `.include` of a local file is replaced by that file's own inlined text
    (recursively). A `.lib FILE SECTION` whose FILE is local is replaced by
    that section's *body*, whose own cards follow the same rules -- which is
    how the generated `.lib <bundle> typ` card becomes the three per-family
    PDK `.lib` cards the equivalent `run_pvt_sweep.sh` snapshot would have
    carried inline (see `klt_corner_bundle.py` for why the bundle exists).

    Only recognised PDK references (see :func:`_is_pdk_ref`) are kept as
    cards, with their path made `${PDK_ROOT}`-relative. Any other include
    that is missing, unreadable or part of an include cycle raises
    `SystemExit` naming the deck/include chain (issue #333): a snapshot with
    an unresolved local dependency would silently weaken the D2 freshness check.

    A `pre_osdi` card loads a binary model. Its path is made PDK-relative
    when it resolves under `pdk_root`. External overrides pass through verbatim.
    """
    if not _seen:
        _seen = (deck_path.resolve(),)
    return _process_lines(
        _read_lines(deck_path, _seen), deck_path.parent, pdk_root, _depth, _seen
    )


def _process_lines(
    lines: list[str],
    base: Path,
    pdk_root: str | None,
    depth: int,
    seen: tuple[Path, ...],
) -> list[str]:
    if depth > 8:
        raise SystemExit(
            f"klt_sim_evidence.py: include nesting too deep (chain: {_chain(seen)})"
        )
    out: list[str] = []
    for raw in lines:
        osdi = _PRE_OSDI_RE.match(raw)
        if osdi:
            # Each alternative captures just the path, leaving the surrounding card intact.
            start, end = osdi.span(osdi.lastindex)
            path = raw[start:end]
            if pdk_root and not _PDK_PLACEHOLDER_RE.match(path):
                root = Path(pdk_root).resolve()
                target = (base / path).resolve()
                if target.is_relative_to(root):
                    relative = target.relative_to(root)
                    raw = f"{raw[:start]}{PDK_ROOT_PLACEHOLDER}/{relative}{raw[end:]}"
            out.append(raw)
            continue

        inc = _INCLUDE_RE.match(raw)
        lib = None if inc else _LIB_RE.match(raw)
        target: Path | None = None
        raw_path = ""
        if inc:
            raw_path = inc.group(1)
        elif lib and lib.group(2):
            raw_path = lib.group(1)
        if raw_path:
            target = (base / raw_path).resolve()

        if target is None or _is_pdk_ref(raw_path, target, pdk_root):
            if inc:
                out.append(f'.include "{_pdk_relative(inc.group(1), pdk_root)}"')
            elif lib:
                section = f" {lib.group(2)}" if lib.group(2) else ""
                out.append(f'.lib "{_pdk_relative(lib.group(1), pdk_root)}"{section}')
            else:
                out.append(raw)
            continue

        if target in seen:
            raise SystemExit(
                "klt_sim_evidence.py: include cycle: " + _chain(seen, str(target))
            )
        if not target.is_file():
            raise SystemExit(
                f"klt_sim_evidence.py: unresolved include {raw_path!r} (not a recognised "
                f"PDK reference and no such local file {target}); chain: {_chain(seen)}"
            )
        sub = seen + (target,)
        if inc:
            out.append(f"* --- inlined .include {target.name} (klt_sim_evidence.py) ---")
            out.extend(
                _process_lines(_read_lines(target, sub), target.parent, pdk_root, depth + 1, sub)
            )
            out.append(f"* --- end {target.name} ---")
        else:
            section = lib.group(2)
            out.append(f"* --- inlined .lib {target.name} {section} (klt_sim_evidence.py) ---")
            out.extend(_lib_section_body(target, section, pdk_root, _depth=depth + 1, _seen=sub))
            out.append(f"* --- end {target.name} {section} ---")
    return out


def _lib_section_body(
    lib_path: Path,
    section: str,
    pdk_root: str | None,
    *,
    _depth: int,
    _seen: tuple[Path, ...],
) -> list[str]:
    start = re.compile(_SECTION_RE.format(section=re.escape(section)), re.IGNORECASE)
    end = re.compile(_ENDL_RE.format(section=re.escape(section)), re.IGNORECASE)
    lines = _read_lines(lib_path, _seen)
    inside = False
    body: list[str] = []
    for raw in lines:
        if not inside:
            if start.match(raw):
                inside = True
            continue
        if end.match(raw):
            break
        body.append(raw)
    if not inside:
        raise SystemExit(
            f"klt_sim_evidence.py: {lib_path} declares no `.lib {section}` section "
            f"(chain: {_chain(_seen)})"
        )
    # The section body may itself hold `.lib`/`.include` cards (the corner
    # bundle's whole purpose): resolve them under the same closure policy,
    # relative to the library file's directory.
    return _process_lines(body, lib_path.parent, pdk_root, _depth, _seen)


def record_id(repo_root: Path, stamp: str | None = None) -> str:
    import datetime

    sha = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    short = sha.stdout.strip() or "unknown"
    when = stamp or datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"{when}-{short}"


def measurement_names(report: dict) -> list[str]:
    """Measurement column order: the request's own order, not a set's."""
    names: list[str] = []
    for corner in report.get("corners", []):
        for entry in corner.get("measurements", []):
            if entry.get("name") not in names:
                names.append(entry["name"])
    return names


def corner_passed(corner: dict, required: list[str]) -> bool:
    """A point PASSes when `klt sim` graded it `pass` and every measurement
    this experiment's spec declares `pass_requires` actually came back.

    The second half mirrors what every `run_pvt_sweep.sh` already does by
    hand (`-n "${vref:-}" && …`): a corner whose solve "succeeded" but whose
    probed quantity is absent is not evidence for anything.
    """
    if corner.get("status") != "pass":
        return False
    got = {m["name"]: m.get("value") for m in corner.get("measurements", [])}
    return all(got.get(name) is not None for name in required)


def _cell(value: object) -> str:
    """One measurement cell: six significant figures, or the value verbatim.

    Every measurement a `klt sim` report carries is numeric, and six
    significant figures is this repo's committed-record convention for all of
    them. An enricher may also derive a *categorical* column, which has no
    such rendering: `sim/startup-time-to-release`'s `release_time_us` is a
    checkpoint in microseconds **or** the string `NOT_RELEASED`, and its
    `checkpoint_verdicts` is a `<N>u:<PASS|FAIL|MISSING>` trajectory -- both
    spellings the legacy `run_pvt_sweep.sh` CSV already used, so a reader
    comparing the two records sees the same vocabulary. A non-numeric value is
    written as its own text rather than crashing the mint (issue #468).
    """
    if value is None:
        return ""
    if isinstance(value, bool):  # a bool is an int in Python; it is not a measurement
        return str(value)
    if isinstance(value, (int, float)):
        return f"{value:.6e}"
    return str(value)


def build_csv(report: dict, spec: dict, names: list[str]) -> tuple[list[dict], int]:
    extra = spec.get("extra_columns") or {}
    rows: list[dict] = []
    passed = 0
    for corner in report.get("corners", []):
        _cid, label, temp_cell, vdd_cell = corner_id(corner)
        ok = corner_passed(corner, spec.get("pass_requires") or [])
        passed += int(ok)
        row = {
            "corner_label": label,
            **{col: values.get(label, "") for col, values in extra.items()},
            "temp_c": temp_cell,
            "vdd_v": vdd_cell,
            "status": "PASS" if ok else "FAIL",
        }
        got = {m["name"]: m.get("value") for m in corner.get("measurements", [])}
        for name in names:
            row[name] = _cell(got.get(name))
        rows.append(row)
    return rows, passed


def build_md(
    report: dict,
    spec: dict,
    rid: str,
    passed: int,
    total: int,
    failed: list[str],
    extraction: list[dict] | None = None,
    *,
    stored: str | None = None,
    manifest_rel: str | None = None,
    experiment_name: str = "<experiment>",
) -> str:
    import datetime

    env = report.get("environment") or {}
    provenance = report.get("provenance") or {}
    deck = provenance.get("deck") or {}
    # `environment.models_lib` is `{path, scope}` and `klt sim` deliberately
    # redacts `path` to null when the library sits outside the repo
    # (klayout-tools #1261/#1274 — an absolute path there would leak the
    # author's home directory into committed evidence). The generated corner
    # bundle always does sit outside the repo, so name it by the identity that
    # survives: `provenance.deck`'s name plus its content hash.
    models_lib = env.get("models_lib")
    models_path = models_lib.get("path") if isinstance(models_lib, dict) else models_lib
    models_desc = models_path or (
        f"`{deck.get('name')}` (outside the repo; `klt sim` redacts the path, so it is "
        "identified by content hash only — regenerate it with "
        "`sim/harness/klt_corner_bundle.py`)"
        if deck.get("name")
        else "not recorded"
    )
    # `backend` is not a field of the report, so it is never asserted here.
    # A remote/batch run leaves `environment.remote` behind; a local one leaves
    # nothing, which is reported as exactly that rather than guessed at.
    remote = env.get("remote")
    backend_desc = (
        f"dispatched off-host (`environment.remote`: {json.dumps(remote, sort_keys=True)})"
        if remote
        else "no off-host dispatch recorded in the report (`environment.remote` absent)"
    )
    lines = [f"# Record {rid}", ""]
    for field in ("Experiment", "Claim"):
        lines.append(f"- **{field}**: {spec[field]}")
    for field in ("Variant", "Devices", "Netlist provenance", "Nodeset seed provenance"):
        if spec.get(field):
            lines.append(f"- **{field}**: {spec[field]}")
    lines.append(f"- **PDK**: {spec['PDK']}")
    lines.append(
        "- **Harness**: `klt sim` corner matrix (not a `run_pvt_sweep.sh` shell"
        f" loop) -- request `{spec['request']}`, adapted to this record by"
        " `sim/harness/klt_sim_evidence.py` (issue #275); see"
        " `sim/harness/README.md`. Model library"
        f" {models_desc}, sha256 `{env.get('models_lib_sha256')}`."
        f" `klt` `{provenance.get('klt_version') or 'not recorded'}`;"
        f" {backend_desc}."
    )
    lines.append(f"- **ngspice**: `{env.get('engine_version') or 'see report'}`")
    noun = "point" if total == 1 else "points"
    lines.append(f"- **Corner matrix run**: {spec['Corner matrix run']} = {total} {noun}.")
    lines.append(
        f"- **Result**: {passed}/{total} {noun} PASS (`klt sim` graded the corner"
        " `pass` and every measurement this experiment requires came back --"
        " see `pass_requires` in the spec beside the request)."
    )
    if failed:
        lines.append(f"- **Failed points**: {' '.join(failed)}")
    if extraction:
        lines.extend(xb.record_field_lines(extraction))
    lines.append("- **Links**:")
    lines.append(f"  - `klt sim` request: `{spec['request']}`")
    if manifest_rel:
        lines.append(f"  - Artifact manifest: `{manifest_rel}`")
        lines.append(
            f"  - Per-point generated netlists (stored): `sim/{experiment_name}/netlist-snapshots/{rid}/`"
        )
        lines.append(f"  - Per-point raw ngspice logs (stored): `sim/{experiment_name}/corners/{rid}/`")
    else:
        lines.append(f"  - Per-point generated netlists: `netlist-snapshots/{rid}/`")
        lines.append(f"  - Per-point raw ngspice logs: `corners/{rid}/`")
    lines.append(f"  - Parsed CSV: `records/{rid}.csv`")
    lines.append(
        f"  - Committed `klt sim` report: `records/{rid}-report.json` (the run's own"
        " response document, host paths scrubbed; the citable envelope for a"
        " `klt signoff` item-5 style citation, issue #629)"
    )
    for link in spec.get("extra_links") or []:
        lines.append(f"  - {link}")
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines.append(f"- **Timestamp / author**: {stamp}, {spec.get('author', 'Loom Builder (agent)')}.")
    if stored:
        lines.append(stored.rstrip("\n"))
    lines.append("")
    return "\n".join(lines)


def is_pex(spec: dict, experiment: Path) -> bool:
    """A post-layout experiment: spec says so, or the directory is named `*-pex*`."""
    if "pex" in spec:
        return bool(spec["pex"])
    return re.search(r"(^|-)pex($|-)", experiment.name) is not None


def verify_grid(report: dict, expected_grid: list[str] | None = None) -> None:
    """Block complete-grid publication on an incomplete or malformed grid.

    The expected grid is `--expected-grid` if given, else the one a batch
    merge embedded in the report (`report["grid"]["expected"]`). A report
    with neither (a direct single-request `klt sim`) is checked for
    structure only. Runs before any evidence file is written (issue #327).
    """
    grid = report.get("grid")
    problems: list[str] = []
    if isinstance(grid, dict) and grid.get("complete") is False:
        problems.append(
            "report is an explicitly incomplete diagnostic merge "
            f"(missing={grid.get('missing')}, unexpected={grid.get('unexpected')})"
        )
    shard_problems = mbs.validate_shard(report, "report")
    problems.extend(shard_problems)
    expected = expected_grid
    if expected is None and isinstance(grid, dict):
        expected = grid.get("expected")
    if expected is not None and not shard_problems:
        ids = [corner_id(c)[0] for c in report["corners"]]
        problems.extend(mbs.check_grid(ids, expected, "report grid")[0])
    if problems:
        raise SystemExit(
            "klt_sim_evidence.py: refusing to publish ("
            + str(len(problems))
            + " problem(s))\n  - "
            + "\n  - ".join(problems)
        )


def emit(
    report: dict,
    spec: dict,
    experiment: Path,
    repo_root: Path,
    rid: str,
    *,
    dry_run: bool = False,
    extraction: list[dict] | None = None,
    expected_grid: list[str] | None = None,
    store: es.Store | None = None,
    report_path: Path | None = None,
    draws_csv: Path | None = None,
    companions: dict[str, bytes] | None = None,
    check_snapshots: Callable[[dict[str, str]], object] | None = None,
) -> tuple[int, int]:
    """Validate a report and publish it as a stored record (issue #379).

    `store` is the artifact-store client (default: the real `klt artifact put`);
    tests substitute a fake. There is deliberately no parameter that publishes
    the raw bytes into git.
    """
    verify_grid(report, expected_grid)
    if is_pex(spec, experiment):
        # A PEX record must say which extraction it consumed (issue #309).
        # The hashes come from the bench-generation step, never from hashing
        # today's files here; publication only re-verifies they have not moved.
        if not extraction:
            raise SystemExit(
                "klt_sim_evidence.py: a PEX record needs --extraction-sources (the JSON"
                " written by gen_pex_netlist_body.py --sources-out when the bench was"
                " generated); refusing to publish an unbound PEX record"
            )
        try:
            xb.verify_captured(extraction, repo_root)
        except xb.BindingError as exc:
            raise SystemExit(f"klt_sim_evidence.py: {exc}") from None
    elif extraction:
        try:
            xb.verify_captured(extraction, repo_root)
        except xb.BindingError as exc:
            raise SystemExit(f"klt_sim_evidence.py: {exc}") from None
    names = measurement_names(report)
    rows, passed = build_csv(report, spec, names)
    total = len(rows)
    if not total:
        raise SystemExit("klt_sim_evidence.py: report holds no corners")
    failed = [
        corner_id(c)[0] for c in report["corners"] if not corner_passed(c, spec.get("pass_requires") or [])
    ]
    pdk_root = spec.get("pdk_root") or os.environ.get("PDK_ROOT")

    records_out = experiment / "records"
    csv_out = records_out / f"{rid}.csv"
    md_out = records_out / f"{rid}.md"
    report_out = records_out / f"{rid}-report.json"
    draws_out = records_out / f"{rid}-draws.csv"
    try:
        manifest_out = es.manifest_path(repo_root, experiment.name, rid)
    except es.StoreError as exc:
        raise SystemExit(f"klt_sim_evidence.py: {exc}") from None

    # Everything that can be checked without touching the filesystem is checked
    # first: id shape, corner-id uniqueness, then every log and deck. A failure
    # here leaves nothing behind (issue #328).
    validate_record_id(rid)
    cids = [corner_id(c)[0] for c in report["corners"]]
    for cid in cids:
        validate_record_id(cid, what="corner id")
    dupes = sorted({c for c in cids if cids.count(c) > 1})
    if dupes:
        raise SystemExit(
            f"klt_sim_evidence.py: corner ids are not unique after normalisation: {dupes}"
            " (their logs and snapshots would overwrite each other)"
        )
    companions = companions or {}
    for suffix in companions:
        validate_record_id(suffix, what="companion suffix")
    _reject_existing(rid, (csv_out, md_out, manifest_out, report_out, draws_out,
                           *(records_out / f"{rid}-{s}.csv" for s in companions)))

    draws_bytes: bytes | None = None
    if draws_csv is not None:
        if not _readable(draws_csv):
            raise SystemExit(
                f"klt_sim_evidence.py: per-draw CSV {draws_csv} is missing or unreadable"
                " -- refusing to publish an incomplete Monte Carlo record"
            )
        try:
            draws_bytes = draws_csv.read_bytes()
        except OSError as exc:
            raise SystemExit(
                f"klt_sim_evidence.py: per-draw CSV {draws_csv} is unreadable: {exc}"
            ) from None
        if not draws_bytes:
            raise SystemExit(
                f"klt_sim_evidence.py: per-draw CSV {draws_csv} is empty"
                " -- refusing to publish an incomplete Monte Carlo record"
            )

    logs: dict[str, Path] = {}
    snapshots: dict[str, str] = {}
    for corner, cid in zip(report["corners"], cids):
        artifacts = corner.get("artifacts") or {}
        log = artifacts.get("log")
        deck = artifacts.get("deck")
        if not log or not _readable(Path(log)):
            raise SystemExit(
                f"klt_sim_evidence.py: corner {cid} has no readable ngspice log -- re-run "
                "the request with options.keep_artifacts true (a record must ship its raw "
                "simulator output)"
            )
        if not deck or not _readable(Path(deck)):
            raise SystemExit(f"klt_sim_evidence.py: corner {cid} has no readable generated deck")
        logs[cid] = Path(log)
        try:
            snapshots[cid] = "\n".join(inline_deck(Path(deck), pdk_root)) + "\n"
        except (OSError, UnicodeDecodeError) as exc:
            raise SystemExit(
                f"klt_sim_evidence.py: corner {cid} deck is unreadable: {exc}"
            ) from None
        except SystemExit as exc:
            raise SystemExit(f"{exc} [corner {cid}, deck {deck}]") from None

    if check_snapshots is not None:
        # The adapter's own gate, on the exact texts that will be stored.
        check_snapshots(snapshots)

    if dry_run:
        draws_note = f", {records_out}/{rid}-draws.csv" if draws_bytes is not None else ""
        print(
            f"would store {len(logs)} log(s) + {len(snapshots)} netlist snapshot(s), then write"
            f" {records_out}/{rid}.{{md,csv,report.json}}{draws_note} and {manifest_out}"
        )
        print(f"  {passed}/{total} PASS; measurement columns: {', '.join(names)}")
        return passed, total

    report_json = json.dumps(
        sanitize_report_strings(
            report,
            report_replacements(report_path, pdk_root) if report_path else [],
        ),
        indent=2,
        sort_keys=False,
    ) + "\n"

    _publish(
        experiment,
        repo_root,
        rid,
        logs,
        snapshots,
        rows,
        lambda stored, manifest_rel: build_md(
            report, spec, rid, passed, total, failed, extraction,
            stored=stored, manifest_rel=manifest_rel, experiment_name=experiment.name,
        ),
        store or es.Store(),
        recheck=(lambda: xb.verify_captured(extraction, repo_root)) if extraction else None,
        report_json=report_json,
        draws_bytes=draws_bytes,
        companions=companions,
    )
    return passed, total


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")


def sanitize_report_strings(node, replacements: list[tuple[str, str]]):
    """Replace absolute host-path prefixes in a report's string values.

    The committed `klt sim` report (issue #629, T1 item 5's citable envelope)
    carries the corners' `artifacts` paths, the engine binary path and other
    scratch locations that live under the run's WORK directory or the host's
    PDK root. Committed evidence pins no machine's directory layout -- the
    same discipline :func:`inline_deck` applies to netlist snapshots, and
    `klt sim` itself applies to `environment.models_lib`
    (klayout-tools #1261/#1274). Only exact string values are rewritten;
    keys and numbers are untouched, and a path that matches no replacement
    survives verbatim.
    """
    if isinstance(node, dict):
        return {k: sanitize_report_strings(v, replacements) for k, v in node.items()}
    if isinstance(node, list):
        return [sanitize_report_strings(v, replacements) for v in node]
    if isinstance(node, str):
        for prefix, placeholder in replacements:
            if prefix and node.startswith(prefix):
                return placeholder + node[len(prefix):]
        return node
    return node


def report_replacements(report_path: Path, pdk_root: str | None) -> list[tuple[str, str]]:
    """The (prefix, placeholder) pairs for :func:`sanitize_report_strings`:
    the run's WORK directory, then the PDK root (the `${PDK_ROOT}` convention
    `sim/env.sh` establishes), then the home directory as a belt."""
    pairs: list[tuple[str, str]] = []
    work = report_path.resolve().parent
    pairs.append((str(work), "<work>"))
    if pdk_root:
        pairs.append((str(Path(pdk_root).resolve()), "${PDK_ROOT}"))
    home = os.environ.get("HOME")
    if home:
        pairs.append((home, "<home>"))
    return pairs


def validate_record_id(value: str, *, what: str = "record id") -> None:
    """Reject ids that are empty, dotted-parent, or carry path separators.

    The id names a CSV, an MD and two directories under the experiment; it
    must never be able to point outside them.
    """
    if (
        not isinstance(value, str)
        or not _SAFE_ID_RE.match(value)
        or ".." in value
        or len(value) > 200
    ):
        raise SystemExit(
            f"klt_sim_evidence.py: invalid {what} {value!r}: use letters, digits, '.', '_',"
            " '-', '+' only, starting with a letter or digit, no '..' or path separators"
        )


def _readable(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            handle.read(1)
    except OSError:
        return False
    return path.is_file()


def _reject_existing(rid: str, paths: tuple[Path, ...]) -> None:
    clash = [str(p) for p in paths if os.path.lexists(p)]
    if clash:
        raise SystemExit(
            f"klt_sim_evidence.py: record {rid} already exists ({', '.join(clash)}); evidence is"
            " append-only -- refusing to overwrite. Use a new --record-id, and if these are"
            " leftovers of an interrupted publish, review and remove them by hand (see"
            " sim/harness/README.md)."
        )


def _rmtree_quiet(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _publish(
    experiment: Path,
    repo_root: Path,
    rid: str,
    logs: dict[str, Path],
    snapshots: dict[str, str],
    rows: list[dict],
    render_md,
    store: es.Store,
    *,
    recheck=None,
    report_json: str | None = None,
    draws_bytes: bytes | None = None,
    companions: dict[str, bytes] | None = None,
) -> None:
    """Store the raw outputs, then publish manifest + record without overwriting.

    Order: preflight the store (no broker / no `klt artifact put` stops here,
    before any file exists), reserve the id (exclusive create of the record
    CSV as an empty placeholder -- the CSV is the commit marker, so it is also
    the last thing to become real), stage the raw outputs in the git-ignored
    scratch tree and put them, re-verify extraction bindings, then install the
    manifest and the md exclusively and atomically replace the placeholder with
    the CSV. Any failure removes only what this call created; a failed put
    leaves the staged bytes in the scratch tree (they are git-ignored) and
    nothing under `sim/` or `manifests/`.

    ``report_json`` (issue #629): the run's own report, host paths scrubbed,
    committed beside the record as ``records/<rid>-report.json`` -- the
    citable ``klt sim`` envelope for T1 item 5. ``draws_bytes`` (issue #874):
    the Monte Carlo per-draw companion, committed exclusively beside the record
    as ``records/<rid>-draws.csv``. Both are installed just before the CSV so
    the commit marker stays last. ``companions`` (issue #973): derived
    ``records/<rid>-<suffix>.csv`` files, installed the same way.
    """
    records_out = experiment / "records"
    csv_out = records_out / f"{rid}.csv"
    md_out = records_out / f"{rid}.md"
    report_out = records_out / f"{rid}-report.json"
    draws_out = records_out / f"{rid}-draws.csv"
    manifest_out = es.manifest_path(repo_root, experiment.name, rid)
    manifest_rel = manifest_out.relative_to(repo_root).as_posix()
    prefix = f"sim/{experiment.name}"

    try:
        store.preflight(repo_root)
    except es.StoreError as exc:
        raise SystemExit(f"klt_sim_evidence.py: not storing evidence, nothing written: {exc}") from None

    records_out.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(csv_out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        _reject_existing(rid, (csv_out,))
        raise  # unreachable; keeps type checkers honest
    os.close(fd)
    reserved = True
    installed: list[Path] = []
    scratch = es.scratch_path(repo_root, experiment.name, rid)
    tmp_csv = records_out / f".{rid}.csv.tmp"
    keep_scratch = False
    try:
        # The placeholder is ours alone now; anything else under this id is a
        # pre-existing partial record. Leave it untouched and back out.
        extra_out = {records_out / f"{rid}-{s}.csv": data for s, data in (companions or {}).items()}
        _reject_existing(rid, (md_out, manifest_out, report_out, draws_out, *extra_out))
        _rmtree_quiet(scratch)
        files: list[tuple[Path, str]] = []
        for sub, items in (("corners", logs), ("netlist-snapshots", snapshots)):
            ext = ".log" if sub == "corners" else ".spice"
            (scratch / sub).mkdir(parents=True)
            for cid, item in items.items():
                dest = scratch / sub / f"{cid}{ext}"
                if isinstance(item, Path):
                    shutil.copyfile(item, dest)
                else:
                    dest.write_text(item, encoding="utf-8")
                files.append((dest, f"{prefix}/{sub}/{rid}/{cid}{ext}"))
        keep_scratch = True  # from here a failed put keeps the staged bytes
        manifest, empty = store.put(files, repo_root)
        keep_scratch = False

        if recheck is not None:
            try:
                recheck()
            except xb.BindingError as exc:
                raise SystemExit(f"klt_sim_evidence.py: {exc}") from None

        with tmp_csv.open("w", newline="", encoding="utf-8") as handle:
            # LF line endings: this repo's committed records are all bash-written
            # LF files; python's csv default (CRLF) would make every klt-minted
            # record the odd one out in diffs.
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        md_text = render_md(es.stored_evidence_section(manifest_rel, manifest, empty), manifest_rel)
        es.install_manifest(manifest, manifest_out)
        installed.append(manifest_out)
        with open(md_out, "x", encoding="utf-8") as handle:
            installed.append(md_out)
            handle.write(md_text)
        if report_json is not None:
            with open(report_out, "x", encoding="utf-8") as handle:
                installed.append(report_out)
                handle.write(report_json)
        if draws_bytes is not None:
            with open(draws_out, "xb") as handle:
                installed.append(draws_out)
                handle.write(draws_bytes)
        for path, data in extra_out.items():
            with open(path, "xb") as handle:
                installed.append(path)
                handle.write(data)
        os.replace(tmp_csv, csv_out)  # commit: the placeholder becomes the record
        reserved = False
    except BaseException as exc:
        tmp_csv.unlink(missing_ok=True)
        for path in reversed(installed):
            path.unlink(missing_ok=True)
        if reserved:
            csv_out.unlink(missing_ok=True)
        if isinstance(exc, es.StoreError):
            raise SystemExit(
                f"klt_sim_evidence.py: storing evidence failed, nothing was committed: {exc}"
                + (f" (staged outputs kept in {es.SCRATCH_DIR}/, git-ignored)" if keep_scratch else "")
            ) from None
        if isinstance(exc, OSError):
            raise SystemExit(
                f"klt_sim_evidence.py: publishing record {rid} failed ({exc}); nothing was kept"
            ) from None
        raise
    finally:
        if not keep_scratch:
            _rmtree_quiet(scratch)
            try:
                scratch.parent.rmdir()  # only if now empty
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", required=True, help="klt sim JSON report")
    parser.add_argument("--spec", required=True, help="per-experiment record spec JSON")
    parser.add_argument("--experiment", required=True, help="sim/<experiment> directory")
    parser.add_argument("--record-id", help="override the minted <date>-<time>-<sha> id")
    parser.add_argument(
        "--extraction-sources",
        nargs="+",
        default=[],
        metavar="JSON",
        help="captured-extraction-source JSON file(s) written at bench generation"
        " (gen_pex_netlist_body.py --sources-out); required for PEX experiments",
    )
    parser.add_argument(
        "--expected-grid",
        metavar="JSON",
        help="expected-grid file (see merge_batch_shards.load_expected); overrides"
        " the grid a batch merge embedded in the report",
    )
    parser.add_argument(
        "--draws-csv",
        metavar="CSV",
        help="per-draw companion CSV to publish exclusively as records/<id>-draws.csv",
    )
    parser.add_argument(
        "--allow-graded-fail",
        action="store_true",
        help="exit 0 after a completed publication even when points are graded FAIL"
        " (publication errors still exit nonzero)",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    mbs.refresh_rollup(report)
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    experiment = Path(args.experiment).resolve()
    repo_root = Path(__file__).resolve().parents[2]
    rid = args.record_id or record_id(repo_root)
    draws_csv = Path(args.draws_csv) if args.draws_csv is not None else None

    extraction = None
    if args.extraction_sources:
        try:
            extraction = xb.load_captured([Path(f) for f in args.extraction_sources], repo_root)
        except xb.BindingError as exc:
            raise SystemExit(f"klt_sim_evidence.py: {exc}") from None

    passed, total = emit(
        report,
        spec,
        experiment,
        repo_root,
        rid,
        dry_run=args.dry_run,
        extraction=extraction,
        expected_grid=mbs.load_expected(args.expected_grid) if args.expected_grid else None,
        report_path=Path(args.report),
        draws_csv=draws_csv,
    )
    print(f"klt_sim_evidence.py: {passed}/{total} PASS -> {experiment.name}/records/{rid}.md")
    return 0 if (passed == total or args.allow_graded_fail) else 1


if __name__ == "__main__":
    sys.exit(main())
