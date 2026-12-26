# closed-loop-vref-mc — per-device mismatch read-out for seed parity (issue #967)

A recorded `(seed, draw_index)` of the mismatch Monte Carlo did not reproduce
across platforms: the fleet's nominal draws 0-2 of tree `b03b10b7` are
1.031189 / 1.087442 / 1.039954 V, and a local macOS arm64 run of the same deck
read 1.154225 / 0.9963375 / 1.072574 V (#440). Nothing recorded *what* differed:
the random values the PDK's parse-time `agauss()`/`gauss()` expressions landed
on, or the solution of the same values. This directory records the first half
on Linux x86_64, so someone on another platform can tell which it is. It holds
the Linux side of that comparison only: **no macOS run was made here, and the
cause of the mismatch is still unknown.**

Every number below is ONE local `ngspice -b` on ONE deck (a single `.op`, which
is all a dispatch host allows); there is no grid and no batch path. The
campaign itself is [`../run_klt_sim.sh`](../run_klt_sim.sh); its records are
untouched.

## How to reproduce

```sh
source sim/env.sh                       # PDK_ROOT, with sim/tools/build-osdi.sh's OSDI models built
R=sim/closed-loop-vref-mc/seed-parity/results
S=sim/closed-loop-vref-mc/seed-parity

# Tree b03b10b7, nominal draw 0 (seed 20260909): the draw the macOS run read differently.
$S/run_readout.sh nominal 0 --template $S/tb_closed_loop_vref_mc.b03b10b7.spice.tmpl \
    --deck-tree b03b10b7 -o /tmp/readout/b03b10b7
# RESULT point=nominal draw=0 seed=20260909 status=PASS vref_v=1.031189e+00 deck_sha256=f8d67c3d0364 ...

python3 $S/gen_readout_deck.py compare \
    $R/b03b10b7/readout_nominal_d0.readout.csv /tmp/readout/b03b10b7/readout_nominal_d0.readout.csv
```

Repeat for `nominal 1` and `negctrl 0`/`negctrl 1`, and for the current deck tree
with `tb_closed_loop_vref_mc.1d814893.spice.tmpl` and `--deck-tree 1d814893`.
The procedure needs a checkout, an IHP-Open-PDK `ihp-sg13g2` install with the
OSDI models, and `ngspice`; no `klt` and no fleet access. `-o` defaults to a new
temp dir. The script refuses a directory that already holds a file of the same
point and draw, so give each tree (and each retry) its own.

The OSDI directory's path must hold no whitespace: ngspice splits a `pre_osdi`
argument at a space, and the script exits 3. If the PDK install sits under such
a path, after sourcing `sim/env.sh` point `SG13G2_OSDI_DIR` at the same binaries
through a path without one (for example a symlink to the `osdi` directory).

What one run leaves in `-o`:

| file | content |
|---|---|
| `readout_<point>_d<draw>.spice` | the deck that ran |
| `readout_<point>_d<draw>.log` | ngspice's raw output |
| `readout_<point>_d<draw>.readout.csv` | one row per (device, parameter), values as printed |
| `readout_<point>_d<draw>.provenance.json` | deck, PDK, OSDI, engine, platform and the campaign's six `.op` values |

### What the procedure does

- [`gen_readout_deck.py`](gen_readout_deck.py) `render` builds the draw's
  campaign deck with the campaign's own `vref_mc_klt.render_deck`: the same
  template, the same `.nodeset` record
  ([`../../closed-loop-startup/records/20261118-082945-3e600d97.csv`](../../closed-loop-startup/records/20261118-082945-3e600d97.csv)),
  the same `XMSENSE` width and the same `seed = 20260909 + draw_index` rule as
  the fleet decks. Into the deck's `.control` block, after the campaign's six
  `print` lines, it appends an `echo` of a fresh run identifier, `version`,
  `set numdgt=17` and one `print @<device>[<param>]` per device. Nothing above that block is changed, so the random draws and the
  `.op` are the campaign's.
- [`run_readout.sh`](run_readout.sh) runs `ngspice -n -b` once, in a fresh temp
  directory holding only a copy of the deck, with that directory as `HOME` and
  an environment cleared of all but `PATH`, `TMPDIR` and `LD_LIBRARY_PATH`.
  ngspice resolves a library's bare-filename `.include` through its working
  directory, `NGSPICE_INPUT_DIR` and any `sourcepath` a `.spiceinit` sets, so a
  same-named file found that way would replace the hashed model. An install that
  needs `SPICE_LIB_DIR` or another variable to start has to set it in a wrapper
  named by `NGSPICE`; that wrapper, and the install's own `spinit`, are trusted
  as part of the engine. `NGSPICE` (default `ngspice`) is resolved to a file from
  the caller's directory, and the recorded version is the banner that the
  process running the deck prints. The eight committed runs predate this
  isolation, and their version comes from a separate `ngspice -v`. It
  exits 4 if the
  output directory already holds, or another run has reserved, a file of that
  point and draw. `render` stops if it cannot identify and read every model
  library the deck reaches, so `pdk.libs_sha256` is never partial.
- `gen_readout_deck.py parse` turns the log into the CSV (refusing any missing or
  unexpected value, a deck that is not the one the provenance describes, and a
  log without that render's run identifier)
  and the campaign's six printed values plus its PASS/FAIL verdict, by the draws
  CSV's own rules (`vref_mc_klt.parse_draw`, `closed_loop_ok`).
- `gen_readout_deck.py compare` joins two read-outs on (device, parameter):
  exit 0 same within `--rtol` (default 1e-12, relative), 1 values differ,
  2 the decks do not carry the same devices, 3 an input is not a readable
  read-out CSV.

### What is read

The parameters the PDK's `*_mismatch` sections randomize per instance, read
back from the simulator at the precision ngspice holds them. The plain sections
carry the same parameters as constants, so the negative control reads out too.

| family | devices | instance | parameters | PDK source |
|---|---|---|---|---|
| MOS | 17 | `Nsg13_hv_nmos` / `Nsg13_hv_pmos` (inside `sg13_hv_*`) | `w`, `l`, `delvto`, `factuo` | `sg13g2_moshv_mod_mismatch.lib` |
| HBT | 3 | `Qnpn13G2` (inside `npn13G2`) | `area` (= `qarea`) | `sg13g2_hbt_mod_mismatch.lib` |
| resistor | 258 | `NR1` (inside `rppd` x257, `rhigh` x1) | `nsmm_rsh`, `nsmm_w`, `nsmm_l` | `resistors_mod_mismatch.lib` |

845 values. Not read, because the PDK gives them no mismatch parameters: the
trim straps `RS0`-`RS7` and the HBT wrapper's `Rsub`/`Rt`/`Csub`. Nothing inside
the compiled OSDI models is read; only the instance parameters above, which are
what the mismatch libraries draw.

## Results

Eight runs, 2026-12-26 01:53 UTC, on `loom-crew-2` (an AWS dispatch worker):
nominal draws 0 and 1 and control draws 0 and 1, for each of two deck trees.
The four `1d814893` read-outs were also produced minutes earlier from the live
template with the procedure's default arguments: byte-identical CSVs, so the
same host gives the same read-out twice.

### Provenance

Recorded in full in every `provenance.json`; the eight differ only in point,
draw, deck and time.

| item | value |
|---|---|
| platform | Linux x86_64 (kernel 7.0.0-1018-aws) |
| ngspice | `ngspice-47`, "Compiled with KLU Direct Linear Solver", built 2026-11-13 |
| PDK | IHP-Open-PDK `ihp-sg13g2` 0.3.0 (`.fetched-version`, read from `$PDK_ROOT/$PDK`, else from `$PDK_ROOT`, where the fetch script writes it; the repo pin in [`../../pdk.json`](../../pdk.json) is `v0.3.0`); sha256 of the 16 model libraries the deck's `.lib` cards reach are in the JSON |
| OSDI | `psp103`, `psp103_nqs`, `mosvar`, `r3_cmc`, x86-64 ELF objects from the worker's PDK store, each exporting OSDI 0.4; sha256 in the JSON. How they were compiled is not recorded on this host |
| seed record | `sim/closed-loop-startup/records/20261118-082945-3e600d97.csv` (sha256 `93be81cd…`), `XMSENSE w=10u` |
| deck tree `b03b10b7` | the template of the #440 table, before the amplifier resize: [`tb_closed_loop_vref_mc.b03b10b7.spice.tmpl`](tb_closed_loop_vref_mc.b03b10b7.spice.tmpl), byte-identical to `git show b03b10b7:sim/closed-loop-vref-mc/testbench/tb_closed_loop_vref_mc.spice.tmpl` (sha256 `03a4d401…`) |
| deck tree `1d814893` | the live template when this was run: [`tb_closed_loop_vref_mc.1d814893.spice.tmpl`](tb_closed_loop_vref_mc.1d814893.spice.tmpl) (sha256 `f16b8568…`); identical at `ba3631ae` and `1d814893`, so it is the template of fleet record `20261224-210624-ba3631ae` |
| rendering | harness at `1d814893` for both trees |

The eight committed runs used an earlier form of this tool. Their
`deck.campaign_deck_sha256` values equal the current form's (the self-test
re-derives them), but they carry no `run_id` or `readout_deck_sha256`: their
logs were not tied to their decks by an identifier.

The two frozen copies are kept here so the committed read-outs stay defined
against the templates they were made from; the live template has already moved
once (PR #948). The copies differ in four lines: `XMN1`-`XMN4` at `w=10u l=1u`
against `w=40u l=4u`.

### The runs reproduce the fleet records

All six printed values and the PASS status equal the fleet record's row for
the same (tree, point, draw), on all eight runs. `v(vref)`:

| deck tree | nominal draw 0 (seed 20260909) | nominal draw 1 (seed 20260910) | control, draws 0 and 1 | fleet record |
|---|---|---|---|---|
| `b03b10b7` | 1.031189 V | 1.087442 V | 1.047278 V | [`20261121-194338-b03b10b7-draws.csv`](../records/20261121-194338-b03b10b7-draws.csv) |
| `1d814893` | 1.064120 V | 1.085386 V | 1.048814 V | [`20261224-210624-ba3631ae-draws.csv`](../records/20261224-210624-ba3631ae-draws.csv) |

So the read-out block does not disturb the solve, and this Linux x86_64 host
reproduces the fleet's draws to all seven printed digits. The macOS arm64
values from #440 (1.154225 V and 0.9963375 V for the first two `b03b10b7` draws)
appear nowhere in these runs; no macOS run was made.

### The read-out sees the draw

For either tree, `compare` of the committed CSVs:

| comparison | within 1e-12 | verdict |
|---|---|---|
| nominal draw 0 against nominal draw 1 | 0 of 845 | DIFFER: every one of the 845 values moved with the seed |
| control draw 0 against control draw 1 | 845 of 845 | SAME: the two CSVs are byte-identical |
| nominal draw 0 against control draw 0 | 0 of 845 | DIFFER |

In the control every `delvto` reads 0, and every `factuo`, `area` and `nsmm_*`
reads 1, at both seeds. Some values from tree `b03b10b7` (the CSVs carry 18
significant digits):

| device.parameter | nominal draw 0 | nominal draw 1 | control, both seeds |
|---|---|---|---|
| `n.xm1.nsg13_hv_pmos[w]` | 1.00007929421e-05 | 1.0004402305e-05 | 1e-05 |
| `n.xm1.nsg13_hv_pmos[delvto]` | 6.90934768978e-04 | 1.91789958603e-04 | 0 |
| `n.xmn1.nsg13_hv_nmos[delvto]` | -2.26364187388e-03 | 1.11044223668e-04 | 0 |
| `q.xq1.qnpn13g2[area]` | 1.18295747694 | 1.00745001921 | 1 |
| `q.xq2.qnpn13g2[area]` | 1.10397880926 | 1.03697497979 | 1 |
| `n.xr1.nr1[nsmm_rsh]` | 1.1999212846 | 1.12499769212 | 1 |
| `n.xr2.nr1[nsmm_rsh]` | -1.07065446912 | 1.46893115284 | 1 |

The values are physically consistent with the PDK's own mismatch models.
`XM1` is 10 µm x 1 µm, and `delvto` there is drawn with
`0.0045 / sqrt(w·l·1e12)` = 1.42 mV standard deviation: draw 0 sits at 0.49
sigma. `area` is drawn with 0.1 standard deviation around 1: `XQ1` sits at
1.83 sigma.

**The resize moves 16 values, not 845.** Comparing nominal draw 0 across the
two trees, 829 of 845 values are equal. The two decks instantiate the same
278 devices in the same order, and every value outside `XMN1`-`XMN4` is equal,
so the resize did not move the draw any other device received. The 16 that
differ are `w`, `l`, `delvto` and `factuo` of `XMN1`-`XMN4`, whose nominal
width and length the resize quadrupled (16x in `w·l`); their `delvto` and
`factuo` deviations shrank by exactly 4 with it (for example `XMN1`:
-2.2636e-03 V to -5.6591e-04 V).

## Comparing from another platform

1. Run the procedure above for `nominal 0` on the deck tree you want to
   compare with. Check `deck_sha256` in the RESULT line against the committed
   JSON's `deck.campaign_deck_sha256` (first 12 digits are printed). The hash
   is taken over the deck rendered with placeholders for the PDK and OSDI
   paths, so it is the same on any host; if it differs, the template, the seed record or `XMSENSE`'s
   width differs and the values are not comparable yet.
2. Compare `vref_v` in the RESULT line with the fleet record's row.
3. Compare `pdk.libs_sha256` in your provenance JSON with the committed one.
   The deck hash does not cover the model libraries, and they shape these
   values: a different mismatch coefficient gives a different value from the
   same random number.
4. Run `compare` against the committed CSV.

First check that your run's `status` (RESULT line and provenance JSON) is `PASS`,
as the committed one is. `compare` reads only the CSV, and a run can record a
`FAIL` (for example with a model library missing) while `vref_v` and all 845
values still equal the passing record; that run has not reproduced the draw.

Reading the outcome:

- **`vref_v` and all 845 values equal**: the platform reproduces this draw.
- **The values are equal but `vref_v` differs**: the draws agree; the same
  values solve differently, so the difference is in the models, the OSDI
  binaries or the solver, not in the random stream.
- **The values differ**: the effective instance parameters differ. With equal
  model-library hashes, the random numbers reaching those expressions, or their
  evaluation, are the next suspects; with different hashes the libraries alone
  can explain it. The read-out records parameters, not the random numbers
  behind them, so it cannot by itself show that the stream differs. Which rows
  differ is a clue (the first row, or only rows from some device on), but the
  CSV is in deck order, not necessarily the simulator's evaluation order.

Two more things the read-out would not show: a platform that agrees on these
845 instance parameters but differs inside a compiled OSDI model, and one whose
differences are confined to draws other than 0 and 1.

## Files

- [`gen_readout_deck.py`](gen_readout_deck.py): `render`, `parse`, `compare`.
- [`run_readout.sh`](run_readout.sh): one draw, one `ngspice -b`.
- [`test_gen_readout_deck.py`](test_gen_readout_deck.py): the self-test CI runs
  (`hygiene`). Stdlib only, no simulator, no PDK. For every committed read-out
  it re-renders the campaign deck from the frozen template and checks the deck
  hash and the row sequence, checks the `.op` values against the fleet record's
  row, and re-derives the three rows of "The read-out sees the draw" and the
  16-value resize result.
- `tb_closed_loop_vref_mc.<tree>.spice.tmpl`: the two frozen deck templates.
- `results/<tree>/readout_<point>_d<draw>.{readout.csv,provenance.json}`: the
  eight read-outs. Nothing under them is edited after it lands; a re-run on
  another host or engine is a new directory.
