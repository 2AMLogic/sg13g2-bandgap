#!/usr/bin/env python3
"""Self-test for `install-pinned-binary.sh`.

    python3 .github/scripts/test_install_pinned_binary.py

Black-box, as the hygiene job runs the installer: every case runs it as a
subprocess against a local HTTP endpoint on 127.0.0.1 and checks the exit
status, the installed file, the $GITHUB_PATH file and the marker the fixture
binary writes when it is run. A refused connection is a loopback port nothing
listens on; in the refuses-then-serves case the server starts only once the
installer has reported its first failed attempt. Stdlib only; no network
beyond the loopback interface.

Issue #932: one transient `curl: (7)` on the pinned loom-daemon download
failed a docs-only PR's required `hygiene` check (#931).
"""

from __future__ import annotations

import hashlib
import http.server
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

INSTALLER = Path(__file__).resolve().parent / "install-pinned-binary.sh"

#: A stand-in release binary: records its arguments, then prints a version.
FIXTURE = b"""#!/bin/sh
printf '%s\\n' "$@" > "$INSTALL_TEST_MARKER"
echo "fixture-binary 1.0.0"
"""
PIN = hashlib.sha256(FIXTURE).hexdigest()
OTHER_PIN = hashlib.sha256(b"some other build\n").hexdigest()

#: A verified binary that does not start: records its arguments, then fails.
BROKEN = b"""#!/bin/sh
printf '%s\\n' "$@" > "$INSTALL_TEST_MARKER"
echo "fixture-binary: cannot start" >&2
exit 3
"""
BROKEN_PIN = hashlib.sha256(BROKEN).hexdigest()

WAIT = 60  # seconds before a stuck installer is killed


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.server.requests += 1
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.server.payload)))
        self.end_headers()
        self.wfile.write(self.server.payload)

    def log_message(self, format: str, *args: object) -> None:
        pass


class Endpoint(http.server.HTTPServer):
    """Serves `payload` to every GET on a loopback port and counts requests."""

    def __init__(self, port: int, payload: bytes) -> None:
        self.payload = payload
        self.requests = 0
        super().__init__(("127.0.0.1", port), _Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()


def refused_port() -> int:
    """A loopback port nothing listens on, so connections to it are refused."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Sandbox:
    """One case's install directory, $GITHUB_PATH file and run marker."""

    def __init__(self, root: Path) -> None:
        root.mkdir(parents=True)
        self.bin = root / "loom-bin"
        self.dest = self.bin / "loom-daemon"
        self.path_file = root / "github-path"
        self.marker = root / "ran-with"
        self.path_file.write_text("/pre/existing\n", encoding="utf-8")

    def install(self, url: str, pin: str, *options: str, path_file: bool = True,
                start_after_first_failure=None) -> tuple[int, str]:
        """Runs the installer the way the hygiene job does: (exit status, output)."""
        env = dict(os.environ, INSTALL_TEST_MARKER=str(self.marker),
                   no_proxy="127.0.0.1", NO_PROXY="127.0.0.1")
        if path_file:
            env["GITHUB_PATH"] = str(self.path_file)
        else:
            self.path_file.unlink()
            env.pop("GITHUB_PATH", None)
        proc = subprocess.Popen([str(INSTALLER), url, pin, str(self.dest), *options],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, env=env)
        lines: list[str] = []
        pending = [start_after_first_failure] if start_after_first_failure else []

        def pump() -> None:
            for line in proc.stdout:
                lines.append(line)
                if pending and "retrying" in line:
                    pending.pop()()

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        try:
            rc = proc.wait(timeout=WAIT)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait()
            lines.append(f"\nSELF-TEST: installer still running after {WAIT}s; killed\n")
        reader.join(timeout=WAIT)
        return rc, "".join(lines)

    def installed(self, payload: bytes) -> bool:
        """The verified `payload` is in place and executable."""
        return (self.dest.is_file() and os.access(self.dest, os.X_OK)
                and self.dest.read_bytes() == payload)

    def ran_with(self) -> str | None:
        """The arguments the fixture binary was run with, if it ever ran."""
        if not self.marker.exists():
            return None
        return self.marker.read_text(encoding="utf-8")

    def path_untouched(self) -> bool:
        """$GITHUB_PATH still holds only the entry that was there before."""
        return self.path_file.read_text(encoding="utf-8") == "/pre/existing\n"

    def nothing_installed(self) -> bool:
        """No DEST and nothing executable anywhere in the install directory."""
        executables = [p for p in self.bin.rglob("*") if p.is_file() and os.access(p, os.X_OK)]
        return not self.dest.exists() and not executables


def main() -> int:
    failures = 0

    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)

        def expect(label: str, ok: bool, detail: str = "") -> None:
            nonlocal failures
            print(f"  {'ok  ' if ok else 'FAIL'} {label}")
            if not ok:
                failures += 1
                if detail:
                    print(detail, file=sys.stderr)

        def run(name: str, payload: bytes, pin: str, *options: str, serving: str,
                path_file: bool = True) -> tuple[Sandbox, int, str, int]:
            """Installs `payload` into a fresh sandbox.

            `serving` says when the endpoint starts: "up_front", only
            "after_first_failure", or "never". Returns the sandbox, the
            installer's exit status and output, and the requests the endpoint saw.
            """
            sb = Sandbox(root / name)
            port = refused_port()
            servers: list[Endpoint] = []

            def start() -> None:
                servers.append(Endpoint(port, payload))

            if serving == "up_front":
                start()
            rc, out = sb.install(
                f"http://127.0.0.1:{port}/loom-daemon", pin, *options,
                path_file=path_file,
                start_after_first_failure=start if serving == "after_first_failure" else None)
            for server in servers:
                server.shutdown()
                server.server_close()
            return sb, rc, out, sum(server.requests for server in servers)

        print("case 1: the endpoint refuses, then serves the pinned bytes")
        sb, rc, out, requests = run("flaky", FIXTURE, PIN, "--attempts", "3", "--delay", "1",
                                    serving="after_first_failure")
        expect("the install succeeds after a retry", rc == 0, f"rc={rc}\n{out}")
        expect("the refused attempt is reported as curl exit 7 and retried",
               "curl exit 7" in out and "retrying" in out, out)
        expect("the verified binary is installed executable and byte-identical",
               sb.installed(FIXTURE))
        expect("the binary is run, with --version, only once it is verified",
               sb.ran_with() == "--version\n")
        expect("its directory is appended to $GITHUB_PATH",
               sb.path_file.read_text(encoding="utf-8") == f"/pre/existing\n{sb.bin}\n")
        expect("only the successful attempt reached the endpoint", requests == 1,
               f"requests={requests}")

        print("case 2: the endpoint refuses every attempt")
        sb, rc, out, _ = run("refused", FIXTURE, PIN, "--attempts", "3", "--delay", "0",
                             serving="never")
        expect("the install fails", rc == 1, f"rc={rc}\n{out}")
        expect("it reports the exhausted attempts and the last curl exit",
               "all 3 attempt(s)" in out and "curl exit 7" in out, out)
        expect("nothing is installed or made executable", sb.nothing_installed())
        expect("the binary is never run", sb.ran_with() is None)
        expect("$GITHUB_PATH is untouched", sb.path_untouched())

        print("case 3: the endpoint serves bytes that do not match the pinned sha256")
        sb, rc, out, requests = run("mismatch", FIXTURE, OTHER_PIN, serving="up_front")
        expect("the install fails", rc == 1, f"rc={rc}\n{out}")
        expect("it reports the mismatch with both digests",
               "sha256 mismatch" in out and OTHER_PIN in out and PIN in out, out)
        expect("a mismatch is not retried", requests == 1, f"requests={requests}")
        expect("nothing is installed or made executable", sb.nothing_installed())
        expect("the binary is never run", sb.ran_with() is None)
        expect("$GITHUB_PATH is untouched", sb.path_untouched())

        print("case 4: the endpoint serves the pinned bytes on the first attempt")
        sb, rc, out, requests = run("plain", FIXTURE, PIN, serving="up_front")
        expect("the install succeeds without retrying",
               rc == 0 and "retrying" not in out, f"rc={rc}\n{out}")
        expect("the verified binary is installed executable and byte-identical",
               sb.installed(FIXTURE))
        expect("the binary is run with --version", sb.ran_with() == "--version\n")
        expect("its directory is appended to $GITHUB_PATH",
               sb.path_file.read_text(encoding="utf-8") == f"/pre/existing\n{sb.bin}\n")
        expect("the endpoint saw one request", requests == 1, f"requests={requests}")

        print("case 5: a verified binary that does not start")
        sb, rc, out, _ = run("broken", BROKEN, BROKEN_PIN, serving="up_front")
        expect("the install fails", rc == 1, f"rc={rc}\n{out}")
        expect("the binary's own failure is surfaced",
               "--version" in out and "cannot start" in out, out)
        expect("the binary was run after verification", sb.ran_with() == "--version\n")
        expect("DEST does not exist and nothing is executable in the install dir",
               sb.nothing_installed())
        expect("$GITHUB_PATH is untouched", sb.path_untouched())

        print("case 5b: a verified binary that does not start, over a previous install")
        sb = Sandbox(root / "broken-reinstall")
        sb.bin.mkdir()
        sb.dest.write_bytes(FIXTURE)
        sb.dest.chmod(0o755)
        port = refused_port()
        server = Endpoint(port, BROKEN)
        rc, out = sb.install(f"http://127.0.0.1:{port}/loom-daemon", BROKEN_PIN)
        server.shutdown()
        server.server_close()
        expect("the install fails", rc == 1, f"rc={rc}\n{out}")
        expect("the previous binary is still in place, executable and unchanged",
               sb.installed(FIXTURE))
        expect("no staging file is left behind", list(sb.bin.iterdir()) == [sb.dest])
        expect("$GITHUB_PATH is untouched", sb.path_untouched())

        print("case 5c: a bare DEST filename is run from the current directory, not PATH")
        sb = Sandbox(root / "bare")
        port = refused_port()
        server = Endpoint(port, FIXTURE)
        env = dict(os.environ, INSTALL_TEST_MARKER=str(sb.marker), GITHUB_PATH=str(sb.path_file),
                   no_proxy="127.0.0.1", NO_PROXY="127.0.0.1")
        proc = subprocess.run([str(INSTALLER), f"http://127.0.0.1:{port}/loom-daemon", PIN,
                               "bare-dest-fixture"], cwd=sb.bin.parent, env=env, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=WAIT)
        server.shutdown()
        server.server_close()
        bare = sb.bin.parent / "bare-dest-fixture"
        expect("the install succeeds", proc.returncode == 0, f"rc={proc.returncode}\n{proc.stdout}")
        expect("the binary is installed executable and byte-identical",
               bare.is_file() and os.access(bare, os.X_OK) and bare.read_bytes() == FIXTURE)
        expect("the absolute install directory is appended to $GITHUB_PATH",
               sb.path_file.read_text(encoding="utf-8")
               == f"/pre/existing\n{sb.bin.parent.resolve()}\n")

        print("case 5d: two overlapping installs to one DEST")
        sb = Sandbox(root / "overlap")
        port = refused_port()
        server = Endpoint(port, FIXTURE)
        url = f"http://127.0.0.1:{port}/loom-daemon"
        nested: list[tuple[int, str]] = []
        # The first install's binary check runs a whole second install, so the
        # two overlap while the first still holds its staged file.
        outer = b"""#!/bin/sh
if [ -z "$INSTALL_TEST_NESTED" ]; then
  : > "$INSTALL_TEST_MARKER"
  while [ ! -e "$INSTALL_TEST_MARKER.done" ]; do sleep 0.05; done
fi
echo "fixture-binary 1.0.0"
"""
        server.payload = outer
        pin = hashlib.sha256(outer).hexdigest()

        def second() -> None:
            deadline = time.monotonic() + WAIT
            while not sb.marker.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            env = dict(os.environ, INSTALL_TEST_NESTED="1", GITHUB_PATH=str(sb.path_file),
                       no_proxy="127.0.0.1", NO_PROXY="127.0.0.1")
            proc = subprocess.run([str(INSTALLER), url, pin, str(sb.dest)], env=env, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=WAIT)
            nested.append((proc.returncode, proc.stdout))
            Path(f"{sb.marker}.done").touch()

        other = threading.Thread(target=second, daemon=True)
        other.start()
        rc, out = sb.install(url, pin)
        other.join(timeout=WAIT)
        server.shutdown()
        server.server_close()
        expect("the first install succeeds", rc == 0, f"rc={rc}\n{out}")
        expect("the overlapping install succeeds",
               [code for code, _ in nested] == [0], f"{nested}")
        expect("the verified binary is installed executable and byte-identical",
               sb.installed(outer))
        expect("no staging file is left behind", list(sb.bin.iterdir()) == [sb.dest])

        print("case 5e: DEST is an existing directory")
        sb = Sandbox(root / "dest-dir")
        sb.dest.mkdir(parents=True)
        port = refused_port()
        server = Endpoint(port, FIXTURE)
        rc, out = sb.install(f"http://127.0.0.1:{port}/loom-daemon", PIN)
        server.shutdown()
        server.server_close()
        expect("the install fails, naming the directory",
               rc == 1 and "is a directory" in out, f"rc={rc}\n{out}")
        expect("nothing is put inside or beside it",
               list(sb.bin.iterdir()) == [sb.dest] and not list(sb.dest.iterdir()))
        expect("the binary is never run", sb.ran_with() is None)
        expect("$GITHUB_PATH is untouched", sb.path_untouched())

        print("case 6: no $GITHUB_PATH is set (a local run)")
        sb, rc, out, _ = run("no-path", FIXTURE, PIN, serving="up_front", path_file=False)
        expect("the install succeeds without a path file",
               rc == 0 and not sb.path_file.exists(), f"rc={rc}\n{out}")
        expect("the verified binary is installed executable and byte-identical",
               sb.installed(FIXTURE))

        print("case 7: an unusable --attempts fails before any download")
        sb, rc, out, requests = run("bad-attempts", FIXTURE, PIN, "--attempts", "0",
                                    serving="up_front")
        expect("the install fails, naming the bad value",
               rc == 1 and "--attempts must be a positive integer" in out, f"rc={rc}\n{out}")
        expect("nothing is requested, installed or run",
               requests == 0 and sb.nothing_installed() and sb.ran_with() is None)

    if failures:
        print(f"\n{failures} check(s) failed", file=sys.stderr)
        return 1
    print("OK: all install-pinned-binary self-test cases passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
