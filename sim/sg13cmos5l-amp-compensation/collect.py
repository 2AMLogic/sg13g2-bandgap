#!/usr/bin/env python3
"""Merge finished Monte Carlo batch jobs into one run directory for mc_stats.py.

Usage: collect.py RUN_DIR JOB_DIR [...]

RUN_DIR is a run.py output directory (the full campaign's deck, DUT and request).
Each JOB_DIR is named after a batch job id and holds that job's report.json and
inputs/request.json (as request.json). A job is used only if its deck, DUT, model
sections and seeds are the campaign's; jobs of other campaigns are skipped. A
draw finished by several jobs must have the same Vref in each. Writes
RUN_DIR/envelope.json and RUN_DIR/artifacts/batch-shards.json, and lists the
supply/temperature points that still lack draws.
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def campaign(request):
    (process,) = request["corners"]["process"]
    return [s["section"] for s in process["sections"]], process["name"]


def job_sections(request):
    """Section lists a job ran: a shard lists its points, a whole grid its axes."""
    if "_explicit_points" in request:
        return [p["process_sections"] for p in request["_explicit_points"]]
    return [campaign(request)[0]]


def vref(unit):
    (value,) = [m["value"] for m in unit["measurements"] if m["name"] == "vref_v"]
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("jobs", nargs="+", type=Path)
    args = parser.parse_args()

    request = json.loads((args.run / "request.json").read_text())
    sections, process = campaign(request)
    mc = request["monte_carlo"]
    closure = {sha(args.run / "deck.cir"), sha(args.run / "bandgap_top.spice")}
    expected = {
        f"{process}/{v:.3f}V/{t}C/mc{i}"
        for v in request["corners"]["supply_v"]["Vvdd"]
        for t in request["corners"]["temperature_c"]
        for i in range(mc["n"])
    }
    units, seeds, used, failures = {}, {}, [], {}
    for job in args.jobs:
        if not (job / "report.json").is_file():
            continue
        report = json.loads((job / "report.json").read_text())
        ran = {e["sha256"] for e in report["environment"]["netlist_closure"]}
        submitted = json.loads((job / "request.json").read_text())
        if ran != closure or any(s != sections for s in job_sections(submitted)):
            continue
        used.append(job.name)
        for unit in report["corners"]:
            key = unit["corner_id"]
            if key not in expected:
                raise SystemExit(f"{job.name}: unexpected unit {key}")
            seed = unit["monte_carlo"]["seed"]
            if seeds.setdefault(key, seed) != seed:
                raise SystemExit(f"{job.name}: seed differs at {key}")
            if unit["status"] != "pass":
                failures[key] = (job.name, unit)
                continue
            if key in units and vref(units[key]) != vref(unit):
                raise SystemExit(f"{job.name}: Vref differs between jobs at {key}")
            units[key] = unit
    merged = units | {k: u for k, (_, u) in failures.items() if k not in units}
    (args.run / "envelope.json").write_text(
        json.dumps({"corners": [merged[k] for k in sorted(merged)]}) + "\n"
    )
    (args.run / "artifacts").mkdir(exist_ok=True)
    (args.run / "artifacts/batch-shards.json").write_text(
        json.dumps({"shards": [{"job_id": j} for j in used]}) + "\n"
    )
    print(f"{args.run.name}: {len(used)} jobs, {len(units)}/{len(expected)} passing")
    for key, (job, unit) in sorted(failures.items()):
        if key not in units:
            print(f"  failed {key} in {job}: {unit['status']}")
    missing = Counter(k.rsplit("/", 1)[0] for k in expected - units.keys())
    for point, count in sorted(missing.items()):
        print(f"  missing {point}: {count}")


if __name__ == "__main__":
    main()
