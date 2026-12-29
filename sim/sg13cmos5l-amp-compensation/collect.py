#!/usr/bin/env python3
"""Merge finished Monte Carlo batch jobs into a new directory for mc_stats.py.

Usage: collect.py RUN_DIR OUT_DIR JOB_DIR [...]

RUN_DIR is a run.py output directory (the full campaign's deck, DUT and request)
and is only read. Each JOB_DIR is named after a batch job id and holds that job's
report.json and inputs/request.json (as request.json).

A job with another deck, DUT or set of model sections belongs to another campaign
and is skipped. Every other job must ask for what the campaign asks for (analysis,
measurements, models and options other than execution settings), and each of its
draws must be the campaign's point with the campaign's seed; anything else stops
the collection. A draw finished by several jobs must have the same Vref in each.

OUT_DIR must not exist. It receives request.json, inputs.json, envelope.json,
artifacts/batch-shards.json (job ids only, not a klt resume map) and
failed-attempts.json, which keeps every non-passing unit, including those a
later job recovered. Nothing is created unless the whole collection succeeds.
"""

import argparse
import hashlib
import json
import shutil
import tempfile
from collections import Counter
from pathlib import Path

# Request keys a shard rewrites; each is checked separately or cannot change a result.
REWRITTEN = {
    "_comment",
    "_explicit_points",
    "_staged_model_inputs",
    "backend",
    "batch",
    "corners",
    "monte_carlo",
    "netlist",
    "options",
}
EXECUTION_OPTIONS = {"keep_artifacts", "max_workers", "timeout_s", "waveforms"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sections_of(request):
    (process,) = request["corners"]["process"]
    return [s["section"] for s in process["sections"]]


def job_sections(request):
    """Section lists a job ran: a shard lists its points, a whole grid its axes."""
    if "_explicit_points" in request:
        return [p["process_sections"] for p in request["_explicit_points"]]
    return [sections_of(request)]


def definition(request):
    """The request fields that define a result, apart from points and seeds."""
    fields = {k: v for k, v in request.items() if k not in REWRITTEN}
    fields["options"] = {
        k: v
        for k, v in request.get("options", {}).items()
        if k not in EXECUTION_OPTIONS
    }
    return fields


def derive_seed(*parts):
    """klt's derive_mc_seed: SHA-256 of the colon-joined parts, modulo 2**31 - 1."""
    digest = hashlib.sha256(":".join(map(str, parts)).encode()).digest()
    return int.from_bytes(digest[:4], "big") % (2**31 - 1)


def canonical_points(request):
    """{corner_id: shard wire entry} for every draw of the full campaign."""
    mc = request["monte_carlo"]
    if (mc.get("seed_scope"), mc.get("seed_mode", "derived"), mc["vary"]) != (
        "point",
        "derived",
        "both",
    ):
        raise SystemExit("campaign: only point-scoped, derived, vary=both seeds")
    (process,) = request["corners"]["process"]
    points = {}
    for supply in request["corners"]["supply_v"]["Vvdd"]:
        for temperature in request["corners"]["temperature_c"]:
            point = {
                "process": process["name"],
                "process_sections": sections_of(request),
                "supply_v": {"Vvdd": supply},
                "temperature_c": temperature,
            }
            identity = "point:" + json.dumps(point, sort_keys=True)
            for index in range(mc["n"]):
                process_seed = derive_seed(mc["seed"], "process", identity, index)
                mismatch_seed = derive_seed(mc["seed"], "mismatch", identity, index)
                key = f"{process['name']}/{supply:.3f}V/{temperature}C/mc{index}"
                points[key] = point | {
                    "process_section_libs": [
                        Path(s["lib"]).name for s in process["sections"]
                    ],
                    "sample_index": index,
                    "mc_seed": {
                        "process_seed": process_seed,
                        "mismatch_seed": mismatch_seed,
                        "rndseed": derive_seed(
                            mc["seed"], "rndseed", process_seed, mismatch_seed
                        )
                        or 1,
                        "seed_scope": "point",
                    },
                }
    return points


def process_axis(corners):
    """The process axis with library paths reduced to the staged file names."""
    return [
        (p["name"], [(Path(s["lib"]).name, s["section"]) for s in p["sections"]])
        for p in corners["process"]
    ]


def grid_keys(job, submitted, request, points):
    """The draws of a whole-grid job: all or part of the campaign's axes."""
    got, want = submitted["corners"], request["corners"]
    supplies = got["supply_v"]["Vvdd"]
    temperatures = got["temperature_c"]
    mc = submitted["monte_carlo"]
    if (
        got.keys() != want.keys()
        or got["supply_v"].keys() != want["supply_v"].keys()
        or process_axis(got) != process_axis(want)
        or not set(supplies) <= set(want["supply_v"]["Vvdd"])
        or not set(temperatures) <= set(want["temperature_c"])
        or mc | {"n": request["monte_carlo"]["n"]} != request["monte_carlo"]
        or mc["n"] > request["monte_carlo"]["n"]
    ):
        raise SystemExit(f"{job}: grid or sampling differs from the campaign")
    return {
        key
        for key, point in points.items()
        if point["supply_v"]["Vvdd"] in supplies
        and point["temperature_c"] in temperatures
        and point["sample_index"] < mc["n"]
    }


def submitted_keys(job, submitted, request, points):
    """The draws a job was asked for, each checked against the campaign."""
    want, got = definition(request), definition(submitted)
    differs = sorted(k for k in want.keys() | got.keys() if want.get(k) != got.get(k))
    if differs:
        raise SystemExit(f"{job}: request differs from the campaign in {differs}")
    if "_explicit_points" not in submitted:
        return grid_keys(job, submitted, request, points)
    keys = set()
    for entry in submitted["_explicit_points"]:
        # Unused wire fields are null or empty; a used one changes the result.
        entry = {k: v for k, v in entry.items() if v not in (None, [], {})}
        key = "{}/{:.3f}V/{}C/mc{}".format(
            entry["process"],
            entry["supply_v"]["Vvdd"],
            entry["temperature_c"],
            entry["sample_index"],
        )
        if points.get(key) != entry:
            raise SystemExit(f"{job}: submitted point or seed differs at {key}")
        keys.add(key)
    return keys


def model_hashes(report):
    """Hashes of the model libraries and compiled models a job ran."""
    environment = report["environment"]
    return {
        (entry["name"], entry["sha256"])
        for field in ("corner_section_libs", "osdi_preload")
        for entry in environment[field]
    }


def vref(unit):
    (value,) = [m["value"] for m in unit["measurements"] if m["name"] == "vref_v"]
    return value


def collect(run, jobs):
    """Return (expected ids, passing units by id, failed attempts, used job ids)."""
    request = json.loads((run / "request.json").read_text())
    sections = sections_of(request)
    closure = {sha(run / "deck.cir"), sha(run / "bandgap_top.spice")}
    points = canonical_points(request)
    units, failures, used, models = {}, [], [], None
    for job in jobs:
        if not (job / "report.json").is_file():
            continue
        report = json.loads((job / "report.json").read_text())
        ran = {e["sha256"] for e in report["environment"]["netlist_closure"]}
        submitted = json.loads((job / "request.json").read_text())
        if ran != closure or any(s != sections for s in job_sections(submitted)):
            continue
        asked = submitted_keys(job.name, submitted, request, points)
        if models not in (None, model_hashes(report)):
            raise SystemExit(f"{job.name}: model library hashes differ between jobs")
        models = model_hashes(report)
        used.append(job.name)
        for unit in report["corners"]:
            key = unit["corner_id"]
            if key not in asked:
                raise SystemExit(f"{job.name}: unexpected unit {key}")
            seeds = points[key]["mc_seed"]
            ran_seeds = unit["monte_carlo"]
            if (
                ran_seeds["seed"] != seeds["rndseed"]
                or ran_seeds["process_seed"] != seeds["process_seed"]
                or ran_seeds["mismatch_seed"] != seeds["mismatch_seed"]
            ):
                raise SystemExit(f"{job.name}: seed differs at {key}")
            if unit["status"] != "pass":
                failures.append(
                    {
                        "job_id": job.name,
                        "corner_id": key,
                        "status": unit["status"],
                        "diagnostics": unit.get("diagnostics", []),
                        "unit": unit,
                    }
                )
                continue
            if key in units and vref(units[key]) != vref(unit):
                raise SystemExit(f"{job.name}: Vref differs between jobs at {key}")
            units[key] = unit
    if not used:
        raise SystemExit(f"{run}: no job belongs to this campaign")
    return points.keys(), units, failures, used


def publish(run, out, units, failures, used):
    """Create OUT_DIR complete, or not at all."""
    if out.exists():
        raise SystemExit(f"{out}: already exists")
    merged = {f["corner_id"]: f["unit"] for f in failures} | units
    with tempfile.TemporaryDirectory(dir=out.parent) as temporary:
        staging = Path(temporary) / "collection"
        (staging / "artifacts").mkdir(parents=True)
        for name in ("request.json", "inputs.json"):
            shutil.copyfile(run / name, staging / name)
        for name, data in [
            ("envelope.json", {"corners": [merged[k] for k in sorted(merged)]}),
            ("failed-attempts.json", failures),
            ("artifacts/batch-shards.json", {"shards": [{"job_id": j} for j in used]}),
        ]:
            (staging / name).write_text(json.dumps(data) + "\n")
        staging.rename(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("jobs", nargs="+", type=Path)
    args = parser.parse_args()

    expected, units, failures, used = collect(args.run, args.jobs)
    publish(args.run, args.out, units, failures, used)
    print(f"{args.out.name}: {len(used)} jobs, {len(units)}/{len(expected)} passing")
    for failure in failures:
        codes = [d.get("code") for d in failure["diagnostics"]]
        print(
            f"  failed attempt {failure['corner_id']} in {failure['job_id']}: "
            f"{failure['status']} {codes}"
            + (" (recovered)" if failure["corner_id"] in units else "")
        )
    missing = Counter(k.rsplit("/", 1)[0] for k in expected - units.keys())
    for point, count in sorted(missing.items()):
        print(f"  missing {point}: {count}")


if __name__ == "__main__":
    main()
