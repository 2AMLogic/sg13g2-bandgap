#!/usr/bin/env python3
"""Issue #638 sizing screen: 45-point DC-PSRR grid per amplifier candidate.

Rewrites only the amp PMOS w/l cards of the committed bench body, then hands
each candidate to the shared per-variant request generator
(sim/harness/gen_pex_batch_requests.py). Nothing is simulated here: submit the
written requests with `klt sim --batch-set`, then run
`gen_screen.py --collect WORK` to tabulate PSRR per candidate and corner.

    source sim/env.sh
    sim/closed-loop-psrr/screen/gen_screen.py WORK name:XMP3.w=7,XMP4.w=7 ...
    klt sim --batch-set WORK/*/request-*.json --max-in-flight 8 \\
        --wait-for-capacity 600 -o WORK/out
    sim/closed-loop-psrr/screen/gen_screen.py --collect WORK/out
"""
import json
import math
import os
import pathlib
import re
import subprocess
import sys

SIM = pathlib.Path(__file__).resolve().parents[2]
BENCH = SIM / "closed-loop-psrr" / "testbench"


def collect(out):
    rows = {}
    for path in sorted(pathlib.Path(out).rglob("*.json")):
        doc = json.loads(path.read_text())
        if not isinstance(doc, dict) or "corners" not in doc:
            continue
        for c in doc["corners"]:
            m = {x["name"]: x.get("value") for x in c.get("measurements", [])}
            if m.get("psrr_dc_lin"):
                rows.setdefault(path.parent.name + "/" + path.stem, []).append(
                    (-20 * math.log10(m["psrr_dc_lin"]), c.get("corner_id") or c.get("id")))
    for key, vals in rows.items():
        worst = min(vals)
        print(f"{key}\tn={len(vals)}\tworst={worst[0]:.4f}\t{worst[1]}")


def main():
    if sys.argv[1] == "--collect":
        return collect(sys.argv[2])
    work = pathlib.Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(SIM / "harness"))
    from seed_deck import newest_seed_csv, read_msense_width

    pdk_root = os.environ["PDK_ROOT"]
    msense = read_msense_width(str(SIM.parent / "design/netlist/bandgap_startup.spice"))
    for spec in sys.argv[2:]:
        name, _, edits = spec.partition(":")
        text = (BENCH / "closed_loop_psrr.body.spice.tmpl").read_text()
        text = text.replace("@@MSENSE_W@@", msense)
        for edit in filter(None, edits.split(",")):
            dev_param, value = edit.split("=")
            dev, param = dev_param.split(".")
            text, n = re.subn(rf"^({dev} .*? {param}=)\S+u", rf"\g<1>{value}u", text, flags=re.M)
            assert n == 1, edit
        cand = work / name
        cand.mkdir(parents=True, exist_ok=True)
        (cand / "body.tmpl").write_text(text)
        subprocess.run([
            sys.executable, str(SIM / "harness/gen_pex_batch_requests.py"),
            "--request-template", str(BENCH / "closed_loop_psrr.request.json.tmpl"),
            "--body-template", str(cand / "body.tmpl"),
            "--lib-root", pdk_root, "--pdk", "ihp-sg13g2",
            "--provision-script", os.environ.get(
                "KLT_BATCH_PROVISION_SCRIPT",
                os.path.expanduser("~/GitHub/2am/infra/aws/batch-fleet-provision.sh")),
            "--work", str(cand),
            "--osdi", os.environ.get("KLT_SIM_BATCH_PDK_ROOT", "/opt/pdk") + "/ihp-sg13g2/libs.tech/ngspice/osdi",
            "--supplies", "2.97", "3.30", "3.63",
            "--seed-csv", str(newest_seed_csv(SIM)),
        ], check=True)


if __name__ == "__main__":
    main()
