"""Freshness-waiver primitives shared by the `layout/` and `sim/` evidence checks.

Split out of `check_evidence_formats.py` (issue #798); behaviour is unchanged.
Both `_evidence_layout` and `_evidence_sim_freshness` reduce "is this evidence
still fresh?" to two hex digests plus a waiver lookup (`compare_recorded`).
"""

from __future__ import annotations

import re
from pathlib import Path

from _ci_common import Report, load_waiver_entries

# --- sim/ directory names shared by the format and freshness checks -----------

RECORDS_DIR = "records"
SNAPSHOT_DIR = "netlist-snapshots"
#: Issue #379: a record minted after DR-0015 keeps its raw logs and netlist
#: snapshots in the artifact store; git holds this manifest instead.
MANIFEST_DIR = "manifests/artifacts"

SHA256_RE = re.compile(r"^(?:sha256:)?(?P<hex>[0-9a-f]{64})$")

#: Default waiver file (the `layout/` one); `sim/` passes its own explicitly.
WAIVER_FILE = "layout/evidence-freshness-waivers.json"
WAIVER_REQUIRED_KEYS = ("report", "check", "recorded_hash", "issue", "reason")


def load_waivers(
    root: Path, report: Report, waiver_file: str = WAIVER_FILE
) -> dict[tuple[str, str], dict]:
    """Key valid waiver entries by `(report, check)`, the unit a waiver silences.

    The file/JSON/shape/required-key/issue-number preamble is
    `_ci_common.load_waiver_entries`.
    """
    waivers: dict[tuple[str, str], dict] = {}
    for entry in load_waiver_entries(root, report, waiver_file, WAIVER_REQUIRED_KEYS):
        waivers[(entry["report"], entry["check"])] = entry
    return waivers


def report_unused_waivers(
    report: Report,
    waivers: dict[tuple[str, str], dict],
    used_waivers: set[tuple[str, str]],
    waiver_file: str,
) -> None:
    """A waiver that matches nothing this checker runs hides nothing — fail it."""
    for key, waiver in sorted(waivers.items()):
        if key not in used_waivers:
            report.fail(
                f"{waiver_file} [{key[0]} / {key[1]}]",
                f"waiver matches no report/check that this checker runs (tracked at "
                f"{waiver['issue']}) — a waiver that guards nothing hides nothing",
            )


def compare_recorded(
    report: Report,
    report_rel: str,
    check_name: str,
    recorded_hex: str,
    actual_hex: str,
    stale_detail: str,
    waivers: dict[tuple[str, str], dict],
    used_waivers: set[tuple[str, str]],
    waiver_file: str,
) -> None:
    """Compare an evidence artifact's own recorded digest against the current one.

    Shared by the `layout/` hash checks and the `sim/` DUT-signature check: both
    reduce "is this evidence still fresh?" to two hex digests plus a waiver
    lookup, and both need the identical four-way outcome (fresh; fresh but a
    waiver was left behind; stale and waived; stale and not waived).
    """
    key = (report_rel, check_name)
    waiver = waivers.get(key)

    if recorded_hex == actual_hex:
        if waiver is not None:
            used_waivers.add(key)
            report.fail(
                f"{waiver_file} [{report_rel} / {check_name}]",
                "waiver is obsolete — the evidence is fresh again; delete this entry "
                f"(tracked at {waiver['issue']})",
            )
        return

    if waiver is not None:
        used_waivers.add(key)
        waived_hex = SHA256_RE.match(str(waiver["recorded_hash"]).strip())
        if not waived_hex or waived_hex.group("hex") != recorded_hex:
            report.fail(
                f"{waiver_file} [{report_rel} / {check_name}]",
                f"waiver records hash {waiver['recorded_hash']!r} but the report now records "
                f"sha256:{recorded_hex} — re-check the waiver instead of leaving it stale",
            )
            return
        report.note(
            f"STALE (waived, {waiver['issue']}): {report_rel} [{check_name}] "
            f"{stale_detail} — {waiver['reason']}"
        )
        return

    report.fail(
        f"{report_rel} [{check_name}]",
        f"STALE: {stale_detail} — regenerate the evidence, or waive it in {waiver_file} "
        f"with a tracking issue and recorded_hash sha256:{recorded_hex}",
    )
