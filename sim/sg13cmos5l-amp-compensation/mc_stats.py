#!/usr/bin/env python3
"""Pair same-seed Vref draws of two DUTs and report the spread ratio per point.

Usage: mc_stats.py OUT_PREFIX POPULATION=BASELINE_RUN,REVISED_RUN [...]

Each RUN is a run.py output directory holding the klt envelope of the Monte Carlo
campaign (--envelope selects the file name). Writes OUT_PREFIX-samples.csv,
OUT_PREFIX-paired.csv and OUT_PREFIX-jobs.csv. The interval is a percentile
bootstrap that resamples draws as baseline/revised pairs.
"""

import argparse
import csv
import json
import math
import random
from pathlib import Path

RESAMPLES = 4000
BOOTSTRAP_SEED = 20261228


def std(values):
    mean = math.fsum(values) / len(values)
    return math.sqrt(math.fsum((v - mean) ** 2 for v in values) / (len(values) - 1))


def ratio_interval(base, revised, resamples=RESAMPLES, seed=BOOTSTRAP_SEED):
    """95 % interval of std(revised) / std(base) over paired resamples."""
    rng = random.Random(seed)
    indices = range(len(base))
    ratios = []
    for _ in range(resamples):
        pick = rng.choices(indices, k=len(base))
        ratios.append(std([revised[i] for i in pick]) / std([base[i] for i in pick]))
    ratios.sort()
    return ratios[int(0.025 * resamples)], ratios[int(0.975 * resamples) - 1]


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


def writer(path, header):
    handle = path.open("x", newline="")
    out = csv.writer(handle, lineterminator="\n")
    out.writerow(header)
    return handle, out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix")
    parser.add_argument("pairs", nargs="+")
    parser.add_argument("--envelope", default="envelope.json")
    args = parser.parse_args()

    samples_file, samples = writer(
        Path(args.prefix + "-samples.csv"),
        ["population", "corner_id", "seed", "baseline_vref_v", "revised_vref_v"],
    )
    paired_file, paired = writer(
        Path(args.prefix + "-paired.csv"),
        [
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
        ],
    )
    jobs_file, jobs = writer(
        Path(args.prefix + "-jobs.csv"),
        ["population", "design", "passing_units", "units", "dut_sha256", "job_id"],
    )
    with samples_file, paired_file, jobs_file:
        for spec in args.pairs:
            population, runs = spec.split("=")
            loaded = [load(Path(run), args.envelope) for run in runs.split(",")]
            for design, (draws, sha, ids, total) in zip(("baseline", "revised"), loaded):
                for job in ids:
                    jobs.writerow([population, design, len(draws), total, sha, job])
            (base, base_sha, *_), (new, new_sha, *_) = loaded
            common = sorted(set(base) & set(new))
            for key in common:
                if base[key][0] != new[key][0]:
                    raise SystemExit(f"seed mismatch at {key}")
                samples.writerow(
                    [population, key, base[key][0], base[key][1], new[key][1]]
                )
            for point in sorted({k.rsplit("/", 1)[0] for k in common}):
                keys = [k for k in common if k.rsplit("/", 1)[0] == point]
                a = [base[k][1] for k in keys]
                b = [new[k][1] for k in keys]
                low, high = ratio_interval(a, b)
                row = [
                    population,
                    point,
                    len(keys),
                    f"{math.fsum(a) / len(a):.6f}",
                    f"{1e3 * std(a):.3f}",
                    f"{math.fsum(b) / len(b):.6f}",
                    f"{1e3 * std(b):.3f}",
                    f"{std(b) / std(a):.3f}",
                    f"{low:.3f}",
                    f"{high:.3f}",
                ]
                paired.writerow(row + [base_sha, new_sha])
                print(*row)


if __name__ == "__main__":
    main()
