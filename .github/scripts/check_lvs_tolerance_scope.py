#!/usr/bin/env python3
"""Limit what `options.parameter_tolerance` may absorb (record 0018).

    python3 .github/scripts/check_lvs_tolerance_scope.py

`klt lvs` takes one relative `parameter_tolerance` for the whole compare. The
tolerance this repo declares covers the folded resistors' bend-model residual
only, but the engine would absorb the same 0.2 % on any device -- including a
straight trim-ladder unit, where it is a real geometry change that neither the
LVS verdict nor the report-regression guard would see. The engine does disclose
every absorbed value as a `device.parameter_tolerated` finding, so this checker
enforces the scope on the committed reports:

- every such finding must name a folded resistor listed below, and only its
  `r` / `l_um` (never `w_um`);
- a report may carry a tolerance only if its cell is listed below, and never a
  wider one than `MAX_TOLERANCE`;
- the scope can only be judged from the detail entries, so a report must carry
  one for every tolerated finding its `category_counts` totals. A compact
  report (`klt lvs --omit-mismatches`) with a tolerance is rejected.

Stdlib only: no PDK, no `klt`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from _ci_common import Report

#: The number record 0018 declares (and `RES_BEND_ALLOWANCE` mirrors).
MAX_TOLERANCE = 0.002

TOLERATED_PARAMETERS = {"r", "l_um"}

#: Report -> {(device class, reference instance name)} of its folded resistors.
#: The names are the reference netlist's, without the SPICE element letter.
FOLDED_RESISTORS = {
    "layout/bandgap_core/lvs_report.json": {("rppd", "1"), ("rppd", "2")},
    "layout/bandgap_startup/lvs_report.json": {("rhigh", "PU")},
    "layout/bandgap_top/lvs_report.json": {
        ("rppd", "X1_R1"),
        ("rppd", "X1_R2"),
        ("rhigh", "X3_RPU"),
    },
    "layout/sg13cmos5l-bandgap_amp/lvs_report.json": {("rhigh", "B")},
    "layout/sg13cmos5l-bandgap_top/lvs_report.json": {
        ("rhigh", "X2_RB"),
        ("rhigh", "X3_RPU"),
    },
}


def check(root: Path, report: Report) -> None:
    for path in sorted(root.glob("layout/*/lvs_report*.json")):
        rel = path.relative_to(root).as_posix()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            findings = [
                m for m in data.get("mismatches") or []
                if m.get("category") == "device.parameter_tolerated"
            ]
            tolerance = data.get("parameter_tolerance")
            omitted = data.get("mismatches_omitted")
            counts = data.get("category_counts")
            total = None if counts is None else counts.get("device.parameter_tolerated", 0)
        except (OSError, ValueError, AttributeError) as exc:
            report.problem(f"{rel}: unreadable report ({exc})")
            continue

        needs_detail = tolerance is not None or bool(total)
        if needs_detail and (omitted or total != len(findings)):
            report.problem(
                f"{rel}: cannot verify tolerance scope: {len(findings)} "
                f"device.parameter_tolerated detail entries for a reported total of {total}"
                + (" (mismatches omitted)" if omitted else "")
            )

        allowed = FOLDED_RESISTORS.get(rel, set())
        if tolerance is not None:
            if rel not in FOLDED_RESISTORS:
                report.problem(f"{rel}: parameter_tolerance on a report with no listed folded resistor")
            if tolerance > MAX_TOLERANCE:
                report.problem(f"{rel}: parameter_tolerance {tolerance} exceeds {MAX_TOLERANCE}")
        for finding in findings:
            device = finding.get("device") or {}
            key = (device.get("class"), device.get("reference"))
            name = (finding.get("property") or {}).get("name")
            if key not in allowed or name not in TOLERATED_PARAMETERS:
                report.problem(
                    f"{rel}: parameter_tolerance absorbed '{name}' on {key[0]} {key[1]}, "
                    "which is outside the folded-resistor scope (record 0018)"
                )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args(argv)
    report = Report()
    check(args.root, report)
    return report.finish(
        "LVS tolerance scope", "LVS tolerance scope: folded resistors only"
    )


if __name__ == "__main__":
    raise SystemExit(main())
