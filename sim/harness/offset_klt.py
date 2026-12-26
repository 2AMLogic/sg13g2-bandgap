#!/usr/bin/env python3
"""`klt sim` plumbing for sim/closed-loop-offset (issue #972, split from #946).

The offset bench is a deterministic .op sweep over a VOS axis at three
PAIRED PVT points -- typ/27 C/3.30 V, wcs/-40 C/2.97 V and bcs/125 C/3.63 V,
each at Vos in {0, +5 mV, -5 mV}: 9 points, not a cross product. The shared
PEX helpers (gen_pex_batch_requests.py, merge_batch_shards.py's label
grammar) know process x supply x temperature only, so this module adds the
Vos axis without touching them, the way trim_coverage_klt.py adds the trim
code:

* the offset rides the request's `corners.params.vos` (klayout-tools #3035),
  a top-level `.param vos` in the body -- the three Vos rows of a point are
  three corner units of ONE request, each with its own corner id;
* `prepare` writes one request + body variant per PVT point -- the supply and
  the temperature ride the request's own axes, the .nodeset seeds are baked
  into the body (they differ per point) -- and an expected-grid file;
  `--mode sanity` writes the one anchor point (typ/27C/3.30V, Vos=0) instead,
  on the host by default or as a fleet request (`--sanity-backend batch`)
  through that same writer;
* `merge` (run after the runner's fixup_batch_report.py pass over each shard)
  relabels every point as `<process>_vos<tag>` (the corner_label grammar the
  committed records use: typ_vos0, typ_vospos, typ_vosneg) and merges with
  the grid stated explicitly (merge_batch_shards.merge);
* `enrich` adds `vos_v` (the point's requested offset) as a column and fails
  any point whose APPLIED offset (vos_op_v, read back off the Vos source in
  the engine) is not the one it requested;
* `spec` expands the record spec's per-label columns over the Vos labels and
  names the startup record the .nodeset values came from;
* `compare` tabulates a minted record against an earlier one of this
  experiment at matching conditions (the README's drift table).

Pure JSON/CSV transforms plus request/body text substitution: no simulator
is launched from here.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import klt_corner_bundle as bundle  # noqa: E402
import merge_batch_shards as mbs  # noqa: E402
from enrich_pvt_report import _meas_map, recount_report, write_enriched_report  # noqa: E402
from seed_deck import SEED_FIELDS, fill_deck, load_seeds, seed_row  # noqa: E402

#: (process label, temperature C, supply V) per PVT point, in grid order.
POINTS = (("typ", 27, 3.30), ("wcs", -40, 2.97), ("bcs", 125, 3.63))
#: (offset volts, tag) in request order: the committed CSVs' `vos_tag` vocabulary.
VOS = ((0.0, "0"), (0.005, "pos"), (-0.005, "neg"))
#: The applied offset must equal the requested one to here, or the point FAILs.
VOS_APPLIED_TOL_V = 1e-9
#: The one local corner the sanity gate runs before any grid is dispatched.
SANITY_POINT = POINTS[0]


def shard_id(label: str, vdd: float, temp: int) -> str:
    t = f"m{-temp}" if temp < 0 else str(temp)
    return f"{label}-{vdd:.2f}".replace(".", "p") + f"-t{t}"


def vos_tag(vos: object) -> str:
    for volts, tag in VOS:
        if float(volts) == float(vos):
            return tag
    raise SystemExit(f"offset_klt: {vos!r} is not one of the bench's Vos values {[v for v, _ in VOS]}")


def point_id(label: str, tag: str, temp: float, vdd: float) -> str:
    return f"{label}_vos{tag}_{temp:g}c_{vdd:.2f}v"


def expected_points() -> list[str]:
    return [point_id(label, tag, temp, vdd) for label, temp, vdd in POINTS for _, tag in VOS]


def body_text(template: str, osdi: str, label: str, vdd: float, temp: int,
              msense_w: str, seeds: dict, seed_csv: str) -> str:
    row = seed_row(seeds, label, temp, f"{vdd:.2f}", seed_csv)
    mapping = {"@@OSDI_DIR@@": osdi, "@@VDD@@": f"{vdd}", "@@MSENSE_W@@": msense_w}
    mapping.update({token: row[field] for token, field in SEED_FIELDS})
    return fill_deck(template, mapping, "body")


def _write_request(work: Path, req_tmpl: str, body_name: str, label: str, vdd: float,
                   temp: int, vos: tuple[float, ...]) -> dict:
    req = json.loads(fill_deck(req_tmpl, {
        "@@BODY@@": body_name, "@@CORNER_BUNDLE@@": "UNUSED-BATCH"}, "request"))
    req["corners"]["process"] = [bundle.CORNER_SECTIONS[label][0]]
    req["corners"]["supply_v"] = {"Vvdd": [vdd]}
    req["corners"]["temperature_c"] = [temp]
    req["corners"]["params"] = {"vos": list(vos)}
    return req


def _write_batch_request(work: Path, req_tmpl: str, body_tmpl: str, seeds: dict,
                         a: argparse.Namespace, *, label: str, vdd: float, temp: int,
                         vos: tuple[float, ...], body_name: str, req_name: str) -> None:
    """One fleet-shaped body + request for (label, vdd, temp, vos): the body
    against the runner image's OSDI root, ending in the per-process `.lib`
    bridge, and the request pointing at it. The one writer behind
    `prepare --mode batch` and the batch-backed sanity point."""
    _hbt, mos, res = bundle.CORNER_SECTIONS[label]
    models_dir = f"{a.batch_pdk_root}/{a.pdk}/libs.tech/ngspice/models"
    osdi = f"{a.batch_osdi_root}/{a.pdk}/libs.tech/ngspice/osdi"
    text = body_text(body_tmpl, osdi, label, vdd, temp, a.msense_w, seeds, a.seed_csv)
    text += f"""
* Batch mode only (the per-process bridge, issue #278): the two families the
* request's single models.lib cannot reach, as selection-form `.lib` cards
* against the image's baked PDK root. Corner: {label}; supply: {vdd:.2f} V;
* temperature: {temp} C; Vos: {', '.join(f'{v * 1e3:g} mV' for v in vos)}.
.lib "{models_dir}/cornerMOShv.lib" {mos}
.lib "{models_dir}/cornerRES.lib" {res}
"""
    (work / body_name).write_text(text)
    req = _write_request(work, req_tmpl, body_name, label, vdd, temp, vos)
    req["backend"] = "batch"
    req["models"] = {"pdk": a.pdk, "lib": "libs.tech/ngspice/models/cornerHBT.lib"}
    req["batch"] = {"provision_script_path": a.provision}
    (work / req_name).write_text(fill_deck(json.dumps(req, indent=2), {}, "request") + "\n")


def prepare(a: argparse.Namespace) -> None:
    work = Path(a.work)
    req_tmpl = Path(a.request_template).read_text()
    body_tmpl = Path(a.body_template).read_text()
    seeds = load_seeds(a.seed_csv)
    label, temp, vdd = SANITY_POINT
    anchor_vos = (VOS[0][0],)

    if a.mode == "sanity":
        if a.sanity_backend == "batch":
            _write_batch_request(work, req_tmpl, body_tmpl, seeds, a, label=label, vdd=vdd,
                                 temp=temp, vos=anchor_vos, body_name="body-sanity-batch.spice",
                                 req_name="request.json")
            return
        (work / "body.spice").write_text(
            body_text(body_tmpl, a.osdi_dir, label, vdd, temp, a.msense_w, seeds, a.seed_csv))
        req = json.loads(fill_deck(req_tmpl, {
            "@@BODY@@": "body.spice", "@@CORNER_BUNDLE@@": a.bundle}, "request"))
        req["corners"]["process"] = [label]
        req["corners"]["supply_v"] = {"Vvdd": [vdd]}
        req["corners"]["temperature_c"] = [temp]
        req["corners"]["params"] = {"vos": list(anchor_vos)}
        (work / "request.json").write_text(fill_deck(json.dumps(req, indent=2), {}, "request") + "\n")
        return

    vos = tuple(volts for volts, _ in VOS)
    rows: list[str] = []
    for label, temp, vdd in POINTS:
        sid = shard_id(label, vdd, temp)
        _write_batch_request(work, req_tmpl, body_tmpl, seeds, a, label=label, vdd=vdd,
                             temp=temp, vos=vos, body_name=f"body-{sid}.spice",
                             req_name=f"request-{sid}.json")
        rows.append("\t".join([
            sid, label, f"{vdd:.2f}", str(temp), f"request-{sid}.json", f"report-{sid}.json",
            f"artifacts-{sid}", f"body-fixed-{sid}.spice", f"report-{sid}-fixed.json",
            f"decks-fixed-{sid}", ",".join(tag for _, tag in VOS),
        ]))
    (work / "manifest.tsv").write_text("\n".join(rows) + "\n")
    (work / "expected-grid.json").write_text(
        json.dumps({"points": expected_points()}, indent=2) + "\n")
    print(f"prepared {len(rows)} requests / {len(expected_points())} points")


def merge(a: argparse.Namespace) -> None:
    work = Path(a.work)
    paths: list[str] = []
    for line in Path(a.manifest).read_text().splitlines():
        sid, label, vdd, temp, _req, _rep, _art, _body, fixed, _decks, tags = line.split("\t")
        report = json.loads((work / fixed).read_text())
        if tags.split(",") != [tag for _, tag in VOS]:
            raise SystemExit(f"{a.manifest}: shard {sid} does not sweep this bench's Vos tags")
        for corner in report.get("corners", []):
            vos = (corner.get("params") or {}).get("vos")
            if vos is None:
                raise SystemExit(f"{fixed}: corner {corner.get('corner_id')!r} carries no "
                                 "params.vos echo -- worker image predates corners.params?")
            new = f"{label}_vos{vos_tag(vos)}"
            rest = corner["corner_id"][corner["corner_id"].find("/"):]
            supplies = corner.get("supply_v") or {}
            if sorted(supplies) != ["Vvdd"] or float(next(iter(supplies.values()))) != float(vdd):
                raise SystemExit(f"{fixed}: corner {corner.get('corner_id')!r} does not carry "
                                 f"the Vvdd={vdd} V rail it was dispatched with: {supplies}")
            if float(corner["temperature_c"]) != float(temp):
                raise SystemExit(f"{fixed}: corner {corner.get('corner_id')!r} ran at "
                                 f"{corner['temperature_c']} C, not the dispatched {temp} C")
            corner["corner_id"] = f"{new}{rest}"
            corner["process"] = new
        out = work / f"relabelled-{sid}.json"
        out.write_text(json.dumps(report, indent=2) + "\n")
        paths.append(str(out))
    expected = mbs.load_expected(a.expect_grid)
    merged = mbs.merge(paths, expected)
    Path(a.output).write_text(json.dumps(merged, indent=2) + "\n")
    print(f"merged {len(merged['corners'])} points: {merged['status']}")


def enrich(a: argparse.Namespace) -> None:
    report = json.loads(Path(a.report).read_text())
    for corner in report["corners"]:
        vos = (corner.get("params") or {}).get("vos")
        got = _meas_map(corner)
        if corner.get("status") != "pass":
            continue
        if vos is None or "vos_op_v" not in got:
            corner["status"] = "fail"
            corner["diagnostics"] = [{"code": "derived_columns_missing",
                                      "message": "params.vos or vos_op_v absent"}]
            continue
        corner["measurements"].append(
            {"name": "vos_v", "value": float(vos),
             "spice": "the request's corners.params.vos for this point"})
        if abs(got["vos_op_v"] - float(vos)) > VOS_APPLIED_TOL_V:
            corner["status"] = "fail"
            corner["diagnostics"] = [{
                "code": "offset_not_applied",
                "message": f"Vos source carried {got['vos_op_v']!r} V, not the requested {vos!r} V",
            }]
    recount_report(report)
    write_enriched_report(report, a.output)


def spec(a: argparse.Namespace) -> None:
    data = json.loads(Path(a.spec).read_text())
    extra = data.get("extra_columns") or {}
    out: dict = {}
    for col in ("hbt_section", "mos_section", "res_section"):
        out[col] = {f"{label}_vos{tag}": v for label, v in extra[col].items() for _, tag in VOS}
    out["point_corner"] = {f"{label}_vos{tag}": label
                           for label in extra["hbt_section"] for _, tag in VOS}
    out["vos_tag"] = {f"{label}_vos{tag}": tag for label in extra["hbt_section"] for _, tag in VOS}
    out["msense_w"] = {f"{label}_vos{tag}": a.msense_w
                       for label in extra["hbt_section"] for _, tag in VOS}
    data["extra_columns"] = out
    seed_record = Path(a.seed_csv)
    if seed_record.stem != a.seed_record_id:
        raise SystemExit(
            f"offset_klt: the seed record is {seed_record.stem}, but the record spec's statement "
            f"about which amplifier the seeds' source simulated was written for "
            f"{a.seed_record_id} -- re-establish it before minting")
    data["Nodeset seed provenance"] = data["Nodeset seed provenance"].replace(
        "@@SEED_RECORD@@", f"sim/closed-loop-startup/records/{seed_record.name}")
    out = Path(a.output)
    out.write_text(fill_deck(json.dumps(data, indent=2), {}, "spec") + "\n")
    print(f"record spec at {out}")


def _point_of(row: dict) -> str:
    return row.get("point_corner") or row["corner_label"].rsplit("_vos", 1)[0]


def _sensitivity(rows: list[dict]) -> tuple[str, float | None]:
    """`(status, dVref/dVos)` of one PVT point: (vref(+Vos) - vref(-Vos)) /
    (2*Vos) over its PASS rows, the legacy runner's own derivation; the
    status is `ok` or names what a failed or rejected solve left missing."""
    by_tag = {r["vos_tag"]: r for r in rows}
    failed = [f"{tag}:{by_tag[tag]['status']}" for tag in ("0", "pos", "neg")
              if tag in by_tag and by_tag[tag]["status"] != "PASS"]
    if failed:
        return "; ".join(failed), None
    if any(tag not in by_tag for tag in ("pos", "neg")):
        return "incomplete", None
    try:
        pos, neg = (float(by_tag[tag]["vref_op_v"]) for tag in ("pos", "neg"))
        vos = float(by_tag["pos"]["vos_v"])
        sens = (pos - neg) / (2 * vos)
    except (KeyError, ValueError, ZeroDivisionError):
        return "incomplete", None
    return "ok", sens


def compare(a: argparse.Namespace) -> None:
    """Markdown: every point's vref and loop error in both records, then each
    point's dVref/dVos. A row present in only one record is named, never
    dropped, so missing coverage reads as such."""
    def load(path: str) -> dict[str, dict]:
        with open(path, newline="") as fh:
            return {row["corner_label"]: row for row in csv.DictReader(fh)}

    old, new = load(a.old_csv), load(a.new_csv)
    out = ["| point | Vos | status old | status new | vref_op_v old (V) | vref_op_v new (V) | vref drift (V) | loop_err_v old (V) | loop_err_v new (V) |",
           "|---|---|---|---|---:|---:|---:|---:|---:|"]
    for cid in list(old) + [c for c in new if c not in old]:
        o, n = old.get(cid), new.get(cid)
        if o is None or n is None:
            out.append(f"| `{cid}` | | {'-' if o is None else o['status']} | "
                       f"{'-' if n is None else n['status']} | | | | | |")
            continue
        drift = float(n["vref_op_v"]) - float(o["vref_op_v"])
        out.append(f"| `{cid}` | {n['vos_tag']} | {o['status']} | {n['status']} | "
                   f"{float(o['vref_op_v']):.6f} | {float(n['vref_op_v']):.6f} | {drift:+.6f} | "
                   f"{float(o['loop_err_v']):.3e} | {float(n['loop_err_v']):.3e} |")
    out += ["", "| point | dVref/dVos old (V/V) | dVref/dVos new (V/V) | drift (V/V) | drift (%) |",
            "|---|---:|---:|---:|---:|"]
    labels = list(dict.fromkeys([_point_of(r) for r in old.values()]
                                + [_point_of(r) for r in new.values()]))
    for label in labels:
        cells, values = [], []
        for table in (old, new):
            status, sens = _sensitivity([r for r in table.values() if _point_of(r) == label])
            cells.append(f"{sens:.4f}" if sens is not None else status)
            values.append(sens)
        if None in values:
            out.append(f"| `{label}` | {cells[0]} | {cells[1]} | | |")
            continue
        out.append(f"| `{label}` | {cells[0]} | {cells[1]} | {values[1] - values[0]:+.4f} | "
                   f"{100 * (values[1] - values[0]) / values[0]:+.2f} |")
    Path(a.output).write_text("\n".join(out) + "\n")
    print("\n".join(out))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--mode", choices=("sanity", "batch"), required=True)
    p.add_argument("--sanity-backend", choices=("local", "batch"), default="local")
    p.add_argument("--request-template", required=True)
    p.add_argument("--body-template", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--seed-csv", required=True)
    p.add_argument("--msense-w", required=True)
    p.add_argument("--osdi-dir")
    p.add_argument("--bundle")
    p.add_argument("--pdk")
    p.add_argument("--batch-pdk-root")
    p.add_argument("--batch-osdi-root", default="/opt/pdk")
    p.add_argument("--provision")
    p.set_defaults(fn=prepare)

    p = sub.add_parser("merge")
    p.add_argument("--manifest", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--expect-grid", required=True)
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(fn=merge)

    p = sub.add_parser("enrich")
    p.add_argument("report")
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(fn=enrich)

    p = sub.add_parser("spec")
    p.add_argument("spec")
    p.add_argument("--msense-w", required=True)
    p.add_argument("--seed-csv", required=True)
    p.add_argument("--seed-record-id", required=True)
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(fn=spec)

    p = sub.add_parser("compare")
    p.add_argument("--old-csv", required=True)
    p.add_argument("--new-csv", required=True)
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(fn=compare)

    a = ap.parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
