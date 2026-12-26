#!/usr/bin/env python3
"""`klt sim` plumbing for sim/trim-knob-jacobian (issue #975; the bench is #267).

The second-trim-knob Jacobian bench is a deterministic .op sweep over a KNOB
axis: {typ,bcs,wcs,sf,fs} x {2.97,3.30,3.63} V x {-40,27,125} C x 9 knob
points -- 405 points, one netlist per point. The shared PEX helpers
(gen_pex_batch_requests.py, merge_batch_shards.py's label grammar) know
process x supply x temperature only, so this module adds the knob axis
without touching them, the way sim/harness/trim_coverage_klt.py adds its
code axis. The grid is 10 requests: one body per process x two knob
families, each request sweeping the 3 x 3 temperature/supply grid natively:

* knobs A (trim_code), C (gctat) and D (ggain) are numeric parameters of ONE
  circuit, so they ride the request's `corners.params` rows
  (klayout-tools #3035): the seven points that differ only in those three
  top-level `.param`s are seven rows of one request;
* knob B (an rppd element added in SERIES with R2) is structural -- the
  as-built core has no such element and `base` IS the as-built core, which
  no parameter of one circuit can express -- so it is a second body family
  per variant, whose two rows alter its `r2t_l` length;
* `prepare` writes two requests + body variants per process -- the .nodeset
  seed (the process's 27 C / 3.30 V row) is baked into the body, and the
  temperature and supply axes ride the request's `corners.temperature_c` and
  `corners.supply_v` -- plus a manifest and expected-grid file; `--mode
  sanity` writes the one anchor point (the base knob at typ / 27 C / 3.30 V)
  instead, on the host by default or as a fleet request
  (`--sanity-backend batch`) through the same batch writer;
* `merge` (run after the runner's fixup_batch_report.py pass over each shard)
  identifies each point's knob from its request family and `corners.params`
  echo, relabels it as `<process>_<knob>` (the committed record's
  corner_label grammar) and merges with the grid stated explicitly
  (merge_batch_shards.merge);
* `enrich` forms dvsns_v and re-grades each point with the closed-loop
  verdict (sim/lib/pvt_verdict_common.sh's three criteria -- an .op has no
  settling pair);
* `jacobian` computes the per-(corner, supply) group columns and the G1-G4
  gates from a record's own rows -- a line-for-line port of the awk block in
  the legacy run_knob_jacobian.sh (removed in #975; see git history), cell
  formats included, so a `-jacobian.csv` of this path compares cell-for-cell
  with 20261002-131827-d770c09a's;
* `record` expands the record spec (the per-knob columns, and the
  nodeset-seed provenance of the report it is publishing) and publishes the
  record and its `-jacobian.csv` companion under ONE record id, or nothing: every simulated deck is first read back against the
  design netlists (the text `klt_sim_evidence.emit` is about to store, parsed
  with the format checker's own parser), then the companion is derived from
  the very rows the record CSV will hold and handed to `emit`, which installs
  both together (the #973 record path);
* `compare` sets a new `-jacobian.csv` beside the record it replaces, group
  by group at matching conditions, and reports drift, failed or rejected
  solves and missing coverage (issue #975's acceptance criteria);
* `verify-stored` checks a minted record's snapshots against the design
  netlists with the format checker's own parser and signature -- the D2
  freshness check a stored (DR-0015) record otherwise escapes, because its
  snapshots sit in the artifact store where the checker cannot read them.

Pure JSON/CSV transforms plus request/body text substitution: no simulator
is launched from here.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import klt_corner_bundle as bundle  # noqa: E402
import klt_sim_evidence as kse  # noqa: E402
import merge_batch_shards as mbs  # noqa: E402
import submission_identity as si  # noqa: E402
from enrich_pvt_report import (  # noqa: E402
    _meas_map,
    closed_loop_verdict_failures,
    recount_report,
    write_enriched_report,
)
from seed_deck import SEED_FIELDS, fill_deck, load_seeds, seed_row  # noqa: E402

VDDS = (2.97, 3.30, 3.63)
TEMPS = (-40, 27, 125)
TEMP_TRIM_C = 27
VREF_TARGET_V = 1.050
#: The seed row a process body carries: that process's PASS row at the trim
#: temperature and SEED_VDD. The temperature and supply axes ride the request
#: (`corners.temperature_c`; `corners.supply_v` alters the fixture's plain DC
#: source), so one body per process serves the whole 27-point PVT grid. The
#: `.nodeset` values are a convergence aid. Their rows differ by hundreds of
#: millivolts in some corners (fs); README.md "Grid" says where seed
#: independence was checked (typ) and where it is open.
SEED_TEMP_C = 27
SEED_VDD = 3.30
#: The stated whole-job wall bound of one fleet request (`batch.job_timeout_s`):
#: seven seeded `.op` units solve in seconds each; this is well inside the
#: fleet's 3600 s whole-job ceiling, which the serial bound would exceed on paper.
JOB_TIMEOUT_S = 1800

# Gate thresholds -- README.md "Pass/fail criteria", unchanged from the legacy runner.
PTAT_RATIO_TOL_PCT = 5.0      # G1 |ratio_A - dT/T| / (dT/T)
COLLINEAR_TOL = 0.02          # G2 |ratio_B - ratio_A|
INDEPENDENT_FLOOR = 0.30      # G3 |ratio_C - ratio_A|
LEVEL_ONLY_CAP = 0.05         # G4 |ratio_D|
LIN_DEV_CAP_PCT = 10.0        # G3 |c_ratio_2x - c_ratio| / c_ratio

#: knob id -> its setting, in the legacy CSV's own spelling
#: (`id|trim_code|r2_trim_l|gctat_gm|ggain_gm`, run_knob_jacobian.sh's
#: KNOB_POINTS). `none` = knob B inactive: no series element on the R2 branch.
#: Every setting moves the 27 C level by about +/-20 mV (README.md).
KNOB_POINTS: dict[str, tuple[str, str, str, str]] = {
    "base": ("128", "none", "0", "0"),
    "a_lo": ("120", "none", "0", "0"),
    "a_hi": ("136", "none", "0", "0"),
    "b_1": ("128", "4.42u", "0", "0"),
    "b_2": ("128", "8.84u", "0", "0"),
    "c_1": ("128", "none", "4.164e-7", "0"),
    "c_2": ("128", "none", "8.328e-7", "0"),
    "d_1": ("128", "none", "0", "2.765e-7"),
    "d_2": ("128", "none", "0", "5.530e-7"),
}
KNOB_ORDER = tuple(KNOB_POINTS)
#: The unique knob x temperature points of one complete (corner, supply) group.
GROUP_POINTS = len(KNOB_ORDER) * len(TEMPS)
#: The two request families. `main`: one body, the knob a `corners.params` row
#: over (trim_code, gctat, ggain). `b`: the series-element body, the knob a
#: row over r2t_l.
FAMILIES = {"main": ("base", "a_lo", "a_hi", "c_1", "c_2", "d_1", "d_2"), "b": ("b_1", "b_2")}
B_PARAM_NAME = "r2t_l"

R2_AS_BUILT = "XR2 sns2 cb2 sub! rppd w=2u l=82.7u m=1 b=0"
R2_SERIES = ("XR2 sns2 r2t sub! rppd w=2u l=82.7u m=1 b=0\n"
             "XR2T r2t cb2 sub! rppd w=2u l={r2t_l} m=1 b=0")
KNOB_B_INACTIVE = "* (knob B inactive in this family: no series element on the R2 branch)"

#: `corners.params` values are JSON numbers: `4.42u` -> 4.42e-6, `0` -> 0.
def _si(value: str) -> float:
    return float(value[:-1]) * 1e-6 if value.endswith("u") else float(value)


def knob_param_rows(family: str, knobs: tuple[str, ...] | None = None) -> dict[str, list[float]]:
    """The `corners.params` object of one family's request: equal-length
    arrays zipped by row, one row per knob point (`knobs`, default the
    family's own, in grid order)."""
    knobs = FAMILIES[family] if knobs is None else knobs
    if family == "b":
        return {B_PARAM_NAME: [_si(KNOB_POINTS[k][1]) for k in knobs]}
    return {
        "trim_code": [_si(KNOB_POINTS[k][0]) for k in knobs],
        "gctat": [_si(KNOB_POINTS[k][2]) for k in knobs],
        "ggain": [_si(KNOB_POINTS[k][3]) for k in knobs],
    }


def knob_of(family: str, params: dict) -> str:
    """The knob id a returned corner's `corners.params` echo names.

    The echo is the normalized scalar map klt sim reports per corner. In the
    `b` family only `r2t_l` is altered; in `main` the three knob `.param`s
    are. A corner whose echo matches no knob point of its family is refused:
    its knob column could not be labelled from evidence.
    """
    knobs = FAMILIES[family]
    if family == "b":
        got = params.get(B_PARAM_NAME)
        hits = [k for k in knobs if got is not None and float(got) == _si(KNOB_POINTS[k][1])]
    else:
        def matches(k: str) -> bool:
            code, _, gctat, ggain = KNOB_POINTS[k]
            return (params.get("trim_code") is not None and float(params["trim_code"]) == _si(code)
                    and params.get("gctat") is not None and float(params["gctat"]) == _si(gctat)
                    and params.get("ggain") is not None and float(params["ggain"]) == _si(ggain))
        hits = [k for k in knobs if matches(k)]
    if len(hits) != 1:
        raise SystemExit(f"trim_knob_jacobian_klt.py: corner of family {family!r} carries params "
                         f"{params!r}, which names {len(hits)} knob points (want exactly one of "
                         f"{knobs}) -- worker image predates corners.params, or a row drifted?")
    return hits[0]


def shard_plan() -> list[str]:
    """The process labels, one body variant each, in grid order."""
    return list(bundle.CORNER_SECTIONS)


def shard_id(label: str, family: str) -> str:
    return f"{label}-{family}"


def point_id(label: str, knob: str, temp: float, vdd: float) -> str:
    return f"{label}_{knob}_{temp:g}c_{vdd:.2f}v"


def expected_points() -> list[str]:
    return [point_id(label, knob, temp, vdd)
            for label in bundle.CORNER_SECTIONS for vdd in VDDS for temp in TEMPS
            for knob in KNOB_ORDER]


def body_text(template: str, osdi: str, label: str,
              msense_w: str, seeds: dict, seed_csv: str, family: str) -> str:
    row = seed_row(seeds, label, SEED_TEMP_C, f"{SEED_VDD:.2f}", seed_csv)
    mapping = {"@@OSDI_DIR@@": osdi, "@@VDD@@": f"{SEED_VDD:.2f}", "@@MSENSE_W@@": msense_w,
               "@@R2_BRANCH@@": R2_SERIES if family == "b" else R2_AS_BUILT,
               "@@KNOB_B_PARAM@@": f".param {B_PARAM_NAME}={KNOB_POINTS['b_1'][1]}"
               if family == "b" else KNOB_B_INACTIVE}
    mapping.update({token: row[field] for token, field in SEED_FIELDS})
    return fill_deck(template, mapping, "body")


def _write_batch_request(work: Path, req_tmpl: str, body_tmpl: str, seeds: dict,
                         a: argparse.Namespace, *, label: str,
                         family: str, body_name: str, req_name: str,
                         knobs: tuple[str, ...] | None = None) -> None:
    """Write one fleet-shaped body + request for (label, vdd, temp, family):
    the body against the runner image's OSDI root, ending in the per-process
    `.lib` bridge, and the request pointing at it. The one writer behind
    `prepare --mode batch` and the batch-backed sanity point."""
    hbt, mos, res = bundle.CORNER_SECTIONS[label]
    models_dir = f"{a.batch_pdk_root}/{a.pdk}/libs.tech/ngspice/models"
    osdi = f"{a.batch_osdi_root}/{a.pdk}/libs.tech/ngspice/osdi"
    text = body_text(body_tmpl, osdi, label, a.msense_w, seeds, a.seed_csv, family)
    text += f"""
* Batch mode only (the per-process bridge, issue #278): the two families the
* request's single models.lib cannot reach, as selection-form `.lib` cards
* against the image's baked PDK root. Corner: {label}; knob family: {family};
* the temperature and supply axes ride the request (corners.temperature_c,
* corners.supply_v over Vvdd), the body's defaults are the seed row's
* ({SEED_TEMP_C} C, {SEED_VDD:.2f} V).
.lib "{models_dir}/cornerMOShv.lib" {mos}
.lib "{models_dir}/cornerRES.lib" {res}
"""
    body = work / body_name
    body.write_text(text)
    req = json.loads(fill_deck(req_tmpl, {
        "@@BODY@@": str(body), "@@CORNER_BUNDLE@@": "UNUSED-BATCH"}, "request"))
    req["backend"] = "batch"
    req["models"] = {"pdk": a.pdk, "lib": "libs.tech/ngspice/models/cornerHBT.lib"}
    req["corners"]["process"] = [hbt]
    req["corners"]["temperature_c"] = list(TEMPS)
    req["corners"]["supply_v"] = {"Vvdd": list(VDDS)}
    req["corners"]["params"] = knob_param_rows(family, knobs)
    # The caller's whole-job bound (#5544): a fleet job's units run concurrently,
    # so the serial bound (timeout_s x 7 units + 120 s = 6420 s) would exceed the
    # fleet's 3600 s ceiling on paper and draw a shard-the-request warning for
    # seven seeded .op points that solve in seconds each. Stated, not raised:
    # the harness still kills a job that actually runs past it.
    req["batch"] = {"provision_script_path": a.provision, "job_timeout_s": JOB_TIMEOUT_S}
    (work / req_name).write_text(fill_deck(json.dumps(req, indent=2), {}, "request") + "\n")


def _fill_request(path: Path, req_tmpl: str, body: Path, models_lib: str,
                  a: argparse.Namespace, *, hbt: str, temp: int, vdds: tuple[float, ...],
                  params: dict, local: bool = False) -> str:
    """The sanity point's request: the template with its corners rewritten to
    one unit (typ, the trim temperature, `vdds`, one `params` row). The batch
    form carries the fleet's models/provision keys; the local form points at
    the host's corner bundle."""
    req = json.loads(fill_deck(req_tmpl, {"@@BODY@@": str(body), "@@CORNER_BUNDLE@@": models_lib},
                               "request"))
    req["corners"]["process"] = [hbt]
    req["corners"]["temperature_c"] = [temp]
    req["corners"]["supply_v"] = {"Vvdd": list(vdds)}
    req["corners"]["params"] = params
    if not local:
        req["backend"] = "batch"
        req["models"] = {"pdk": a.pdk, "lib": "libs.tech/ngspice/models/cornerHBT.lib"}
        req["batch"] = {"provision_script_path": a.provision, "job_timeout_s": JOB_TIMEOUT_S}
    return fill_deck(json.dumps(req, indent=2), {}, "request") + "\n"


def prepare(a: argparse.Namespace) -> None:
    work = Path(a.work)
    req_tmpl = Path(a.request_template).read_text()
    body_tmpl = Path(a.body_template).read_text()
    seeds = load_seeds(a.seed_csv)

    if a.mode == "sanity":
        if a.sanity_backend == "batch":
            _write_batch_request(work, req_tmpl, body_tmpl, seeds, a, label="typ",
                                 family="main", knobs=("base",),
                                 body_name="body-sanity-batch.spice", req_name="request.json")
            # still ONE unit: the anchor supply only
            (work / "request.json").write_text(_fill_request(
                work / "request.json", req_tmpl, work / "body-sanity-batch.spice",
                "UNUSED-BATCH", a, hbt=bundle.CORNER_SECTIONS["typ"][0], temp=TEMP_TRIM_C,
                vdds=(SEED_VDD,),
                params={"trim_code": [128], "gctat": [0], "ggain": [0]}))
            return
        body = work / "body.spice"
        body.write_text(body_text(body_tmpl, a.osdi_dir, "typ",
                                  a.msense_w, seeds, a.seed_csv, "main"))
        (work / "request.json").write_text(_fill_request(
            work / "request.json", req_tmpl, body, a.bundle, a, hbt="typ", temp=TEMP_TRIM_C,
            vdds=(SEED_VDD,), params={"trim_code": [128], "gctat": [0], "ggain": [0]},
            local=True))
        return

    rows: list[str] = []
    for label in shard_plan():
        for family in FAMILIES:
            sid = shard_id(label, family)
            _write_batch_request(work, req_tmpl, body_tmpl, seeds, a, label=label,
                                 family=family, body_name=f"body-{sid}.spice",
                                 req_name=f"request-{sid}.json")
            rows.append("\t".join([
                sid, label, family, f"request-{sid}.json",
                f"report-{sid}.json", f"artifacts-{sid}", f"body-fixed-{sid}.spice",
                f"report-{sid}-fixed.json", f"decks-fixed-{sid}", ",".join(FAMILIES[family]),
            ]))
    (work / "manifest.tsv").write_text("\n".join(rows) + "\n")
    (work / "expected-grid.json").write_text(
        json.dumps({"points": expected_points()}, indent=2) + "\n")
    print(f"prepared {len(rows)} requests / {len(expected_points())} points")


def submitted_seed(report_path: Path) -> dict[str, str]:
    """`{name, sha256}` of the seed record one shard was SUBMITTED with, read
    from its committed submission identity (#332) after the submitted body is
    re-verified against it. A shard without one is refused: nothing else says
    which DUT and which seeds that report ran, and the opt-in that accepts
    unbound reports elsewhere (KLT_SIM_ALLOW_UNBOUND_REPORTS) does not mint
    this bench's evidence."""
    try:
        si.snapshot_body(report_path)
    except si.IdentityError as exc:
        raise SystemExit(f"trim_knob_jacobian_klt.py: {report_path.name} has no verified submitted "
                         f"body ({exc}) -- redispatch in a new work dir") from None
    ident = json.loads(si.sidecar_path(report_path).read_text(encoding="utf-8"))
    seeds = [(n, h) for n, h in ident.get("extras", {}).items() if n.endswith(".csv")]
    if len(seeds) != 1:
        raise SystemExit(f"trim_knob_jacobian_klt.py: {report_path.name}'s submission identity names "
                         f"{len(seeds)} seed records; want exactly one")
    return {"name": seeds[0][0], "sha256": seeds[0][1]}


def require_submitted_body(report: dict, report_path: Path, source: str) -> None:
    """The report's own netlist digest must be the body its shard was submitted
    with. `typ`, `fs` and `sf` share one HBT section, so the process check alone
    cannot tell their responses apart; fixup then repoints the decks at the
    slot's local body, which would label another shard's measurements with it.
    `klt` stamps the digest on the submitting side: it says which submission a
    report answers, not what the worker executed. Call after `submitted_seed`,
    which verifies the identity's snapshot."""
    ident = json.loads(si.sidecar_path(report_path).read_text(encoding="utf-8"))
    want = ident["closure"][ident["body"]]
    got = (report.get("environment") or {}).get("netlist_sha256")
    if got != want:
        raise SystemExit(f"trim_knob_jacobian_klt.py: {source} reports netlist_sha256 {got!r}, but "
                         f"{report_path.name} was submitted with body {want} -- these are not this "
                         "shard's measurements")


def require_grid_axes(corner: dict, source: str) -> None:
    """The returned rail name and numeric axes, compared exactly against the
    requested grid. Point ids drop the rail name and round the voltage, so this
    runs before one is formatted."""
    supplies = corner.get("supply_v") or {}
    temp = corner.get("temperature_c")
    if sorted(supplies) != ["Vvdd"] or supplies["Vvdd"] not in VDDS or temp not in TEMPS:
        raise SystemExit(f"trim_knob_jacobian_klt.py: {source}: corner {corner.get('corner_id')!r} "
                         f"ran at supply {supplies}, {temp!r} C, not a requested point "
                         f"(Vvdd in {VDDS}, temperature in {TEMPS})")


def merge(a: argparse.Namespace) -> None:
    work = Path(a.work)
    paths: list[str] = []
    seeds: set[tuple[str, str]] = set()
    for line in Path(a.manifest).read_text().splitlines():
        sid, label, family, _req, rep, _art, _body, fixed, _decks, _knobs = line.split("\t")
        seed = submitted_seed(work / rep)
        seeds.add((seed["name"], seed["sha256"]))
        report = json.loads((work / fixed).read_text())
        require_submitted_body(report, work / rep, fixed)
        for corner in report.get("corners", []):
            bundle.require_dispatched_process(corner, label, fixed)
            require_grid_axes(corner, fixed)
            knob = knob_of(family, corner.get("params") or {})
            new = f"{label}_{knob}"
            # the supply axis is the corner's own (corners.supply_v): only the
            # process token of the id is rewritten, to this repo's grammar
            corner["corner_id"] = f"{new}{corner['corner_id'][corner['corner_id'].find('/'):]}"
            corner["process"] = new
        out = work / f"relabelled-{sid}.json"
        out.write_text(json.dumps(report, indent=2) + "\n")
        paths.append(str(out))
    if len(seeds) != 1:
        raise SystemExit("trim_knob_jacobian_klt.py: the shards were submitted with different seed "
                         f"records {sorted(seeds)}; one record cannot attribute them")
    expected = mbs.load_expected(a.expect_grid)
    merged = mbs.merge(paths, expected)
    # The shards concatenate family by family (seven main knobs, then the two
    # B ones per variant); the committed record reads in the legacy grid
    # order -- corner, supply, temperature, then the nine knobs as
    # run_knob_jacobian.sh listed them -- so a reader can set the two records'
    # CSVs side by side. A reorder only: every corner keeps its own
    # measurements, status and artifacts, and the summaries are rebuilt.
    merged["corners"].sort(key=_grid_key)
    mbs.refresh_rollup(merged)
    # The seed attribution travels with the completed report: a later (refused)
    # retry in the same work dir cannot re-label these measurements.
    merged["nodeset_seed"] = dict(zip(("name", "sha256"), next(iter(seeds))))
    Path(a.output).write_text(json.dumps(merged, indent=2) + "\n")
    print(f"merged {len(merged['corners'])} points: {merged['status']}")


def _grid_key(corner: dict) -> tuple[int, float, float, int]:
    process, knob = split_label(corner["process"])
    return (list(bundle.CORNER_SECTIONS).index(process),
            next(iter(corner["supply_v"].values())), corner["temperature_c"],
            KNOB_ORDER.index(knob))


def split_label(label: str) -> tuple[str, str]:
    """`<process>_<knob>` -> (process, knob); refuses anything else."""
    for process in bundle.CORNER_SECTIONS:
        if label.startswith(process + "_") and label[len(process) + 1:] in KNOB_POINTS:
            return process, label[len(process) + 1:]
    raise SystemExit(f"trim_knob_jacobian_klt.py: corner label {label!r} is not "
                     "<process>_<knob>")


def grade_closed_loop(report: dict) -> None:
    """Derive `dvsns_v` and apply the closed-loop verdict to every passing
    corner, in place. Idempotent: `enrich` writes the graded report, and
    `record` applies it again to whatever report it is handed, so an open-loop
    solve cannot publish as PASS."""
    for corner in report["corners"]:
        split_label(corner["process"])   # refuses a label that is not <process>_<knob>
        require_grid_axes(corner, "report")
        if corner.get("status") != "pass":
            continue
        got = _meas_map(corner)
        need = ("sns1_v", "sns2_v", "fb_v", "det_v", "i_mkfb_a", "vref_v", "vbeq3_v")
        if any(k not in got for k in need):
            corner["status"] = "fail"
            corner["diagnostics"] = [{"code": "derived_columns_missing", "message": "operands absent"}]
            continue
        dvsns = abs(got["sns1_v"] - got["sns2_v"])
        corner["measurements"] = [m for m in corner["measurements"] if m["name"] != "dvsns_v"]
        corner["measurements"].append(
            {"name": "dvsns_v", "value": dvsns,
             "spice": "derived: |sns1_v - sns2_v| (see sim/harness/trim_knob_jacobian_klt.py)"})
        vdd = next(iter(corner["supply_v"].values()))
        failed = closed_loop_verdict_failures(got["det_v"], got["i_mkfb_a"],
                                               dvsns, got["fb_v"], vdd)
        if failed:
            corner["status"] = "fail"
            corner["diagnostics"] = [{"code": "closed_loop_verdict", "message": "; ".join(failed)}]
    recount_report(report)


def enrich(a: argparse.Namespace) -> None:
    report = json.loads(Path(a.report).read_text())
    grade_closed_loop(report)
    write_enriched_report(report, a.output)


# --- record spec ---------------------------------------------------------------

#: The nodeset-seed provenance tokens the committed record spec carries
#: (`spec` fills them from the seed record it was handed).
SEED_TOKENS = ("@@SEED_RECORD@@", "@@SEED_GIT_SHA@@", "@@SEED_AMP_GEOMETRY@@",
               "@@SEED_AMP_RELATION@@")
SEED_RECORDS = "sim/closed-loop-startup/records"
SEED_BODY = "sim/closed-loop-startup/testbench/closed_loop_startup.body.spice.tmpl"
_XMN_RE = re.compile(r"^XMN[1-4]\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+w=(\S+)\s+l=(\S+)", re.M)


def _xmn_geometry(body_text: str, where: str) -> str:
    """`XMN1-XMN4 w=<w> l=<l>` of a startup body template's four NMOS mirror
    cards, which must be identical to one another."""
    geometries = _XMN_RE.findall(body_text)
    if len(geometries) != 4 or len(set(geometries)) != 1:
        raise SystemExit(f"trim_knob_jacobian_klt.py: {where} carries XMN1-XMN4 "
                         f"geometries {geometries!r}; want four identical cards")
    w, length = geometries[0]
    return f"XMN1-XMN4 w={w} l={length}"


def seed_amplifier_geometry(repo_root: Path, seed_csv: Path) -> str:
    """`XMN1-XMN4 w=<w> l=<l>` as the startup bench's body template carried
    them at the seed record's own commit (the record id's sha is the tree the
    record was minted from), so the record states which amplifier its seeds
    were taken from rather than assuming it. Fails closed: a seed record
    whose amplifier cannot be read is not described.
    """
    sha = seed_csv.stem.rsplit("-", 1)[-1]
    shown = subprocess.run(["git", "-C", str(Path(repo_root).resolve()), "show", f"{sha}:{SEED_BODY}"],
                           capture_output=True, text=True, check=False)
    if shown.returncode != 0:
        raise SystemExit(f"trim_knob_jacobian_klt.py: cannot read {SEED_BODY} at {sha} "
                         f"({shown.stderr.strip()}) -- the seed record's amplifier is unknown")
    return _xmn_geometry(shown.stdout, f"{SEED_BODY} at {sha}")


def seed_git_sha(repo_root: Path, seed_csv: Path) -> str:
    """The commit that last touched the seed record, in the repo it sits in."""
    root = Path(repo_root).resolve()
    shown = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%h",
                            "--", str(seed_csv.resolve().relative_to(root))],
                           capture_output=True, text=True, check=False)
    return shown.stdout.strip() or "unknown"


def bound_seed_csv(repo_root: Path, report: dict) -> Path:
    """The seed record the completed report was submitted with (`merge` wrote
    its name and hash), refused unless the committed file still has that hash."""
    seed = report.get("nodeset_seed")
    if not seed:
        raise SystemExit("trim_knob_jacobian_klt.py: the report carries no nodeset_seed "
                         "binding -- it was not merged from verified submissions")
    path = Path(repo_root).resolve() / SEED_RECORDS / Path(seed["name"]).name
    if not path.is_file() or si.sha256_file(path) != seed["sha256"]:
        raise SystemExit(f"trim_knob_jacobian_klt.py: seed record {path} is missing or differs from "
                         "the one the report was submitted with")
    return path


def seed_relation(repo_root: Path, seed_geometry: str) -> str:
    """How the seed record's amplifier compares with this record's DUT."""
    amp = Path(repo_root) / "design/netlist/bandgap_amp.spice"
    dut = _xmn_geometry(amp.read_text(encoding="utf-8"), str(amp))
    if seed_geometry == dut:
        return "the same XMN geometry as this record's DUT"
    return f"NOT this record's DUT geometry ({dut})"


def _fill_tokens(text: str, mapping: dict[str, str]) -> str:
    for token, value in mapping.items():
        text = text.replace(token, value)
    left = sorted(set(re.findall(r"@@[A-Z0-9_]+@@", text)))
    if left:
        raise SystemExit(f"trim_knob_jacobian_klt.py: record spec has unfilled placeholders: {left}")
    return text


def expand_spec(data: dict, report: dict, repo_root: Path, msense_w: str) -> dict:
    """The record spec template expanded for `report`: the per-knob columns,
    and the seed provenance of that very parsed report (never of a second read
    or of a separately generated spec)."""
    extra = data.get("extra_columns") or {}
    out: dict = {}
    for col, per_label in extra.items():
        out[col] = {f"{label}_{knob}": v for label, v in per_label.items() for knob in KNOB_ORDER}
    out["msense_w"] = {f"{label}_{knob}": msense_w
                       for label in bundle.CORNER_SECTIONS for knob in KNOB_ORDER}
    for index, col in enumerate(("knob_id", "trim_code", "r2_trim_l", "gctat_gm", "ggain_gm")):
        out[col] = {f"{label}_{knob}": knob if index == 0 else KNOB_POINTS[knob][index - 1]
                    for label in bundle.CORNER_SECTIONS for knob in KNOB_ORDER}
    data["extra_columns"] = out
    seed_csv = bound_seed_csv(repo_root, report)
    geometry = seed_amplifier_geometry(repo_root, seed_csv)
    text = json.dumps(data)
    text = _fill_tokens(text, {
        "@@SEED_RECORD@@": seed_csv.name,
        "@@SEED_GIT_SHA@@": seed_git_sha(repo_root, seed_csv),
        "@@SEED_AMP_GEOMETRY@@": geometry,
        "@@SEED_AMP_RELATION@@": seed_relation(repo_root, geometry),
    })
    return json.loads(text)


# --- Jacobian analysis ---------------------------------------------------------

JACOBIAN_HEADER = [
    "corner_label", "vdd_v", "group_status", "n_pass", "n_grid", "base_vref27_v",
    "base_drift_hot_v", "base_drift_hot_pct", "ratio_ptat_pred", "ratio_ctat_pred",
    "a_dlevel_mv", "a_ddrift_mv", "a_ratio", "a_ratio_lo", "a_dev_vs_pred_pct",
    "b_dlevel_mv", "b_ddrift_mv", "b_ratio", "b_ratio_2x", "b_minus_a",
    "c_dlevel_mv", "c_ddrift_mv", "c_ratio", "c_ratio_2x", "c_lin_dev_pct",
    "c_dev_vs_pred_pct", "c_minus_a", "d_dlevel_mv", "d_ddrift_mv", "d_ratio", "d_ratio_2x",
    "a_ratio_cold", "c_ratio_cold", "tc_gain_level_neutral",
]
#: Per-cell printf specs of the legacy awk block, in column order after
#: n_pass/n_grid. c_ratio is %.6f where c_ratio_2x is %.4f -- the legacy
#: format, kept so the two records' digests compare cell for cell.
_JACOBIAN_FORMATS = (
    ["%.9g"] * 2 + ["%.6f"] * 7 + ["%.4f"] + ["%.6f"] * 8 + ["%.4f"] * 2 + ["%.6f"] * 9
)


def _group_rows(rows: list[dict], label: str, vdd: str) -> list[dict]:
    """A record's point rows of one (corner, supply) group."""
    return [r for r in rows if r["corner_label"].startswith(f"{label}_")
            and r["corner_label"][len(label) + 1:] in KNOB_POINTS and r["vdd_v"] == vdd]


def _pass_points(rows: list[dict]) -> set[tuple[str, float]]:
    """The unique (knob, temperature) points one group's rows hold as PASS."""
    return {(split_label(r["corner_label"])[1], float(r["temp_c"]))
            for r in rows if r["status"] == "PASS"}


def _group_complete(rows: list[dict]) -> bool:
    """Exactly one PASS row for every knob x temperature point: a duplicate
    row never stands in for a missing one."""
    return len(rows) == GROUP_POINTS and _pass_points(rows) == {
        (knob, temp) for knob in KNOB_ORDER for temp in TEMPS}


def _jacobian_group(rows: list[dict]) -> tuple[str, list[str]]:
    """(group_status, cells after n_pass/n_grid, raw values) for one
    corner/supply group, from this run's own PASS rows:
        L(k)  = vref(knob k, 27 C)                 -- the level leg
        Dh(k) = vref(k, 125 C) - vref(k, 27 C)     -- the hot drift leg
        Dc(k) = vref(k, -40 C) - vref(k, 27 C)     -- the cold drift leg
        dlevel(k) = L(k) - L(base)   ddrift(k) = Dh(k) - Dh(base)
        ratio(k)  = ddrift(k) / dlevel(k)          <- offset-to-drift conversion
    """
    v: dict[tuple[str, float], float] = {}
    q: dict[tuple[str, float], float] = {}
    for r in rows:
        if r["status"] == "PASS":
            _p, knob = split_label(r["corner_label"])
            t = float(r["temp_c"])
            v[(knob, t)] = float(r["vref_v"])
            q[(knob, t)] = float(r["vbeq3_v"])
    if not _group_complete(rows):
        # Incomplete group (a non-convergent point): zeros, which the gates
        # below fail through n_pass/n_grid.
        return "FAIL", ["0"] * 29

    def lvl(k: str) -> float:
        return v[(k, 27)]

    def dh(k: str) -> float:
        return v[(k, 125)] - v[(k, 27)]

    def dc(k: str) -> float:
        return v[(k, -40)] - v[(k, 27)]

    def dlev(k: str) -> float:
        return lvl(k) - lvl("base")

    def ddh(k: str) -> float:
        return dh(k) - dh("base")

    def ddc(k: str) -> float:
        return dc(k) - dc("base")

    def rat(k: str) -> float:
        # A knob that does not move the level has no secant: nan, which fails.
        return ddh(k) / dlev(k) if dlev(k) != 0 else math.nan

    def ratc(k: str) -> float:
        return ddc(k) / dlev(k) if dlev(k) != 0 else math.nan

    ratio_ptat = 398.15 / 300.15 - 1
    # undefined (no VBE at trim, or a zero CTAT prediction) is nan, which fails
    q27 = q[("base", 27)]
    ratio_ctat = (q[("base", 125)] - q27) / q27 if q27 != 0 else math.nan
    a_r, a_rlo = rat("a_hi"), rat("a_lo")
    b_r, b_r2 = rat("b_1"), rat("b_2")
    c_r, c_r2 = rat("c_1"), rat("c_2")
    d_r, d_r2 = rat("d_1"), rat("d_2")
    c_lin = 100 * (c_r2 - c_r) / c_r if c_r != 0 else math.nan
    c_dev = 100 * (c_r - ratio_ctat) / ratio_ctat if ratio_ctat != 0 else math.nan
    values = [
        lvl("base"), dh("base"), 100 * dh("base") / VREF_TARGET_V,
        ratio_ptat, ratio_ctat,
        1e3 * dlev("a_hi"), 1e3 * ddh("a_hi"), a_r, a_rlo, 100 * (a_r - ratio_ptat) / ratio_ptat,
        1e3 * dlev("b_1"), 1e3 * ddh("b_1"), b_r, b_r2, b_r - a_r,
        1e3 * dlev("c_1"), 1e3 * ddh("c_1"), c_r, c_r2, c_lin, c_dev, c_r - a_r,
        1e3 * dlev("d_1"), 1e3 * ddh("d_1"), d_r, d_r2,
        ratc("a_hi"), ratc("c_1"), a_r - c_r,
    ]
    cells = [fmt % value for fmt, value in zip(_JACOBIAN_FORMATS, values, strict=True)]
    # The gates read the CSV's own cells, as the legacy shell did (it compared
    # the formatted strings), so the verdict is reproducible from the file.
    def cell(name: str) -> float:
        return float(cells[JACOBIAN_HEADER.index(name) - 5])

    status = "PASS"
    # nan compares False against every threshold, so refuse it explicitly.
    if a_r == 0 or not all(map(math.isfinite, values)):
        status = "FAIL"
    else:
        if abs(cell("a_dev_vs_pred_pct")) > PTAT_RATIO_TOL_PCT:       # G1
            status = "FAIL"
        if abs(cell("b_minus_a")) > COLLINEAR_TOL:                     # G2
            status = "FAIL"
        if (abs(cell("c_minus_a")) < INDEPENDENT_FLOOR or cell("c_ratio") >= 0
                or abs(cell("c_lin_dev_pct")) > LIN_DEV_CAP_PCT):     # G3
            status = "FAIL"
        if abs(cell("d_ratio")) > LEVEL_ONLY_CAP:                      # G4
            status = "FAIL"
    return status, cells


def jacobian_table(rows: list[dict]) -> list[list[str]]:
    """The `-jacobian.csv`: its header and one row per (corner, supply) group
    in grid order, from a record's own point rows (`corner_label`, `temp_c`,
    `vdd_v`, `status`, `vref_v`, `vbeq3_v`)."""
    out = [JACOBIAN_HEADER]
    for label in bundle.CORNER_SECTIONS:
        for vdd in VDDS:
            grp = _group_rows(rows, label, f"{vdd:.2f}")
            n_pass = len(_pass_points(grp))
            status, cells = _jacobian_group(grp)
            out.append([label, f"{vdd:.2f}", status, str(n_pass), str(len(grp))] + cells)
    return out


def gate_failures(table: list[list[str]]) -> int:
    """How many groups FAIL the G1-G4 gates (an incomplete group is one)."""
    status = JACOBIAN_HEADER.index("group_status")
    return sum(1 for row in table[1:] if row[status] == "FAIL")


def _csv_bytes(table: list[list[str]]) -> bytes:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(table)
    return buf.getvalue().encode("utf-8")


def jacobian(a: argparse.Namespace) -> None:
    """Write a record's `-jacobian.csv` beside it. (`record` derives the same
    table before publishing and installs it under the record's own id.)"""
    with Path(a.csv).open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    table = jacobian_table(rows)
    Path(a.output).write_bytes(_csv_bytes(table))
    print(f"jacobian analysis: {Path(a.output).name}: {gate_failures(table)}/15 groups FAIL the gates")


# --- stored snapshots against the design (#975) -------------------------------

#: The committed schematic netlists the record's provenance names, in the
#: order the body carries them.
DUT_NETLISTS = ("design/netlist/bandgap_core.spice", "design/netlist/bandgap_trim.spice",
                "design/netlist/bandgap_amp.spice", "design/netlist/bandgap_startup.spice")
#: The amplifier cards the issue names, read back from every snapshot.
AMP_CARDS = ("XMTAIL", "XMP1", "XMP2", "XMP3", "XMP4", "XMN1", "XMN2", "XMN3", "XMN4")


def _checker():
    """The format checker's own parser and signature (D2), so this says what
    `check_evidence_formats.py` would say if it could read a stored record.
    The checker is this module's own repo-mate, wherever it is run from."""
    scripts = str(Path(__file__).resolve().parents[2] / ".github" / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from _evidence_sim_freshness import dut_signature, resolve_mask_options, spice_instances
    return dut_signature, resolve_mask_options, spice_instances


def _amp_geometry(devices: dict) -> str:
    """`XMTAIL/XMP1-4 w,l; XMN1-4 w,l` of a parsed deck, or what is missing."""
    seen = []
    for name in AMP_CARDS:
        if name not in devices:
            seen.append(f"{name}<absent>")
            continue
        _model, params = devices[name]
        seen.append(f"{name} {params.get('w', '?')}/{params.get('l', '?')}")
    return "; ".join(seen)


def design_signatures(repo_root: Path, nets=DUT_NETLISTS) -> dict[str, tuple[dict, str]]:
    """Each design netlist's resolved device set and signature, derived from
    the committed file exactly as the format checker's D2 freshness check
    derives them."""
    dut_signature, resolve_mask_options, spice_instances = _checker()
    out: dict[str, tuple[dict, str]] = {}
    for rel in nets:
        text = (repo_root / rel).read_text(encoding="utf-8")
        dut, _dropped = resolve_mask_options(spice_instances(text), text)
        if not dut:
            raise SystemExit(f"trim_knob_jacobian_klt.py: {rel} holds no device instances to compare")
        out[rel] = (dut, dut_signature(dut))
    return out


def design_msense_width(repo_root: Path) -> str:
    """XMSENSE's `w=` as the committed startup netlist carries it."""
    devices, _sig = design_signatures(repo_root, DUT_NETLISTS[-1:])[DUT_NETLISTS[-1]]
    width = devices["XMSENSE"][1].get("w") if "XMSENSE" in devices else None
    if not width:
        raise SystemExit(f"trim_knob_jacobian_klt.py: {DUT_NETLISTS[-1]} has no XMSENSE w=")
    return str(width)


def deck_mismatches(devices: dict, expected: dict[str, tuple[dict, str]]) -> list[str]:
    """The design netlists a parsed deck does not carry device for device."""
    dut_signature, _resolve, _instances = _checker()
    return [rel for rel, (dut, sig) in expected.items() if dut_signature(dut, devices) != sig]


def require_simulated_decks(snapshots: dict[str, str], repo_root: Path) -> str:
    """Refuse unless every corner's SIMULATED deck carries the design netlists.

    This is the D2 freshness check a stored (DR-0015) record escapes, moved in
    front of publication: `klt_sim_evidence.emit` hands over the very snapshot
    texts it is about to store (no deck file is reopened), each is
    parsed with the checker's own `spice_instances` / `dut_signature`. A
    campaign of a superseded DUT therefore publishes nothing at all. Returns
    the amplifier geometry every deck carries; raises SystemExit otherwise.
    """
    _dut_signature, _resolve, spice_instances = _checker()
    expected = design_signatures(repo_root)
    amps: set[str] = set()
    for cid, text in snapshots.items():
        devices = spice_instances(text)
        amps.add(_amp_geometry(devices))
        bad = deck_mismatches(devices, expected)
        if bad:
            raise SystemExit(
                f"trim_knob_jacobian_klt.py: corner {cid}'s simulated deck does not carry "
                f"{', '.join(bad)} device for device (its amplifier: {_amp_geometry(devices)}) -- "
                "refusing to publish a record of a superseded DUT")
    amp_rel = next((r for r in expected if r.endswith("bandgap_amp.spice")), None)
    design_amp = _amp_geometry(expected[amp_rel][0]) if amp_rel else None
    if len(amps) != 1 or (design_amp is not None and amps != {design_amp}):
        raise SystemExit(f"trim_knob_jacobian_klt.py: the simulated decks carry {len(amps)} amplifier "
                         f"geometries {sorted(amps)}; {amp_rel} reads {design_amp}")
    print(f"simulated decks: {len(snapshots)} read back against {', '.join(expected)}; "
          f"amplifier in every one: {design_amp}")
    return design_amp or ""


def verify_stored(a: argparse.Namespace) -> int:
    """Check a STORED record's netlist snapshots against the design netlists.

    `.github/scripts/check_evidence_formats.py`'s D2 freshness check compares a
    record's snapshots device by device with the `design/` netlists it names,
    but a record minted after DR-0015 keeps its snapshots in the artifact
    store, where D2 cannot read them, and reports "DUT freshness not
    checked". This closes that gap for one record: it restores the snapshots
    hash-verified (`klt artifact get --all`), parses each with the checker's
    own `spice_instances`, and compares each named netlist's resolved device
    signature (`dut_signature`) with the committed file's. Prints the
    amplifier geometry every snapshot carries. Exit 1 on any mismatch.
    """
    repo_root = Path(a.repo_root).resolve()
    _dut_signature, _resolve, spice_instances = _checker()
    manifest = Path(a.manifest).resolve()
    prefix = f"sim/{a.experiment}/netlist-snapshots/{a.record_id}/"
    entries = json.loads(manifest.read_text(encoding="utf-8"))["entries"]
    names = [e["name"] for e in entries if e["name"].startswith(prefix) and e["name"].endswith(".spice")]
    if not names:
        raise SystemExit(f"trim_knob_jacobian_klt.py: {manifest.name} names no snapshot under {prefix}")
    expected = design_signatures(repo_root, a.dut or DUT_NETLISTS)
    klt = a.klt or shutil.which("klt")
    if not klt:
        raise SystemExit("trim_knob_jacobian_klt.py: klt not found (pass --klt)")
    with tempfile.TemporaryDirectory() as td:
        got = subprocess.run([klt, "artifact", "get", str(manifest), "--all", "--prefix", prefix,
                              "-o", td], capture_output=True, text=True, check=False)
        if got.returncode != 0:
            raise SystemExit(f"trim_knob_jacobian_klt.py: klt artifact get failed ({got.returncode}): "
                             f"{got.stderr.strip()[:400]}")
        snapshots = sorted((Path(td) / prefix).glob("*.spice"))
        if len(snapshots) != len(names):
            raise SystemExit(f"trim_knob_jacobian_klt.py: restored {len(snapshots)} of {len(names)} "
                             f"snapshots under {prefix}")
        mismatches: list[str] = []
        amps: set[str] = set()
        for snap in snapshots:
            devices = spice_instances(snap.read_text(encoding="utf-8"))
            amps.add(_amp_geometry(devices))
            mismatches.extend(f"{snap.name} [{rel}]" for rel in deck_mismatches(devices, expected))
    amp_rel = next((r for r in expected if r.endswith("bandgap_amp.spice")), None)
    design_amp = _amp_geometry(expected[amp_rel][0]) if amp_rel else None
    print(f"{manifest.name}: {len(snapshots)} stored netlist snapshots restored hash-verified and "
          f"parsed with the format checker's spice_instances/dut_signature")
    for rel, (_dut, sig) in expected.items():
        print(f"  {rel}: {len(sig.splitlines())} devices compared")
    print(f"  amplifier in design: {design_amp or '(no amplifier netlist named)'}")
    for geometry in sorted(amps):
        print(f"  amplifier in snapshots: {geometry}")
    if mismatches:
        print(f"FAILED: {len(mismatches)} snapshot/netlist mismatch(es): {mismatches[:8]}")
        return 1
    if amp_rel is not None and amps != {design_amp}:
        print(f"FAILED: the snapshots' amplifier cards {sorted(amps)} differ from {amp_rel}")
        return 1
    print(f"PASS: every snapshot matches {', '.join(expected)} device for device")
    return 0


# --- publication ---------------------------------------------------------------

def record(a: argparse.Namespace, store=None) -> int:
    """Publish the record and its `-jacobian.csv` companion under ONE id, or nothing.

    Order matters. First every simulated deck is read back against the design
    netlists (nothing is written yet); then the companion is derived from the
    very rows the record CSV will hold -- as strings, the way a reader of that
    CSV sees them -- and handed to `klt_sim_evidence.emit`, which installs
    `records/<id>.csv` and `records/<id>-jacobian.csv` together, or neither.
    A FAIL -- a point, a group, a gate -- is published and reported, never
    withheld: the verdict is the record's to carry. Returns 0 after a
    completed publication; publication errors raise.
    """
    report_path = Path(a.report)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    grade_closed_loop(report)
    mbs.refresh_rollup(report)
    repo_root = Path(a.repo_root).resolve()
    # The width column is the design's XMSENSE card, which the snapshot gate
    # below holds every simulated deck to -- never a value cached in WORK.
    msense_w = design_msense_width(repo_root)
    # before the first store write: refuses a report without a seed binding
    spec = expand_spec(json.loads(Path(a.spec).read_text(encoding="utf-8")), report,
                       repo_root, msense_w)
    rid = a.record_id or kse.record_id(repo_root)
    rows, _passed = kse.build_csv(report, spec, kse.measurement_names(report))
    table = jacobian_table([{k: str(v) for k, v in row.items()} for row in rows])
    passed, total = kse.emit(
        report, spec, Path(a.experiment).resolve(), repo_root, rid,
        expected_grid=expected_points(), report_path=report_path,
        companions={"jacobian": _csv_bytes(table)}, store=store,
        check_snapshots=lambda snapshots: require_simulated_decks(snapshots, repo_root),
    )
    fails = gate_failures(table)
    print(f"trim_knob_jacobian_klt.py: {passed}/{total} PASS -> record {rid}")
    print(f"jacobian analysis: {rid}-jacobian.csv ({len(table) - 1} groups): {fails} FAIL the gates")
    if a.record_id_out:
        Path(a.record_id_out).write_text(rid + "\n")
    return 0


# --- comparison against the superseded record ---------------------------------

COMPARE_KEYS = ("a_ratio", "b_ratio", "b_minus_a", "c_ratio", "c_minus_a", "d_ratio",
                "tc_gain_level_neutral", "base_vref27_v", "base_drift_hot_pct")


def _read_jacobian(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    with path.open(newline="") as fh:
        return {(r["corner_label"], r["vdd_v"]): r for r in csv.DictReader(fh)}


def compare(a: argparse.Namespace) -> None:
    """Print the replacement against the record it replaces, group by group at
    matching (corner, supply): one table per quantity, then the drift range
    per quantity, the group verdict counts, and the point-level coverage and
    non-PASS points of the two records. Markdown, for the PR and the README."""
    new = _read_jacobian(Path(a.new))
    old = _read_jacobian(Path(a.old))
    with Path(a.new_record).open(newline="") as fh:
        new_rows = list(csv.DictReader(fh))
    with Path(a.old_record).open(newline="") as fh:
        old_rows = list(csv.DictReader(fh))
    old_id = Path(a.old_record).stem
    new_id = Path(a.new_record).stem

    def points(rows: list[dict]) -> set[tuple[str, str, str]]:
        return {(r["corner_label"], r["temp_c"], r["vdd_v"]) for r in rows}

    def failed(rows: list[dict]) -> list[str]:
        return sorted(r["corner_label"] + "_" + r["temp_c"] + "c_" + r["vdd_v"] + "v"
                      for r in rows if r["status"] != "PASS")

    new_points, old_points = points(new_rows), points(old_rows)
    missing = sorted(old_points - new_points)
    extra = sorted(new_points - old_points)
    failed_new, failed_old = failed(new_rows), failed(old_rows)
    matched = [key for key in sorted(old) if key in new]

    def complete(rows: list[dict], table: dict, key: tuple[str, str]) -> bool:
        """The record holds every unique knob/temperature point as PASS, and
        its companion counted the group the same way."""
        return (_group_complete(_group_rows(rows, *key))
                and int(table[key]["n_pass"]) == GROUP_POINTS
                and int(table[key]["n_grid"]) == GROUP_POINTS)

    def value(rows: list[dict], table: dict, key: tuple[str, str], qty: str) -> float | None:
        """A group's cell, or None where it is undefined: an incomplete group
        carries placeholder zeros, an undefined secant carries nan."""
        if not complete(rows, table, key):
            return None
        number = float(table[key][qty])
        return number if math.isfinite(number) else None

    drifts: dict[str, list[float]] = {}
    for qty in COMPARE_KEYS:
        scale, unit = ((1e3, " mV") if qty in ("base_vref27_v", "base_drift_hot_v") else (1.0, ""))
        print(f"**{qty}**{unit}\n")
        print(f"| corner | VDD | `{old_id}` | `{new_id}` | Δ |")
        print("|---|---|---|---|---|")
        for key in matched:
            ov, nv = value(old_rows, old, key, qty), value(new_rows, new, key, qty)
            delta = "—"
            if ov is not None and nv is not None:
                drifts.setdefault(qty, []).append(nv - ov)
                delta = f"{(nv - ov) * scale:+.4f}"
            shown = ["—" if v is None else f"{v * scale:.6g}" for v in (ov, nv)]
            print(f"| {key[0]} | {key[1]} | {shown[0]} | {shown[1]} | {delta} |")
        print()
    print("Summary\n")
    print(f"- Groups: `{old_id}` {len(old)}, `{new_id}` {len(new)}; G1-G4 FAIL: old "
          f"{sum(1 for r in old.values() if r['group_status'] == 'FAIL')}, new "
          f"{sum(1 for r in new.values() if r['group_status'] == 'FAIL')}; matched {len(matched)}.")
    print(f"- Coverage: `{old_id}` {len(old_points)} points, `{new_id}` {len(new_points)} points; "
          f"missing from the new record: {len(missing)}; not in the old: {len(extra)}.")
    if missing:
        print(f"  - missing: {missing}")
    if extra:
        print(f"  - not in the old record: {extra}")
    for rid, rows, table in ((old_id, old_rows, old), (new_id, new_rows, new)):
        incomplete = [f"{k[0]}/{k[1]} V ({len(_pass_points(_group_rows(rows, *k)))}/{GROUP_POINTS})"
                      for k in sorted(table) if not complete(rows, table, k)]
        if incomplete:
            print(f"- Incomplete groups of `{rid}` (no values, no Δ): {', '.join(incomplete)}")
    print(f"- Non-PASS points: `{old_id}` {len(failed_old)}, `{new_id}` {len(failed_new)}.")
    if failed_new:
        print(f"  - `{new_id}`: {failed_new}")
    for qty, values in drifts.items():
        scale, unit = ((1e3, " mV") if qty in ("base_vref27_v", "base_drift_hot_v") else (1.0, ""))
        print(f"- Δ{qty} over the {len(values)} comparable groups: {min(values) * scale:+.4f} … "
              f"{max(values) * scale:+.4f}{unit}")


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

    p = sub.add_parser("record", help="publish the record and its -jacobian.csv under one id, or nothing")
    p.add_argument("report", help="the enriched, merged klt sim report")
    p.add_argument("--spec", required=True, help="the committed record spec template")
    p.add_argument("--experiment", required=True)
    p.add_argument("--repo-root", required=True)
    p.add_argument("--record-id", help="override the minted <date>-<time>-<sha> id")
    p.add_argument("--record-id-out", help="write the published record id to this file")
    p.set_defaults(fn=record)

    p = sub.add_parser("jacobian")
    p.add_argument("csv")
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(fn=jacobian)

    p = sub.add_parser("compare")
    p.add_argument("--new", required=True, help="the new record's -jacobian.csv")
    p.add_argument("--new-record", required=True, help="the new record's .csv")
    p.add_argument("--old", required=True, help="the superseded record's -jacobian.csv")
    p.add_argument("--old-record", required=True, help="the superseded record's .csv")
    p.set_defaults(fn=compare)

    p = sub.add_parser("verify-stored", help="check a STORED record's snapshots against the design "
                       "netlists (what D2 cannot read)")
    p.add_argument("experiment", help="experiment directory name, e.g. trim-knob-jacobian")
    p.add_argument("record_id")
    p.add_argument("--manifest", required=True, help="manifests/artifacts/<exp>-<id>.manifest.json")
    p.add_argument("--repo-root", required=True)
    p.add_argument("--dut", action="append", help="a design netlist to compare (default: this "
                   "bench's four)")
    p.add_argument("--klt", help="the klt binary (default: PATH's)")
    p.set_defaults(fn=verify_stored)

    a = ap.parse_args(argv)
    rc = a.fn(a)
    return rc if isinstance(rc, int) else 0


if __name__ == "__main__":
    sys.exit(main())
