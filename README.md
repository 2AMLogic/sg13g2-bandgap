# sg13g2-bandgap

A bandgap voltage reference on
[IHP SG13G2](https://github.com/IHP-GmbH/IHP-Open-PDK), a 130 nm SiGe BiCMOS
open PDK — designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the
open-source xschem + ngspice flow.

**The schematic has been captured and simulated across PVT.** The committed
DRC reports for `bandgap_amp`, `bandgap_core`, `bandgap_startup`, and
`bandgap_top` each show zero violations under the pinned `klt 0.10.9`
SG13G2 deck (decision record 0018, #947; 0.8.0 before it). The top-level
DRC waiver list is empty. The 0.8.0 deck omitted the contact-enclosure and
off-grid checks that flagged the earlier markers; the 0.10.9 deck carries
both families and reads them at 0, confirming under the pin what a
development deck had shown: the core Metal1 landing fix (#572) cleared all
18 enclosure markers and the startup resistor fold fix (#573) cleared all
four off-grid markers.
[Layout verdicts](layout/README.md#verdicts).

**LVS remains open.** The curated deck reports `match` on `bandgap_amp`
and `bandgap_startup`, `mismatch` on `bandgap_core` and `bandgap_top`.
Under the `klt 0.10.9` pin (record 0018, #947) the folded resistors extract
within 0.09 % of their schematic cards and a declared 0.2 % design tolerance
absorbs the residual, so `bandgap_top` carries only the permanent
bipolar-recognition cause and `bandgap_core` that cause plus `R2`, which the
comparer pairs only on exactly equal `r`/`L`
([klayout-tools#11339](https://github.com/2AMLogic/klayout-tools/issues/11339));
no LVS regression is waived. Before #947, the 0.8.0 deck's missing bend
model (klayout-tools#9428) read every folded resistor short of its card
and `bandgap_startup` did not reach `match`. The PDK runset reports `mismatch` on `bandgap_top` and
recognizes no MOS or HBT devices (#380, #381).
The evidence-ladder verdict of record is
[`manifests/sg13g2-bandgap.signoff.json`](manifests/sg13g2-bandgap.signoff.json):
its `t1_met_count` reads 5 of 11 T1 items met (`klayout-tools`'
[`docs/design-evidence-tiers.md`](https://github.com/2AMLogic/klayout-tools/blob/main/docs/design-evidence-tiers.md)).
The
`klt` resolver gap that once blocked this repo closed on 2026-08-05
([klayout-tools#522](https://github.com/2AMLogic/klayout-tools/issues/522)),
and a curated SG13G2 DRC/LVS starter deck now ships with klayout-tools
([#905](https://github.com/2AMLogic/klayout-tools/issues/905) /
[#911](https://github.com/2AMLogic/klayout-tools/pull/911)); design work has
proceeded since. `spec/`, `design/`, `sim/`, and `layout/` are all populated,
including pre- and post-layout (PEX) PVT sweeps and committed `klt drc` /
`klt lvs` reports. The current open blockers are LVS — the `bandgap_top`
PDK-runset report that T1 item 4 cites recognises no MOS or HBT at all
(#380, #381), and the curated deck's `bandgap_core` `mismatch` is its three
`NPN13G2` devices (plus, since the 0.10.9 re-mint of #947, `R2` staying
unpaired on the comparer's exact-equality pairing, klayout-tools#11339),
which it cannot recognise because SiGe HBT recognition
was investigated and permanently declined upstream
([klayout-tools#1242](https://github.com/2AMLogic/klayout-tools/pull/1242)) —
and the core resizing and trim re-aiming needed to meet the ratified trimmed
Output-reference line (issue #303). The trim network itself landed in #229;
the remaining accuracy gap requires design work. The earlier
"not-yet-routed floorplan" cause (#20) was
retired by PR #27 and #20 is closed; the earlier ratification gate (#13) is
closed and the target-spec table below is ratified against
currently-committed evidence — see
[`spec/decision-records/0007-target-spec-ratification.md`](spec/decision-records/0007-target-spec-ratification.md),
and
[`0008-two-key-ratification-review-outcome.md`](spec/decision-records/0008-two-key-ratification-review-outcome.md)
for what the two-key review of that ratification found (issue #125).

**Built agent-native.** Every specification, decision record, testbench, and
line of documentation here is produced by AI agents working from a ratified
spec and an append-only evidence trail — not human-authored work that agents
merely assisted with. Verification is the product: every claim traces to a
recorded result under PVT corners. Where the agents hit friction with the
open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction is
filed as a public issue against the tool itself, so the fix benefits everyone
using SG13G2, not just this repo.

## Why this block, on this PDK

The sibling canaries all sit on gf180mcu or sky130. SG13G2 is a third PDK
with its own rule deck, device models, and tech file, and none of it has met
these tools.

The block is deliberately the *least* novel thing available: a bandgap
reference, which is the most mature design in the fleet
([gf180-bandgap](https://github.com/2AMLogic/gf180-bandgap),
[sky130-bandgap](https://github.com/2AMLogic/sky130-bandgap)). That is the
whole experimental design. If the design is the one we understand best, then
anything that breaks here is the PDK or the tools — not the circuit. A novel
block on a novel PDK would confound the two.

SG13G2 being a **BiCMOS** process is a genuine bonus: it offers real bipolar
devices rather than the parasitic PNPs the CMOS ports rely on, which is a
different device class for extraction and LVS to handle.

## Target specification (RATIFIED; Output-reference row re-cast by the two-key-gated decision record 0011 — see below)

| Parameter | Target | Stretch |
|---|---|---|
| Output reference | 1.050 V — ±16% untrimmed (3σ, mismatch MC + PVT); ±0.5% trimmed (1-point @ 27 °C) | — |
| Trim | 1-point @ 27 °C only — no second (hot) sort insertion and no second (CTAT/TC) trim knob ([`0014`](spec/decision-records/0014-trim-row-keep-1-point.md), proposed); range ≥ ±15%; resolution ≤ 0.25%/step; magnitude only | — |
| Temp coefficient (−40…125 °C) | < 50 ppm/°C | < 20 ppm/°C |
| PSRR @ DC | > 60 dB | > 70 dB |
| Supply | 3.3 V ±10% (HV flavor) | 1.2 V (LV flavor) |
| Iq | < 50 µA | < 20 µA |
| Startup | self-starting, < 1 ms | — |

Ratified in
[`spec/decision-records/0007-target-spec-ratification.md`](spec/decision-records/0007-target-spec-ratification.md)
against the currently-committed `R1=511µm` retune (issue #134) and an N=300
device-mismatch Monte Carlo (issue #215); that record supersedes the earlier
`feature/issue-125` ratification draft (PR #128), whose cited evidence
predated both. The Output-reference row is re-cast (nominal, untrimmed and
trimmed lines, plus a Trim row) by
[`spec/decision-records/0011-output-reference-row-disposition.md`](spec/decision-records/0011-output-reference-row-disposition.md)
(issue #221, two-key-gated). Ratifying the table locks in these target
*numbers*, not a claim that every row is currently met — per
`CLAUDE.md`/`spec/README.md` this repo does not relax a spec to make
results pass.

**The two-key ratification review of that record ran on 2026-09-19** (EE key
`request-changes`, market key `escalate`, `ratify-key.sh release` →
NOT-ELIGIBLE; verdict links and full findings in
[`0008-two-key-ratification-review-outcome.md`](spec/decision-records/0008-two-key-ratification-review-outcome.md)),
so the honest per-row status is:

> **Update, 25 December 2026 (resized amplifier, #303).** The bullets below
> that rest on pre-resize records are history. On the current design, PSRR @ DC
> fails at 8 of 45 points, the untrimmed yield is `insufficient_evidence`, and
> the box-method TC, Trim and trimmed ±0.5% rows have no evidence. Iq, Startup
> and the nominal output reference pass. See the
> [26 December report](measurements/2026-12-26-characterization-report/README.md),
> which carries the 25 December figures on the same records.

- **Temp coefficient, Supply, Iq, Startup** — target met on
  currently-committed evidence, and found technically sound (EE key) and
  `competitive`/`adequate-for-catalog` (market key). The TC row meets
  its `< 50 ppm/°C` **target** by both
  the endpoint and box methods at both levels, on both the pre-trim and the
  trim-bearing core (worst number anywhere in the near-band grid: box-method
  45.7 ppm/°C — still inside the target, by ~9%), but the `< 20 ppm/°C`
  **stretch** is level-dependent: it sat at the boundary for the pre-trim
  core and is **not met, confirmed, for the as-built trim-bearing core**.
  Pre-trim (issue #222,
  [`sim/closed-loop-vref-pvt-boxtc/`](sim/closed-loop-vref-pvt-boxtc/README.md)
  and
  [`sim/closed-loop-vref-pvt-pex-boxtc/`](sim/closed-loop-vref-pvt-pex-boxtc/README.md),
  decision record
  [`0010`](spec/decision-records/0010-box-method-tc-evidence.md)): met by
  the endpoint method at both levels (worst |TC| 18.1 pre-layout / 17.6
  post-layout), box-method worst corner **19.8 ppm/°C** (`wcs`/3.30 V)
  pre-layout — just inside — and **20.1 ppm/°C** (`bcs`/3.63 V)
  post-layout — just outside by ~0.7% (the worst corner moves from `wcs`
  to `bcs` post-layout). Trim-bearing, aids-free (issue #229's
  `sim/closed-loop-vref-boxtc-trim/`, the real DUT once the 255-unit
  R1 ladder landed): box TC reads **38.6 ppm/°C at the default code (128),
  up to 45.7 ppm/°C across the ±1-code mis-aim band real trims land in** —
  out by ~2× at four of five corners, *not* an artifact of dropping the
  pre-trim bench's `rshunt`/`gmin` convergence aids (issue #269's own
  aids-only A/B on the pre-trim core,
  [`sim/closed-loop-vref-boxtc-pretrim-aidsfree/`](sim/closed-loop-vref-boxtc-pretrim-aidsfree/README.md),
  moves box TC by only +3.8%/+5.4% at the two corners checked — 18.5/10.7
  ppm/°C aids-free vs 17.8/10.2 ppm/°C aided — confirming the ladder, not
  the aids, is the dominant cause). No decision record supersedes `0010`
  for this: the `< 20 ppm/°C` stretch *number* is unchanged, and `0010`'s
  pre-trim characterization stands as a historical reading on the superseded
  pre-trim core.
- **PSRR @ DC** misses the `> 60 dB` target at 8 of 45 schematic operating
  points, all at 3.63 V, worst **52.65 dB** at `bcs`/125 °C. No post-layout
  PSRR grid has run on the current extraction.
  [Characterization report](measurements/2026-12-26-characterization-report/README.md#current-results-on-the-resized-amplifier)
  · [Design issue #631](https://github.com/2AMLogic/sg13g2-bandgap/issues/631).
- **Output reference — re-cast by decision record
  [`0011`](spec/decision-records/0011-output-reference-row-disposition.md)
  (issue #221).** The row both keys declined is disposed by re-cast, not
  defence: the nominal is re-targeted from ~1.2 V to **1.050 V**, this
  core's own TC-null operating point (the one R1/R2 knob that closed the TC
  row in #134 sets both the output level and the PTAT gain; at the TC-null
  ratio the measured post-layout output is 1.04309–1.05667 V across the
  45-point PVT grid, nominal point 1.05048 V — holding 1.2 V instead is the
  measured 349–376 ppm/°C pre-retune core). Decision record 0011 set
  the untrimmed target at **±16% (3σ)**, derived
  from the N=300 mismatch Monte Carlo (3σ/mean 13.04% at typ/27 °C,
  12.09–14.60% across corner points) plus the corner-mean offset — an
  order of magnitude wider than the gf180/sky130 ±2% lines because this
  PDK's mismatch scatter is an order of magnitude larger than theirs. The
  buyer-facing accuracy is the **±0.5% trimmed** line (1-point trim at
  27 °C), backed by the new **Trim row** (range ≥ ±15%, resolution
  ≤ 0.25%/step) — the row shape the market key asked for, and the same
  re-cast shape both siblings ratified on their own numbers. The trim
  network behind the trimmed line **has landed** (**#229**, replacing the
  closed issue #9 as the tracker): a 255-unit binary-weighted `rppd`
  ladder in series with R1 (strap-decoded 1-point code, default 128 ≡
  the pre-trim 511 µm summing resistor — sizing and the
  correlated-coverage argument in
  [`design/bandgap_trim_network.md`](design/bandgap_trim_network.md)).
  The Trim row itself is **met on committed evidence**: measured range
  +29.6%/−29.8% and resolution 0.2327%/step across the full
  corner/supply grid at 27 °C (`sim/trim-coverage/`), exact binary
  weights, monotonic. The **±0.5% trimmed line is measured NOT met** on
  the same evidence: the N=300-per-point trim-domain mismatch MC with a
  modeled 1-point 27 °C trim (`sim/closed-loop-vref-trim-mc/`) reads
  3σ ≈ ±2.6% over −40…125 °C (≈30% of dies inside ±0.5%) — the 1-point
  trim centers every die at 27 °C (quantization-class residual) but the
  population's temperature drift retains a code-correlated spread, and
  the nominal die's own drift (~0.43%) already exceeds DR-0011's 0.20%
  budget input, which was derived from convergence-aided TC evidence
  (the aids-free A/B is documented in
  `sim/closed-loop-vref-boxtc-trim/README.md`). The spec row is **not
  relaxed**: the ±4.5% re-cast (PR #270, closed) was declined by operator
  ruling 2026-10-08 after both ratification keys refused it, and the
  disposition is the design fix tracked in **#303** (resize the core
  against mismatch and re-aim the trim, with one-point trim only per `0014`).
  The N=1,200 follow-up (#635) passes the untrimmed 3σ gate at all five
  mismatch points. The 95% lower bounds at 125 °C are **3.0782** at
  `bcs` and **3.2389** at `wcs`, up from 2.8845 and 2.8632 at N=300.
  Item 6 remains unmet because the trimmed row is a declared gap.
  [N=1,200 yield report](sim/closed-loop-vref-mc/records/20261121-195500-b03b10b7-yield-report.json).

See `0007` for full per-row evidence and the Output-reference-vs-TC trade-off,
`0008` for what the two-key review changed about the status above, and `0011`
for the Output-reference disposition and its derivations.

Supply row confirmed against SG13G2's actual device menu (1.2 V LV core /
3.3 V HV I/O — no 1.8 V-rated flavor exists in this PDK) — see
[`spec/decision-records/0002-supply-voltage-scope.md`](spec/decision-records/0002-supply-voltage-scope.md).
The bipolar-versus-parasitic device call for the core itself is recorded in
[`spec/decision-records/0001-bipolar-device-selection.md`](spec/decision-records/0001-bipolar-device-selection.md);
full porting analysis in [`spec/porting-plan.md`](spec/porting-plan.md).

Port parity note: the spec deliberately mirrors the gf180 and sky130
bandgaps — same block, three PDKs. Where SG13G2's devices make a target
inappropriate rather than merely harder, change it and record why.

Maturity ladder: tooling resolved → spec ratified → schematic simulated
across PVT → layout DRC/LVS-clean → post-layout re-verification → shuttle
seat → measured silicon. **Current position: tooling resolved; spec
ratified (see decision records above), five of six rows two-key reviewed
clean and the Output-reference row re-cast by the two-key-gated record 0011
(#221) rather than blocking the other five; schematic simulated across PVT,
pre- and post-layout (PEX);
the three leaf cells and the assembled top all report DRC `clean`/0
under the pinned SG13G2 deck, with zero top-level DRC waivers. The
curated-deck LVS reports show
`match` on `bandgap_amp` and `bandgap_startup`, `mismatch` on
`bandgap_core` and `bandgap_top` (#947, 2026-12-26, under the `klt 0.10.9`
pin with a 0.2 % design tolerance: startup `match`/0, core 15 findings /
10 error-severity, top 14 / 4 — the bend model reads the folded resistors
within 0.09 % of their cards and nothing is waived; the paragraph below
describes `bandgap_core` and
`bandgap_top` as of the pre-#907 re-mint: `bandgap_core` — its three
unrecognised `NPN13G2` devices,
klayout-tools#1242, permanent — and `bandgap_top`, whose re-mint
under the DR-0016 pin (against #561 step 1's
`rppd.sym`-derived reference) read 8 findings / 4 error-severity: the
resistor-class pairing regression that dominated every earlier mint
(klayout-tools#6313) is fixed at its root by the re-derived reference, and
the residual 4 are exactly the permanent `NPN13G2`
bipolar-recognition cause (the `rhigh` parameter delta was already closed
by #563's reference fix); `layout/README.md` holds the itemized
breakdown. The
`bandgap_top` PDK-runset LVS that T1 item 4 cites is still `mismatch` —
no MOS or HBT recognized (#380, #381). Verdict of record:
`manifests/sg13g2-bandgap.signoff.json`, `t1_met_count` 5 of 11.**

## Chipalooza

This repo also carries a second port of the same bandgap design onto IHP
SG13CMOS5L (a CMOS-only sibling process to SG13G2), targeting the
Chipalooza Challenge #2 brief. Schematic capture, PVT-cornered pre-layout
simulation, layout, and post-layout (PEX) PVT simulation are all done
(45/45 points PASS in every testbench, including the post-layout pass);
the assembled GDS is DRC-clean, and LVS reports a fully-attributed
`mismatch` against `klayout-tools`' curated SG13CMOS5L deck's documented
starter-scope gaps, not a real circuit defect. See
[`docs/chipalooza/challenge-2-proposal.md`](docs/chipalooza/challenge-2-proposal.md)
for the full proposal: positioning, I/O budget, functional description, a
spec table re-derived from the SG13CMOS5L `sim/` evidence, a bench test
plan for measured silicon, and the complete per-stage sign-off breakdown.
Tracked by issue #63 (parent) and its phase/follow-on issues
(#64-#67, #73, #74, #76, #81, #84).

## Repo layout

```
spec/          ratified spec + decision records
design/        schematics / netlists (xschem)
sim/           testbenches + PVT corner results (ngspice)
layout/        GDS + DRC/LVS reports (klayout-tools driven)
measurements/  supplementary quantitative analysis (characterization reports, design studies); no silicon yet
```

## Reproducing the results

Every committed result has a documented re-derivation from a clean checkout;
the exact commands live next to the artifact they reproduce. Prerequisites for the
design/simulation paths: an SG13G2 PDK install pinned as in
[`sim/pdk.json`](sim/pdk.json) (`IHP-Open-PDK` `v0.3.0`, `PDK_ROOT` pointing
at the directory holding `ihp-sg13g2/`), `xschem`, and `ngspice` with the
OSDI models built by `sim/tools/build-osdi.sh`.

- **Netlists** (`design/netlist/*.spice` from `design/*.sch`): the headless
  `xschem -n -x -q -r` commands in
  [`design/README.md`](design/README.md#running-xschem--regenerating-the-netlist).
- **Simulation results** (`sim/<experiment>/records/`): each experiment's
  `run_*.sh` opens with its cold-start invocation, and its `README.md`
  states the rationale and pass criteria; the index of experiments is in
  [`sim/README.md`](sim/README.md). Grids can also be expressed as `klt sim`
  requests (`sim/README.md`, "Corner-grid harness").
- **Layout, DRC, LVS, PEX** (`layout/`): `layout/<cell>/generate.py` draws
  each GDS and [`layout/README.md`](layout/README.md) documents the `klt`
  invocations behind the committed reports.
- **Tier verdict** (`manifests/`): `klt signoff --manifest
  manifests/sg13g2-bandgap.json --format json`, per
  [`manifests/README.md`](manifests/README.md).

## Continuous integration

A `hygiene` workflow (`.github/workflows/hygiene.yml`) runs on every push and
pull request. It checks that decision records in `spec/decision-records/`
follow `TEMPLATE.md`'s required sections, that `design/`, `sim/`, `layout/`,
and `measurements/` follow this repo's `README.md` convention, and that the
committed **evidence** is well-formed, self-consistent, append-only and fresh:

```bash
python3 .github/scripts/check_evidence_formats.py       # what CI runs
python3 .github/scripts/test_check_evidence_formats.py  # the checker's self-test
```

Every `sim/` record is checked against the convention in
[`sim/README.md`](sim/README.md) — including that its `N/M points PASS`
headline agrees with its own parsed CSV and its own raw per-point logs — and
every `layout/` DRC/LVS/PEX report is checked against the sha256 of the input
it says it consumed, because *staleness is failure*. It does not yet validate
characterization artifacts (there is no silicon yet). Full scope, known gaps
and the waiver mechanism for known-stale reports:
[`.github/workflows/README.md`](.github/workflows/README.md).

## License

Apache License 2.0 — see [LICENSE](LICENSE).
