# 0018: Loop-gain solve quality — a ripple-rejected sweep may publish its margin only if it is invariant under re-solve; record the resized amplifier's 11.2° at `wcs`/125 °C/2.97 V

- **Status**: proposed — awaiting operator ratification (issue #970 carries
  `loom:operator`); until ratified the #289 gate's verdict stands unchanged
- **Date**: 2026-12-26
- **Decided by**: (pending) operator; recorded by the Loom Builder agent, issue #970

## Context

The #289 gate rejects a loop-gain sweep whose |T| departs from its 3-point
median by more than 1.0 dB anywhere in 10–200 MHz (`ripple_db`), because
issue #271 showed that the `np` deck reads a numerically corrupted response
under SPARSE 1.3 with the 1e9 H `Lbreak` (36.3° at the anchor, where the
probe deck reads 95.8°). Issue #970 found the same rejection on the committed
amplifier (XMN1-4 40u/4u) at `wcs`/125 °C/2.97 V — ripple 12.67 dB — and
blocked #638 and #974 on it. The study
[`sim/loop-gain-phase-margin/invariance/`](../../sim/loop-gain-phase-margin/invariance/README.md)
established that this rejection is a false positive:

- The response is invariant. Re-solved under KLU, with the inductor removed,
  and with sensing-only sources added under KLU, it changes by ≤ 0.24 dB and
  0.84° over 1 Hz–200 MHz and its margin by 0.0067°: **PM 11.2° at 11.74 MHz**,
  DC gain 55.7 dB. The ripple is a real transmission zero, −54.5 dB at
  15.61 MHz and ~300 kHz wide, which the `dec 30` grid samples at one point.
  A `dec 300` grid makes the metric worse (20.4 dB), as a real notch would.
- The #271 control is not invariant: the same deck reads 36.30° (SPARSE +
  Lbreak), 95.49° (KLU), 95.49° (no inductor) and −42.59° (its SPARSE twin).
  The corruption is specific to SPARSE 1.3 on the 1e9 H matrix; every
  remedied solve of that circuit gives 95.49° and a −0.69 dB notch at
  46.4 MHz, not the −21.59 dB at 584 MHz the README quotes from it.
- The time domain agrees with the AC solve: a 10 nA step into `fb` rings at
  11.63 MHz (AC crossover 11.74 MHz) and decays with τ = 313 ns; 100 nA scales
  linearly. The loop is stable with low margin. The pre-resize amplifier
  reads 96.0° at the same corner: the mirror resize costs ~85° of phase
  margin there.
- Above 200 MHz the SPARSE + Lbreak sweep is noise in both classes (its own
  re-solve on a finer grid moves by 0.12 dB at 30–100 MHz and 1–6 dB above
  500 MHz); `notch_min_db`/`notch_min_hz`/`n_crossings` read from it above
  that band are not evidence.

The gate cannot tell these two classes apart, and its "no retry, fail closed"
rule leaves a real low-margin corner unpublished — the one case where a
reader most needs the number.

## Decision

1. **The gate stays.** `RIPPLE_MAX_DB` is still 1.0 dB, the pass bar is still
   PM > 0° at the first falling crossing, and a rejected sweep still
   publishes no margin by default. Nothing in this record relaxes a threshold.
2. **A ripple-rejected sweep gains one way to be published: invariance under
   re-solve.** `tools/solve_quality_invariance.py` re-solves the same deck as
   `klu` (KLU solver), `nol` (no `Lbreak`; `Vtest` alone bridging
   `fb_src`/`fb_load`) and `twin_klu` (four sensing-only B-sources, under
   KLU). If all three agree with the rejected sweep on
   - the printed op `v(fb_load)` within 10 µV and the 1 Hz gain within 0.01 dB,
   - |T| within 1.0 dB and phase within 10° at every point of 1 Hz–200 MHz,
   - the published margin within 2° and the crossover within 5 % (status equal),

   the point is recorded with `quality=ok`, a new CSV column
   `invariance=ok`, its `ripple_db` and the measured `pm_deg`/`crossover_hz`,
   and judged by the unchanged bar. If any gating variant disagrees, or the
   test cannot run, the point stays `FAIL`, `quality=inconclusive`,
   `invariance=fail|untested`, as today. The plain SPARSE `twin` is reported
   in the CSV (`twin_agrees`) and never gates: that solve can itself be the
   corrupted one (measured on the pre-resize attribution deck: 96.0° base,
   95.5° under every remedy, 100.0° for the SPARSE twin).
3. **Where it runs.** `run_pvt_sweep.sh` and `tools/klt_trim_axis.py` call
   the test only for points the ripple gate rejects (four extra solves per
   rejected point; clean points cost nothing). Committed records are not
   re-read: the column is empty for them and their verdicts stand.
4. **Recorded facts.** On the committed amplifier the loop at
   `wcs`/125 °C/2.97 V is stable with phase margin 11.2° at 11.74 MHz (closed
   loop: ring at 11.6 MHz, τ = 313 ns), against 96.0° before the XMN1-4
   resize. A 1 µA current step into `fb` drives a sustained large-signal
   oscillation while applied (the output-driven tail XMTAIL loses its
   current on a ≳0.2 V output excursion); the equilibrium is unchanged and
   recovers on release. No spec row covers it; it is disclosed, not filed.

## Alternatives considered

- **Raise `RIPPLE_MAX_DB` or exclude the notch band** — masks corrupted
  solves as well as real notches; #289's threshold is calibrated and stays.
- **Switch the bench deck to KLU, or drop the inductor, and keep the gate
   as is** — removes this corruption mechanism but detects nothing, moves
  every clean number too (96.00° → 95.49° at this corner), and re-mints the
  deck of record; #974 may adopt it separately once the grid is re-run.
- **A transient ring-down criterion instead of the AC loop gain** — it
  measures the same stability a different way at ~5 min per corner and is
  not the quantity the bench's records carry; kept as the cross-check.
- **A finer AC grid** — makes the ripple metric worse on a real notch
  (12.7 → 20.4 dB) and does not converge #271's corrupted solves either.
- **Gate on the SPARSE twin alone (#271's own probe perturbation)** — fails
  physical responses whose twin matrix happens to corrupt.

## Consequences

- #974 can re-run the grid on the resized amplifier once this is ratified:
  the `wcs`/125 °C/2.97 V point publishes 11.2° instead of FAIL, and any
  genuinely corrupted point still fails closed.
- The thin margin is now on record for #638/#971: DR-0017's "phase margin is
  a binding constraint" applies with 11° in hand, not unknown.
- The test is calibrated on two classes at one corner; its tolerances sit in
  the measured gap (0.36 dB / 2.0° / 0.51° against 13.4 dB / 93° / 59°) and
  `test_solve_quality_invariance.py` asserts that gap on the committed
  sweeps. It does not detect a corruption that survives KLU and the
  inductor's removal, nor a smooth-but-wrong response — the limits #289
  already states for the ripple metric apply here too.
- `notch_min_db`, `notch_min_hz` and `n_crossings` from a SPARSE + Lbreak
  sweep are trustworthy only below 200 MHz; readers of older records should
  discount HF values (the #271 anchor's −21.59 dB at 584 MHz is one).
- Four extra ngspice solves per rejected point; rejected points are rare
  (none in the last gated grid on the old amplifier).
