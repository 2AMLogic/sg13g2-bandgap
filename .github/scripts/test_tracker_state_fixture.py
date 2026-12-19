"""Exercise the tracker suite's setup with a private PATH and recording stubs."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SUITE = (
    Path(__file__).resolve().parents[2]
    / ".loom/scripts/tests/test-tracker-state-comment.sh"
)


def write_script(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)


class TrackerFixtureTest(unittest.TestCase):
    def test_unusable_gh_stops_setup(self):
        # The recorder and chmod shim need an executable filesystem even when /tmp is noexec.
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            for tool in ("bash", "cat", "dirname", "mktemp", "rm"):
                (bin_dir / tool).symlink_to(shutil.which(tool))
            (bin_dir / "real-chmod").symlink_to(shutil.which("chmod"))

            # Interpose at fixture creation without changing the suite's entry point.
            write_script(
                bin_dir / "chmod",
                """\
if [ "${2##*/}" = gh ]; then
    echo "$2" > "$TMPDIR/mock-path"
    case "$FAULT" in
        no-exec-bit) exit 0 ;;
        bad-interpreter) echo '#!/no-such-tracker-test-interpreter' > "$2" ;;
        wrong-response) printf '#!/bin/sh\\necho unexpected\\n' > "$2" ;;
        bad-status) printf '#!/bin/sh\\necho "$0"\\nexit 1\\n' > "$2" ;;
    esac
fi
exec real-chmod "$@"
""",
            )
            tests = root / "tests"
            tests.mkdir()
            suite = tests / SUITE.name
            suite.symlink_to(SUITE)
            write_script(
                root / "tracker-state-comment.sh",
                'echo called >> "$TMPDIR/tracker.log"\nexec gh "$@"\n',
            )
            write_script(bin_dir / "gh", 'echo called >> "$TMPDIR/fallback.log"\n')

            for fault in (
                "no-exec-bit",
                "bad-interpreter",
                "wrong-response",
                "bad-status",
            ):
                with self.subTest(fault=fault):
                    case = root / fault
                    case.mkdir()
                    result = subprocess.run(
                        [suite],
                        env={"PATH": str(bin_dir), "TMPDIR": str(case), "FAULT": fault},
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(
                        (case / "tracker.log").exists(), "tracker helper ran"
                    )
                    self.assertFalse(
                        (case / "fallback.log").exists(), "fallback gh ran"
                    )
                    self.assertIn(
                        (case / "mock-path").read_text().strip(), result.stderr
                    )
                    if fault == "no-exec-bit":
                        self.assertIn("does not resolve", result.stderr)


if __name__ == "__main__":
    unittest.main()
