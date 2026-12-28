#!/usr/bin/env python3
"""Run one SG13CMOS5L amplifier comparison on the source DUT with pinned downstream fixtures."""

import argparse
import hashlib
import json
import os
import subprocess
from math import inf, nextafter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "design/sg13cmos5l/netlist/bandgap_top.spice"
BENCH_REV = "545c489c02c03edb604cb88dbd0d0b73ae965f46"
REGRESSIONS = {
    "psrr": "closed-loop-psrr",
    "vref": "closed-loop-vref-pvt",
    "tc": "closed-loop-vref-pvt-boxtc",
    "iq": "closed-loop-iq",
    "startup": "closed-loop-startup",
    "mc": "closed-loop-vref-mc",
    "mc-mos": "closed-loop-vref-mc",
}


def replace_card(text, old, new):
    lines = text.splitlines()
    if lines.count(old) != 1:
        raise ValueError(f"expected exactly one {old!r} in the xschem export")
    lines[lines.index(old)] = new
    return "\n".join(lines) + "\n"


def wrap_dut(text, tian):
    # Same wrapper and terminal order as downstream sim/runner-lib.sh.
    pins = "vdd vref vss"
    if tian:
        pins += " drive fb"
        text = replace_card(
            text,
            "Xx2 sns2 sns1 vss fb vdd bandgap_amp",
            "Xx2 sns2 sns1 vss drive vdd bandgap_amp",
        )
    text = replace_card(
        text,
        "**.subckt bandgap_top vdd vss vref",
        ".subckt sg13cmos5l_bandgap_top " + pins,
    )
    text = replace_card(text, "**.ends", ".ends sg13cmos5l_bandgap_top")
    return replace_card(text, ".end", "")


def stability(request, bench):
    del request["analysis_steps"]
    request.pop("_comment", None)
    deck = """* SG13CMOS5L closed-loop amplifier stability
.options rshunt=1e9 gmin=1e-9
.global sub!
Vsub sub! 0 0
Vvdd rail 0 dc 3.3
.include "bandgap_top.spice"
"""
    if bench == "pulse":
        deck += """Vpulse vdd rail pulse(0 1u 50n 1n 1n 5n 10u)
Xdut vdd vref 0 sg13cmos5l_bandgap_top
"""
        request["analysis"] = {"kind": "tran", "args": "0.25n 1u 0 0.25n"}
        request["measurements"] = [
            {
                "name": "vref_v",
                "spice": ".meas tran vref_v find v(vref) at=40n",
                "limits": {"min": 0.5, "max": 2},
            },
            {
                "name": "early_vpp",
                "spice": ".meas tran early_vpp pp v(vref) from=80n to=180n",
            },
            {
                "name": "late_vpp",
                "spice": ".meas tran late_vpp pp v(vref) from=800n to=1u",
            },
            {
                "name": "decays",
                "spice": ".meas tran decays param='late_vpp < early_vpp'",
                "limits": {"min": 1},
            },
        ]
        return deck

    deck += """Xdut rail vref 0 drive fb sg13cmos5l_bandgap_top
Vinj drive fb dc 0 ac 0
Iinj 0 fb dc 0 ac 0
"""
    request["analysis"] = {
        "kind": "ac",
        "args": "dec 60 1 10G",
        "passes": [
            {
                "name": "voltage",
                "alter": [
                    {"target": "Vinj", "value": 1},
                    {"target": "Iinj", "value": 0},
                ],
            },
            {
                "name": "current",
                "alter": [
                    {"target": "Vinj", "value": 0},
                    {"target": "Iinj", "value": 1},
                ],
            },
        ],
    }
    injection = {
        "voltage_pass": "voltage",
        "current_pass": "current",
        "series_injection": {"load_node": "fb", "source": "Vinj"},
    }
    request["measurements"] = [
        {"name": metric, "tian": {**injection, "metric": metric}, **limits}
        for metric, limits in [
            ("unity_crossing_hz", {}),
            ("phase_margin_deg", {"limits": {"min": nextafter(0.0, inf)}}),
            ("max_gain_above_crossover_db", {"limits": {"max": 0}}),
        ]
    ]
    return deck


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bench", choices=[*REGRESSIONS, "tian", "pulse"])
    parser.add_argument(
        "downstream", type=Path, help="clone of 2AMLogic/sg13cmos5l-bandgap"
    )
    parser.add_argument(
        "output", type=Path, help="new directory for deck, request and envelope"
    )
    parser.add_argument(
        "--dut", type=Path, default=SOURCE, help="xschem top export to compare"
    )
    parser.add_argument(
        "--corner",
        nargs=3,
        metavar=("PROCESS", "VDD", "TEMP"),
        help="run one local point instead of submitting the grid",
    )
    parser.add_argument(
        "--samples",
        type=int,
        help="Monte Carlo draws per point instead of the fixture's count",
    )
    args = parser.parse_args()

    def fixture(path):
        return subprocess.check_output(
            ["git", "-C", args.downstream, "show", f"{BENCH_REV}:sim/{path}"], text=True
        )

    pin = json.loads(fixture("pdk.json"))["revision"]
    if os.environ.get("CM5_PDK_REVISION") != pin or not os.environ.get("PDK_ROOT"):
        parser.error(
            "source the pinned downstream sim/env.sh to resolve and verify PDK_ROOT"
        )

    folder = REGRESSIONS.get(args.bench, REGRESSIONS["psrr"])
    meta = json.loads(fixture(f"{folder}/bench.json"))
    request_file = (
        "request-mc-line.json" if folder == "closed-loop-vref-mc" else meta["request"]
    )
    request = json.loads(fixture(f"{folder}/{request_file}"))
    dut = args.dut.read_bytes()
    wrapped = wrap_dut(dut.decode(), args.bench == "tian")
    if args.bench == "mc-mos":
        devices = [
            line.split() for line in wrapped.splitlines() if line.startswith("X")
        ]
        mos = [row for row in devices if "sg13_hv_nmos" in row or "sg13_hv_pmos" in row]
        if not mos or any("mm_ok=1" not in row for row in mos):
            parser.error(
                "regenerate both comparison DUTs at the target pin to enable MOS mismatch"
            )
        groups = request["corners"]["process"][0]["sections"]
        (mos_section,) = [
            entry for entry in groups if entry["section"] == "mos_tt_stat"
        ]
        mos_section["section"] = "mos_tt_mismatch"
        request.pop("_comment", None)
    if args.samples is not None:
        if "monte_carlo" not in request or args.samples < 2:
            parser.error("--samples needs a Monte Carlo bench and at least 2 draws")
        # seed_scope is per point, so these are the first draws of the full campaign.
        request["monte_carlo"]["n"] = args.samples
    if args.bench in ("tian", "pulse"):
        deck = stability(request, args.bench)
    else:
        # The fleet grader uses inclusive limits. Shift only strict targets
        # to the nearest passing float, keeping the pinned fixture's units.
        for measurement in request["measurements"]:
            name = measurement["name"]
            if name == "psrr_db":
                limits = measurement["limits"]
                limits["min"] = nextafter(limits["min"], inf)
            elif name in {
                "iq_a",
                "iq_settle_a",
                "tc_endpoint_ppm_per_c",
                "tc_box_ppm_per_c",
                "t_settle_s",
                "vref_settle_v",
            }:
                limits = measurement["limits"]
                limits["max"] = nextafter(limits["max"], -inf)
        deck = fixture(meta["testbench"].removeprefix("sim/"))
        deck = (
            deck.replace("@@VDD@@", "3.3")
            .replace("@@WORK@@/", "")
            .replace("@@STAT_SCALE_BLOCK@@", "")
        )

    if args.corner:
        if "monte_carlo" in request:
            parser.error("use batch for the Monte Carlo population")
        process, rail, temp = args.corner
        corners = request["corners"]
        selected = [p for p in corners["process"] if p["name"] == process]
        if not selected or float(rail) not in corners["supply_v"]["Vvdd"]:
            parser.error("choose a process and rail from the downstream grid")
        corners["process"] = selected
        corners["supply_v"]["Vvdd"] = [float(rail)]
        if "temperature_c" in corners:
            if float(temp) not in corners["temperature_c"]:
                parser.error("choose a temperature from the downstream grid")
            corners["temperature_c"] = [float(temp)]
        elif temp != "sweep":
            parser.error("TC uses the full -40 to 125 C DC sweep. Use TEMP=sweep")

    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "bandgap_top.spice").write_text(wrapped)
    (out / "deck.cir").write_text(deck)
    request["netlist"] = str(out / "deck.cir")
    (out / "request.json").write_text(json.dumps(request, indent=2) + "\n")
    backend = "local" if args.corner else "batch"
    provenance = {
        "bench": args.bench,
        "fixture_commit": BENCH_REV,
        "pdk_commit": pin,
        "dut_sha256": hashlib.sha256(dut).hexdigest(),
        "backend": backend,
    }
    (out / "inputs.json").write_text(json.dumps(provenance, indent=2) + "\n")
    # The fleet is vCPU-budgeted: wait for room instead of failing the submit.
    wait = [] if args.corner else ["--wait-for-capacity", "600"]
    with (out / "envelope.json").open("w") as output:
        return subprocess.run(
            [
                "klt",
                "sim",
                "--backend",
                backend,
                *wait,
                "--format",
                "json",
                "-o",
                str(out / "artifacts"),
                str(out / "request.json"),
            ],
            check=False,
            cwd=out,
            stdout=output,
        ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
