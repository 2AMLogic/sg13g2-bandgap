#!/usr/bin/env python3
"""Ring-down / step-response analysis of a closed-loop current-step transient.

usage: ringdown.py <tran.txt> <step_a> [--downsample N <out.txt>]

<tran.txt> is mktran.py's `wrdata` (t v(fb) t v(vref) t v(d1) t v(d2) t
v(pn) t v(tail)); the step is applied 1 us .. 3 us. Prints one `key=value`
line per quantity and a short table:

  base_fb_v, base_vref_v        mean over 0.9-1.0 us (pre-step)
  ring_f_hz                    from consecutive fb extrema: 1 / (2 x median
                               spacing), over the extrema of the first 0.6 us
                               after the step (extrema alternate max/min)
  ring_tau_s                   least-squares decay of ln(amplitude) of the
                               max/min pairs over the same span, amplitude
                               being half the pair's peak-to-peak
  dc_fb_v, dc_vref_v           fb / vref deviation averaged over 2.8-3.0 us
  z_dc_ohm                     dc_fb_v / step_a (the closed-loop dc impedance
                               the loop presents at fb)
  first_window_p_p_v,          fb peak-to-peak over 1.0-1.5 us and over the
last_window_p_p_v              last 0.4 us before release (2.6-3.0 us)
  sustained                    yes when the last window still exceeds 10 % of
                               the first (a limit cycle held by the applied
                               current), else no (the response decayed)
  recover_fb_v, recover_vref_v max |deviation| over 4.5-5.0 us (2 us after
                               release), with the per-0.5 us decay factors

With --downsample every Nth row is written to <out.txt> (evidence copy).
"""
from __future__ import annotations

import math
import statistics
import sys

T_STEP, T_REL = 1e-6, 3e-6
RING_SPAN = (1.0e-6, 1.6e-6)


def load(path: str) -> list[list[float]]:
    rows = []
    for line in open(path, encoding="utf-8"):
        p = line.split()
        if len(p) >= 12:
            rows.append([float(x) for x in p[:12]])
    if len(rows) < 100:
        sys.exit(f"ringdown.py: {path} has {len(rows)} usable rows")
    return rows


def mean(rows, t0, t1, col):
    v = [r[col] for r in rows if t0 <= r[0] <= t1]
    if not v:
        sys.exit(f"ringdown.py: no samples in {t0:.2e}..{t1:.2e} s")
    return sum(v) / len(v)


def peak_to_peak(rows, t0, t1, col):
    v = [r[col] for r in rows if t0 <= r[0] <= t1]
    return max(v) - min(v)


def extrema(rows, t0, t1, col):
    out = []
    for i in range(1, len(rows) - 1):
        if not (t0 <= rows[i][0] <= t1):
            continue
        a, b, c = rows[i - 1][col], rows[i][col], rows[i + 1][col]
        if (b - a) * (c - b) < 0:
            out.append((rows[i][0], b))
    return out


def ring(rows, base):
    ex = extrema(rows, *RING_SPAN, col=1)
    if len(ex) < 4:
        return None, None, len(ex)
    gaps = [(t2 - t1) for (t1, _), (t2, _) in zip(ex, ex[1:])]
    period = 2.0 * statistics.median(gaps)
    amps = []
    for (t1, v1), (t2, v2) in zip(ex, ex[1:]):
        amps.append((0.5 * (t1 + t2), 0.5 * abs((v2 - base) - (v1 - base))))
    amps = [a for a in amps if a[1] > 0.05 * amps[0][1]]
    if len(amps) < 3:
        return 1.0 / period, None, len(ex)
    n = len(amps)
    mx = sum(t for t, _ in amps) / n
    my = sum(math.log(a) for _, a in amps) / n
    sxx = sum((t - mx) ** 2 for t, _ in amps)
    sxy = sum((t - mx) * (math.log(a) - my) for t, a in amps)
    slope = sxy / sxx
    return 1.0 / period, (-1.0 / slope if slope < 0 else float("inf")), len(ex)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    rows, step_a = load(argv[0]), float(argv[1])
    ds = None
    if len(argv) == 5 and argv[2] == "--downsample":
        ds = (int(argv[3]), argv[4])
    elif len(argv) != 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    base_fb = mean(rows, 0.9e-6, 1.0e-6, 1)
    base_vref = mean(rows, 0.9e-6, 1.0e-6, 3)
    f_hz, tau, n_ex = ring(rows, base_fb)
    dc_fb = mean(rows, 2.8e-6, 3.0e-6, 1) - base_fb
    dc_vref = mean(rows, 2.8e-6, 3.0e-6, 3) - base_vref
    first = peak_to_peak(rows, 1.0e-6, 1.5e-6, 1)
    last = peak_to_peak(rows, 2.6e-6, 3.0e-6, 1)
    rec_fb = max(abs(r[1] - base_fb) for r in rows if 4.5e-6 <= r[0] <= 5.0e-6)
    rec_vref = max(abs(r[3] - base_vref) for r in rows if 4.5e-6 <= r[0] <= 5.0e-6)
    fields = {
        "step_a": f"{step_a:.3g}", "base_fb_v": f"{base_fb:.6f}",
        "base_vref_v": f"{base_vref:.6f}", "ring_f_hz": f"{f_hz:.5e}" if f_hz else "none",
        "ring_tau_s": f"{tau:.4e}" if tau else "none", "ring_extrema": str(n_ex),
        "dc_fb_v": f"{dc_fb:+.4e}", "dc_vref_v": f"{dc_vref:+.4e}",
        "z_dc_ohm": f"{dc_fb / step_a:.4e}",
        "first_window_p_p_v": f"{first:.4e}", "last_window_p_p_v": f"{last:.4e}",
        "sustained": "yes" if last > 0.1 * first else "no",
        "recover_fb_v": f"{rec_fb:.3e}", "recover_vref_v": f"{rec_vref:.3e}",
    }
    print("RESULT " + " ".join(f"{k}={v}" for k, v in fields.items()))
    print("window   t0-t1 us        fb p_p (V)    vref p_p (V)")
    for k in range(8):
        t0 = 1.0e-6 + 0.5e-6 * k
        print(f"  {k + 1}   {t0 * 1e6:4.1f}-{(t0 + 0.5e-6) * 1e6:4.1f}   "
              f"{peak_to_peak(rows, t0, t0 + 0.5e-6, 1):.4e}    "
              f"{peak_to_peak(rows, t0, t0 + 0.5e-6, 3):.4e}")
    if ds:
        n, out = ds
        with open(out, "w", encoding="utf-8") as fh:
            fh.write("# t(s) v(fb) _ t v(vref) _ t v(d1) _ t v(d2) _ t v(pn) _ t v(tail); "
                     f"every {n}th row of the wrdata file, step_a={step_a:g} A\n")
            for r in rows[::n]:
                fh.write(" ".join(f"{x:.6e}" for x in r) + "\n")
        print(f"wrote {out} ({len(rows[::n])} of {len(rows)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
