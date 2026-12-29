#!/usr/bin/env python3
"""Pair same-seed Vref draws of two DUTs and report the spread ratio per point.

Usage: mc_stats.py OUT_PREFIX POPULATION=BASELINE_RUN,REVISED_RUN [...]

Each RUN is a run.py output directory holding the klt envelope of the Monte Carlo
campaign (--envelope selects the file name). Writes OUT_PREFIX-samples.csv,
OUT_PREFIX-paired.csv and OUT_PREFIX-jobs.csv, all three or none. The interval is
a percentile bootstrap that resamples draws as baseline/revised pairs.

POPULATION is the MOS statistical section both requests select; a label that
disagrees with either request.json is rejected. A statistic that the pairs of a
point cannot support is written as "unavailable".
"""

import argparse
import csv
import json
import math
import os
import random
import tempfile
from pathlib import Path

RESAMPLES = 4000
BOOTSTRAP_SEED = 20261228
MIN_INTERVAL_PAIRS = 10
UNAVAILABLE = "unavailable"


def std(values):
    mean = math.fsum(values) / len(values)
    return math.sqrt(math.fsum((v - mean) ** 2 for v in values) / (len(values) - 1))


def ratio_interval(base, revised, resamples=RESAMPLES, seed=BOOTSTRAP_SEED):
    """95 % interval of std(revised) / std(base) over paired resamples.

    None when there are too few pairs, or a resample has no baseline spread.
    """
    if len(base) < MIN_INTERVAL_PAIRS:
        return None
    rng = random.Random(seed)
    indices = range(len(base))
    ratios = []
    for _ in range(resamples):
        pick = rng.choices(indices, k=len(base))
        spread = std([base[i] for i in pick])
        if spread == 0:
            return None
        ratios.append(std([revised[i] for i in pick]) / spread)
    ratios.sort()
    return ratios[int(0.025 * resamples)], ratios[int(0.975 * resamples) - 1]


def mos_section(run):
    """The MOS statistical section and full sampling setup of a run's request."""
    request = json.loads((run / "request.json").read_text())
    processes = request["corners"]["process"]
    found = [
        entry["section"]
        for process in processes
        for entry in process["sections"]
        if Path(entry["lib"]).name == "cornerMOShv.lib"
    ]
    if len(found) != 1:
        raise SystemExit(f"{run}: expected one cornerMOShv.lib section, got {found}")
    return found[0], (processes, request["monte_carlo"]["seed"])


def check_population(population, runs):
    selected = [mos_section(run) for run in runs]
    for run, (section, _) in zip(runs, selected):
        if section != population:
            raise SystemExit(f"{run}: request selects {section}, not {population}")
    if selected[0][1] != selected[1][1]:
        raise SystemExit(f"{population}: the two requests sample differently")


def load(run, envelope):
    """Return {corner_id: (seed, vref)} for passing units, plus the provenance."""
    report = json.loads((run / envelope).read_text())
    draws = {}
    for unit in report["corners"]:
        if unit["status"] != "pass":
            continue
        (vref,) = [m["value"] for m in unit["measurements"] if m["name"] == "vref_v"]
        draws[unit["corner_id"]] = (unit["monte_carlo"]["seed"], vref)
    sha = json.loads((run / "inputs.json").read_text())["dut_sha256"]
    shards = json.loads((run / "artifacts/batch-shards.json").read_text())["shards"]
    return draws, sha, [s["job_id"] for s in shards], len(report["corners"])


SAMPLES_HEADER = [
    "population",
    "corner_id",
    "seed",
    "baseline_vref_v",
    "revised_vref_v",
]
PAIRED_HEADER = [
    "population",
    "corner",
    "paired_draws",
    "baseline_mean_v",
    "baseline_std_mv",
    "revised_mean_v",
    "revised_std_mv",
    "std_ratio",
    "ratio_ci95_low",
    "ratio_ci95_high",
    "baseline_dut_sha256",
    "revised_dut_sha256",
]
JOBS_HEADER = [
    "population",
    "design",
    "passing_units",
    "units",
    "dut_sha256",
    "job_id",
]


def point_row(population, point, a, b):
    """Statistics of one point's paired draws."""
    spread_a = std(a) if len(a) > 1 else None
    spread_b = std(b) if len(b) > 1 else None
    interval = ratio_interval(a, b)

    def text(value, scale=1.0):
        return UNAVAILABLE if value is None else f"{scale * value:.3f}"

    return [
        population,
        point,
        len(a),
        f"{math.fsum(a) / len(a):.6f}",
        text(spread_a, 1e3),
        f"{math.fsum(b) / len(b):.6f}",
        text(spread_b, 1e3),
        text(spread_b / spread_a if spread_a else None),
        *(text(v) for v in (interval or (None, None))),
    ]


def publish(prefix, tables):
    """Create every PREFIX-<name>.csv without overwriting, or none of them."""
    targets = [Path(f"{prefix}-{name}.csv") for name in tables]
    parent = targets[0].parent
    with tempfile.TemporaryDirectory(dir=parent) as staging:
        for target, rows in zip(targets, tables.values()):
            with (Path(staging) / target.name).open("w", newline="") as handle:
                csv.writer(handle, lineterminator="\n").writerows(rows)
        created = []
        try:
            for target in targets:
                os.link(Path(staging) / target.name, target)
                created.append(target)
        except BaseException:
            for target in created:
                target.unlink()
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix")
    parser.add_argument("pairs", nargs="+")
    parser.add_argument("--envelope", default="envelope.json")
    args = parser.parse_args()

    samples, paired, jobs = [SAMPLES_HEADER], [PAIRED_HEADER], [JOBS_HEADER]
    for spec in args.pairs:
        population, runs = spec.split("=")
        runs = [Path(run) for run in runs.split(",")]
        if len(runs) != 2:
            raise SystemExit(f"{spec}: expected BASELINE_RUN,REVISED_RUN")
        check_population(population, runs)
        loaded = [load(run, args.envelope) for run in runs]
        for design, (draws, sha, ids, total) in zip(("baseline", "revised"), loaded):
            for job in ids:
                jobs.append([population, design, len(draws), total, sha, job])
        (base, base_sha, *_), (new, new_sha, *_) = loaded
        common = sorted(set(base) & set(new))
        for key in common:
            if base[key][0] != new[key][0]:
                raise SystemExit(f"seed mismatch at {key}")
            samples.append([population, key, base[key][0], base[key][1], new[key][1]])
        for point in sorted({k.rsplit("/", 1)[0] for k in common}):
            keys = [k for k in common if k.rsplit("/", 1)[0] == point]
            a = [base[k][1] for k in keys]
            b = [new[k][1] for k in keys]
            paired.append(point_row(population, point, a, b) + [base_sha, new_sha])

    publish(args.prefix, {"samples": samples, "paired": paired, "jobs": jobs})
    for row in paired[1:]:
        print(*row[:-2])


if __name__ == "__main__":
    main()
