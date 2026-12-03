#!/usr/bin/env python3
"""Self-test for the TC companions: boxtc_companion.py and tc_companion.py.

The box-method TC derivation used to be typed twice, inline, in the two
benches that share it (issue #465), and so did the endpoint method (issue
#496). Now one module per method sits behind the pex_vref_runner.sh seam,
and spec/decision-records/0010-box-method-tc-evidence.md ratifies the box
derivation's output as this block's TC evidence. So each derivation gets a
golden test against the committed records it produced, unit coverage of the
parts a correction would touch, a guard that the duplication cannot come
back, and a check that the CLI refuses an empty derivation loudly (issue
#510). Stdlib only. Every fixture is tiny and lives in memory or a temporary
directory: no ngspice, no PDK, no network, and nothing under sim/ is written.

    python3 sim/harness/test_tc_companions.py
"""

from __future__ import annotations

import csv
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boxtc_companion as bxc  # noqa: E402
import tc_companion as tcc  # noqa: E402

HARNESS = Path(__file__).resolve().parent
SIM_DIR = HARNESS.parent


class TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()

    def tearDown(self) -> None:
        self._tmp.cleanup()


# --------------------------------------------------------------------------
# Fixtures. The box-method TC derivation (issue #465) used to be typed twice,
# inline, in the two benches that share it -- and
# spec/decision-records/0010-box-method-tc-evidence.md ratifies its output as
# this block's TC evidence, with the design sitting ON the 20 ppm/degC stretch
# line -- and so did the endpoint method (issue #496). Both key their grid
# axes by the record's own strings, so the record rows are built the way the
# minted records carry them.
# --------------------------------------------------------------------------

#: The two box-method benches and the committed record each minted.
BOXTC_BENCHES = {
    "closed-loop-vref-pvt-boxtc": "20260921-194249-77820fc",
    "closed-loop-vref-pvt-pex-boxtc": "20260921-195122-77820fc",
}


def boxtc_rows(points: list[tuple], corner: str = "typ", vdd: str = "3.30") -> list[dict]:
    """Record rows for one (corner, vdd) group from `(temp_c, vref, status)`."""
    return [
        {"corner_label": corner, "vdd_v": vdd, "temp_c": f"{t}",
         "vref_3ms_v": repr(v), "status": s}
        for t, v, s in points
    ]


#: A grid whose extremes are INTERIOR points, so the box method and the
#: endpoint method cannot agree: vref peaks at 50 C and bottoms at 0 C, while
#: -40 C and 125 C sit between them.
INTERIOR_EXTREMA = [
    (-40, 1.0400, "PASS"), (0, 1.0300, "PASS"), (27, 1.0500, "PASS"),
    (50, 1.0600, "PASS"), (125, 1.0450, "PASS"),
]


#: The endpoint benches and the newest committed record/companion pair each
#: carries -- the golden-test inputs for the endpoint derivation (issue #496).
TC_BENCHES = {
    "closed-loop-vref-pvt": "20261001-085908-e5507b2",
    "closed-loop-vref-pvt-pex": "20260905-114438-8abe2aa",
}


def endpoint_rows(points: list[tuple], corner: str = "typ",
                  vdd: str = "3.30") -> list[dict]:
    """Record rows for one (corner, vdd) group from `(temp_c, vref_3ms_v)`.

    `vref` may be a float or an already-rendered string -- the way the
    minted records carry it (`1.04695e+00`).
    """
    return [
        {"corner_label": corner, "vdd_v": vdd, "temp_c": f"{t}",
         "vref_3ms_v": v if isinstance(v, str) else repr(v)}
        for t, v in points
    ]


def write_record(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def shifted_record(data: bytes, delta_v: float = 0.01) -> bytes:
    """A committed record's bytes with every vref_3ms_v shifted: a different,
    still healthy, record for a lookup test to lose against -- same columns,
    same PASS rows, a companion of its own."""
    reader = csv.DictReader(io.StringIO(data.decode("utf-8")))
    rows = list(reader)
    for row in rows:
        row["vref_3ms_v"] = repr(float(row["vref_3ms_v"]) + delta_v)
    out = io.StringIO(newline="")
    w = csv.DictWriter(out, fieldnames=reader.fieldnames, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return out.getvalue().encode("utf-8")


RECORD_FIELDS = ["corner_label", "vdd_v", "temp_c", "vref_3ms_v", "status"]

#: The endpoint grid, as a healthy record writes it.
ENDPOINT_POINTS = [(-40, 1.04695), (27, 1.04705), (125, 1.04201)]

#: Every companion kind a previous run leaves beside a record: the two TC
#: derivations and the extracted benches' -vs-schematic comparison. The
#: shared record lookup (issue #836) skips all of them for both methods.
COMPANION_SUFFIXES = ("-tc.csv", "-boxtc.csv", "-vs-schematic.csv",
                      "-vs-schematic-boxtc.csv")

#: How each shell helper picks its record (issue #836): the shared
#: klt_sim_preamble.sh lookup, newest by filename, returning non-zero -- here
#: 3 -- when the records dir holds no record, which the helper passes on.
RECORD_LOOKUP = 'klt_sim_newest_record_csv "${EXP_DIR}/records" CSV || return $?'

#: Each companion by method, with everything the method-symmetric tests need
#: to drive one: the module and its script, the benches with the record each
#: committed, the companion's suffix and header, the shell helper that mints
#: it, a healthy grid (`points`, built into record rows by `rows`), a record
#: whose every group misses the grid, and the keys that refusal must name.
TC_COMMANDS = {
    "endpoint": {
        "module": tcc,
        "script": "tc_companion.py",
        "benches": TC_BENCHES,
        "suffix": "-tc.csv",
        "header": tcc.HEADER,
        "runner": "pex_endpoint_tc_companion",
        "points": ENDPOINT_POINTS,
        "rows": endpoint_rows,
        "key_miss": endpoint_rows([(float(t), v) for t, v in ENDPOINT_POINTS]),
        "missed_keys": ("typ/3.30/-40.0", "typ/3.30/27.0", "typ/3.30/125.0"),
    },
    "box": {
        "module": bxc,
        "script": "boxtc_companion.py",
        "benches": BOXTC_BENCHES,
        "suffix": "-boxtc.csv",
        "header": bxc.HEADER,
        "runner": "pex_boxtc_companion",
        "points": INTERIOR_EXTREMA,
        "rows": boxtc_rows,
        "key_miss": boxtc_rows(INTERIOR_EXTREMA, vdd="3.31"),
        "missed_keys": ("typ/3.31",),
    },
}


class TcCompanionGoldenTests(TempDirCase):
    """Both derivations still reproduce the committed evidence, in its fixed shape."""

    def test_committed_companions_regenerate_byte_identically(self) -> None:
        # The acceptance test for both de-duplications (#465, #496): every
        # committed companion must come back out of its module unchanged,
        # compared as raw bytes so a CRLF slip fails. sim/*/records/ is
        # append-only evidence, so the same call must leave the committed
        # bytes and mtime untouched (guards against an EXP_DIR-relative
        # default). Read-only on sim/ -- output goes to a temp dir.
        for method, spec in TC_COMMANDS.items():
            for exp, stem in spec["benches"].items():
                with self.subTest(method=method, exp=exp):
                    records = SIM_DIR / exp / "records"
                    committed = records / f"{stem}{spec['suffix']}"
                    before_mtime = committed.stat().st_mtime_ns
                    before_bytes = committed.read_bytes()
                    with tempfile.TemporaryDirectory() as tmp:
                        got = Path(tmp) / "companion.csv"
                        spec["module"].write_companion(
                            records / f"{stem}.csv", got)
                        self.assertEqual(got.read_bytes(), before_bytes)
                    self.assertEqual(
                        (committed.stat().st_mtime_ns, committed.read_bytes()),
                        (before_mtime, before_bytes),
                    )

    def test_rows_follow_the_committed_grid_order(self) -> None:
        # Row order is part of the committed CSV's shape: corner-major over
        # (typ, bcs, wcs, sf, fs) x (2.97, 3.30, 3.63).
        for method, spec in TC_COMMANDS.items():
            with self.subTest(method=method):
                rows: list[dict] = []
                for corner in reversed(bxc.CORNERS):
                    for vdd in reversed(bxc.VDDS):
                        rows += spec["rows"](spec["points"], corner=corner, vdd=vdd)
                got = [(r[0], r[1]) for r in spec["module"].companion_rows(rows)]
                self.assertEqual(
                    got, [(c, v) for c in bxc.CORNERS for v in bxc.VDDS])

    def test_header_matches_the_committed_companions(self) -> None:
        for method, spec in TC_COMMANDS.items():
            for exp, stem in spec["benches"].items():
                with self.subTest(method=method, exp=exp):
                    committed = (
                        SIM_DIR / exp / "records" / f"{stem}{spec['suffix']}"
                    ).read_text()
                    self.assertEqual(
                        committed.splitlines()[0], ",".join(spec["header"]))

    def test_companion_is_newline_terminated_not_crlf(self) -> None:
        # csv.writer defaults to \r\n; the committed companions are \n. The
        # inline hook tc_companion.py replaces had exactly this bug (#496).
        for method, spec in TC_COMMANDS.items():
            with self.subTest(method=method):
                work = self.tmp / method
                work.mkdir()
                src, dst = work / "r.csv", work / "c.csv"
                write_record(src, RECORD_FIELDS, spec["rows"](spec["points"]))
                spec["module"].write_companion(src, dst)
                self.assertNotIn(b"\r", dst.read_bytes())


# --------------------------------------------------------------------------
# The parts of each derivation a correction would land on. Method-specific
# on purpose: the two formulas, filters and column sets differ (#465, #496).
# --------------------------------------------------------------------------


class BoxTcFormulaTests(unittest.TestCase):
    """The parts of the derivation a correction would land on."""

    def one(self, points: list[tuple], **kw) -> list:
        rows = bxc.companion_rows(boxtc_rows(points, **kw))
        self.assertEqual(len(rows), 1, rows)
        return rows[0]

    def test_box_is_the_worst_case_spread_not_the_endpoint_slope(self) -> None:
        # The whole point of the box method: the extremes are wherever they
        # fall on the grid, not at its ends. Here they are interior, so a
        # regression to an endpoint derivation changes the reported number.
        row = self.one(INTERIOR_EXTREMA)
        _, _, _, _, vmin, tmin, vmax, tmax, v27, box, endpoint = row
        self.assertEqual((float(vmin), tmin), (1.03, 0))
        self.assertEqual((float(vmax), tmax), (1.06, 50))
        self.assertAlmostEqual(float(box), 1e6 * (1.06 - 1.03) / (165 * 1.05), places=3)
        # ... and the endpoint figure is carried alongside, not instead of it.
        self.assertAlmostEqual(
            float(endpoint), 1e6 * (1.045 - 1.040) / (165 * 1.05), places=3
        )
        self.assertNotAlmostEqual(float(box), float(endpoint), places=1)

    def test_span_is_the_165_degree_grid(self) -> None:
        # The committed records disclose a 165 degC span (-40..125). It is the
        # formula's denominator, so it is a named constant, not a literal
        # repeated per copy.
        self.assertEqual(bxc.SPAN_C, 165)
        row = self.one([(-40, 1.0, "PASS"), (27, 1.0, "PASS"), (125, 1.1, "PASS")])
        self.assertAlmostEqual(float(row[9]), 1e6 * 0.1 / (165 * 1.0), places=3)

    def test_failing_points_are_excluded_from_the_number_but_disclosed(self) -> None:
        # A FAIL point must not set vmin/vmax -- it never converged -- but
        # n_grid still reports it, so n_pass/n_grid discloses the coverage
        # behind the figure.
        row = self.one([
            (-40, 0.5, "FAIL"), (0, 1.04, "PASS"), (27, 1.05, "PASS"),
            (125, 1.06, "PASS"),
        ])
        self.assertEqual((row[2], row[3]), (3, 4))        # n_pass, n_grid
        self.assertEqual(float(row[4]), 1.04)             # vmin, not the 0.5 FAIL
        self.assertEqual(row[10], "")                     # -40 C absent: no endpoint

    def test_group_without_a_passing_27c_point_is_omitted(self) -> None:
        # v27 is the denominator. Without it the derivation has no value, so
        # the group is omitted rather than reported from a substitute.
        for points in (
            [(-40, 1.04, "PASS"), (125, 1.06, "PASS")],                  # no 27 C
            [(-40, 1.04, "PASS"), (27, 1.05, "FAIL"), (125, 1.06, "PASS")],
        ):
            with self.subTest(points=points):
                self.assertEqual(bxc.companion_rows(boxtc_rows(points)), [])

    def test_group_with_no_passing_point_is_omitted(self) -> None:
        self.assertEqual(
            bxc.companion_rows(boxtc_rows([(27, 1.05, "FAIL")])), []
        )

    def test_absent_group_is_skipped_not_reported_empty(self) -> None:
        rows = bxc.companion_rows(boxtc_rows(INTERIOR_EXTREMA, corner="wcs", vdd="2.97"))
        self.assertEqual([(r[0], r[1]) for r in rows], [("wcs", "2.97")])


class EndpointTcFormulaTests(unittest.TestCase):
    """The parts of the derivation a correction would land on."""

    def one(self, points: list[tuple], **kw) -> list:
        rows = tcc.companion_rows(endpoint_rows(points, **kw))
        self.assertEqual(len(rows), 1, rows)
        return rows[0]

    def test_tc_is_the_two_endpoint_slope(self) -> None:
        # 1e6 * (v125 - vn40) / (165 * v27): the grid's endpoints, not the
        # box method's worst-case spread -- interior extrema must not move
        # the number. (The INTERIOR_EXTREMA grid, without status: the
        # endpoint derivation does not read it.)
        row = self.one([(-40, 1.0400), (0, 1.0300), (27, 1.0500),
                        (50, 1.0600), (125, 1.0450)])
        self.assertEqual(row[:2], ["typ", "3.30"])
        self.assertAlmostEqual(
            float(row[5]), 1e6 * (1.045 - 1.04) / (165 * 1.05), places=3)
        self.assertNotAlmostEqual(
            float(row[5]), 1e6 * (1.06 - 1.03) / (165 * 1.05), places=1)

    def test_values_pass_through_verbatim_not_rerendered(self) -> None:
        # The committed convention: the record's own strings are echoed, not
        # re-rendered through Python floats -- vdd_v as `3.30`, voltages at
        # the record's precision. This is exactly the regression the inline
        # hook this module replaces would have minted (#496).
        row = self.one([(-40, "1.04695e+00"), (27, "1.04705e+00"),
                        (125, "1.04201e+00")])
        self.assertEqual(row, ["typ", "3.30", "1.04695e+00", "1.04705e+00",
                               "1.04201e+00", "-28.594"])

    def test_span_is_the_165_degree_grid(self) -> None:
        # The committed companions disclose a 165 degC span (-40..125). It
        # is the formula's denominator, so it is a named constant, not a
        # literal repeated per copy.
        self.assertEqual(tcc.SPAN_C, 165)
        row = self.one([(-40, 1.04), (27, 1.05), (125, 1.14)])
        self.assertAlmostEqual(float(row[5]), 1e6 * 0.1 / (165 * 1.05),
                               places=3)

    def test_group_missing_an_endpoint_temperature_is_omitted(self) -> None:
        # No denominator (27 C), or a missing slope endpoint: the derivation
        # has no value, so the group is omitted rather than reported from a
        # substitute or a crash (the old hook's
        # `except (KeyError, ValueError): continue`).
        for points in (
            [(-40, 1.047), (125, 1.042)],        # no 27 C: no denominator
            [(27, 1.047), (125, 1.042)],         # no -40 C
            [(-40, 1.047), (27, 1.047)],         # no 125 C
        ):
            with self.subTest(points=points):
                self.assertEqual(tcc.companion_rows(endpoint_rows(points)), [])

    def test_unparseable_voltage_is_omitted_not_crashed(self) -> None:
        self.assertEqual(
            tcc.companion_rows(
                endpoint_rows([(-40, 1.047), (27, "not-a-number"),
                               (125, 1.042)])
            ),
            [],
        )


class TcCompanionSeamTests(TempDirCase):
    """The shell side: one shared implementation per method, and it stays shared."""

    def test_both_benches_delegate_to_the_shared_companion(self) -> None:
        for method, spec in TC_COMMANDS.items():
            for exp in spec["benches"]:
                with self.subTest(method=method, exp=exp):
                    script = (SIM_DIR / exp / "run_klt_sim.sh").read_text()
                    hook = script.split(
                        "pex_record_companion() {", 1)[1].split("\n}\n", 1)[0]
                    hook_lines = [line.strip() for line in hook.splitlines()]
                    self.assertIn(spec["runner"], hook_lines)
                    # The formula must not be re-typed here -- that is the
                    # duplication #465 / #496 removed. No inline heredoc, no
                    # formula.
                    self.assertNotIn("python3 - ", hook)
                    self.assertNotIn("1e6", hook)
                    self.assertNotIn("csv.writer", hook)
                    self.assertIn('source "${HARNESS_DIR}/pex_vref_runner.sh"', script)

    def test_the_shared_companion_defers_the_formula_to_the_module(self) -> None:
        for method, spec in TC_COMMANDS.items():
            with self.subTest(method=method):
                runner = (SIM_DIR / "harness" / "pex_vref_runner.sh").read_text()
                body = runner.split(
                    f"{spec['runner']}() {{", 1)[1].split("\n}\n", 1)[0]
                self.assertIn(spec["script"], body)
                self.assertNotIn("1e6", body)
                # The record pick is not the helpers' own either (issue
                # #836): both take it from klt_sim_preamble.sh's shared
                # lookup -- newest by filename under the C locale, every
                # companion kind skipped there -- instead of each keeping a
                # private mtime-ordered `ls -t | grep -v` filter, two copies
                # of one lookup that each forgot a companion kind.
                self.assertIn(RECORD_LOOKUP, body)
                self.assertNotIn("ls -t", body)
                self.assertNotIn("grep -v", body)

    def _companion_run(self, spec: dict, root: Path,
                       records: dict[str, bytes],
                       mtimes: dict[str, int] | None = None,
                       ) -> tuple[subprocess.CompletedProcess, Path]:
        """Run `spec`'s shell helper the way a bench's hook does, against a
        records/ dir under ROOT holding RECORDS ({name: bytes}); MTIMES
        ({name: seconds}) is stamped on after the writes. The result carries
        the exit status."""
        records_dir = root / "records"
        records_dir.mkdir(parents=True)
        for name, data in records.items():
            (records_dir / name).write_bytes(data)
        for name, mtime in (mtimes or {}).items():
            os.utime(records_dir / name, (mtime, mtime))
        script = (
            f'set -euo pipefail; HARNESS_DIR="{SIM_DIR / "harness"}"; '
            f'EXP_DIR="{root}"; '
            f'source "$HARNESS_DIR/pex_vref_runner.sh"; {spec["runner"]}'
        )
        run = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        return run, records_dir

    def test_shared_companion_picks_the_record_over_its_own_companions(self) -> None:
        """Issue #836: the newest record is the greatest filename, never the
        greatest mtime. A fresh checkout stamps every record at once, and
        `ls -t | head -1` broke that tie alphabetically -- handing back the
        OLDEST record, whose companion then minted over the newest one's --
        and an older record re-touched since is just as wrong a winner. The
        companions a previous run derived -- newer by mtime, one
        newer-named than every record -- are skipped on top."""
        older = "20260101-000000-aaaaaaa.csv"
        garbage = b"corner_label,garbage\nbad,row\n"
        for method, spec in TC_COMMANDS.items():
            exp, stem = next(iter(spec["benches"].items()))
            committed = SIM_DIR / exp / "records"
            newest = (committed / f"{stem}.csv").read_bytes()
            expected = (committed / f"{stem}{spec['suffix']}").read_bytes()
            older_bytes = shifted_record(newest)
            # The control: the older record is healthy, and its companion
            # is not the newest record's -- so a lookup that loses it mints
            # a silently wrong companion rather than failing to mint one.
            with tempfile.TemporaryDirectory() as tmp:
                older_path = Path(tmp) / older
                older_path.write_bytes(older_bytes)
                decoy_out = Path(tmp) / "older-companion.csv"
                spec["module"].write_companion(older_path, decoy_out)
                self.assertNotEqual(decoy_out.read_bytes(), expected)
            files = {older: older_bytes, f"{stem}.csv": newest,
                     **{f"{stem}{suffix}": garbage for suffix in COMPANION_SUFFIXES},
                     "20261231-235959-fffffff-tc.csv": garbage}
            # Every companion is newer than both records by mtime.
            decoy_mtimes = {name: 1_700_000_010 for name in files
                            if name.endswith(tuple(COMPANION_SUFFIXES))}
            t0 = 1_700_000_000
            scenarios = {
                "equal-mtimes": {older: t0, f"{stem}.csv": t0},
                "older-record-newest-by-mtime": {older: t0 + 3600, f"{stem}.csv": t0},
            }
            for case, mtimes in scenarios.items():
                with self.subTest(method=method, mtimes=case):
                    run, records_dir = self._companion_run(
                        spec, self.tmp / method / case, files,
                        {**decoy_mtimes, **mtimes})
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual(
                        (records_dir / f"{stem}{spec['suffix']}").read_bytes(), expected)

    def test_shared_companion_refuses_a_records_dir_without_a_record(self) -> None:
        """Issue #836: a records/ dir holding only companions, or nothing,
        is named on stderr and the helper returns 3 -- the preamble's
        return-not-exit contract -- before any companion CLI runs; the
        retired `ls -t` pipeline failed inside its assignment instead."""
        stem = "20261001-085908-e5507b2"
        companions = {f"{stem}{suffix}": b"corner_label,garbage\nbad,row\n"
                      for suffix in COMPANION_SUFFIXES}
        for method, spec in TC_COMMANDS.items():
            for case, files in {"companions-only": companions, "empty": {}}.items():
                with self.subTest(method=method, records=case):
                    run, records_dir = self._companion_run(
                        spec, self.tmp / method / case, files)
                    self.assertEqual(run.returncode, 3, run.stderr)
                    self.assertEqual(run.stdout, "")
                    self.assertEqual(
                        run.stderr, f"run_klt_sim.sh: no record in {records_dir}/\n")
                    self.assertEqual(
                        sorted(p.name for p in records_dir.iterdir()), sorted(files))

    def test_newest_record_lookup_propagates_selector_failure(self) -> None:
        """Selection pipeline failures must propagate instead of being masked
        by `printf -v`, and must leave the caller's output variable untouched."""
        preamble = HARNESS / "klt_sim_preamble.sh"
        records_dir = self.tmp / "records"
        records_dir.mkdir()
        (records_dir / "20260101-000000-aaaaaaa.csv").write_text("a\n", encoding="utf-8")
        (records_dir / "20261116-024010-dc056b4c.csv").write_text("b\n", encoding="utf-8")

        for pipefail in ("set -o pipefail", "set +o pipefail"):
            with self.subTest(caller="klt_sim_newest_seed_csv", pipefail=pipefail):
                script = (
                    f'{pipefail}; SIM_DIR="{SIM_DIR}"; '
                    f'source "{preamble}"; '
                    'sort() { cat >/dev/null; return 2; }; '
                    'SEED_CSV=original; '
                    'klt_sim_newest_seed_csv; rc=$?; '
                    'printf "%d:%s\\n" "$rc" "$SEED_CSV"'
                )
                run = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
                self.assertEqual(run.stdout, "2:original\n", run.stderr)

        with self.subTest(caller="klt_sim_newest_record_csv", mode="sort-fails"):
            script = (
                f'set -o pipefail; source "{preamble}"; '
                'sort() { cat >/dev/null; return 2; }; '
                'OUT=original; '
                f'klt_sim_newest_record_csv "{records_dir}" OUT; rc=$?; '
                'printf "%d:%s\\n" "$rc" "$OUT"'
            )
            run = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
            self.assertEqual(run.stdout, "2:original\n", run.stderr)

        with self.subTest(caller="klt_sim_newest_record_csv", mode="sort-empty"):
            script = (
                f'set -o pipefail; source "{preamble}"; '
                'sort() { cat >/dev/null; return 0; }; '
                'OUT=original; '
                f'klt_sim_newest_record_csv "{records_dir}" OUT; rc=$?; '
                'printf "%d:%s\\n" "$rc" "$OUT"'
            )
            run = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
            rc_str, out_val = run.stdout.strip().split(":", 1)
            self.assertNotEqual(int(rc_str), 0, run.stderr)
            self.assertEqual(out_val, "original")

        for method, spec in TC_COMMANDS.items():
            with self.subTest(caller=spec["runner"], method=method):
                work = self.tmp / f"fail-{method}"
                rdir = work / "records"
                rdir.mkdir(parents=True)
                (rdir / "20261116-024010-dc056b4c.csv").write_text("a\n", encoding="utf-8")
                script = (
                    f'set -euo pipefail; HARNESS_DIR="{HARNESS}"; '
                    f'EXP_DIR="{work}"; '
                    'source "$HARNESS_DIR/pex_vref_runner.sh"; '
                    'sort() { cat >/dev/null; return 2; }; '
                    f'{spec["runner"]}'
                )
                run = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual([p.name for p in rdir.iterdir()],
                                 ["20261116-024010-dc056b4c.csv"])

    def test_newest_record_lookup_honors_colliding_output_var_names(self) -> None:
        """Selection locals must stay out of scope when writing OUT_VAR so
        caller variable names cannot be shadowed by helper temporaries."""
        preamble = HARNESS / "klt_sim_preamble.sh"
        records_dir = self.tmp / "records-collide"
        records_dir.mkdir()
        (records_dir / "20260101-000000-aaaaaaa.csv").write_text("a\n", encoding="utf-8")
        newest = records_dir / "20261116-024010-dc056b4c.csv"
        newest.write_text("b\n", encoding="utf-8")

        for var_name in (
            "records_dir", "out_var", "label", "cand", "cands",
            "picked", "_klt_sim_picked", "_klt_sim_picked_alt",
        ):
            with self.subTest(out_var=var_name):
                script = (
                    f'set -euo pipefail; source "{preamble}"; '
                    f'{var_name}=original; '
                    f'klt_sim_newest_record_csv "{records_dir}" {var_name}; '
                    f'printf "%s\\n" "${{{var_name}}}"'
                )
                run = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stdout, f"{newest}\n")

    def test_no_mtime_ordered_record_pick_remains_under_sim(self) -> None:
        """Issue #836: an mtime-ordered pick over a records/ dir was the last
        `ls -t` in the shell harness (#740 retired the others); the shared
        filename-ordered lookup replaces it, and this keeps it gone."""
        pattern = re.compile(r"\bls\s+-[A-Za-z]*t[A-Za-z]*\b[^\n|]*records/")
        for script in sorted(SIM_DIR.rglob("*.sh")):
            hit = pattern.search(script.read_text(encoding="utf-8"))
            self.assertIsNone(hit, (
                f"{script.relative_to(SIM_DIR)}: mtime-ordered record pick: "
                f"{hit and hit.group(0)!r}"))

    def test_the_endpoint_bench_keeps_its_own_different_body(self) -> None:
        # Reframed for #496: its premise -- the endpoint bench re-types its
        # own endpoint-method body -- became false by design when that body
        # moved into sim/harness/tc_companion.py. What remains true is the
        # separation it guarded: the endpoint bench delegates to the
        # *endpoint* companion, never the box one.
        script = (SIM_DIR / "closed-loop-vref-pvt-pex" / "run_klt_sim.sh").read_text()
        hook = script.split("pex_record_companion() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("pex_endpoint_tc_companion", hook)
        self.assertNotIn("pex_boxtc_companion", hook)
        self.assertNotIn("boxtc_companion", hook)

    def test_the_trim_bench_box_derivation_matches_the_module(self) -> None:
        # closed-loop-vref-boxtc-trim carries a third copy of the box
        # derivation: an awk body inside run_pvt_sweep.sh, which does not
        # source pex_vref_runner.sh, so the pex_boxtc_companion seam cannot
        # reach it (#474; delegating it is out of scope there). The copy is
        # load-bearing -- its -boxtc.csv feeds the trim-induced-TC gate that
        # DR-0013 cites -- so a correction applied to boxtc_companion.py
        # alone would silently leave the bench reporting the old derivation.
        # Until the bench delegates, this tripwire makes that divergence red.
        script = (SIM_DIR / "closed-loop-vref-boxtc-trim" / "run_pvt_sweep.sh").read_text()

        # The span is parsed from the bench and compared to the module's:
        # restating 165 on both sides would check nothing.
        span = re.search(r"TEMP_SPAN_C[ \t]*=[ \t]*([0-9]+)", script)
        self.assertIsNotNone(
            span,
            "TEMP_SPAN_C= is gone from the trim bench; its awk span must "
            "still equal boxtc_companion.SPAN_C "
            f"({bxc.SPAN_C}). boxtc_companion.py is the one place to "
            "correct the box derivation.")
        self.assertEqual(
            int(span.group(1)), bxc.SPAN_C,
            f"the trim bench's box span (TEMP_SPAN_C={span.group(1)}) no "
            f"longer equals boxtc_companion.SPAN_C ({bxc.SPAN_C}): correct "
            "boxtc_companion.py first, then this bench.")
        self.assertIn(
            '-v span="${TEMP_SPAN_C}"', script,
            "the trim bench's awk no longer takes its span from "
            "TEMP_SPAN_C; boxtc_companion.py is the one place to correct "
            "the box derivation.")

        # The box awk itself: same formula shape and PASS filter as the
        # module's group loop.
        awk_m = re.search(r"'(.*?)' \"\$\{CSV_OUT\}\"",
                          script.split('-v span="${TEMP_SPAN_C}"', 1)[1],
                          re.DOTALL)
        self.assertIsNotNone(
            awk_m,
            "the trim bench's box-TC awk is gone or no longer writes to "
            "${CSV_OUT}; boxtc_companion.py is the one place to correct "
            "the box derivation.")
        awk_prog = awk_m.group(1)
        self.assertIn(
            "1e6 * (vmax - vmin) / (span * v27)", awk_prog,
            "the trim bench's box formula drifted from the module's "
            "1e6 * (vmax - vmin) / (span * v27); boxtc_companion.py is the "
            "one place to correct the derivation.")
        self.assertIn(
            '$scol == "PASS"', awk_prog,
            "the trim bench's box derivation dropped the PASS-point filter; "
            "boxtc_companion.py is the one place to correct the derivation.")

        # Same rounding the module emits: %.5g voltages, %d integer
        # temperatures and counts, %.3f box_tc_ppm_per_c -- positionally, in
        # the companion header's column order.
        fmt = re.search(r'printf "([^"]+)"', awk_prog)
        self.assertIsNotNone(
            fmt,
            "the trim bench's box printf is gone; its companion rounding "
            "must match boxtc_companion.py's emission.")
        convs = fmt.group(1).split("\\n")[0].split(",")
        self.assertEqual(
            convs,
            ["%s", "%s", "%s", "%d", "%d",
             "%.5g", "%d", "%.5g", "%d", "%.5g", "%.3f"],
            "the trim bench's companion rounding drifted from "
            "boxtc_companion.py's (%.5g voltages, %d temperatures/counts, "
            "%.3f box_tc_ppm_per_c): correct boxtc_companion.py first, "
            "then this bench.")

    def test_the_two_tc_companions_stay_separate_derivations(self) -> None:
        # The endpoint and box methods must not collapse into one module or
        # one helper: different column sets, different companions, and a
        # ratified decision record behind one of them (#465).
        runner = (SIM_DIR / "harness" / "pex_vref_runner.sh").read_text()
        endpoint = runner.split("pex_endpoint_tc_companion() {", 1)[1].split("\n}\n", 1)[0]
        box = runner.split("pex_boxtc_companion() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("${HARNESS_DIR}/tc_companion.py", endpoint)
        self.assertIn("-tc.csv", endpoint)
        self.assertNotIn("boxtc_companion", endpoint)
        self.assertIn("${HARNESS_DIR}/boxtc_companion.py", box)
        self.assertIn("-boxtc.csv", box)
        self.assertNotIn("${HARNESS_DIR}/tc_companion.py", box)


# --------------------------------------------------------------------------
# Loud failure when a derivation omits every group (issue #510). Both
# companions key their grid axes by the record's own strings (#496's
# pass-through convention) and omit any group whose key misses the grid, so
# a drifted key used to mint a header-only CSV and exit 0 -- empty evidence
# published as if it were derived. main() must refuse instead: non-zero
# exit, stderr naming the keys the record actually carried.
#
# Each companion is run the way the shell hooks run it -- `sys.executable
# <script>` -- because the exit status is the contract: the script hands
# main()'s return value to sys.exit, and an in-process call to main() never
# sees it (issue #746: a `return 7` passed every test).
# --------------------------------------------------------------------------


def run_cli(script: str, argv: list[str]) -> subprocess.CompletedProcess:
    """Run a companion script the way the shell hooks do; the result carries the exit status."""
    return subprocess.run(
        [sys.executable, str(HARNESS / script), *argv],
        capture_output=True, text=True)


class TcCompanionCliTests(TempDirCase):
    """Both companion commands refuse an empty derivation (#510)."""

    def record_and_companion(self, method: str) -> tuple[Path, Path]:
        """A `record.csv` and companion path that only this method's runs touch."""
        work = self.tmp / method
        work.mkdir()
        return work / "record.csv", work / f"record{TC_COMMANDS[method]['suffix']}"

    def test_key_miss_exits_nonzero_naming_the_record_keys(self) -> None:
        # The issue's own example: `temperature_c` arrives as a string, so
        # temp_c renders "-40.0" and matches none of TEMPS. The box module
        # keys groups by (corner, vdd) and matches temperature numerically,
        # so there a drifted vdd is what empties every group. Either way the
        # refusal must say what the record carried.
        for method, spec in TC_COMMANDS.items():
            with self.subTest(method=method):
                src, dst = self.record_and_companion(method)
                write_record(src, RECORD_FIELDS, spec["key_miss"])
                r = run_cli(spec["script"], [str(src), str(dst)])
                self.assertNotEqual(r.returncode, 0, "key-miss record still exited 0")
                self.assertIn("header-only", r.stderr)
                for key in spec["missed_keys"]:
                    self.assertIn(key, r.stderr)
                # And the refusal leaves no header-only artifact on disk
                # (#536): records/ is append-only evidence, and a companion
                # whose body is empty is one `git add -A` away from being
                # committed as derived.
                self.assertFalse(dst.exists(), "refused run left the companion on disk")

    def test_empty_record_is_a_distinct_refusal(self) -> None:
        # A record with a header and no rows read: also no evidence, but a
        # different defect than a key miss, and the message says which.
        for method, spec in TC_COMMANDS.items():
            with self.subTest(method=method):
                src, dst = self.record_and_companion(method)
                write_record(src, RECORD_FIELDS, [])
                r = run_cli(spec["script"], [str(src), str(dst)])
                self.assertNotEqual(r.returncode, 0, "empty record still exited 0")
                self.assertIn("no rows", r.stderr)
                self.assertNotIn("keys the record carried", r.stderr)
                self.assertFalse(dst.exists(), "refused run left the companion on disk")

    def test_a_refusal_preserves_a_preexisting_companion_intact(self) -> None:
        # Edge #536 leaves to the Builder: the companion path already holds
        # an earlier good derivation when a rerun refuses. main() refuses
        # before the destination is ever opened, so the prior companion is
        # never touched: a refused run leaves the path exactly as it found
        # it -- no header-only shell, no destroyed prior evidence.
        for method, spec in TC_COMMANDS.items():
            with self.subTest(method=method):
                src, dst = self.record_and_companion(method)
                write_record(src, RECORD_FIELDS, spec["rows"](spec["points"]))
                first = run_cli(spec["script"], [str(src), str(dst)])
                self.assertEqual(first.returncode, 0, first.stderr)
                prior = dst.read_bytes()
                write_record(src, RECORD_FIELDS, [])
                r = run_cli(spec["script"], [str(src), str(dst)])
                self.assertNotEqual(r.returncode, 0, "empty record still exited 0")
                self.assertEqual(dst.read_bytes(), prior)

    def test_a_deriving_record_still_exits_zero(self) -> None:
        # The check must not turn a healthy derivation into a failure.
        for method, spec in TC_COMMANDS.items():
            with self.subTest(method=method):
                src, dst = self.record_and_companion(method)
                write_record(src, RECORD_FIELDS, spec["rows"](spec["points"]))
                r = run_cli(spec["script"], [str(src), str(dst)])
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(
                    dst.read_text().splitlines()[0], ",".join(spec["header"]))


if __name__ == "__main__":
    unittest.main()
