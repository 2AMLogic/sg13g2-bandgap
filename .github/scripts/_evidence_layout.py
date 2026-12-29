"""`layout/` report schema, freshness and assembly-top leaf-binding checks.

Split out of `check_evidence_formats.py` (issue #798); behaviour is unchanged.
Sections C, D and F of that module's docstring describe what is checked.
"""

from __future__ import annotations

import json
from pathlib import Path

from _ci_common import Report, sha256_file
from _evidence_waivers import (
    SHA256_RE,
    WAIVER_FILE,
    compare_recorded,
    load_waivers,
    report_unused_waivers,
)

# --- layout/ report constants (layout/README.md) -----------------------------

DRC_STATUSES = frozenset({"clean", "violations"})
LVS_STATUSES = frozenset({"match", "mismatch"})
PEX_STATUSES = frozenset({"extracted"})

#: `klt erc`'s roll-up vocabulary (klayout-tools `coverage.py`'s `rollup_status`:
#: success/failure tokens are verb parameters; `not_checked` and
#: `coverage_unknown` are the fixed non-verdict tokens, exit 4). Both of the
#: command's own status fields — `status` (antenna roll-up) and `erc_status`
#: (connectivity roll-up, the half T1 item 11 grades) — draw from it.
ERC_STATUSES = frozenset({"clean", "violations", "clean_partial", "not_checked", "coverage_unknown"})

# --- assembly-top leaf binding, issue #588 ------------------------------------

#: The sidecar each assembly top's generator writes beside its GDS
#: (`layout/_klayout_builder_base.py`'s `write_leaf_inputs_sidecar`).
SIDECAR_NAME = "leaf_inputs.json"

#: The token whose presence in a `layout/<cell>/generate.py` marks that cell
#: as an assembly top bound to leaf GDS files: the shared helper call every
#: assembly top's `__main__` block makes. Leaf cells never call it, so this
#: separates tops from leaves without a hand-maintained list a future
#: assembly could forget to join. The name is duplicated from the producer on
#: purpose — this checker is deliberately independent of the code it polices.
SIDECAR_HOOK = "write_leaf_inputs_sidecar"


def check_hash(
    report: Report,
    root: Path,
    report_rel: str,
    check_name: str,
    recorded: str | None,
    input_path: Path,
    waivers: dict[tuple[str, str], dict],
    used_waivers: set[tuple[str, str]],
) -> None:
    """Assert `recorded` is the sha256 of `input_path`, honouring waivers."""
    where = f"{report_rel} [{check_name}]"
    if recorded is None:
        report.fail(where, "records no input hash — freshness cannot be established")
        return
    match = SHA256_RE.match(str(recorded).strip())
    if not match:
        report.fail(where, f"recorded hash {recorded!r} is not a sha256 digest")
        return
    recorded_hex = match.group("hex")
    if not input_path.is_file():
        report.fail(where, f"input {input_path.relative_to(root)} does not exist")
        return
    actual = sha256_file(input_path)
    compare_recorded(
        report, report_rel, check_name, recorded_hex, actual,
        f"produced against sha256:{recorded_hex}, but {input_path.relative_to(root)} is "
        f"now sha256:{actual}",
        waivers, used_waivers, WAIVER_FILE,
    )


def _common_report_checks(report: Report, rel: str, data: dict, *, require_deck: bool = True) -> None:
    if not isinstance(data.get("schema_version"), int):
        report.fail(rel, "missing integer 'schema_version'")
    provenance = data.get("provenance")
    if not isinstance(provenance, dict):
        report.fail(rel, "missing 'provenance' object")
        return
    if not provenance.get("klt_version"):
        report.fail(rel, "missing 'provenance.klt_version' — the engine must be named")
    if not require_deck:
        # Deck-less verbs (`klt erc` applies no rule/model deck: its
        # provenance.deck is null by contract) pin their rule source another
        # way — the erc branch below requires the spec content hash instead.
        return
    deck = provenance.get("deck")
    if not isinstance(deck, dict):
        report.fail(rel, "missing 'provenance.deck' object")
        return
    if not deck.get("name"):
        report.fail(rel, "missing 'provenance.deck.name'")
    if not SHA256_RE.match(str(deck.get("content_hash", "")).strip()):
        report.fail(rel, "'provenance.deck.content_hash' is not a sha256 digest — the deck a "
                         "verdict came from must be identified by content")


def _provenance_input_hash(data: dict) -> str | None:
    """Return provenance.input.content_hash, or None if either level is missing/malformed."""
    input_ = (data.get("provenance") or {}).get("input")
    return input_.get("content_hash") if isinstance(input_, dict) else None


def _resolve_cell_file(cell_dir: Path, value) -> Path | None:
    """Resolve a report's file reference to a path under the tree, or None.

    `klt` has emitted two forms for fields naming a sibling file (issue #556
    hit this on LVS ``reference``): a plain filename string resolved against
    the cell directory (older builds), and -- current -- a
    ``{"path": ..., "scope": ...}`` object whose ``path`` is repo-relative
    when ``scope`` is ``"repo"`` (the same convention
    ``check_signoff_manifest.py`` already documents for artifact-anchored
    envelopes, klayout-tools#2718). Both must keep freshness-checking.
    """
    if isinstance(value, str):
        return cell_dir / value
    if isinstance(value, dict) and isinstance(value.get("path"), str):
        if value.get("scope") == "repo":
            return cell_dir.parent.parent / value["path"]
        return cell_dir / value["path"]
    return None


def check_leaf_bindings(
    report: Report,
    root: Path,
    cells: list[Path],
    waivers: dict[tuple[str, str], dict],
    used_waivers: set[tuple[str, str]],
) -> None:
    """Bind each assembly top's committed GDS to the leaf GDS files it embedded.

    Issue #588: every per-report freshness anchor in section D binds a
    *report* to the GDS committed beside it, so a top GDS regenerated while a
    leaf went stale kept CI green with evidence describing a layout that no
    longer equalled its own leaves. The `leaf_inputs.json` sidecar each
    assembly generator writes beside its GDS closes that gap; this re-derives
    every recorded leaf sha256 through the same waiver machinery
    (`compare_recorded`) the report anchors use.
    """
    for cell_dir in cells:
        generate = cell_dir / "generate.py"
        try:
            source = generate.read_text(encoding="utf-8")
        except OSError:
            continue
        if SIDECAR_HOOK not in source:
            continue
        cell = cell_dir.name
        sidecar = cell_dir / SIDECAR_NAME
        sidecar_rel = str(sidecar.relative_to(root))
        report.checked += 1
        if not sidecar.is_file():
            report.fail(
                str(cell_dir.relative_to(root)),
                f"no {SIDECAR_NAME} beside {cell}.gds — the committed top is not bound "
                f"to the leaf GDS files it embedded; re-run layout/{cell}/generate.py "
                f"to write it",
            )
            continue
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            report.fail(sidecar_rel, f"is not valid JSON: {exc}")
            continue
        if not isinstance(data.get("schema_version"), int):
            report.fail(sidecar_rel, "missing integer 'schema_version'")
            continue
        leaves = data.get("leaves")
        if not isinstance(leaves, list) or not leaves:
            report.fail(sidecar_rel, "missing non-empty 'leaves' array")
            continue
        entries: list[dict] = []
        for entry in leaves:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not entry["path"]:
                report.fail(sidecar_rel, f"leaf entry {entry!r} has no 'path'")
                continue
            entries.append(entry)
        if len(entries) != len(leaves):
            continue
        paths = [entry["path"] for entry in entries]
        if len(set(paths)) != len(paths):
            report.fail(sidecar_rel, "lists a leaf path more than once")
            continue
        if paths != sorted(paths):
            report.fail(
                sidecar_rel,
                f"leaf paths are not sorted — regenerate it with layout/{cell}/generate.py",
            )
            continue
        for entry in entries:
            rel = entry["path"]
            recorded = SHA256_RE.match(str(entry.get("sha256", "")).strip())
            if not recorded:
                report.fail(sidecar_rel, f"leaf {rel} records no sha256 digest")
                continue
            recorded_hex = recorded.group("hex")
            leaf = (cell_dir / rel).resolve()
            try:
                leaf.relative_to(root.resolve())
            except ValueError:
                report.fail(sidecar_rel, f"leaf {rel} escapes the repository")
                continue
            if not leaf.is_file():
                report.fail(sidecar_rel, f"leaf {rel} does not exist")
                continue
            actual = sha256_file(leaf)
            compare_recorded(
                report, sidecar_rel, f"leaf {rel}", recorded_hex, actual,
                f"top embedded sha256:{recorded_hex}, but {rel} is now sha256:{actual}",
                waivers, used_waivers, WAIVER_FILE,
            )


def check_layout(root: Path, report: Report) -> None:
    layout = root / "layout"
    if not layout.is_dir():
        report.fail("layout", "missing")
        return

    waivers = load_waivers(root, report)
    used_waivers: set[tuple[str, str]] = set()

    cells = sorted(p for p in layout.iterdir() if p.is_dir() and any(p.glob("*.gds")))
    if not cells:
        report.fail("layout", "no cell directory holds a *.gds")
        return

    for cell_dir in cells:
        cell = cell_dir.name
        gds = cell_dir / f"{cell}.gds"
        if not gds.is_file():
            report.fail(str(cell_dir.relative_to(root)), f"no {cell}.gds matching the directory name")
            continue

        for name in ("drc_report.json", "lvs_report.json"):
            if not (cell_dir / name).is_file():
                report.fail(str((cell_dir / name).relative_to(root)), "missing — a committed "
                            "layout must ship its latest verdict")

        # The PDK-runset LVS reports are `lvs_report.runset.json`, which the
        # `*_report.json` glob does not match.
        for path in sorted([*cell_dir.glob("*_report.json"),
                            *cell_dir.glob("lvs_report.runset.json")]):
            rel = str(path.relative_to(root))
            report.checked += 1
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                report.fail(rel, f"is not valid JSON: {exc}")
                continue
            _common_report_checks(
                report, rel, data, require_deck=(path.name != "erc_report.json")
            )
            status = data.get("status")

            if path.name == "drc_report.json":
                if status not in DRC_STATUSES:
                    report.fail(rel, f"status {status!r} not in {sorted(DRC_STATUSES)}")
                count = data.get("violation_count")
                if not isinstance(count, int):
                    report.fail(rel, "missing integer 'violation_count'")
                elif (status == "clean") != (count == 0):
                    report.fail(rel, f"status {status!r} contradicts violation_count {count}")
                coverage = data.get("coverage")
                if not isinstance(coverage, dict) or "rules_skipped" not in coverage:
                    report.fail(rel, "missing 'coverage.rules_skipped' — deck coverage gaps must "
                                     "be enumerated alongside the verdict")
                check_hash(report, root, rel, "input gds", _provenance_input_hash(data),
                           gds, waivers, used_waivers)

            elif path.name in ("lvs_report.json", "lvs_report.runset.json"):
                if status not in LVS_STATUSES:
                    report.fail(rel, f"status {status!r} not in {sorted(LVS_STATUSES)}")
                if not data.get("engine"):
                    report.fail(rel, "missing 'engine' — the LVS engine must be named")
                count = data.get("mismatch_count")
                error_count = data.get("error_count")
                if not isinstance(count, int):
                    report.fail(rel, "missing integer 'mismatch_count'")
                elif count == 0 and status != "match":
                    # Zero mismatches (of any severity) always yields a
                    # match verdict — but the converse does not hold: a
                    # `severity: "warning"`-only mismatch (e.g. a
                    # `device.bulk_reconciled` disclosure, docs/cli/lvs.md,
                    # "`mismatch_count` ... Can be nonzero even when
                    # `status` is `"match"`") never changes `status`, so a
                    # nonzero `mismatch_count` alongside `status: "match"`
                    # is not itself a contradiction (issue #161).
                    report.fail(rel, f"status {status!r} contradicts mismatch_count {count}")
                if not isinstance(error_count, int):
                    report.fail(rel, "missing integer 'error_count'")
                elif status == "match" and error_count != 0:
                    # docs/cli/lvs.md: "`0` on a `status: 'match'` report
                    # exactly (a `'match'` verdict never carries an `error`
                    # entry)" — this is the invariant `mismatch_count` alone
                    # cannot express once a warning-only match is possible.
                    report.fail(rel, f"status {status!r} contradicts error_count {error_count}")
                counts = data.get("counts")
                if not isinstance(counts, dict) or not {"nets", "devices"} <= set(counts):
                    report.fail(rel, "missing 'counts.nets'/'counts.devices'")
                env = data.get("environment") if isinstance(data.get("environment"), dict) else {}
                check_hash(report, root, rel, "layout", env.get("layout_sha256"), gds,
                           waivers, used_waivers)
                reference = data.get("reference")
                if reference:
                    ref_path = _resolve_cell_file(cell_dir, reference)
                    if ref_path is None:
                        report.fail(rel, "'reference' is neither a filename nor a "
                                         "{path, scope} object — cannot freshness-check it")
                    else:
                        check_hash(report, root, rel, "reference netlist",
                                   env.get("reference_sha256"), ref_path,
                                   waivers, used_waivers)
                else:
                    report.fail(rel, "missing 'reference' — the netlist compared against")

            elif path.name in ("extract_report.json", "pex_extract_report.json"):
                # extract_report.json is a plain (non-parasitic) `klt extract`
                # report, committed as the machine-readable evidence behind a
                # cell's documented deck-coverage gaps — `warnings`/
                # `ignored_layers`/`unmodelled_poly`/`voltage_domain_warnings`/
                # `unbiased_pmos_body_nets` (layout/sg13cmos5l-bandgap_core,
                # issue #66). It shares the same status vocabulary and the
                # same two freshness anchors as pex_extract_report.json: a gap
                # list produced against a superseded GDS is exactly as stale
                # as a verdict produced against one, so both report kinds run
                # through the same checks below.
                if status not in PEX_STATUSES:
                    report.fail(rel, f"status {status!r} not in {sorted(PEX_STATUSES)}")
                # klt >= 0.10.9 emits `netlist_path` in the same
                # {"path", "scope": "repo"} object form as `reference`
                # (issue #947); _resolve_cell_file reads both that and the
                # older cell-relative filename string.
                netlist = data.get("netlist_path")
                if not netlist:
                    report.fail(rel, "missing 'netlist_path'")
                    netlist_file = None
                else:
                    netlist_file = _resolve_cell_file(cell_dir, netlist)
                if netlist_file is None:
                    if netlist:
                        report.fail(
                            rel, "'netlist_path' is neither a filename nor a "
                            "{path, scope} object — cannot freshness-check it")
                else:
                    check_hash(report, root, rel, "extracted netlist",
                               data.get("netlist_sha256"), netlist_file,
                               waivers, used_waivers)
                check_hash(report, root, rel, "input gds", _provenance_input_hash(data),
                           gds, waivers, used_waivers)

            elif path.name == "erc_report.json":
                # `klt erc` supply-spec run (T1 item 11's structural
                # power-delivery artifact, issue #225). Two freshness anchors
                # instead of a deck hash: the GDS it was run against, and the
                # spec whose declarations it was graded by (provenance.spec,
                # the deck-less verb's analogue of provenance.deck).
                if status not in ERC_STATUSES:
                    report.fail(rel, f"status {status!r} not in {sorted(ERC_STATUSES)}")
                erc_status = data.get("erc_status")
                if erc_status not in ERC_STATUSES:
                    report.fail(rel, f"erc_status {erc_status!r} not in {sorted(ERC_STATUSES)}")
                findings = data.get("erc_findings")
                if not isinstance(findings, list):
                    findings = []
                    report.fail(rel, "missing 'erc_findings' array")
                count = data.get("erc_finding_count")
                if not isinstance(count, int):
                    count = None
                    report.fail(rel, "missing integer 'erc_finding_count'")
                elif count != len(findings):
                    report.fail(rel, f"erc_finding_count {count} contradicts "
                                     f"len(erc_findings) {len(findings)}")
                gates = data.get("gates") if isinstance(data.get("gates"), list) else []
                any_antenna_violation = any(
                    isinstance(level, dict) and level.get("verdict") == "violate"
                    for gate in gates if isinstance(gate, dict)
                    for level in (gate.get("levels") or [])
                )
                if count is not None:
                    # erc_status rolls up erc_findings alone (klayout-tools
                    # #2179): any finding must read "violations", and zero
                    # findings must not. The antenna `status` additionally
                    # rolls up any violating antenna level.
                    if count > 0 and erc_status == "clean":
                        report.fail(rel, f"erc_status {erc_status!r} contradicts "
                                         f"erc_finding_count {count}")
                    if count == 0 and erc_status == "violations":
                        report.fail(rel, f"erc_status {erc_status!r} contradicts "
                                         f"erc_finding_count {count}")
                    failed = count > 0 or any_antenna_violation
                    if failed != (status == "violations"):
                        report.fail(rel, f"status {status!r} contradicts the finding/"
                                         f"antenna signals ({count} findings, "
                                         f"antenna_violation={any_antenna_violation})")
                spec = data.get("spec")
                if not spec:
                    report.fail(rel, "missing 'spec' — the supply spec the run "
                                     "was graded against")
                else:
                    # The spec path is recorded exactly as provided, so it may
                    # be repo-root-relative (run from the repo root) or
                    # cell-relative (run from the cell directory); resolve
                    # both ways before failing.
                    spec_path = root / str(spec)
                    if not spec_path.is_file():
                        spec_path = cell_dir / Path(str(spec)).name
                    prov_spec = (data.get("provenance") or {}).get("spec")
                    spec_hash = prov_spec.get("content_hash") if isinstance(prov_spec, dict) else None
                    check_hash(report, root, rel, "spec", spec_hash,
                               spec_path, waivers, used_waivers)
                check_hash(report, root, rel, "input gds", _provenance_input_hash(data),
                           gds, waivers, used_waivers)

    check_leaf_bindings(report, root, cells, waivers, used_waivers)

    report_unused_waivers(report, waivers, used_waivers, WAIVER_FILE)
