# Issue #638 sizing screen on the 40u/4u mirror baseline (partial)

Base: `aa45c998`, 2026-12-25. These are **local single-corner probes, not
records**. No 45-point grid ran: three `klt sim --batch-set` submissions all
ended `not_launched` or capacity-refused. Nothing in `design/` changed.

Method: the live bench body
(`../testbench/closed_loop_psrr.body.spice.tmpl`), with seeds from the newest
`closed-loop-startup` record, and only the named amp PMOS cards rewritten.
The as-built point reproduces record `20261224-193044-632df2cd`
(52.655 dB at `bcs`/125 °C/3.63 V).

## DC PSRR, `bcs`/125 °C/3.63 V (row: > 60 dB)

Sizes are in µm. XMP3/XMP4 (or XMP1/XMP2) change together unless one is named.

| change | dB | change | dB |
|---|---:|---|---:|
| as-built | 52.65 | XMTAIL w=5 | 48.60 |
| XMP3/4 w=5 | **90.55** | XMTAIL w=20 | **81.64** |
| XMP3/4 w=8 | 55.92 | XMTAIL l=1.5 | 49.34 |
| XMP3/4 w=20 | 47.09 | XMTAIL l=2 | 48.11 |
| XMP3/4 l=2 | 66.20 | XMTAIL 20/2 | 51.46 |
| XMP3/4 l=1.5 | 63.37 | XMTAIL 5/0.5 | 57.84 |
| XMP3/4 20/2 | 54.41 | XMP1/2 w=40 | 54.19 |
| XMP3/4 0.7 µm L | 48.34 | XMP1/2 w=60 | 54.93 |
| XMP4 w=9 / 11 / 12 | 54.49 / 51.86 / 51.64 | XMP1/2 40/2 | 52.43 |
| XMP4 l=1.5 | 57.09 | XMP3/4 15/1.5 | 53.81 |

## Second binding corner, `fs`/125 °C/2.97 V

| as-built | XMTAIL w=20 | XMP3/4 w=5 |
|---:|---:|---:|
| 78.79 | 66.97 | 67.11 |

## Stability at `wcs`/125 °C/2.97 V

The Middlebrook AC solve is **rejected by the solve-quality gate on the
as-built amp** (ripple 12.7 dB, nominal PM 11.2°). It is also rejected for
XMTAIL w=15 and w=20 and for XMP3/4 w=7, w=8 and l=1.5, with sparse and KLU
alike (checked on w=7). XMP3/4 w=5 produced no gate verdict. So the gated
loop solve cannot currently qualify any candidate, or the baseline.

A closed-loop transient does decide small-signal stability: a 10 nA current
step into `fb`, `tran 1n 6u 0 10n`, with `fb` peak-to-peak per window.

| amp | 1.0–1.5 µs | 2–2.5 µs | 3–3.5 µs | 5.5–6 µs |
|---|---:|---:|---:|---:|
| as-built | 1.4 mV | 93 µV | 5.3 µV | 10 nV |
| XMTAIL w=20 | 0.91 mV | 142 µV | 22 µV | 0.2 µV |
| XMP3/4 w=5 | 1.4 mV | 22 µV | 0.36 µV | 0 |

All three decay. With a **1 µA** step, the as-built amp swings `fb` by about
0.5 V and `vref` by about 0.6 V while the current is applied, and recovers
after release. That large-signal behaviour was not examined further, and the
candidates were not run at 1 µA.

## Next

1. Run the 45-point grid for XMP3/4 w=5 (and XMTAIL w=20 as the alternative):
   `gen_screen.py` writes the requests; see its docstring. Request generation
   has been run; `--collect` has not yet seen a completed report.
2. Check sensitivity before choosing. The result is a near-cancellation
   (DR-0017): XMP3/4 w = 5 / 8 / 10 reads 90.5 / 55.9 / 52.7 dB, so mismatch
   and extraction could move the margin a lot.
