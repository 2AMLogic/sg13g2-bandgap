#!/usr/bin/env python3
"""`klt sim` plumbing for sim/closed-loop-vref-boxtc-trim (issue #973, split from #946).

The post-trim box-method TC bench is two point kinds in one record:

* the `.op` GRID -- one `.nodeset`-seeded operating point per (process,
  supply, temperature, trim code): codes {127, 128, 129} on the full corner x
  supply x 8-temperature grid, plus the far codes {0, 64, 192, 255} on
  {typ, bcs, wcs} x 3.30 V (456 points). The code rides the request's
  `corners.params.trim_code` (a top-level `.param` in the body,
  klayout-tools #3035) and the temperature rides `corners.temperature_c`
  natively inside a body variant;
* the TRANSIENT VALIDATION points -- one full transient fixture (200 us ramp,
  3 ms hold, the #222 settledness convention) per process corner at code 128,
  27 C, 3.30 V (5 points), which must land on the same point's `.op` vref to
  within 0.1 mV: the bench's own tran<->op cross-check.

The supply and the `.nodeset` seeds are baked into a per-(process, supply,
seed temperature) body variant, exactly as sim/trim-coverage bakes them (the
seeds differ per variant), and the runner image's single models.lib carries
one process per request (klayout-tools#2668). So `--batch` writes 54 `.op`
requests (45 near-band + 9 far-code) and 5 transient requests, and the whole
campaign goes to ONE `klt sim --batch-set`. The seed-temperature variants
reproduce the legacy bench's nearest-seeded-temperature mapping (-20/-40 and
0 from the -40 C seed, 50 from the 27 C seed, 75/100/125 from the 125 C seed)
rather than collapsing it.

Subcommands, each a pure JSON/CSV/text transform (no simulator is launched
from here):

* `prepare` -- request + body per shard, a manifest and the expected grid
  (`--mode sanity` writes the typ/27C/3.30V/code-128 anchor points -- the
  `.op` the runner gates on and its transient twin -- instead, locally or
  fleet-shaped through `--sanity-backend batch`). Refuses
  a body template whose amplifier cards (XMTAIL, XMP1-XMP4, XMN1-XMN4) are
  not device-for-device those of design/netlist/bandgap_amp.spice: the legacy
  pair this bench replaces still carried the pre-resize mirror (#946).
* `merge` (after the runner's fixup_batch_report.py pass) -- relabels every
  `.op` point `<process>_code<N>` and every transient point
  `<process>_tranval` (the grammar the committed records use for
  corner_label), injects the baked supply, and merges with the expected grid
  stated explicitly (merge_batch_shards.merge);
* `enrich` -- forms dvsns_v, grades each `.op` point with the closed-loop
  verdict (sim/lib/pvt_verdict_common.sh's three criteria, the one copy in
  enrich_pvt_report.py), and grades each transient point on the legacy
  validation gate: settled (|vref(3ms) - vref(2ms)| <= 1 mV) AND within
  0.1 mV of its own `.op` row, whose value rides the record as `vref_op_v`;
* `companions` -- the box-method TC per (corner x code, supply) group
  (`-boxtc.csv`) and the +/-1-code trim-induced TC gate against the code-128
  baseline (`-trimdtc.csv`), ports of the legacy runner's awk blocks that
  share the box derivation's span, CSV writer and loud-empty refusal with
  sim/harness/boxtc_companion.py;
* `validate` -- the record gate: all expected identities, and the anchor
  corner's transient point settled onto its matching `.op` point (the 0.1 mV
  tran<->op gate), checked on the measurements themselves;
* `record` -- `validate`, verify the report against the submission binding
  `prepare` wrote (seed record, amplifier cards, MSENSE width), expand the
  record spec from that binding, and publish the record together with both
  companions under one record id.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boxtc_companion as bxc  # noqa: E402
import klt_corner_bundle as bundle  # noqa: E402
import klt_sim_evidence as kse  # noqa: E402
import merge_batch_shards as mbs  # noqa: E402
from enrich_pvt_report import (  # noqa: E402
    SETTLE_TOL_V,
    _meas_map,
    closed_loop_verdict_failures,
    recount_report,
    write_enriched_report,
)
from submission_identity import sidecar_path  # noqa: E402
from seed_deck import SEED_FIELDS, fill_deck, load_seeds  # noqa: E402

KIND_OP = "op"
KIND_TRAN = "tran"
TRAN_LABEL = "tranval"
TRAN_TEMP_C = 27
TRAN_VDD = 3.30
TRAN_CODE = 128

NEAR_CODES = (127, 128, 129)
FAR_CODES = (0, 64, 192, 255)
ALL_CODES = NEAR_CODES + FAR_CODES
TEMPS = (-40, -20, 0, 27, 50, 75, 100, 125)
VDDS = (2.97, 3.30, 3.63)
FAR_CORNERS = ("typ", "bcs", "wcs")
FAR_VDDS = (3.30,)
#: The same supplies as the records spell them in `vdd_v` (the companions key
#: rows by the record's own strings).
VDDS_S = tuple(f"{v:.2f}" for v in VDDS)
FAR_VDDS_S = tuple(f"{v:.2f}" for v in FAR_VDDS)

#: The legacy bench's nearest-seeded-temperature mapping: sim/closed-loop-
#: startup's seed grid is the 3-point {-40, 27, 125} C.
SEED_TEMP_OF = {-40: -40, -20: -40, 0: -40, 27: 27, 50: 27, 75: 125, 100: 125, 125: 125}
SEED_TEMPS = (-40, 27, 125)
SEED_FALLBACK_C = 27

#: DR-0011's ~0.175 % headroom for trim-induced TC drift over the 98 C span
#: from the 27 C trim point. The gate cap is the runner's own arithmetic.
TRIM_TC_HEADROOM_PCT = 0.175
TRIM_TC_SPAN_C = 98
GATE_DELTA_PPM_CAP = f"{TRIM_TC_HEADROOM_PCT * 1e4 / TRIM_TC_SPAN_C:.2f}"

#: The bench's tran<->op equivalence gate (README "Method"), in V.
VALIDATE_TOL_V = 0.0001

#: What a `--batch` preparation bound its requests to (`prepare` -> `merge` ->
#: `record`). Only batch mode writes it: a sanity run in the same work
#: directory cannot change what a submitted campaign is attributed to.
BINDING_FILE = "binding.json"
BINDING_KEY = "boxtc_binding"

#: The seed experiment's committed body template: where a startup record's
#: amplifier is read, at that record's own commit.
DEFAULT_STARTUP_BODY = "sim/closed-loop-startup/testbench/closed_loop_startup.body.spice.tmpl"

BOX_HEADER = [
    "corner_label", "trim_code", "vdd_v", "n_pass", "n_grid", "vmin_v",
    "vmin_temp_c", "vmax_v", "vmax_temp_c", "vref_27c_v", "box_tc_ppm_per_c",
]
TRIMDT_HEADER = [
    "corner_label", "vdd_v", "scope", "box_tc_128_ppm_c", "delta_code",
    "box_tc_code_ppm_c", "delta_ppm_c", "drift_pct_of_target", "gate_ppm_c",
    "gate_status",
]

#: The amplifier instances a body template must carry exactly as
#: design/netlist/bandgap_amp.spice does (the acceptance check issue #973
#: asks a reader to make of the stored snapshots, applied to the source).
AMP_DEVICES = ("XMTAIL", "XMP1", "XMP2", "XMP3", "XMP4", "XMN1", "XMN2", "XMN3", "XMN4")

_INSTANCE_RE = re.compile(r"^[A-Za-z]\S*\s+\S")


@dataclass(frozen=True)
class Shard:
    """One `klt sim` request: a body variant and the axes it sweeps."""

    kind: str
    label: str
    vdd: float
    seed_c: int
    temps: tuple[int, ...]
    codes: tuple[int, ...]

    @property
    def scope(self) -> str:
        """`near` (the +/-1-code band) or `far` (the slope-bound codes); empty
        for a transient point, which has no code axis to share a name with."""
        if self.kind != KIND_OP:
            return ""
        return "far" if self.codes == FAR_CODES else "near"

    @property
    def sid(self) -> str:
        temp = f"m{-self.seed_c}" if self.seed_c < 0 else str(self.seed_c)
        named = f"{self.kind}-{self.label}" if not self.scope else f"{self.kind}-{self.scope}-{self.label}"
        return f"{named}-{self.vdd:.2f}".replace(".", "p") + f"-s{temp}"

    @property
    def request(self) -> str:
        return f"request-{self.sid}.json"

    @property
    def report(self) -> str:
        return f"report-{self.sid}.json"

    @property
    def artifacts(self) -> str:
        return f"artifacts-{self.sid}"

    @property
    def body(self) -> str:
        return f"body-{self.sid}.spice"

    @property
    def fixed_body(self) -> str:
        return f"body-fixed-{self.sid}.spice"

    @property
    def fixed_report(self) -> str:
        return f"report-{self.sid}-fixed.json"

    @property
    def decks(self) -> str:
        return f"decks-fixed-{self.sid}"

    def manifest_row(self) -> str:
        return "\t".join([
            self.sid, self.kind, self.label, f"{self.vdd:.2f}", str(self.seed_c),
            self.request, self.report, self.artifacts, self.body, self.fixed_body,
            self.fixed_report, self.decks,
            ",".join(map(str, self.codes)), ",".join(map(str, self.temps)),
        ])


def op_shards(labels: Iterable[str], vdds: Iterable[float], codes: tuple[int, ...]) -> list[Shard]:
    """One shard per (process, supply, seed temperature)."""
    return [
        Shard(KIND_OP, label, vdd, seed_c,
              tuple(t for t in TEMPS if SEED_TEMP_OF[t] == seed_c), codes)
        for label in labels for vdd in vdds for seed_c in SEED_TEMPS
    ]


def tran_shards(labels: Iterable[str]) -> list[Shard]:
    return [Shard(KIND_TRAN, label, TRAN_VDD, TRAN_TEMP_C, (TRAN_TEMP_C,), (TRAN_CODE,))
            for label in labels]


def shard_plan() -> list[Shard]:
    """The 59 requests of the full grid, in grid order."""
    return (op_shards(bxc.CORNERS, VDDS, NEAR_CODES)
            + op_shards(FAR_CORNERS, FAR_VDDS, FAR_CODES)
            + tran_shards(bxc.CORNERS))


def sanity_plan() -> list[Shard]:
    """The two anchor points: the `.op` and the transient at typ/27C/3.30V/code 128."""
    return [Shard(KIND_OP, "typ", TRAN_VDD, TRAN_TEMP_C, (TRAN_TEMP_C,), (TRAN_CODE,)),
            tran_shards(["typ"])[0]]


def point_id(label: str, temp: float, vdd: float) -> str:
    return f"{label}_{temp:g}c_{vdd:.2f}v"


def expected_points(shards: list[Shard] | None = None) -> list[str]:
    out: list[str] = []
    for shard in shards or shard_plan():
        if shard.kind == KIND_OP:
            out += [point_id(f"{shard.label}_code{code}", temp, shard.vdd)
                    for code in shard.codes for temp in shard.temps]
        else:
            out += [point_id(f"{shard.label}_{TRAN_LABEL}", temp, shard.vdd) for temp in shard.temps]
    return out


# --- the amplifier guard ------------------------------------------------------


def device_cards(text: str, names: Iterable[str]) -> dict[str, tuple[str, dict[str, str]]]:
    """`{instance: (model, {param: value})}` of `names` in a SPICE body.

    The same reading the DUT-freshness checker applies to a snapshot: a device
    is its model and its parameters, never its node names.
    """
    wanted = set(names)
    found: dict[str, tuple[str, dict[str, str]]] = {}
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line or line.startswith(("*", ".", "+", "$")) or not _INSTANCE_RE.match(line):
            continue
        tokens = line.split()
        if tokens[0] not in wanted:
            continue
        params: dict[str, str] = {}
        positional: list[str] = []
        for token in tokens[1:]:
            key, sep, value = token.partition("=")
            if sep:
                params[key.lower()] = value
            else:
                positional.append(token)
        found[tokens[0]] = (positional[-1] if positional else "", params)
    return found


def render_cards(cards: dict[str, tuple[str, dict[str, str]]]) -> str:
    return "; ".join(
        f"{name} {model} " + " ".join(f"{k}={v}" for k, v in sorted(params.items()))
        for name, (model, params) in sorted(cards.items())
    )


def require_amp_matches_design(kind: str, template: str, amp_netlist: Path) -> None:
    """Refuse a body whose amplifier is not the committed one, naming the card.

    The legacy templates this bench replaces still carried the pre-resize
    mirror after issue #303 resized design/netlist/bandgap_amp.spice (#946), so
    the templates are the first place the same geometry check is applied.
    """
    want = device_cards(amp_netlist.read_text(encoding="utf-8"), AMP_DEVICES)
    if set(want) != set(AMP_DEVICES):
        raise SystemExit(
            f"boxtc_trim_klt.py: {amp_netlist} does not carry {', '.join(AMP_DEVICES)}; "
            "refusing to guess the amplifier"
        )
    got = device_cards(template, AMP_DEVICES)
    for name in AMP_DEVICES:
        if got.get(name) != want[name]:
            seen = render_cards({name: got[name]}) if name in got else "<absent>"
            raise SystemExit(
                f"boxtc_trim_klt.py: the {kind} body template's {name} card is {seen}, but "
                f"{amp_netlist.name} reads {render_cards({name: want[name]})} -- carry the "
                "committed amplifier (issue #946: a pre-resize card simulates the old design)"
            )


# --- request + body writers ---------------------------------------------------


def seed_for(seeds: dict, label: str, seed_c: int, vdd: float, seed_csv: str) -> dict:
    """The PASS seed row of (label, seed temperature, vdd), 27 C as the fallback.

    The legacy bench's lookup: the mapped seed temperature, else 27 C, else
    the bench cannot render the variant.
    """
    key = f"{vdd:.2f}"
    for temp in (str(seed_c), str(SEED_FALLBACK_C)):
        row = seeds.get((label, temp, key))
        if row is not None:
            return row
    raise SystemExit(
        f"no PASS seed row for {label}/{seed_c}C (or {SEED_FALLBACK_C}C)/{key}V in {seed_csv}"
    )


def body_text(a: argparse.Namespace, shard: Shard, seeds: dict, osdi: str, template: str) -> str:
    mapping = {"@@OSDI_DIR@@": osdi, "@@VDD@@": f"{shard.vdd:.2f}", "@@MSENSE_W@@": a.msense_w}
    if shard.kind == KIND_OP:
        row = seed_for(seeds, shard.label, shard.seed_c, shard.vdd, a.seed_csv)
        mapping.update({token: row[field] for token, field in SEED_FIELDS})
    else:
        mapping["@@TRIM_CODE@@"] = str(shard.codes[0])
    return fill_deck(template, mapping, f"{shard.kind} body")


def write_shard(work: Path, shard: Shard, a: argparse.Namespace, *, batch: bool,
                body_name: str, req_name: str) -> None:
    """Write one shard's body + request: local (corner bundle, host OSDI) or
    fleet-shaped (runner OSDI root, the per-process `.lib` bridge, a request
    naming the runner's baked HBT corner library)."""
    templates = {
        KIND_OP: (a.body_template, a.request_template),
        KIND_TRAN: (a.tran_body_template, a.tran_request_template),
    }
    body_tmpl = Path(templates[shard.kind][0]).read_text(encoding="utf-8")
    seeds = load_seeds(a.seed_csv)
    hbt, mos, res = bundle.CORNER_SECTIONS[shard.label]
    if batch:
        models_dir = f"{a.batch_pdk_root}/{a.pdk}/libs.tech/ngspice/models"
        text = body_text(a, shard, seeds, f"{a.batch_osdi_root}/{a.pdk}/libs.tech/ngspice/osdi",
                         body_tmpl)
        text += f"""
* Batch mode only (the per-process bridge, issue #278): the two families the
* request's single models.lib cannot reach, as selection-form `.lib` cards
* against the image's baked PDK root. Corner: {shard.label}; supply: {shard.vdd:.2f} V;
* seed temperature: {shard.seed_c} C.
.lib "{models_dir}/cornerMOShv.lib" {mos}
.lib "{models_dir}/cornerRES.lib" {res}
"""
        models: dict = {"pdk": a.pdk, "lib": "libs.tech/ngspice/models/cornerHBT.lib"}
        process: list = [hbt]
    else:
        text = body_text(a, shard, seeds, a.osdi_dir, body_tmpl)
        models = {"lib": a.bundle}
        process = [shard.label]
    body = work / body_name
    body.write_text(text, encoding="utf-8")
    req = json.loads(fill_deck(Path(templates[shard.kind][1]).read_text(encoding="utf-8"), {
        "@@BODY@@": str(body), "@@CORNER_BUNDLE@@": str(a.bundle or "UNUSED-BATCH")},
        "request"))
    req["corners"]["process"] = process
    req["corners"]["temperature_c"] = list(shard.temps)
    if shard.kind == KIND_OP:
        req["corners"]["params"] = {"trim_code": list(shard.codes)}
    else:
        req["corners"].pop("params", None)
    if batch:
        req["backend"] = "batch"
        req["models"] = models
        req["batch"] = {"provision_script_path": a.provision}
    else:
        req["models"] = models
    (work / req_name).write_text(fill_deck(json.dumps(req, indent=2), {}, "request") + "\n",
                                 encoding="utf-8")


def prepare(a: argparse.Namespace) -> None:
    work = Path(a.work)
    seeds_present = Path(a.seed_csv).is_file()
    if not seeds_present:
        raise SystemExit(f"boxtc_trim_klt.py: seed record {a.seed_csv} is missing")
    load_seeds(a.seed_csv)  # parse before anything is written
    amp_netlist = Path(a.amp_netlist)
    for kind, path in ((KIND_OP, a.body_template), (KIND_TRAN, a.tran_body_template)):
        require_amp_matches_design(kind, Path(path).read_text(encoding="utf-8"), amp_netlist)

    if a.mode == "sanity":
        batch = a.sanity_backend == "batch"
        # A `sanity-` prefix: the anchor point is also a grid shard (same
        # sid), and the grid's resume logic refuses a same-named report that
        # carries no submission identity.
        for shard in sanity_plan():
            write_shard(work, shard, a, batch=batch, body_name=f"sanity-{shard.body}",
                        req_name=f"sanity-{shard.request}")
        print(f"prepared {2} sanity request(s) ({a.sanity_backend})")
        return

    rows: list[str] = []
    for shard in shard_plan():
        write_shard(work, shard, a, batch=True, body_name=shard.body, req_name=shard.request)
        rows.append(shard.manifest_row())
    (work / "manifest.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    points = expected_points()
    (work / "expected-grid.json").write_text(json.dumps({"points": points}, indent=2) + "\n",
                                             encoding="utf-8")
    write_binding(work, a)
    print(f"prepared {len(rows)} requests / {len(points)} points")


# --- submission binding ---------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def amp_cards(text: str) -> dict[str, list]:
    """`device_cards` of the amplifier in its JSON shape."""
    return {name: [model, params] for name, (model, params) in device_cards(text, AMP_DEVICES).items()}


def write_binding(work: Path, a: argparse.Namespace) -> None:
    """Fix, at preparation time, the identity of everything the record will claim."""
    seed_csv = Path(a.seed_csv)
    seed_path, seed_record, seed_amp = seed_provenance(seed_csv, Path(a.repo_root), a.startup_body)
    binding = {
        "seed_path": seed_path,
        "seed_name": seed_csv.name,
        "seed_record": seed_record,
        "seed_sha256": _sha256(seed_csv),
        "seed_amp": seed_amp,
        "amp": amp_cards(Path(a.amp_netlist).read_text(encoding="utf-8")),
        "msense_w": a.msense_w,
        "shards": {
            shard.sid: {"request_sha256": _sha256(work / shard.request),
                        "body_sha256": _sha256(work / shard.body)}
            for shard in shard_plan()
        },
    }
    (work / BINDING_FILE).write_text(json.dumps(binding, indent=2) + "\n", encoding="utf-8")


def load_binding(work: Path) -> dict:
    path = work / BINDING_FILE
    if not path.is_file():
        raise SystemExit(f"boxtc_trim_klt.py: {path} is missing -- not a prepared --batch work directory")
    return json.loads(path.read_text(encoding="utf-8"))


def require_submitted_as_bound(work: Path, shard: Shard, binding: dict) -> None:
    """The shard's submission identity (#332) must name the bound request, body
    and seed record."""
    want = binding["shards"].get(shard.sid)
    side = sidecar_path(work / shard.report)
    if want is None or not side.is_file():
        raise SystemExit(f"boxtc_trim_klt.py: {shard.sid}: no bound submission identity ({side.name})")
    ident = json.loads(side.read_text(encoding="utf-8"))
    got = (ident.get("request_sha256"), (ident.get("closure") or {}).get(shard.body),
           (ident.get("extras") or {}).get(binding["seed_name"]))
    if got != (want["request_sha256"], want["body_sha256"], binding["seed_sha256"]):
        raise SystemExit(
            f"boxtc_trim_klt.py: {shard.sid}: the submitted request/body/seed are not the ones "
            f"{BINDING_FILE} binds -- the work directory was re-prepared after submission"
        )


def require_report_matches_binding(report: dict, work: Path, pdk_root: str | None) -> dict:
    """The report must carry this work directory's binding, and every corner's
    simulated deck must carry the bound amplifier."""
    binding = load_binding(work)
    if report.get(BINDING_KEY) != binding:
        raise SystemExit(f"boxtc_trim_klt.py: the report was not merged under this {BINDING_FILE}")
    for corner in report.get("corners", []):
        deck = (corner.get("artifacts") or {}).get("deck")
        if not deck or not (work / deck).is_file():
            raise SystemExit(f"boxtc_trim_klt.py: {corner.get('corner_id')}: no readable simulated deck")
        if amp_cards("\n".join(kse.inline_deck(work / deck, pdk_root))) != binding["amp"]:
            raise SystemExit(
                f"boxtc_trim_klt.py: {corner.get('corner_id')}: the simulated deck's amplifier is "
                f"not the one {BINDING_FILE} binds"
            )
    return binding


# --- merge + enrich -----------------------------------------------------------


def read_manifest(path: Path) -> list[Shard]:
    shards: list[Shard] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        sid, kind, label, vdd, seed, *_rest, codes, temps = line.split("\t")
        shard = Shard(kind, label, float(vdd), int(seed), tuple(int(t) for t in temps.split(",")),
                      tuple(int(c) for c in codes.split(",")))
        if shard.sid != sid:
            raise SystemExit(f"boxtc_trim_klt.py: manifest row {sid!r} does not match its fields")
        shards.append(shard)
    return shards


def relabel(report: dict, shard: Shard) -> None:
    """Rename every corner to the repo's corner grammar and give it its supply.

    A shard carries no supply axis (both bodies bake it), so the same code at
    three supplies would collide without the injected `supply_v`.
    """
    for corner in report.get("corners", []):
        cid = corner.get("corner_id") or ""
        rest = cid[cid.find("/"):] if "/" in cid else ""
        rest = rest.replace("/novdd/", f"/{shard.vdd:.2f}V/", 1)
        if shard.kind == KIND_OP:
            code = (corner.get("params") or {}).get("trim_code")
            if code is None:
                raise SystemExit(
                    f"{shard.fixed_report}: corner {cid!r} carries no params.trim_code echo -- "
                    "worker image predates corners.params?"
                )
            label = f"{shard.label}_code{int(code)}"
        else:
            label = f"{shard.label}_{TRAN_LABEL}"
        corner["corner_id"] = f"{label}{rest}"
        corner["process"] = label
        corner["supply_v"] = {"Vvdd": shard.vdd}


def union_declarations(by_kind: dict[str, list[dict]]) -> list[dict] | None:
    """The `measurements[]` declarations of a two-analysis grid.

    Shards of ONE analysis must declare identically (merge_batch_shards' rule);
    the `.op` and transient requests legitimately differ (`vref_v` against
    `vref_2ms_v`/`vref_3ms_v`), but a name they share must mean the same.
    """
    declared = {kind: mbs.declared_measurements(reports) for kind, reports in by_kind.items()}
    if all(specs is None for specs in declared.values()):
        return None
    if any(specs is None for specs in declared.values()):
        raise mbs.ShardError(["one analysis declares measurements[] and another does not"])
    union: dict[str, dict] = {}
    for specs in declared.values():
        for entry in specs:
            first = union.setdefault(entry["name"], entry)
            if any(first.get(k) != entry.get(k) for k in mbs._ROLLUP_META_KEYS):
                raise mbs.ShardError([f"the analyses declare {entry['name']!r} differently"])
    return list(union.values())


def merge(a: argparse.Namespace) -> None:
    work = Path(a.work)
    binding = load_binding(work)
    reports: list[tuple[Shard, dict]] = []
    by_kind: dict[str, list[dict]] = {}
    for shard in read_manifest(Path(a.manifest)):
        require_submitted_as_bound(work, shard, binding)
        report = json.loads((work / shard.fixed_report).read_text(encoding="utf-8"))
        relabel(report, shard)
        reports.append((shard, report))
        by_kind.setdefault(shard.kind, []).append(report)
    declared = union_declarations(by_kind)
    paths: list[str] = []
    for shard, report in reports:
        if declared is not None:
            report["measurements"] = declared
        out = work / f"relabelled-{shard.sid}.json"
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        paths.append(str(out))
    expected = mbs.load_expected(a.expect_grid)
    merged = mbs.merge(paths, expected)
    merged[BINDING_KEY] = binding
    Path(a.output).write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    print(f"merged {len(merged['corners'])} points: {merged['status']}")


def _supply(corner: dict) -> float:
    return next(iter((corner.get("supply_v") or {"Vvdd": float("nan")}).values()))


def enrich(a: argparse.Namespace) -> None:
    report = json.loads(Path(a.report).read_text(encoding="utf-8"))
    corners = report["corners"]

    def is_tran(corner: dict) -> bool:
        return str(corner.get("process", "")).endswith(f"_{TRAN_LABEL}")

    # The `.op` rows first: each transient point is graded against its own
    # corner's code-128 `.op` value (a klt-graded `.op` that carries a vref).
    op_vref: dict[tuple[str, object, float], float] = {}
    for corner in corners:
        got = _meas_map(corner)
        if not is_tran(corner) and corner.get("status") == "pass" and "vref_v" in got:
            op_vref[(corner["process"], corner.get("temperature_c"), _supply(corner))] = got["vref_v"]

    for corner in corners:
        if corner.get("status") != "pass":
            continue
        got = _meas_map(corner)
        vdd = _supply(corner)
        tran = is_tran(corner)
        need = (("sns1_v", "sns2_v", "fb_v", "det_v", "i_mkfb_a", "vref_2ms_v", "vref_3ms_v")
                if tran else
                ("sns1_v", "sns2_v", "fb_v", "det_v", "i_mkfb_a", "vref_v"))
        code = TRAN_CODE if tran else (corner.get("params") or {}).get("trim_code")
        if code is None or any(k not in got or not math.isfinite(got[k]) for k in need):
            corner["status"] = "fail"
            corner["diagnostics"] = [{"code": "derived_columns_missing", "message": "operands absent or non-finite"}]
            continue
        dvsns = abs(got["sns1_v"] - got["sns2_v"])
        derived = [
            {"name": "dvsns_v", "value": dvsns,
             "spice": "derived: |sns1_v - sns2_v| (see sim/harness/boxtc_trim_klt.py)"},
            {"name": "trim_code", "value": str(int(code)),
             "spice": "this point's trim code (corners.params.trim_code / the validation fixture)"},
        ]
        failed: list[str] = []
        if tran:
            settle = abs(got["vref_3ms_v"] - got["vref_2ms_v"])
            base = corner["process"][: -len(TRAN_LABEL) - 1]
            vref_op = op_vref.get((f"{base}_code{TRAN_CODE}", corner.get("temperature_c"), vdd))
            derived.append(
                {"name": "vref_settle_delta_v", "value": settle,
                 "spice": "derived: |vref_3ms_v - vref_2ms_v| (see sim/harness/boxtc_trim_klt.py)"}
            )
            if vref_op is None:
                failed.append("op_point_absent")
            else:
                delta = abs(got["vref_3ms_v"] - vref_op)
                derived.extend([
                    {"name": "vref_op_v", "value": vref_op,
                     "spice": "the same corner's .op vref_v at code 128 (the tran<->op reference)"},
                    {"name": "vref_op_delta_v", "value": delta,
                     "spice": "derived: |vref_3ms_v - vref_op_v| (see sim/harness/boxtc_trim_klt.py)"},
                ])
                if delta > VALIDATE_TOL_V:
                    failed.append("tran_op_mismatch")
            if settle > SETTLE_TOL_V:
                failed.append("not_settled")
            gate = "tran_op_validation"
        else:
            failed = closed_loop_verdict_failures(
                got["det_v"], got["i_mkfb_a"], dvsns, got["fb_v"], vdd
            )
            gate = "closed_loop_verdict"
        corner["measurements"].extend(derived)
        if failed:
            corner["status"] = "fail"
            corner["diagnostics"] = [{"code": gate, "message": "; ".join(failed)}]
    recount_report(report, corners)
    write_enriched_report(report, a.output)


# --- record spec --------------------------------------------------------------


def seed_provenance(seed_csv: Path, repo_root: Path, startup_body: str) -> tuple[str, str, str]:
    """(seed record path, record id, the amplifier that record simulated).

    The amplifier is read from the seed experiment's committed body template
    at the seed record's own commit (a record id ends in the short sha of the
    tree it was minted from), the same "carried verbatim into the template"
    provenance every closed-loop record states. Not readable -> said so.
    """
    try:
        rel = seed_csv.resolve().relative_to(repo_root.resolve())
        path = str(rel)
    except ValueError:
        path = seed_csv.name
    record_id = seed_csv.stem
    sha = record_id.rsplit("-", 1)[-1]
    try:
        shown = subprocess.run(
            ["git", "-C", str(repo_root), "show", f"{sha}:{startup_body}"],
            capture_output=True, text=True, check=False,
        )
        if shown.returncode != 0:
            return path, record_id, "not readable from git history"
        cards = device_cards(shown.stdout, AMP_DEVICES)
        nmos = {name: cards.get(name) for name in ("XMN1", "XMN2", "XMN3", "XMN4")}
        if any(card != nmos["XMN1"] for card in nmos.values()):
            return path, record_id, "not readable from git history"
        model, params = nmos["XMN1"]
        return path, record_id, f"XMN1-XMN4 {model} " + " ".join(
            f"{k}={v}" for k, v in sorted(params.items()))
    except OSError:
        return path, record_id, "not readable from git history"


def expand_spec(data: dict, binding: dict) -> dict:
    """The record spec with its per-label columns expanded and its provenance
    filled from the submission binding (never from today's checkout)."""
    extra = data.get("extra_columns") or {}
    out: dict[str, dict[str, str]] = {}
    for col, per_label in extra.items():
        out[col] = {f"{label}_code{c}": v for label, v in per_label.items() for c in ALL_CODES}
        out[col].update({f"{label}_{TRAN_LABEL}": v for label, v in per_label.items()})
    labels = sorted({key.rsplit("_code", 1)[0].replace(f"_{TRAN_LABEL}", "")
                     for key in out[next(iter(out))]}, key=bxc.CORNERS.index)
    out["msense_w"] = {key: binding["msense_w"] for label in labels for key in
                       (f"{label}_{TRAN_LABEL}", *(f"{label}_code{c}" for c in ALL_CODES))}
    data = dict(data, extra_columns=out)

    amp = {name: (model, params) for name, (model, params) in binding["amp"].items()}
    if set(amp) != set(AMP_DEVICES):
        raise SystemExit("boxtc_trim_klt.py: the binding does not carry every amplifier card")
    nmos = [amp[name] for name in ("XMN1", "XMN2", "XMN3", "XMN4")]
    simulated = {f"XMN1-XMN4 {model} " + " ".join(f"{k}={v}" for k, v in sorted(params.items()))
                 for model, params in nmos}
    if binding["seed_amp"].startswith("not readable"):
        note = "so whether it matches the amplifier of this record is not established"
    elif simulated == {binding["seed_amp"]}:
        note = "the same XMN1-XMN4 cards this record simulated"
    else:
        note = "NOT the XMN1-XMN4 cards this record simulated"
    mapping = {
        "@@SEED_CSV@@": binding["seed_path"],
        "@@SEED_RECORD@@": binding["seed_record"],
        "@@SEED_AMP@@": binding["seed_amp"],
        "@@SEED_AMP_NOTE@@": note,
        "@@AMP@@": render_cards(amp),
    }
    for field, value in list(data.items()):
        if isinstance(value, str) and field != "_comment":
            data[field] = fill_deck(value, mapping, f"record spec field {field!r}")
    return data


# --- companions ---------------------------------------------------------------


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def box_tc_groups(rows: list[dict]) -> list[dict]:
    """One row per (corner x code, supply) group that has a PASS 27 C point.

    A port of the legacy runner's awk: over the PASS rows of a group,
    `box_tc = 1e6 * (vmax - vmin) / (SPAN_C * vref(27 C))`; `n_grid` counts
    every row the grid attempted (so `n_pass < n_grid` discloses an
    excluded point). Groups with no PASS point or no PASS 27 C point are
    omitted -- the derivation has no denominator there.
    """
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        groups.setdefault((r["corner_label"], r["vdd_v"]), []).append(r)
    out: list[dict] = []
    for corner in bxc.CORNERS:
        for code in ALL_CODES:
            for vdd in VDDS_S:
                grp = groups.get((f"{corner}_code{code}", vdd), [])
                pts = [(float(r["temp_c"]), float(r["vref_v"])) for r in grp if r["status"] == "PASS"]
                v27 = next((v for t, v in pts if t == 27), None)
                if not pts or v27 is None:
                    continue
                (tmin, vmin), (tmax, vmax) = (min(pts, key=lambda p: p[1]), max(pts, key=lambda p: p[1]))
                out.append({
                    "corner_label": f"{corner}_code{code}", "trim_code": code, "vdd_v": vdd,
                    "n_pass": len(pts), "n_grid": len(grp),
                    "vmin_v": f"{vmin:.5g}", "vmin_temp_c": int(tmin),
                    "vmax_v": f"{vmax:.5g}", "vmax_temp_c": int(tmax),
                    "vref_27c_v": f"{v27:.5g}",
                    "box_tc_ppm_per_c": 1e6 * (vmax - vmin) / (bxc.SPAN_C * v27),
                })
    return out


def format_box(group: dict) -> list:
    return [group["corner_label"], group["trim_code"], group["vdd_v"], group["n_pass"],
            group["n_grid"], group["vmin_v"], group["vmin_temp_c"], group["vmax_v"],
            group["vmax_temp_c"], group["vref_27c_v"], f"{group['box_tc_ppm_per_c']:.3f}"]


def trim_dtc_rows(box: list[dict]) -> list[list]:
    """The trim-induced TC gate: |box TC(code) - box TC(128)| per (corner, supply).

    Formed from the companions' own three-decimal TCs (the legacy awk read
    the written -boxtc.csv), so the delta is the difference a reader sees.
    The near band is gated at GATE_DELTA_PPM_CAP; the far codes are reported,
    ungated (`n/a`).
    """
    tc = {(g["corner_label"], g["vdd_v"]): float(f"{g['box_tc_ppm_per_c']:.3f}") for g in box}
    out: list[list] = []
    scopes = ([(corner, VDDS_S, tuple(c for c in NEAR_CODES if c != TRAN_CODE), "near")
               for corner in bxc.CORNERS]
              + [(corner, FAR_VDDS_S, FAR_CODES, "far") for corner in FAR_CORNERS])
    for corner, vdds, codes, scope in scopes:
        for vdd in vdds:
            tc128 = tc.get((f"{corner}_code128", vdd))
            if tc128 is None:
                continue
            for code in codes:
                tcc = tc.get((f"{corner}_code{code}", vdd))
                if tcc is None:
                    continue
                delta = float(f"{abs(tcc - tc128):.3f}")  # the printed delta, as the awk read it
                if scope == "near":
                    status = "FAIL" if delta > float(GATE_DELTA_PPM_CAP) else "OK"
                else:
                    status = "n/a"
                out.append([
                    corner, vdd, scope, f"{tc128:.3f}", code, f"{tcc:.3f}", f"{delta:.3f}",
                    f"{delta * TRIM_TC_SPAN_C / 1e4:.4f}", GATE_DELTA_PPM_CAP, status,
                ])
    return out


def derive_companions(rows: list[dict], name: str) -> tuple[list[dict], list[list]]:
    """(box TC groups, trim-delta rows) of a record's rows; refuses an empty one."""
    if not rows:
        raise SystemExit(f"box-TC trim companions: {name} carries no rows")
    box = box_tc_groups(rows)
    if not box:
        raise SystemExit(
            f"box-TC trim companions: {name}-boxtc.csv "
            "is header-only: "
            f"every (corner x code, vdd) group missed the grid; keys the record carried: "
            f"{bxc.key_summary(rows, ('corner_label', 'vdd_v'))}"
        )
    trim = trim_dtc_rows(box)
    if not trim:
        raise SystemExit("box-TC trim companions: no group carries both code 128 and a neighbour")
    return box, trim


def report_companions(name: str, box: list[dict], trim: list[list]) -> None:
    near = [r for r in trim if r[2] == "near"]
    fails = [r for r in near if r[9] == "FAIL"]
    worst = max(near, key=lambda r: float(r[6])) if near else None
    complete = [g for g in box if g["n_pass"] == g["n_grid"]]
    worst_box = max(complete, key=lambda g: g["box_tc_ppm_per_c"]) if complete else None
    print(f"box-TC trim companions: {name}-boxtc.csv ({len(box)} groups), "
          f"{name}-trimdtc.csv ({len(trim)} rows)")
    if worst_box:
        print(f"  worst box TC across complete groups: {worst_box['corner_label']}/"
              f"{worst_box['vdd_v']}V = {worst_box['box_tc_ppm_per_c']:.1f} ppm/C")
    if worst:
        print(f"  worst +/-1-code delta: {worst[0]}/{worst[1]}V @code{worst[4]} vs 128: "
              f"+{worst[6]} ppm/C ({worst[7]}% over {TRIM_TC_SPAN_C}C, cap {GATE_DELTA_PPM_CAP}); "
              f"{len(fails)} near-band row(s) FAIL the gate")


def companions(a: argparse.Namespace) -> int:
    """Re-derive the companions beside an already written record CSV."""
    record = Path(a.record)
    box, trim = derive_companions(read_rows(record), record.stem)
    bxc.write_rows(record.with_name(record.stem + "-boxtc.csv"), BOX_HEADER,
                   [format_box(g) for g in box])
    bxc.write_rows(record.with_name(record.stem + "-trimdtc.csv"), TRIMDT_HEADER, trim)
    report_companions(record.stem, box, trim)
    return 0


# --- the record gate ----------------------------------------------------------


def require_record_grade(report: dict) -> float:
    """Refuse a report that is not the full grid with a sound anchor; return
    the anchor's |tran - op| delta.

    Other transient points that miss are graded FAIL by `enrich` and are
    evidence like any other FAIL. The typ point is the sanity anchor's own
    transient twin, so if IT misses, the transient fixture itself is wrong.
    A passing status is not enough: the identities and the measurements are
    checked here.
    """
    def refuse(why: str) -> None:
        raise SystemExit(f"validate: {why}; refusing to mint a record from this campaign")

    corners = report.get("corners") or []
    by_id: dict[str, dict] = {}
    ids: list[str] = []
    for corner in corners:
        ids.append(kse.corner_id(corner)[0])
        by_id[ids[-1]] = corner
    problems = mbs.check_grid(ids, expected_points(), "record grid")[0]
    if (report.get("grid") or {}).get("complete") is False or problems:
        refuse("not the complete grid: " + ("; ".join(problems)[:600] or "marked incomplete"))

    def anchor(label: str, names: tuple[str, ...]) -> list[float]:
        corner = by_id[point_id(label, TRAN_TEMP_C, TRAN_VDD)]
        if corner.get("status") != "pass":
            diag = "; ".join(d.get("message", "") for d in corner.get("diagnostics") or [])
            refuse(f"the {label} anchor point is {corner.get('status')!r} ({diag})")
        got = _meas_map(corner)
        values = [got.get(n, float("nan")) for n in names]
        if not all(math.isfinite(v) for v in values):
            refuse(f"the {label} anchor point lacks finite {', '.join(names)}")
        return values

    (op,) = anchor(f"typ_code{TRAN_CODE}", ("vref_v",))
    early, late = anchor(f"typ_{TRAN_LABEL}", ("vref_2ms_v", "vref_3ms_v"))
    if abs(late - early) > SETTLE_TOL_V:
        refuse(f"the typ transient point is not settled (|3ms - 2ms| {abs(late - early):g} V)")
    if abs(late - op) > VALIDATE_TOL_V:
        refuse(f"the typ transient point misses its .op by {abs(late - op):g} V (gate {VALIDATE_TOL_V} V)")
    return abs(late - op)


def validate(a: argparse.Namespace) -> int:
    delta = require_record_grade(json.loads(Path(a.report).read_text(encoding="utf-8")))
    print(f"validate: typ transient point settled onto its .op (|delta| {delta:g} V,"
          f" gate {VALIDATE_TOL_V} V)")
    return 0


def record(a: argparse.Namespace, store=None) -> int:
    """Publish the record and both companions under one id, or nothing."""
    report_path = Path(a.report)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    require_record_grade(report)
    binding = require_report_matches_binding(report, Path(a.work), os.environ.get("PDK_ROOT"))
    spec = expand_spec(json.loads(Path(a.spec).read_text(encoding="utf-8")), binding)
    mbs.refresh_rollup(report)
    repo_root = Path(a.repo_root).resolve()
    rid = a.record_id or kse.record_id(repo_root)
    # The companions are derived from the very rows the record CSV will hold
    # (as strings, the way a reader of that CSV sees them), BEFORE anything is
    # published: an underivable companion leaves nothing behind.
    rows, _ = kse.build_csv(report, spec, kse.measurement_names(report))
    box, trim = derive_companions([{k: str(v) for k, v in row.items()} for row in rows], rid)
    files: dict[str, bytes] = {}
    for suffix, header, body in (("boxtc", BOX_HEADER, [format_box(g) for g in box]),
                                 ("trimdtc", TRIMDT_HEADER, trim)):
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(body)
        files[suffix] = buf.getvalue().encode("utf-8")
    passed, total = kse.emit(
        report, spec, Path(a.experiment).resolve(), repo_root, rid,
        expected_grid=expected_points(), report_path=report_path, companions=files, store=store,
    )
    print(f"boxtc_trim_klt.py: {passed}/{total} PASS -> record {rid}")
    report_companions(rid, box, trim)
    return 0


# --- entry point --------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("prepare")
    p.add_argument("--mode", choices=("sanity", "batch"), required=True)
    p.add_argument("--sanity-backend", choices=("local", "batch"), default="local")
    p.add_argument("--request-template", required=True)
    p.add_argument("--body-template", required=True)
    p.add_argument("--tran-request-template", required=True)
    p.add_argument("--tran-body-template", required=True)
    p.add_argument("--amp-netlist", required=True)
    p.add_argument("--repo-root", required=True)
    p.add_argument("--startup-body", default=DEFAULT_STARTUP_BODY)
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

    p = sub.add_parser("companions")
    p.add_argument("record")
    p.set_defaults(fn=companions)

    p = sub.add_parser("validate")
    p.add_argument("report")
    p.set_defaults(fn=validate)

    p = sub.add_parser("record")
    p.add_argument("report")
    p.add_argument("--spec", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--experiment", required=True)
    p.add_argument("--repo-root", required=True)
    p.add_argument("--record-id")
    p.set_defaults(fn=record)

    a = ap.parse_args(argv)
    result = a.fn(a)
    return 0 if result is None else result


if __name__ == "__main__":
    sys.exit(main())
