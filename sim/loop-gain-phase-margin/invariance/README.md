# Solve-invariance study — the rejected loop solve at `wcs`/125 °C/2.97 V (issue #970)

Single-corner evidence for [issue #970](https://github.com/2AMLogic/sg13g2-bandgap/issues/970):
the loop-gain solve of the committed amplifier (XMN1-4 `w=40u l=4u`) at
`wcs`/125 °C/2.97 V is **rejected** by the #289 ripple gate (12.67 dB against
1.0 dB) and that rejection is a **false positive**: the response is a property
of the circuit, not of the matrix's factorisation. The circuit has a real,
54 dB-deep transmission zero at 15.6 MHz, a real phase margin of **11.2° at
11.7 MHz** (down from 96° on the pre-resize mirror), and its closed loop is
**stable**. Nothing under `records/`, `corners/`, `netlist-snapshots/` or
`design/` is touched; the gate, its 1.0 dB threshold and the pass bar are
unchanged. What this study adds is a way to tell a corrupted solve from a
resolved feature, and the finding that the resized amplifier's margin at this
corner is thin.

These are **local single-corner probes, not records** (the dispatch-host rule
in [`../../README.md`](../../README.md)): sixteen `ngspice -b` loop-gain runs
and three closed-loop transients, ngspice 47, PDK pin per
[`../../pdk.json`](../../pdk.json), 2026-12-26.

## 1. The cause, in one paragraph

The ripple metric is the largest single-point departure of |T| from its
3-point median over 10–200 MHz. On the resized amplifier, |T| has a notch
**34–55 dB deep and about 300 kHz wide** at 15.6 MHz (§3); the bench's
`dec 30` grid samples it at one point, 15.85 MHz, where |T| reads −27.8 dB
between −15.1 dB and −12.8 dB — a 12.7 dB "ripple" that is the notch itself,
sampled coarsely. A finer grid makes the metric worse, not better (20.4 dB at
`dec 300`), as any real narrow feature would. The notch is not numerical: it
survives every change that would move a corrupted solve (§2), and the
closed-loop transient rings at the frequency the AC solve predicts (§4).

## 2. The invariance test

[`../tools/solve_quality_invariance.py`](../tools/solve_quality_invariance.py)
re-solves one deck four ways that cannot change a physical response: `klu`
(the KLU solver instead of SPARSE 1.3), `nol` (the 1e9 H `Lbreak` removed;
`Vtest` alone still bridges `fb_src`/`fb_load`, so T = v(fb_src)/v(fb_load)
is the same ratio), `twin_klu` (four sensing-only B-sources added, under
KLU) — all three gating — and `twin` (the same B-sources under the base's
own SPARSE + Lbreak solve), reported but **not** gated because that solve
can itself be the corrupted one. It compares the printed op, the 1 Hz gain,
|T| and phase over 1 Hz–200 MHz, and the published margin read with the
bench's own `find_crossover.awk`.

Three decks, each the complete `bandgap_core` + `bandgap_amp` +
`bandgap_startup` at `wcs`/125 °C/2.97 V, code 128, seeds from
`closed-loop-startup` `20261118-082945-3e600d97`:

| deck | amplifier | gate | base PM | `klu` / `nol` / `twin_klu` PM | band Δ (dB, °) | verdict |
|---|---|---|---:|---:|---|---|
| `xmn435` | XMN1-4 **40u/4u** (= `design/` @ `1a13e216`) | REJECT 12.6664 | 11.2056° | 11.2123° | 0.24 / 0.84 | **INVARIANCE OK** → rejected-invariant |
| `asbuilt` | XMN1-4 10u/1u (pre-resize) | OK 0.1339 | 96.0038° | 95.4904° | 0.31 / 1.40 | INVARIANCE OK → gate-ok |
| `np` | XMN1-4 10u/1u, the bench's own template (the #271 anchor) | REJECT 15.0336 | **36.3046°** | **95.4904°** | **13.6 / 93.1** | **INVARIANCE FAIL** → rejected-corrupted |

Full table with every variant and delta: [`results/invariance-results.tsv`](results/invariance-results.tsv).

- **The rejected solve is invariant.** Its three gating variants agree with
  it to 0.24 dB and 0.84° over 1 Hz–200 MHz, and move the published margin by
  0.0067° and 0.004 %. The SPARSE twin agrees too (0.36 dB, 0.0028°).
- **The #271 control is not.** The same circuit reads 36.30° under SPARSE +
  Lbreak, 95.49° under KLU, 95.49° with no inductor and **−42.59°** with the
  SPARSE twin — three different "margins" for one circuit. The committed
  36.3° (and the −21.59 dB notch the README quotes at 584 MHz) is the
  SPARSE + Lbreak solve; every remedied solve gives 95.49° and a −0.69 dB
  notch at 46.4 MHz, which is what the probe-deck record
  `20261003-180919-2addad0` (95.76°) and the attribution probe (96.00°) saw.
- **Which solve is corrupted is a property of the matrix, in both
  directions.** The `asbuilt` deck's own SPARSE solve is fine (its variants
  agree) but its SPARSE twin reads 100.0° with a 13.4 dB / 147° departure:
  there the twin is the corrupted one. That is #271's "the matrix decides
  which codes corrupt", and why the plain twin is diagnostic only. The
  corruption is specific to **SPARSE 1.3 on the 1e9 H matrix**: `klu`,
  `nol` and `twin_klu` are identical to each other to four digits in every
  row of the table.
- **The band stops at 200 MHz because above it the base deck is noise.**
  Re-solving the `xmn435` deck on a 10× finer grid changes its own points by
  0.003 dB below 10 MHz, 0.03 dB at 10–30 MHz, 0.12 dB at 30–100 MHz,
  0.75 dB at 100–300 MHz and 1–6 dB above 500 MHz (the inductor's matrix
  entry is jωL, 6×10¹⁸ at 1 GHz). `hf_max_dmag_db` in the TSV carries this;
  `notch_min_db`/`notch_min_hz` and `n_crossings` read from a SPARSE +
  Lbreak sweep above 200 MHz are not evidence. The `xmn435` row's "notch
  −27.79 dB at 15.85 MHz, 2 crossings" sits inside the band and stands.

Tolerances (1.0 dB, 10°, 2° PM, 5 % crossover, 10 µV op, 0.01 dB DC gain)
sit in the gap between the two committed classes — 0.36 dB / 2.0° / 0.51°
physical against 13.4 dB / 93° / 59° corrupted — the way #289 placed its
1.0 dB; `test_solve_quality_invariance.py` asserts the gap.

## 3. What the response is

`xmn435`, SPARSE + Lbreak, `dec 30` and `dec 300`
([`results/ac/`](results/ac/)):

| | `dec 30` | `dec 300` |
|---|---|---|
| gate | REJECT, ripple 12.6664 dB | REJECT, ripple 20.3837 dB |
| crossover / phase margin | 11.7363 MHz / **11.2056°** | 11.7450 MHz / 11.2043° |
| DC gain | 55.7367 dB | 55.7367 dB |
| notch | −27.79 dB at 15.849 MHz (one sample) | **−54.54 dB at 15.6075 MHz** |
| crossings | 2 | 7 |

On the fine grid the notch is a continuous V: −19.4 (15.02 MHz), −24.1,
−33.6, −54.5 (15.61 MHz), −24.4, −20.1, −17.2 dB (16.47 MHz), with the phase
falling 175° across it (+9.5° to −165.3°) — a lightly damped zero pair. The
shape around it is a two-pole roll-off: DC gain 55.7 dB, a dominant pole
near 0.47 MHz (the output node's R<sub>o</sub>C — XMN3's `l=4u` raised its
r<sub>o</sub> fourfold), −45 dB/decade from 1 to 14 MHz, phase flat at 11–12°.
Beyond the notch |T| recovers to +4.4 dB and stays flat to 1 GHz under every
remedied solve: that is the capacitive divider between the two sides of the
injection point (|T|<sub>∞</sub> = −C<sub>load</sub>/C<sub>src</sub>), the
same plateau the pre-resize passing solve shows at +4.3 dB, with phase at
180° — far from the +1 the Nyquist test looks for. On the Nyquist plot the
response first reaches the unit circle at 11.2°, above the real axis, and
crosses it to the left of +1, inside the unit circle.

What the pre-resize amplifier reads at the same corner, same generator: 96.00°
at 40.5 MHz. **The mirror resize costs about 85° of phase margin here.** The
loop stays stable; it is the same low-margin family the #631 screen saw when
it scaled lengths elsewhere in the amplifier.

## 4. The time-domain cross-check, and the 1 µA step

Closed-loop transients of the same circuit (no loop break), a current step
into `fb` applied from 1 µs to 3 µs, `tran 0.5n 5u 0 1n`, built by
[`mktran.py`](mktran.py) from the PSRR probe deck and read by
[`ringdown.py`](ringdown.py) ([`results/tran/`](results/tran/)):

| step into `fb` | ring | decay τ | fb / vref after settling | fb p-p per 0.5 µs window | after release |
|---|---|---:|---|---|---|
| 10 nA | 11.63 MHz | 313 ns | +0.52 mV / −1.79 mV | 1.46 mV → 325 µV → 63 µV → 12 µV | same decay, fb within 7 µV at 4.5–5 µs |
| 100 nA | 11.11 MHz | 302 ns | +5.39 mV / −18.3 mV (×10.4) | 14.8 mV → 2.86 mV → 555 µV → 107 µV | fb within 71 µV |
| **1 µA** | — | — | **no settled point** | **0.55 V → 0.37 V → 0.31 V → 0.31 V** | 0.21 V → 50 mV → 11 mV → 2.2 mV |

- **The AC solve is the circuit.** The 10 nA step rings at 11.63 MHz where
  the AC crossover is 11.74 MHz, and decays with τ = 313 ns: the closed-loop
  pole pair a two-pole loop with coincident poles near 0.46 MHz and T₀ = 630
  puts at 11.7 MHz with σ = 2.9×10⁶ s⁻¹. A 10 nA and a 100 nA step scale
  linearly (×10.4), so this is the small-signal response, and it decays.
- **The 1 µA step is a large-signal limit cycle, not an instability of the
  operating point.** While the current is applied the circuit oscillates
  without decaying: `fb` 2.107–2.466 V (base 2.182), `vref` 0.578–1.112 V
  (base 1.049), the amp's tail node 1.44–1.82 V (base 1.76), `d1`/`d2`
  0.466–0.553 V (base 0.565), maxima 93–114 ns apart. The step charges the
  `fb` node's ~0.2 pF (10 nA × 30 ns / 1.3 mV) during the loop's ~50 ns
  reaction time: 100 nA gives 15 mV and stays linear, 1 µA gives 250 mV in
  50 ns. An excursion of that size on `fb` is an excursion on **XMTAIL's
  gate** — the amplifier's tail current source is driven by its own output —
  so the input pair's current collapses with the output, the loop loses its
  gain before it can correct, and the recovery repeats the cycle. On release
  the equilibrium returns with the small-signal constant (0.21 V → 50 → 11 →
  2.2 mV per 0.5 µs; `fb` within 1.2 mV at 4.5–5 µs). The bandgap never
  injects current into `fb`; its verified transients perturb `vdd`, and the
  startup bench passes on this amplifier. This is recorded here as a
  disclosed large-signal property of the output-driven tail, not filed as a
  defect: no spec row or testbench exercises it.

## 5. What this does and does not settle

- Settled: the #289 rejection at `wcs`/125 °C/2.97 V on the 40u/4u mirror is
  a resolved feature; the margin the solve carries is 11.2°, and the loop is
  stable in the time domain. Under the gate as it stands the point is still
  **inconclusive**: the gate publishes nothing from a rejected sweep. Whether
  a `rejected-invariant` solve may publish its margin is
  [DR-0018](../../../spec/decision-records/0018-loop-gain-solve-invariance.md)
  (proposed), which needs operator ratification; this study does not relax
  anything.
- Settled: #271's 36.3° and the −21.59 dB "notch" were the SPARSE + Lbreak
  solve; the invariance test catches that class.
- Not here: the other 44 PVT points on the resized amplifier (each needs the
  same test; #974 re-runs the grid), a grid record (this is single-corner),
  and any change to the amplifier (#638, #971). The low margin is a fact for
  those issues to weigh, per DR-0017's "phase margin is a binding constraint".

## 6. Reproduce

```sh
source sim/env.sh
sim/loop-gain-phase-margin/invariance/run_study.sh --only ac,fine            # 16 solves, ~1-20 min
sim/loop-gain-phase-margin/invariance/run_study.sh --only tran --steps 10n   # ~5 min each step
python3 sim/loop-gain-phase-margin/tools/test_solve_quality_invariance.py    # replays the committed sweeps
python3 sim/loop-gain-phase-margin/invariance/check_amp_cards.py \
  sim/loop-gain-phase-margin/invariance/decks/xmn435_wcs_125c_2.97v.spice \
  design/netlist/bandgap_amp.spice fb_src sns2 sns1                          # 9 of 9 match @ 1a13e216
```

The script regenerates every row of `results/` from an empty scratch
directory: `xmn435` and `asbuilt` through
[`closed-loop-psrr/attribution/gen_probe_deck.py`](../../closed-loop-psrr/attribution/gen_probe_deck.py)
`--loop-gain` (the issue's own probe command), `np` through
`../run_klt_trim_axis.sh --anchor`, then `solve_quality_invariance.py check`
on each. The three stages share one `--work DIR` and can run concurrently.
The committed results were produced that way (the stages run side by side
on one host); every number reproduced across three independent runs.

Files: [`decks/`](decks/) are the `${PDK_ROOT}`-tokened decks that ran
(`@@AC_OUT@@` / `@@TRAN_OUT@@` are the `wrdata` paths);
[`results/ac/`](results/ac/) the 16 sweeps (`<deck>_<variant>.ac.txt`, the
`dec 300` one as `xmn435_fine.ac.txt`); [`results/tran/`](results/tran/)
the ring-down summaries and every 20th sample of each waveform.

### Reading the decks against `design/`

`decks/xmn435_wcs_125c_2.97v.spice` carries `design/netlist/bandgap_amp.spice`
@ `1a13e216` device for device (`check_amp_cards.py`: 9 of 9; only the
interface nodes are renamed, `out`→`fb_src`, `in_p`→`sns2`, `in_n`→`sns1`),
the trim-bearing core at code 128 and the startup circuit, on the frozen
pre-resize PSRR body the attribution study defined (`gen_probe_deck.py`'s
`xmn435` variant applies the resize). `decks/np_wcs_125c_2.97v.spice` is the
#271 control from `testbench/tb_loop_gain.spice.tmpl`, which still has the
10u/1u cards; it is a control for the corrupted class, not a measurement of
the committed amplifier.
