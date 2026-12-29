# layout — bandgap core + startup GDS (issue #11)

Physical layout for the two schematics landed in #9 (`design/bandgap_core.sch`,
`design/bandgap_startup.sch`). This directory is no longer a placeholder:

> **Two PDKs share this directory.** Everything from here down to the
> `SG13CMOS5L port (issue #66)` heading at the end describes the **SG13G2**
> block (`common.py`, `bandgap_core/`, `bandgap_startup/`, `bandgap_amp/`,
> `bandgap_top/`). The SG13CMOS5L port (`common_sg13cmos5l.py`,
> `sg13cmos5l-bandgap_core/`) has its own layer table, its own primitives
> and its own DRC/LVS verdicts — jump straight to that section rather than
> reading anything below across.

```
layout/
  README.md                  this file
  common.py                  shared klayout.db drawing primitives (layer
                              table, Builder, draw_npn13g2/draw_hv_mos/
                              draw_poly_res, plus issue #20's routing
                              primitives: route_h/route_v/via1_tap/
                              draw_gate_tab) both generate.py scripts import
  lvs_reference.py            converts design/netlist/*.spice to the
                              plain-element form klt lvs requires (issue #12),
                              resolving the mask-option trim ladder to the
                              single code its .param trim_code selects
                              (issue #272 -- see "Trim ladder layout")
  serpentine.py               the PDK-convention serpentine every folded poly
                              resistor is drawn with: plan, core geometry and
                              a pure-Python replica of the IHP runset's
                              resistor reading, no klayout import (issue #907
                              -- see "The PDK's serpentine convention")
  test_serpentine.py          stdlib-only self-test of that planner (hygiene)
  _klayout_builder_base.py    BuilderBase + route_h/route_v shared by both PDK
                              variants (issue #78)
  bandgap_core/
    generate.py               draws + routes bandgap_core.gds, including
                              #229's 255-unit rppd trim ladder and its
                              code-128 metal-option straps (issue #272)
    bandgap_core.gds          committed, deterministic layout
    lvs_request.json          klt lvs request (issue #12)
    lvs_reference.spice       generated reference netlist (issue #12)
    drc_report.json           committed klt drc report
    lvs_report.json           committed klt lvs report
    bandgap_core.pex.spice    klt extract --parasitics output (issue #14)
    pex_extract_report.json   committed klt extract --format json report
  bandgap_startup/
    generate.py               draws + routes bandgap_startup.gds
    bandgap_startup.gds       committed, deterministic layout
    lvs_request.json          klt lvs request (issue #12)
    lvs_reference.spice       generated reference netlist (issue #12)
    drc_report.json           committed klt drc report
    lvs_report.json           committed klt lvs report
    bandgap_startup.pex.spice klt extract --parasitics output (issue #14)
    pex_extract_report.json   committed klt extract --format json report
  bandgap_amp/
    generate.py               draws + routes bandgap_amp.gds (issue #169)
    bandgap_amp.gds           committed, deterministic layout
    lvs_request.json          klt lvs request (issue #169)
    lvs_reference.spice       generated reference netlist (issue #169)
    drc_report.json           committed klt drc report
    lvs_report.json           committed klt lvs report
    bandgap_amp.pex.spice     klt extract --parasitics output (tracker #4
                               item 7)
    pex_extract_report.json   committed klt extract --format json report
  bandgap_top/
    generate.py               instances + routes bandgap_top.gds (issue #169)
    bandgap_top.gds           committed, deterministic layout
    lvs_request.json          klt lvs request (issue #169)
    lvs_reference.spice       generated (flattened) reference netlist (issue #169)
    drc_report.json           committed klt drc report
    lvs_report.json           committed klt lvs report
    bandgap_top.pex.spice     klt extract --parasitics output (tracker #4
                               item 7)
    pex_extract_report.json   committed klt extract --format json report
```

## Provenance

**Manually constructed** with the `klayout.db` (`pya`-compatible) Python API
directly, via `layout/common.py` + each cell's own `generate.py` — the same
construction pattern `gf180-bandgap/layout/bandgap_top/generate.py` and
`gf180-bandgap/layout/common/klayout_builder.py` already established for the
fleet's most mature block (`klayout.db`/`pya` is the "tool/flow", per this
issue's acceptance criteria; the pip `klayout` package, version `0.30.10` in
this environment).

**Not** a PDK-native PCell run. SG13G2 does ship its own native PyCell
library (`ihp-sg13g2/libs.tech/klayout/python/sg13g2_pycell_lib/`, covering
`npn13G2`, `pnpMPA`, `sg13_hv_nmos`/`pmos`, `rppd`/`rhigh`/`rsil`, etc.) and
that library's own `README.md` documents that it is designed to run inside
KLayout directly (an `#ifdef KLAYOUT` / `#else` conditional-compilation
convention selects the KLayout-vs-Cadence code path at import time — this is
not Cadence-only code). Two concrete things blocked using it for this issue,
both checked concretely rather than assumed:

1. **`klt gen` — the fleet's own headless PCell harness — has no generator
   family that resolves SG13G2 at all.** Checked directly: every analog-
   primitive generator in `klt gen --list` (`bjt_array`, `mos_array`,
   `res_array`, `cap_array`, `diff_pair`, `guard_ring`, `esd_device`,
   `bond_pad`) returns `PDK variant 'ihp-sg13g2' is not supported by this
   generator -- supported families: gf180mcu, sky130` against a `klt
   pdk find`-resolvable SG13G2 install. Only `resistor_strip` (the
   PDK-agnostic phase-1 reference generator, which has no PDK-role-layer
   lookup) works. **Filed generically**, per `CLAUDE.md`'s friction
   protocol, as
   [klayout-tools#1266](https://github.com/2AMLogic/klayout-tools/issues/1266)
   — not SG13G2-specific in that filing; the same hard two-family allowlist
   would block any third PDK family's generator-driven layout work.
2. **The native PyCell library's own companion compatibility shim
   (`pycell4klayout-api`) was not present in this environment's PDK
   checkout.** `ihp-sg13g2/libs.tech/klayout/python/pycell4klayout-api/` is
   an empty directory in the tarball fetch this issue used (it is a
   separate git submodule the plain-tarball extraction did not pull in) —
   without it, the native PyCells' `from cni.dlo import *` (the Cadence-DLO
   compatibility layer the KLayout code path also depends on) cannot
   resolve. This is a checkout/fetch-method gap, not itself filed against
   `klayout-tools` (it is about how this repo's sandbox obtained the PDK,
   not a `klt` capability), but recorded here as the second concrete reason
   the native-PCell path was not exercised for this issue.

Given both, this issue instead **reads the native PyCell library's own
source directly** as the authoritative geometry/pinout reference (see
"Tooling-friction findings" below) and reconstructs a simplified,
schematic-accurate footprint by hand — not a re-implementation of every
layer the real PCells draw, but faithful on the two specific facts this
issue's acceptance criteria asked to check (the `Nx` multi-stripe geometry,
and `pnpMPA`'s pin count/naming).

## What this layout is / is not (SG13G2)

- **Is**: a floorplan-level layout that instantiates one shape group per
  schematic device (`M1`/`M2`/`M3`, `Q1`/`Q2`/`Q3`, `R1`/`R2` in
  `bandgap_core`; `RPU`/`MSENSE`/`MKFB` in `bandgap_startup`), on real
  SG13G2 GDS layer numbers (read off `ihp-sg13g2/libs.tech/klayout/tech/
  sg13g2.lyp`'s own `<source>` entries — see "Layer numbers" below), sized
  to the schematics' own committed `w`/`l`/`Nx` parameters, with `TEXT` and
  `Metal1.label`/`Metal2.label`/`GatPoly.label`/`PolyRes.label` labels
  naming each device and the schematic net it connects to (`vdd`, `vss`,
  `fb`, `sns1`, `sns2`, `vref`, `cb2`, `cb3`, `det`) — enough for a layout
  viewer to confirm device-for-device correspondence against
  `design/bandgap_core.sch`/`design/bandgap_startup.sch`, per this issue's
  own test plan.
- **Is routed** (issue #20). Every schematic net now carries real
  `Metal1`/`Metal2`/`Via1`/`GatPoly` shapes physically connecting each
  device's labeled terminals to every other device sharing that net — not
  just an isolated shape group per device with a matching label, as #11
  originally built it (see "DRC/LVS verification" below, cause 2 of #12's
  original two-cause finding, now closed). Each net is also labeled a
  second time on `Metal1.text`/`Metal2.text` (`(8, 25)`/`(10, 25)`), the
  layer `klt`'s curated `sg13g2` extraction deck's
  `EXTRACTION_DECK.metal_labels` actually reads for net naming — the
  original `Metal1.label`/`Metal2.label` convention (`(8, 1)`/`(10, 1)`)
  is purely informational to this deck's own extraction pass (confirmed
  directly: those layers show up in `klt extract`'s own `ignored_layers`).
  See `layout/common.py`'s `route_h`/`route_v`/`via1_tap`/`draw_gate_tab`
  and each cell's own `generate.py` `_route()` for the routing itself.
- **Is DRC-clean** (issue #12, still clean after #20's routing — see
  "DRC/LVS verification" below). The informational run this issue
  originally recorded here (`klt drc layout/bandgap_core/bandgap_core.gds
  --deck sg13g2`) found `status: "violations"`, 26 `cont.width.1`
  violations: the simplified `Cont` pads this layout drew were 0.15 µm on
  their narrow axis, 0.01 µm under the curated deck's real 0.16 µm
  minimum-Cont-width floor. #12 treated this as a genuine (if small)
  geometry defect rather than an inherent simplification artifact —
  `layout/common.py`'s `draw_npn13g2`/`draw_hv_mos` now draw that axis at
  0.18 µm, comfortably clear of the floor and still fully inside each
  device's own `Activ`/`Metal1` margins (see `layout/common.py`'s own
  inline comments at each callsite). Both `bandgap_core.gds` and
  `bandgap_startup.gds` still report `status: "clean"`, `violation_count:
  0` after #20's routing shapes were added — see the committed reports.
- **Was LVS-`match` on `bandgap_startup` (pre-#907; now `mismatch` -- see the #907 dated notes under "DRC/LVS
  verification"), still `mismatch` on
  `bandgap_core`** — see "DRC/LVS verification" below for the full, itemized
  finding. The three independent causes this bullet used to list (the
  curated deck's bipolar *and* resistor recognition gap, its lack of any
  well/substrate-tap modelling, and `bandgap_core`'s `M1`/`M2`/`M3`
  device-symmetry ambiguity) have since been reduced to **one**: resistor
  recognition landed upstream and the marker-layer fix landed here (#20's
  rescope / #45, then #149/#161); the well/substrate-tap gap was fixed
  upstream (`klayout-tools`#1278) and drawn here (#155/#157/#158); and the
  `M1`/`M2`/`M3` automorphism was broken by unit-device decomposition
  (#154). What remains on `bandgap_core` is 3 `device.unmatched` errors on
  `Q1`/`Q2`/`Q3` (`NPN13G2`) plus their class-level `topology` entry — SiGe
  HBT recognition was investigated and **permanently declined** upstream
  (`klayout-tools`#1242), so this one is not fixable from either side.
  *(As of #907, 2026-12-08, the committed `bandgap_core` report also carries
  the curated deck's bend-blind `R1`/`R2` regressions, klayout-tools#9428 --
  15 findings / 12 error-severity, waived; the paragraph above is the
  pre-#907 state.)*
- **Is not** a re-implementation of each device's real PCell. `Q1`/`Q2`/`Q3`
  (`draw_npn13g2` in `layout/common.py`) faithfully replicate the one
  geometric fact this issue's tooling-friction check turned on (the real,
  per-stripe `Nx` multiplicity — see below) but omit the real PCell's base
  poly, STI, `nSD` block polygon, and thermal pseudo-layer detail. `M1`–
  `M3`/`MSENSE`/`MKFB` (`draw_hv_mos`) are a generic single-finger MOS
  footprint, not read from `pmosHV_code.py`/`nmosHV_code.py` (out of this
  issue's scope — those two PyCells are not what the issue's tooling-
  friction checks are about). `R1`/`R2`/`RPU` (`draw_poly_res`) are
  drawn as **serpentines** at the schematics' literal `w`/`l` — see
  "Folded (serpentine) resistors (issue #173)" below.

  *(Superseded, kept for the record: through issue #172 these were drawn as
  straight, unfolded bars, which for `R1` (`l=511u`) and `RPU`
  (`l=1411.3u`) made for a very long, thin body — sub-mm to ~1.4 mm. That
  was an honest rendering of the netlist's own sizing, and explicitly "not a
  claim about how the resistor would actually be folded for a compact final
  layout". `measurements/2026-09-layout-area/` then measured what it cost:
  77.5% of the assembled footprint was aspect-ratio whitespace. Issue #173
  folded them.)*

## Trim ladder layout (issue #272)

#229 split `bandgap_core`'s summing resistor in the *schematic*: `XR1`
shrank from `l=511u` to `l=37.2u` and now runs `vref -> tn0`, with `XXTRIM`
(`design/bandgap_trim.sch` — 255 identical `rppd w=2u l=3.43u` unit segments
in one series string, tapped after 1/3/7/15/31/63/127 units and shunted by
eight binary-weighted straps `RS0`–`RS7`) continuing `tn0 -> cb3`. #229
explicitly deferred the layout (`design/bandgap_trim_network.md` §5, "that
re-layout remains the separate follow-on it already was"). This section is
that follow-on: `layout/bandgap_core` now draws the ladder, and
`layout/bandgap_top` is re-assembled, re-verified and re-extracted against
it.

### The straps are a mask option, and that decides everything else

`design/bandgap_trim_network.md` §4 is explicit that `RS0`–`RS7` are **not
fabricated devices** — they are "verification-time models of a metal-option /
probe-pad link", `1e-3 Ω` when the link is drawn (bit 0, that binary group
shorted out of the string) and `1e12 Ω` when it is cut (bit 1, the group in
circuit). Two consequences run through the rest of this section:

1. **A layout realises one code, not 256.** This cell draws
   `TRIM_CODE = 128`, the ratified schematic default: bits 0–6 are 0, so the
   seven links `t0–t1–t3–t7–t15–t31–t63–t127` are drawn as real `Metal2`
   straps; bit 7 is 1, so the `t127 -> out` link is absent and units 128–255
   carry the branch current. `Rtrim(128) = 128 · R_unit`, which is exactly
   what `trim_code=128` means — and is **verified against the extraction**,
   not asserted: walking `bandgap_core.pex.spice`'s own series chain from
   `CB3` back to the merged tap net traverses exactly **128** `rppd`
   devices.
2. **Every drawn strap is closed and they chain end-to-end, so all seven are
   one physical net.** That is why they can be drawn as a single overlapping
   `Metal2` chain with no inter-strap spacing problem at all, and why that
   chain may run straight over the shorted-out units' own interior `Metal1`
   pads — same net above, different layer below, no via, capacitive only, and
   those nodes carry no branch current *precisely because* they are shorted
   out. `klt extract` reports the resulting net under its own merged-label
   convention, `T001|T003|T007|T015|T031|T063|T127|TN0`, and says so as a
   `merged_net_labels` warning — a correct disclosure, not a short.

### Array geometry

255 = 3 × 5 × 17, and 17 columns × 15 units is the only factorisation that
gives a block fitting beside the existing cell with no ragged last column
(a ragged column would special-case the serpentine's tap arithmetic for no
area gain). Each unit is a `legs=1` `draw_poly_res` call at the schematic's
own `w=2u`/`l=3.43u`, so each is recognised by `klt`'s curated `sg13g2` deck
as its **own** `rppd` device — the deck's resistor extractor wants exactly
two un-marked `GatPoly` contact polygons per marked shape, which is exactly
what one un-folded unit draws.

| quantity | value | why |
| --- | --- | --- |
| columns × units | 17 × 15 = 255 | exact; no ragged column |
| column pitch | 2.7 µm | a unit's Metal1 pad is 2.4 µm wide, so 0.3 µm between adjacent columns' pads — 0.12 µm clear of `metal1.space.1` (0.18); the GatPoly heads beneath are 2.2 µm, so 0.5 µm there |
| row pitch | 4.63 µm | a unit occupies 0.5 + 3.43 + 0.5 = 4.43 µm of y, so 0.2 µm of Metal1 gap (bridged explicitly, see below) and 0.4 µm of GatPoly space, 0.22 µm clear of `gatpoly.space.1` |
| block | 45.9 × 69.25 µm (3,179 µm²) | against `design/bandgap_trim_network.md` §5's 2,200–2,600 µm² budget — over it, see "Area" below |
| strap width | 1.0 µm | the straps' own resistance is a real series error; see "What the metal option costs" |

The serpentine is column-major: column *j* holds units `15j+1 … 15j+15` in
series, running bottom-to-top in an even column and top-to-bottom in an odd
one, so consecutive columns always meet at the end they share. Series
continuity is 254 explicit `Metal1` link boxes — 238 vertical (one per
adjacent row pair inside a column, bridging the 0.2 µm pad gap) plus 16
horizontal (one per adjacent column pair, at the end the serpentine turns
on, bridging the 0.3 µm pitch gap). `_draw_trim_links` asserts
`238 + 16 == 254` rather than trusting it.

Pitching the rows to make the pads *touch* (4.43 µm) would have avoided the
238 link boxes but left only 0.02 µm of margin on the GatPoly space between
one unit's top head and the next unit's bottom head. The link box is the
cheaper of the two risks.

### Why the ladder grew the core rightward, not upward

`layout/bandgap_top/generate.py` rises the assembly's `vref` port column
**straight up through the core** at local x=120 and stops it 1.4 µm above the
core's own bbox top (issue #177). Growing the core upward would have put new
core geometry inside an already-verified top-level riser. Growing it
rightward costs one constant instead: `STARTUP_DX`, 160.0 → 208.0, because
every startup riser in that module is written as `STARTUP_DX + local` and
every bus spans its own riser set. `bandgap_core`'s bbox goes
`(-5.4, -3.1)–(137.478, 70.623)` → `(-5.4, -3.1)–(185.4, 71.675)`, and
`bandgap_top`'s `(-18.5, -1.59)–(205.1, 125)` → `(-18.5, -1.59)–(252.972,
125)`. What is given up is #177's "neither row overhangs the other"
property: row B is simply the wider row now. (Issue #573's grid-constrained
RPU fold later widened `bandgap_startup`'s own block again
44.772 → 48.74 µm, carrying `bandgap_top`'s right edge to 256.94.)

`R1`'s own fold count drops 14 → **5**, and odd is deliberate. An odd leg
count brings end B out on the block's *top* row (see
`common.py::draw_poly_res`), which is what lets `vref` land on end A from
the MOS row below while `tn0` escapes upward toward the ladder without the
two nets' Metal2 jogs sharing a pad row — the exact collision an even count
would force. `tn0`'s horizontal leg is then drawn on **Metal1** rather than
Metal2, also deliberately: `cb3` has to cross the same band the other way
(over the top of the ladder, `TRIM_CB3_TOP_Y`) and its riser column sits
between `R1` and the array, so one of the two crossings has to be on a
different layer — and `tn0` is the one that can be, since both of its
endpoints are already Metal1 pads.

### Area

3,179 µm² drawn, against `design/bandgap_trim_network.md` §5's 2,200–2,600 µm²
budget — **22–45% over**, disclosed rather than reconciled. The §5 estimate
costed the 255 unit bodies (1,750 µm²) plus "segment-to-segment series links
and tap contacts"; what it under-counted is the per-unit *terminal* overhead
this PDK's recognition geometry requires. `draw_poly_res` has to draw a
wider un-marked `GatPoly` "dog-bone" head at each end (`RES_HEAD_UM`, 0.4 µm
per end) with its own `Cont` and `Metal1` pad, because the recognised
device's terminals are `body − segment` and a head is the only un-marked
conductor left to contact — see `common.py`'s `RES_*` constants. At
`l=3.43u` that is 0.8 µm of head per 3.43 µm of body, i.e. the terminal
overhead is 23% of the device *before* any inter-device space. Per unit:
2.7 × 4.63 = 12.5 µm² drawn against 6.9 µm² of body. The §5 budget is a
reasonable estimate for a PDK whose resistor recognition does not need
per-instance heads; it is not reachable with this one. No dummies-for-matching
were added at the array edges (§5's budget allowed for them): the array's own
interior is 15 rows deep and the units that matter at code 128 are
columns 9–17, interior in x, so edge-row dummies would cost ~190 µm² to
protect the segments the trim does not use.

### What the metal option costs

The straps are drawn metal, so their resistance is a real series term where
the schematic models an ideal 1 mΩ. `klt extract --parasitics` measures it:
the merged tap net carries **16 star-hub legs** of 0.7–4.3 Ω each. Measured
end-to-end in the one-point ngspice probe of the extracted netlist (typ /
27 °C / 3.30 V) before that probe was retired — see "One-point probe
(retired)" below and the `core-open-loop-bias-pex` grid it was superseded
by — the summing resistor's effective value landed at **66,123 Ω**
against the pre-trim single-bar layout's 66,092 Ω — **+30 Ω, +0.046%**,
worth ~0.3 mV on `vref`, about an
eighth of the ladder's own 2.443 mV trim step. Nearly all of that is strap
metal: `design/bandgap_trim_network.md` §3 puts the *intrinsic*
ladder-at-128 vs 511 µm-bar difference at −3 Ω, so the measured +30 Ω is
≈ +33 Ω of drawn link. That is the quantity
`TRIM_STRAP_W = 1.0` was chosen to bound (at the 0.3 µm `TRUNK_W` it would
have been ~3× larger), and it is a PEX-only effect the schematic-level
benches cannot show.

### One-point probe (retired)

The one-point sanity probe #272 committed under `bandgap_core/` — a
single-corner (typ / 27 °C / 3.30 V) ngspice run of the refreshed
extraction, standing in while the `*-pex` grid re-runs were deferred to
#275 — is **deleted**: the trim-bearing core grid has landed and
supersedes it. Its reading is kept here as history: **`vref` = 1.053002 V,
`R1_eff` = 66,123 Ω, `i_leg3` = 5.200775 µA**. The superseding evidence is
the 45-point [`core-open-loop-bias-pex` grid, record
`20261003-235104-1a04906d`](../sim/core-open-loop-bias-pex/records/20261003-235104-1a04906d.md)
(the broader five-experiment re-run effort is tracked in #278); its
nominal CSV row, same corner, reports 1.053000 V.

### Verdicts

| cell | DRC | LVS | extraction |
| --- | --- | --- | --- |
| `bandgap_core` | **#947 (2026-12-26):** `clean`, 0 violations — re-minted under the `klt 0.10.9` pin (record 0018), whose deck also carries `cont.ongrid.1` and `metal1.enclosing.cont.1` at 0 (#573, #572 now measured by the pinned deck). **#907 (2026-12-08):** `clean`, 0 violations — re-minted under the same pin on the PDK-convention fold (0 under a `0.10.1.dev1131` deck carrying `cont.ongrid.1` as well). Pre-#907: `clean`, **0 violations** — re-minted 2026-11-18 under the **`klt 0.8.0` pin** (#561 step 2's all-pin standard; deck `sha256:1c95db40…`) on the #572 merged GDS: `nwell.enclosing.nactiv.1` is closed at the source by #571's tap-margin fix (landed via #576/#579) and every Via1 class is **0** (`metal2.enclosing.via1.1`/`via1.width.1` closed by #574, composed by the #579 rebase). The last class the containment deck surfaces, `metal1.enclosing.cont.1` ×18, is closed at the source by #572's Metal1 base-contact landing strips in `draw_npn13g2` (`layout/common.py`) — every Cont row now lands inside its own Metal1 strip (0.10 µm enclosure per side) — measured **18 → 0** under the containment deck itself (#557's mint and the #579 rebase carried the cell at 18; the `klt 0.9.3.dev1023` re-mint read 0), so the closure is real under the deck that sees the class; the pin's deck does not fire it, the deck difference #561 step 2 measured rather than assumed | **#947 (2026-12-26):** `mismatch`, 15 findings / **10 error-severity** — re-minted under the `0.10.9` pin with `options.parameter_tolerance: 0.002`: the bend model reads `R1` at `L=37.224595U` (+0.07 % of the card) and the tolerance absorbs it, so the two `R1` `device.property` errors are gone (262/263 devices, 251/257 nets). What is left is the permanent bipolar cause (4) plus `R2` staying unpaired (2 `device.unmatched` + 4 `net.unmatched`): the engine pairs it only on exactly equal `r`/`L` because its `cb2` net has no other extracted terminal (`Q2` is not recognised), and `parameter_tolerance` is a snap-and-recompare of already-matched pairs (klayout-tools#11339). No waiver: nothing worsens against the merge base. **#907 (2026-12-08):** `mismatch`, 15 findings / **12 error-severity**, waived — re-minted under the same pin on the PDK-convention fold: the +8 errors are the curated deck's bend-blind `r`/`l_um` on `R1` (`device.property` x2) and `R2` dropping out of pairing (`device.unmatched` 3 -> 5, `net.unmatched` 0 -> 4; devices 261/263, nets 249/257), klayout-tools#9428 -- see "The PDK's serpentine convention"; the reference cards are unchanged. Pre-#907: `mismatch`, 7 findings / **4 error-severity** — re-minted 2026-11-18 under the **`klayout-tools==0.8.0` pin** (klayout 0.30.13) on the #572 merged GDS against #561 step 1's re-derived reference, with counts identical to the #579/#561-step-2 mints on the pre-#572 GDS — the landing strips are LVS-neutral exactly as #572's same-tool differential measured (finding-for-finding identical with vs without the fix): devices **263/263** matched (reference 266: the 3 reference-side `NPN13G2` `device.unmatched`), nets **253/257** matched, `category_error_counts` exactly `{device.unmatched: 3, topology: 1}` — the permanent bipolar-recognition cause (the curated deck recognises no bipolar class — first documented at top's 0.8.0 re-mint, DR-0016), plus 2 warning-severity disclosures (`device.bulk_reconciled`, `device.geometry_not_compared`) and the benign `nfet` topology note | **#947 (2026-12-26):** re-minted under the `0.10.9` pin against the #907 GDS — `extracted`, `{"pfet": 6, "rppd": 257}`, `R1 r=4859.72 L=37.224595U` and `R2 r=10759.45 L=82.743243U` against the schematic's `37.2u`/`82.7u`; the #907 `input gds` waiver self-expired and is deleted. No PEX bench has run on these bytes (#988). **#907:** kept as the audited pre-#907 bytes under an `input gds` waiver -- a curated-deck re-mint writes bend-blind `R1`/`R2` cards (see "The PDK's serpentine convention"). `extracted`, `{"pfet": 6, "rppd": 257}`, 533 wire R / 255 C / 44 coupling C — **re-minted under the 0.8.0 pin** against the #572 merged GDS (input-gds anchor fresh, so #571's core waiver self-expired and is deleted): same card counts as every post-#556 mint, values moved by the strips' mΩ/fF (see "One-point probe (retired)" below and the `core-open-loop-bias-pex` grid) |
| `bandgap_top` | **#947 (2026-12-26):** `clean`, 0 violations — re-minted under the `klt 0.10.9` pin (record 0018), the containment/Offgrid families included at 0. **#907 (2026-12-08):** `clean`, 0 violations with no waivers — re-minted under the same pin on the PDK-convention fold (0 under a `0.10.1.dev1131` deck as well). Pre-#907: `clean`, 0 violations — re-minted 2026-11-18 under the **`klt 0.8.0` pin** (#561 step 2's standard) on the post-#572/#593 merged GDS, which composes #572's core landing strips and #573's grid-constrained RPU fold into the #579 merged assembly. `drc_waivers.json` is now **empty** (the file keeps its comment as the convention record): per its own rule ("when a class is fixed, its waiver entries are deleted in the same PR"), #572's PR deleted the 18 `metal1.enclosing.cont.1` → #572 entry (closed at the source inside `bandgap_core` by the landing strips) and #573's PR deletes the 4 `cont.ongrid.1` → #573 entry (closed at the source by the fold fix) — shrinking the waived set 22 → 0 across the two PRs. A dev-build deck carrying every recent rule grades this GDS's remaining markers as **0** of every waived class — `metal1.enclosing.cont.1` 0 (#572), `cont.ongrid.1` 0 (was 4 pre-#573), `nwell.enclosing.nactiv.1` 0 (closed by #571's tap-margin fix via #576/#579), every Via1 class 0 (closed by #574) — so the verdict reads clean with no `--waivers` flag at all while the list is empty (the retired `klt 0.9.3.dev980` mint read clean 0 with all 22 waived; the `dev1023` re-mint read clean 0 with 4 waived), and the assembled GDS carries #556's amp via-fix refresh. **#436 (2026-12-22):** `clean`, 0 violations — re-minted under the same pin on the re-laid-out assembly (the 40 µm NMOS row) | **#947 (2026-12-26):** `mismatch`, 14 findings / **4 error-severity** — re-minted under the `0.10.9` pin with `options.parameter_tolerance: 0.002`: the three folded resistors read within 0.09 % of their cards and are absorbed (6 `device.parameter_tolerated` warnings), so only the permanent bipolar cause remains (`device.unmatched` 3, `topology` 1; devices 275/275, nets 257/261). The PDK-runset report keeps its 808 findings and reads 552 error-severity (the newer comparer's severity reclassification, not a design change); ERC `erc_status` clean. **#907 (2026-12-08):** `mismatch`, 14 findings / **10 error-severity**, waived — re-minted under the same pin on the PDK-convention fold: the +6 errors are `device.property` x6 on `X1_R1`/`X1_R2`/`X3_RPU` (`r`, `l_um`; the curated deck has no bend model, klayout-tools#9428), devices 272/275, nets 252/261; ERC `erc_status` clean and the PDK-runset LVS counts are unchanged. Pre-#907: `mismatch`, 8 findings / **4 error-severity** — re-minted 2026-11-18 under the **`0.8.0` pin** on the post-#572/#593 merged GDS against #561 step 1's re-derived reference, with counts identical to the #579/#561-step-2/#572 mints: devices **275/275** matched (reference 278: the 3 reference-side `NPN13G2` `device.unmatched`), nets **257/261** matched, `category_error_counts` exactly `{device.unmatched: 3, topology: 1}` — the permanent bipolar-recognition cause, unchanged in kind from every prior mint — plus 4 warning-severity disclosures (`device.bulk_reconciled` 2, `device.geometry_not_compared` 2) and zero resistor findings under the `rppd.sym`-derived reference. #572's core fix and #573's fold are both LVS-neutral here (the strips land Metal1 on Conts whose conductor nets already exist, and the fold only re-spaces `RPU`'s own legs; extraction gains no devices and no net merges). **#436 (2026-12-22):** the same `mismatch`, 14 findings / **10 error-severity** (`device.property` 6, `device.unmatched` 3, `topology` 1) — re-minted under the same pin on the resized amp: finding-for-finding identical to the #907 mint, the four mirror devices pairing as `W=40U L=4U` with zero findings on them — no regression against the merge base, so the #907 top regression waiver self-expired and is deleted. ERC `erc_status` clean and the PDK-runset LVS report (808) unchanged | **#947 (2026-12-26):** re-minted under the `0.10.9` pin — same `{"nfet": 6, "pfet": 11, "rhigh": 1, "rppd": 257}`, and the three folded resistors now carry the bend-aware `L` (`R1 37.224595U`, `R2 82.743243U`, `RPU 1410.032973U`, within 0.09 % of `37.2u`/`82.7u`/`1411.3u`); `sim/tools/gen_pex_netlist_body.py`'s `RES_BEND_ALLOWANCE` tightens from 10 % to 0.2 %, the same design tolerance the LVS requests declare. The netlist is now `sha256:e30d3917...`, which the 26 December item-8 report pins (#988 tracks the PEX benches that have not run on it). **#436 (2026-12-22):** `extracted`, `{"nfet": 6, "pfet": 11, "rhigh": 1, "rppd": 257}` — **re-minted under the 0.8.0 pin** on the re-laid-out assembly, input-gds anchor fresh, so the #907 top waiver self-expired and is deleted (the core/startup pairs stay waived). `M$1`-`M$4` read `nfet L=4U W=40U AS=16P AD=16P PS=80.8U`, and the three folded resistors carry the deck's bend-blind `L` (`R1 34.55U`, `R2 79.9U`, `RPU 1407.86U` against the schematic's `37.2u`/`82.7u`/`1411.3u`); `sim/tools/gen_pex_netlist_body.py` now names them by (model, W, terminal nets), emits the schematic's `l`, and refuses any `L` further than 10 % from it ("Folded resistors" in its docstring) — the 2026-12-22 ruling's option A, #436. The committed netlist is now `sha256:ce9c7bb2…`, which orphans the `dut[5]` pin (`sha256:189b137c…`) in the five dated characterization reports' `dependencies.json`; that rotation and the eight amp-bound `sim/` records it makes stale are tracked in #946, the pin's move to a bend-aware release in #947. Pre-#436: the audited pre-#907 bytes kept under the #907 deferral (see "PEX re-mint deferral") |

**Dated note (issue #947, 2026-12-26).** The evidence-standard pin is now
`klayout-tools==0.10.9` (decision record 0018, superseding DR-0016's 0.8.0:
the first release whose curated decks value a folded resistor through the
bend model, klayout-tools#9428, and whose sg13g2 deck carries the
containment/Offgrid families). Every report in the table above is re-minted
under it; every verdict is unchanged in kind, the three SG13G2 LVS reports
carry the measured deltas the table's #947 entries give, and both waiver
files are empty. The full before/after counts, the folded-resistor
residuals and the treatment of each are record 0018's. The paragraph below
is the history of the 0.8.0 standard and stays as written.

Every report in this table — DRC, LVS, PEX, ERC — is minted under the
evidence-standard pin `klayout-tools==0.8.0` itself (#561 step 2's atomic
DR-0016 §Decision-4 re-mint set that standard on main, retiring the
#557/#559 `dev663`/`dev517` mints *and* the #579-rebase `dev980` DRC mints;
#572's merge onto it re-minted core/top DRC, top ERC and the core PEX pair
on the #572 merged GDS under the same pin; **#573's PR then merged the
post-#593 tree and re-minted the five fold-affected cells (SG13G2
`bandgap_startup`/`bandgap_top`; SG13CMOS5L core/startup/top) under the
same pin on the merged generators — every verdict unchanged in kind, the
top counts identical to #572's mint — with the two SG13G2 PEX netlists as
the one deliberate exception, kept as the audited item-8 DUT bytes under
explicit waivers (see the verdict table's extraction cell)**). The
deck-difference question was
**settled by measurement**, not from either deck's rule list: the pin's deck
(`sha256:1c95db40…`) fires `nwell.enclosing.nactiv.1` (#571's class) at
counts identical to the dev decks — amp 5, core 6, top 11 waived, measured
against the pre-#576 GDS — while `metal1.enclosing.cont.1` (#572) and
`cont.ongrid.1` (#573) do not fire under it. On this tree the #571 class is
closed at the source by the tap-margin fix, the #572 class is closed at
the source by the landing strips (18 → 0 under the containment deck
that sees it), and #573's class is closed at the source by the fold
(4 → 0 under a dev deck carrying the rule), so the re-minted DRC halves
read `clean`, 0 across all four cells, and `drc_waivers.json` is empty —
recorded here as a deck difference, not a design change. `klt lvs`'s
curated-deck extraction is unchanged 0.8.0 → 0.9.x for the resistor entries
(#6313's closing note), so the LVS re-mints carry no such delta: both
committed core/top LVS reports are pin mints on the post-#572/#593 merged
GDS — each re-mint reproduces the #579/#561-step-2 counts exactly, the
Metal1 base-contact landing strips and the grid-constrained fold both
being LVS-neutral at every cell — and the #6313
pairing cascade stays *fixed*, not merely documented, at both cells. The
verdict of record in `manifests/` was re-graded under the pin on the
re-minted evidence and survives unchanged at T1 5/11.

On `bandgap_core` the residual is exactly the permanent bipolar-recognition
cause already documented under "Permanent blockers" below — and since #561
step 1's reference re-derivation, nothing else. On `bandgap_top` the
2026-11-17 `dev663` mint (and before it the 2026-11-17 pin mint of
DR-0016/#558) had carried 1018–1019 error-severity findings dominated by
the resistor-class pairing regression (klayout-tools#6313) plus the
permanent bipolar-recognition cause, and the pin mint's one
design-relevant error — the `device.property` +4.2% `rhigh` delta on the
pull-up, `X3_RPU` in the reference vs `$275` in the layout — was traced to
klayout-tools#2652's `rhigh.sym` transcription and closed by #563's
reference fix, exactly as that issue's live verification predicted. #561
step 1 then re-derived the 257 `rppd` reference values from `rppd.sym`
itself (`RPU` now `1999501.666667` Ω), removing the pairing regression at
its root: the #579 rebase's re-mint under the pin on the merged GDS reads
**4 error-severity findings at both cells** (the 3 reference-side
`NPN13G2` `device.unmatched` + the class topology entry), with every
resistor paired and passing `R`/`L`/`W` comparison. #572's re-mint
reproduces those same counts on the #572 merged GDS — the Metal1
base-contact landing strips are LVS-neutral at both cells, so the pin
mints stay at **4 error-severity findings** each with
`category_error_counts` exactly `{device.unmatched: 3, topology: 1}`.

Under the pre-#561 references **every error-severity LVS finding in both
cells was one of the two already-documented, filed-upstream causes** — the
resistor-class pairing regression (klayout-tools#6313: 517
`device.unmatched` + 500/504 `net.unmatched`) and the permanent
bipolar-recognition cause (the topology entry) — there is no third class,
and none is design-caused. The two reference-hash waivers that #563
recorded against the then-stale
`bandgap_startup`/`bandgap_top` LVS reports self-expired in #557: both
reports were re-minted against the current reference, and both cells' LVS
verdicts are unchanged in kind (`bandgap_startup` stays `match`/0 errors,
now with 3 warning-severity disclosures instead of 2 —
`device.geometry_not_compared` joins, mirroring the warning-set change
already recorded for the 0.8.0 top re-mint below). #561 step 1 re-opened
the same two waivers (self-expiring, tracking #561) because the reference
files changed again; the #579 rebase re-minted `bandgap_top`'s report
against the new reference (self-expiring and deleting its entry), and #561
step 2 then re-minted both reports under the pin on the final merged tree —
the last waiver self-expired and was deleted, and both cells' LVS verdicts
are unchanged in kind (`bandgap_startup` stays `match`/0 errors with 3
warning-severity disclosures; `bandgap_top` stays `mismatch` on the
permanent bipolar cause only — see its row above).

### LVS: three real pieces of friction, all filed upstream

**1. The reference netlist for a mask-option block has to be resolved to one
code, by hand.** `klt lvs` has no notion of a mask option: it treats every
`R` card as a device to match, so each `RS<b>` becomes a reference device
with no layout counterpart *and* each closed link's two nodes stay distinct
on the reference side while the layout has them merged. A correct layout
reports as a mismatch, with nothing in the report pointing at the cause.
Filed generically as
[klayout-tools#2653](https://github.com/2AMLogic/klayout-tools/issues/2653)
(suggested shapes: a `reference.resolve_options` request block, or a
`hints.short_nets` dual of the existing `hints.same_nets`).

Worked around in-repo by `layout/lvs_reference.py`'s new
`convert_with_metal_options()` + `_resolve_metal_option_subckt()`: it reads
the code from the subcircuit's **own** `.param trim_code` default (not from
a flag — the layout's `TRIM_CODE` and that default are the same ratified
number, and a disagreement between them *should* surface as an LVS failure,
not be papered over), unions the closed straps' nodes, and drops the open
ones. `flatten()` learned the same thing for `bandgap_top`, where the trim
is now a *grandchild* subckt call. The one part of this that is genuinely
reverse-engineering, and the reason it is filed as a tool gap rather than a
convenience gap, is that the workaround has to reproduce `klt extract`'s own
merged-net spelling (the sorted, comma-joined union of the shorted labels) to
avoid a spurious name/identity conflict — discoverable only by running the
extraction and reading its `merged_net_labels` warning. It is reproduced
correctly: the merged net pairs by name,
`T001|T003|T007|T015|T031|T063|T127|TN0` on both sides.

**2. A resistor class's geometry is not compared by default** — klt's own
`device.geometry_not_compared` disclosure (klayout-tools#2461, already
closed) says so: KLayout marks only `R` primary on `DeviceClassResistor`, so
`A`/`L`/`P`/`W` take no part in a default compare and "this resistor's
geometry could differ between the two sides by any amount and this run would
still report `match`". For a 255-unit exact-ratio array that is the whole
claim, so the committed `lvs_request.json` now uses the documented escape
hatch:

```json
"options": { "compare_parameters": { "rppd": ["R", "L", "W"] } }
```

**Verified non-vacuous, not assumed**: perturbing one of the 255 reference
cards from `L=3.43U` to `L=4.90U` adds a `device.property` error
(`error_count` 4 → 5). `lvs_report.json`'s `device_parameter_coverage` now
records `compared: ["R", "L", "W"]`.

**3. …but `compare_parameters` can only narrow.** Enabling `L`/`W` forces
`A`/`P` out, because the option is specified as "every other parameter that
class declares is disabled" — so the report carries two
`device.parameter_excluded` warnings for parameters the caller never
intended to drop, and attributes to the caller's option an exclusion that is
really KLayout's secondary-parameter default. (Naming all five is not the
answer: `A`/`P` are derived areas/perimeters a hand-written reference's `R`
cards cannot state.) Filed as
[klayout-tools#2654](https://github.com/2AMLogic/klayout-tools/issues/2654).

### Extraction: `r_ohm` is a sheet estimate whose per-instance error a 129-device string multiplies

`klt extract` computes a drawn poly resistor's value as
`sheet_rho · L / W`. IHP's own `rppd` symbol gives
`70.0e-6/w + 260.0·l/(w + 6.0e-9)` — a fixed per-instance end/contact term
plus a width-corrected body term, neither of which the curated `sg13g2` deck
models (the `ResistorDevice.fixed_offset_ohm` field that exists for exactly
this, shipped for sky130 by klayout-tools#518, is left at its `0.0` default
on all three `sg13g2` poly-resistor flavours).

That error is 0.02% on `R2` (`l=82.7u`) and was +0.25% on the pre-trim `R1`
bar (`l=511u`) — tolerable, and already disclosed in
`sim/core-open-loop-bias-pex/README.md`. It is **−7.0%** on one `l=3.43u`
unit (445.9 Ω reported vs 479.57 Ω from the PDK formula), and a 129-device
series string multiplies that by its own device count:

| | deck `r_ohm` | PDK formula | delta |
| --- | --- | --- | --- |
| `R1` base + 128 units | 61,911 Ω | 66,240 Ω | **−6.5%** |

Filed generically as
[klayout-tools#2652](https://github.com/2AMLogic/klayout-tools/issues/2652),
including the measurement table and the observation that the end term is
`k/w`, not a constant, so `fixed_offset_ohm`'s current constant-ohms shape
can only express it at one width.

**This does not affect any verdict or any simulated number here.** LVS
compares `R` against a reference computed with the *same* sheet formula, so
both sides agree (445.9 vs 445.9). And every simulated value comes from the
real `rppd` PDK subckt at the extracted *geometry*, not from `r_ohm` — which
is why the retired one-point probe read 66,123 Ω rather than `r_ohm`'s
61,911 Ω ("One-point probe (retired)" above; the `core-open-loop-bias-pex`
grid's nominal row corroborates at 66,123 Ω). What the gap does affect is
any estimate read straight out of `pex_extract_report.json`; treat `r_ohm`
on a short segment as a lower bound until #2652 lands.

(Dated amendment, #561 step 1, 2026-11-18: the LVS half of this changed —
the reference no longer uses the sheet formula. Once #2652 landed in the
0.8.0 deck and klayout-tools#6313 identified the stale flat reference
values as the pairing-cascade cause, `layout/lvs_reference.py` evaluates
`rppd.sym`'s own expression, so reference and a current-deck extraction
now agree at the *PDK-formula* value (479.566301 Ω on an `l=3.43u` unit)
and the flat-vs-formula gap survives only in evidence minted before the
0.8.0 re-mint — the step-2 re-mint retires the rest.)

### Reproducing the trim ladder

This section needs no recipe of its own: "Reproducing (SG13G2)" below is the
complete one, and it minted every verdict and measurement above. Two of its
steps are load-bearing *for the mask option* specifically —
`bandgap_core/generate.py` closes the straps at its own `TRIM_CODE`
constant, so changing that constant re-mints the mask and everything
downstream of it ("The straps are a mask option, and that decides everything
else" above), and `layout/lvs_reference.py` must run before `klt lvs` to
resolve that code into the reference netlist ("LVS: three real pieces of
friction, all filed upstream" above, item 1).

## Folded (serpentine) resistors (issue #173)

Every long poly resistor in this repo -- `R1`/`R2` in both variants'
`bandgap_core`, `RPU` in both variants' `bandgap_startup` -- is drawn as a
serpentine rather than a single straight bar. This section is the SG13G2
account; the CMOS5L side draws the identical geometry through
`common_sg13cmos5l.py`'s `draw_rppd`/`draw_rhigh` (same arithmetic, its own
layer stack), and its own section below records its own floorplan
consequences.

**Why.** `measurements/2026-09-layout-area/` measured the cost of the
straight bars directly: `sg13cmos5l_bandgap_top`, the only assembled
top-level GDS at the time, occupied 0.3211 mm2 at density 0.092 -- 4.45x the
sum of its own three leaf cells' footprints, i.e. **77.5% of the assembled
footprint lay outside every leaf's own bounding box**, with inter-cell
routing accounting for only 8,866 um2 of it. The cause was aspect ratio:
`sg13cmos5l_bandgap_startup` was a **145:1** bar (1424.9 x 9.8 um) whose
`RPU` alone set its bounding box, and the three leaves were placed in
disjoint x-ranges so the assembly's width was the sum of three widths.

**Geometry.** `legs` vertical bars of the schematic's own `w`, on a
horizontal pitch of `w + gap`, joined end-to-end by `w`-thick links that
alternate top/bottom. `(x0, y0)` is the marked core's **lower-left corner**
(it was a bar centreline before the fold -- every call site was updated).
For an even `legs` both free ends come out on the block's bottom row, which
is what let each cell keep its existing escape topology; an odd `legs` leaves
end B on top. Each free end carries the same wider un-marked `GatPoly`
"dog-bone" head, `Cont` and `Metal1` pad the straight bar already used.

> **Dated note (issue #907, 2026-12-08).** The construction described under
> *Geometry* and *The fold conserves the drawn conductor length exactly* is
> #173's. #907 replaced it: every folded resistor is now drawn in the IHP
> PCell's own serpentine convention and **sized to the PDK's compact model**
> (stripes `l_s` long over one span, the `w`-thick links *beyond* that span
> with the corner squares belonging to the link), not to conserve `area / w`.
> The x-footprint, the fold counts, the floorplan consequences and the
> verdict history below remain #173's record; the current geometry and its
> own measurements are in "The PDK's serpentine convention (issue #907)" at
> the end of this section.

**The fold conserves the drawn conductor length exactly.**
`layout/_klayout_builder_base.py::fold_plan` is shared by both variants and
derives the leg height and inter-leg gap **in whole nanometres** such that
`legs*leg_len + (legs-1)*gap == l` exactly. It does that by searching the gap
upward from the DRC-driven floor (`RES_FOLD_GAP_UM`, 0.4 um, against
`gatpoly.space.1`'s 0.18 um) for the first value that divides evenly:
incrementing the gap by 1 nm changes the numerator by `-(legs-1)` nm, i.e. by
`+1` modulo `legs`, so a solution always exists within `legs` nanometres of
the floor and the drawn gap is never *below* it. The docstring carries the
full derivation, including why the marked core's drawn **area** (`l * w`) and
**perimeter** (`2*(l + w)`) are also unchanged by the fold.

That matters for more than tidiness. `klt`'s curated `sg13g2` deck extracts
these as real `rppd`/`rhigh` devices and derives `R` from the marked core's
own drawn geometry, so exact length conservation is what keeps the
*extracted* value identical -- confirmed directly, not assumed:

| device | cell | before | after |
| --- | --- | --- | --- |
| `R2` (`rppd`) | `bandgap_core` | `10751` | `10751` |
| `R1` (`rppd`) | `bandgap_core` | `66430` | `66430` |
| `RPU` (`rhigh`) | `bandgap_startup` | `1919368` | `1919368` |

(The `R1` row is #173's own measurement at `l=511u`; the device has since
been resized to `l=37.2u` by #229 — see "Trim ladder layout (issue #272)"
above; the pre-#561 flat reference extracted it as `4836` and the #561
reference now carries the PDK-formula `4856.535394`. The fold-conservation
property the table demonstrates is unchanged by the resize and by the
value-derivation change — the table's numbers are *extracted* values at
their own mint eras.)

**One device, not a series chain.** The marker layers
(`PolyRes`/`EXTBlock`/`pSD`/`SalBlock`, plus `nSD` for `rhigh`) are drawn on
*exactly* the same box set as the `GatPoly` core, corners included, so the
recognised segment is the whole serpentine and the only un-marked `GatPoly`
left is the two end heads. `kdb.DeviceExtractorResistor` requires exactly two
contact polygons per marked shape, and gets exactly two. Had the fold instead
left the corners un-marked, each leg would have recognised as its own device
and the layout would have carried `legs` resistors against the reference
netlist's one -- a new `device.unmatched` class on a cell
(`bandgap_startup`) that, pre-#907, reached `status: "match"` (it no longer
does: see the dated note at the top of this section).

**What the fold does change** is the device's parasitics and its matching --
and both move in the favourable direction. A folded block sees a far smaller
across-die process/temperature gradient than a 1.4 mm bar, so `R1`/`R2`
matching improves rather than degrades; and the extracted *wire* parasitics
fall sharply, because the routing that used to reach the far end of a
millimetre-long bar no longer has to (`bandgap_startup`'s `det` trunk went
from a ~1.4 mm horizontal run to a 4.5 um riser). The substrate-coupling term
the PEX flow charges to the resistor body itself is unchanged, since the
fold conserves the core's area and perimeter.

**Fold counts** are chosen per call site, in each cell's own `generate.py`,
not derived inside `draw_poly_res` -- a resistor's fold count is a floorplan
decision. Each is picked to make its own block roughly square
(`legs = sqrt(l / pitch)`) and rounded to an even number:

| device | `w` / `l` | legs | block (um) | aspect |
| --- | --- | --- | --- | --- |
| `R2` (`bandgap_core`) | 2 / 82.7 | 6 | 14.0 x 13.65 | 1.03 |
| `R1` (`bandgap_core`) | 2 / 37.2 | 5 | 11.6 x 7.39 | 1.57 |
| `RPU` (`bandgap_startup`) | 1 / 1411.3 | 32 | 48.74 x 43.535 | 1.12 |
| `R2` (`sg13cmos5l_bandgap_core`) | 2 / 85.1 | 6 | 14.0 x 14.05 | 1.00 |
| `R1` (`sg13cmos5l_bandgap_core`) | 2 / 647 | 16 | 38.6 x 40.0 | 1.04 |
| `RPU` (`sg13cmos5l_bandgap_startup`) | 1 / 1411.3 | 32 | 48.74 x 43.535 | 1.12 |

A folded block's *footprint* is ~`l * pitch` for **any** leg count, so the
count trades aspect ratio only -- the area the fold costs over the bare
conductor is the inter-leg gap, which DRC requires. Both variants draw `RPU`
at the same count and therefore the same geometry: it is the same device.
(Issue #573 put the inter-leg gap itself on the 5 nm manufacturing grid:
`fold_plan` searches only multiples of 5 nm, so `RPU`'s pitch is 1.54 µm --
gap 0.54, up from the 1 nm-step fold's 0.412 -- and CMOS5L `R1`'s is
2.44 µm, widening both blocks slightly; every other resistor's 1 nm-step
fold already landed on-grid and is unchanged. Both variants' `RPU` blocks
were 44.772 x 43.704 before that change, and CMOS5L `R1` was
38.12 x 40.055. The heights quoted above are issue #907's -- the marked
core's y-extent, links beyond the stripe span included; under #173's
area-conserving fold they were 13.45 / 7.12 / 43.58 and 13.85 / 40.025 /
43.58 for the same six rows, with the same widths.)

`bandgap_core`'s `R1` row is the one that has moved since #173 measured it:
issue #229 resized the device (`l`: 511 → 37.2 µm, the summing resistor's
fixed base only) and issue #272 re-folded it at **5** legs — the one **odd**
count in this table, for the routing reason "Trim ladder layout" above
gives (an odd count puts end B on the block's top row, off `vref`'s pad
row). #173's own measured row for it, `2 / 511 | 14 | 33.278 x 36.123`, is
preserved in `measurements/2026-09-resistor-fold/`. The 255 `rppd` unit
segments #272 added are all `legs=1` by construction — a folded unit would
recognise as one device over a serpentine, which is the opposite of what a
unit-cell array needs.

**Result** (full before/after, all eight committed cells, in
`measurements/2026-09-resistor-fold/`):

| cell | before | after | aspect before -> after |
| --- | --- | --- | --- |
| `bandgap_core` | 516.9 x 64.5 | 142.9 x 73.7 | 8.0:1 -> 1.9:1 |
| `bandgap_startup` | 1416.9 x 22.2 | 50.1 x 50.5 | 63.7:1 -> 1.0:1 |
| `bandgap_top` | 2228.3 x 93.3 | 482.5 x 97.3 | 23.9:1 -> 5.0:1 |
| `sg13cmos5l_bandgap_core` | 840.5 x 64.9 | 230.1 x 64.9 | 12.9:1 -> 3.5:1 |
| `sg13cmos5l_bandgap_startup` | 1424.9 x 9.8 | 84.6 x 53.5 | 145.4:1 -> 1.6:1 |
| `sg13cmos5l_bandgap_top` | 2455.8 x 130.8 | 502.8 x 94.8 | 18.8:1 -> 5.3:1 |

The two `*_top` rows record *#173's* result and are left as that issue
measured them. Issue #177 subsequently re-placed both assemblies into two
rows -- `bandgap_top` 223.6 x 126.6 (1.8:1), `sg13cmos5l_bandgap_top`
248.0 x 135.5 (1.8:1); the six leaf rows are unaffected, since #177 changed
placement and inter-cell routing only.

Both assemblies stayed `klt drc` **clean, 0 violations**, and every touched
cell's `klt lvs` verdict -- `mismatch_count`, `error_count` and the
per-category breakdown -- is identical before and after (`bandgap_startup`
still reaches `status: "match"`). See
`measurements/2026-09-resistor-fold/README.md` section 5, which compares the
four leaf cells against the *pre-fold GDS re-run through the same installed
`klt`* rather than against their committed reports, because the three
`sg13cmos5l-*` cells' committed reports predate a deck build that now
recognises `rppd`/`rhigh` -- a deck drift that is visible in this branch's
refreshed reports and is not a consequence of the fold. Both assemblies are
compared against their committed reports directly, and both come out
unchanged (`bandgap_top` 8/6, `sg13cmos5l_bandgap_top` 22/22), so #171's own
`bandgap_top` LVS improvement survives the fold and the re-pack intact.

**Top-level placement was re-packed by #173, then re-rowed by #177.** #173
kept both assemblies' three leaves in disjoint x-ranges, left to right, at
the same ~30 um inter-cell gaps -- what changed there was that the leaves
became a quarter as wide, the hard-coded riser columns became
`<CELL>_DX + local` (they previously baked in the old offsets), and each bus
stack came down to sit just above the tallest leaf. #173's own proposed
step 2 -- genuinely interleaving the placement into two rows -- was
deliberately deferred, because both assemblies' inter-cell routing rested on
the disjoint-x-range invariant, and breaking it is a full re-verification of
every riser column on both assemblies.

**Issue #177 did that step.** Both assemblies are now two rows around a
shared routing channel (see each cell's own section below for its own
floorplan and the re-derived invariant): `bandgap_top` 482.5 x 97.3 ->
223.6 x 126.6 um (46,920 -> 28,305 um2, 1.66x) and `sg13cmos5l_bandgap_top`
502.8 x 94.8 -> 248.0 x 135.5 (47,636 -> 33,608 um2, 1.42x). Whitespace
against the sum of each assembly's own leaves fell from 56.6% to 28.1% and
from 51.6% to 31.4%. Both stayed `klt drc` clean with 0 violations, both
`lvs_report.json`s are unchanged field-for-field (8/6 and 22/22, same
per-category breakdown), and `klt extract`'s net set on each is identical to
the pre-change one -- the direct evidence that no riser merged into a
neighbour. Full before/after, including the band-by-band decomposition of
the whitespace that remains, is in
`measurements/2026-09-two-row-placement/`.

One thing the fold *simplified* rather than complicated, worth recording
because it is the direct inverse of the problem: `sg13cmos5l-bandgap_top`
used to need `Metal1` bridges on two of its `GatPoly` risers, because `RPU`'s
unbroken 1.4 mm body spanned almost the whole `startup` leaf and both risers'
natural columns fell inside it. The folded body ends at local `x=48.94`
(issue #573's grid-constrained fold; it ended at `x=44.97` under the 1 nm
gap search), so
both columns are clear and both bridges are gone. The one riser that *would*
now land inside the folded block (`vdd`, whose terminal is the block's
bottom-left corner) escapes sideways into the empty amp-startup gap instead.

### The PDK's serpentine convention (issue #907, 2026-12-08)

> **Dated note (issue #947, 2026-12-26).** The bend-blind readings this
> section records (`L = area / W`: `R1 34.55U`, `R2 79.9U`, `RPU 1407.86U`)
> are what the DR-0016 `0.8.0` pin produced. The evidence pin is now
> `klayout-tools==0.10.9` (record 0018), whose curated deck carries the bend
> model (klayout-tools#9428, fixed by klayout-tools#9455): the same three
> resistors read `37.224595U`, `82.743243U` and `1410.032973U`, within 0.09 %
> of their schematic cards, and the residual is absorbed by a declared
> 0.2 % design tolerance (`options.parameter_tolerance` in the three LVS
> requests; `RES_BEND_ALLOWANCE` in `gen_pex_netlist_body.py`). Both PEX
> pairs are re-minted against the #907 GDS and both waiver files are empty.

#173's fold drew every bent resistor as full-height legs that already
contained the corner squares, with the links inside the legs' own y-extent.
That conserves `area / w` exactly, but it is neither the construction the
IHP `rppd`/`rhigh` PCells draw nor the one the PDK's LVS runset and compact
model agree on. Three PDK sources decide it, all read at the installed pin
(`ihp-sg13g2` `fetched:0.3.0`, the release `sim/pdk.json` pins):

1. **The PCells** (`sg13g2_pycell_lib/ihp/rppd_code.py`, `rhigh_code.py`):
   every stripe is drawn `l_s` long over the **same** span (the loop resets
   `ypos1` to the previous stripe's own end), and each "res bend" is a
   separate `(2w + ps) x w` box placed *beyond* that span -- above the top
   end for an even link index, below the bottom end for an odd one. The
   corner squares belong to the link, not to `l_s`.
2. **The LVS runset** (`tech/lvs/rule_decks/custom_extractor.lvs`,
   `GeneralNTerminalExtractor.calc_res_params`): `l` is the shortest
   merged-polygon edge meeting a port edge, **plus `w` once `b > 0`**;
   `b` = the body's non-port corners / 4; `ps` = its smallest notch.
3. **The compact model** (`resistors_mod.lib`, `rppd` and `rhigh` alike):
   `kappa = 1.85`, `leff = (b+1)*l + (2/kappa*weff + ps)*b`.

On #173's fold the runset's `l` **is** the full leg height, corner squares
included, and the model's bend term counts them again. The finding was made
on the sibling port (`sg13cmos5l-bandgap` #286, decision record 0026: +5.0 /
+12.7 / +2.4 % in `leff` for its R1 / R2 / RPU, and with R1/R2 the `dVbe`
gain ratio, a post-layout `vref` -2.66 % and TC 34 -> 124 ppm/degC, both
**SIMULATED** on the Spot batch fleet); #907 ported the fix here.

**Decision.** The fold is the PCell's construction, sized so the parameters
the runset reports reproduce the schematic's straight-bar `l` under the
model:

```
legs * (l_s + w) + (legs - 1) * (2/kappa * w + ps)  ==  l_nominal
l_s = ( l_nominal - (legs - 1) * (2/kappa * w + ps) ) / legs - w
```

`l_s` is rounded to the 5 nm manufacturing grid, so every stripe edge and
the terminal head's `Cont` at a top end land on it; the residual is at most
`legs * GRID_NM / 2` and is asserted rather than hidden. The **x-footprint
is #173's, unchanged**: the gap keeps the #573 grid rule, so pitch, width
and both terminals' x are exactly where every committed layout already had
them and no assembly's routing moved. Only the stripes' y-geometry did. The
PCell's own `CbResCalc` label uses `l_s` where the runset-fed model uses
`l_s + w`; that is an inconsistency inside the PDK (between two of its own
artefacts), recorded in 0026 and not resolved here.

**Where it lives.** `layout/serpentine.py` (pure Python, no `klayout`
import): `fold_plan`, `poly_res_core_geometry`, `model_leff_um` and
`runset_res_params`, a pure-Python replica of the runset's two
geometry-reading steps, ported by pinned reference from the sibling's
`layout/serpentine.py` (commit `7b29851`). It differs there in two ways
this repo's history forces: its gap search is the #573 grid-constrained one
(the sibling's fold was never grid-constrained), and `l_s` is rounded to the
grid rather than to whole nanometres. Both `layout/common.py`'s
`draw_poly_res` and `layout/common_sg13cmos5l.py`'s `_draw_poly_res` call
it; `_klayout_builder_base.py` no longer holds a serpentine, so the
arithmetic has one home. `legs=1` resistors -- the 255 trim units -- are
unchanged.

| resistor | #173's fold (`w` x `h`, gap) | this fold (`w` x `l_s`, `ps`) | core y-extent | end B |
| --- | --- | --- | --- | --- |
| `R1` (`rppd`, 2 x 37.2, 5 legs) | 2 x 7.12, 0.40 | 2 x 3.39, 0.40 | 7.39 (`l_s + 2w`) | top row, x unchanged |
| `R2` (`rppd`, 2 x 82.7, 6 legs) | 2 x 13.45, 0.40 | 2 x 9.65, 0.40 | 13.65 | bottom row, x unchanged |
| `RPU` (`rhigh`, 1 x 1411.3, 32 legs) | 1 x 43.58, 0.54 | 1 x 41.535, 0.54 | 43.535 | bottom row, x unchanged |
| CMOS5L `R1` (`rppd`, 2 x 647, 16 legs) | 2 x 40.025, 0.44 | 2 x 36.0, 0.44 | 40.0 | bottom row, x unchanged |
| CMOS5L `R2` (`rppd`, 2 x 85.1, 6 legs) | 2 x 13.85, 0.40 | 2 x 10.05, 0.40 | 14.05 | bottom row, x unchanged |
| CMOS5L `RPU` | 1 x 43.58, 0.54 | 1 x 41.535, 0.54 | 43.535 | bottom row, x unchanged |

The terminal heads, contacts and `Metal1` pads are unchanged; the bottom
links now reach `w` below `y0` beside the bottom-row heads, 0.3 um clear of
each head's `GatPoly` overhang, in band every cell already kept clear.

**Measured on this repo's stream -- the finding is confirmed on SG13G2, no
longer expected.** The PDK's own runset (`sg13g2.lvs`, KLayout 0.30.12,
`net_only` so the extracted cards are written without a compare) on the
`bandgap_core` and `bandgap_startup` streams at `main` (`2ac9a878`) and
after this change, `leff` evaluated on the reported `(w, l, b, ps)`:

| resistor | before (`main`) | after | `leff` before | `leff` after |
| --- | --- | --- | --- | --- |
| `R1` | `rppd w=2u l=7.12u ps=0.4u b=4` | `rppd w=2u l=5.39u ps=0.4u b=4` | 45.85 (**+23.2 %**) | 37.1986 (-0.004 %) |
| `R2` | `rppd w=2u l=13.45u ps=0.4u b=5` | `rppd w=2u l=11.65u ps=0.4u b=5` | 93.51 (**+13.1 %**) | 82.7108 (+0.013 %) |
| `RPU` | `rhigh w=1u l=43.58u ps=0.54u b=31` | `rhigh w=1u l=42.535u ps=0.54u b=31` | 1444.81 (**+2.4 %**) | 1411.37 (+0.005 %) |
| trim unit | `rppd w=2u l=3.43u ps=0u b=0` | unchanged | 3.43 | 3.43 |

Before, the runset's `l` is the full leg height -- corner squares included
-- exactly as the issue read it, and the model's bend term counts them a
second time. After, the runset reports `l = l_s + w` at both parities
present (R1 odd, R2/RPU even), `b = legs - 1` and `ps` = the gap, which is
what `serpentine.runset_res_params` predicts for the same shapes to the
digit -- the replica's validation on this PDK version. Note that this repo's
`R1`/`R2` were further off than the sibling's (+23 % / +13 % against +5 % /
+13 %): `R1` here is a 37.2 um device folded five times, so the bend term
dominates it. This is the runset-plus-model path every post-layout result
consumes; **no `sim/` evidence is edited or re-run by #907** -- post-layout
results are appended, not rewritten, and the PEX re-runs stay tracked in
#278/#275.

**What verifies it.** `layout/test_serpentine.py` (hygiene, stdlib only --
`serpentine` imports no `klayout`): for every folded resistor in both
variants and the trim unit, with `w`/`l` read off the committed netlists and
the leg count off the generator, the model's `leff` on the runset-replica's
parameters is the nominal within grid rounding and within +-0.1 %; the
geometry is the PCell's construction on the #173 x-footprint with every
edge on the grid; and #173's fold is a known-bad control that reads `l = h`
and misses the nominal (RPU by the measured +2.4 %).

**DRC.** `klt drc` under the DR-0016 `0.8.0` pin is `clean`, 0 violations,
on all six regenerated cells (`bandgap_core`/`startup`/`top`,
`sg13cmos5l-bandgap_core`/`startup`/`top`; both `*amp*` cells regenerated
byte-identical), and also 0 under a dev-build deck (`0.10.1.dev1131`)
carrying `cont.ongrid.1`. `bandgap_top`'s ERC is unchanged in kind
(`not_checked` / `erc_status: clean`, 0 findings) and its PDK-runset LVS
report has counts identical to main's.

**LVS, curated deck: a real regression on exactly the three folded
resistors, kept visible rather than routed around.** The curated `sg13g2`
resistor class (KLayout's `DeviceExtractorResistor`) has **no bend model**:
it extracts `L = area / W` -- the drawn conductor length, which under the
PCell construction is shorter than the model's `leff` by the bend term the
model adds back -- and `r` from it. So `compare_parameters` on `R`/`L`/`W`
now fires against the schematic's straight-bar cards:

| cell | `main` | after #907 | what moved |
| --- | --- | --- | --- |
| `bandgap_startup` | `match`, 0 errors | `mismatch`, 4 errors | `device.property` x4 on `RPU` (`l_um` 1407.86 vs 1411.3, `r` 1994628.33 vs 1999501.67, plus `a`/`p`); devices 3 -> 2, nets 5 -> 2 |
| `bandgap_core` | 4 errors | 12 errors | `device.property` x2 on `R1` (`l_um` 34.55 vs 37.2); `R2` (`L=79.9U`) no longer pairs: `device.unmatched` 3 -> 5, `net.unmatched` 0 -> 4; devices 263 -> 261, nets 253 -> 249 |
| `bandgap_top` | 4 errors | 10 errors | `device.property` x6 on `X1_R1`/`X1_R2`/`X3_RPU` (`r`, `l_um`); devices 275 -> 272, nets 257 -> 252 |

The three `NPN13G2` `device.unmatched` and the one `topology` error on the
core and the top are the permanent bipolar-recognition cause, unchanged; the
255 trim units still pair with zero findings. The gap is filed upstream as
[klayout-tools#9428](https://github.com/2AMLogic/klayout-tools/issues/9428)
(bend extraction for the curated resistor classes: `b`, `ps`, and `l` =
shortest port-adjacent edge `+ w` when bent) and is `loom:building` there.
Until a klt release carrying it is pinned, the core and startup reports are
waived in `layout/report-regression-waivers.json` with their exact values
(tracked at #907). The top's entry self-expired when #436 re-minted its
report with counts identical to main's #907 mint -- a re-mint that does not
regress against its merge base makes the entry obsolete, and it is deleted.
**Nothing was relaxed to make this pass**: the reference
cards stay the schematic's (`lvs_reference.py` regenerated byte-identical)
and the compare stays on `R`/`L`/`W`. Restating the reference at the fold's
own `area / W` would make `klt lvs` read clean, but it turns the compare
into a geometry-vs-plan check and hides the schematic's value -- the
reroute the friction protocol forbids. The SG13CMOS5L curated reports move
the same way for the same reason (their extracted cards now read `R2
L=82.3U`, `R1 L=642.6U`, `RPU L=1407.86U`): core 21 -> 23 errors, startup
14 -> 15, top 15 -> 14 (`device.unmatched` 6 -> 9, `topology` 9 -> 1,
`net.merged` 2, `net.split` 2).

**PEX.** The three SG13G2 `*.pex.spice` netlists and their reports stayed
the audited pre-#907 bytes under `layout/evidence-freshness-waivers.json`
until #436 re-minted the top pair (see "PEX re-mint deferral" below). Two of
them are hash-pinned by the item-8 characterization inventory; and a
curated-deck re-mint was measured and is deliberately not shipped for the
core and the startup: it writes the bend-blind cards -- `R1 r=4513.07
L=34.55U`, `R2 r=10390.93 L=79.9U`, `RPU r=1994628.33 L=1407.86U` -- which
are not the schematic's devices, and until #436
`sim/tools/gen_pex_netlist_body.py` refused them (`no schematic XR matches
rppd w=2u l=79.9u`). The core/startup PEX re-mint tracked in #278/#275
waits for a klt release carrying klayout-tools#9428 (the pin bump is #947),
or moves to the PDK-runset engine. The SG13CMOS5L
extraction and PEX reports (not pinned, not consumed by a bound record) were
re-minted fresh under the pin.

**Reproduce.** Regenerate per "Reproducing (SG13G2)" / "(SG13CMOS5L)" and
re-mint the reports under the pin as those recipes say, skipping the three
SG13G2 `klt extract --parasitics` lines. For the runset reading of a leaf
cell, from a scratch directory:

```
klayout -b -r $PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/lvs/sg13g2.lvs \
  -rd input=bandgap_startup.gds -rd topcell=bandgap_startup \
  -rd net_only=true -rd target_netlist=bandgap_startup.extracted.cir -rd log=lvs.log
```

### `rhigh` `RPU`: the 0.8.0 deck's `r` delta traced, layout confirmed correct (issue #563)

The 2026-11-17 DR-0016 re-mint of `bandgap_top/lvs_report.json` under
`klt 0.8.0` (deck content `sha256:1c95db40...`, PR #560) carried this repo's
first `device.property` LVS error: the matched `rhigh` pull-up (`X3_RPU`
reference / `$275` layout, `RPU` in `bandgap_startup`) with extracted
`r = 1999501.6667 Ω` against the reference netlist's `1919368.0 Ω`
(**+4.2%**). Traced to root cause — it is a **deck-generation modelling
delta, and the layout is correct**:

- **The layout did not change.** `environment.layout_sha256` is
  `0e74bd77...` in both the retired 0.6.0 mint and the 0.8.0 re-mint, and
  the delta reproduces on the standalone cell (`klt extract` on
  `bandgap_startup.gds` under 0.8.0 → `r=1999501.66667`), so it is not a
  `bandgap_top` assembly or drawn-sizing effect.
- **The old deck agreed with the reference because both were flat.** The
  0.6.0 deck (`f9771af8...`) declared `rhigh` with a bare
  `sheet_rho_ohm_sq=1360.0` — `R = L/W · 1360`, and the reference value was
  computed the same flat way (`1360 × 1411.3 / 1 = 1919368.0` exactly, the
  `_RES_SHEET_OHM_PER_SQ` approximation this file's own generator docstring
  flagged as "approximate, not a calibrated PDK model value").
- **klayout-tools#2652 (in 0.8.0) upgraded the deck to the PDK's own symbol
  formula.** The 0.8.0 deck adds `end_term_ohm_um=160.0` and
  `width_offset_um=-0.04` to `rhigh`, transcribing
  `ihp-sg13g2/libs.tech/xschem/sg13g2_pr/rhigh.sym`'s (IHP-Open-PDK v0.3.0)
  `value=` expression `1.6e-4/@w + 1360.0·((@b+1)·@l + (1.081·(@w−0.04µm) +
  0.18µm)·@b)/(@w−0.04µm)` — with `RPU`'s own parameters (`w=1u l=1411.3u
  m=1 b=0`, `design/netlist/bandgap_startup.spice`):
  `1.6e-4/1µm + 1360 × 1411.3µm/(1µm − 0.04µm) = 160 + 1360 × 1411.3/0.96 =
  1999501.6667 Ω` — the extract, to the fourth decimal, and exactly what
  the schematic's own symbol annotates. The 80133.7 Ω delta decomposes as
  the `w/(w−0.04)` width correction (+79,973.7 Ω) plus the end/contact term
  (+160 Ω) — the "≈58.9 µm of extra length" reading of the pre-trace
  numbers was the same delta seen through the flat model.
- **Disposition: reference value/sheet updated from the PDK, no layout
  change.** `layout/lvs_reference.py` now evaluates SG13G2 `rhigh` through
  that same `.sym` formula (`_sg13g2_rhigh_ohms`, issue #563) instead of
  the flat sheet table; the constants are identical to the SG13CMOS5L
  sibling `_cmos5l_rhigh_ohms` has carried since issue #74 — same IHP
  resistor family — so the `sg13cmos5l_bandgap_startup` variant's `RPU`
  (same geometry) already modelled the term pair and its reference file
  regenerates byte-identical. Verified live under the 0.8.0 pin
  (`klt lvs --format json lvs_request.json`): `bandgap_startup` returns
  `status: "match"`, `error_count: 0`; `bandgap_top`'s `device.property`
  count goes 1 → **0** (1022 findings / 1018 errors remain, exactly the
  out-of-scope causes: 514 `device.unmatched` + 500 `net.unmatched`
  resistor-class pairing regression, klayout-tools#6313, plus the permanent
  bipolar-recognition cause — 3 more `device.unmatched` and 1 class-level
  topology entry).
- **No upstream issue.** The deck's #2652 change is a fidelity *improvement*
  — it moves extraction onto the PDK's own annotated value — not a gap, so
  the friction protocol does not apply.
- **`rppd` carried the same latent delta, deliberately not changed -- until
  #561 changed it.** The 0.8.0 deck gives `rppd` the same treatment
  (`end_term_ohm_um=70.0`, `width_offset_um=+0.006` from `rppd.sym`), so
  the flat `rppd` reference values would show the same class of delta *if*
  they were compared -- but no `rppd` device reached parameter comparison
  under 0.8.0 (the pairing regression kept all 257 of `bandgap_core`'s and
  `bandgap_top`'s unmatched), and changing reference values no current
  evidence exercised would churn every cell's committed netlist for
  nothing. The revisit this bullet deferred **happened as #561 step 1**
  (2026-11-18, after klayout-tools#6313 closed with the refutation note
  that identified the stale values as the cause): `_sg13g2_rppd_ohms`
  evaluates `rppd.sym`'s own expression (the constants are identical to
  the SG13CMOS5L sibling `_cmos5l_rppd_ohms` has carried since #66 --
  `70.0e-6/w + 260.0·l/(w + 6.0e-9)`, `b=0 m=1` on every call), the
  formula-path values are written at six decimals so the round-trip stays
  inside the comparer's 1e-6 relative threshold (`.1f`'s half-milliare
  rounding is a ~7e-5 relative error on a 480 Ω unit and would have lost
  the pairing all over again), and `bandgap_core`'s re-mint under the pin
  reads devices **263/263** matched, nets **253/257**, zero resistor
  findings -- measured, not predicted (see the verdict table).
- **Freshness:** the two committed reports that recorded the retired flat
  reference (`bandgap_startup/lvs_report.json`,
  `bandgap_top/lvs_report.json`) were stale by construction and waived in
  `layout/evidence-freshness-waivers.json`, tracking #561 (the DR-0016
  re-mint backlog); both waivers **self-expired in #557**, which re-minted
  both reports against this reference (startup stays `match`/0 errors; top
  stays `mismatch` under the pairing regression — see the verdict table).
  #561 step 1's reference re-derivation re-opened the same two waivers;
  the #579 rebase re-minted `bandgap_top`'s report against the new
  reference (self-expiring its entry), and #561 step 2 then re-minted
  `bandgap_startup`'s report under the pin on the final tree (verdict
  unchanged in kind — `match`/0 errors), self-expiring and deleting the
  last entry.
- The `R`/`L`/`W` compared-parameter set and `parameter_tolerance` are
  untouched — the finding is resolved by fixing the stale side, not by
  hiding the comparison.


## PEX re-mint deferral (issues #571/#579, 2026-11-18; narrowed to top-only by #572)

Issue #571's tap-margin fix (`TAP_NWELL_MARGIN_UM` 0.1 → 0.3,
`layout/common.py`) regenerated `bandgap_amp`/`bandgap_core`/`bandgap_top`
and re-minted all three cells' `drc_report.json` (amp now **clean**, 0;
core/top honestly carrying the pre-existing Cont class the containment deck
surfaces — owned by #572/#573, with every Via1 class since closed by #574;
#572 has since closed its class at the source, see the verdict table)
and all three `lvs_report.json` (core under the DR-0016 `klt 0.8.0` pin;
amp's verdict is `match`, 0 findings, reproducible under any build). The
**PEX half is deferred, not skipped** — and the #579 rebase onto post-#574
main narrowed the deferral to a pure anchor re-pin: #574 re-extracted
`bandgap_core`/`bandgap_top` against its own Via1-fix GDS (retiring the
0.6.0-era mints this section originally described) and rotated the item-8
characterization inventory onto the result
(`measurements/2026-11-18-characterization-report/` pins the post-#574
`bandgap_top.pex.spice` by hash), so the #579 merged tree **keeps main's
post-#574 PEX netlists** and waives only their input-gds anchors, which
name the pre-#571 GDS. Re-extracting that #579 merged GDS would move no
netlist
byte (#571's NWell growth is extraction-invariant), but would re-mint the
reports under a different `klt` build and churn the hash-pinned item-8
inventory for zero electrical change — the PEX re-runs stay tracked in
#278/#275. Three facts make the deferral safe, each measured rather than
assumed:

- **The NWell fix is extraction-invariant.** Re-extracting a layout that
  carries every #571 geometry change *except* the well-margin growth
  produces byte-identical extraction output to the full fix; the fix moves
  a well edge, and extraction reads no NWell geometry. This is exactly the
  #579 merged tree's situation: its GDS differs from main's post-#574 GDS
  (which #574 extracted) by #571's well-margin growth and nothing else.
- **The pre-#574-era extraction delta is gone at the source.** The branch's
  original deferral rested on re-extracting moving 102 parasitic lines (the
  #556 routing refresh the 0.6.0-era committed netlist predated,
  `sha256:eac7901a...`); #574's re-extraction landed exactly that refresh,
  so the committed netlists are current modulo the NWell change above.
- **`bandgap_amp`'s re-mint changed no extraction byte** under the fix — its
  committed `bandgap_amp.pex.spice` is already the post-#556 geometry.

The waiver entries self-expire when `pex_extract_report.json` re-mints
against the merged GDS — and on main they did: **#561 step 2 ended this
deferral** by re-extracting both cells on the merged GDS under the pin, and
both netlists came out **byte-identical** to the kept post-#574 artifacts
(predicted by the first bullet above, measured there), so the item-8
inventory hash was unchanged and the two waiver entries were deleted with
no netlist churn. **#572's merge then re-opened the top half of the
deferral**: its Metal1 base-contact landing moves core geometry inside the
assembly (real Metal1 the extraction reads — at core the same-pin re-mint
moved `total_resistance_ohm` 219.26 → 224.14 and
`total_capacitance_ff` 178.50 → 180.71 with every card count and the
normalized netlist hash unchanged), so `bandgap_core`'s extraction pair was
re-minted under the pin against the #572 merged GDS and that cell's anchor
waiver self-expired and stays deleted — but `bandgap_top.pex.spice` is
*not* free to re-mint: it is a `dut[]` entry of the actively cited item-8
characterization report
(`measurements/2026-11-18-characterization-report/dependencies.json` pins
it by sha256), and #572's core fix sits inside that assembly, so the
committed top report stays #561 step 2's pin mint, its input-gds anchor
(that mint's recorded hash) is waived again under the same #571 deferral,
and the top anchor waiver carries forward until #278/#275's re-runs rotate
the inventory. **#573's fold re-opened the startup half the same way**: the
grid-constrained fold regenerated `bandgap_startup.gds` (44.772 → 48.74 µm
wide), and `bandgap_startup.pex.spice` is *also* an item-8 `dut[]` entry
pinned by hash, so the committed startup report keeps its audited netlist
and its input-gds anchor is waived under #573 — this time on the item-8 pin
alone, not on extraction-invariance: the fold genuinely moves `RPU`'s own
parasitic values and the nets routed around the wider block (measured under
the pin: device counts and parasitic-class counts unchanged, 331 netlist
lines of wire-R/C values move). Both anchor waivers self-expire when the
PEX re-mint tracked in #278/#275 regenerates the reports against the merged
GDS.

**#907 (2026-12-08) extended the deferral to all three SG13G2 PEX pairs,
on a new ground.** The PDK-convention fold regenerated `bandgap_core.gds`
too, so `bandgap_core`'s anchor is waived again — and this time a
curated-deck re-mint is not merely churn but *wrong*: the curated resistor
class has no bend model (klayout-tools#9428), so the re-extracted cards
read `R1 r=4513.07 L=34.55U`, `R2 r=10390.93 L=79.9U` and `RPU r=1994628.33
L=1407.86U` (`L = area/W`, the drawn conductor length) where the schematic
says `l=37.2u`, `82.7u` and `1411.3u`, and `sim/tools/gen_pex_netlist_body.py`
refuses to pair them. The committed PEX netlists therefore stay the audited
bytes on the PDK-runset evidence that the *drawn* serpentine is right (the
runset's `l`/`b`/`ps` reproduce each nominal within 0.013 % — see "The
PDK's serpentine convention"). All three entries are re-tracked at #907
and self-expire when the #278/#275 re-mint lands on a klt release carrying
klayout-tools#9428. The SG13CMOS5L extraction and PEX reports were re-minted
fresh (not pinned, not consumed by a bound record); their resistor cards
carry the same `area/W` `L`.

**#436 (2026-12-22) ended the deferral for `bandgap_top` only.** The amp
NMOS mirror moved to `w=40u l=4u` (issue #303), so the committed top
extraction no longer described the as-built block and the generator's
self-test failed on `M$1`'s `w=10u`. The resize was re-laid out
(`bandgap_amp/generate.py`, `MN_W`/`MN_L`) and both cells re-extracted under
the DR-0016 pin; the input-gds anchor is fresh, so the #907 top waiver
self-expired and is deleted. That re-extraction writes the bend-blind cards
above, and the resistor loop of the self-test then refused every fresh top
extraction on them -- reproduced on main's unchanged GDS and netlist, so a
gap of the pinned deck, not of the resize. The 2026-12-22 ruling (option A)
reconciled the generator rather than the deck: the three folded resistors
are now named by (model, W, terminal nets), the key the MOS legs already
use, and emitted at the schematic's `l` after each extracted `L` is checked
against a stated 10 % bend allowance (`RES_BEND_ALLOWANCE`; measured
shortfalls 7.1 % / 3.4 % / 0.24 %), so a real length disagreement still
fails. The body carries both lengths in its header. Moving the pin to a
release that carries klayout-tools#9428 and tightening the allowance is
#947. The core and startup pairs stay deferred exactly as #907 left them:
their cells did not change, and `bandgap_startup.pex.spice` remains
hash-pinned by the characterization inventory. The fresh top netlist
(`sha256:ce9c7bb2…`) orphans the `dut[5]` pin in the five dated
characterization reports, and the eight amp-bound `sim/` records the
carried design files make stale are waived under one tracking issue, #946,
with the re-runs in #278/#387/#413.


## Layer numbers

Read directly from `ihp-sg13g2/libs.tech/klayout/tech/sg13g2.lyp`'s own
`<name>`/`<source>` entries (IHP-Open-PDK `main` @ `22f2a25`, 2026-08-05 —
the same checkout `spec/porting-plan.md` cites), not invented:

| Layer | GDS (layer/datatype) |
|---|---|
| `Activ.drawing` | 1/0 |
| `GatPoly.drawing` | 5/0 |
| `nSD.drawing` | 7/0 |
| `Cont.drawing` | 6/0 |
| `Metal1.drawing` | 8/0 |
| `pSD.drawing` | 14/0 |
| `Via1.drawing` | 19/0 |
| `Metal2.drawing` | 10/0 |
| `NWell.drawing` | 31/0 |
| `nBuLay.drawing` | 32/0 |
| `EmWind.drawing` | 33/0 |
| `PolyRes.drawing` | 128/0 |
| `TEXT.drawing` | 63/0 |
| `EXTBlock.drawing` | 111/0 |
| `SalBlock.drawing` | 28/0 |

## Reproducing (SG13G2)

**The one complete SG13G2 build recipe**: all four cells (`bandgap_amp`,
`bandgap_core`, `bandgap_startup`, `bandgap_top` — the set `git ls-files
'layout/*/generate.py' | grep -v cmos5l` returns), then the reference
netlists, then the three `klt` steps per cell. The SG13CMOS5L port has its
own: "Reproducing (SG13CMOS5L)" below. Neither recipe covers the other's
cells.

**Run all four, in dependency order, whenever you touch a leaf generator.**
`bandgap_top/generate.py:242-244` *instances the three already-committed leaf
GDS files* rather than redrawing them, so it must run after the leaves, not
in the same loop. A partial re-run used to be silent: every freshness check
bound a *report* to the GDS committed beside it, nothing bound
`bandgap_top.gds` to the leaf GDS files it read, so an edited leaf plus a
subset regeneration landed with `hygiene` green and a top cell that no
longer matched its own leaves — found live in #573's control experiment and
closed by #588: the top's generator now writes
`bandgap_top/leaf_inputs.json` binding the committed top to the exact
sha256 of each leaf GDS it read, CI re-derives every hash (see "Evidence
freshness, enforced in CI" below), and a stale leaf fails the build naming
the leaf. The binding covers the **leaves** only: a top whose *own*
inter-cell routing has drifted from its generator source is still caught
only by re-running the byte-deterministic generator itself, not by CI —
re-running generators in `hygiene` was deliberately rejected to keep that
job stdlib-only and klayout-free (issue #588).

```bash
cd layout
python3 bandgap_amp/generate.py
python3 bandgap_core/generate.py        # 255-unit ladder + straps at TRIM_CODE
python3 bandgap_startup/generate.py
# bandgap_top reads the three leaf GDS files above as cell instances,
# so it must run after them, not in the same loop (it also rewrites
# bandgap_top/leaf_inputs.json, the leaf-hash sidecar CI freshness-checks):
python3 bandgap_top/generate.py
cd ..

python3 layout/lvs_reference.py         # per-code reference netlists

cd layout/bandgap_core                  # then ../bandgap_amp, etc.
klt drc  --deck sg13g2 bandgap_core.gds --format json > drc_report.json
klt lvs  lvs_request.json               --format json > lvs_report.json
klt extract --deck sg13g2 --parasitics bandgap_core.gds \
  -o bandgap_core.pex.spice --format json > pex_extract_report.json
# then the same three per cell, substituting that cell's own file names
```

(`uv run --with klayout python3 ...` if `klayout` is not already on the
active interpreter's path — matching `gf180-bandgap`'s convention.)

One per-cell deviation since #557: `bandgap_top`'s DRC line carried the
assembled block's cell-scoped waivers — from `layout/bandgap_top/`:
`klt drc --deck sg13g2 bandgap_top.gds --waivers drc_waivers.json
--format json > drc_report.json` (see "Via1 landings under the containment
deck (issues #556 and #557)" below for why the file exists). No other cell
waives anything. Since #573 the DRC waivers list is **empty** (every waived
class is closed at the source — see the verdict table; #907's fold added
none, its GDS is `clean`/0 with no waivers), and `klt drc`
rejects an empty waivers file, so the top's DRC line drops the
`--waivers` flag while the list stays empty; the file remains as the
convention record any future class re-enters under.

Every one of those outputs is **deterministic**: re-running the block above
against an unchanged tree reproduces all four `.gds` files byte-for-byte
(`SaveLayoutOptions.gds2_write_timestamps = False`, so re-running leaves
`git diff` empty) and every `drc_report.json` / `lvs_report.json` /
`pex_extract_report.json` / `*.pex.spice` exactly *for a given `klt`
build*. The 2026-11-17 #557 refresh re-minted `bandgap_core`,
`bandgap_startup` and `bandgap_top` under `klt 0.9.3.dev663` (the build
whose deck first carries the `require_containment` rules this issue's fix
is measured against — the PyPI pin of DR-0016 cannot see those rules, the
same tension #559 accepted for `bandgap_amp`); the 2026-11-18 #571 fix and
its #579 rebase onto post-#574 main re-minted `bandgap_amp`/`bandgap_core`/
`bandgap_top` again (DRC + top ERC under `klt 0.9.3.dev980`, klayout
0.30.12; LVS under the DR-0016 `klt 0.8.0` pin), keeping main's post-#574
PEX for core/top (see "PEX re-mint deferral"). `bandgap_startup` is
untouched by both and its committed reports remained #557's `dev663` mints,
still fresh against its unchanged GDS and the current reference. **#561
step 2 (2026-11-18) then re-minted every committed report in this tree —
all four cells' DRC/LVS/PEX plus `bandgap_top`'s ERC and PDK-runset LVS —
under the DR-0016 pin `uvx --from "klayout-tools==0.8.0"` itself, retiring
those dev-build mints: `jq -r .provenance.klt_version` over every committed
layout report now reads exactly `0.8.0`. The SG13G2 `*.pex.spice` netlists
re-minted byte-identically (so the kept post-#574 netlists — and the
item-8 inventory hash that pins one — are unchanged); the measured verdict
deltas are recorded in the verdict table above and the SG13CMOS5L section
below.** #572's Metal1 base-contact landing then re-minted the four
reports whose inputs its geometry moves — core/top DRC, top ERC and the
core PEX pair, plus the two core/top LVS layout anchors — on the #572
merged GDS, under the same `0.8.0` pin (the standard is unchanged; the
`dev1023` containment-deck mints its first pass carried were an artifact
of resolving against pre-#586 main and are retired here), while top's PEX
report stays #561 step 2's pin mint under the re-opened deferral. **#573's
PR then re-minted the five fold-affected cells (SG13G2
`bandgap_startup`/`bandgap_top`; SG13CMOS5L core/startup/top) on the
post-#593 merged tree under the same pin — every verdict unchanged in kind,
the top counts identical to #572's mint — keeping the two SG13G2 PEX
netlists as the audited item-8 DUT bytes under explicit anchor waivers.**
**#907's PR (2026-12-08) then re-minted every regenerated cell's DRC and
LVS, the CMOS5L extracts/PEX/ERC and the SG13G2 top's ERC and runset LVS
under the same pin on the PDK-convention fold: DRC `clean`/0 everywhere,
the three SG13G2 LVS reports carrying the waived bend-model regression
(klayout-tools#9428), and all three SG13G2 PEX netlists kept as the audited
bytes under anchor waivers — a curated-deck re-mint is measured and refused
(see "The PDK's serpentine convention").** **#947 (2026-12-26) re-minted
every report in this tree under the `klayout-tools==0.10.9` pin** (record
0018), in place, with the recipe exactly as written above plus one change:
the three folded-resistor LVS requests now declare
`options.parameter_tolerance: 0.002` (and `bandgap_startup`'s also scopes
`compare_parameters.rhigh` to `R`/`L`/`W`), so a fresh `klt lvs` reads
`bandgap_startup` `match`/0, `bandgap_top` 4 errors and `bandgap_core` 10
(see the verdict table). Mint from inside the repository checkout: 0.10.9
records `layout`/`reference`/`netlist_path` as `{path, scope: "repo"}`
objects resolved against the git root, and a report minted from a directory
outside any repository records `scope: "external"` with no path, which
`check_evidence_formats.py` refuses.

The read-only `klt cells`/`stats`/`layers` queries are quoted with the
geometry facts they produced, under each cell's own section below.

## Tooling-friction findings (`spec/porting-plan.md` §7, items 2 and 3)

Both checked concretely against SG13G2's own native PyCell source
(`ihp-sg13g2/libs.tech/klayout/python/sg13g2_pycell_lib/ihp/`), per this
issue's acceptance criteria — not simulated, not assumed.

### 1. `npn13G2`'s `Nx` parameter: a real, independently-drawn multi-stripe layout — confirmed

Reading `npn13G2_code.py`'s `genLayout()`: the PCell's outer loop is
`for pcIndexX in range(int(math.floor(Nx)))`, and **inside** that loop it
draws a separate `Via1` pair, `EmWind` window, `Cont` pair, and `Activ`/
`nSD` detail **per index**, each offset by `stepX * pcIndexX` (`stepX =
1.85` µm — the emitter-stripe pitch). Only the collector/base metal rails
and the outer `TRANS`/`pSD`/`Activ` boundary polygons are drawn once,
spanning the full `stretchX = stepX*(Nx-1)`-wide row. This is unambiguously
**Nx real, independently-placed emitter stripes on a fixed pitch, not a
single shape whose parameters merely scale a SPICE model** — confirming
`spec/porting-plan.md` §2/§5's "closer to gf180's directly-sizable device"
framing at the *layout* level, not just the SPICE-subckt level.

`layout/common.py`'s `draw_npn13g2()` replicates exactly this fact (using
the PCell's own `stepX = 1.85 µm` pitch and its default `le`/`we` emitter-
window size), and `bandgap_core.gds`'s `Q2` instance (`Nx=8`) draws 8
separate `EmWind` windows at that pitch — visible in the committed GDS
itself, not just asserted in this README (see "Cell: `bandgap_core`"
below: `klt layers` reports exactly 10 `EmWind` shapes across
`Q1`+`Q2`+`Q3`).

**One caveat, not glossed over**: "independently-placeable" needs a second
qualifier. Within **one** PCell instantiation, the Nx stripes are real,
separate geometry — but they are placed automatically, at a fixed pitch, in
a single row, by that one PCell call. The PCell itself does not expose a
way to interleave a single instance's own stripes into an external
common-centroid pattern (e.g. splitting Q2's 8 stripes across two
physically-separated locations) — that would require decomposing into
multiple smaller-`Nx` PCell calls placed by the caller, the same way
`klt gen`'s `mos_array`/`bjt_array` families let a caller choose
`topology='common_centroid'` externally. Whether this repo's eventual
common-centroid matching plan needs that decomposition is downstream
floorplan work (out of this issue's scope), not answered here — this
finding only settles the narrower question `spec/porting-plan.md` §7 item 3
asked: real per-stripe geometry, not a SPICE-only trick.

### 2. `pnpMPA`'s layout-pcell pinout vs. its 3-terminal schematic symbol — mismatch confirmed

`pnpMPA.sym` (the xschem schematic symbol, `ihp-sg13g2/libs.tech/xschem/
sg13g2_pr/pnpMPA.sym`) declares three named pins: `collector` (pin 1),
`base` (pin 2), `emitter` (pin 3) — a standard 3-terminal bipolar symbol,
exactly as `spec/porting-plan.md` §7 item 2 described it.

Reading `pnpMPA_code.py`'s `genLayout()`, the **layout** PCell creates
exactly three named pins via `dbCreatePin()`: **`PLUS`**, **`MINUS`**, and
**`TIE`** — a diode-style 2-terminal-plus-substrate-tie layout (`PLUS`/
`MINUS` are drawn as the two `Activ`/`Metal1` islands the model's own
header comment's `DUT: diode_pp=pnpMPA` name already hinted at; `TIE` is
the surrounding `pSD` guard-ring contact). **There is no layout pin named,
or corresponding one-to-one to, `collector`/`base`/`emitter`** — the
layout PCell's own pin *count* (3) coincidentally matches the schematic
symbol's pin count, but the *names* and the underlying *terminal topology*
do not: a diode-connected 2-terminal device with a tie ring is not the
same electrical structure as an independently-contactable 3-terminal
bipolar transistor layout.

This confirms `spec/porting-plan.md` §7 item 2's suspicion and strengthens
`spec/decision-records/0001-bipolar-device-selection.md`'s decision to keep
`pnpMPA` a documented *fallback* rather than a primary device: were
`pnpMPA` ever promoted to primary, someone would first need to resolve
this pin-mapping mismatch (at minimum, confirm which of `PLUS`/`MINUS`
corresponds to which of `collector`/`base`/`emitter` in the underlying
device physics, and how — or whether — the third schematic terminal maps
onto the `TIE` ring at all) before layout capture could proceed the way it
did for `npn13G2` in this issue. **Not filed against `klayout-tools`** —
this is a property of the IHP-authored PDK PyCell library's own content,
not a `klt`/`klayout-tools` tool capability gap, so it does not meet the
friction protocol's "generic tool gap" bar (`CLAUDE.md`). Recorded here,
in this issue's closing comment, and cross-referenced from DR-0001 as
the appropriate record per this issue's own acceptance criteria.

### 3. New finding (not anticipated in `spec/porting-plan.md` §7): `klt gen` has no SG13G2 support at all

Not one of the two specific checks this issue asked for, but discovered
while attempting the pcell-generated provenance path (see "Provenance"
above) — every `klt gen` analog-primitive generator hard-rejects the
SG13G2 PDK family. This **is** a generic `klt`/`klayout-tools` tool gap
(not a PDK-content fact), so it **was** filed:
[klayout-tools#1266](https://github.com/2AMLogic/klayout-tools/issues/1266).

## DRC/LVS verification (issues #12, #20)

Fresh, committed `klt drc`/`klt lvs` reports for both cells — the first
time either tool has been run against a real SG13G2 layout in this repo.
No SG13G2 PDK install (IHP-Open-PDK checkout) was needed for either: `klt
drc`'s default `--engine curated` and `klt lvs`'s default `"klayout"`
engine both run against `klt`'s own pip-installed, declarative
`decks/sg13g2.py` deck (klayout-tools#905/#911) — a real, `git`-pinned
IHP-Open-PDK v0.3.0 checkout is that deck's own build-time provenance
source, not a runtime dependency of running it.

### DRC — clean (SG13G2)

| Cell | Report | Status | Deck (content hash) |
| --- | --- | --- | --- |
| `bandgap_core` | `layout/bandgap_core/drc_report.json` | **#947 (2026-12-26):** `clean`, 0 violations — re-minted under the `0.10.9` pin (record 0018), deck `sha256:bcfa8067...`, which also carries `cont.ongrid.1` and `metal1.enclosing.cont.1` at 0. `clean`, 0 violations — re-minted 2026-12-08 under the same pin deck on issue #907's PDK-convention fold (0 under a dev-build deck carrying `cont.ongrid.1` as well) | `sg13g2`, `sha256:bcfa8067...` at the 0.10.9 pin (was `sha256:1c95db40...` under 0.8.0). `sg13g2`, `sha256:1c95db40...` (the #561 step-2 `klt 0.8.0` pin deck, 2026-11-18 — the retired `sha256:f9771af8...` mint of issue #272 graded the same verdict: the 255-unit trim ladder, its 254 `Metal1` series links and its `Metal2` straps introduce no new violations; the one violation the first pass did find, a `metal1.enclosing.via1.1` on `tn0`'s Via1 landing, was a real zero-enclosure defect and is fixed in `generate.py`) |
| `bandgap_startup` | `layout/bandgap_startup/drc_report.json` | **#947 (2026-12-26):** `clean`, 0 violations — re-minted under the `0.10.9` pin (record 0018), deck `sha256:bcfa8067...`, which also carries `cont.ongrid.1` and `metal1.enclosing.cont.1` at 0. `clean`, 0 violations — re-minted 2026-12-08 under the same pin deck on issue #907's PDK-convention fold (0 under a dev-build deck carrying `cont.ongrid.1` as well) | `sg13g2`, `sha256:bcfa8067...` at the 0.10.9 pin (was `sha256:1c95db40...` under 0.8.0). `sg13g2`, `sha256:1c95db40...` (the `klt 0.8.0` pin deck — re-minted 2026-11-18 on issue #573's grid-constrained RPU fold, same verdict as the retired `sha256:894326a4...` mint of issue #155; the pin deck predates the `cont.ongrid.1` rule, and a dev-build deck carrying it also grades the fold-fixed GDS `clean`/0 of any class, where the pre-#573 GDS carried 4 `cont.ongrid.1` — the issue's own measured finding) |

The 26 `cont.width.1` violations this issue's own informational run
originally found (see "What this layout is / is not (SG13G2)" above) were
fixed by widening the narrow axis of every simplified `Cont` pad in
`draw_npn13g2`/`draw_hv_mos` (`layout/common.py`) from 0.15 µm to 0.18 µm —
0.02 µm clear of the curated deck's real 0.16 µm `Cnt.a` minimum-width
floor, verified against `ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/
feol/5_14_cont.drc`'s own cited rule. This was judged a genuine (if small)
layout defect, not an inherent artifact of this layout's simplification —
the fix only grows each `Cont` box further into its own device's already-
generous `Activ`/`Metal1` margin (verified: re-running finds 0 new
violations of any kind, not just a disappeared `cont.width.1` count).
Reproduce: `klt drc --check layout/bandgap_core/drc_report.json` (or
`--rerun` for a full re-check), run from the repo root. `draw_poly_res`'s
new `rppd`/`rhigh` marker geometry (issue #20, below) adds no DRC exposure
of its own — the curated deck declares no rules at all for
`PolyRes`/`EXTBlock`/`pSD`/`SalBlock`/`nSD`, and the new `GatPoly` resistor
body is comfortably clear of every `Gat*`/`Cnt.d` floor (re-verified after
that change; both cells stayed `clean`, 0 violations, not merely assumed
still clean from before).

### LVS — `bandgap_startup` reaches `match`, `bandgap_core` narrowed to its one permanent cause (issues #20/#27, #161)

> **Dated note (issue #907, 2026-12-08).** The `match` below is the pre-#907 verdict. #907's PDK-convention fold made the curated deck's missing bend model (klayout-tools#9428) visible on `RPU`: the re-minted report reads `mismatch` with 4 `device.property` errors, waived in `layout/report-regression-waivers.json`. See "The PDK's serpentine convention (issue #907)" for the measurement and the disposition; everything else on this table is unchanged.

| Cell | Report | Status | Engine |
| --- | --- | --- | --- |
| `bandgap_core` | `layout/bandgap_core/lvs_report.json` | **#947 (2026-12-26):** `mismatch` (15 findings, **10 error-severity**: `device.unmatched` 5, `net.unmatched` 4, `topology` 1; 262/263 devices, 251/257 nets) — re-minted under the `0.10.9` pin with `options.parameter_tolerance: 0.002`; `R1` pairs and its residual is tolerated, `R2` stays unpaired on the engine's exact-equality pairing (klayout-tools#11339), see the verdict table. **#907 (2026-12-08):** `mismatch` (15 findings, 12 error-severity, 261/263 layout devices matched, 249/257 nets) — re-minted under the same pin on the PDK-convention fold and waived in `layout/report-regression-waivers.json`: the +8 errors are the curated deck's bend-blind `r`/`l_um` on `R1` and `R2` (klayout-tools#9428), see "The PDK's serpentine convention". Pre-#907: `mismatch` (7 findings, 4 error-severity, **263/263 layout devices matched** — the error count is unchanged by issue #272's 255-device trim ladder, and the 4 errors are still exactly `Q1`–`Q3` `device.unmatched` plus their own class-level topology entry, the permanent bipolar-recognition cause. The three warnings are `device.bulk_reconciled` and `device.geometry_not_compared` disclosures plus the benign `nfet` topology note — the #272-era `device.parameter_excluded` pair became these when #561 step 1's `rppd.sym`-derived reference let every resistor reach parameter comparison under the #561 step-2 `klt 0.8.0` re-mint; see "Trim ladder layout (issue #272)" above and the "Permanent blockers" table below (issue #161)) | `klayout` (`klayout.db.NetlistComparer`) |
| `bandgap_startup` | `layout/bandgap_startup/lvs_report.json` | **#947 (2026-12-26):** `match` (5 warning-severity findings, **0 error-severity**; 3/3 devices, 5/5 nets) — re-minted under the `0.10.9` pin with `options.parameter_tolerance: 0.002` and `compare_parameters.rhigh: [R, L, W]`, the scope `bandgap_top` already used: `RPU` reads `L=1410.032973U` against `1411.3U` (−0.09 %) and is absorbed as 2 `device.parameter_tolerated` warnings. The cell is back to its pre-#907 verdict. **#907 (2026-12-08):** `mismatch` (7 findings, 4 error-severity: `device.property` x4 on `RPU` -- `l_um` 1407.86 against 1411.3, the curated deck's missing bend model, klayout-tools#9428; 2/3 devices, 2/5 nets matched) — re-minted under the same pin on the PDK-convention fold and waived; the cell no longer reaches `match` until a klt release carrying that fix is pinned. Pre-#907: **`match`** (`error_count: 0`; `mismatch_count: 3` is three `severity: "warning"` disclosures — `device.bulk_reconciled`, `device.geometry_not_compared`, and the benign `nfet` topology note; `device.geometry_not_compared` joined after #557's pin re-mint, the report was the #561 step-2 `klt 0.8.0` mint, and #573's PR re-minted it again on the fold-fixed GDS — verdict unchanged in kind; see the "Permanent blockers" table below (issue #161)) | `klayout` (`klayout.db.NetlistComparer`) |

Reproduce: `klt lvs layout/bandgap_core/lvs_request.json` (run from
`layout/bandgap_core/`, since the request's relative paths resolve against
its own directory — see `docs/cli/lvs.md` in `klayout-tools`); `klt lvs
--check layout/bandgap_core/lvs_report.json` (same directory) verifies the
committed report against the current inputs without re-running the compare.

**Reference-netlist conversion.** `design/netlist/bandgap_core.spice`/
`bandgap_startup.spice` (landed by #9) are written in the subckt-call form
xschem/ngspice always emit (`XM1 d g s b sg13_hv_pmos w=10u l=1u ...`), but
`klt lvs` requires the plain-element form and its own automatic converter
(`reference.form: "subckt-call"`) turned out to be MOS-only — it hard-fails
on this circuit's 3-terminal `rppd`/`rhigh` resistor calls (misdetected as
malformed 4-terminal MOS calls, since they also carry `l`/`w`) and silently
mishandles its parameter-only `npn13G2` bipolar calls (no `l`/`w`, so they
pass through as unresolved subcircuits instead of converting, corrupting
the whole reference into an auto-synthesized-subcircuit hierarchy that
cannot structurally match the layout side's flat netlist at all). Confirmed
by running both the unconverted and `subckt-call`-converted reference
directly (see this issue's own PR for the exact commands/output). **Filed
generically against `klayout-tools`**, per `CLAUDE.md`'s friction protocol:
[klayout-tools#1269](https://github.com/2AMLogic/klayout-tools/issues/1269).
Worked around here with `layout/lvs_reference.py`, a small, repo-local,
deterministic script that reads `design/netlist/*.spice` and emits the
`layout/*/*.lvs_reference.spice` plain-element files the committed
`lvs_request.json`s actually reference — regenerate with
`python3 layout/lvs_reference.py` after any `design/netlist/*.spice`
change. **Updated for issue #20's resistor-recognition rescope**: each
`R`-card now carries its real model name (`rppd`/`rhigh`) and `L=`/`W=`
geometry after its literal resistance value (`R2 sns2 cb2 10753.843470 rppd
L=82.7U W=2U` — #561 step 1 writes the formula-derived values at six
decimals; the example's shape is unchanged), not a bare value-only card —
`NetlistSpiceReader` names a
bare-value R-element's device class the fixed generic `RES`, which can
never pair against `klt`'s sg13g2 deck's own `rppd`/`rhigh`
`ResistorDevice.name` on the layout side; the model-name form lets the
reader assign the class from that token instead (verified interactively:
produces an `RPPD`/`RHIGH`-named class on the reference side, which
`NetlistComparer.same_device_classes`'s default same-name matching pairs
case-insensitively against the layout's own lowercase `rppd`/`rhigh` —
confirmed against this repo's own real `klt lvs` run, not merely asserted
from the API docs' wording, see "Resistor recognition" below).

**Updated again for issue #272's mask-option trim ladder.**
`design/netlist/bandgap_core.spice` stopped being a flat device list at
issue #229: its top level now mixes nine real device calls with one
*subcircuit* call (`XXTRIM tn0 cb3 sub! bandgap_trim`), whose body is
inlined in the same file. Neither existing entry point could express that —
`convert()` requires every `X` line to *be* a device (so `XXTRIM` raised on
its unrecognised "model") and `flatten()` requires every top-level `X` line
to be a subckt call (so `XM1` would have). `convert_with_metal_options()`
handles the mix, resolving the ladder to the single code its own
`.param trim_code` default selects; `flatten()` learned to do the same for a
*grandchild* call, which is what `bandgap_top` now contains. Why an LVS
reference for a mask-option block is necessarily per-code, and the upstream
filing for the missing `klt lvs` capability, are both under "Trim ladder
layout (issue #272)" above.

### Resistor recognition (issue #20 rescope, 2026-08-23)

`rppd`/`rhigh` poly-resistor recognition landed upstream in `klt`'s curated
`sg13g2` deck (klayout-tools#1236/#1248, both merged) — but it requires
geometry `layout/common.py::draw_poly_res` did not draw. This pass adds it:

- **`GatPoly` is the deck's real resistor *body* layer** —
  `klayout_tools.decks.sg13g2.EXTRACTION_DECK.resistors`'s own
  `body=(5, 0)` field — **not** `PolyRes` (128,0), which is only the
  *marker* layer ANDed with it. Before this issue, `draw_poly_res` drew
  only `PolyRes`; with no `GatPoly` present at all, the recognised
  `body` region was always empty regardless of which marker layers were
  drawn. `draw_poly_res` now draws a `GatPoly` "dog-bone" (a narrow core
  matching the marked segment's own `w`/`l` exactly, with a *wider* head
  at each end for the terminal contacts) — the narrow/wide-head split
  matters beyond DRC: `klt`'s native `kdb.DeviceExtractorResistor`
  requires the un-marked conductor left after the marked core is cut out
  to split into exactly **two** disjoint polygons (one per terminal); an
  initial uniform-width attempt left a thin un-marked sliver connecting
  both heads into one polygon, and `klt extract` logged `"Expected two
  polygons on contacts interacting with one resistor shape (found 1) -
  resistor shape ignored"` and dropped the device (verified directly, not
  assumed — see this issue's own PR).
- **Marker layers**: `PolyRes` (128,0, unchanged), `EXTBlock` (111,0),
  `pSD` (14,0), `SalBlock` (28,0) — `rppd`'s own `requires` tuple — drawn
  coincident with the marked core for every resistor instance (`R1`/`R2`
  in `bandgap_core`, `RPU` in `bandgap_startup`). `RPU`'s schematic model
  is `rhigh`, which additionally *requires* `nSD` (7,0) over the same
  segment (the layer that positively disambiguates it from `rppd`, whose
  own `excludes` drops any segment carrying `nSD`) — `draw_poly_res` now
  draws that too when `flavor="rhigh"`, so `RPU` recognises as the
  electrically-correct `rhigh` class (1360 Ω/sq) rather than mis-resolving
  to `rppd` (260 Ω/sq).
- **The installed `klt` needed upgrading.** This environment's pinned
  `klayout-tools` (`0.2.0`, pip) predates klayout-tools#1236/#1248 — its
  `decks/sg13g2.py` declares no `EXTBlock`/`pSD`/`SalBlock`/resistor
  recognition at all, so the first re-run after drawing the new marker
  layers still extracted 0 resistor devices. Upgrading to the current
  PyPI release (`klayout-tools==0.3.0`, `uv tool install klayout-tools==0.3.0
  --force`) picked up the merged capability; re-running then recognised
  `R1`/`R2` as `rppd` and `RPU` as `rhigh` (`klt extract`'s own
  `device_counts`). Not itself a layout change, but recorded here since a
  future pass re-diagnosing "why doesn't `klt extract` see my marker
  layers" should check the installed `klt`/`klayout-tools` version before
  re-investigating the geometry.

**Result: `R1`/`R2`/`RPU` move from *never extracted* to recognised,
correctly classed, and genuinely candidate-paired by `klt lvs` — but not
all the way to `device.matched`.** Before this pass, `klt extract` found 0
resistor devices at all (`device_counts: {"pfet": 3}` only) and `klt lvs`'s
`RES`-class reference devices (`R1`/`R2`/`RPU`) were each a fully isolated,
one-sided `device.unmatched` finding (`device.reference` populated,
`device.layout: null` — no candidate on the layout side even existed).
After this pass, `klt extract` reports `device_counts: {"pfet": 3, "rppd":
2}` (`bandgap_core`) / `{"nfet": 2, "rhigh": 1}` (`bandgap_startup`), and
`klt lvs` now finds a real two-sided candidate pairing for every one of
them (e.g. `bandgap_core`: `{"class": "rppd", "device": {"layout": "$4",
"reference": "2"}}` — both sides populated in the *same* mismatch entry,
the same shape the deck-recognised `pfet`/`nfet` MOS devices already had).
That pairing still resolves to `device.unmatched`, not `device.matched`,
for the same reason the `pfet`/`nfet` pairings do (see "Net effect"
below): `counts.nets.matched` is `0` on **both** cells, for **every**
top-level net (`vdd`, `vss`, `sns1`, `sns2`, `cb2`, `cb3`, `vref`, `fb`/
`det`) — a total, circuit-wide net-topology break the three permanent
blockers below cause on their own, independent of resistor recognition.
No device on either cell — MOS or resistor — can reach `device.matched`
while every net it touches is itself unmatched; this is not a new or
resistor-specific gap this pass introduced, it is the same pre-existing
break #27 already fully diagnosed (causes 1 and 3 below directly corrupt
the net graph; cause 2, `bandgap_startup`'s `poly_label` gap, does the
same for `MKFB`'s gate net specifically). Re-attempting `hints.same_nets`
to force a match here would face the identical `hints.rejected` outcome
#27's own PR already hit for the MOS devices, for the identical root
cause — not re-attempted, per this issue's own explicit scope boundary.

**#20's routing is real and verified, but does not, on its own, close the
gap** — `klt extract`'s own device/net breakdown confirms the physical
connectivity is now correct: every schematic net (`vdd`, `fb`, `sns1`,
`sns2`, `vref`, `cb2`, `cb3`, `vss`/`det`) extracts to a single, named,
physically-merged net (`bandgap_core.gds`: 11 layout nets across the 3
recognised `pfet` devices' terminals, vs. #12's pre-routing 12
*disconnected* nets for the same 3 devices; `bandgap_startup.gds`: 5 nets
for 2 `nfet` devices). Re-running after #20's routing landed found the
original cause 2 from #12 (no top-level routing) genuinely closed, but
surfaced **two further, independent, out-of-this-repo's-control causes**
that #12's original two-cause attribution did not anticipate — both
confirmed by direct experiment, not inferred:

1. **Bipolar device recognition is permanently declined upstream**
   (`klayout_tools.decks.sg13g2.EXTRACTION_DECK` still models no bipolar
   device class at all; `klayout-tools#1242` investigated and declined it
   permanently — closed as `klayout-tools#1232`'s own `completed`, a
   docs-only PR, not something a future pass should re-investigate). Every
   `Q1`–`Q3` (`bandgap_core`) device is therefore necessarily
   reference-only in the compare — `device.unmatched`, class `NPN13G2`.
   **Resistor recognition, by contrast, is resolved** — see "Resistor
   recognition" above: `R1`/`R2`/`RPU` are no longer in this bucket as of
   this issue.
2. **Resolved upstream, not yet exercised by this layout**: the curated
   deck previously declared no well/substrate-tap layer at all; this was
   filed as [klayout-tools#1273](https://github.com/2AMLogic/klayout-tools/issues/1273)
   and closed/merged 2026-08-21 — `decks/sg13g2.py` now declares
   `tap_nplus=(7, 0)` (`nSD`)/`tap_pplus=(14, 0)` (`pSD`), the same
   implant-derived tap-region fallback `gf180mcu.py`'s own deck already
   used (issue #1084). Re-verified directly for this issue (not assumed
   still-broken from #27's original text): `klt extract` **still** reports
   `device.body_unverified` for every `pfet`/`nfet` body terminal on both
   cells, because this repo's own `draw_hv_mos` (`layout/common.py`) draws
   no distinct tap/well-tie ring at all — with the deck-side capability now
   present but no drawn tap geometry anywhere to derive a real net from,
   every body terminal still falls back to an anonymous (`bandgap_core`,
   PMOS) or deck-synthesized `vsubs` (`bandgap_startup`, NMOS) net. This is
   now a **layout gap**, not a deck gap — actionable by a future issue that
   adds tap-ring geometry to `draw_hv_mos`, out of this issue's own scope
   (marker-layer resistor recognition only).
3. **New finding, `bandgap_core` only: a genuine device-symmetry ambiguity
   cause 1 exposes.** `M1`/`M2`/`M3` are drawn with *identical* `w`/`l`
   (`10u`/`1u`) and identical `source`/`gate` nets (`vdd`/`fb`); the only
   thing that structurally distinguishes them in the *real* schematic is
   which downstream bipolar/resistor device each one's drain net connects
   to (`M1`→`Q1` directly, `M2`→`R2`→`Q2`, `M3`→`R1`→`Q3`) — devices cause
   1 above makes invisible to the layout-side extraction. With those
   devices gone, the layout's own extracted netlist has a real graph
   automorphism: swapping any pair of `{M1, M2, M3}` (and their drain
   nets) produces an indistinguishable netlist, so no structural,
   name-independent matcher can uniquely pair, say, layout `$1` to
   reference `M1` specifically rather than `M2` or `M3`. Verified directly,
   not just inferred: adding explicit `hints.same_nets` pairings (`klt
   lvs`'s own mechanism for exactly this situation, `docs/cli/lvs.md`
   "Hints") for `vdd`/`sns1`/`sns2`/`vref` (and separately, for
   `bandgap_startup`'s asymmetric `MSENSE`/`MKFB` pair, `det`/`fb`) still
   produced `hints.rejected` for every declared pairing, each run also
   reporting `net.merged`/`net.split` findings — the comparer's own
   evidence that a *different*, conflicting correspondence is equally
   valid under the layout's own (more symmetric) graph structure. This
   confirms the ambiguity is real, not a hint-application mistake, and
   that cause 2 above (the body-net gap) alone is already sufficient to
   block a clean match even on `bandgap_startup`'s asymmetric device pair,
   independent of this symmetry issue. Not filed against `klayout-tools` —
   this is a consequence of cause 1 (already filed, out of scope) combined
   with this specific circuit's own topology, not a `klt` capability gap.
   **Re-tested under issue #20's resistor recognition (issue #149's own
   pre-implementation step, 2026-08-30):** with `R1`/`R2` now recognised
   and genuinely differing in length, re-declaring the *same*
   `hints.same_nets` pairing (`sns2`↔`SNS2`) against the (still symmetric,
   pre-#149) `M1`/`M2`/`M3` still produced `hints.rejected` plus the same
   full `net.merged`/`net.split` cascade this bullet originally found —
   resistor recognition alone does **not** narrow the automorphism (the
   comparer's canonicalisation pass apparently does not use
   recognised-but-still-identical-`w`/`l` MOS parameters to disambiguate on
   its own — confirmed a second way, see "`M1`/`M2`/`M3` automorphism
   resolved" below: a *tiny*, non-decomposed `w` perturbation alone
   (`M1=10.00u`/`M2=10.02u`/`M3=10.04u`, still 1 device per branch) also
   left the same cascade fully intact). **RESOLVED by issue #149's
   schematic-level fix** (unit-device decomposition, not routing/hints,
   and not a parameter-value nudge either — see below for why only a real
   device-*count* difference actually works against this deck) — see
   the "Permanent blockers" table below (issue #149) for the fix
   and the direct `klt extract` evidence that the ambiguity is gone.

Net effect: even the devices the deck *does* recognise on both sides
(`pfet` `M1`/`M2`/`M3` in `bandgap_core`; `nfet` `MSENSE`/`MKFB` and
`rhigh` `RPU` in `bandgap_startup`; `rppd` `R1`/`R2` in `bandgap_core`)
still show as `device.unmatched` — not because #20's routing (or this
issue's own resistor-recognition work) is wrong; both are verified correct
(`klt extract`'s own net counts for routing, and the fresh `rppd`/`rhigh`
`device_counts` for resistor recognition, both above). `counts.nets.matched`
is `0` on both cells for **every** top-level net, so no device pairing
attempted against any of those nets can resolve to `device.matched` either
— see "Permanent blockers" below for the three causes this traces to.
`status: "mismatch"` is reported honestly rather than claimed clean or
silently downgraded to warnings — per `CLAUDE.md`, "Verification is the
product": this repo's DRC result is a genuine pass; its LVS result is a
genuine, fully-explained fail, not fabricated evidence either way.

### Permanent blockers (issue #20 rescope, 2026-08-23; only cause 1 is still live)

One cause remains **permanently unreachable through routing, marker-layer
geometry, or `klt lvs` hints alone** — a future pass should not
re-investigate it from scratch without a new upstream capability or a
schematic-level circuit change:

1. **Bipolar (SiGe HBT) device recognition is permanently declined
   upstream** (`klayout-tools#1242`, closed; `klayout-tools#1232`'s own
   `completed` docs-only PR, no code change to wait on). Every
   `Q1`–`Q3` (`bandgap_core`) instance stays `device.unmatched`,
   class `NPN13G2`, indefinitely.

Pre-#907 (2026-12-08), `bandgap_startup` reached `status: "match"` (`error_count: 0`; its
`mismatch_count: 3` is three `severity: "warning"` disclosures — the
`device.bulk_reconciled` reconciliation, a `device.geometry_not_compared`
disclosure, and the benign `nfet` topology note — never a real
defect). `bandgap_core` cannot follow it: its report narrows to *exactly*
cause 1 plus the same two disclosure-only warnings and the benign `nfet`
topology note (7 findings total under the #561 step-2 `klt 0.8.0` re-mint).

The other two causes originally recorded here, and the two defects their
fixes exposed, are all **resolved**; the full investigation and verification
evidence for each lives in the linked issue/PR, not here:

| # | Was | Resolved by | Fix, in one line |
|---|-----|-------------|------------------|
| 2 | `bandgap_core`'s `M1`/`M2`/`M3` pfets were a genuine graph automorphism (identical `W`/`L`, source and gate nets) that no routing or `hints.same_nets` could break | issue [#149](https://github.com/2AMLogic/sg13g2-bandgap/issues/149) / PR [#154](https://github.com/2AMLogic/sg13g2-bandgap/pull/154) | Schematic-level unit-device decomposition (`M1` one `w=10u` finger, `M2` two (`9u`+`1u`), `M3` three (`8u`+`1u`+`1u`)) so `klt extract` sees 6 distinct pfets. Not electrically exact (PSP103 is not scale-invariant in `W`): 45-corner closed-loop PVT re-run, max `vref(3ms)` delta 0.366% vs. the pre-#149 baseline, TC moved <=1.3 ppm/C |
| 3 | `bandgap_startup`'s `MSENSE.gate` net extracted anonymous (`$4`): the `sg13g2` deck declared no `poly_label` layer | issue [#152](https://github.com/2AMLogic/sg13g2-bandgap/issues/152), upstream [klayout-tools#1476](https://github.com/2AMLogic/klayout-tools/issues/1476) / [#1481](https://github.com/2AMLogic/klayout-tools/pull/1481) (merged 2026-08-30) | Deck now sets `poly_label`; `klt lvs` extracts the gate net as `sns1`, matching the schematic |
| — | No well/substrate-tap geometry: MOS body terminals fell back to an anonymous or deck-synthesized `vsubs` net | issue [#155](https://github.com/2AMLogic/sg13g2-bandgap/issues/155) / PR [#158](https://github.com/2AMLogic/sg13g2-bandgap/pull/158) | `draw_hv_mos` (`layout/common.py`) draws a tap ring per MOS, bridged on `Metal1` into the device's real body net. DRC stayed clean; mismatches `bandgap_startup` 16 -> 5, `bandgap_core` 36 -> 10 |
| — | `det`/`vss` nets paired but tripped a `topology` "name identity conflict" over case alone (`NetlistSpiceReader` upper-cases every net name; this repo's labels were lower-case) | issue [#157](https://github.com/2AMLogic/sg13g2-bandgap/issues/157) / PR [#160](https://github.com/2AMLogic/sg13g2-bandgap/pull/160) | `Builder.label()` (`layout/common.py`) upper-cases the text it draws on the deck's net-naming layers; no reference-script change or hint. `bandgap_startup` 5 -> 3 |
| — | `rppd`/`rhigh` extracted with a synthesized third bulk terminal while `layout/lvs_reference.py`'s `R`-cards are two-terminal: `device.unmatched` on every resistor | issue [#161](https://github.com/2AMLogic/sg13g2-bandgap/issues/161) / PR [#163](https://github.com/2AMLogic/sg13g2-bandgap/pull/163) | `request.reference.device_bulk` in each cell's `lvs_request.json` (`VSS` for `bandgap_startup`'s `rhigh`, `vsubs` for `bandgap_core`'s `rppd`); `klt lvs` discloses each as a `severity: "warning"` `device.bulk_reconciled`. `bandgap_startup` became the first cell here to `match`. Also fixed `check_evidence_formats.py`, which had wrongly asserted `(status == "match") == (mismatch_count == 0)` |

## Evidence freshness, enforced in CI

Per the klayout-tools evidence ladder, **staleness is failure**: a report whose
verdict was produced against a different GDS than the one committed today is not
evidence, however clean it reads. Every report here records the sha256 of what it
consumed —

| report | recorded input hash | checked against |
|---|---|---|
| `drc_report.json` | `provenance.input.content_hash` | `<cell>.gds` |
| `lvs_report.json` | `environment.layout_sha256` | `<cell>.gds` |
| `lvs_report.json` | `environment.reference_sha256` | `<cell>.lvs_reference.spice` |
| `pex_extract_report.json` | `provenance.input.content_hash` | `<cell>.gds` |
| `pex_extract_report.json` | `netlist_sha256` | `<cell>.pex.spice` |
| `leaf_inputs.json` (each assembly top) | `leaves[].sha256` | the listed leaf `<cell>.gds` files |

— and `.github/scripts/check_evidence_formats.py` re-derives all six on every
push and PR. A mismatch fails the build. The checker also asserts each report is
internally consistent (a `clean` DRC has zero violations, a `match` LVS has zero
mismatches) and that the DRC report still enumerates its deck coverage gaps —
but it deliberately does **not** demand a particular verdict. This repo's LVS
legitimately reads `mismatch` for the reasons documented above; CI's job is to
keep that verdict honest and fresh, not to demand one the deck cannot produce.

**The last row is the assembly-top leaf binding (issue #588).** A top's
`generate.py` does not redraw its leaves — it reads the committed leaf GDS
files and instances them — so a top regenerated after an edited leaf kept
every per-report anchor above green while no longer matching its own leaves.
Each assembly generator (`bandgap_top`, `sg13cmos5l-bandgap_top`) therefore
writes `leaf_inputs.json` beside its GDS recording the sha256 of every leaf
GDS it read; the checker fails when a leaf's hash differs, when a listed
leaf is missing, and when a top GDS has no sidecar at all. A genuinely
stale binding is waived through the same
`layout/evidence-freshness-waivers.json` mechanism as any report anchor
(`report` = the sidecar's path, `check` = `leaf <path>`), and self-expires
the same way. Stated limit, not hidden: the sidecar binds the *leaves*
only — stale top-level routing is caught by re-running the deterministic
generator, which CI does not do.

### Merge-time staleness hazard

Everything above is checked on every push and PR — but a PR's checks describe
the merge ref **as of the run**, not as of the merge. The branch ruleset
requires the `hygiene` / `signoff-manifest` checks yet does not require the
branch to be up to date before merging (`strict_required_status_checks_policy:
false`, deliberately — it keeps the repo's no-rebase-needed property, and
Loom's Judge treats `BEHIND` as non-blocking by design). So a GDS-changing PR
that merges *after* an evidence re-mint PR's last green run lands the
re-mint's reports against a GDS they never saw: every check green, evidence
stale. If the two PRs also touch the same report JSONs the merge conflicts and
the collision is visible by luck — a GDS-only change (e.g. a
`layout/common.py` margin) conflicts with nothing and merges clean. #587
measured exactly this during the #586 / #576 collision: #586 re-minted all 28
committed layout reports hashing the pre-#576 GDS, #576 then re-wrote three
GDS files, and the checker run against the true merge result went from 171
artifacts OK to 10 STALE failures.

The backstop is the `push: main` hygiene run: it validates the *merged* tree,
so it goes red once stale evidence lands on `main`. Whoever sees it re-mints
against the new GDS. Until then `main`'s evidence is stale while looking
green-checked — which is why an evidence re-mint must be the last thing to
land in its window, enforced by the re-mint PR's author:

> Immediately before pushing — and again before requesting merge — `git fetch
> origin main` and run `git diff --stat origin/main -- 'layout/**/*.gds'`
> against the PR's merge base. If any GDS moved, rebase and re-mint the
> evidence rather than merging.

### Known-stale evidence: `layout/evidence-freshness-waivers.json`

> **Dated note (issue #947, 2026-12-26).** The file is empty: the two #907
> entries (the core/startup PEX `input gds` anchors) self-expired when both
> pairs were re-minted under the `0.10.9` pin against the current GDS and
> were deleted. The paragraphs below describe the entries as they stood.

Regenerating a report can require `klt`, the PDK, ngspice and OSDI models, none
of which CI has — so a stale report cannot always be fixed on the spot. It can
be **waived**, but only explicitly: an entry in
`layout/evidence-freshness-waivers.json` names the exact report, the exact
check, the exact stale hash, a tracking issue (required — a waiver with no issue
is a schema error), and the reason. A waived check prints a loud `STALE (waived,
#N)` note instead of failing.

Waivers **self-expire**: once the evidence is regenerated, the recorded hash no
longer matches and the checker fails until the entry is deleted — so a waiver
cannot quietly outlive the problem it describes.

`layout/evidence-freshness-waivers.json` holds **three entries** as of #907's
PR (2026-12-08), all `pex_extract_report.json` "input gds" anchors and all
re-tracked at #907: `bandgap_core`, `bandgap_top` and `bandgap_startup`.
#907's PDK-convention fold regenerated all three GDS, and a curated-deck
re-mint is now measured and refused on a ground independent of the item-8
pin -- the curated resistor class has no bend model (klayout-tools#9428), so
the re-extracted `R1`/`R2`/`RPU` cards carry `L = area/W` and are not the
schematic's devices (`sim/tools/gen_pex_netlist_body.py` rejects `rppd w=2u
l=79.9u`). The three committed netlists therefore stay the audited bytes,
and the entries self-expire when the PEX re-mint tracked in #278/#275 lands
on a klt release carrying klayout-tools#9428. Before #907 the file held
**two entries** as of #573's PR (2026-11-18): the `bandgap_top` and
`bandgap_startup` anchors, both under #573 — the fold fix regenerated
`bandgap_startup.gds` and the re-embedded top GDS, and both `*.pex.spice`
netlists are hash-pinned `dut[]` entries of the actively cited item-8
characterization report, so the committed netlists stayed the audited DUT
bytes and their anchors were waived instead (see "PEX re-mint deferral"
below — that deferral rests on the item-8 pin, not on extraction-invariance:
the fold genuinely moves `RPU`'s own parasitic values, and both entries say
so explicitly). The top entry composes with #572's re-opening of the same anchor
(that PR's landing strips move core geometry inside the assembly; its
#571-tracked entry was superseded by this one when #573 merged main).
Every other `layout/` report is fresh against the GDS and reference
committed beside it — #561 step 2 had emptied the file with its atomic
re-mint, and #572 had re-opened only the top half, keeping startup's fresh
(the fold is what moves startup past its anchor). (The file held two
`pex_extract_report.json` entries under #56 at one
point, when the PEX leg had last been extracted at `f940680`/PR #39 against
a GDS since regenerated at `bf9051c`/PR #45 — that is closed. It then held
the two #563 reference-hash waivers for `bandgap_startup`/`bandgap_top`'s
LVS reports, tracking #561; #557 re-minted both reports against the current
reference and the waivers self-expired and were deleted. #561 step 1
re-opened the same two entries when its re-derived reference cards made
both reports reference-stale by construction; #561 step 2's atomic 0.8.0
re-mint re-minted both reports, the entries self-expired again and were
deleted. The *deck-gap*
waivers #557 introduced live in a different file,
`layout/bandgap_top/drc_waivers.json`, which waives DRC *markers*, not
stale reports — see "Via1 landings under the containment deck" below.)

**The five `sim/` waivers are a different file and a different question.**
`sim/evidence-freshness-waivers.json` still waives the five `*-pex`
experiments' newest records, now tracked at **#275**. Issue #272 delivered
the precondition those entries describe (a trim-bearing, DRC-clean,
LVS-matched layout with a fresh extraction at both levels) but not the grid
re-runs themselves: this repo's `run_pvt_sweep.sh` corner loops are not
runnable on the dispatch hosts, and a mask-option PEX DUT has no `trim_code`
for the checker's D2 rule to compare against. #275 owns both questions, and
each entry self-expires when its own experiment re-runs. For
`core-open-loop-bias-pex` the re-run has landed — the 45-point record
`20261003-235104-1a04906d` is the grid evidence, and the one-point probe
that stood in until then is retired ("One-point probe (retired)" under
"Trim ladder layout (issue #272)" above); the broader five-experiment
effort is tracked in #278.

### Re-mint quality: the regression guard (`layout/report-regression-waivers.json`)

> **Dated note (issue #947, 2026-12-26).** The file is empty: the two #907
> entries (the `bandgap_core`/`bandgap_startup` LVS regressions) self-expired
> when both reports were re-minted under the `0.10.9` pin — `bandgap_startup`
> to `match`/0 and `bandgap_core` to 10 errors, neither a regression against
> the merge base — and were deleted. The paragraphs below describe the
> mechanism; the #907 entries they quote are history.

Freshness says a report was minted against *these* bytes; it says nothing
about whether the mint is any *good* (issue #594: PR #591 moved
`bandgap_core`'s LVS from 4 to 1022 error-severity findings and every checker
stayed green, because the old report it replaced was never consulted).
`.github/scripts/check_report_regression.py` closes that gap: every committed
change to a `bandgap_*` cell's `lvs_report.json` / `drc_report.json` is
compared against the same file at the merge base, and any worsened headline
count fails the build — LVS `error_count` up, `counts.nets.matched` /
`counts.devices.matched` down, any `category_error_counts` class up;
DRC `violation_count` up or any `rule_counts` rule up (per-class, so a
0 → 504 `net.unmatched` cascade is caught even when a total would mask it).
A deliberate regression stays expressible: an entry in
`layout/report-regression-waivers.json` names the exact report and, in
`expected`, the exact new value of **every** regressed predicate, plus the
mandatory tracking issue and reason — and it **self-expires**: on the next
re-mint the named values no longer match, and on the first re-mint where the
report stops regressing the entry is obsolete; either way the checker fails
until the entry is deleted. An entry whose report a diff does not touch is not
consulted there — a note, not a failure (issue #911) — so a waiver recorded
against an upstream fix can stand across unrelated PRs until its report is
next re-minted. The `sg13cmos5l-*` cells, `pex_extract_report.json`
and `erc_report.json` are not guarded yet — widen `REPORT_RE` when wanted.

**The file's first use is #907's (2026-12-08).** Three entries, one per
SG13G2 cell's `lvs_report.json`, each waiving exactly the counts the
PDK-convention fold moved: `bandgap_startup` `error_count` 0 → 4,
`devices.matched` 3 → 2, `nets.matched` 5 → 2, `device.property` 0 → 4;
`bandgap_core` 4 → 12, 263 → 261, 253 → 249, `device.property` 0 → 2,
`device.unmatched` 3 → 5, `net.unmatched` 0 → 4; `bandgap_top` 4 → 10,
275 → 272, 257 → 252, `device.property` 0 → 6. Every moved finding is the
curated deck's missing bend model reading `L = area/W` off a correctly
drawn serpentine (klayout-tools#9428, `loom:building` there); nothing else
on the three reports changed, and no DRC report regressed. The entries are
the guard working as designed — the regression is real, disclosed, and
attributed rather than silent — and they self-expire on the first re-mint
under a klt release that carries the fix.

## Post-layout parasitic extraction (issue #14)

Per this issue's own dependency text, LVS's `mismatch` status above is the
allowed "explicitly-caveated" extraction input, not a blocker — but every
caveat above also applies here, plus two more this pass found.

**Extraction succeeded, cleanly, for both cells**:

```bash
cd layout/bandgap_core
klt extract --deck sg13g2 --parasitics bandgap_core.gds \
  -o bandgap_core.pex.spice --format json > pex_extract_report.json
# same for layout/bandgap_startup/
```

`status: "extracted"` for both, no errors. `bandgap_core.pex.spice` /
`bandgap_startup.pex.spice` and their `pex_extract_report.json` companions
are committed as read-only extraction artifacts — see
`sim/core-open-loop-bias-pex/README.md` and
`sim/startup-trip-point-pex/README.md` for the full account of what this
extraction does and does not model, and the resulting PVT-sweep evidence
under `sim/`. Two findings from this pass, beyond what's already documented
above:

1. **Resolved (issue #37, 2026-08-21): the `sg13g2` deck's own
   `PARASITICS.metals`/`metal_overlaps` coefficient tables were empty for
   Metal1 and Metal2** at the time this section was first written —
   `pex_extract_report.json`'s own `warnings` said so directly, and
   `parasitics.r_count`/`parasitics.c_count` both read `0` in the reports
   PR #33 committed. This was a deck-content gap, not specific to this
   design, so it was **filed generically against `klayout-tools`**
   ([klayout-tools#1277](https://github.com/2AMLogic/klayout-tools/issues/1277)),
   per `CLAUDE.md`'s friction protocol — which closed via
   [klayout-tools#1280](https://github.com/2AMLogic/klayout-tools/pull/1280)
   (Metal1/Metal2), later broadened by
   [klayout-tools#1282](https://github.com/2AMLogic/klayout-tools/pull/1282)
   to the full Metal1-TopMetal2 stack. Re-extracting `bandgap_core.gds`/
   `bandgap_startup.gds` against the current deck (issue #37) now reports
   `r_count: 9, c_count: 7`/`r_count: 5, c_count: 3` respectively, both
   `metals_without_coefficient` lists empty, and no other metal level newly
   reports zero RC. **Bipolar (`npn13G2`) device recognition is a separate,
   permanently-declined gap** (`klayout-tools#1242`) — see "Permanent
   blockers" above. **Resistor (`rppd`/`rhigh`) device recognition is
   resolved as of issue #20**: `draw_poly_res` now draws the marker layers
   (and the `GatPoly` body layer) that recognition needs — see "Resistor
   recognition" above. Do not conflate the two: wire-parasitics modelling
   and bipolar/resistor device recognition are independent deck
   capabilities that happened to both be tracked from this same section.
   **Not yet re-extracted for PEX**: this issue's `draw_poly_res` change
   modifies the exact GDS this section's own committed
   `bandgap_core.pex.spice`/`bandgap_startup.pex.spice` and
   `pex_extract_report.json` were extracted from — those artifacts (and the
   downstream `sim/core-open-loop-bias-pex`/`sim/startup-trip-point-pex`
   PVT-sweep evidence built on them) are now stale relative to the
   regenerated GDS and current `klt` version, and out of this issue's own
   scope (DRC/LVS device recognition only) to regenerate and re-validate —
   left as a follow-up rather than silently re-extracted without re-running
   the PVT sweeps that depend on them. **That follow-up is now filed as #56**,
   and the staleness is no longer prose-only: it is detected mechanically by
   `.github/scripts/check_evidence_formats.py` and waived by name in
   `layout/evidence-freshness-waivers.json` — see "Evidence freshness,
   enforced in CI" above. (The #56-era entries self-expired when those
   re-extractions landed; the file's current entries are #573's two
   `bandgap_startup`/`bandgap_top` PEX input-gds anchors, deferring the
   fold's re-extraction to the item-8 re-audit — same mechanism, newer
   cause.)
2. **Resolved (issue #32): `layout/bandgap_startup/generate.py` drew
   `XMSENSE` at `w=2u`, stale relative to `design/netlist/bandgap_startup.spice`'s
   `w=10u`.** [Decision record
   0003](../spec/decision-records/0003-startup-sense-nmos-resize.md)
   (issue #24/PR #29) widened `XMSENSE` in the schematic/netlist only,
   *after* this layout was drawn (issue #11/PR #19) — the layout was not
   regenerated to match until issue #32. `sim/startup-trip-point-pex/README.md`'s
   "Cross-bench observation" showed this was not a paper cut: re-simulating
   the then-as-drawn (`w=2u`) extracted geometry reproduced decision record
   0003's exact same 4-point, 125 °C startup-release margin bug the
   schematic-level fix already resolved. Issue #32 regenerated
   `bandgap_startup.gds` with `XMSENSE` at `w=10u` (`layout/bandgap_startup/generate.py`'s
   `draw_hv_mos(..., "MSENSE", ...)` call, `_route()`'s wiring re-verified
   at the wider footprint — see that file's own docstring/inline comments),
   re-ran `klt drc`/`klt lvs`/`klt extract --parasitics` against the
   regenerated GDS (DRC stayed clean; LVS's `mismatch` reason is unchanged —
   same 16 findings/14 error-severity, same categories, still blocked purely
   on cause 2/`klayout-tools`#1273 above, not a new failure mode), and
   re-ran `sim/startup-trip-point-pex/run_pvt_sweep.sh`: the cross-bench
   comparison against `sim/core-open-loop-bias-pex` now clears at all 45
   PVT points, including the 4 that previously failed
   (`wcs_125c_{2.97,3.30,3.63}v`, `sf_125c_3.63v`) — see
   `sim/startup-trip-point-pex/README.md`'s updated "Cross-bench
   observation" section for the before/after numbers.

---

## Via1 landings under the containment deck (issues #556 and #557)

The curated `sg13g2` deck's `require_containment` rules (klayout-tools#6174)
added `metal2.enclosing.via1.1` ("every Via1 must lie fully inside Metal2")
and, with it, made the deck's `via1.width.1` matter as a **fixed** 0.19 µm
cut size rather than a floor. Every Via1 in this block's SG13G2 cells sits
at an *end* of a Metal2 riser/jog/strap bar, and `route_h`/`route_v` draw
bars that stop exactly at the given end coordinate — so each via-bearing
end left half the cut outside Metal2, and every cut at the old 0.25 µm
default violated `via1.width.1`. #556 fixed `bandgap_amp` (12 + 12
markers); #557 fixed the remaining three cells the same way, per cell:

| cell | `metal2.enclosing.via1.1` before → after | `via1.width.1` before → after | where the fix lives |
| --- | --- | --- | --- |
| `bandgap_amp` | 12 → 0 | 12 → 0 | #556 (its own `generate.py` `VIA_CAP`) |
| `bandgap_core` | 9 → 0 | 17 → 0 | #557: `VIA = 0.19`, `VIA_CAP = VIA/2 + 0.05`; end caps in `_draw_trim_straps` (each strap bar overshoots both via-bearing ends), `_riser`, `_tie_and_riser`, `_tie_and_riser_over_top`, and the `tn0` pad-side bar |
| `bandgap_startup` | 0 → 0 | 0 → 0 | none needed — its generator draws no `via1_tap` at all (under the `0.9.3.dev663` deck its only markers were the 4 `cont.ongrid.1` of #573; under the 0.8.0 pin's deck, #561 step 2, that class does not fire and its DRC is `clean`/0) |
| `bandgap_top` (own shapes) | 30 → 0 | 31 → 0 | #557: `_riser_up` overshoots the riser's pad-end start and bus-side end by `VIA_CAP`, caps a jogged leg's landing via with its own `METAL2_W`-square Metal2 island (the jog must stay Metal1 — see `bandgap_top/generate.py`'s "leaf-internal Metal2 crossings" comment — so the cap is a same-net landing, not a reroute), and lands `vref` at the pad's own centre so its via *merges* with `bandgap_core`'s own vref drain via (at 0.19 µm the old 0.25-touching pair became a 0.06 µm `via1.space.1` violation) |

The assembled `bandgap_top.gds` verdict is `clean` cell-scoped via
`drc_waivers.json` — the pre-existing, non-Via1 classes the containment
decks surface in the leaves, none of them in top's own geometry and none
touched by the Via1 fix. The waiver set shrank 33 → 22 in the #579 rebase
(per the file's own rule "when a class is fixed, its waiver entries are
deleted in the same PR"): the third class #574's waiver had carried,
`nwell.enclosing.nactiv.1` ×11 → #571, is closed at the source by #571's
tap-margin fix, and the merged GDS mints the class at 0 under both decks.
#572's Metal1 base-contact landing then closed `metal1.enclosing.cont.1`
×18 the same way — the class mints 0 inside `bandgap_core` (18 → 0 under
the containment deck that sees it), its waiver entries deleted in #572's
PR — and #573's grid-constrained fold closes `cont.ongrid.1` ×4 the same
way (4 → 0 under a dev deck carrying the rule; all four markers were
instance-attributed to `bandgap_startup`'s leaf, none in top's own
geometry), its entry deleted in #573's PR — so the waived set shrinks
22 → **0** and the file is now empty of entries, keeping only its comment
as the convention record. With an empty list `klt drc` takes no
`--waivers` flag at all (it rejects an empty waivers file), and any future
class the containment decks surface gets a new entry with its tracking
issue under that same convention. Under the 0.8.0 pin's deck none of the
closed classes fire — the verdict reads `clean`, 0 with no waivers —
(the retired `klt 0.9.3.dev980`
mint read clean 0 with all 22 waived; the `dev1023` re-mint read clean 0
with 4 waived). The leaf cells' own reports carry their markers unwaived,
like `bandgap_amp`'s #559 report already did. The block
manifest's DRC-clean citation (`manifests/sg13g2-bandgap.json` items 2/3)
pins the waivered-clean assembled envelope, and the verdict of record
survives the change at 5/11.

`layout/common.py`'s `via1_tap` docstring also stopped claiming the deck
had no Metal2-encloses-Via1 rule and that `via1.width.1` was a floor —
both #559 Judge-review corrections landed here, with the 0.25 default kept
(so the SG13CMOS5L builds that share the module are not silently
re-sized).

## Cell: `bandgap_core`

Geometry read directly from the committed GDS by the read-only `klt`
queries, not asserted:

```bash
klt cells layout/bandgap_core/bandgap_core.gds --format json
klt stats layout/bandgap_core/bandgap_core.gds --format json
klt layers layout/bandgap_core/bandgap_core.gds --format json
```

`bandgap_core.gds`: 1 top cell (`bandgap_core`), bbox
`(-5.4, -3.1)`–`(185.4, 71.675)` µm as of issue #272's trim ladder (it was
`(-5.4, -3.1)`–`(137.478, 70.623)` after issue #173's fold, and
`(511.5, 61.4)` before it, when `R1` was a straight 511 µm bar that
dominated the bounding box on its own — see "Trim ladder layout (issue
#272)" and "Folded (serpentine) resistors" above,
`measurements/2026-09-resistor-fold/`, and `TRIM_X0`'s own comment in
`bandgap_core/generate.py` for why the ladder grew the cell rightward). The
`EmWind.drawing` (33/0) layer carries exactly 10 shapes — `Q1` (`Nx=1`) + `Q2`
(`Nx=8`) + `Q3` (`Nx=1`) = 10, matching the schematic's `Nx` values exactly,
confirming the per-stripe geometry described in "1. `npn13G2`'s `Nx`
parameter: a real, independently-drawn multi-stripe layout" above.

(Re-read from the committed GDS 2026-09-04 by
[`measurements/2026-09-layout-area/`](../measurements/2026-09-layout-area/README.md).
The three counts above previously cited the pre-retune geometry — `105`
shapes / `13` layer combinations / a `694.7` µm right edge — which the
`R1`: 694.5 µm -> 511 µm retune of #134/#139 superseded without this
paragraph being refreshed. The `EmWind.drawing` claim was re-verified at the
same time and was, and is, correct.)

## Cell: `bandgap_amp` (issue #169, body-tie LVS fix #184)

One-to-one with `design/netlist/bandgap_amp.spice` (schematic from #58): a
9-device, pure-CMOS 2-stage OTA -- `MTAIL`/`MP3`/`MP4` `sg13_hv_pmos`
`w=10u l=1u`, `MP1`/`MP2` `sg13_hv_pmos` `w=20u l=1u`, `MN1`-`MN4`
`sg13_hv_nmos` `w=40u l=4u` (issue #303's mirror resize, re-laid out by
#436; was `w=10u l=1u`). No bipolar or resistor devices at all -- unlike
`bandgap_core`/`bandgap_startup`, this cell needed no new drawing
primitives, only `layout/common.py`'s existing `draw_hv_mos` plus its
`route_h`/`route_v`/`via1_tap`/`draw_gate_tab` routing helpers. Issue #184
added one small, additive capability to `draw_hv_mos` itself (an
"external-body" tap mode -- see its own docstring) plus a new `vdd`
tap-ring route in this cell's own `generate.py`; no other drawing function
changed. Top cell `bandgap_amp`, bbox `(-20.8, -3.09)`-`(220.1, 32.613)`
µm, 168 polygons across 13 layer/datatype combinations.

**Floorplan**: PMOS row (`y=30`) left to right MP1/MP2/MTAIL/MP3/MP4 --
ordered so the `vdd`-carrying source pads (MTAIL/MP3/MP4) and the
`tail`-carrying source pads (MP1/MP2) each form one contiguous group,
routable as a single Metal1 bar with no vias. NMOS row (`y=0`): MN1 under
MP1 (`d1`), MN2 shifted right of MP2's `d2` column so the 40 µm-wide legs
clear each other (its source pad still catches the `d2` trunk; centres at
`x = 0, 42, 140, 200` -- see `generate.py`'s `MN*_X`), MN3 under MP4 (`out`),
MN4 further right.
`vdd`/`tail`/`vss` are each a single Metal1 bar across their own contiguous
pad group; `d1`/`d2`/`out` are straight Metal1 trunks between the two rows;
`MN3.gate`/`MN4.gate`/`MTAIL.gate`/the `pn` net's metal leg each cross to
their own target trunk via a Metal2 riser/jog/riser at a distinct,
strictly-ordered jog height (see `generate.py`'s own module docstring for
the non-crossing argument). `in_p`/`in_n` (single-terminal within this
cell) each get a `draw_gate_tab` bringing them out to a real Metal1 pad, so
`bandgap_top` can route them from outside this cell.

**Body ties (issue #184, resolved)**: `MP1`/`MP2`'s real schematic body tie
is `vdd`, distinct from their own channel nets (`tail`/`d1` and `tail`/`d2`)
-- `draw_hv_mos`'s existing `body_net` default (ties a PMOS's tap to its own
`source_net`) would have shorted `tail` to `vdd` if passed explicitly, which
is why issue #169's original layout left `body_net` unset instead (a
documented simplification, since removed). `draw_hv_mos` now supports an
"external-body" tap mode (issue #184): when `body_net` differs from both of
an instance's own channel nets, the tap island is still drawn and labeled
with the real body net, but the internal `Metal1` bridge that would
otherwise short it into the wrong channel pad is skipped. `MP1`/`MP2` now
pass `body_net="vdd"` explicitly, and this cell's own `generate.py` routes
each now-isolated tap into the real `vdd` node with a dedicated Metal1/
Metal2 hop (via1 up, a narrow Metal2 jog through the one Y-window clear of
both this cell's own `tail` riser and `bandgap_top`'s own composed-level
`sns1` riser, via1 back down into the `vdd` source-pad bar) -- see
`generate.py`'s own `_route()` "vdd tap ring" comment for the full
column/window derivation.

**DRC**: `klt drc --deck sg13g2` reports `status: "clean"`, **0 violations**
(`layout/bandgap_amp/drc_report.json`, re-minted under the #561 step-2
`klt 0.8.0` pin on the post-#576 merged GDS). Up
to that fix the report carried 5 violations, all
`nwell.enclosing.nactiv.1` at each PMOS well-tie tap: the deck's
`require_containment` rules (klayout-tools#6174) require NWell to enclose the
tap's nSD-marked Activ by **0.24 um**, but `layout/common.py` extended the
well only `TAP_NWELL_MARGIN_UM = 0.1` past the tap's outer edge. Issue #571
raises that margin to 0.3 um, clearing the floor with slack; every marker was
a 0.1 um-tall band between the tap's outer Activ edge and the well edge,
which the fix removes — and the pin's deck fires the same class at the same
count on the pre-fix GDS (measured in #561 step 2's first mint), so the
re-mint on the fixed GDS is `clean`, 0 under either deck (the retired
`klt 0.9.3.dev980` post-fix mint also read 0). #574 did not touch this
cell — its GDS is the #571
mint unchanged, still byte-fresh against its committed reports — and the
#579 rebase minted nothing new here. This report's #556 refresh was the
first under the deck's `require_containment` rules (klayout-tools#6174):
it surfaced 12 `metal2.enclosing.via1.1` (each Via1 centred on a Metal2
end edge, half the cut outside) and 12 `via1.width.1` (0.25 um cuts on
the deck's fixed 0.19), both closed in #556 by drawing 0.19 um vias and
extending every via-bearing Metal2 route end by `VIA/2 + 0.05` um
(`generate.py`'s `VIA_CAP`).

**LVS**: issue #169 itself scoped LVS *fixing* out (mirroring #11's own
floorplan-first sequencing before #12's LVS pass) -- but this repo's own
CI evidence-format gate (`.github/scripts/check_evidence_formats.py`,
landed after #11/#12 in #57) requires every committed `*.gds` cell to ship
*some* `lvs_report.json`, `status` restricted to `"match"`/`"mismatch"`
(no "not run" escape hatch). So `klt lvs` was run here, and its result
committed as-is. Issue #184's body-tie fix above closes what was the only
actionable finding: `layout/bandgap_amp/lvs_report.json` now reads
`status: "match"`, 0 findings (9/9 nets and 9/9 devices matched) -- up from
the 2 `error`-severity `device.unmatched` findings on `MP1`/`MP2` issue
#169's original body-tie simplification left. Engine: `klayout`
(`klayout.db.NetlistComparer`), reference converted by
`layout/lvs_reference.py` (this netlist has no bipolar/resistor devices, so
no new conversion logic was needed there).

**Determinism**: `python3 layout/bandgap_amp/generate.py` re-run leaves
`git diff --stat` empty (byte-for-byte identical GDS).

## Cell: `bandgap_top` (issue #169, LVS count updated by #184's cascade)

Hierarchical assembly of the three SG13G2 leaf cells (`bandgap_core`,
`bandgap_amp`, `bandgap_startup`) into `design/bandgap_top.sch`'s
closed-loop block -- the same "instance the already-committed leaf GDS
files, route only the inter-cell connections" pattern
`layout/sg13cmos5l-bandgap_top/generate.py` already established for the
SG13CMOS5L variant (issue #81). No leaf cell's own committed GDS is
modified; `bandgap_top/generate.py` only reads them (`klayout.db.Layout.read`)
and adds new top-level geometry. Top cell `bandgap_top`, bbox
`(-20.8, -3.09)`-`(256.94, 125.145)` µm (277.74 × 128.24) -- issue #272 set
the 252.972 right edge and issue #573's grid-constrained RPU fold carried
it to 256.94, and #436's resized amp NMOS row carries the left/bottom edges
to the leaf's own -- across the same layer/datatype combinations the leaf cells
use (no new layers).

**Issue #272 re-assembled it**, with one constant changed: `STARTUP_DX`,
160.0 -> 208.0. `bandgap_core`'s right edge moved 137.478 -> 185.4 when
#229's 255-unit trim ladder was laid out beside its device field, so
`bandgap_startup` moved right by the same amount to keep #177's
bounding-box gap. The assembly was 223.60 × 126.59 before; it is now
271.47 × 126.59 (+21%, all of it `bandgap_core`'s own new ladder area plus
the restored gap). Nothing else in `_route` changed -- every startup riser
there is written as `STARTUP_DX + local` and every bus spans its own riser
set, which is exactly the parameterisation issue #173 introduced for this
case. DRC stayed `clean`/0; LVS's `error_count` stayed 4 while matched
devices went 20/20 -> **275/275** and matched nets 9/13 -> 257/261. (Those
LVS counts are as of the 0.6.0-minted report of the time; every later mint
grades the same assembly — the 2026-11-17 pin mint's 17/275 devices and
5/261 nets were the klayout-tools#6313 pairing regression against the
then-unrepaired reference, not a change to this assembly, and #561's
re-derived reference plus the step-2 re-mint restore the full-match grades
recorded in the verdict table above.) See
"Trim ladder layout (issue #272)" above.

**Connectivity**, one-to-one against `design/netlist/bandgap_top.spice`'s
own `Xx1`/`Xx2`/`Xx3` subckt-instance lines and each sub-cell's own port
order (verified against the netlist text directly, not assumed -- a
swapped `sns1`/`sns2`/`fb` connection would be a silent functional bug DRC
alone cannot catch):

```
Xx1 vdd vss fb sns1 sns2 vref bandgap_core   (vdd vss fb sns1 sns2 vref)
Xx2 sns2 sns1 vss fb vdd     bandgap_amp     (in_p in_n vss out vdd)
Xx3 vdd vss sns1 fb          bandgap_startup (vdd vss sns1 fb)
```

`bandgap_amp`'s own port names differ from the nets they connect to at this
level (`in_p`->`sns2`, `in_n`->`sns1`, `out`->`fb`); `bandgap_core`'s and
`bandgap_startup`'s own port names already match. `vdd`/`vss`/`vref` are
brought out to `bandgap_top`'s own external pins; `fb`/`sns1`/`sns2` are
internal-only.

**Two new boundary pads, in `bandgap_top`'s own top cell only.**
`bandgap_core`'s `fb` and `bandgap_startup`'s `sns1` are each a bare,
single-terminal `GatPoly` gate in their own originating cell (no metal pad
needed for that cell's own, already-verified DRC/LVS scope) -- `generate.py`
draws one extra `draw_gate_tab` each, positioned against that leaf's own
known (placement-adjusted) gate edge, rather than editing either leaf's own
committed GDS. `bandgap_amp`'s own `in_p`/`in_n` needed the same treatment,
but that tab was added directly in `bandgap_amp/generate.py` itself (a new
cell with no prior committed geometry to disturb).

**Floorplan (issue #177): two rows around a shared routing channel.**
`bandgap_amp` (240.9 × 35.7 µm) is row A at the origin; `bandgap_core`
(142.9 × 73.7) and `bandgap_startup` (50.1 × 50.5) sit side by side in row B
at `dy = 53`, 17.4 µm apart; the five Metal1 buses live in the empty channel
at `y = 34…46` between them. Row A rises into the channel, row B drops into
it. Which leaf went where follows each leaf's own pad band: `bandgap_amp`'s
`vdd`/`sns1`/`sns2` pads are on its *top* edge, while `bandgap_core`'s and
`bandgap_startup`'s all sit at local `y ≤ 23` and `y ≤ 5` of much taller
cells, so one channel between them serves all three and every riser is
*shorter* than the pre-#177 single-row floorplan's.

**The routing invariant, re-derived (issue #177).** Through #173 the routing
rested on the three cells occupying disjoint x-ranges, so a vertical route
inside one cell's x-span could only meet that cell's own geometry. Two rows
break that outright — `bandgap_amp` now spans both other leaves in x — so
`bandgap_top/generate.py`'s docstring replaces it with (1) *row
disjointness* (the two rows are y-disjoint across an empty channel; cells
within a row are still x-disjoint), (2) *risers never leave their own row*
(so the only leaf geometry a riser can meet is still its own cell's — the
old argument, re-derived on (row, x) rather than x alone), and (3)
*globally distinct riser columns*, which is new: risers from both rows now
share the channel, so two nets may no longer share a column anywhere in the
assembly. (3) is enforced, not asserted — `_assert_column_pitch()` fails the
generator if two different nets' columns come within 2.0 µm.

**Routing**: every inter-cell bus is Metal1, every riser is Metal2
(transitioning via `via1_tap`), so this module's own buses/risers never
cross each other regardless of height order. That layer-based argument is
orthogonal to the invariant above and unchanged by the re-placement. A
separate, real hazard this
issue's own `klt extract` re-run found and fixed: each leaf cell's own
*internal* routing (unmodified, already committed before this issue) also
uses Metal2 in places (`bandgap_core`'s own `sns2`/`vref` jogs,
`bandgap_amp`'s own `tail`/`pn` jogs), and a new top-level riser can
physically merge with one of those if its column falls inside that leaf's
own internal Metal2 footprint -- `klt drc` cannot catch this class of bug
(the result is one clean merged polygon, not two shapes placed too close
together). See the leaf-internal Metal2 crossings comment above `_riser_up`
in `bandgap_top/generate.py` for why clean DRC still requires `klt extract`,
and the per-net comments in `_route` for each net's current crossing-avoidance
geometry (jogging into a clear corridor, bridging a narrow leaf Metal2 band on
Metal1, or riding an already-same-net Metal1 conductor past it).

Issue #177's re-placement added one more entry to that account, and one
correction. The new entry: `bandgap_core`'s own `sns2` pad (local
`x ∈ [40.5, 57.5]`) is entirely inside that leaf's own Metal2 `vss` slab
(local `x ∈ [-3.05, 125.05]`, `y ∈ [-0.75, 0.75]`), so no column within the
pad can drop to the channel below — that leg rises 13.7 µm to local `y = 35`
(0.9 µm above the top edge of every Metal2 shape the leaf owns), crosses the
cell there, and drops in the left corridor. The correction: `bandgap_core`'s
`vss` leg used to jog sideways on Metal2 at local `y = 0` before rising,
which was harmless while every riser rose *away* from it but, once row B
drops instead, lies across the corridor at exactly the height every other
row-B riser passes through. `klt drc` called that draft `clean, 0
violations`; `klt extract` reported `vdd`/`vss`/`fb`/`sns2` merged into one
net. It now drops straight out of the `vss` bar's underside with no jog —
safe because that bar *is* the lowest Metal2 the leaf owns.

**Verified with `klt extract` (device-free net extraction -- not a
reference-comparison LVS run, still out of this issue's own LVS scope)**:
after the fix above, `klt extract --deck sg13g2 bandgap_top.gds` reports
exactly 13 nets -- one per `bandgap_top`'s own six external/internal-shared
pins (`vdd`, `vss`, `fb`\|`out`, `sns1`\|`in_n`, `sns2`\|`in_p`, `vref`) plus
seven genuinely-internal-to-one-leaf nets (`cb2`, `cb3`, `d1`, `d2`, `det`,
`pn`, `tail`) -- matching the design's real topology, with no unexpected
merges. This is a connectivity sanity check, not LVS (no reference netlist
comparison is performed).

**DRC**: `klt drc --deck sg13g2` reports `status: "clean"`, 0 violations
(`layout/bandgap_top/drc_report.json`, re-minted
under the `klt 0.8.0` pin on the post-#572/#593 merged GDS). `drc_waivers.json`
is now **empty of entries** (the `nwell.enclosing.nactiv.1` entries were
deleted in the #579 rebase, the 18 `metal1.enclosing.cont.1` entries in
#572's PR, which closed that class at the source inside `bandgap_core`,
and the 4 `cont.ongrid.1` entry in #573's PR — the fold fix closes that
class at the source in `bandgap_startup` — see "Via1 landings under the
containment deck" for the full disclosure; with an empty list the DRC line
takes no `--waivers` flag, `klt drc` rejecting an empty waivers file).
Under a dev-build deck carrying every recent rule the merged GDS grades
**0** of every previously-waived class (`cont.ongrid.1` was 4 pre-#573) —
under the retired `klt 0.9.3.dev980` mint the
pre-#572 GDS read clean 0 with all 22 waived, and under the `dev1023`
re-mint the #572 GDS read clean 0 with 4 waived.

**LVS**: run for the same CI-evidence-format-gate reason `bandgap_amp`'s own
"LVS" section above explains -- committed as-is, not chased to `"match"`.
**#907 (2026-12-08) update:** the committed
`layout/bandgap_top/lvs_report.json` now reads `status: "mismatch"`, **14
findings / 10 error-severity** (`device.property` 6, `device.unmatched` 3,
`topology` 1), devices **272/275** matched, nets **252/261** -- the six
`device.property` errors are the deck's bend-blind reading of the folded
`X1_R1`/`X1_R2`/`X3_RPU` resistors (klayout-tools#9428, waived). The
paragraph below is the **pre-#907** state, kept as the dated record:
`layout/bandgap_top/lvs_report.json` (re-minted under the `klt 0.8.0` pin
on the post-#572/#593 merged GDS, counts identical to the #561 step-2
re-mint, against the #561 step-1 `rppd.sym`-derived reference): `status:
"mismatch"`, **8 findings / 4 error-severity** -- exactly the permanent
bipolar-recognition cause (3 reference-side `NPN13G2` `device.unmatched` +
the class topology entry) plus 4 warning-severity disclosures (2
`device.bulk_reconciled`, 2 `device.geometry_not_compared`); devices
**275/275** matched, nets **257/261**, zero resistor findings and zero
`net.unmatched` -- the klayout-tools#6313 pairing cascade that dominated
every pre-#561 mint (1022/1018 at its worst) is fixed at top by the
re-derived reference, and the #184 body-tie fix below had already removed
amp's own cascade contribution. Reference netlist flattened by
`layout/lvs_reference.py`'s `flatten()` (the same subckt-instantiation
flattening `sg13cmos5l-bandgap_top`'s own reference already uses), engine
`klayout`.

**Cause A (issue #171) -- resistor `device_bulk` propagation, resolved.**
`layout/bandgap_top/lvs_request.json` now carries
`"reference.device_bulk": {"rppd": "VSS", "rhigh": "VSS"}`. The naive fix
issue #171 itself recorded as tried-and-failed (copying `bandgap_core`'s own
leaf-level `{"rppd": "vsubs"}` verbatim into the composed request) really
does fail exactly as documented: it clears the `rhigh` finding but not
`rppd`, and creates a new `net.merged`/`net.split` pair, because a
`device_bulk`-created net is scoped **per reconciled circuit**, and this
composed reference has exactly one (flat, no subckt boundaries) -- so a
single created `vsubs` net gets shared by *both* `rppd` instances (`X1_R1`
and `X1_R2`) at once, and the layout side has no `vsubs`-named net at all to
pair it against (confirmed by direct experiment, not just re-asserted).
**The actual fix is `"VSS"`, not `"vsubs"`, for both classes** -- verified
directly against `klt extract`'s own output for `bandgap_top.gds`
(`layout/bandgap_top/bandgap_top.lvs_reference.spice`'s device lines aside,
a raw `klt extract --deck sg13g2 bandgap_top.gds` run shows every resistor's
own third terminal already resolving to the real, existing `VSS` net --
`R$18 IN_P|SNS2 CB2 VSS ...`, not an isolated/anonymous one). This is a real
difference from each leaf's own *standalone* extraction (where `bandgap_core`
alone has no nearby substrate tap reaching an actual `VSS`-labelled pin, so
the deck synthesizes a private `vsubs` placeholder for it) -- once composed,
the whole layout's substrate is one physically-continuous node that some
*other* leaf's own tap (e.g. `bandgap_startup`'s, whose own leaf-level
request already points `rhigh` at a real `VSS`) ties to the real rail, so
`klt extract` resolves every resistor's own bulk terminal to that same real
`VSS` net at this composed level. Pointing `device_bulk` at the net the
layout side *actually* reports (rather than a name copied from a different
cell's own, differently-connected standalone extraction) is what makes this
reconciliation land without any `vsubs` collision -- both entries reconcile
against an *existing* reference net (`reference_net_created: false` in the
report's own `device.bulk_reconciled` disclosures), never a freshly-created
one, so there is nothing left to collide. All three previously-`device.
unmatched` resistors (`X1_R1`, `X1_R2`, `X3_RPU`) now pair cleanly; the two
`severity: "warning"` `device.bulk_reconciled` entries disclose that the
match rests on this caller-supplied reconciliation, per `klt lvs`'s own
convention (see `docs/cli/lvs.md` in `klayout-tools`).

**Cause B (issue #171) -- reference-flatten hierarchy-prefix net-identity
conflicts, resolved.** `layout/lvs_reference.py`'s `flatten()` now
canonicalises node names through two reconciliation passes instead of
unconditionally prefixing every child-internal net with `<instance>.`:

- A child's own purely-internal net (`bandgap_core`'s `cb2`/`cb3`,
  `bandgap_amp`'s `tail`/`d1`/`d2`/`pn`, `bandgap_startup`'s `det`) is now
  emitted **bare** -- matching `bandgap_top.gds`'s own genuinely flat
  physical net names (`CB2`, not `X1.CB2`) -- unless two or more instances'
  own internal nets actually share a raw name, in which case the original
  `<instance>.`-prefixed disambiguation still applies (a real safety margin
  this design has never needed, kept for a design that might).
- A top-level connecting net reached through **more than one distinct local
  port name** across the children that use it (`bandgap_top.spice`'s `fb`,
  reached as `bandgap_core`'s and `bandgap_startup`'s own `fb` port *and*
  `bandgap_amp`'s own `out` port) is now aliased to the sorted, comma-joined
  union of those local names -- `"FB,OUT"` -- reproducing `klt extract`'s own
  merged-pin-alias spelling for the *same* physical net (`FB|OUT` in every
  user-facing string) **from the schematic netlist alone**, no GDS/layout
  data involved. Verified against all three real merged nets this
  composition produces: `fb`/`out` -> `FB,OUT`, `sns1`/`in_n` -> `IN_N,SNS1`,
  `sns2`/`in_p` -> `IN_P,SNS2` -- each matching `klt extract`'s own
  `merged_net_labels[]` exactly.

Both reconciliations are driven entirely by `bandgap_top.spice`'s own
hierarchy (subckt port lists + the top-level connection line) -- neither
needed a GDS-derived alias map or a request-side `hints.same_nets` entry (see
below for why that hook does not actually apply here). All 8 of the original
report's `topology`/"name-identity conflict" findings (`CB2`, `CB3`, `D1`,
`D2`, `DET`, `TAIL`, `IN_N|SNS1`, `IN_P|SNS2`) are gone. **Confirmed
pdk-agnostic and shared-code-safe**: `flatten()` serves both PDK ports, and
`sg13cmos5l-bandgap_top`'s own `lvs_report.json` was re-run and re-committed
alongside this fix (see its own "LVS" section below for what changed there
and why).

**`hints.same_nets` was investigated for Cause B and does not work here --
not a design gap, a real `klt` interaction worth knowing about.** Before
settling on the reconciliation above, `request.hints.same_nets` (which
`docs/cli/lvs.md` explicitly recommends pairing with `device_bulk`, and
which a comparer log more generally can resolve *ambiguous* net pairings
through) was tried directly against the un-fixed reference for the two
merged-alias findings (`IN_N|SNS1`/`SNS1`, `IN_P|SNS2`/`SNS2`). It does not
help: `NetlistComparer` had *already* paired those two nets on its own
(structurally, despite the differing names) before the hint is even
declared, and a `hints.same_nets` pairing is only tracked as "confirmed" via
the comparer's own `match_nets`/`match_ambiguous_nets` events -- not via the
`net_mismatch` event that already-paired-but-differently-named nets go
through. The result of declaring the hint anyway was strictly *worse*: the
original `topology` finding stayed, **and** a new `hints.rejected` finding
appeared alongside it (the comparer's own record shows the pairing was never
confirmed through the hint's own tracked path, even though the pairing is,
in fact, correct). This is a real, generic `klt` interaction gap -- filed
upstream per `CLAUDE.md`'s friction protocol, no design-specific detail:
[`klayout-tools#1484`](https://github.com/2AMLogic/klayout-tools/issues/1484).

**What's left, and why it is out of scope here.** `layout/bandgap_top/
lvs_report.json` reported (pre-#907; it now reads **14 findings / 10
error-severity**, see the #907 note at the top of this section's LVS
paragraph) `status: "mismatch"`, **8 findings / 4 error-severity** -- issue
#184 resolved the one non-permanent, non-upstream-gated cause left
(`bandgap_amp`'s own `MP1`/`MP2` body-tie simplification -- previously 2
`device.unmatched`, class `pfet`, `X2_MP1`/`X2_MP2`, now gone entirely; see
`bandgap_amp`'s own "LVS" section above for the leaf-level fix). What
remains is entirely the permanently-declined bipolar-recognition gap:

| # | Findings | Cause | Status |
|---|---|---|---|
| 1 | 3 `device.unmatched`, class `NPN13G2` (reference-side: `X1_Q1`/`X1_Q2`/`X1_Q3`, i.e. `bandgap_core`'s `Q1`–`Q3`) | `bandgap_core`'s permanently-declined `npn13G2` recognition gap (see "Permanent blockers" above) | already known, permanent |
| 2 | 1 `topology`, "device class could not be mapped to a counterpart: 'NPN13G2'" | The current mint names the class outright, confirming what the 0.6.0-era mint left **inferred**: `bandgap_core`'s own leaf report shows the identical finding alongside its `NPN13G2` gap, so this is cause 1 at class level | confirmed |
| -- | 2 `device.bulk_reconciled` (`severity: "warning"`, never affects `status`) | Cause A's own disclosure that the `rppd`/`rhigh` match rests on this request's `device_bulk` reconciliation (see above) | disclosure, not a defect |
| -- | 2 `device.geometry_not_compared` (`severity: "warning"`, never affects `status`) | klt's own resistor-geometry disclosure (klayout-tools#2461, closed): the `rppd`/`rhigh` classes' `A`/`P` parameters are declared *secondary*, so `kdb.NetlistComparer` compares primary parameters only and the geometry dimensions take no part in the compare (see "LVS: three real pieces of friction" above) | disclosure, not a defect |

Consistent with the rest of this file, none of the above is a reason to treat
the `mismatch` as benign: `bandgap_top` is **not** LVS-clean. Pre-#907, its
remaining `mismatch` verdict rested entirely on the one permanently-declined,
already-documented leaf-level cause (`bandgap_core`'s `npn13G2` recognition
gap, plus its class-level topology entry); since #907 (2026-12-08) 6 of its
10 errors are the bend-blind `device.property` errors on
`X1_R1`/`X1_R2`/`X3_RPU`. The pre-#907 state was as close to
`bandgap_startup`'s own already-clean bar as this deck allows. (That "rests entirely" held as
of the 0.6.0-era mint this section narrates; every mint since the
2026-11-17 DR-0016 re-mint under the evidence-standard pin `klt 0.8.0`
added the upstream resistor-class pairing regression on top of it — until
#561 step 1's `rppd.sym`-derived reference removed that cause at its root:
the #579 rebase's re-run reads **8 findings / 4 error-severity** (3
reference-side `NPN13G2` `device.unmatched` + the class topology entry,
devices 275/275 matched, nets 257/261), and the one `device.property`
error the 2026-11-17 pin mint briefly
carried (`rhigh` `X3_RPU` `r` +4.2%) was traced to
klayout-tools#2652 and closed by #563's reference fix; see the verdict
table above and DR-0016. What this section called "as close to
`bandgap_startup`'s own already-clean bar as this deck allows" was the
actual state pre-#907: the bipolar-recognition cause alone separated this
cell from `match`. It no longer is, and `bandgap_startup` is itself
`mismatch` since #907.)

**Determinism**: `python3 layout/bandgap_top/generate.py` re-run leaves
`git diff --stat` empty, as long as the three leaf GDS files it reads are
themselves unchanged.

**Explicitly out of scope for issue #169** (mirrors `bandgap_core`'s/
`bandgap_startup`'s own #11 -> #12/#14 sequencing): *fixing* either cell's
`mismatch` LVS verdict toward `"match"`, and post-layout PEX simulation of
the closed loop -- both left as separate follow-ups once this floorplan-level
layout lands (see tracking issue #4, item 7). Running `klt lvs` itself, once,
to produce the committed reports above was **not** optional (see "LVS"
sections above) -- only the multi-issue effort of resolving what it finds
is deferred, the same way #12's own findings took #20/#45/#149/#154/#161/#163
to work through for `bandgap_core`/`bandgap_startup`. The two causes issue
#169's own LVS run newly surfaced (the un-propagated resistor `device_bulk`
and the reference-flatten hierarchy-prefix net-identity conflicts) were
resolved by issue #171 (above); of the two originally-deferred leaf-level
causes, `bandgap_amp`'s own `MP1`/`MP2` body-tie simplification was resolved
by issue #184 (see `bandgap_amp`'s own "LVS" section above and the table
above) -- only `bandgap_core`'s permanently-declined `npn13G2` recognition
gap remains deferred, and it stays deferred permanently (upstream-gated, not
a scope choice).

---

## Post-layout parasitic extraction: `bandgap_amp` and `bandgap_top` (tracker #4 item 7)

`bandgap_core` and `bandgap_startup` have carried committed PEX artifacts
since issue #14 (see "Post-layout parasitic extraction (issue #14)" above).
`bandgap_amp` and `bandgap_top` landed later (#169, #181, #184) and had
**none** — so the only post-layout simulation evidence this block owned
(`sim/core-open-loop-bias-pex/`, `sim/startup-trip-point-pex/`) covered two
leaf sub-blocks and could not, even in principle, cover the closed loop:
the composed top-level had no extracted netlist to simulate. This section
closes that artifact gap. It does **not** itself add a simulation — see
"What this does and does not establish" below.

**Extraction succeeded, cleanly, for both cells** (same command shape the
`#14` section above documents):

```bash
cd layout/bandgap_amp
klt extract --deck sg13g2 --parasitics bandgap_amp.gds \
  -o bandgap_amp.pex.spice --format json > pex_extract_report.json
cd ../bandgap_top
klt extract --deck sg13g2 --parasitics bandgap_top.gds \
  -o bandgap_top.pex.spice --format json > pex_extract_report.json
```

`klt 0.3.0` / `klayout 0.30.12`, deck `content_hash
sha256:894326a4…` — the same tool and deck fingerprint every currently
committed DRC/LVS report on these two cells carries. Both runs are
**deterministic**: re-running each command writes a byte-identical
`.pex.spice` and a byte-identical report (modulo the `-o` path recorded in
`netlist_path`), verified by diffing a second run against the committed
artifacts.

| | `bandgap_amp` | `bandgap_top` |
|---|---|---|
| `status` | `extracted` | `extracted` |
| devices | 9 (`nfet` 4, `pfet` 5) | 20 (`nfet` 6, `pfet` 11, `rppd` 2, `rhigh` 1) |
| nets / pins | 9 / 9 | 13 / 13 |
| wire R / C / coupling-C cards | 36 / 9 / 4 | 77 / 13 / 22 |
| total wire R | 342.40 Ω | 869.74 Ω |
| total wire C | 104.67 fF | 261.13 fF |
| total coupling C | 0.0697 fF | 0.4406 fF |
| `metals_without_coefficient` | empty | empty |
| `single_terminal_nets` / `unbiased_pmos_body_nets` / `dead_metal` | all empty | all empty |

**Device count cross-checks against the committed LVS reports**, rather than
being taken on the extractor's word: `bandgap_amp`'s `lvs_report.json` reads
`devices.layout: 9, devices.matched: 9` (`status: "match"`), and
`bandgap_top`'s reads `devices.layout: 20, devices.matched: 20` against
`devices.reference: 23`. The extraction's own device counts are identical to
the layout-side counts LVS independently derived. The 3-device shortfall on
`bandgap_top` is `Q1`/`Q2`/`Q3` (`npn13G2`), the permanently-declined
bipolar-recognition gap documented under "Permanent blockers" above
([klayout-tools#1242](https://github.com/2AMLogic/klayout-tools/issues/1242))
— the same cause, unchanged, that keeps `bandgap_core`/`bandgap_top` off a
clean LVS `match`. Any post-layout testbench built on
`bandgap_top.pex.spice` must therefore splice the three HBTs in from
`design/netlist/bandgap_core.spice`, exactly as
`sim/core-open-loop-bias-pex/` already does at the leaf level.

**The three `merged_net_labels` entries on `bandgap_top` are intended
connections, not shorts.** The report flags `FB|OUT`, `IN_N|SNS1` and
`IN_P|SNS2` — each one net carrying two labels. Read against
`design/netlist/bandgap_top.spice`'s own instance lines
(`Xx1 vdd vss fb sns1 sns2 vref bandgap_core`,
`Xx2 sns2 sns1 vss fb vdd bandgap_amp`, i.e. `in_p<-sns2`, `in_n<-sns1`,
`out<-fb`), all three are exactly the top-level ties the schematic
specifies: the amp's output *is* the core's `fb` node, and its two inputs
*are* the core's two sense nodes. KLayout joins co-located labels on one
electrical net with `|`; this is the flattened top-level seeing both the
leaf-internal name and the top-level name on the same wire. The same three
pairs are why `nets.matched` is 9 of 13 in the LVS report while every device
matches. A downstream testbench should name these nodes itself rather than
embedding the escaped `FB\x7cOUT` form the `.pex.spice` writes.

Ten of `bandgap_top`'s thirteen nets are promoted to top-level pins from
labels found only inside the instanced sub-cells (the extractor warns about
this explicitly). That is expected for a flattened composed cell and is
what makes every internal node — `DET`, `PN`, `TAIL`, `D1`, `D2`, `CB2`,
`CB3` — probeable from a testbench.

### What this does and does not establish

- **Does**: `bandgap_amp` and `bandgap_top` now have committed, fresh,
  reproducible extracted netlists with real wire parasitics, under the same
  `check_evidence_formats.py` freshness enforcement (`provenance.input.content_hash`
  vs the committed `.gds`, `netlist_sha256` vs the committed `.pex.spice`)
  every other evidence artifact here carries. Neither needs a
  freshness waiver.
- **Does not**: add any simulated result on its own. No `sim/` record
  changes in the PR that landed this section, and tracker #4's item 7 stays
  unchecked — its bar is a *spec-suite* re-run against extracted netlists,
  and no spec row is ratified yet (#125). What changed is that the
  closed-loop post-layout sweep was no longer blocked on a missing
  artifact; that sweep is now built —
  [`sim/closed-loop-vref-pvt-pex/`](../sim/closed-loop-vref-pvt-pex/README.md)
  (issue #186), 45/45 PVT points PASS — still not a checklist-item-7 claim
  for the same ratification-gate reason.
- **Parasitic model caveats** are unchanged from the `#14` section above and
  are restated verbatim in each `.pex.spice`'s own header: lumped
  single-R-per-net star (not a distributed RC ladder), quasi-static
  frequency behaviour, vertical-overlap coupling only (no lateral coupling
  without `--critical-net`), and a 1 TΩ `Rvsubs_dctie` DC tie on the
  substrate net. Poly gets no wire model in this deck (`poly=None`).
- **The `.pex.spice` device cards are not directly simulatable** as written
  (native `M`/`R` element cards against deck class names, not the PDK's
  `sg13_hv_pmos`/`rppd` subckt calls) — the same re-encoding step
  `sim/core-open-loop-bias-pex/testbench/` documents applies here.
  `sim/tools/dump_pex_wire_parasitics.py` mechanically separates a
  `.pex.spice`'s device cards from its wire-parasitic cards for that purpose.

---

# SG13CMOS5L port (issues #66, #74, #76)

Everything above this line is the **SG13G2** block. This section covers the
**SG13CMOS5L** port's own layout, which shares this directory (and this
repo's evidence conventions) but almost none of its code.

All three leaf cell directories below carry the boundary-port-pad convention
issue #76 added (each cell's own `Metal1` pad per schematic port, on the
cell's own edge, returned from `generate.py`'s `build()` as a `{net:
pad_box}` map) — `sg13cmos5l-bandgap_top/` (issue #81) is the hierarchical
assembly of those three; see "Cell: `sg13cmos5l-bandgap_top`" below.

```
layout/
  common_sg13cmos5l.py             CMOS5L drawing primitives — a deliberate
                                    fork of common.py (different layer table,
                                    different net-label layer, different
                                    device set; see that module's docstring)
  sg13cmos5l-bandgap_core/         issue #66
  sg13cmos5l-bandgap_amp/          issue #74
  sg13cmos5l-bandgap_startup/      issue #74
  sg13cmos5l-bandgap_top/          issue #81 — hierarchical assembly of the
                                    three cells above, not a leaf cell of its
                                    own (its own generate.py instances the
                                    three leaves' already-committed GDS files
                                    rather than drawing devices)
```

Every leaf cell directory (and `sg13cmos5l-bandgap_top/`) carries the same
seven files:

```
  sg13cmos5l-bandgap_<cell>/
    generate.py                     draws + routes the cell
    sg13cmos5l-bandgap_<cell>.gds   committed, deterministic layout
    sg13cmos5l-bandgap_<cell>.lvs_reference.spice   generated reference netlist
    sg13cmos5l-bandgap_<cell>.extracted.spice       klt extract output
    lvs_request.json                klt lvs request
    drc_report.json                 committed klt drc report
    lvs_report.json                 committed klt lvs report
    extract_report.json             committed klt extract report (the
                                     machine-readable evidence for the
                                     deck-coverage gaps documented below)
```

**`sg13cmos5l-bandgap_top/` carries two additional files as of issue #84**
(the top-level PEX scoping choice — see "SG13CMOS5L: Post-layout parasitic
extraction" below; the three leaf cells do not carry these, since this
port's post-layout evidence is extracted once against the assembled top
cell, not per leaf):

```
    sg13cmos5l-bandgap_top.pex.spice   klt extract --parasitics output
                                        (regenerated with real wire R/C in
                                        issue #480), consumed by
                                        sim/sg13cmos5l-closed-loop-startup-pex/
    pex_extract_report.json            committed klt extract --format json
                                        report for the file above
```

**Three more as of issue #937** — the PDK-runset compare of the top (see
"LVS — PDK runset on `sg13cmos5l-bandgap_top`" below), the same trio
`layout/bandgap_top/` has carried since #352:

```
    lvs_request.runset.json            klt lvs request, "engine": "klayout-runset"
    sg13cmos5l-bandgap_top.lvs_reference.runset.spice
                                        the same schematic in the runset's own
                                        SPICE dialect, wrapped in
                                        `.subckt sg13cmos5l_bandgap_top vdd vss vref`
                                        (layout/lvs_reference.py regenerates it
                                        with every other reference)
    lvs_report.runset.json             committed klt lvs report for that pair
```

**Directory naming.** `layout/sg13cmos5l-<cell>/`, mirroring `sim/`'s own
per-PDK prefix convention (`sim/sg13cmos5l-core-open-loop-bias/`, …) rather
than a nested `layout/sg13cmos5l/<cell>/`. Nesting would have put the cell
one level below where `.github/scripts/check_evidence_formats.py` looks for
cells (`layout/*/` holding a `<dirname>.gds`), silently exempting every new
report from the format/freshness checks — the opposite of what committing
them is for.

## Reproducing (SG13CMOS5L)

```bash
for cell in core amp startup; do
  uv run --with klayout python3 "layout/sg13cmos5l-bandgap_$cell/generate.py"
done
# bandgap_top (issue #81) reads the three leaf GDS files above as cell
# instances, so it must run after them, not in the same loop (it also
# rewrites sg13cmos5l-bandgap_top/leaf_inputs.json, the leaf-hash sidecar
# CI freshness-checks, issue #588):
uv run --with klayout python3 layout/sg13cmos5l-bandgap_top/generate.py

python3 layout/lvs_reference.py            # regenerates every reference netlist

cd layout/sg13cmos5l-bandgap_core          # or -bandgap_amp / -bandgap_startup / -bandgap_top
klt drc --deck sg13cmos5l sg13cmos5l-bandgap_core.gds --format json > drc_report.json
klt lvs lvs_request.json --format json > lvs_report.json
klt extract --deck sg13cmos5l sg13cmos5l-bandgap_core.gds \
  -o sg13cmos5l-bandgap_core.extracted.spice --format json > extract_report.json
```

Output is byte-for-byte deterministic (`SaveLayoutOptions.gds2_write_timestamps
= False`), so re-running `generate.py` leaves `git diff` empty — verified.
Since issue #588 the top's run also writes `leaf_inputs.json` beside its GDS
— the sha256 of each leaf GDS read, re-derived by CI's freshness checker —
so a top that no longer matches its own committed leaves cannot land green.
Since issue #937 `layout/lvs_reference.py` also writes the top's
runset-dialect reference (`sg13cmos5l-bandgap_top.lvs_reference.runset.spice`),
and the top's PDK-runset report is minted with a different pin — `klt
0.10.9` — under "LVS — PDK runset on `sg13cmos5l-bandgap_top`" below.

`klt` versions used for the reports in this section: **`0.3.0+gc27f7eccf49c`**
and **`0.3.0+g07b1f04f29f2`** (both KLayout `0.30.11`), split by which cell's
reports they minted:

- **`0.3.0+gc27f7eccf49c`** produced `bandgap_amp`'s and `bandgap_startup`'s
  reports (issue #74) *and* `bandgap_core`'s original ones (issue #66) —
  deliberately one build for all three, so the already-committed `bandgap_core`
  reports did not have to be re-minted against a newer deck merely to add two
  neighbours.
- **`0.3.0+g07b1f04f29f2`** produced the `bandgap_core` reports committed here,
  regenerated for issue #73's Q2 rebuild (DR-0005, see "Q2: 8 parallel unit
  devices" below). That build was reinstalled from a local `klayout-tools`
  checkout for that regeneration.

The two builds carry the **same `sg13cmos5l` deck content hash**
(`sha256:9a4e18f2fd7a…`) — verified identical deck, only the surrounding `klt`
build differs — so every report below still cites one and the same deck and the
three cells' verdicts remain comparable across the build boundary. `klt`'s own
`provenance.klt_version` field records the release (`0.3.0`) rather than the
`+g…` build suffix, so the reports themselves cannot distinguish the two; the
deck `content_hash` they *do* record is the field that matters, and it matches
across all three cells.

`sg13cmos5l-bandgap_top`'s own reports (issue #81) were minted with
**`0.3.0+g3f98b441bf2f`** (KLayout `0.30.11`) — a later build still, but
carrying the identical deck `content_hash` (`sha256:9a4e18f2fd7a…`) as the
three builds above, so its verdicts remain directly comparable to the leaf
cells' own.

**Issue #573 re-minted this variant's `bandgap_core`, `bandgap_startup` and
`bandgap_top` reports** (their GDS changed: the grid-constrained resistor
fold) under the evidence-standard pin **`klt 0.8.0`** (KLayout `0.30.13`,
DR-0016), deck `content_hash` `sha256:5a43b8eb…` — the same build and deck
hash #561 step 2 had already put every cell in this section on, so the
verdicts stay same-deck comparable across the newer boundary and every
count is unchanged in kind (per-cell numbers in the DRC/LVS tables below).
Its top's `leaf_inputs.json` sidecar (issue #588) re-binds to the fold-fixed
leaf GDS bytes.

The `sg13cmos5l` deck did not exist in the `klt` build this host carried when
issue #66 was filed (`0.3.0+g3c14ac2f8903`, whose `decks` registry returned
only `['gf180mcu', 'sg13g2', 'sky130']`); it landed upstream in
klayout-tools#1408 and this host's `klt` was reinstalled from that source
before any report below was produced. `--deck sg13cmos5l` is the
real, working flag spelling — confirmed by running it, **not** by reading
`--help`, whose `--deck` list still names only `sky130, gf180mcu, sg13g2`
(filed upstream, see "Tooling friction filed upstream" below).

**#561 step 2 (2026-11-18) re-minted every committed report in this section
under the DR-0016 pin `klayout-tools==0.8.0`** (KLayout 0.30.13), retiring
the mixed `0.3.0`/`0.5.0+g…`/`0.6.0` builds above: all four cells' DRC and
LVS reports, the three leaf `extract_report.json` files (plus their
committed `.extracted.spice`), and `sg13cmos5l-bandgap_top`'s
`pex_extract_report.json`/`.pex.spice` and `erc_report.json`. The 0.8.0
curated `sg13cmos5l` deck carries `content_hash`
`sha256:5a43b8eb0e1a4c228169cd33d820bf75ca5640812587f68c07f24f4aa2a1738f`
(superseding the `1912f174…`/`5b5309ec…` hashes the older mints recorded —
one deck again, the same property the 0.3.0-era mints had). Measured
deltas: every DRC stays `clean`/0 and every extract stays `extracted` with
unchanged `device_counts`; the LVS verdicts stay `mismatch` with identical
devices/nets-matched counts everywhere — only the 0.8.0 comparer's
finding/severity classification moved (per-cell numbers in the LVS tables
below) — and the ERC verdict is unchanged in kind (`violations`, the same
10 `erc.missing_tie` findings). (History, superseded: the top's
`pex_extract_report.json`/`.pex.spice` bytes this re-mint produced were
still a plain extraction — not because the pinned tool could not do
better (the 0.8.0 pin already carried the klayout-tools#1440 fix at that
mint), but because this section's own "`--parasitics` fails outright"
narrative had not been re-checked against the pin; issue #480 later
regenerated that pair with real wire R/C — see "SG13CMOS5L: Post-layout
parasitic extraction" below.)

**#633 (2026-11-21) re-minted `sg13cmos5l-bandgap_core`'s and
`sg13cmos5l-bandgap_top`'s reports under the same 0.8.0 pin** (their GDS
changed: the pnpMPA base-ring contact repair — see "ERC supply spec"
below and `draw_pnpmpa`'s own issue-#633 comment): both cells' DRC and
LVS reports, both `extract_report.json` files (plus `core`'s committed
`.extracted.spice`), the top's `pex_extract_report.json`/`.pex.spice`
and `erc_report.json`. Both DRCs report zero violations. Both LVS reports
retain their mismatch findings, and all three extracted SPICE files
reproduce byte-for-byte (the top's `.pex.spice` has since been regenerated
with `--parasitics` — issue #480 — and now reproduces byte-for-byte under
that flag instead; see "SG13CMOS5L: Post-layout parasitic extraction"
below). The pinned deck models the n-well (31/0) and
n+ tap (7/0) but has no PNP device class. Top ERC retains ten
`erc.missing_tie` findings because the declaration checks every well
against `vdd`, including the ten bases tied to `vss`. The `amp` and
`startup` generators reproduce the GDS used for their #561 reports.

**#947 (2026-12-26) re-minted every report in this section under the
`klayout-tools==0.10.9` evidence pin** (record 0018; `sg13cmos5l` deck
`content_hash` `sha256:fabcfa5293acf50d…`, superseding the 0.8.0 deck's
`5a43b8eb…`). Every verdict is unchanged in kind and count: DRC `clean`/0
on all four cells, the four curated LVS reports at the same
devices/nets-matched and finding counts as the 0.8.0 mints, the three leaf
extracts, the top's plain extract and its PEX at the same device counts, top ERC at the same ten
`erc.missing_tie` findings. The one measured move is in the netlists: this
deck carries the bend model too, so the folded resistors' cards read
`R2 L=85.143243U` (was `82.3U`) against the card's `85.1u`, `R1
L=647.12973U` (was `642.6U`) against `647u`, and `RPU L=1410.032973U` (was
`1407.86U`) against `1411.3u` — within 0.09 %, where the 0.8.0 deck read
2–3.4 % short. The top's PDK-runset report was already a 0.10.9 mint (#937)
and re-mints byte-identically.

### Native maximal DRC on `sg13cmos5l-bandgap_top` (issue #1013)

The curated `klt` deck read `clean` on a stream on which the PDK's own maximal
runset reported 750 markers. After the generator repair it reports none.

| Rule | Before | After | Repair |
|---|---:|---:|---|
| Act.d | 2 | 0 | well-tap `Activ` 0.34 -> 0.36 um |
| LU.a | 6 | 0 | one tap per mirror leg in `core`; two in `amp` |
| Rppd.b, pSD.n | 88 each | 0 | `pSD`/`EXTBlock` drawn as one rectangle enclosing body and heads |
| Rhi.c | 159 | 0 | same, plus `nSD` |
| Sal.b, Sal.c | 18, 312 | 0 | `SalBlock` merged across the fold gaps, 0.2 um past `GatPoly` |
| Sal.d | 12 | 0 | resistor head is the stripe width (no 0.1 um overhang) |
| Sal.e | 30 | 0 | head contacts 0.2 um from the body (`RES_HEAD_UM` 0.4 -> 0.43) |
| pSD.b | 35 | 0 | `Q2_PITCH_X` 6.0 -> 6.25 um |

The mask construction follows the PDK's `rppd_code.py`/`rhigh_code.py`. The
resistor body (`GatPoly`/`PolyRes` stripes, links and fold gap) is unchanged:
all curated `.extracted.spice` netlists are byte-identical, so `w`, `l`, `ps`,
`b` and the schematic cards stand. The top's `.pex.spice` parasitics do move;
existing `sim/` records are unchanged and describe the earlier extraction.

Toolchain: `klt` 0.10.9 and the installed 0.10.15 development build agree (0
findings, 271 categories, exit 4 = a native run's `coverage_unknown`);
KLayout application 0.30.12; IHP-Open-PDK `f7bca32694fe`; runset sha256
`e793b434ff6a…`. From the repo root:

```bash
klt drc layout/sg13cmos5l-bandgap_top/sg13cmos5l-bandgap_top.gds \
  --engine klayout --top sg13cmos5l_bandgap_top \
  --deck-file "$PDK_ROOT/ihp-sg13cmos5l/libs.tech/klayout/tech/drc/rule_decks/sg13cmos5l_maximal.drc" \
  --expect-deck-hash sha256:e793b434ff6a2fc0fd44a3bbad3688ca6019aa89bdb8367632a848d1b6586bf9 \
  --deck-var run_mode=deep --deck-var threads=1 --deck-var no_offgrid=true \
  --deck-var fillerRules=true --deck-var latchUpRules=true --deck-var no_recommended=false \
  --format json
```

## Cell: `sg13cmos5l-bandgap_core`

One-to-one with `design/sg13cmos5l/netlist/bandgap_core.spice` (schematic
from #64): `M1`/`M2`/`M3` `sg13_hv_pmos` `w=10u l=1u`, `R2` `rppd`
`w=2u l=85.1u`, `R1` `rppd` `w=2u l=647.0u`, `Q1`/`Q3` `pnpMPA` `w=1u l=2u`,
`Q2` 8x parallel `pnpMPA` `w=1u l=2u` unit instances (issue #73, DR-0005 --
see "Q2: 8 parallel unit devices" below; **not** the single `w=8u l=2u`
device this cell originally drew, which exceeded the PCell's own `maxW`).
Top cell `sg13cmos5l_bandgap_core`, bbox `(-10.0, -3.21)`–`(830.5, 61.7)` µm
(widened from `(-8.48, -3.21)`–`(830.2, 61.7)`: three new boundary port pads
for `sns1`/`sns2`/`vref`, issue #76 -- see this cell's own "Boundary
ports" section below; before that, widened from `(800.2, 61.7)` for
`X_M3`/`R1`/`Q3` shifting right,
150 -> 180, to make room for Q2's 8-unit row), 1188 polygons across 12
layer/datatype combinations.

**Issue #173 folded `R1`/`R2`**, and the bbox is now
`(-10.0, -3.21)`–`(220.07, 61.7)` µm: `R1`'s straight 647 µm bar used to set
this cell's 840.5 µm width on its own, exactly as `bandgap_core`'s 511 µm
bar did on the SG13G2 side. Folded, `R1` is a 38.12 x 40.055 µm block and
`R2` a 14.0 x 13.85 µm one (#573's grid-constrained gap and #907's
PDK-convention stripes have since moved both -- 38.6 x 40.0 and 14.0 x
14.05 µm today, see "The PDK's serpentine convention"), both placed above
their own mirror leg, and this
cell's height is unchanged. Two floorplan constants moved with them and are
worth naming because neither is arbitrary: `Y_R2` dropped 45 -> 44 so the
folded block's top clears the mirror row's own NWell/ThickGateOx bottom edge
(a resistor body inside the mirror's n-well would be physically wrong), and
`Y_SNS2_PORT` rose 50 -> 57 because `sns2`'s `poly_underpass` crossing of
`vref`'s trunk used to sit in field that `R1`'s folded body now occupies —
left at 50 it would have merged into `R1`'s own conductor and shorted `sns2`
to `vref`. See `measurements/2026-09-resistor-fold/`.

### Boundary ports for `bandgap_top` assembly (issue #76) — `sg13cmos5l-bandgap_core`

`fb` and `vdd` were already flush with this cell's own bounding box;
`sns1`, `sns2` and `vref` were plain interior columns, so each now gets a
dedicated `common_sg13cmos5l.boundary_port()` pad and `build()` returns a
`{net: pad_box}` map covering all six schematic ports for a parent assembly
to route against. **The per-net escape routes, the clearances that fix their
heights, and the one `poly_underpass()` `sns2` needs to cross `vref`'s trunk
live in `generate.py`'s own module docstring**, in its section of this same
name, next to the code that draws them — that is the one copy to read. The
pads added reachability, not topology: `klt drc` stayed `clean` and the
regenerated
`sg13cmos5l-bandgap_core.extracted.spice` diffed empty against the pre-#76
committed one. Full account: issue
[#76](https://github.com/2AMLogic/sg13g2-bandgap/issues/76) (closed).

### Q2: 8 parallel unit devices (issue #73, DR-0005)

`Q2` is `pnpMPA a={1u*2u} p={(1u+2u)*2} m=8` in the netlist and is drawn
here as **8 real, individually-PCell-buildable `pnpMPA` `w=1u l=2u` unit
instances** in a row — the same unit device `Q1`/`Q3` use — all wired in
parallel on a shared Metal1 emitter trunk plus a chained `vss` strap. A
single `w=8u l=2u` device is not buildable at all: CMOS5L's `pnpMPA_maxW`
is 2.0 µm (`sg13cmos5l_pycell_lib/sg13cmos5l_tech.json`).
`layout/lvs_reference.py` carries `m=` through as the reference `Q` line's
`M=` parameter, so the reference netlist says what the schematic built even
though the curated deck's `bipolars=()` gap (see below) leaves every
`pnpMPA` invisible to layout-side extraction. The equivalence argument (the
compact model depends only on `a`, never `p`) is in
[DR-0005](../spec/decision-records/0005-cmos5l-q2-matched-array-construction.md);
the exact routing and the floorplan shift it forced (`X_M3` 150 -> 180) are
in `generate.py`'s own module docstring; the full account is issue
[#73](https://github.com/2AMLogic/sg13g2-bandgap/issues/73) (closed).

**Single-metal routing.** The curated `sg13cmos5l` extraction deck models one
routing metal (`metals=((8, 0),)`) and no vias (`vias=()`). The `sg13g2` deck
declares seven metals and six vias. A `Metal2` jumper would leave a gap in
the extracted net. This core routes on `Metal1` and uses `GatPoly` for the
shared `fb` gate bar and for the `sns2` underpass beneath the `vref` `Metal1`
trunk. The generator describes the escape routes in
[“Boundary ports for `bandgap_top` assembly”](sg13cmos5l-bandgap_core/generate.py).

**HV flavour: drawn, and now modelled for extraction.** The schematic's
transistors are the thick-gate-oxide `sg13_hv_pmos`, so `draw_hv_pmos` draws
the real `ThickGateOx` (44/0) marker. When this cell was built the curated
deck's `mos_flavours` was empty and the marker's only effect was to make the
gap visible; klayout-tools#1416 has since **closed as completed** (via
klayout-tools#1428) and the deck now declares an `hv` `MOSFlavour` on 44/0,
so a fresh `klt extract --deck sg13cmos5l` on this cell's committed GDS
returns `voltage_domain_warnings: []`. Drawing the marker is what makes that
recognition possible, and it costs nothing either way in `lvs_report.json`:
a flavoured device is still extracted under the ordinary `pfet` class (the
flavour is a device property, used only for `--pdk` model binding). This
cell's own committed `extract_report.json` (regenerated against the current
deck by issue #173's fold) records the empty list directly. One caveat:
`klt drc`'s `coverage.voltage_domain_warnings` still reports `44/0` — in
the committed `drc_report.json` too — for a *different* reason, namely that
the deck's DRC rules still apply the general-case thresholds regardless of
`ThickGateOx`. See "SG13CMOS5L: LVS" below, item 3.

## Cell: `sg13cmos5l-bandgap_amp` (issue #74, redrawn in #1002)

One-to-one with `design/sg13cmos5l/netlist/bandgap_amp.spice`, the
compensated amplifier of PR #877: `MTAIL` 10u/1u (gate `nb`), `MP1`/`MP2`
20u/1u, `MP3`/`MP4` 10u/1u, `MN1`–`MN4` 40u/4u (`MN2` the only diode), `MPB`
`sg13_hv_pmos` 5u/1u, `RB` `rhigh` 1u/1000u, and `MCOMP` `sg13_hv_pmos`
10u/5u `m=12`, drawn as twelve units. Top cell `sg13cmos5l_bandgap_amp`, bbox
`(-12, -0.9)`–`(96, 84.7)` µm (108 × 85.6; the previous amplifier was 84 ×
42.9).

**Floorplan, bottom to top**: `vss` rail; `RB` as a 42-leg serpentine; the
four NMOS in a 2 × 2 block; the input pair; `MPB`/`MTAIL`/`MP4`/`MP3` under
the `vdd` rail; `MCOMP` as a 6 × 2 array. See `generate.py`'s own sketch.

**Two wells.** `MCOMP`'s body is `out`, not `vdd`, so its units sit in their
own `NWell` with three n+ taps wired to `out`. The other PMOS share one well
with two taps to `vdd`.

**Substrate tie.** One p+ tap on the `vss` trunk (`draw_substrate_tap()`)
joins the substrate, which is every NMOS body and `RB`'s bulk, to `vss`.

**Routing on one metal.** Horizontal runs are `Metal1`; long vertical runs in
the field left and right of the devices are `GatPoly` risers that pass under
every track they do not join, plus one `poly_underpass()` where `out` crosses
`MTAIL`'s drain drop. `extract_report.json` lists every schematic net whole
and `merged_net_labels` empty; its four `unmodelled_poly` entries are
deliberate poly routing.

**Why 42 legs.** `layout/serpentine.py` sizes a fold to the PDK compact model,
whose effective width is the drawn width. The curated deck's extractor uses
`w - 0.04 um` in the bend term, so it reads `L` short by about 0.043 µm per
bend ([klayout-tools friction, filed generically](#tooling-friction-filed-upstream)).
At 42 legs `RB` extracts as `L=998.241351U` (-0.18 %), inside the 0.2 % fold
tolerance the SG13G2 requests and `gen_pex_netlist_body.py` use; at 56 legs
it read -0.23 %.

### Boundary ports for `bandgap_top` assembly (issue #76) — `sg13cmos5l-bandgap_amp`

`vdd` is the top PMOS row's rail, run out to the right edge; `vss` is the
bottom rail; `out` and `in_p` are pads on the left edge and `in_n` on the
right edge. `bandgap_top/generate.py` carries the same boxes in
`_AMP_PORTS_LOCAL`.

## Cell: `sg13cmos5l-bandgap_startup` (issue #74)

One-to-one with `design/sg13cmos5l/netlist/bandgap_startup.spice` (schematic
from #70): `RPU` `rhigh` `w=1u l=1411.3u`, `MSENSE` `sg13_hv_nmos`
`w=10u l=0.5u`, `MKFB` `sg13_hv_nmos` `w=2u l=0.5u`. Top cell
`sg13cmos5l_bandgap_startup`, bbox `(-0.2, -1.2)`–`(84.4, 52.304)` µm as of
issue #173's fold.

This cell was the repo's most extreme rectangle: `RPU`'s straight 1411 µm
bar set its `(-0.5, -1.2)`–`(1424.4, 8.6)` bbox single-handedly — a
**145.4:1** aspect ratio, and the specific cell
`measurements/2026-09-layout-area/` named as the direct cause of the
assembled top's 77.5% whitespace. Folded into 32 serpentine legs, `RPU` is a
44.772 x 43.704 µm block and the cell is 1.6:1 (issue #573's grid-constrained
fold later widened the block to 48.74 x 43.58 µm — gap 0.54 on the 5 nm
manufacturing grid — and the cell to 88.6 x 53.4 µm, 1.7:1; issue #907's
PDK-convention fold then shortened the block to 48.74 x 43.535 µm and the
cell to 88.6 x 52.3 µm, with the stripes sized to the PDK's serpentine
model — see "The PDK's serpentine convention"). The `MSENSE`/`MKFB` cluster
moved 1340 µm left with it, keeping every one of its own internal clearances
unchanged (it used to sit under the bar's far end; it now sits just past the
folded block's right edge, the same relative topology). See
`measurements/2026-09-resistor-fold/`.

**The `rhigh` flavour landed here.** `draw_rhigh` shares its construction with
`draw_rppd` (CMOS5L's two poly resistors share one PCell base class,
`res_base_code.ResistorBase`) and differs by exactly one layer, read from
`rhigh_code.py`'s own layer block: `nSD` (7/0) over the marked body, which
`rppd_code.py` does not declare at all. `layout/lvs_reference.py` gained the
matching `rhigh` value formula from that PDK's own `rhigh.sym` — note it is
*not* the `rppd` formula with different constants: the width correction is
negative (`rhigh_lwd = -0.04u` against `rppd`'s `+6 nm`), and the sheet value
the symbol uses is `rhighG2_rspec` (1360.0), not the bare `rhigh_rspec`
(1300.0).

**Planar and single-metal, via-free except for one poly underpass.** This
cell's net graph is a path, so it fits the one-metal/no-via stack directly.
Both transistors sit at the far right end under `RPU`'s `det` head, so `det`
— the only net here with more than two members — never travels the bar's
length; `MSENSE`'s gate escapes left and `MKFB`'s escapes right, so the two
gate nets never share a poly corridor. `vdd`, `sns1` and `fb` are ports whose
only in-cell member is the terminal they name — except that `fb`'s own
boundary-port escape (added for the `bandgap_top` assembly, see below) does
cross `det`'s Metal1 lane, and that one crossing is resolved in poly rather
than on a second metal.

### Boundary ports for `bandgap_top` assembly (issue #76) — `sg13cmos5l-bandgap_startup`

`vdd` (`RPU`'s own left head) and `vss` (the merged NMOS source rail) already
sat flush against this cell's own edges; `sns1`/`fb` were interior gate tabs
(`X_SNS1_TAB=1388`, `MKFB`'s own drain pad at `x=1419..1421`) and each now
gets a dedicated `boundary_port()` — `sns1` straight down to the bottom edge,
`fb` out to the right across a **vertical** poly underpass of `det`'s
horizontal lane. **That underpass, its `y=2.0`/`4.0` landing pads, and the
`metal1.space.1` clearance iteration that set them are in `generate.py`'s
`#:` comment on the `Y_FB_JOG`/`Y_FB_UNDERPASS` constants** (L162-173),
immediately above the constants the `fb` route itself reads: `det`'s Metal1
lane at `Y_DET_LANE=3` crosses `fb`'s own column, so `fb` jogs up and makes
the crossing in `GatPoly` between two landing pads whose clearance to that
lane's Metal1 satisfies `metal1.space.1`'s 0.18 µm floor by a wide margin —
a tighter first attempt did not. The pads added reachability, not topology:
`klt drc` stayed `clean` and `klt extract`'s device/net list was
byte-identical to the pre-#76 committed one (`fb` and `det|vdd` still two
separate nets). Full account: issue
[#76](https://github.com/2AMLogic/sg13g2-bandgap/issues/76) (closed).

## Cell: `sg13cmos5l-bandgap_top` (issue #81)

The hierarchical assembly of the three leaf cells above, one-to-one against
`design/sg13cmos5l/netlist/bandgap_top.spice`'s own `.subckt bandgap_top vdd
vss vref` line (`Xx1 vdd vss fb sns1 sns2 vref bandgap_core`, `Xx2 sns2 sns1
vss fb vdd bandgap_amp`, `Xx3 vdd vss sns1 fb bandgap_startup`). Unlike every
other `generate.py` in this repo, this one does **not** draw device geometry:
`layout/sg13cmos5l-bandgap_top/generate.py` reads the three already-committed
leaf GDS files as `klayout.db` cell instances (`kdb.CellInstArray`) into one
new layout, then draws only the inter-cell routing between each leaf's own
`boundary_port()` pad (issue #76) — no leaf cell's own internal geometry is
touched. Top cell `sg13cmos5l_bandgap_top`, bbox `(-18.5, -3.21)`–`(229.5,
164.7)` µm (248.00 × 167.91 since #1002; 135.51 tall before), assembled from
`sg13cmos5l-bandgap_core.gds` (~230 µm), `sg13cmos5l-bandgap_amp.gds`
(~108 µm) and `sg13cmos5l-bandgap_startup.gds` (~85 µm).

**Floorplan (issue #177): two rows around a shared routing channel.**
`sg13cmos5l_bandgap_core` (230.1 × 64.9 µm) is row A at the origin;
`sg13cmos5l_bandgap_amp` (108 × 85.6, at `dx = 10`) and
`sg13cmos5l_bandgap_startup` (84.6 × 53.5, at `dx = 128`) sit side by side in
row B at `dy = 80`, 21.8 µm apart (#1002); the
five Metal1 buses live in the empty channel at `y = 65…75` between them.
Row A rises into the channel, row B drops into it. No mirroring: every
inter-cell connection is routed via a dedicated bus/column rather than
relying on adjacent edges lining up.

Row assignment follows each leaf's own pad band. `core`'s pads face up or
sideways out of its own edges (`vdd` on its top edge, `fb`/`sns1` left,
`vss`/`sns2`/`vref` right), so it wants a channel above it; `amp`'s and
`startup`'s sit at or near their own bottom edges, so they want one below.
Through #173 the three cells sat left to right in a single row at `dy = 0`
(`core (-10, -3.21)-(220.07, 61.7)`, `amp (250.5, -1.24)-(334.5, 41.7)`,
`startup (364.8, -1.2)-(449.4, 52.3)`), 502.75 × 94.75 µm overall.

**The routing invariant, re-derived (issue #177).** Through #173 the routing
rested on the three cells occupying **disjoint x-ranges**, so a vertical
route inside one cell's x-span could only meet that cell's own geometry —
the property that makes each crossing checkable one net at a time under this
deck's single modelled routing metal. Two rows break it (`core` now spans
both other leaves in x), so `generate.py`'s docstring replaces it with
(1) *row disjointness*, (2) *risers never leave their own row* (so the only
leaf geometry a riser can meet is still its own cell's — the same argument
re-derived on (row, x) rather than x alone), and (3) *globally distinct
riser columns*, which is new: risers from both rows share the channel now,
so two different nets may not share a column anywhere in the assembly. (3)
is enforced rather than asserted — `_assert_column_pitch()` fails the
generator if two different nets' columns come within 2.0 µm. Two corollaries
this module holds itself to: every riser starts *outside* its own cell's
bounding box (so every `Cont` this module places is over field, never over a
leaf's own `Activ`/`GatPoly`), and a riser may cross any number of buses but
no horizontal `Metal1` run of its own row.

**Routing: buses + poly risers.** `vdd`, `vss`, `fb` and `sns1` each need all
three cells — a four-nets-deep channel-routing problem at this assembly's own
single modelled metal (`metals=((8, 0),)`, `vias=()`, klayout-tools#1417,
the same constraint every leaf cell's own floorplan already works within).
Four full-span nets cannot all avoid crossing each other purely by placement
(a bus reaching three widely-separated cells necessarily spans the x-range
any *other* bus's riser must cross to reach a taller one), so this follows
the same answer the leaf cells already established for their own internal
crossings: cross on `GatPoly` instead. Each net gets one straight horizontal
`Metal1` bus (issue #177: `vdd`@65 µm, `vss`@67.5, `fb`@70, `sns1`@72.5,
`sns2`@75, all inside the inter-row channel, at a 2.5 µm pitch where #173
used 6) plus one `GatPoly` riser per contributing cell, each at its own
dedicated column, transitioning `Metal1`↔`GatPoly` via `poly_tab()` at both
ends — the same primitive every leaf cell's own `poly_underpass()` already
uses.

`sns2` (core+amp only) got a bus of its own in #177: #81/#173 routed it as a
direct three-segment `Metal1` dog-leg through the core-amp gap, which worked
only because `amp` sat immediately right of `core` at the same height; with
`amp` in the other row, a direct route would have to cross the whole channel
on the one modelled metal. `vref` (core + this assembly's own external port)
still needs no bus — one `GatPoly` riser carries it from `core`'s own
right-edge pad up to a `poly_tab` port pad in the channel, passing under the
`sns2` bus on the way. #177 also moved all three external ports onto
geometry the assembly already draws: `vdd`/`vss` are labelled on their own
bus at a column that bus already spans, and `vref`'s port is that riser's
top pad — where #173 ran the two buses out to `x = -40`/`-45` and `vref`
down to `y = -10` and ~275 µm left to `x = -50`, ~40 µm of assembly width
and ~7 µm of height spent on three labels.

**One real short found and fixed, not glossed over.** `bandgap_startup`'s own
`RPU` (a deck-unrecognised `rhigh` resistor) draws its conductor body as one
unbroken `GatPoly` bar spanning almost that cell's entire width (local
`x=0..1411.3`, `y=7.5..8.5`) — both `sns1`'s and `vss`'s own natural riser
columns (chosen to reuse each cell's own existing tap/pad locations) fall
within that span. The first attempt routed straight through on `GatPoly`,
which physically merged `sns1` and `vss` into `RPU`'s own already-documented
`vdd|det` short (caught immediately by `klt extract`: `s`/`d` of `bandgap_top`'s
own M1 both read `det|in_n|sns1|vdd|vss` — a five-way merge, not the intended
`in_n|sns1` pair). Fixed by bridging *over* the resistor body on `Metal1`
instead (the reverse of the usual crossing: `GatPoly` below and above the
body, `Metal1` across it) — but the first bridge attempt (0.2 µm clearance
past the body's own `7.5..8.5`) *still* merged, because `poly_tab()`'s own
`GatPoly` landing pad is itself 0.70 µm tall (0.35 µm each side of the
transition point) and so its own pad overlapped the body even though the
riser's long run did not. Widening the bridge to `(6.8, 9.2)` (clearing the
pad's own half-height plus margin) resolved it — re-verified via `klt
extract` at each step, isolating `_route_sns1`/`_route_vss` alone before
re-testing the full assembly, not merely re-run once and assumed fixed.

**Re-verified, not just laid out**: `klt extract`'s own net list confirms
each of the six shared nets merges into exactly one physically-connected net
across all of its contributing cells (`vdd`→`det|vdd` — see below, `vss`
alone, `fb|out`, `in_n|sns1`, `e2|in_p|sns2`, `e3|vref`), with no other
accidental short. `device_counts`: `{"nfet": 6, "pfet": 8}` — the sum of each
leaf's own MOS devices (core 3 pfet; amp 5 pfet + 4 nfet; startup 2 nfet),
confirming no device was dropped or duplicated by the assembly.

**Re-verified again after issue #177's two-row re-placement**, since that
change is exactly the class of edit that can silently merge two nets: this
cell's extracted net set is byte-identical to the pre-#177 one (the same 13
`* pin` lines), and `extract_report.json`'s `device_count` (17),
`net_count` (15 as of #177), `pin_count` (13), `device_counts`,
`dead_metal` cluster and eight warning classes are all unchanged. Its one
moved field is the count in "*N* poly-layer shapes not part of any
recognised device" (16 → 20), the four new `GatPoly` segments `sns2`'s new
bus and `vref`'s re-routed riser add. See
`measurements/2026-09-two-row-placement/` §5. (`net_count` has since moved
again: #243's `e2` fix merged the two `e2` islands, so the currently
committed `extract_report.json` records `net_count: 13`, `pin_count: 13` —
`device_count` (17) and `device_counts` are still unchanged from this
paragraph's own re-verification.)

**Recomposed for the compensated amplifier (#1002).** Row B moved as above
and the riser columns beside `amp` moved with its new ports; the bus stack,
`core`'s placement and the three external ports did not move. The current
reports: curated DRC `clean`/0; the PDK's maximal runset (the "Native maximal
DRC" command above) 0 markers; `klt extract` reads `{nfet: 6, pfet: 21,
rhigh: 2, rppd: 2}` (31 devices, the twelve `MCOMP` units counted singly),
14 nets, and `merged_net_labels` holds only same-net name pairs (`fb|out`,
`in_n|sns1`, `in_p|sns2`). The device counts, net counts and LVS tallies in
the dated narratives below describe the previous amplifier.

- **Curated LVS**: `mismatch`, 19 findings / 12 error-severity (7
  `device.unmatched`, 2 `net.merged`, 2 `net.split`, 1 `topology`), devices 18
  matched of 20 layout / 23 reference (after `options.combine_devices` merges
  `MCOMP`'s twelve units), nets 8/14. `RB` and `RPU` pair, on `R`/`L`/`W`
  within 0.2 %. What is unmatched is the three `pnpMPA` and `R1`/`R2`.
- **ERC**: `erc_status: clean`, 0 findings. The spec grades each well
  population against its own net: `vdd`, `MCOMP`'s well against `fb`, and the
  `pnpMPA` wells against `vss`.
- **PEX**: `extracted`, 31 devices, 134 R/C lines (120 R, 14 C),
  `netlist_sha256 fbb5484c…`. No PEX bench has run on these bytes (#988).
  The CMOS5L startup PEX body template is hand-transcribed from the old
  netlist and has no generator, so a re-run must update it first (#916).

**Port names, on two layers (issue #937).** The three external ports are
named by `Builder.port_label`, which writes the same text at the same point
on `Metal1.pin` (8, 2) — where every other net name in this layout sits,
the layer `klt`'s curated `sg13cmos5l` deck reads — and on `Metal1.text`
(8, 25), the layer the PDK's own KLayout LVS runset reads (`metal1_text =
labels(8, 25)` in
`ihp-sg13cmos5l/libs.tech/klayout/tech/lvs/rule_decks/layers_definitions.lvs`,
joined to the metal by `connect(metal1_con, metal1_text)`). Named on 8/2
alone the runset extracts this top with zero pins and its strict-port
compare fails an otherwise-correct compare with `port.name_mismatch` on
every port (klayout-tools#9438). The 8/25 entries are three texts on
`Metal1` the assembly already draws — `vdd` (90.25, 65), `vss` (165.25,
67.5) on their buses, `vref` (225, 78) on its riser's top pad — and nothing
else in the stream moved: `measurements/2026-12-top-port-texts/README.md`
records the KLayout comparison (3036 non-text shapes, 3 instances and the
three (8, 2) texts identical before and after) and the runset compare
before/after. `generate.py`'s own `_assert_top_ports` fails the generator
unless the top cell's (8, 25) texts are exactly those three, each beside an
identical (8, 2) text and on a `Metal1.drawing` shape. The curated-deck
evidence was re-minted under the DR-0016 pin on the new GDS: DRC `clean`/0,
curated LVS finding-for-finding identical, the plain and parasitic
extractions byte-identical to their predecessors (`netlist_sha256`
unchanged — the curated deck reads nothing from 8/25, and both reports now
list it under `ignored_layers` with its 3 texts), ERC `violations` with the
same 10 `erc.missing_tie` findings.

### DRC — clean (`sg13cmos5l-bandgap_top`)

| Cell | Report | Status | Deck (content hash) |
| --- | --- | --- | --- |
| `sg13cmos5l-bandgap_top` | `layout/sg13cmos5l-bandgap_top/drc_report.json` | `clean`, 0 violations | `sg13cmos5l`, `sha256:5a43b8eb…` (#561 step-2 `klt 0.8.0` re-mint; all four cells share this one deck hash again — see the per-cell table under "LVS" below; #633 re-mint on the base-contact-repair GDS — still `clean`/0; #937 re-mint on the port-text GDS — still `clean`/0, with `8/25` now listed under `coverage.layers_in_stream_without_rules`, the curated deck having no rule on `Metal1.text`) |

Reproduce: `klt drc --check layout/sg13cmos5l-bandgap_top/drc_report.json`
(or `--rerun` for a full re-check).

### LVS — `mismatch`, four causes re-derived against the current report (#174 audit, refreshed after #244/#245 by #252)

> **#561 step 2 (2026-11-18):** the committed report is now the
> `klt 0.8.0` re-mint (17 findings / 15 error-severity). Devices and nets
> matched are identical to the `0.6.0` mint the cause narrative below was
> derived against (14/17 devices, 5/13 nets), so the four causes and their
> attribution carry over unchanged; where the prose below says "the report's
> 14 findings" it is quoting that 0.6.0-era mint, and the 0.8.0 comparer
> prints the same mismatch set as 6 `device.unmatched` + 9 `topology`
> errors + 2 `device.geometry_not_compared` warnings (the 0.6.0 mint's
> 9 `device.unmatched` + 2 `net.merged` + 2 `net.split` + 1 `topology`).

| Report | Status | Engine | nets | devices | pins |
| --- | --- | --- | --- | --- | --- |
| `layout/sg13cmos5l-bandgap_top/lvs_report.json` | **#937 (2026-12-21):** re-minted under the same pin on the port-text GDS — finding-for-finding identical to #907's mint (16/14, the same 9 + 2 + 2 + 1 errors and 2 warnings, devices 14/17, nets 5/13); only `environment.layout_sha256` moved, the curated deck reading nothing from `Metal1.text`. **#907 (2026-12-08):** `mismatch` (16 findings, 14 error-severity — re-minted under the same pin on the PDK-convention fold: 9 `device.unmatched` + 2 `net.merged` + 2 `net.split` + 1 `topology` error, 2 `device.geometry_not_compared` warnings; devices 14/17, nets 5/13 unchanged. The folded `R1`/`R2`/`RPU` now extract at `L = area/W` -- 642.6 / 82.3 / 1407.86 um, the curated deck's missing bend model, klayout-tools#9428 -- and drop out of candidate pairing with their straight-bar reference cards). Pre-#907: `mismatch` (17 findings, 15 error-severity — #561 step-2 `klt 0.8.0` re-mint, 2026-11-18; the `0.6.0` mint it retires read 14/14. Devices/nets matched are identical — 14/17 and 5/13 — so the mismatch set is unchanged; the 0.8.0 comparer reclassifies: 6 `device.unmatched` + 9 `topology` errors + 2 `device.geometry_not_compared` warnings, where the 0.6.0 mint printed 9 `device.unmatched` + 2 `net.merged` + 2 `net.split` + 1 `topology`. #633 re-minted it on the base-contact-repair GDS under the same pin: finding-for-finding identical — 17/15, the same 6+9+2, devices 14/17, nets 5/13 — the deck recognises the n-well and n+ tap but has no PNP device class) | `klayout` | layout=13, reference=13, matched=5 | layout=17, reference=20, matched=14 | layout=13, reference=0, matched=13 |

Reproduce: `klt lvs lvs_request.json` from `layout/sg13cmos5l-bandgap_top/`
(run against `lvs_reference.flatten()`'s own output — `python3
layout/lvs_reference.py` regenerates
`sg13cmos5l-bandgap_top.lvs_reference.spice` from
`design/sg13cmos5l/netlist/bandgap_top.spice` directly, without needing an
assembled GDS); `klt lvs --check lvs_report.json` verifies the committed
report against the current inputs without re-running the compare.

**Re-run and re-committed by issue #171 for two separate reasons; re-audited
by #174; then moved twice more by two in-repo layout fixes. This section
itemises the *current* 14-finding report** — not the pre-#171 51-finding one,
and no longer the 22-finding one #174 itself audited (see the ledger below).
Issue #171 fixed `layout/lvs_reference.py`'s `flatten()`
(shared by this cell and the SG13G2 `bandgap_top` above — see that cell's
own "LVS" section for the fix itself), which regenerated this cell's
`.lvs_reference.spice` too and, per this repo's own evidence-freshness gate,
required this report to be re-run and re-committed alongside it. Separately,
and independently of that fix, the `klt`/`sg13cmos5l` deck installed while
fixing #171 already differed from what the pre-#171 report recorded
(`provenance.deck.content_hash` and `klayout_version` both changed) — issue
#171 itself flagged that the resulting narrative below would need its own
re-audit rather than assuming the fix alone explained every count change;
issue #174 is that re-audit, which re-derived the four-cause table from the
then-current `lvs_report.json` (`category_counts: {"device.unmatched": 15,
"net.merged": 2, "net.split": 4, "topology": 1}` — summed to 22) rather than
carrying the old narrative forward.

**Then two in-repo layout fixes moved the counts again, and this section is
re-derived against them (#252).** Both landed *after* #174's write-up and
neither re-read this section, so the table and the four-cause split above it
went stale while still claiming to be current — the drift #252 corrects. The
ledger, every column read directly out of the committed `lvs_report.json` at
each commit:

| Report state | findings | `device.unmatched` | `net.merged` | `net.split` | `topology` | nets matched | devices matched |
| --- | --- | --- | --- | --- | --- | --- | --- |
| as #174 audited it (report state through `a19b60b`) | 22 | 15 | 2 | 4 | 1 | 2 of 15 | 8 of 17 |
| after #240's well taps (`c6998b0`, PR #244) | 15 | 9 | 2 | 3 | 1 | 5 of 14 | 14 of 17 |
| after #243's `e2` trunk fix (`b1d5425`, PR #245) | **14** | **9** | **2** | **2** | **1** | **5 of 13** | **14 of 17** |
| after #633's pnpMPA base-contact repair — **current until #907's re-mint** (the 0.8.0 comparer's shape: 17 findings / 15 error-severity = 6 `device.unmatched` + 9 `topology` + 2 `device.geometry_not_compared` warnings) | **17** (same mismatch set) | **6** | 0 | 0 | **9** | **5 of 13** | **14 of 17** |
| **#907 (2026-12-08) re-mint — current** (16 findings / 14 error-severity, read from the committed `lvs_report.json`: 9 `device.unmatched` + 2 `net.merged` + 2 `net.split` + 1 `topology`, plus 2 warning-severity findings) | **16** | **9** | 2 | 2 | **1** | **5 of 13** | **14 of 17** |

Neither step is a deck or engine drift: both are geometry changes in this
repo, and each re-minted this cell's own evidence against the toolchain of
its day. What they did, in the terms of the four causes below:

- **#240 drew the well taps** (one `draw_well_tap` island per shared MOS
  well, wired into `vdd`; one explicit `nSD` ring over every pnpMPA base
  ring — see "ERC supply spec" below). That closed the open half of Cause 4
  in this repo's own geometry: all six `pfet` `device.unmatched` findings
  disappeared (devices matched 8 → 14, i.e. **every** `nfet` and `pfet` now
  pairs), and so did the two `net.split` entries Cause 4 owned (`$29`, the
  anonymous well net, and `vdd` itself). 22 → 15.
- **The same current deck simultaneously surfaced one pre-existing layout
  defect** the older deck had absorbed — `bandgap_core`'s `R2` `e2` drop
  landed disjoint from the Q2 emitter trunk, so `e2` extracted as two
  islands and appeared as a *second* `e2` `net.split` entry. Verified
  byte-identical on the pre-#240 GDS, i.e. not caused by #240, and filed as
  #243. That is why `net.split` went 4 → 3 rather than 4 → 2.
- **#243 then fixed that defect** (the Q2 emitter trunk's `route_h` span now
  reaches `R2`'s real drop x). `net_count` 14 → 13 — exactly one `e2` net —
  and the duplicate `net.split` entry is gone. 15 → **14**.
- **#633 drew the pnpMPA base-ring contacts.** The pinned deck recognises
  n-wells and taps, but its `EXTRACTION_DECK.bipolars` is empty. The three
  schematic PNPs still have no layout device to pair with. The regenerated
  top LVS report had the same 17 findings, including 15 errors (pre-#907;
  the #907 re-mint reads 16 findings, including 14 errors).

**Cause 1 — no bipolar device class (`klayout-tools#1242`) — still fully
open, unchanged.** The three bipolar instances the composed netlist declares
(`X1_Q1`, `X1_Q2` — the 8-parallel-unit `Q2` collapses to one reference
device line via SPICE's `M=` multiplier, per DR-0005's own convention — and
`X1_Q3`) are reference-only `device.unmatched`, class `PNPMPA`. Permanently
declined: the same `CustomBJTExtractor` gap already documented for the
SG13G2 side and for this cell's own three leaves, on literally the same
source file. This cause owns **4 of the report's 14 findings** — those 3,
plus the single `topology` entry attributed to it by inference below.

**Cause 2 — no resistor recognition (`klayout-tools#1415`) — partially
resolved, by upstream deck drift, not by any code change in this repo.**
The three resistor instances (`X1_R1`, `X1_R2` from `bandgap_core`, `X3_RPU`
from `bandgap_startup`) are still `device.unmatched` — but the original
cause name, "no resistor recognition", is no longer fully accurate. This
cell's own committed `extract_report.json` records three real `rppd`/`rhigh`
device records with concrete terminal nets and an `r_ohm` value — `$15`
(`in_p|sns2`–`e2`, 11.06 kΩ), `$16` (`vref`–`e3`, 84.11 kΩ) and `$17`
(`vdd`–`det`, 1.919 MΩ) — where the deck
previously extracted no resistor devices at all here and instead absorbed
each resistor's `GatPoly` body into ordinary interconnect (the "unmodelled
body shorts its own terminals" half of this cause's original name). Those
three newly-recognised layout-side devices are exactly the three `rppd`/
`rhigh`-class `device.unmatched` entries with `side: "layout"` in the
current report, alongside the three reference-side `RPPD`/`RHIGH` ones.
`NetlistComparer` pairs device classes case-insensitively (see
`layout/lvs_reference.py`'s own design comment on this exact point), so the
`rppd`/`RPPD` case difference is not what keeps them apart — what still
blocks the match is that these three resistors' surrounding *net*
environment does not yet correspond either (see the `net.merged`/
`net.split` findings below). Cause 2's "recognised as a device at all" half
is fixed upstream; its "pairs against the reference" half is not — and with
Causes 3 and 4 both attributing nothing now, this cause owns **10 of the
report's 14 findings** (6 `device.unmatched` + all 4 net findings).

**Cause 3 — no HV MOS flavour (`klayout-tools#1416`) — closed upstream; the
extraction/model-binding gap this cause named no longer exists, and it
attributes none of this report's 14 findings.** `klayout-tools#1416` is
**closed as completed** (2026-08-26), fixed by merged PR
`klayout-tools#1428` ("feat(decks): add sg13cmos5l HV (ThickGateOx) MOS
flavour"), and the deck that produced this very report
(`content_hash sha256:5a43b8eb…` at the `klt 0.8.0` pin it is committed
under today, #561 step 2 — `sha256:1912f174…` at #252 and
`sha256:5b5309ec…` when #174 audited it, deck bumps in between) carries that
fix: `decks/
sg13cmos5l.py` declares a one-entry `mos_flavours=(MOSFlavour(marker=(44,
0), flavour="hv", …),)` citing `mos_extraction.lvs`'s own `sg13_hv_nmos`/
`sg13_hv_pmos` extractors. Re-verified against the deck source for #252
rather than inferred from the issue state, and this cell's own **committed**
`extract_report.json` (re-minted by #243 against that same deck)
records `voltage_domain_warnings: []` — the `44/0` entry it used to carry is
gone from the evidence, not merely from a scratch re-run — and, as of #252's
re-derivation, from **all four** cells' committed extract reports (see
"Committed `extract_report.json`/`drc_report.json`: all four now record
`voltage_domain_warnings: []`" below).

*(An earlier draft of this section asserted the opposite — `mos_flavours=()`
"still fully open, unchanged" — citing `klt deck info --deck sg13cmos5l`.
That command does not expose `mos_flavours` at all, only `content_hash`/
`device_classes`/`released`, so it could not have verified this field either
way. The deck source plus a live `klt extract` re-run are what settle it.)*

**Closing this cause changes no count in the committed report, and that is
by upstream design, not a coincidence.** A flavoured transistor is extracted
under the deck's *ordinary* `nfet_class`/`pfet_class` and tagged with a
KLayout device *property*, not given a distinct class — `extract.py`'s own
comment on the per-flavour pass: "leaving `devices[].class` and
`device_counts` unaffected by flavour". The flavour selects the HV model
only under `--pdk` model binding, which `klt lvs` does not use here. The
committed `extract_report.json` confirms it: `device_counts` is still
`{nfet: 6, pfet: 8, rhigh: 1, rppd: 2}`, and the reference netlist
independently maps `sg13_hv_pmos`/`sg13_hv_nmos` onto `pfet`/`nfet` for the
same reason. **The six `pfet` `device.unmatched` findings this cause was once
credited with (`X1_M1`/`X1_M2`/`X1_M3` from `bandgap_core`,
`X2_MP3`/`X2_MP4`/`X2_MTAIL` from `bandgap_amp`) were never attributable to
Cause 3 — and are now gone from the report entirely.** #174 re-attributed
them to Cause 4 (every layout-side `pfet` body was then an anonymous well net
where the reference says `vdd`); #240's drawn well taps then removed them by
fixing exactly that. All eight `pfet` and all six `nfet` now pair —
`counts.devices.matched: 14` of 17 — and the only unmatched **layout**-side
devices left are Cause 2's three resistors.

**What has *not* closed is a narrower, differently-scoped residue that
`#1416` never claimed.** `klt drc`'s `coverage.voltage_domain_warnings`
still reports the `44/0` marker on the current deck — re-run live for #174
against `sg13cmos5l-bandgap_core.gds`, one entry, `status: clean`, and still
present, re-read for #252, in all four cells' committed
`drc_report.json` files — because the curated deck's DRC rules still apply the
general-case thresholds to geometry regardless of `ThickGateOx` (the
channel-length-specific `Gat.a1`/`Gat.a2` `GatPoly`-width rules that do read
it are not transcribed). That committed entry's own text now says so
explicitly: "Issue #1416 added the HV MOSFlavour entry to
`EXTRACTION_DECK.mos_flavours`, so a transistor drawn inside this marker now
recognises and binds correctly … what remains unmodelled is this curated
deck's DRC rules". That is a DRC rule-coverage gap, not the
extraction/model-binding gap this cause named, and it contributes nothing to
`lvs_report.json`.

**Cause 4 — no well/substrate tap (`klayout-tools#1414`) — now closed on
*both* sides of the line, and it attributes zero findings.** #174 found this
cause half-resolved (`nfet` bodies) and half merely reclassified (`pfet`
bodies); #240's drawn well taps closed the open half. Both halves, verified
directly against this cell's own currently-committed
`extract_report.json`/`lvs_report.json` rather than assumed from the counts
alone:

- **All six `nfet` bodies resolve to a real net, by composition.** Every
  `nfet`'s body terminal reads `vss` — an actual, already-existing net — not
  the deck-synthesized `vsubs` placeholder that `bandgap_amp`'s and
  `bandgap_startup`'s own *standalone* leaf-level extractions still report
  (`bandgap_amp` 4 ×, `bandgap_startup` 2 ×, re-confirmed from their
  committed extract reports; see "SG13CMOS5L: LVS" below; since #1002
  `bandgap_amp` draws its own substrate tap and reads `vss`). This is
  the same composition effect the SG13G2 side's own Cause A documents for
  its resistor bulk terminals: once assembled, the whole layout's substrate
  is one physically continuous node, and some leaf's own tap — not this
  particular `nfet`'s own standalone leaf — ties these bodies to the real
  `vss` rail. This half of Cause 4 is a genuine, if incidental, resolution
  from composition, and it is what lets all six `nfet`s pair: none of them
  appears in the 9 `device.unmatched` findings, and they are 6 of the 14
  devices `counts.devices.matched` reports.
- **All eight `pfet` bodies now resolve to `vdd`, through geometry this repo
  draws.** This is the change since #174, and it is a real fix, not a
  reclassification: #240 drew one `draw_well_tap` island per shared MOS well
  and wired it into `vdd` (PR #244), so the committed `extract_report.json`
  shows every `pfet`'s body terminal reading `vdd` where #174 found two
  unnamed, deck-synthesized well nets (`$36` for five instances — `$10`–`$14`
  — and `$29` for three — `$7`–`$9`, the net that also appears as one of that
  report's `net.split` entries), and `unbiased_pmos_body_nets` — the
  underlying `klt extract` warning that listed all 8 entries then — is now
  `[]`. All eight `pfet` consequently pair: those 6 vanished
  `device.unmatched` entries (`$7`–`$9` and `$12`–`$14`), plus the 2
  `net.split` entries discussed below, are the 8 findings Cause 4 shed on the
  way from 22 to 14.

Net effect: Cause 4 no longer attributes any finding in this cell. That is a
stronger statement than the one #174 could make — it is not that
`device.body_unverified` stopped firing (`klt lvs` emits that narrower
diagnostic only when a device otherwise pairs cleanly and the body terminal
is the sole divergence, so its absence proved nothing on its own), but that
every MOS body in this assembly now ties to the rail its reference says it
should, and every MOS device pairs.

**Both sides of the line are now closed for this cell.** The upstream tracker
and this design's own geometry are two different statements, and this section
once conflated them. `klayout-tools#1414` is **closed as completed**
(2026-08-26) and the current deck declares the tap layers it asked for —
`tap_nplus=(7, 0)` (`nSD`) and `tap_pplus=(14, 0)` (`pSD`), with `tap=None`
retained deliberately because cmos5l has no dedicated tap mask. What #174
found still missing was on *this* side: these layouts drew no `nSD`-covered
`Activ` inside `NWell`, so there was no well tie for that derivation to find.
Issue #240 drew it (plus an explicit `nSD` ring over every pnpMPA base ring),
which is what makes the derivation fire and the `pfet` bodies resolve. The
substrate side needs no equivalent change *here*: this assembly already picks
up a `pSD`-covered `Activ` tie from `bandgap_core`'s own p+ geometry, which is
the first bullet above. The leaf cells extracted standalone are a different
matter — see "SG13CMOS5L: LVS" below.

**The remaining four net findings (2 `net.merged`, 2 `net.split`) are
downstream of Cause 2, not a fifth, independent cause.**
`net.merged` (`E2`, `E3` — `bandgap_core`'s own internal sense-node
reference names) and `net.split` (`e2`, `e3` — the same two nets, from the
layout side's own perspective) are the reference/layout mirror-image report
of one and the same not-yet-corresponding pair: the now-recognised-but-
still-unpaired `rppd` resistors from Cause 2 sit directly on these nets
(`$15` on `in_p|sns2`/`e2`, `$16` on `vref`/`e3` in the committed extract
report), so their net environment reports as merged from one side and split
from the other for the identical underlying gap. The two further `net.split`
entries #174 recorded are **gone**, each for its own reason: `$29` (the
then-anonymous `pfet` body net) and `vdd` itself both resolved when #240
drew the well taps, and the duplicate `e2` entry the current deck briefly
surfaced was #243's `e2`-island defect, now fixed. `counts.nets.matched` is
correspondingly 2 of 15 → **5 of 13**. The
single `topology` finding (`side: "reference"`, no class named) is
**inferred, not verified**: the same finding recurs, unattributed, in every
leaf cell's own standalone report alongside its `PNPMPA` gap and nothing
else unmapped, so Cause 1 is the most plausible attribution here too, the
same inference the SG13G2 `bandgap_top` section above draws for its own
analogous finding. None of these five is a new, unattributed defect.

**Reconciled against `category_counts`**: `device.unmatched: 9` (3 `PNPMPA`,
reference-only, Cause 1; 2 `RPPD` + 1 `RHIGH` reference-only **and** 3
`rppd`/`rhigh` layout-only — `$15`/`$16`/`$17` — both sides of Cause 2) +
`net.merged: 2` + `net.split: 2` (Cause 2) + `topology: 1` (inferred, Cause
1) = **14**, matching the committed report exactly. Per cause: **Cause 1
attributes 4** (3 `PNPMPA` + the inferred `topology`), **Cause 2 attributes
10** (6 resistor `device.unmatched` + the 4 net findings), and **Causes 3 and
4 attribute zero**. Cause 3 never affected these counts at all — by its
upstream fix's own design it does not touch `devices[].class` (see Cause 3
above). Cause 4's zero is newer and different in kind: it *did* own 8 of the
22 findings #174 audited (6 `pfet` `device.unmatched`, plus the `$29` and
`vdd` `net.split` entries), and #240's taps removed every one of them.

`status: "mismatch"` is reported honestly, per `CLAUDE.md`'s "Verification
is the product" — no reference device was dropped and no net was renamed to
manufacture a `match`. The residue is Causes 1 and 2 only. The committed
`lvs_report.json` is the #561 step-2 re-mint: deck `sg13cmos5l`
`content_hash sha256:5a43b8eb…` on `klayout 0.30.13` / `klt 0.8.0`
(2026-11-18), retiring the `sha256:1912f174…` / `klt 0.6.0` mint quoted
here by #252 — same mismatch set (identical devices/nets matched), see the
dated note under the four-causes table; both this assembly's
GDS and `bandgap_core`'s changed since #174 (#240's taps, #243's `e2` trunk
fix), and every affected report was re-minted alongside them, so
`environment.layout_sha256`/`reference_sha256` are current and the report is
not re-run again here. #252 changed only this narration, not one byte of
evidence.

**Committed `extract_report.json`/`drc_report.json`: all four now record
`voltage_domain_warnings: []`; `bandgap_startup` is the one still on an older
deck hash.** Issue #171 re-ran and re-committed only the `lvs_report.json`
files, which left every cell's `extract_report.json` and `drc_report.json` on
the *pre*-#1428 deck. Issue #173's resistor fold regenerated the three cells
it touched (`bandgap_core`, `bandgap_startup` and this assembly), which is
what #174 recorded as "three of four current, `bandgap_amp` is not" —
`bandgap_amp` has no resistor, so #173 skipped it. #240's well taps then
changed `bandgap_core`'s, `bandgap_amp`'s and this assembly's GDS and
re-minted all of their reports, and #243 re-minted `bandgap_core`'s and this
assembly's again, so the laggard has changed hands. Read per file from the
committed reports for #252 rather than carried forward:

| Cell | `extract`/`drc` deck `content_hash` | engine / `klt` | `voltage_domain_warnings` (extract) |
| --- | --- | --- | --- |
| `sg13cmos5l-bandgap_core` | `sha256:5a43b8eb…` | `0.30.13` / `0.8.0` | `[]` |
| `sg13cmos5l-bandgap_amp` | `sha256:5a43b8eb…` | `0.30.13` / `0.8.0` | `[]` |
| `sg13cmos5l-bandgap_startup` | `sha256:5a43b8eb…` | `0.30.13` / `0.8.0` | `[]` |
| `sg13cmos5l-bandgap_top` | `sha256:5a43b8eb…` | `0.30.13` / `0.8.0` | `[]` |

(The #252-era rows this table replaced — `1912f174…` on `0.6.0`/`0.5.0+g…`
for core/amp/top, `5b5309ec…` on `0.3.0` for startup — were the mixed-build
state #561 step 2 retired: the 2026-11-18 re-mint put all four cells on one
deck hash and one `klt` build again, and `bandgap_startup`'s long-standing
"refreshing it is a follow-up" laggard status closed with it. The
`voltage_domain_warnings` residue below is unchanged by the re-mint.)

So the `44/0` entry is gone from **every** cell's committed extract evidence —
`bandgap_amp` included, which is the one #174 still had carrying it — while
`klt drc`'s separate `coverage.voltage_domain_warnings` still reports one
entry on all four, exactly the DRC rule-coverage residue Cause 3 above
describes. `bandgap_startup` draws no well and was untouched by #240/#243,
which is why it alone still records the pre-#240 deck hash; nothing in this
section's counts depends on it, and refreshing it is a follow-up in its own
right (it changes committed evidence bytes beyond this section's
narrative-correction scope), not something assumed here. Every extraction
fact quoted in this section — `voltage_domain_warnings`, MOS body nets,
`unbiased_pmos_body_nets`, `device_counts` — is read from those committed
reports.

**`unmodelled_poly` entries, same already-filed gap.** This assembly's
own poly risers (20 `unmodelled_poly` entries in the committed
`extract_report.json`) read
exactly like every leaf cell's own `poly_underpass()`/gate-tap poly already
does — an intentional poly wire with no resistor-marker geometry reads as an
unmodelled resistor body to this deck. Same already-filed
[klayout-tools#1425](https://github.com/2AMLogic/klayout-tools/issues/1425),
not a new gap.

### LVS — PDK runset (`klayout-runset`) on `bandgap_top`: `mismatch`, no MOS or HBT recognized (issue #352)

| Report | Status | Engine | nets | devices | pins |
| --- | --- | --- | --- | --- | --- |
| `layout/bandgap_top/lvs_report.json` | `mismatch` | `klayout` (curated deck) | — | — | — |
| `layout/bandgap_top/lvs_report.runset.json` | `mismatch` (#561 step-2 `klt 0.8.0` mint: 808 findings / 808 error-severity; current counts in the note below — the retired `0.9.3.dev663` mint read 808/552: identical findings and device/net counts, the newer build's comparer reclassifies severity) | `klayout-runset` | layout=253, reference=22, matched=1 | layout=257, reference=33, matched=2 | layout=253, reference=3, matched=0 |

**Current mint (#947, 2026-12-26):** `klt 0.10.9` (record 0018), KLayout
application 0.30.12, the same runset file: `mismatch`, 808 findings /
**552 error-severity**, with the same net, device and pin counts. The 808/808
figure in the table and the tool versions below describe the retired
`0.8.0`-era mint and the original #352 run.

The runset report is the one T1 items 4 and 11 (LVS half) now cite; the
curated-deck report is kept alongside it, unchanged. Both are `mismatch`, so
both items stay unmet.

- **Runset**: IHP-Open-PDK `v0.3.0` (`sim/pdk.json`),
  `libs.tech/klayout/tech/lvs/sg13g2.lvs`, sha256
  `e01bcb1ec5858e8069bade8f7fd7ec28c1026fc2fd0590e8f611d3398a5bbbd7`
  (recorded as `provenance.runset.content_hash`; the file is unmodified).
- **Tools**: `klt 0.7.1.dev1743+g7ee09483b748` (the CI pin in
  `.github/workflows/hygiene.yml` moved to this rev; the previous pin, `3a75c3ae`,
  has no `klayout-runset` engine), KLayout application 0.30.3. The runset needs
  KLayout 0.30.2+; the host's `klayout` is 0.28.16 and dies in the runset on
  `Netlist#purge_devices`, so the run used a 0.30.3 application unpacked
  into a scratch directory (`KLT_KLAYOUT_BINARY`), not installed.
  Filed upstream: 2AMLogic/klayout-tools#3752.
- **Reference**: the runset reads its own SPICE dialect, so
  `layout/bandgap_top/bandgap_top.lvs_reference.runset.spice` is generated by
  `layout/lvs_reference.py` (pdk `sg13g2-runset`) from the same
  `design/netlist/bandgap_top.spice` as the curated reference: the top wrapped in
  `.subckt bandgap_top`, `sg13_hv_pmos`/`sg13_hv_nmos` kept with `w`/`l`/`ng`/`m`,
  `npn13G2` with the PDK testcases' `le=900n we=70n m=<Nx>`, and 3-node
  `R a b sub rppd|rhigh` cards. The runset rejects `layout.deck` and
  `reference.device_bulk`, so `lvs_request.runset.json` omits both.
- **Reproduce**: from a scratch directory (the runset writes
  `bandgap_top_extracted.cir` into its cwd),
  `klt lvs <repo>/layout/bandgap_top/lvs_request.runset.json --deck-file
  <PDK>/libs.tech/klayout/tech/lvs/sg13g2.lvs --format json`.

**Findings (what the runset extracts from this layout).** Layout side:
256 `rppd` and 1 `rhigh`, and nothing else. No `sg13_hv_pmos`, `sg13_hv_nmos`
or `npn13G2` is recognized (`coverage.declared_not_recognized` lists
`npn13G2`), against 8, 6 and 3 in the reference. Every one of the 8 PMOS, 6 NMOS
and 3 HBT is therefore `device.unmatched` on the reference side, and the 253
layout pins (net labels) have no reference counterpart. This repo's MOS and HBT
are simplified footprints drawn for the curated deck (`layout/common.py`
`draw_hv_mos`, `draw_npn13g2`); the runset probably needs PDK marker layers they
do not carry. The 5 paired `rppd` devices that fail to compare differ on a
property that prints identically on both sides (`w=2 l=3.43 ps=0 b=0 m=1`). Not
root-caused here; fixing the layout is out of scope for #352 and is a follow-up.
This is a true negative: it shows the T1 item 4 gap is the layout's device
drawing, not the curated deck's lack of bipolar recognition alone.

### LVS — PDK runset (`klayout-runset`) on `sg13cmos5l-bandgap_top`: the three ports pair; `mismatch` on three independent causes (issue #937)

The same route as the section above, on this port's own top, for the reason
it exists there: the curated `sg13cmos5l` deck declares no `pnpMPA` class.
This section's first PDK-runset compare of the CMOS5L top was run for
#937, which added the three `Metal1.text` (8/25) port texts the runset
needs (klayout-tools#9438) — until then the runset extracted the top with
zero pins.

| Report | Status | Engine | nets | devices | pins |
| --- | --- | --- | --- | --- | --- |
| `layout/sg13cmos5l-bandgap_top/lvs_report.json` | `mismatch` (curated deck; 16 findings / 14 error-severity) | `klayout` | — | — | — |
| `layout/sg13cmos5l-bandgap_top/lvs_report.runset.json` | `mismatch` (21 findings / 21 error-severity: 9 `device.unmatched` + 12 `net.unmatched`; before #937's texts the same compare read 24/21 with `counts.pins` 0/3/0) | `klayout-runset` | layout=13, reference=15, matched=5 | layout=17, reference=20, matched=14 | **layout=3, reference=3, matched=3** |

- **Runset**: IHP-Open-PDK `f7bca32694fe` (`sim/pdk-sg13cmos5l.json`),
  `ihp-sg13cmos5l/libs.tech/klayout/tech/lvs/sg13cmos5l.lvs`, sha256
  `0d91cb6e4c4aba974ffb07175614c183faab1cb8c6b7fab483e38d3cfcb5df5c`
  (`provenance.runset.content_hash`; asserted by `--expect-deck-hash`, the
  file is unmodified). The runset reads net names from `metal1_text =
  labels(8, 25)` and never joins `metal1_pin` (8/2) to a net.
- **Tools**: `klt 0.10.9` (PyPI, `uvx --from "klayout-tools==0.10.9" klt` —
  since #947 also the evidence pin for the rest of this section's reports,
  record 0018; at #937 it was ahead of the then-current `0.8.0` pin:
  0.10.9 is the release the sibling port adopted for this same fix
  (`2AMLogic/sg13cmos5l-bandgap` #36, which verified it carries the
  native-card conversion for `sg13cmos5l.lvs`, klayout-tools#9448, and the
  zero-pin disclosure of klayout-tools#9456/#9438)), KLayout application
  0.30.12 (pip module 0.30.14). The runset's own strict-port mode was on
  (`provenance.runset.strict_top_port_mode: true`).
- **Reference**: `sg13cmos5l-bandgap_top.lvs_reference.runset.spice`,
  generated by `layout/lvs_reference.py` (`pdk="sg13cmos5l-runset"`) from
  `design/sg13cmos5l/netlist/bandgap_top.spice`: the same flattened card
  list as the curated reference, each card in the runset's dialect (MOS
  with `w`/`l`/`ng`/`m`, `pnpMPA` with `a`/`p`/`m` in metres, resistors as
  3-terminal `R a b sub` cards carrying `w`/`l`/`m`/`b`/`ps` verbatim),
  wrapped in `.subckt sg13cmos5l_bandgap_top vdd vss vref`.
- **Reproduce**: from `layout/sg13cmos5l-bandgap_top/`,
  `klt lvs lvs_request.runset.json --deck-file "$PDK_ROOT/ihp-sg13cmos5l/libs.tech/klayout/tech/lvs/sg13cmos5l.lvs" --expect-deck-hash sha256:0d91cb6e… --format json -o lvs_report.runset.json`
  (exit 3), then `klt lvs --check lvs_report.runset.json` (exit 0: the
  report records no timestamp and re-mints byte-identically). The complete
  before/after record, its negative control and the attribution below are
  `measurements/2026-12-top-port-texts/` (`README.md`,
  `compare_streams.py`, `run_runset_lvs.sh` and the committed reports).

**What the texts fixed.** Under the runset the top now extracts as
`.SUBCKT sg13cmos5l_bandgap_top vdd vref vss`, and the three pins pair with
the reference's ports: `counts.pins` 0/3/0 -> 3/3/3, the three
`pin.unmatched` warnings and the zero-pin disclosure are gone. Against a
reference with every independent cause below removed, the compare is
clean except for the ports, and the strict-port check then says exactly
what it exists to say: the before stream fails with three
`port.name_mismatch` errors (`Port mismatch '$19' vs. 'VDD'`, `'$16' vs.
'VREF'`, `'$1' vs. 'VSS'`) after every device (17/17) and net (13/13)
pairs, and the after stream reaches **`match`**, 3 of 3 pins
(`measurements/2026-12-top-port-texts/lvs_{before,after}.diag.json`).

**What remains, and why it is not #937's** — three causes that predate the
texts and read identically on both streams (the runset's
`compare && flag_missing_ports` short-circuits, so no `port.name_mismatch`
appears in the committed report either):

1. **No `pnpMPA` is extracted from this layout** (0 against 3 in the
   reference). The runset's marker is the hole in the collector ring's p+
   with `nsd_drw` excluded (`bjt_derivations.lvs`, `pnp_exclude`), and the
   base the n+ left inside it; `draw_pnpmpa`'s explicit `nSD` (7/0) base
   ring — added by #240 so the *curated* deck sees a well tap — removes the
   base from its own marker. Probe: erasing the 40 nSD walls of the ten
   base rings from a copy of the stream makes the census read `pnpMPA 3`.
2. **The poly-resistor cards are not what the runset measures.** It
   compares `w l ps b m` exactly and reads `R1 l=38 ps=0.44`, `R2 l=12.05`,
   `RPU l=42.535 ps=0.54` against cards stating `38.028/0.408`, `12.048`
   and `42.657/0.412`: the drawn fold follows the PDK convention with the
   gap #573 put on the 5 nm grid, and the cards predate it. `R1`/`R2` are
   `device.unmatched` throughout.
3. **The resistor body terminal.** The schematic puts the three bodies on
   `sub!`, a local net of each leaf; the layout draws them on the
   substrate, which the pnpMPA collector rings bring out as `vss`. Stating
   that tie in the request pairs exactly one more device (`RPU`).

Each is a layout/schematic decision with its own record to write, not a
label; none was touched here, and `status: "mismatch"` is reported as the
runset gave it.

**Re-mint on the redrawn layout (#1002).** `lvs_report.runset.json` is now
minted (same `klt 0.10.9` and runset) on the GDS that draws the compensated
amplifier: `mismatch`, 18 findings / 18 error-severity (7 `device.unmatched` +
11 `net.unmatched`), devices 18 matched of 20 layout / 23 reference, nets
5/14, pins 3/3. Every MOS, `RB` and `RPU` pair. The unmatched devices are the
three `pnpMPA` (cause 1) and `R1`/`R2` on both sides (cause 2). The table and causes above are the #937-era record
against the previous amplifier.

**Re-mint on the on-grid cards (#1020).** `R1`/`R2`/`RPU` are restated as
the fold this layout draws (`38u`/`0.44u`, `12.05u`/`0.4u`,
`42.535u`/`0.54u`), which removes cause 2. `lvs_report.runset.json` (same
`klt 0.10.9` and runset, GDS unchanged) is now `mismatch`, 8 findings / 8
error-severity (3 `device.unmatched`, all `pnpMPA`, + 5 `net.unmatched`),
devices 20 matched of 20 layout / 23 reference, nets 9/14, pins 3/3.
Restating these cards does not clear the `$25` / `NB` net finding, which has a
separate cause: the reference states `RB` as a straight bar (`l=1000u b=0`)
while the runset reads its fold (`l=22.325u b=41 ps=0.44u`). `RB` still counts
as a matched device (see "`NB` has its own cause" below). Changing only those
three parameters in a diagnostic copy of the current reference removes just the
`NB` finding (8 to 7 findings, matched nets 9/14 to 10/14). The curated
reference reference now carries `RPU` as `L=1411.4U` (the card's model length,
1411.374 um, to 0.1 um); the two curated reports were re-minted with
unchanged verdicts, and `RPU`'s tolerated delta on the top moves 0.090 % to
0.097 % (tolerance 0.2 %). The paragraph below is the #1002 state.

**`NB` has its own cause: `RB`'s fold.** The net findings do not all come
from the `pnpMPA` and `R1`/`R2`. The runset reads the folded `RB` as
`l=22.325u b=41 ps=0.44u` (leg geometry), while the reference card states the
straight bar, `l=1000u b=0`. The native cross-reference grades that pair
`MatchWithWarning`, which `klt` 0.10.9 counts as a matched device
([klayout-tools#10564](https://github.com/2AMLogic/klayout-tools/issues/10564)),
so only net `$25` / `NB` reports it. Changing only those three parameters in
a diagnostic copy of the reference removes the `NB` finding (18 to 17
findings, matched nets 5/14 to 6/14). This is a different quantity from the
curated deck's effective length, `L=998.241351U`, which the curated LVS
compares with the card's 1000u.

### ERC supply spec — structural power delivery (T1 item 11, issue #225)

`erc-supply-spec.json` (this directory) declares `vdd` and `vss` as
`nets[]` entries with `"kind": "supply"` over this cell's real routing
stack — `GatPoly` (5/0, the `role: "gate"` stackup base with
`active_layer` Activ 1/0 so the poly-resistor bodies stay out of `gates[]`)
and `Metal1` (8/0, `label_layer` 8/2 — the curated `sg13cmos5l` deck's own
net-name layer), bridged by `Cont` (6/0). Every layer number is read from
the CMOS5L technology's own `.lyp` (see "SG13CMOS5L layer numbers" below),
cross-checked against the curated deck — not copied from another PDK's
spec. The spec's own `_comment` block justifies each field inline; the
worked example it follows is `gf180-drone-fc`'s
`layout/digital/erc-supply-spec.json`.

Reproduce (from the repo root):

```
klt erc layout/sg13cmos5l-bandgap_top/sg13cmos5l-bandgap_top.gds \
  layout/sg13cmos5l-bandgap_top/erc-supply-spec.json --deck sg13cmos5l --format json
```

`--deck sg13cmos5l` is required (record 0018): without it `klt` 0.10.9
cannot measure the isolation layers and reports `erc.supply_short` as
`inapplicable` (`substrate_isolation_undecidable`). With it,
`erc.supply_short` and `erc.supply_short.substrate` are both checked, with no
findings and no inapplicable connectivity check. The deck also stops
conducting through the poly-resistor bodies, so `gates[]` net names differ
from earlier reports (`e2,in_p,sns2` is now `in_p,sns2`; `det,vdd` is now
`det`). The history below describes the deck-less runs.

Committed verdict (`erc_report.json`, re-run by issue #243 against a newer
`klt 0.6.0`/`klayout 0.30.10` after that issue's `e2`-routing fix changed
this cell's own GDS — same `--check` freshness gate every other regenerated
report here follows; originally run by issue #233 on `klt
0.5.0+g32f69f811682`/`klayout 0.30.12`, pinned to the upstream `main` commit
carrying the four tie fixes since no numbered release past v0.5.0 was tagged
at the time; and re-minted under the `klt 0.8.0` pin by #561 step 2,
2026-11-18 — verdict unchanged in kind: `status`/`erc_status` both still
`violations`, the same 10 `erc.missing_tie` findings, supply-island counts
identical; and re-minted again by #633, 2026-11-21, under the same pin
after its base-contact repair regenerated this cell's GDS *and* the
spec's `_comment` (the corrected tie narrative below) — verdict still
unchanged in kind: `violations`/`violations`, the same 10 `erc.missing_tie`
findings, supply-island counts identical; and re-minted by #937, 2026-12-21,
under the same pin on the port-text GDS — verdict unchanged in kind:
`violations`/`violations`, the same 10 `erc.missing_tie` findings, the same
coverage, `8/25` joining `erc_coverage.layers_in_stream_without_declaration`
since the spec's `label_layer` is 8/2): the supply-island half of the
verdict is unchanged and clean —
`erc.net_connectivity:["vdd"]` and `["vss"]` are both in
`erc_coverage.checked` with **zero** findings naming either supply (each
resolves to exactly one electrical island: no `erc.unconnected_net`, no
`erc.supply_short`), and `gates[]`/`coverage` are byte-identical to the
pre-tie #234 report — `klt erc`'s tie extraction is isolated from the
primary connectivity graph (klayout-tools#2186), so declaring `ties[]`
cannot perturb anything but `erc.missing_tie`. What changed with #233's
tie declaration is `erc.missing_tie` itself: it moved from
`erc_coverage.inapplicable` (`no_ties_declared`) to
`erc_coverage.checked`, and it now reports **10 findings** (issue #233's
original declaration run reported 12 — one per physically distinct
`NWell` island; issue #240's drawn taps since cleared the two MOS wells,
leaving the ten pnpMPA wells below) — so `erc_status` and the report's
overall `status` read `"violations"` (`klt erc` exits 3). The antenna half
of the roll-up is unchanged (`--pdk` deliberately omitted; only `sky130`
has a ratio table) — per the ladder's item 11 text, an antenna verdict
"is a real defect, but it is not this item's subject"; `erc_status`
(klayout-tools#2179) is the connectivity roll-up the item does grade.

**`erc.missing_tie` is checked, and its findings are the verdict of
record — kept, not tuned away (issue #233's own acceptance criterion,
carried through #240's resolution).** The spec declares the n-well tie
exactly the way klt's curated `sg13cmos5l` deck derives `tap_nplus`
(klayout-tools#1273): `nSD`-covered (7/0) `Activ` (1/0) inside `NWell`
(31/0), wired through `Cont` to `Metal1`, expected to reach `vdd`
(`tap_layer` narrowed by `tap_requires`, the same boolean-implant shape
the upstream docs use — a bare `tap_layer` is the unfalsifiable form the
degenerate-tie rule (klayout-tools#2199) rejects). Issue #233's original
run reported 12 findings — every well failed with *no tap drawn at all*
(`Activ ∩ nSD ∩ NWell = ∅` on the then-committed GDS). Issue #240
resolved the two MOS wells geometrically and drew the pnpMPA marker
rings; issue #633 then drew the contacts those rings were missing (the
second population's finding is *both* wrong-net and, until #633,
no-drawn-contact — see its bullet). The committed
report now reads **10 findings**, all one class:

- **2 floating MOS wells — FIXED** (`draw_well_tap`,
  `layout/common_sg13cmos5l.py`): each shared well now carries a real
  nSD-covered `Activ` tap island contacted up to `Metal1` and wired into
  the `vdd` rail (bandgap_core's between M1/M2, bandgap_amp's in the
  MP4↔MP3 gap). Both wells pass the tie, and `klt extract`'s
  `unbiased_pmos_body_nets` warning list is now empty on every cell —
  the PMOS bodies extract to `vdd` through the drawn tap (the LVS
  consequence is recorded in each cell's own section below: same four
  documented causes, strictly smaller finding counts).
- **10 pnpMPA wells — tie now physically drawn (#633), findings
  structurally unresolvable on this `klt`**: this one took two issues,
  and the first fixed only half of it. #240 drew the explicit `nSD` ring
  over each n+ base ring (the one deviation from the PDK PCell's own mask
  set #240's issue text sanctions) — which made the tap *region* visible
  to marker-keyed derivations, but **no physical tie existed as drawn**:
  the 0.29 µm ring wall was 0.01 µm below `cont_array`'s single-cut
  minimum (`Cnt_a + 2·Cnt_c` = 0.30 µm), so its fit guard silently drew
  zero contacts and the base `Activ` ring never touched its `Metal1`
  ring. #633's census measured exactly that on the pre-fix stream (0
  cuts on the nSD-marked base ring of all 10 wells; the ten
  `erc.missing_tie` findings were correct on both counts — the
  `net: "vdd"` declaration names the wrong net for this population
  *and* no drawn contact sat under the tie boolean). **#633 drew the tie**
  by widening the wall outward to 0.30 µm and reserving both bottom
  corners for the horizontal contact row. On the regenerated core and
  top GDS, each of the ten bases has 24 raw 0.16 µm square cuts, with
  minimum edge spacing of 0.18 µm, at least 0.07 µm of active enclosure
  and 0.05 µm of Metal1 cover. The collector uses the same corner rule
  and has 48 cuts per ring. Run `python3 layout/test_sg13cmos5l_pnp_contacts.py`
  with KLayout 0.30.13 to check both streams. On the top, the 27 `vss`
  labels span four Metal1 polygons joined through contacted GatPoly into
  one electrical island. Every base cut lands on that island. Both MOS taps
  reach `vdd`, and the emitter islands `sns1`, `e2` and `e3` are distinct
  from each other and from `vss`. The findings
  remain because a `ties[]` declaration names ONE net and `klt erc`
  evaluates every declared tie against **every** `well_layer` island: a
  well whose correct tie is `vss` can never satisfy a `net: "vdd"` tie,
  and the symmetric declarations all fail too (verified empirically on
  this stream: 10 findings with the single honest tie, 12 with a second
  `net: "vss"` tie added — each population fails the other's — and 11
  with `tap_boxes` narrowing, which only changes the message). Each of
  the ten residual findings is individually justified by its own bbox:
  every one is a pnpMPA well whose drawn, nSD-marked, #633-contacted
  base-ring tie verifiably reaches `vss`, the net the schematic ties
  that well to. Expressing "this well population ties to `vss`, that
  one to `vdd`" needs an upstream capability — filed as
  [klayout-tools#2354](https://github.com/2AMLogic/klayout-tools/issues/2354)
  (the well-side, two-net analogue of the substrate-half gap #2255
  already tracks).

Item 11 therefore stays **unmet** (`erc.missing_tie` = 10 ≠ 0) — no
longer because ties are missing from the layout, but because the
mixed-net well population is inexpressible in `klt erc`'s declaration
schema. Its compound ERC+LVS citation (#239) stays registered in
`manifests/sg13g2-bandgap.json` with the ERC envelope's input hash pinned
(the committed GDS — the pin every `klt signoff` citation uses) — the
signoff job derives precisely `check_failed` from it (ERC findings + the
unmet LVS half), which is the honest machine-graded state. The remaining
well-tie evidence on record:

- **PG pin labels in the merged GDS** — all 10 `vdd` and all 27 `vss`
  `Metal1.pin` (8/2) texts reach their respective supply islands, including
  every leaf cell's boundary port.
- **Device-aware extraction** — this cell's committed
  `extract_report.json` (curated `sg13cmos5l` deck, #633 re-mint) extracts
  a net named `vdd` (pin, 15 attached device terminals) and a net named
  `vss` (pin, 15 attached device terminals): the rails reach real device
  taps through drawn `Activ`/`nSD`/`pSD` contact geometry, not just
  labels.
- **The substrate half is undeclarable, not forgotten** — this block sits
  in native p-substrate with no drawn p-well/tub layer, and `klt erc`'s
  `ties[]` requires drawn well-layer geometry, so a substrate tie cannot
  be declared at all (open upstream as
  [klayout-tools#2255](https://github.com/2AMLogic/klayout-tools/issues/2255)).
  The real substrate ties on record, re-counted unchanged on the
  #633-regenerated GDS: the ten pnpMPA collector rings — pSD-covered
  `Activ` outside every `NWell` (the deck's own `tap_pplus` shape), each
  contacted up to a `vss`-labelled Metal1 ring (10 polygons,
  75.74 um^2 total).
- **No LVS `net_correspondence` evidence exists yet** — the ladder's
  Analog column additionally requires item 4's own LVS report to have
  carried the supply nets in its `net_correspondence`, and this cell's
  `lvs_report.json` pairs only `d1`/`d2` (its 22 error-severity findings
  are the four permanent/known causes itemised above). Item 11's LVS half
  is expected to arrive with the port's own LVS closure, not from the ERC
  spec.

The tie-declaration path itself was unblocked upstream between #225 and
#233: #2169 was closed 2026-09-20 by scoping `ties[]` well conduction to
its taps (klayout-tools#2186), subtracting declared device bodies
(klayout-tools#2205/#2236), and adding tap-by-assertion /
unexpressible-tap disclosure (klayout-tools#2240, #2234, #2264's
`ties_disclosure.kind`). The former false `erc.supply_short` that forced
#225 to omit `ties[]` is gone — verified here by the byte-identical
`gates[]`/nets findings above.

The deck-less reports named one gate island `det,vdd`: without device
recognition, the `rhigh` body of `XRPU vdd det` (the startup pull-up) joined
the rail to the `det` gates as `GatPoly` wire. With `--deck sg13cmos5l` the
resistor body is no longer conducted through, and the island reads `det`.

## SG13CMOS5L layer numbers

Read directly from `ihp-sg13cmos5l/libs.tech/klayout/tech/sg13cmos5l.lyp`'s
own `<name>`/`<source>` entries (IHP release v0.2.0, the install
`klt pdk list` resolves at `~/share/pdk/ihp-sg13cmos5l`) — **not** copied
from the SG13G2 table above and not assumed identical to it:

| Layer | GDS (layer/datatype) | Used for |
|---|---|---|
| `Activ.drawing` | 1/0 | MOS diffusion, PNP emitter/base/collector |
| `GatPoly.drawing` | 5/0 | MOS gate, `fb` routing bar, `rppd` conductor |
| `Cont.drawing` | 6/0 | every contact |
| `nSD.drawing` | 7/0 | n+ implant: `rhigh` body marker (startup), the well taps' `Activ` cover (#240), the pnpMPA base-ring marker (#240), the tie declaration's `tap_requires` |
| `Metal1.drawing` | 8/0 | all routing |
| `Metal1.pin` | 8/2 | **net names** (`EXTRACTION_DECK.metal_labels`) |
| `Metal1.text` | 8/25 | the top's three **port names** for the PDK's own LVS runset (`metal1_text = labels(8, 25)`); the curated deck reads nothing from it (issue #937) |
| `pSD.drawing` | 14/0 | p+ implant (PMOS S/D, PNP emitter + collector ring, `rppd` body) |
| `SalBlock.drawing` | 28/0 | `rppd` silicide block |
| `NWell.drawing` | 31/0 | PMOS well, PNP base |
| `NWell.pin` | 31/2 | well names (`EXTRACTION_DECK.well_label`) |
| `ThickGateOx.drawing` | 44/0 | HV (thick-oxide) marker |
| `TEXT.drawing` | 63/0 | human-readable annotation only |
| `EXTBlock.drawing` | 111/0 | `rppd` extraction marker |
| `PolyRes.drawing` | 128/0 | `rppd` body marker |

The **net-label layer is the one difference most likely to bite a future
port**: this deck reads net names from `Metal1.pin` (8/2) and well names from
`NWell.pin` (31/2), where the `sg13g2` deck reads `Metal1.text`/`Metal2.text`
(8/25, 10/25) and declares no well label at all. Labelling the SG13G2 layers
here would leave every net anonymous — the same class of mistake issue #20
already made once in the other direction. The reverse bites the PDK's own
LVS runset, which reads net names from `Metal1.text` (8/25) and nothing
from (8, 2): a top named on (8, 2) alone extracts there with zero pins
(issue #937, klayout-tools#9438). That is why the assembly's three external
ports — and only those — are named on both layers (`Builder.port_label`);
every leaf-internal net name stays on (8, 2), which is what the curated
deck and every committed report in this section read.

Device geometry is likewise read from CMOS5L's **own** PyCell sources
(`libs.tech/klayout/python/sg13cmos5l_pycell_lib/ihp/{pmosHV,nmosHV,pnpMPA,rppd,rhigh}_code.py`)
and its own `sg13cmos5l_tech.json` `techParams` table, cited per constant in
`layout/common_sg13cmos5l.py`.

## SG13CMOS5L: DRC — clean

| Cell | Report | Status | Deck (content hash) |
| --- | --- | --- | --- |
| `sg13cmos5l-bandgap_core` | `layout/sg13cmos5l-bandgap_core/drc_report.json` | `clean`, 0 violations | `sg13cmos5l`, `sha256:5a43b8eb…` (#561 step-2 `klt 0.8.0` re-mint; #633 re-mint on the base-contact-repair GDS — still `clean`/0) |
| `sg13cmos5l-bandgap_amp` | `layout/sg13cmos5l-bandgap_amp/drc_report.json` | `clean`, 0 violations | `sg13cmos5l`, `sha256:fabcfa52…` (#1002, redrawn cell, `klt 0.10.9`) |
| `sg13cmos5l-bandgap_startup` | `layout/sg13cmos5l-bandgap_startup/drc_report.json` | `clean`, 0 violations | `sg13cmos5l`, `sha256:5a43b8eb…` (#561 step-2 `klt 0.8.0` re-mint) |

Reproduce: `klt drc --check layout/sg13cmos5l-bandgap_<cell>/drc_report.json`
(or `--rerun` for a full re-check). All three cells were checked against the
same deck content hash, so the three verdicts are directly comparable.

The deck is a six-rule MOS-only starter (`activ.width.1`/`activ.space.1`,
`gatpoly.width.1`/`gatpoly.space.1`, `metal1.width.1`/`metal1.space.1`) —
`coverage.layers_in_stream_without_rules` lists the drawn layers it has no
rule for at all (nine for `bandgap_core` and `bandgap_startup`: `Cont`,
`Metal1.pin`, `nSD`, `pSD`, `SalBlock`, `ThickGateOx`, `TEXT`, `EXTBlock`,
`PolyRes`; six for `bandgap_amp`, which draws no resistor markers but does
draw `NWell`). **A clean verdict here is a much weaker statement than a clean
SG13G2 run**, and this section is where that qualification travels with it —
in particular, nothing in this deck checks the two things #74's cells added
(a contact's enclosure by the poly it lands on, and any implant rule at all).

Two real defects were found and fixed by `bandgap_core`'s first two DRC runs,
not waved through:

1. **`metal1.space.1` × 4** — each PNP's ring straps stopped at the `Activ`
   ring outline instead of the `Metal1` ring drawn 0.02 µm inside it (the
   PCell's own inset), leaving a 0.02 µm gap the deck correctly read as a
   notch rather than a connection. `draw_pnpmpa` now returns
   `base_ring_m1`/`collector_ring_m1` and the routing straps against those.
2. **`metal1.width.1` × 2** — the `sns2`/`vref` drops landed on their
   resistor end-pads *off-centre*, so the drop overhung the pad edge and the
   join was a step rather than a T. Landing a 0.30 µm stem wholly inside the
   0.50 µm pad measures 0.212 µm across the T's own diagonal, clear of the
   0.16 µm floor.

Both of `bandgap_amp` and `bandgap_startup` came back `clean` on their **first**
DRC run — because finding 2 above was generalised into the primitives rather
than fixed in place. Every Metal1 trunk that lands on a poly tap lands on a
0.50 µm square `TAB_PAD_UM` pad (wider than the 0.30 µm trunk in *both* axes,
so the join is always a T and never a step), and `_gate_link` draws a
gate-to-gate poly bar at the devices' own channel length so the link and the
two gate rectangles merge into one plain rectangle with no junction at all.

## SG13CMOS5L: LVS — `mismatch`, fully attributed

| Cell | Report | Status | Engine |
| --- | --- | --- | --- |
| `sg13cmos5l-bandgap_core` | `layout/sg13cmos5l-bandgap_core/lvs_report.json` | **#907 (2026-12-08):** `mismatch` (25 findings, 23 error-severity — re-minted under the same pin on the PDK-convention fold; `R1`/`R2` extract at `L = area/W`, 642.6 / 82.3 um against the schematic's 647 / 85.1, and leave candidate pairing: `device.unmatched` 8 → 10, klayout-tools#9428; matched counts unchanged at 0/8 and 2/8). Pre-#907: `mismatch` (23 findings, 21 error-severity — #561 step-2 `klt 0.8.0` re-mint, 2026-11-18; the `0.6.0` mint read 24/23 with identical matched counts) | `klayout` (`klayout.db.NetlistComparer`) |
| `sg13cmos5l-bandgap_amp` | `layout/sg13cmos5l-bandgap_amp/lvs_report.json` | **#1002:** `match` (4 warning-severity findings, 0 error-severity, `klt 0.10.9`; see "Current `bandgap_amp` result" below) | `klayout` (`klayout.db.NetlistComparer`) |
| `sg13cmos5l-bandgap_startup` | `layout/sg13cmos5l-bandgap_startup/lvs_report.json` | **#907 (2026-12-08):** `mismatch` (18 findings, 15 error-severity — re-minted under the same pin on the PDK-convention fold; `RPU` extracts at `L = area/W`, 1407.86 um against the schematic's 1411.3, and leaves candidate pairing: `device.unmatched` 3 → 4, klayout-tools#9428; matched counts unchanged at 0/3 and 0/5). Pre-#907: `mismatch` (17 findings, 14 error-severity — #561 step-2 `klt 0.8.0` re-mint, 2026-11-18; the `0.3.0` mint read 17/15: one `device.unmatched` became a `device.geometry_not_compared` warning, matched counts identical) | `klayout` (`klayout.db.NetlistComparer`) |

```
bandgap_core     nets: layout=8   reference=8  matched=2
                 devices: layout=5   reference=8  matched=0
                 device.unmatched 8, net.unmatched 12, topology 2 (+1 error
                 +1 warning vs the 0.6.0 mint's categories above: 10
                 device.unmatched became 8 + 1 device.geometry_not_compared
                 warning under the 0.8.0 comparer, #561 step 2)

bandgap_amp      nets: layout=10  reference=10 matched=10
                 devices: layout=12  reference=12 matched=12
                 device.bulk_reconciled 1,
                 device.geometry_not_compared 1,
                 device.parameter_tolerated 2 (all warnings)

bandgap_startup  nets: layout=6   reference=5  matched=0
                 devices: layout=3   reference=3  matched=0
                 device.body_unverified 1, device.geometry_not_compared 1,
                 device.unmatched 3, net.unmatched 11, topology 1
```

**Current `bandgap_amp` result (#1002).** `match`: 12/12 devices, 10/10
nets. The substrate tap on the `vss` trunk makes the four NMOS bodies and
`RB`'s bulk read `vss`. The request declares that bulk for the two-terminal
reference card (`reference.device_bulk: {"rhigh": "vss"}`), compares `rhigh`
on `R`/`L`/`W` with `parameter_tolerance: 0.002`, and sets
`options.combine_devices`, without which `MCOMP`'s twelve drawn units cannot
pair with the reference's one `M=12` card. The two
`device.parameter_tolerated` warnings are `RB`'s `R` and `L` at -0.18 %. A
scratch build with `L_RB` halved reads `mismatch` (2 `device.property`, 2
`topology`), so the resistor's size is checked. The causes listed below for
the previous amplifier no longer apply to this cell.

Reproduce: `klt lvs lvs_request.json` from
`layout/sg13cmos5l-bandgap_<cell>/` (the request's relative paths resolve
against its own directory), or `klt lvs --check lvs_report.json` to verify
the committed report against the current inputs without re-running.

**Re-run and re-committed by issue #174: all three leaf cells had drifted
from the current toolchain, independently of any code change.** None of
these three cells' own `.lvs_reference.spice` files are touched by
`layout/lvs_reference.py`'s `flatten()` (that function is only used by the
two composed `bandgap_top` cells — see their own "LVS" sections), so nothing
issue #171 changed could have affected them. `klt lvs --check
lvs_report.json` nonetheless reported `status: drifted` for all three,
purely on `provenance.deck.content_hash` (committed:
`sha256:9a4e18f2fd7a…`, current: `sha256:5b5309ecd586…`) and
`klayout_version` (committed `0.30.11`, current `0.30.12`) — the same
independent upstream `klayout-tools` deck/engine bump the composed
`sg13cmos5l-bandgap_top` section above already documents. `environment.
layout_sha256`/`reference_sha256` both stayed `[OK]` — no GDS or reference
netlist changed, only the deck/engine that compares them — so re-running
`klt lvs lvs_request.json` against the current toolchain and re-committing
the result is exactly the evidence-freshness gate's own prescribed remedy,
not a design change. The counts below are re-derived from the freshly
re-committed reports; the previous narrative's numbers (`27`/`25`/`16`
findings) are stale as of this issue.

**Then issue #173's resistor fold landed on top.** It changed
`bandgap_core`'s and `bandgap_startup`'s GDS (`layout_sha256`) and
regenerated their `lvs_report.json`/`extract_report.json`/`drc_report.json`
against this same current deck — deliberately conserving the drawn conductor
length exactly, so every one of those two cells' `mismatch_count`,
`error_count` and `category_counts` is **identical before and after the
fold**, and every count and attribution below still holds verbatim.
`bandgap_amp` has no resistor and was untouched by #173, which is why its
own extract/DRC reports are the only ones still on the pre-fix deck (see
item 3). The one thing the fold *did* move is anonymous net/device
numbering; every `$N` quoted below and in the composed cell's section above
was re-read from the post-fold reports and re-runs, not carried over.

**Then issue #240's well taps landed on top.** #240 drew the n+ taps this
section's cause 4 had been documenting (one `draw_well_tap` island per
shared MOS well, wired into `vdd`; one explicit `nSD` ring over every
pnpMPA base ring — see "ERC supply spec" above), changed
`bandgap_core`'s, `bandgap_amp`'s and the composed `bandgap_top`'s GDS,
and re-minted every affected report against the current toolchain
(`klt 0.5.0+g32f69f811682`, deck `sha256:1912f17486e78de…` — the deck
drifted again since #174's re-commit, independently of any code change).
`bandgap_startup` draws no well and was untouched. Because both a deck
drift and a geometry change are in flight, the deltas were measured
against a same-toolchain control (each cell's **pre-#240** GDS
re-extracted/re-compared on the **current** klt) so the two effects are
attributable separately:

| Cell | old GDS, old committed report | old GDS, current klt (control) | new GDS, current klt (committed) |
| --- | --- | --- | --- |
| `bandgap_core` | 29 findings | 31 (incl. 1 `device.body_unverified`) | **24** |
| `bandgap_amp` | 24 | 25 (incl. 2 `device.body_unverified`) | **8** |
| `bandgap_top` | 22 | 24 (incl. 1 `device.body_unverified`) | **14** |

The #240 geometry effect (column 3 → 4) is strictly an improvement and
adds **no** new finding category: the `pfet`-class `device.body_unverified`
disclosure is gone (the PMOS bodies now extract to `vdd` through the
drawn taps — `klt extract`'s `unbiased_pmos_body_nets` is empty on every
cell) — `bandgap_core`'s own single warning, previously `pfet`-only,
disappears entirely, while `bandgap_amp`'s committed report still carries
one `device.body_unverified` warning, now `nfet`-class only (see item 4
below) — `bandgap_amp`'s five `pfet` now pair (devices matched 0 → 5 of 9,
`device.unmatched` 9 → 4, all four remaining being the NMOS/substrate
half cause 4 keeps), `bandgap_core`'s `vdd`/`fb` nets now match their
references (nets matched 0 → 2; the anonymous `$30` well net is gone),
and `bandgap_top`'s device matches rise 8 → 14. The residual counts stay
inside the same four documented causes below. The current deck also
newly surfaced one pre-existing layout defect the old deck had absorbed:
`bandgap_core`'s `R2` `e2` drop landed in free field, disjoint from the
Q2 emitter trunk, so the two `e2`-labelled islands extracted as `e2` and
`e2$1` — verified byte-identical on the pre-#240 GDS, i.e. **not**
caused by #240's geometry, and filed as
[#243](https://github.com/2AMLogic/sg13g2-bandgap/issues/243) rather
than fixed in passing.

**Then issue #243 fixed that layout defect.** `_route()`'s `-- e2:` block
now extends the Q2 emitter trunk's own `route_h` span west to `R2`'s real
drop x (`x=58`) instead of dropping onto a point outside it — the trunk is
already one continuous Metal1 shape spanning every Q2 unit's landing x, so
widening its span costs nothing else in the floorplan, and `e3` is safe from
the same defect class by construction (`Q3`'s own `x0` is read back from the
very pad `e3`'s drop uses). Both points are written up in
`layout/sg13cmos5l-bandgap_core/generate.py`'s own `-- e2:`/`-- e3:`
comments, next to the code; the full account is issue
[#243](https://github.com/2AMLogic/sg13g2-bandgap/issues/243) (closed). A fresh
`klt extract` on the regenerated `bandgap_core.gds` now reports exactly one
`e2` net (no `e2$1`), and `klt lvs`'s `net.unmatched` count drops one, 13 →
**12** (`mismatch_count` 25 → **24**, `error_count` 24 → **23** — the
updated table and code block above already reflect this). `bandgap_top`'s
own composed evidence was regenerated the same way: `net_count` 14 → 13
(again exactly one `e2`) and `net.split` 3 → 2 (`mismatch_count` 15 → 14,
`error_count` 15 → 14) — the electrical proof the two former `e2` islands
are now one physically-connected net. `bandgap_amp` and `bandgap_startup`
draw no `e2` and were unaffected. `klt drc` stayed `clean` (0 violations) on
both `bandgap_core` and `bandgap_top` before and after.

**This is reported as `mismatch` deliberately.** Four independent causes
were originally attributed below, each a property of the curated deck's
coverage rather than of these layouts, and each filed upstream. Issue #174
re-verified all four against the current toolchain instead of carrying them
forward: **cause 3 is now closed and attributes nothing** (see item 3), and
causes 2 and 4 have each moved upstream in ways that change what they mean
without changing these reports' counts.
No reference netlist was trimmed, no net was renamed and no device was
dropped to manufacture a `match` — the same honest-reporting posture #20 and
#4 (item 4) established for the SG13G2 side, and the same one the CI checker
enforces (it asserts a `match` has zero mismatches; it deliberately does not
demand a verdict).

**Which cause bites which cell** (#74 re-derived this per cell rather than
inheriting #66's list — the causes are the same four, but they do not all
apply everywhere, and cause 4 turns out to be far more damaging than
`bandgap_core` alone showed):

| Cause | `bandgap_core` | `bandgap_amp` | `bandgap_startup` |
| --- | --- | --- | --- |
| 1. no bipolar class | yes (`Q1`–`Q3`) | n/a — no bipolar | n/a — no bipolar |
| 2. no resistor class, body shorts its terminals | yes (`R1`/`R2`) — device now extracted but still unpaired (issue #174) | n/a — no resistor | yes (`RPU`, now extracted as a device but its own body still shorts `vdd`/`det`, issue #174) |
| 3. no HV MOS flavour | **no longer** — closed upstream, attributes nothing (issue #174) | **no longer** — same (issue #174) | **no longer** — same (issue #174) |
| 4. no well/substrate tap | yes (`pfet`/well half closed by #240, see item 4 below) | yes — **and it alone accounts for the whole verdict**: all 8 findings in the current `lvs_report.json` (5 of 9 devices matched), now solely the `nfet`/substrate half — the `pfet`/well half closed by #240 | yes |

1. **No bipolar device class** — `EXTRACTION_DECK.bipolars == ()`, so `Q1`,
   `Q2` and `Q3` have no layout counterpart (3 × `device.unmatched`,
   unchanged by the drift above). This one is **not** expected to close:
   `ihp-sg13cmos5l`'s own `lvs/rule_decks/bjt_extraction.lvs` and
   `custom_bjt_extractor.lvs` are relative symlinks into the sibling
   `ihp-sg13g2` checkout its `.github/ihp-sg13g2.ref` pins (both resolve on
   this host, which *does* carry that sibling at `~/share/pdk/ihp-sg13g2`),
   and extract `pnpMPA` through the very `CustomBJTExtractor`
   klayout-tools#1232/#1242 already investigated and declined for SG13G2 —
   including the specific finding that `pnpMPA`'s base/collector terminals
   are restricted per-instance to the region interacting with its own
   computed emitter extents, which `BipolarDevice`'s static
   `requires`/`excludes` model cannot express. The CMOS5L bipolar gap is the
   same permanent blocker as the SG13G2 one, on literally the same source
   file. Nothing in a future layout pass will move it.
2. **No resistor recognition — partially resolved by the same upstream
   drift, not by any code change.** `R1`/`R2` (`bandgap_core`) and `RPU`
   (`bandgap_startup`) are still `device.unmatched` (now 2 × on `bandgap_core`
   plus 2 more newly-visible layout-side entries, and 1 × plus 1 more on
   `bandgap_startup` — see below), but the deck no longer treats their
   `GatPoly` bodies as fully unmodelled interconnect. A fresh `klt extract
   --deck sg13cmos5l` on each cell's own committed GDS now returns real
   `rppd`/`rhigh` device records (`$4`/`$5` for `bandgap_core`'s `R1`/`R2`,
   `$3` for `bandgap_startup`'s `RPU`) with concrete terminal nets and
   `r_ohm` values — the deck previously extracted no resistor devices at all
   here. Those newly-recognised layout-side devices are the two/one new
   `device.unmatched` entries `bandgap_core`/`bandgap_startup` each gained
   above; they still do not pair against the reference (`NetlistComparer`
   pairs device classes case-insensitively, so `rppd`/`RPPD` is not the
   blocker — the surrounding net topology is). `bandgap_core`'s previously
   merged `e2`/`sns2` and `e3`/`vref` net-name aliases are correspondingly
   now reported as four separate `net.unmatched` entries instead of two
   merged-alias ones (accounting for `bandgap_core`'s own `net.unmatched`
   count rising `15 -> 17`) — direct evidence that the resistor bodies no
   longer *short* those net pairs together, even though the resistors
   themselves still do not match. `bandgap_startup`'s residual `RPU` short
   (`vdd`/`det`) is likewise still present physically, but because `RPU` is
   now visible as a real device rather than fully absorbed, the residue now
   surfaces as three *named* `topology` findings (`det`, `vdd`, `vsubs`,
   alongside the same one unnamed entry the plain report already carries —
   see the two-step isolation below) rather than the single merged-net entry it
   previously produced — a categorisation shift from this same upstream
   change, not a new independent defect. Originally filed as
   klayout-tools#1415, which is now **closed as completed** (2026-08-26) —
   the deck declares `rsil`/`rppd`/`rhigh` and the recognition half of the
   gap is what closed. This partial-resolution refinement is recorded *here*
   and nowhere else: what remains ("recognised, still does not pair") is a
   property of this design's own net topology against its reference, not a
   further tool gap, so there is nothing generic left to file upstream under
   `CLAUDE.md`'s friction protocol.
3. **No HV MOS flavour — closed upstream; this cause now attributes nothing
   in any of the three reports.** klayout-tools#1416 is **closed as
   completed** (2026-08-26) via merged PR klayout-tools#1428, and the deck
   that produced these reports declares `mos_flavours=(MOSFlavour(marker=
   (44, 0), flavour="hv", …),)` binding `ThickGateOx` geometry to
   `mos_extraction.lvs`'s own `sg13_hv_nmos`/`sg13_hv_pmos`. Re-verified
   live for issue #174 on each cell's own committed GDS: a fresh `klt
   extract --deck sg13cmos5l` returns `voltage_domain_warnings: []` for
   `bandgap_core`, `bandgap_amp` and `bandgap_startup` alike, and
   `bandgap_core`'s and `bandgap_startup`'s own **committed**
   `extract_report.json` files (regenerated against the current deck by
   issue #173's fold) record the same empty list. Only `bandgap_amp`'s
   committed `extract_report.json`/`drc_report.json` still sit on the
   pre-fix deck (`content_hash sha256:9a4e18f2…`, versus `sha256:5b5309ec…`
   everywhere else) and still carry the old `44/0` entry — see the composed
   cell's own "Committed `extract_report.json`/`drc_report.json`: three of
   four cells are current" note above. **No count moves**: `extract.py`
   extracts a flavoured
   transistor under the deck's ordinary `nfet_class`/`pfet_class` and tags
   it with a device *property*, "leaving `devices[].class` and
   `device_counts` unaffected by flavour" — the HV model is selected only
   under `--pdk` model binding, which `klt lvs` does not use — and the
   reference netlist maps `sg13_hv_pmos`/`sg13_hv_nmos` onto `pfet`/`nfet`
   for the same reason. What did *not* close is a narrower residue #1416
   never claimed: `klt drc`'s `coverage.voltage_domain_warnings` still
   reports `44/0` on the current deck (re-run live, `status: clean`, and
   present in the two committed current-deck `drc_report.json`s too, whose
   entry text now itself says #1416 fixed the binding and only the DRC
   rules remain), because this curated deck's DRC rules still apply the
   general-case thresholds regardless of `ThickGateOx`. That is a DRC
   rule-coverage gap and contributes nothing to any `lvs_report.json`.
   *(An earlier draft of this item claimed `mos_flavours == ()` on the
   authority of `klt deck info --deck sg13cmos5l`. That command reports only
   `content_hash`/`device_classes`/`released` and never exposes
   `mos_flavours`, so it could not have checked this either way.)*
4. **No well/substrate tap — the `pfet`/well half is now closed by issue
   #240's drawn taps; the `nfet`/substrate half is unaffected and still
   open.** klayout-tools#1414 is **closed as completed** (2026-08-26) and
   the current deck does declare the tap layers it asked for —
   `tap_nplus=(7, 0)` (`nSD`) and `tap_pplus=(14, 0)` (`pSD`), with
   `tap=None` kept deliberately because cmos5l has no dedicated tap mask.
   The deck capability existing and this design exercising it were
   different things when #74 wrote this item: these cells drew no
   `nSD`-covered `Activ` inside `NWell`, so the derivation found no well
   tie, and every `pfet` body resolved to an anonymous, deck-synthesized
   well net. **Issue #240 then drew that tie in this repo** (one
   `draw_well_tap` island per shared MOS well, wired into `vdd` — see
   "Then issue #240's well taps landed on top" above), and a fresh `klt
   extract` on each cell's own committed GDS now shows every `pfet` body
   resolving to `vdd` through the drawn taps, not an anonymous well net:
   `bandgap_core`'s `extract_report.json` records all three PMOS bodies
   (`nets.b`) as `vdd`; `bandgap_amp`'s records all five as `vdd`;
   `bandgap_startup` draws no `pfet`. `unbiased_pmos_body_nets` (the
   underlying `klt extract` warning, not part of the LVS report) is `[]`
   in all three cells' committed `extract_report.json` files — this gap is
   closed by drawn geometry, not merely reclassified or suppressed.

   What `klt lvs`'s own `device.body_unverified` warning reports is a
   narrower, separate fact and still holds as originally recorded:
   `bandgap_core` (pfet-only) had exactly one such warning before the
   #1414 deck drift and has zero now; `bandgap_amp` (which has both `nfet`
   and `pfet`) had two (one per class) under the deck drift alone and
   still carries exactly one in its current, post-#240 committed report —
   now genuinely `nfet`-class only, since its `pfet`s pair cleanly and
   `klt lvs` emits this narrower diagnostic only when a device otherwise
   pairs and the body terminal is the sole divergence; `bandgap_startup`
   (nfet-only, untouched by #240) is unaffected, still one. **The
   `nfet`/substrate half of this cause is unchanged and still open**
   (`bandgap_amp` 4 × `vsubs`, `bandgap_startup` 2 × `vsubs`, both
   standalone; #1002 has since closed the `bandgap_amp` half with a drawn
   substrate tap, so the probe below is a pre-#1002 record for that cell) — only the `pfet`/well half closed, and it closed for real:
   the PMOS bodies now resolve to `vdd`, not merely to a diagnostic that
   stopped firing.

   **Previously tried and rejected — now moot, not a live tradeoff.**
   Before #240 drew the real tie, one workaround considered was labelling
   the shared n-well `vdd` on `NWell.pin`. It would have named the
   isolated net but could not connect it — the netlist would simply grow a
   second, disjoint `vdd$1` net, and the only real effect would have been
   to suppress `klt extract`'s own "PMOS devices tie their body to an
   anonymous net with no DC bias path" warning without fixing the
   underlying connectivity, the wrong trade. That tradeoff no longer
   applies to this design: #240's drawn `nSD`-covered `Activ` taps connect
   the wells to `vdd` in fact, not merely in name, so there is no
   remaining well/body gap left for a labelling workaround to paper over.

   **#74 found this cause is much worse than `bandgap_core` alone showed.**
   The CMOS5L cells with NMOS hit it from the substrate side as well — the
   NMOS body terminal falls back to the deck's synthesized `vsubs` global
   (re-confirmed on the current deck: `bandgap_amp` 4 ×, `bandgap_startup`
   2 ×). When #74 wrote this, no drawn substrate tie *could* resolve that to
   `vss`, because the deck declared no tap layer at all; since #1414 closed,
   a `pSD`-covered `Activ` outside every `NWell` would — these cells simply
   draw none of their own, which is why the standalone figure is unchanged
   (the composed `sg13cmos5l-bandgap_top` above does pick up such a tie from
   `bandgap_core`'s own p+ geometry, and its six `nfet` bodies read `vss`).
   On a cell where
   *every* body ties to a rail, that stops the **rails themselves** from
   corresponding: the reference's `vdd` carries three source terminals plus
   five bodies, while the layout's `vdd` carries only the sources. Losing
   both supply nets costs `NetlistComparer` its usual traversal anchors, and
   every other finding in the report becomes an artifact of that.

### Isolating cause 4: the `bandgap_amp` layout is topologically correct

As originally recorded here (pre-#240 well taps), `bandgap_amp` read
`mismatch` with 0/9 devices matched, which looked like a routing bug. It was
not — the probe below demonstrates that. (Since #240's drawn taps landed,
`bandgap_amp`'s own committed report no longer needs this probe to make that
case for the `pfet` half: its five `pfet` now pair for real, 5/9 devices
matched, 8 findings — see item 4 above. The probe still isolates the
residual `nfet`/substrate half the same way.) Re-run the identical, committed
GDS against a reference netlist whose **only** edit is detaching the body
terminals — each MOS's 4th node changed from the rail it belongs on to a
dangling node; no device removed, no other net renamed, no parameter
touched:

```bash
cd layout/sg13cmos5l-bandgap_amp
sed -e 's/ vdd pfet / wellnet pfet /' -e 's/ vss nfet / vsubs nfet /' \
  sg13cmos5l-bandgap_amp.lvs_reference.spice > /tmp/amp-bodies-detached.spice
# ...then point a copy of lvs_request.json at that file and re-run `klt lvs`.
```

```
status: match          mismatches: 1   errors: 0
nets:    layout=11  reference=11  matched=11
devices: layout=9   reference=9   matched=9
category_counts: device.body_unverified 1
```

0/9 -> **9/9 devices** and 2/11 -> **11/11 nets**, with the tap gap as the
sole independent variable. Every net in `bandgap_amp` — including `out`,
which is the one that crosses on a poly underpass — is topologically
identical to the schematic. (Re-run for issue #174 against the current
toolchain — and re-run again after issue #173's fold landed, on the current
committed GDS, reproducing the block above exactly:
`mismatches`/`category_counts.device.body_unverified` are now `1`, not the
`2` this diagnostic originally reported — the `pfet`-class half of that
warning no longer fires upstream, the same drift Cause 4 above documents;
the `9/9`/`11/11` match itself is unaffected.)

The same first step on `bandgap_startup` (detaching only the two `nfet`
bodies; `RPU` untouched) now reaches 2/2 transistors matched but only 3/6
nets (previously 4/6) — likewise re-run on the post-fold committed GDS for
issue #174 (`status: mismatch`, 7 mismatches,
`{device.body_unverified: 1, device.unmatched: 2, topology: 4}`). The
current toolchain's resistor-recognition change (Cause 2 above) means `RPU`
is no longer fully absorbed into interconnect, so its own still-unmodelled
body-short residue against `vdd`/`det` now surfaces as three *named*
`topology` findings (`det`, `vdd`, `vsubs`; a fourth, unnamed one was
already there) instead of the plain net-role gap the
original 4/6 figure reflected; not a regression in what this diagnostic
isolates, just a different-shaped residue from the same known gap. **The
second step this section previously described (collapsing `RPU` into a
plain `vdd`–`det` short to reach a full `match`) no longer reproduces as a
simple textual netlist edit now that `RPU` is itself extracted as a real
`rhigh` device on the layout side** (Cause 2's own refinement above):
representing both "`RPU` exists as a device" and "`RPU`'s own body still
shorts `vdd`/`det`" in one plain-element reference line needs the same
`device_bulk`-style reconciliation the SG13G2 `bandgap_top` section's own
Cause A uses, not attempted here — out of scope for issue #174's own
narrative-and-evidence-freshness correction. Left as a known follow-up
rather than silently re-asserted as still demonstrating a full match.

**This diagnostic is deliberately not committed as evidence.** The reference
netlists under `layout/` are generated from the schematics and tie every body
to the rail the schematic ties it to, because that is what the circuit is.
The detached-body netlist is a *probe* for attributing a known deck gap, not
an alternative truth — committing it would be exactly the "trim the reference
until it matches" move this section's opening paragraph rules out. The
command above is short enough to re-run.

This finding was recorded upstream on klayout-tools#1414 at the time (comment
of 2026-08-26, "Additional evidence from a second block on this deck…"),
since it materially sharpened that gap's impact statement. That issue has
since been **closed as completed**; nothing further has been posted to it for
issue #174, and nothing in this section claims otherwise — see item 4 above
for what is and is not still an upstream gap.

### `bandgap_amp`'s poly underpass reads as an unmodelled resistor body

One further finding from #74, benign but worth recording so a future reader
does not chase it: `bandgap_amp`'s `extract_report.json` carries
`unmodelled_poly` entries (`reason: "unmarked"`) and the matching "...absorbed
into ordinary interconnect as an unintended short" warning. Those are the
deliberate poly routes — since #1002, `out`'s underpass and risers and the
`nb` and `pn` risers — and the absorption is precisely what they are for.

`klt extract`'s heuristic fires on any poly shape that is not a recognised
gate, touches `contact` at two or more points, and carries no resistor
marker — which a poly underpass matches exactly — and, when this was written,
there was no CLI flag, deck field or marker convention to say "this strip is
intentional interconnect". Filed generically as
[klayout-tools#1425](https://github.com/2AMLogic/klayout-tools/issues/1425),
now **closed as completed**: `ExtractionDeck` gained an optional
`poly_interconnect` annotation layer. Re-checked for issue #174 — the
`sg13cmos5l` deck declares no such layer, so there is still nothing to draw
here and the behaviour below is unchanged. A non-empty `unmodelled_poly[]`
on this cell therefore remains expected;
the check that it is *only* the underpass is that `merged_net_labels` is
empty and `klt lvs` finds no `net.merged` between two schematic nets.

## SG13CMOS5L: Post-layout parasitic extraction (issues #84, #480)

Per issue #84's own dependency text, LVS's `mismatch` status above (fully
attributed to the same four causes every leaf cell already carries) is the
allowed extraction input, same convention issue #14 established for the
SG13G2 side. **Parasitic extraction succeeds against the assembled top
cell** — regenerated under the section's evidence-standard pin in issue #480
(operator ruling 2026-11-23); that pin already carried the upstream fix
(klayout-tools#1440), the earlier plain-extraction bytes simply predated a
re-check of the section's stale "fails outright" narrative:

```bash
cd layout/sg13cmos5l-bandgap_top
klt extract --deck sg13cmos5l --parasitics sg13cmos5l-bandgap_top.gds \
  -o sg13cmos5l-bandgap_top.pex.spice --format json > pex_extract_report.json
```

run via `uvx --from "klayout-tools==0.10.9"` (the current pin, record 0018).
**#947 (2026-12-26) re-minted this pair under it:** `netlist_sha256` is
`16697efc…` and `R2` reads `L=85.143243U` (0.8.0 gives `c68b7fe8…` and
82.3 µm, so do not regenerate under the old pin). The rest of this paragraph
describes the earlier 0.8.0 mints, which the committed `sim/` records were
transcribed from. Under the DR-0016 pin, the then-committed
report recorded `provenance.klt_version 0.8.0` and the same deck
`content_hash sha256:5a43b8eb…` every #561-step-2/#633 mint in this section
carries, so the verdict stays same-deck comparable). **Engine-version
disclosure:** the committed report records `provenance.klayout_version
0.30.14`, whereas every other `klayout_version` committed under `layout/**`
(including this section's own evidence-standard text above) is `0.30.13`.
`klayout-tools==0.8.0` does not pin its KLayout runtime, so a fresh
`uvx --from "klayout-tools==0.8.0"` resolves whatever KLayout is current
(0.30.14 at regeneration time); the klt pin plus deck `content_hash` therefore
fixes the tool and deck but not the extraction engine, and these bytes are
not guaranteed byte-reproducible across time (filed upstream as
[klayout-tools#7824](https://github.com/2AMLogic/klayout-tools/issues/7824); see
the last row of [Tooling friction filed
upstream](#tooling-friction-filed-upstream)). (Re-derived independently under
the same pin: byte-identical.) **#937 (2026-12-21) re-minted this pair on
the port-text GDS under the same pin:** `sg13cmos5l-bandgap_top.pex.spice`
is byte-identical to its predecessor (`netlist_sha256 c68b7fe8…` unchanged —
the curated deck reads nothing from the three `Metal1.text` (8/25) port
texts), so every `sim/` record transcribed from it still describes the
committed netlist; the report differs only in `provenance.input.content_hash`,
`timing`, and `ignored_layers`/`warnings`, which now list `8/25` with its 3
texts beside `63/0`. `status: "extracted"`,
no errors, `device_count: 17` (`device_counts: {"nfet": 6, "pfet": 8,
"rhigh": 1, "rppd": 2}`, matching "Cell: `sg13cmos5l-bandgap_top`"'s own
device-count accounting above — the stale count of `14` this paragraph
carried before #480 predated the #177/#243 re-extraction and had never been
refreshed). The netlist is 229 lines carrying **79 R/C device lines**
(`grep -ciE '^[rc]'`): 65 lumped star wire resistors (`R<net>_tN` cards),
13 net-to-substrate capacitors, and the 1 TΩ `Rvsubs_dctie` substrate DC
tie — the same parasitic model shape the SG13G2 `.pex.spice` headers
document (lumped single-R-per-net star, quasi-static, vertical-overlap
coupling only). Reported totals: 835.0669 Ω summed wire resistance,
272.6214 fF summed capacitance, zero coupling capacitors (`cc_count: 0` —
no `--critical-net` was named). Determinism, checked: two consecutive runs
under the pin produce a byte-identical netlist (sha256
`df3f763ccc42574c1cc28581a67081b701a9f0c35018e057f66df96032fee66f`,
recorded as the report's own `netlist_sha256`; the JSON report differs
between runs only in its `timing` block).
`sg13cmos5l-bandgap_top.pex.spice` and its `pex_extract_report.json`
companion are committed as read-only extraction artifacts — see
`sim/sg13cmos5l-closed-loop-startup-pex/README.md` for the full account of
what this extraction does and does not model, and the resulting PVT-sweep
evidence under `sim/`.

**History: `--parasitics` used to fail outright for this deck — found and
filed that pass, not silently worked around (issue #84).** The original mint
of this pair ran the plain extraction because the obvious next command
failed outright: `{"error": {"message": "unknown deck 'sg13cmos5l'
(available: gf180mcu, sg13g2, sky130)"}}`, exit 1 — even though `klt deck
info --deck sg13cmos5l` reported the deck installed and the plain
extraction succeeded. Root cause, traced directly in the installed package
source: `klayout_tools.decks.__init__._parasitics_registry()` hardcoded its
deck import/dict to three decks (`sky130`, `gf180mcu`, `sg13g2`) and never
imported `sg13cmos5l` — every *other* per-deck lookup table in that same
file already included it. Filed generically, per `CLAUDE.md`'s friction
protocol, as
[klayout-tools#1440](https://github.com/2AMLogic/klayout-tools/issues/1440)
— **closed/completed upstream 2026-09-19**; the `klayout-tools==0.8.0` pin
(released 2026-10-24) carries the fix, which is what the regeneration above
ran under. Consequence of that history: `sim/sg13cmos5l-closed-loop-startup-pex/`
(issue #84) was minted against the pre-#480 plain-extraction bytes — its
records extract real device geometry (`w`/`l`/`as`/`ad`/`ps`/`pd`) but
model zero wire (metal) parasitics, a materially weaker claim than the
SG13G2 PEX pair's own wire-RC-inclusive evidence (issue #37). That
experiment's testbench is hand-transcribed geometry with no
extraction-source binding, so re-running it against the parasitic-bearing
netlist is template work plus a multi-corner PVT sweep — split out of #480
as its own tracker, #698 (see that experiment's README for the full
disclosure; `sim/` evidence is append-only and is not edited by #480).

**Post-regeneration duplication re-assessment (#480's ruling, step two).**
The cell's two extraction pairs are now legitimately distinct, and both
stay: `sg13cmos5l-bandgap_top.extracted.spice` + `extract_report.json` are
the plain device extraction the uniform seven-file convention above
mandates for every cell in this section, and
`sg13cmos5l-bandgap_top.pex.spice` + `pex_extract_report.json` are the
parasitic extraction of that same GDS. Before #480 the two netlists were
byte-identical — the `pex`-named pair was a plain extraction wearing the
name, because `--parasitics` could not run — so the duplication was a
symptom of klayout-tools#1440, and it dissolves with the regeneration: no
cited evidence is deleted, and the seven-file convention survives
untouched.

## Reference netlist

`layout/lvs_reference.py` gained a `pdk="sg13cmos5l"` mode (issue #66) that
converts `design/sg13cmos5l/netlist/bandgap_core.spice` into the plain-element
form `klt lvs` requires. Two things it does that the SG13G2 path did not need:

- **`pnpMPA` is a 3-terminal `Q` element** (`Q1 vss vss sns1 pnpmpa AE=2P
  PE=6U`), where SG13G2's `npn13G2` is 4-terminal. Its size parameters are
  emitter area/perimeter, not `w`/`l`, and xschem emits them as *expressions*
  (`a={ 1u * 2u }`) — so the line parser is now brace-aware and a small
  suffix-aware evaluator resolves them.
- **`rppd`'s value uses CMOS5L's own symbol formula**
  (`libs.tech/xschem/sg13cmos5l_pr/rppd.sym`'s `value=` expression: a
  `70 µΩ·m` end term plus 260 Ω/sq over the width-corrected `w + 6 nm`),
  rather than the flat sheet approximation the SG13G2 path used at the
  time (the SG13G2 path evaluates its own PDK's symbol formula since
  #563/#561 — the constants here and there are identical, same IHP
  resistor family). Worth
  keeping separate: CMOS5L's `techParams` carries **two** sheet values
  (`rppd_rspec = 250.0`, `rppdG2_rspec = 260.0`) and it is the symbol, not
  the bare `rspec`, that says which one the schematic's own annotated value
  uses.

Issue #74 extended it to `bandgap_amp` and `bandgap_startup`. `sg13_hv_nmos`
already mapped to `nfet` in the shared `_MOS_CLASS` table, so the amp needed
no new conversion at all; `bandgap_startup`'s `RPU` needed the `rhigh` value
formula, read from `rhigh.sym` the same way. That formula is **not** the
`rppd` one with different constants — its width correction is negative
(`rhigh_lwd = -0.04u` against `rppd`'s `+6 nm`) and the sheet value the symbol
uses is `rhighG2_rspec` (1360.0), not the bare `rhigh_rspec` (1300.0), the
same two-sheet-values trap `rppd` has. `RPU` at `w=1u l=1411.3u` comes out at
`1999501.7` Ω.

`bandgap_top` needed a **different** entry point, not an extension of
`convert()`: it is a hierarchical netlist (three subckt calls, no device
lines of its own), which `convert()`'s per-device-line grammar cannot
express. `lvs_reference.py` gained `flatten()` for this (issue #76):
it parses the hierarchical deck's own top-level calls and each called
subckt's own body (`_parse_subckt_blocks()` — `bandgap_top.spice` carries
all three children's full definitions inline, the normal xschem/ngspice
netlisting shape, not yet flattened into one plain-element netlist),
substitutes each child's own port names through its call's own connection
map, scopes every other (non-port) net and every device's own instance name
to that instance (`x1.e2`, `Mx1_M1`, …, so two children's internal nets or
instance names can never collide even though none in this design actually
do), and hands each renamed device line to the same `_convert_device_line()`
dispatch `convert()` itself uses — so a flattened and a flat netlist convert
identically device-line-by-device-line. Verified directly against
`design/sg13cmos5l/netlist/bandgap_top.spice` (no assembled GDS needed to
check this): the output parses cleanly via
`klayout.db.NetlistSpiceReader` into one `.TOP` circuit, 20 devices (8 from
`bandgap_core`, 9 from `bandgap_amp`, 3 from `bandgap_startup`) and 13 nets
(6 shared — `fb`/`sns1`/`sns2`/`vdd`/`vref`/`vss` — plus 7 correctly-scoped
internal ones). Run through `klt lvs` against the assembled
`sg13cmos5l-bandgap_top.gds` in issue #81 — see "Cell:
`sg13cmos5l-bandgap_top`" above.

The SG13G2 pair's generated netlists are **byte-identical** after this change
(verified: `git diff` empty). The new `* PDK:` provenance header is emitted
only for a non-default PDK, precisely so the two still-fresh SG13G2
`lvs_report.json`s — which pin those files' exact bytes in
`environment.reference_sha256` — are not marked stale by a cosmetic edit.

## Tooling friction filed upstream

Per `CLAUDE.md`'s friction protocol, every gap this phase hit is filed
generically against the tool, not worked around in this repo. The status
column was re-checked live for issue #174 rather than left as filed —
several of these have since been fixed upstream, and the LVS narratives
above are written against what the deck does *today*, not what it did when
each issue was filed (the #1440 and #7824 rows' statuses were re-checked live in
issue #480 / #700):

| Gap | Upstream issue | Status (re-checked, issues #174/#480) |
|---|---|---|
| No well/substrate tap layers in the `sg13cmos5l` deck | [klayout-tools#1414](https://github.com/2AMLogic/klayout-tools/issues/1414) | **closed/completed** — deck declares `tap_nplus`/`tap_pplus`; this design still draws no tie |
| No poly-resistor recognition; unmodelled body shorts its terminals | [klayout-tools#1415](https://github.com/2AMLogic/klayout-tools/issues/1415) | **closed/completed** — `rppd`/`rhigh` now extracted as real devices; they still do not pair here |
| No HV (`ThickGateOx`) MOS flavour | [klayout-tools#1416](https://github.com/2AMLogic/klayout-tools/issues/1416) | **closed/completed** (PR #1428) — `voltage_domain_warnings` now empty; no LVS count affected |
| Only `Metal1` modelled, no via — forces planar single-metal layout | [klayout-tools#1417](https://github.com/2AMLogic/klayout-tools/issues/1417) | **closed/completed** — deck now declares `Metal2`–`TopMetal1` + vias |
| `sg13cmos5l` missing from `--deck` help text and from `drc.md`/`lvs.md`/`pdk.md` | [klayout-tools#1418](https://github.com/2AMLogic/klayout-tools/issues/1418) | **closed/completed** |
| An intentional poly underpass is reported as an unmodelled resistor body, with no way to annotate it | [klayout-tools#1425](https://github.com/2AMLogic/klayout-tools/issues/1425) (issue #74) | **closed/completed** — an `ExtractionDeck.poly_interconnect` annotation layer now exists, but `sg13cmos5l` declares none, so the behaviour here is unchanged |
| `--parasitics` fails outright for `sg13cmos5l` (`_parasitics_registry()` never registers this deck) | [klayout-tools#1440](https://github.com/2AMLogic/klayout-tools/issues/1440) (issue #84) | **closed/completed** (2026-09-19) — the `klt 0.8.0` pin carries the fix, and #480 regenerated the top's `.pex.spice` with real wire R/C under it |
| A pinned `klayout-tools` release does not pin its KLayout runtime (`klayout>=0.30`, no upper bound), so evidence produced under the pin is not byte-reproducible over time | [klayout-tools#7824](https://github.com/2AMLogic/klayout-tools/issues/7824) (issue #480 / PR #699) | **closed/completed** (2026-11-24) — upstream now warns on an engine mismatch in `klt extract` and documents replaying a report with its recorded engine; this repo's pin is unchanged (DR-0016) and the committed `klayout_version` values still differ, as disclosed in the ["Engine-version disclosure" paragraph](#sg13cmos5l-post-layout-parasitic-extraction-issues-84-480) of the PEX section |
| The resistor bend term uses the sheet formula's width offset (`rhigh`: -0.04 um), so a folded body's `L` reads about 0.043 um per bend short of the PDK compact model (#1002) | [klayout-tools#11970](https://github.com/2AMLogic/klayout-tools/issues/11970) | open |

Bipolar (`pnpMPA`) recognition is deliberately **not** re-filed: see cause 1
above — it is the same source file, and the same finding, klayout-tools#1242
already closed as investigated-and-declined for SG13G2.

Nor was the NMOS/substrate side of cause 4 re-filed as its own issue: it was
the same missing `tap_nplus`/`tap_pplus` pair klayout-tools#1414 already asked
for, seen from the other body type. What #74 *did* add there is a comment
recording the isolation result above — that on a cell where every body ties
to a rail, the gap takes an otherwise-perfect compare from 9/9 devices to
0/9 rather than merely raising `device.body_unverified`. **That issue has
since closed and the deck declares both tap layers** (see the status column
above), so nothing further is owed upstream on this cause; the residual
`vsubs`/anonymous-well bodies in these reports are now this repo's own
missing tie geometry, tracked here rather than as an upstream gap.

## What this layout is / is not (SG13CMOS5L)

Everything the SG13G2 section's "What this layout is / is not (SG13G2)" says
applies here too (simplified representative footprints, not PCell-exact
stacks; no guard rings, fill or seal ring;
no analog matching structures — no common-centroid mirror interdigitation, no
dummy devices). Two CMOS5L-specific additions:

- **`Q2` is drawn as 8 parallel unit devices, not one wide emitter** (issue
  #73, DR-0005 — see "Q2: 8 parallel unit devices" above). `bandgap_core`
  only — `bandgap_amp` and `bandgap_startup` (#74) draw no bipolars at all.
  The 8-unit row is a real matched array, but still without the
  common-centroid interdigitation or dummies a production 8× PNP would get.
- **The n-well is shared across each cell's PMOS** (rather than one well per
  device) so their body terminals resolve to a single well net, matching the
  schematic's common `vdd` body tie — the only part of the body connection
  the deck can express at all (cause 4 above). In `bandgap_amp` that is one
  well spanning **both** PMOS rows, not one per row, for the same reason.
- **`bandgap_amp` uses a poly underpass** where `bandgap_core` is strictly
  planar. That is a real, standard single-metal technique rather than a
  compromise, but it is worth naming as a difference from the SG13G2 cells,
  which never need one because that deck models seven metals and six vias.
  Its resistance is not modelled by anything here; the deck's parasitics
  surface is out of scope for these cells, as it is for `bandgap_core`.

## Cells not laid out

None — all four SG13CMOS5L cells are laid out, as of issue
[#81](https://github.com/2AMLogic/sg13g2-bandgap/issues/81) (closed), which
assembled `bandgap_top` on the boundary-port convention issue
[#76](https://github.com/2AMLogic/sg13g2-bandgap/issues/76) (closed) added.
See "Cell: `sg13cmos5l-bandgap_top` (issue #81)" above.
