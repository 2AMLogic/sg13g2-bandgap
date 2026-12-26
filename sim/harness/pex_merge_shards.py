#!/usr/bin/env python3
"""Merge an SG13G2 PEX runner's fixed shard reports into one grid-shaped report.

The shared driver (sim/harness/pex_runner.sh) runs this after the fixup stage
of every `--batch` (issues #278, #331, #360; it replaces the shell helper's
serialized argument round trip, #981):

    python3 sim/harness/pex_merge_shards.py --request-template T --work DIR \\
        --plan DIR/manifest.tsv -o DIR/report-merged.json \\
        --labels typ bcs wcs sf fs [--supplies 2.97 3.30 3.63]

The expected grid is stated independently of the plan (#327, #924): the
request template's process axis must equal the runner's CORNER_LABELS in
order and its temperatures are the temperature axis; the supplies are the
runner's declared VDDS (`--supplies`: the per-supply benches bake the supply
into a body variant, so their shards carry no supply axis) or, with no VDDS,
the template's single native `supply_v` rail. The plan -- the
`<process>\\t<supply or ->\\t<stem>` manifest.tsv gen_pex_batch_requests.py
writes -- contributes only what it generated: each shard's report stem, its
supply hint and the merge order. merge_batch_shards.merge() then refuses a
missing report, an incomplete or duplicated grid before the output is
written.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge_batch_shards as mbs  # noqa: E402

PROG = "pex_merge_shards.py"


def grid_axes(
    template: Path, labels: list[str], supplies: list[float] | None
) -> tuple[list[str], list[float], list[float]]:
    """The (processes, supplies, temps) axes the merge must account for.

    Independent of the shard plan: the template's processes must equal the
    runner's `labels` in order and its temperatures are used as declared;
    `supplies` is the runner's VDDS, or None for a native sweep whose
    supplies come from the template's one `supply_v` rail.
    """
    corners = json.loads(template.read_text(encoding="utf-8")).get("corners")
    if not isinstance(corners, dict):
        raise SystemExit(f"{PROG}: {template}: request has no corners object")
    processes = [str(p) for p in corners.get("process") or []]
    temps = list(corners.get("temperature_c") or [])
    if not processes or not temps:
        raise SystemExit(f"{PROG}: {template}: request declares no process/temperature axis")
    if processes != list(labels):
        raise SystemExit(
            f"{PROG}: request processes ({','.join(processes)}) differ from "
            f"runner CORNER_LABELS ({','.join(labels)})"
        )
    if supplies is None:
        rails = corners.get("supply_v") or {}
        if not isinstance(rails, dict) or len(rails) != 1:
            found = sorted(rails) if isinstance(rails, dict) else rails
            raise SystemExit(f"{PROG}: expected exactly one supply_v rail, got {found}")
        supplies = list(next(iter(rails.values())))
    return processes, list(supplies), temps


def shard_specs(plan: Path, work: Path, per_supply: bool) -> list[str]:
    """merge()'s report arguments in plan order.

    A per-supply bench (`per_supply`) takes each row's supply as the shard's
    identity hint (`label@vdd=path`: the baked supply is the point's supply);
    a native-supply bench requires `-` and names the shard by label alone.
    """
    try:
        text = plan.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"{PROG}: shard plan not found: {plan} ({exc.strerror})") from None
    rows = text.split("\n")
    if rows and rows[-1] == "":
        rows.pop()
    specs: list[str] = []
    for lineno, row in enumerate(rows, 1):
        fields = row.split("\t")
        if len(fields) != 3 or not all(fields):
            raise SystemExit(f"{PROG}: malformed shard plan row {lineno} in {plan}")
        label, vdd, stem = fields
        if per_supply and vdd == "-":
            raise SystemExit(
                f"{PROG}: shard plan row {lineno} in {plan} omits supply for per-supply bench"
            )
        if not per_supply and vdd != "-":
            raise SystemExit(
                f"{PROG}: shard plan row {lineno} in {plan} specifies supply '{vdd}' for native-supply bench"
            )
        report = work / f"report-{stem}-fixed.json"
        specs.append(f"{label}@{vdd}={report}" if per_supply else f"{label}={report}")
    if not specs:
        raise SystemExit(f"{PROG}: shard plan is empty: {plan}")
    return specs


def merge_shards(
    template: Path, work: Path, plan: Path, labels: list[str], supplies: list[float] | None
) -> dict:
    """The merged report for the grid the template and the runner declare."""
    per_supply = supplies is not None
    processes, supplies, temps = grid_axes(template, labels, supplies)
    expected = mbs.expected_from_axes(processes, supplies, temps)
    return mbs.merge(shard_specs(plan, work, per_supply), expected)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--request-template", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True,
                    help="the runner's WORK dir: the shard reports and the plan live here")
    ap.add_argument("--plan", type=Path, required=True,
                    help="gen_pex_batch_requests.py's shard plan (WORK/manifest.tsv)")
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--labels", nargs="+", required=True, metavar="LABEL",
                    help="the runner's CORNER_LABELS, in order")
    ap.add_argument("--supplies", nargs="+", metavar="VDD",
                    help="the runner's VDDS as spelled; omit for a native supply sweep")
    args = ap.parse_args(argv)
    supplies = args.supplies
    if supplies is not None:
        try:
            supplies = [float(v) for v in supplies]
        except ValueError:
            raise SystemExit(f"{PROG}: --supplies must be numbers, got {args.supplies}") from None
    merged = merge_shards(args.request_template, args.work, args.plan, args.labels, supplies)
    args.output.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
