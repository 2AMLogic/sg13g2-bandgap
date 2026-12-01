# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-10-01

- **PR #266**: feat: trim network for the core's R1/R2 divider (DR-0011 Trim row) + evidence
- **PR #274**: test(sim): refresh 9 schematic-DUT experiments against the trim-bearing core
- **PR #276**: layout: re-draw the summing resistor as #229's trim ladder, re-run DRC/LVS/PEX
- **PR #279**: sim: settle the corner-grid harness (klt sim) and the D2 mask-option disposition (#275)
- **Issue #275** (closed): Re-run the five PEX experiments against the trim-bearing extraction (#272's scope item 3/4) — needs a corner-grid harness this host may run
- **Issue #272** (closed): Re-layout and re-extract the block against the trim-bearing core, then refresh the 5 PEX experiments
- **Issue #264** (closed): Refresh sim/ evidence against the trim-bearing core netlist (post-#229)
- **Issue #229** (closed): Design the trim network obligated by the re-cast Output-reference row (DR-0009: range >= +/-15%, <= 0.25%/step, 1-point @ 27C)

