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

    def inspect(self, expected=0, *extra_args):
        script = SKILLS / "git-commit/scripts/inspect_git.py"
        proc = subprocess.run([sys.executable, "-B", script, *extra_args], cwd=self.root,
                              env=self.env, capture_output=True)
        self.assertEqual(proc.returncode, expected, proc.stderr)
        self.assertNotIn(b"FAKE_VALUE", proc.stdout)
        self.output_size = len(proc.stdout)
        return json.loads(proc.stdout) if proc.stdout.strip() else proc.stderr.decode(errors="replace")

    def test_jira_candidates_by_source(self):
        self.git("branch", "-m", "main")
        self.assertEqual(self.inspect()["jira_candidates"], {"branch": [], "history": []})
        self.commit("base")
        self.assertEqual(self.inspect()["jira_candidates"], {"branch": [], "history": ["OTHER-45"]})
        self.git("checkout", "-b", "topic/demo-123-DEMO-123-other-46")
        for i in range(5):
            self.git("commit", "--allow-empty", "-m", f"demo-{i} DEMO-{i}", "-m", "BODY-9")
        self.assertEqual(self.inspect()["jira_candidates"], {
            "branch": ["DEMO-123", "OTHER-46"],
            "history": ["DEMO-4", "DEMO-3", "DEMO-2", "DEMO-1", "DEMO-0", "OTHER-45"],
        })

    def commit(self, text, filename="file.txt", message="OTHER-45 example"):
        (self.root / filename).write_text(text, encoding="utf-8")
        self.git("add", filename)
        self.git("commit", "-m", message)

    def test_unborn_and_partial_staging(self):
        result = self.inspect()
        self.assertEqual(result["tracking"]["state"], "unborn")
        self.commit("base")
        file = self.root / "改动 1.txt"
        file.write_text('token="FAKE_VALUE"', encoding="utf-8")
        self.git("add", file.name)
        file.write_text("safe", encoding="utf-8")
        (self.root / ".env").touch()
        (self.root / "Thumbs.db").touch()
        before = (self.root / ".git/index").read_bytes()
        result = self.inspect()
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
        result = self.inspect(1)
        self.assertEqual(result["conflicts"], ["file.txt"])
        self.git("merge", "--abort")
        self.git("checkout", "--detach")
        result = self.inspect()
        self.assertEqual(result["tracking"]["state"], "detached")

    def test_cached_tracking_and_missing_ref(self):
        self.commit("base")
        self.git("remote", "add", "origin", str(self.root))
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("branch", "--set-upstream-to=origin/main")
        self.commit("next")
        result = self.inspect()
        self.assertEqual(result["tracking"]["ahead"], 1)
        self.assertEqual(result["tracking"]["target"], "refs/heads/main")
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        result = self.inspect()
        self.assertEqual(result["tracking"]["state"], "missing")

    def test_jira_analysis_smart_recommendation(self):
        self.git("branch", "-m", "dev")
        self.commit("v1", "export.py", "AIME-18480 feat 新增数据导出")
        self.commit("v1", "cache.py", "AIME-18492 fix 修复缓存失效")
        self.commit("v2", "cache.py", "AIME-18492 perf 优化接口性能")
        self.commit("v1", "query.py", "AIME-18505 feat 新增查询条件")
        self.commit("v2", "query.py", "AIME-18505 fix 修复查询异常")

        # High confidence: recent_related >= 2, 100% file overlap, no competing key
        (self.root / "query.py").write_text("v3", encoding="utf-8")
        analysis = self.inspect()["jira_analysis"]
        self.assertTrue(analysis["likely_jira"])
        self.assertEqual(analysis["review_key"], "AIME-18505")
        self.assertEqual(analysis["ranked"][0]["key"], "AIME-18505")
        self.assertEqual(analysis["ranked"][0]["overlap"], ["query.py"])
        self.assertEqual(analysis["ranked"][0]["subjects"], [
            "AIME-18505 fix 修复查询异常",
            "AIME-18505 feat 新增查询条件",
        ])

        # Competing key also has recent_related >= 2 -> low confidence (review_key is None)
        (self.root / "cache.py").write_text("v3", encoding="utf-8")
        self.assertIsNone(self.inspect()["jira_analysis"]["review_key"])

        # Explicit --path scopes back to query.py -> high confidence restored
        scoped = self.inspect(0, "--path", "query.py")["jira_analysis"]
        self.assertEqual(scoped["review_key"], "AIME-18505")
        self.assertEqual(scoped["scope"], ["query.py"])

        # Unknown --path fails cleanly
        err = self.inspect(1, "--path", "missing.py")
        self.assertIn("Inspection failed", err)

        # Low overlap (< 50% of scope) -> low confidence
        (self.root / "cache.py").write_text("v2", encoding="utf-8")
        (self.root / "extra1.py").write_text("x", encoding="utf-8")
        (self.root / "extra2.py").write_text("y", encoding="utf-8")
        self.assertIsNone(self.inspect()["jira_analysis"]["review_key"])

        # Branch key suppresses history review_key
        self.git("checkout", "-b", "feat/AIME-99999")
        self.assertIsNone(self.inspect(0, "--path", "query.py")["jira_analysis"]["review_key"])

    def test_jira_analysis_format_detection_and_recent_adoption(self):
        self.git("branch", "-m", "dev")
        for i in range(5):
            msg = "update docs for AIME-9999" if i == 4 else f":memo: normal commit {i}"
            self.commit(f"v{i}", "readme.txt", msg)
        # Middle-of-title mention does not trigger Jira format
        self.assertFalse(self.inspect()["jira_analysis"]["likely_jira"])

        # Repo recently adopts Jira format in last 4 of 5 commits
        for i in range(4):
            self.commit(f"j{i}", "app.py", f"AIME-100 fix step {i}")
        self.assertTrue(self.inspect()["jira_analysis"]["likely_jira"])

    def test_secret_noise_reduction_and_author_gate(self):
        self.git("branch", "-m", "dev")
        # Commits by another author should not trigger high-confidence review_key for current user
        other_env = dict(self.env, GIT_AUTHOR_EMAIL="other@example.invalid", GIT_COMMITTER_EMAIL="other@example.invalid")
        for idx, msg in enumerate(("AIME-200 feat init", "AIME-200 fix patch")):
            (self.root / "shared.py").write_text(f"v{idx}", encoding="utf-8")
            self.git("add", "shared.py")
            subprocess.run(["git", "commit", "-m", msg], cwd=self.root, capture_output=True, check=True, env=other_env)

        (self.root / "shared.py").write_text(
            'token := req.Token\npassword = ""\nsecret: cfg.Secret\n', encoding="utf-8"
        )
        (self.root / "env_leak.txt").write_text("API_KEY=real_secret_value_123\n", encoding="utf-8")
        result = self.inspect()
        files = {f["path"]: f for f in result["files"]}
        self.assertEqual(files["shared.py"]["flags"], {})
        self.assertEqual(files["env_leak.txt"]["flags"]["worktree"], "possible-secret")
        self.assertIsNone(result["jira_analysis"]["review_key"])

    def test_with_diff_filters_lockfiles_and_secrets_and_detects_style(self):
        self.git("branch", "-m", "main")
        for i in range(3):
            self.commit(f"v{i}", "app.py", f":sparkles: add step {i}")
        (self.root / "app.py").write_text("\n".join(f"line {i}" for i in range(40)), encoding="utf-8")
        (self.root / "package-lock.json").write_text('{"lockfileVersion": 3}\n', encoding="utf-8")
        (self.root / "secret.txt").write_text('token="FAKE_VALUE"\n', encoding="utf-8")
        self.git("add", "app.py", "package-lock.json", "secret.txt")

        result = self.inspect(0, "--with-diff", "--max-diff-lines", "10")
        self.assertEqual(result["jira_analysis"]["detected_style"], "gitmoji")
        by_path = {entry["path"]: entry for entry in result["diff_summary"]["files"]}
        self.assertTrue(by_path["app.py"]["truncated"])
        self.assertEqual(by_path["package-lock.json"]["skipped"], "lockfile")
        self.assertEqual(by_path["secret.txt"]["skipped"], "possible-secret")

    def test_compact_diff_shares_utf8_budget(self):
        for n in range(20):
            (self.root / f"part-{n}.txt").write_text(('长"\\' * 3000 + "\n") * 3, encoding="utf-8")
        result = self.inspect(0, "--with-diff")
        self.assertLessEqual(self.output_size, 10240)
        entries = result["diff_summary"]["files"]
        self.assertEqual(len(entries), 20)
        self.assertTrue(all(e["excerpt"].startswith("长") and e["truncated"] for e in entries))

    def test_large_scope_preserves_inventory_and_risks(self):
        for n in range(83):
            (self.root / f"module-{n}.py").write_text("print(42)\n", encoding="utf-8")
        (self.root / ".env").touch()
        result = self.inspect(0, "--with-diff")
        self.assertLessEqual(self.output_size, 10240)
        self.assertEqual(len(result["files"]), 84)
        self.assertEqual(result["risks"][0]["rule"], "sensitive-name")
        self.assertTrue(result["diff_summary"]["inline_excerpts"])
        self.assertEqual(sum(bool(f.get("excerpt")) for f in result["files"]), 83)

    def test_redacted_risk_origins_and_removed_secret(self):
        old = 'token="FAKE_VALUE"\n'
        self.commit(old + "base\n")
        file = self.root / "file.txt"
        file.write_text(old + "changed\n", encoding="utf-8")
        self.git("add", "file.txt")
        file.write_text(old + 'password="FAKE_VALUE"\n', encoding="utf-8")
        result = self.inspect(0, "--with-diff")
        risks = result["risks"]
        self.assertEqual([(r["source"], r["line"], r["origin"]) for r in risks],
                         [("index", 1, "existing"), ("worktree", 1, "existing"),
                          ("worktree", 2, "added")])
        self.assertTrue(all(r["rule"] == "assignment" for r in risks))
        file.write_text("safe\n", encoding="utf-8")
        self.git("add", "file.txt")
        result = self.inspect(0, "--with-diff")
        self.assertEqual(result["diff_summary"]["files"][0]["skipped"], "possible-secret")

    def test_push_check_ready_diverged_and_secret_block(self):
        self.git("branch", "-m", "main")
        self.commit("base", "app.py", ":tada: init")
        remote = tempfile.TemporaryDirectory()
        self.addCleanup(remote.cleanup)
        bare = Path(remote.name) / "bare_remote.git"
        subprocess.run(["git", "init", "--bare", str(bare)], capture_output=True, check=True, env=self.env)
        self.git("remote", "add", "origin", str(bare))

        # First push (remote branch does not exist yet)
        first = self.inspect(0, "--push-check")
        self.assertTrue(first["ready"])
        self.assertTrue(first["first_push"])
        self.git("push", "-u", "origin", "main")

        # Up-to-date -> not ready (ahead == 0)
        up = self.inspect(1, "--push-check")
        self.assertFalse(up["ready"])
        self.assertEqual(up["reason"], "up-to-date")

        # Clean local commit ahead -> ready
        self.commit("next", "app.py", ":bug: fix logic")
        ahead = self.inspect(0, "--push-check")
        self.assertTrue(ahead["ready"])
        self.assertEqual(ahead["ahead"], 1)
        self.assertEqual(len(ahead["commits"]), 1)

        # Unpushed commit introducing a secret -> blocked without leaking value
        self.commit('api_key="FAKE_VALUE"', "leak.txt", ":wrench: bad config")
        blocked = self.inspect(1, "--push-check")
        self.assertFalse(blocked["ready"])
        self.assertEqual(blocked["reason"], "secret-risk")
        self.assertEqual(blocked["secret_risks"][0]["path"], "leak.txt")
