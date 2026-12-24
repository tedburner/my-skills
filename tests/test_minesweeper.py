import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/minesweeper/scripts/minesweeper.py"


class Minesweeper(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.row = dict(id="LIMIT", status="confirmed", priority="P2", location="x.py:3",
                        evidence="boundary test failed", impact="extra batch", action="check limit")

    def cli(self, *args, ok=True):
        p = subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)], capture_output=True)
        self.assertEqual(p.returncode, 0 if ok else 2, p.stderr)
        if ok:
            return json.loads(p.stdout)

    def report(self, name, rows, **changes):
        file = self.root / name
        doc = dict(project="demo", revision=name, scope="export", mode="focus", findings=rows, gaps=[])
        doc.update(changes)
        file.write_text(json.dumps(doc), encoding="utf-8")
        return file

    def test_inventory(self):
        (self.root / "x.py").touch()
        (self.root / "node_modules").mkdir()
        (self.root / "node_modules/x.js").touch()
        result = self.cli("inventory", self.root)
        self.assertEqual(result["extensions"], {".py": 1})
        self.assertEqual(result["skipped"], {"node_modules": 1})
        self.cli("inventory", self.root / "x.py", ok=False)

    def test_invalid_reports(self):
        for rows in ([self.row, self.row], [dict(self.row, priority="P9")],
                     [dict(self.row, status="pending", missing="logs")],
                     [dict(self.row, status="resolved", priority=None)], [dict(self.row, evidence=" ")]):
            self.cli("validate", self.report("bad", rows), ok=False)
        self.cli("compare", self.report("before", []), self.report("after", [], project="other"), ok=False)

    def test_recheck(self):
        old = self.report("old", [self.row, dict(self.row, id="OTHER")])
        fixed = dict(self.row, status="resolved", priority=None, verification="limit test passed")
        pending = dict(self.row, id="NEW", status="pending", priority=None, missing="policy")
        new = self.report("new", [fixed, pending], mode="verify")
        self.assertEqual(self.cli("validate", new)["counts"], {"resolved": 1, "pending": 1})
        change = self.cli("compare", old, new)
        self.assertEqual(change["not_rechecked"], ["OTHER"])
        self.assertEqual(change["added"], ["NEW"])
        self.assertTrue(change["coverage_changed"])
        self.assertEqual(change["changed"]["LIMIT"]["after"], ["resolved", None])
