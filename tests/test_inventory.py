from pathlib import Path
import runpy
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
validate = runpy.run_path(str(ROOT / "scripts/validate_skills.py"))["validate"]


class Inventory(unittest.TestCase):
    def test_repository(self):
        self.assertEqual(validate(ROOT), [])

    def test_reject_invalid_resources_and_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "skills/example"
            (folder / "scripts").mkdir(parents=True)
            (folder / "agents").mkdir()
            (folder / "agents/openai.yaml").write_text('interface:\n  display_name: "Example"\n')
            (folder / "SKILL.md").write_text(
                '---\nname: different\nversion: 1.0.0\ndisable-model-invocation: true\ndescription: example\n---\n'
                '```\nplain block\n```\n[missing](absent.md)\n'
                '`scripts/missing.py`\n`python skills/example/scripts/missing.py`\ngit rev-parse @{u}\n')
            (folder / "scripts/broken.py").write_text("if True\n")
            (root / "README.md").write_text("| 技能名称 | 命令 | 说明 |\n| Example | `/example` | Demo |", encoding="utf-8")
            (root / "AGENTS.md").write_text("")
            (root / "skills/RESOLVER.md").write_text("| `other` | `/other` | mismatch |\n", encoding="utf-8")
            issues = "\n".join(validate(root))
            for problem in (
                "Inventory",
                "Resolver mismatch",
                "invalid name",
                "must not declare version",
                "untagged code fence",
                "allow_implicit_invocation",
                "metadata",
                "absent.md",
                "missing.py",
                "hardcoded repo script path",
                "nonportable",
                "broken.py",
            ):
                self.assertIn(problem, issues)
