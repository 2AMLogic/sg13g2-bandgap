"""Test-only scaffolding shared by the `sim/harness` self-test suites (issue #829).

Not an entry point: the `test_*.py` suites beside it import `TempDirCase`
from here instead of each re-typing the fixture, as five of them did after
#751 and #766 split them apart. Each suite still runs on its own
(`python3 sim/harness/<suite>.py`).

The name deliberately avoids the `test_` prefix. That prefix marks a self-test
`hygiene.yml` must run (`.github/scripts/check_selftests_wired.py`), and the
disposable harness checkout `test_vref_mc_klt.py` builds copies no `test_`
suite except `test_evidence_store.py` -- which imports this module.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


class TempDirCase(unittest.TestCase):
    """A test with one resolved temporary directory, `self.tmp`.

    Cleanup is registered with `addCleanup` rather than left to `tearDown`:
    a subclass that fails later in its own `setUp` still loses its directory.
    """

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # resolve(): inline_deck compares resolved include targets against
        # the PDK root, so the fixture root must already be canonical.
        self.tmp = Path(tmp.name).resolve()

    def write(self, rel: str, text: str) -> Path:
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_json(self, rel: str, obj: dict) -> Path:
        return self.write(rel, json.dumps(obj))
