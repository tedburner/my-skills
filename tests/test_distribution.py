from pathlib import Path
import os
import runpy
import shutil
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
build_metadata = runpy.run_path(str(ROOT / "scripts/build_metadata.py"))
package_skills = runpy.run_path(str(ROOT / "scripts/package_skills.py"))


class Distribution(unittest.TestCase):
    def test_generated_metadata_is_in_sync(self):
        self.assertEqual(build_metadata["sync_metadata"](ROOT, check=True), [])

    def test_allowlist_packaging_excludes_scratch_and_includes_skills(self):
        files, unmatched = package_skills["collect_package_files"](ROOT)
        self.assertEqual(unmatched, [])
        self.assertEqual(package_skills["verify_package_coverage"](ROOT, files, unmatched), [])
        rels = {p.relative_to(ROOT).as_posix() for p in files}
        self.assertIn("plugin.json", rels)
        self.assertIn("skills/RESOLVER.md", rels)
        self.assertIn("rules/anti-patterns.md", rels)
        self.assertFalse(any(r.endswith(".zip") or r.endswith(".miora") or ".DS_Store" in r for r in rels))

        with tempfile.TemporaryDirectory() as tmp:
            out_zip = Path(tmp) / "bundle.zip"
            package_skills["build_zip"](ROOT, files, out_zip)
            with zipfile.ZipFile(out_zip) as zf:
                names = set(zf.namelist())
                self.assertIn("VERSION", names)
                self.assertIn("skills/maestro/scenes/challenge.md", names)

    def test_setup_rule_script_idempotent_across_targets(self):
        script = ROOT / "scripts/setup-rule.sh"
        with tempfile.TemporaryDirectory() as tmp:
            bash = shutil.which("bash") or "bash"
            env = {"HOME": tmp, "TMPDIR": Path(tmp).as_posix(), "PATH": "/usr/bin:/bin:/usr/local/bin"}
            if os.name == "nt":
                # System32/bash.exe launches WSL and cannot use Windows script paths.
                git_bash = Path(shutil.which("git")).parents[1] / "bin" / "bash.exe"
                if git_bash.is_file():
                    bash = str(git_bash)
                env["SystemRoot"] = os.environ["SystemRoot"]
            for target in ("claude-code", "antigravity", "codex"):
                for _ in range(2):
                    proc = subprocess.run(
                        [bash, str(script), "anti-patterns", target],
                        env=env,
                        capture_output=True,
                        encoding="utf-8", errors="replace",
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue((Path(tmp) / ".claude/rules/anti-patterns.md").is_file())
            self.assertTrue((Path(tmp) / ".gemini/config/rules/anti-patterns.md").is_file())
            codex_agents = (Path(tmp) / ".codex/AGENTS.md").read_text(encoding="utf-8")
            self.assertEqual(codex_agents.count("<!-- my-skills:rule:anti-patterns:start -->"), 1)
            self.assertEqual(codex_agents.count("<!-- my-skills:rule:anti-patterns:end -->"), 1)
