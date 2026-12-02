"""`sim/` DUT freshness, SPICE/mask-option parsing and PEX extraction binding.

Split out of `check_evidence_formats.py` (issue #798); behaviour is unchanged.
Section D2 of that module's docstring describes what is checked.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from _ci_common import Report, sha256_file
from _evidence_waivers import (
    MANIFEST_DIR,
    RECORDS_DIR,
    SNAPSHOT_DIR,
    SHA256_RE,
    compare_recorded,
    load_waivers,
    report_unused_waivers,
)

# --- sim/ DUT-freshness constants --------------------------------------------

SIM_WAIVER_FILE = "sim/evidence-freshness-waivers.json"

#: A committed schematic DUT netlist named in a record's own provenance prose,
#: e.g. `design/netlist/bandgap_core.spice` or
#: `design/sg13cmos5l/netlist/bandgap_core.spice`. Layout-extracted (`layout/…`)
#: netlists are deliberately excluded — see `check_sim_freshness`'s docstring.
DUT_PATH_RE = re.compile(r"\bdesign/[A-Za-z0-9_./-]*?\.spice\b")

#: A SPICE instance line: a leading instance name whose first character is a
#: device letter, then at least one more token. Comments (`*`), directives
#: (`.tran`, `.model`, …) and continuations (`+`) are filtered before this runs.
INSTANCE_RE = re.compile(r"^[XxRrCcLlMmQqDdVvIiJjKkEeFfGgHhSsTtUuWwZz]\S*\s+\S")

# --- PEX extraction-source binding, issue #309 --------------------------------

#: The waiver `check` name for a legacy newest PEX record that carries no
#: extraction binding. Distinct from any DUT path, so it can never mask a
#: schematic-freshness failure (and vice versa).
EXTRACTION_UNBOUND_CHECK = "extraction-sources"

#: A PEX experiment: its directory is named `…-pex` / `…-pex-…`.
PEX_EXPERIMENT_RE = re.compile(r"(?:^|-)pex(?:$|-)")

#: A layout-extracted netlist named in a record's prose.
PEX_PATH_RE = re.compile(r"\blayout/[A-Za-z0-9_./-]*?\.pex\.spice\b")

#: `  - `<repo-relative path>` sha256:<64 hex>` under the record's
#: `- **Extraction sources**:` field.
EXTRACTION_FIELD_RE = re.compile(r"^- \*\*Extraction sources\*\*:")
EXTRACTION_ENTRY_RE = re.compile(r"^\s+- `(?P<path>[^`]*)`\s+(?P<hash>\S+)\s*$")

# --- mask-option (metal-option) resolution, issue #275 -----------------------
#
# `design/netlist/bandgap_core.spice` is not a flat device list: as of issue
# #229 its top level calls one *metal-option* subcircuit
# (`XXTRIM tn0 cb3 sub! bandgap_trim`), whose body holds the trim ladder's 255
# `rppd` units plus eight `RS0`-`RS7` cards that are **behavioural models of a
# mask option, not devices** — each is `{1e-3 + 1e12*<bit>}`: 1 mΩ when its
# bit is 0 (strap drawn, that binary group shorted out) and 1 TΩ when its bit
# is 1 (strap absent, the group in circuit). `design/bandgap_trim_network.md`
# §4 states that, and `layout/bandgap_core/generate.py` draws exactly it:
# `Metal2` straps for the closed bits, no geometry at all for the open ones.
#
# So a *layout* realises one code, and a faithful post-layout netlist of that
# layout has no `trim_code` parameter, no `XXTRIM` instance and no `RS<b>`
# cards: the closed straps are real metal (wire resistance) and the open one is
# simply absent. Comparing such a snapshot against the unresolved schematic
# instance set reads as `<absent>` on 264 instances — the design did not
# change, only the representation did.
#
# `layout/lvs_reference.py`'s `convert_with_metal_options` already settled this
# for LVS by resolving the option at the subcircuit's own `.param trim_code`
# default. D2 adopts the same convention here (issue #275 disposition (b)):
# the *expected* instance set is the option-resolved one — the call instance
# and the behavioural strap cards dropped, the ladder's own units kept flat
# under their own `RU…` names, exactly as the LVS reference keeps them.
#
# WHAT THIS DELIBERATELY STOPS CHECKING, stated rather than left implicit:
# with the `RS<b>` cards out of the expected set, D2 no longer notices which
# code a snapshot realises (the 255 units are geometrically identical and D2
# compares no node names). That axis is guarded by LVS instead, which is where
# it belongs: `convert_with_metal_options` reads the realised code from the
# same `.param trim_code` default the layout's own `TRIM_CODE` must agree
# with, so a code mismatch surfaces as an LVS failure. D2's job here is
# "is this the same design?", not "is this the same mask option?".

#: A behavioural mask-option strap card: `RS<bit> <n1> <n2> {…}`.
MASK_OPTION_STRAP_RE = re.compile(r"^RS\d+\s+\S+\s+\S+\s", re.IGNORECASE)

#: The `.param trim_code=<n>` default that names the realised option.
MASK_OPTION_PARAM_RE = re.compile(r"^\.param\s+trim_code\s*=", re.IGNORECASE)


def _spice_tokens(line: str) -> list[str]:
    """Split a SPICE instance line, keeping braced/parenthesised expressions whole.

    SG13CMOS5L's bipolar instances carry geometry as expressions with internal
    spaces (`a={ 1u * 2u } p={ ( 1u + 2u ) * 2 }`); a naive `str.split()` shreds
    them into meaningless tokens and would report a bogus mismatch.
    """
    tokens: list[str] = []
    buffer = ""
    depth = 0
    for char in line:
        if char.isspace() and depth == 0:
            if buffer:
                tokens.append(buffer)
                buffer = ""
            continue
        if char in "{(":
            depth += 1
        elif char in "})":
            depth = max(0, depth - 1)
        buffer += char
    if buffer:
        tokens.append(buffer)
    return tokens


def spice_instances(text: str) -> dict[str, tuple[str, dict[str, str]]]:
    """Parse `{instance: (model, {param: value})}` out of a SPICE netlist.

    Node names are deliberately dropped. A testbench wires the DUT's ports to
    its own fixture nets (`out` -> `fb`, `fb` -> `fbx` for an ammeter, …), so
    comparing nodes would flag every co-simulation as a mismatch. What must not
    drift is the *device* set and its sizing — which is exactly what a resize
    like #134's `R1` retune changes.
    """
    devices: dict[str, tuple[str, dict[str, str]]] = {}
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line or line.startswith(("*", ".", "+", "$")):
            continue
        if not INSTANCE_RE.match(line):
            continue
        tokens = _spice_tokens(line)
        params = {}
        positional = []
        for token in tokens[1:]:
            key, sep, value = token.partition("=")
            if sep:
                params[key.lower()] = value
            else:
                positional.append(token)
        model = positional[-1] if positional else ""
        devices[tokens[0]] = (model, params)
    return devices


def mask_option_subckts(text: str) -> dict[str, list[str]]:
    """`{subckt name: its own instance names}` for each mask-option subcircuit.

    A `.subckt` block qualifies only when it carries **both** signatures of the
    convention — at least one `RS<bit>` behavioural strap card and a
    `.param trim_code=` default — so an ordinary subcircuit that happens to
    hold a resistor named `RS1` is not mistaken for one. See the
    "mask-option resolution" comment block above for why this exists.
    """
    found: dict[str, list[str]] = {}
    name: str | None = None
    instances: list[str] = []
    straps = False
    param = False
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        lowered = line.lower()
        if lowered.startswith(".subckt "):
            name = line.split()[1]
            instances, straps, param = [], False, False
            continue
        if name is None:
            continue
        if lowered.startswith(".ends"):
            if straps and param:
                found[name] = instances
            name = None
            continue
        if MASK_OPTION_PARAM_RE.match(line):
            param = True
            continue
        if MASK_OPTION_STRAP_RE.match(line):
            straps = True
            instances.append(line.split()[0])
            continue
        if not line.startswith(("*", ".", "+", "$")) and INSTANCE_RE.match(line):
            instances.append(line.split()[0])
    return found


def resolve_mask_options(
    devices: dict[str, tuple[str, dict[str, str]]], text: str
) -> tuple[dict[str, tuple[str, dict[str, str]]], list[str]]:
    """Drop the parts of `devices` that model a mask option rather than silicon.

    Returns `(resolved devices, dropped instance names)`. Two kinds go:

    * the top-level **call** of a mask-option subcircuit (`XXTRIM … bandgap_trim`)
      — it is a hierarchy node, and the layout draws the ladder flat in its own
      top cell, so the resolved reference is flat too (the same reason
      `convert_with_metal_options` expands it un-prefixed);
    * that subcircuit's own `RS<bit>` **strap** cards — behavioural mask-option
      models, which no extracted netlist can contain.

    The ladder's 255 real `rppd` units stay, under their own names: a resize of
    a unit (the thing #134's `R1` retune was) still fails D2.
    """
    option_blocks = mask_option_subckts(text)
    if not option_blocks:
        return devices, []
    strap_names = {
        instance
        for name, instances in option_blocks.items()
        for instance in instances
        if MASK_OPTION_STRAP_RE.match(f"{instance} x y {{}}")
    }
    resolved = {}
    dropped = []
    for instance, (model, params) in devices.items():
        if model in option_blocks or instance in strap_names:
            dropped.append(instance)
            continue
        resolved[instance] = (model, params)
    return resolved, sorted(dropped)


def dut_signature(
    dut: dict[str, tuple[str, dict[str, str]]],
    observed: dict[str, tuple[str, dict[str, str]]] | None = None,
) -> str:
    """Render the DUT's device signature, optionally as seen in a snapshot.

    Both sides range over exactly the DUT's own instances and parameter keys, so
    a netlist that legitimately *adds* parameters (a PEX netlist carries
    `as`/`ad`/`ps`/`pd` the schematic does not) still compares equal, while any
    changed value, changed model, or dropped device does not.
    """
    lines = []
    for instance in sorted(dut):
        model, params = dut[instance]
        if observed is None:
            seen_model, seen_params = model, params
        elif instance in observed:
            seen_model, seen_params = observed[instance]
        else:
            lines.append(f"{instance} <absent>")
            continue
        rendered = " ".join(f"{key}={seen_params.get(key, '<absent>')}" for key in sorted(params))
        lines.append(f"{instance} {seen_model} {rendered}".rstrip())
    return "\n".join(lines)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _signature_diff(expected: str, observed: str) -> str:
    """One-line summary of the first few instances that differ."""
    def as_map(signature: str) -> dict[str, str]:
        mapping = {}
        for line in signature.splitlines():
            if not line:
                continue
            instance, _, rest = line.partition(" ")
            mapping[instance] = rest
        return mapping

    want, got = as_map(expected), as_map(observed)
    differing = [f"{k}: netlist has {want[k]!r}, snapshot has {got.get(k, '<absent>')!r}"
                 for k in sorted(want) if want[k] != got.get(k)]
    head = "; ".join(differing[:3])
    return head + (f" (+{len(differing) - 3} more)" if len(differing) > 3 else "")


def parse_extraction_sources(text: str) -> list[tuple[str, str]] | None:
    """`[(path, recorded hash string)]`, or None if the record has no such field."""
    entries: list[tuple[str, str]] = []
    in_field = False
    found = False
    for line in text.splitlines():
        if EXTRACTION_FIELD_RE.match(line):
            in_field = found = True
            continue
        if in_field:
            match = EXTRACTION_ENTRY_RE.match(line)
            if match:
                entries.append((match.group("path"), match.group("hash")))
            elif not line.startswith(" "):
                in_field = False
    return entries if found else None


def is_pex_record(experiment: Path, text: str) -> bool:
    return bool(
        PEX_EXPERIMENT_RE.search(experiment.name)
        or PEX_PATH_RE.search(text)
        or any(EXTRACTION_FIELD_RE.match(line) for line in text.splitlines())
    )


def check_extraction_binding(
    root: Path,
    report: Report,
    record: Path,
    text: str,
    waivers: dict[tuple[str, str], dict],
    used_waivers: set[tuple[str, str]],
    uncovered: list[str],  # noqa: ARG001 - kept for call symmetry
) -> None:
    """Assert a newest PEX record is bound to the extraction it consumed (#309).

    Schematic D2 compares device signatures only, so a changed wire resistor or
    coupling capacitor leaves it green. A newly minted PEX record therefore
    carries `Extraction sources`: repo-relative paths and sha256 digests that
    `klt_sim_evidence.py` copied from the bench-generation step. Here each is
    re-checked against the committed file, so a parasitic-only change makes the
    newest record STALE even though every schematic device still matches.

    A legacy newest record has no binding. It is never relabelled as bound: the
    gap is reported as an uncovered check, and CI demands a waiver naming
    exactly this record (keyed on the record file's own hash, so editing or
    superseding it expires the waiver) until a genuine re-run adds the field.
    """
    record_rel = str(record.relative_to(root))
    sources = parse_extraction_sources(text)
    key = (record_rel, EXTRACTION_UNBOUND_CHECK)
    waiver = waivers.get(key)

    if sources is None:
        report.checked += 1
        record_hex = sha256_file(record)
        if waiver is None:
            report.fail(
                f"{record_rel} [{EXTRACTION_UNBOUND_CHECK}]",
                "newest PEX record binds no extraction sources, so parasitic freshness "
                "cannot be established -- re-run it with --extraction-sources, or waive it "
                f"in {SIM_WAIVER_FILE} with a tracking issue and recorded_hash "
                f"sha256:{record_hex}",
            )
            return
        used_waivers.add(key)
        waived = SHA256_RE.match(str(waiver["recorded_hash"]).strip())
        if not waived or waived.group("hex") != record_hex:
            report.fail(
                f"{SIM_WAIVER_FILE} [{record_rel} / {EXTRACTION_UNBOUND_CHECK}]",
                f"waiver records hash {waiver['recorded_hash']!r} but the record now hashes "
                f"to sha256:{record_hex} -- re-check the waiver instead of leaving it stale",
            )
            return
        report.note(
            f"UNBOUND (waived, {waiver['issue']}): {record_rel} binds no extraction "
            f"sources; parasitic freshness not checked -- {waiver['reason']}"
        )
        return

    if waiver is not None:
        used_waivers.add(key)
        report.fail(
            f"{SIM_WAIVER_FILE} [{record_rel} / {EXTRACTION_UNBOUND_CHECK}]",
            "waiver is obsolete -- the record now binds its extraction sources; delete "
            f"this entry (tracked at {waiver['issue']})",
        )

    where = f"{record_rel} [{EXTRACTION_UNBOUND_CHECK}]"
    if not sources:
        report.fail(where, "the Extraction sources field lists no sources")
        return
    root_resolved = root.resolve()
    if not any(p.startswith("layout/") and p.endswith(".pex.spice") for p, _ in sources):
        report.fail(where, "no bound source is a committed layout/**.pex.spice extraction")
    seen: set[str] = set()
    for rel, recorded in sources:
        report.checked += 1
        item = f"{record_rel} [extraction:{rel}]"
        parts = Path(rel).parts
        if not rel or Path(rel).is_absolute() or ".." in parts or "\\" in rel:
            report.fail(item, "source path must be repository-relative and may not escape the repo")
            continue
        if rel in seen:
            report.fail(item, "source is listed twice")
            continue
        seen.add(rel)
        match = SHA256_RE.match(recorded)
        if not match:
            report.fail(item, f"recorded hash {recorded!r} is not a sha256 digest")
            continue
        path = (root / rel).resolve()
        try:
            path.relative_to(root_resolved)
        except ValueError:
            report.fail(item, "source path resolves outside the repository (symlink escape)")
            continue
        if not path.is_file():
            report.fail(item, "bound source does not exist")
            continue
        actual = sha256_file(path)
        if match.group("hex") != actual:
            compare_recorded(
                report, record_rel, f"extraction:{rel}",
                match.group("hex"), actual,
                f"the record was run against {rel} sha256:{match.group('hex')[:12]}... but the "
                f"committed file now hashes to sha256:{actual[:12]}...",
                waivers, used_waivers, SIM_WAIVER_FILE,
            )
        else:
            compare_recorded(
                report, record_rel, f"extraction:{rel}", actual, actual, "",
                waivers, used_waivers, SIM_WAIVER_FILE,
            )


def check_sim_freshness(root: Path, report: Report) -> None:
    """Assert each experiment's newest record was run against today's DUT.

    The `layout/` reports anchor freshness on a recorded sha256 of their input.
    A `sim/` record has no such field — but it ships something stronger: the
    per-point netlist snapshots it actually simulated. So freshness is checked
    structurally, by comparing the DUT devices frozen into those snapshots
    against the committed `design/` netlist the record names as its provenance.

    Scope, stated rather than assumed (the ladder's coverage-honesty bar):

    - Only the **newest** record per experiment is required to be fresh. Older
      records are superseded history; `sim/` evidence is append-only, so they
      are kept, not regenerated.
    - Only **schematic** DUTs (`design/**.spice`) are compared by device
      signature. Parasitics are invisible to that comparison, so a newest
      **PEX** record is additionally required to bind the extraction sources
      it consumed (`check_extraction_binding`, issue #309); a legacy PEX
      record without a binding is reported as uncovered and needs a waiver.
    - Device **nodes** are not compared, only models and parameters — a
      testbench legitimately rewires the DUT's ports.
    """
    sim = root / "sim"
    if not sim.is_dir():
        return

    waivers = load_waivers(root, report, SIM_WAIVER_FILE)
    used_waivers: set[tuple[str, str]] = set()
    uncovered: list[str] = []
    mask_resolved_noted: set[str] = set()

    experiments = sorted(p for p in sim.iterdir() if p.is_dir() and (p / RECORDS_DIR).is_dir())
    for experiment in experiments:
        records = sorted((experiment / RECORDS_DIR).glob("*.md"))
        if not records:
            continue
        record = records[-1]
        record_rel = str(record.relative_to(root))
        text = record.read_text(encoding="utf-8")
        if is_pex_record(experiment, text):
            check_extraction_binding(
                root, report, record, text, waivers, used_waivers, uncovered)
        snapshots = sorted((experiment / SNAPSHOT_DIR / record.stem).glob("*.spice"))
        if not snapshots:
            if (root / MANIFEST_DIR / f"{experiment.name}-{record.stem}.manifest.json").is_file():
                # Stored record (DR-0015): the snapshots are private bytes in the
                # artifact store, so the DUT cannot be compared here.
                uncovered.append(f"{record_rel} (netlist snapshots are in the artifact store)")
            # Otherwise already failed by check_record(); nothing to compare against.
            continue

        dut_rels = sorted({m.group(0) for m in DUT_PATH_RE.finditer(text)})
        dut_rels = [d for d in dut_rels if (root / d).is_file()]
        if not dut_rels:
            uncovered.append(f"{record_rel} (names no committed design/ netlist)")
            continue

        parsed_snapshots = {s.name: spice_instances(s.read_text(encoding="utf-8"))
                            for s in snapshots}

        for dut_rel in dut_rels:
            report.checked += 1
            dut_text = (root / dut_rel).read_text(encoding="utf-8")
            dut = spice_instances(dut_text)
            if not dut:
                report.fail(f"{record_rel} [{dut_rel}]",
                            "the named DUT netlist holds no device instances to compare")
                continue
            dut, mask_dropped = resolve_mask_options(dut, dut_text)
            if mask_dropped and dut_rel not in mask_resolved_noted:
                # Once per DUT netlist, not once per record that names it: the
                # resolution is a property of the netlist, and 19 identical
                # notes would bury the rest of the run's output.
                mask_resolved_noted.add(dut_rel)
                report.note(
                    f"mask-option resolved: {dut_rel} — {len(mask_dropped)} instance(s) "
                    "model a mask option rather than silicon and are excluded from the "
                    f"DUT signature ({', '.join(mask_dropped[:4])}"
                    f"{', …' if len(mask_dropped) > 4 else ''}); the realised code is "
                    "guarded by LVS, not by D2 — see this file's 'mask-option "
                    "resolution' comment block (issue #275)"
                )
            if not dut:
                report.fail(f"{record_rel} [{dut_rel}]",
                            "every instance in the named DUT netlist models a mask option; "
                            "nothing is left to compare")
                continue

            expected = dut_signature(dut)
            observed: dict[str, list[str]] = {}
            for name, devices in parsed_snapshots.items():
                observed.setdefault(dut_signature(dut, devices), []).append(name)

            if len(observed) > 1:
                report.fail(
                    f"{record_rel} [{dut_rel}]",
                    "this record's per-point netlist snapshots disagree on the DUT's own "
                    "devices — one record cannot have simulated two different designs "
                    f"({len(observed)} distinct device signatures across {len(snapshots)} points)",
                )
                continue

            observed_sig = next(iter(observed))
            if all(line.endswith("<absent>") for line in observed_sig.splitlines()):
                uncovered.append(
                    f"{record_rel} [{dut_rel}] (snapshots inline none of its instances)")
                continue

            compare_recorded(
                report, record_rel, dut_rel,
                sha256_text(observed_sig), sha256_text(expected),
                f"its netlist snapshots simulated {_signature_diff(expected, observed_sig)}",
                waivers, used_waivers, SIM_WAIVER_FILE,
            )

    report_unused_waivers(report, waivers, used_waivers, SIM_WAIVER_FILE)
    for entry in uncovered:
        report.note(f"DUT freshness not checked: {entry}")
