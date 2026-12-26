#!/usr/bin/env python3
"""Repoint a per-process batch report's decks at locally resolvable files.

Issue #278's per-process bridge runs each grid slice on the batch fleet,
and the per-corner decks that come back reference the RUNNER's filesystem:
`.include /var/tmp/eda-job-<id>/inputs/netlist.cir` (the staged body) and
`.lib /opt/pdk/...` (the image's baked PDK root). Neither resolves on the
submitting host, so `klt_sim_evidence.py`'s `inline_deck` -- which splices
`.include`s so the committed snapshot carries the DUT's devices -- finds
nothing to splice and the record ships a device-less snapshot.

This module rewrites, for one report:

* every deck's runner-side netlist include to a local body copy,
* every `/opt/pdk` reference (deck `.lib` lines and, in the body copy, the
  two family `.lib` cards the bridge appended and the `pre_osdi` model loads,
  whose runner root `--runner-osdi-root` names when it differs) to the local
  PDK_ROOT, which
  the adapter then relativizes to `${PDK_ROOT}` in the committed snapshot,
* each corner's `artifacts.deck` to the patched copy.

The body copy is a RECORD-side artifact only -- the submission bodies keep
the image's baked paths, because that is what the runner resolves.

Usage:

    python3 sim/harness/fixup_batch_report.py report.json \
        --body body-fixed-typ.spice --body-source body-typ.spice [--allow-unbound] \
        --runner-pdk-root /opt/pdk --local-pdk-root "$PDK_ROOT" \
        -o report-fixed.json

A report with a committed identity never needs a body on disk beyond its own
snapshot. The regenerated one (`--body-source`) is read, and the fallback copy
(`--body`) written, only when `--allow-unbound` takes the unbound branch
(issue #980).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import submission_identity as si  # noqa: E402

_INCLUDE_TARGET_RE = re.compile(r'^([ \t]*\.include[ \t]+)("[^"\r\n]*"|[^"\s]+)', re.I | re.M)


def repoint_staged_include(text: str, body: Path | str) -> str:
    """Substitute the runner's staged netlist include with `body`, in deck text.

    The batch runner stages the netlist body at `<job>/inputs/netlist.cir` and
    the deck's `.include` of it names that runner-side path, which resolves
    nowhere on the submitting host. Both spellings klt has written are
    handled: double-quoted, and bare. Only the include target is substituted
    -- where the deck lands, its PDK paths and everything else stay the
    caller's.
    """
    def replace_target(match: re.Match[str]) -> str:
        directive, target = match.groups()
        if not target.strip('"').endswith("/inputs/netlist.cir"):
            return match.group(0)
        return directive + (f'"{body}"' if target.startswith('"') else str(body))

    return _INCLUDE_TARGET_RE.sub(replace_target, text)


def repoint_body(text: str, runner_pdk_root: str, local_pdk_root: str,
                 runner_osdi_root: str | None = None) -> str:
    """Repoint a netlist's runner-side PDK paths at the local root.

    The double-quoted `.lib` bridge cards a batch body ends with, and the
    `.control` block's `pre_osdi` model loads (under RUNNER_OSDI_ROOT when it
    differs from the PDK root). A `pre_osdi` operand is rewritten whole, and
    quoted when the local path holds whitespace, so readers do not cut the
    filename at the first space. Submitted and fallback bodies and decks share
    this. It is a single pass over the original text, so a local root under a
    runner root is never rewritten a second time.
    """
    osdi = re.escape(runner_osdi_root or runner_pdk_root)

    def replace(m: re.Match[str]) -> str:
        if not m["card"]:
            return f'"{local_pdk_root}/'
        rest = next(g for g in (m["dq"], m["sq"], m["bare"]) if g is not None)
        path = f"{local_pdk_root}/{rest}"
        if m["sq"] is not None:
            quote = "'"
        else:
            quote = '"' if m["dq"] is not None or re.search(r"\s", path) else ""
        return f"{m['card']}{quote}{path}{quote}"

    return re.sub(
        rf"""(?P<card>^[ \t]*(?i:pre_osdi)[ \t]+)"""
        rf"""(?:"{osdi}/(?P<dq>[^"\r\n]*)"|'{osdi}/(?P<sq>[^'\r\n]*)'|{osdi}/(?P<bare>[^\s"']*))"""
        rf"""|"{re.escape(runner_pdk_root)}/""",
        replace,
        text,
        flags=re.M,
    )


def fixup(
    report_path: Path,
    body: Path,
    runner_pdk_root: str,
    local_pdk_root: str,
    out_dir: Path,
    runner_osdi_root: str | None = None,
) -> dict:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    for corner in report.get("corners", []):
        deck = (corner.get("artifacts") or {}).get("deck")
        if not deck:
            continue
        deck_path = Path(deck)
        if not deck_path.is_absolute():
            # The batch reports were written with the work dir as cwd, so
            # their artifact paths are relative to it -- the report's own
            # directory.
            deck_path = report_path.parent / deck_path
        if not deck_path.exists():
            continue
        text = deck_path.read_text(encoding="utf-8")
        text = repoint_body(text, runner_pdk_root, local_pdk_root, runner_osdi_root)
        # klt 0.7 writes the deck's `.lib <path> <section>` card unquoted.
        text = re.sub(
            rf"(^\s*\.(?:lib|include)\s+){re.escape(runner_pdk_root)}/",
            lambda m: f"{m.group(1)}{local_pdk_root}/",
            text,
            flags=re.M,
        )
        # The supplied body path is already local, even if it starts with runner_pdk_root.
        text = repoint_staged_include(text, body)
        fixed = out_dir / (corner.get("corner_id", "corner").replace("/", "_") + ".cir")
        fixed.write_text(text, encoding="utf-8")
        corner["artifacts"]["deck"] = str(fixed)
    return report


def submitted_body(report_path: Path, runner_pdk_root: str, local_pdk_root: str,
                   out_dir: Path, runner_osdi_root: str | None = None) -> Path:
    """Local, PDK-repointed copy of the body the report's shard ACTUALLY ran.

    Reads the snapshot taken at submission (verified against the committed
    identity), never today's regenerated body (#332). The whole include
    closure is copied so bare includes (the PEX body) resolve to the original
    submitted files.
    """
    src = si.snapshot_body(report_path)
    dst = out_dir / "submitted-body"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src.parent, dst)
    body = dst / src.name
    body.write_text(
        repoint_body(body.read_text(encoding="utf-8"), runner_pdk_root, local_pdk_root,
                     runner_osdi_root),
        encoding="utf-8",
    )
    return body


def fallback_body(source: Path, body: Path, runner_pdk_root: str, local_pdk_root: str,
                  runner_osdi_root: str | None = None) -> Path:
    """Write BODY, the unbound fallback, from the regenerated SOURCE and return it.

    SOURCE is the runner-shaped body on disk now; it is repointed exactly as a
    submitted body is (`repoint_body`). BODY keeps its sibling location in the
    work dir, so a bare `.include` in the body resolves exactly as it did when
    the runner read it (#980).
    """
    body.write_text(
        repoint_body(source.read_text(encoding="utf-8"), runner_pdk_root, local_pdk_root,
                     runner_osdi_root),
        encoding="utf-8",
    )
    return body


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("report", type=Path)
    ap.add_argument("--body", type=Path,
                    help="UNBOUND fallback: local body copy the decks' include is repointed "
                         "at. Only used with --allow-unbound; it is not proof of what ran")
    ap.add_argument("--body-source", type=Path,
                    help="UNBOUND fallback: the regenerated body --body is written from (its "
                         "runner PDK paths repointed) when --allow-unbound takes that "
                         "branch; never read for a bound report. Needs --body")
    ap.add_argument("--allow-unbound", action="store_true",
                    help="accept a report with no committed submission identity "
                         "(legacy opt-in; uses --body)")
    ap.add_argument("--runner-pdk-root", default="/opt/pdk")
    ap.add_argument("--local-pdk-root", required=True)
    ap.add_argument("--runner-osdi-root",
                    help="runner root of the body's pre_osdi cards (default: --runner-pdk-root)")
    ap.add_argument("--decks-out", type=Path, required=True)
    ap.add_argument("-o", "--output", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.body_source and not args.body:
        ap.error("--body-source needs --body, the fallback copy it is written to")
    args.decks_out.mkdir(parents=True, exist_ok=True)
    if si.sidecar_path(args.report).is_file():
        try:
            body = submitted_body(args.report, args.runner_pdk_root, args.local_pdk_root,
                                  args.decks_out, args.runner_osdi_root)
        except si.IdentityError as exc:
            ap.error(str(exc))
    elif args.allow_unbound and args.body:
        print(f"fixup_batch_report: WARNING {args.report.name} is unbound; using --body "
              "(not necessarily what was submitted)", file=sys.stderr)
        if args.body_source:
            if not args.body_source.is_file():
                ap.error(f"regenerated body not found: {args.body_source}")
            body = fallback_body(args.body_source, args.body, args.runner_pdk_root,
                                 args.local_pdk_root, args.runner_osdi_root)
        else:
            body = args.body
    else:
        ap.error(f"{args.report} has no submission identity; refusing to substitute a "
                 "regenerated body. Redispatch in a new work dir, or pass --allow-unbound "
                 "--body for a legacy report")
    report = fixup(
        args.report, body, args.runner_pdk_root, args.local_pdk_root, args.decks_out,
        args.runner_osdi_root
    )
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
