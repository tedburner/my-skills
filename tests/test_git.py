import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILLS = Path(__file__).resolve().parents[1] / "skills"


class GitInspection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        for key in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
            self.env.pop(key, None)
        self.git("init", "-b", "topic/demo-123")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")

    def git(self, *args, check=True):
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, check=check,
                              env=self.env).returncode

    def inspect(self, expected=0):
        for name in ("git-commit", "git-commit-jira"):
            proc = subprocess.run([sys.executable, "-B", SKILLS / name / "scripts/inspect_git.py"],
                                  cwd=self.root, env=self.env, capture_output=True)
            self.assertEqual(proc.returncode, expected, proc.stderr)
            self.assertNotIn(b"FAKE_VALUE", proc.stdout)
            result = json.loads(proc.stdout)
            self.assertEqual("jira_candidates" in result, name.endswith("jira"))
            yield result

    def commit(self, text):
        (self.root / "file.txt").write_text(text, encoding="utf-8")
        self.git("add", "file.txt")
        self.git("commit", "-m", "OTHER-45 example")

    def test_unborn_and_partial_staging(self):
        for result in self.inspect():
            self.assertEqual(result["tracking"]["state"], "unborn")
        self.commit("base")
        file = self.root / "改动 1.txt"
        file.write_text('token="FAKE_VALUE"', encoding="utf-8")
        self.git("add", file.name)
        file.write_text("safe", encoding="utf-8")
        (self.root / ".env").touch()
        (self.root / "Thumbs.db").touch()
        before = (self.root / ".git/index").read_bytes()
        for result in self.inspect():
            files = {f["path"]: f for f in result["files"]}
            self.assertEqual(files[file.name]["flags"], {"index": "possible-secret"})
            self.assertEqual(files[".env"]["flags"]["worktree"], "sensitive-name")
            self.assertEqual(files["Thumbs.db"]["flags"]["worktree"], "noise")
            self.assertEqual(result["tracking"]["state"], "unset")
        self.assertEqual(result["jira_candidates"], {"branch": ["DEMO-123"], "history": ["OTHER-45"]})
        self.assertEqual(before, (self.root / ".git/index").read_bytes())

    def test_conflict_and_detached(self):
        self.commit("base")
        self.git("checkout", "-b", "other")
        self.commit("left")
        self.git("checkout", "topic/demo-123")
        self.commit("right")
        self.assertNotEqual(self.git("merge", "other", check=False), 0)
        for result in self.inspect(1):
            self.assertEqual(result["conflicts"], ["file.txt"])
        self.git("merge", "--abort")
        self.git("checkout", "--detach")
        for result in self.inspect():
            self.assertEqual(result["tracking"]["state"], "detached")

    def test_cached_tracking_and_missing_ref(self):
        self.commit("base")
        self.git("remote", "add", "origin", str(self.root))
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("branch", "--set-upstream-to=origin/main")
        self.commit("next")
        for result in self.inspect():
            self.assertEqual(result["tracking"]["ahead"], 1)
            self.assertEqual(result["tracking"]["target"], "refs/heads/main")
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        for result in self.inspect():
            self.assertEqual(result["tracking"]["state"], "missing")
