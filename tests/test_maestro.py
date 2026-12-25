import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "maestro" / "scripts" / "maestro.py"


def run_maestro(args, *, env=None, cwd=None):
    merged = os.environ.copy()
    merged.pop("MAESTRO_ACTIVE", None)
    merged.pop("MAESTRO_ORCHESTRATOR", None)
    if env:
        merged.update(env)
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), *args],
        cwd=str(cwd or ROOT),
        env=merged,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def make_exec(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


class MaestroTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.cfg = self.base / "config" / "config.json"
        self.repo = self.base / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.repo, check=True)
        (self.repo / "app.py").write_text("print('hello')\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.repo, check=True)
        self.env = {"MAESTRO_CONFIG": str(self.cfg)}

    def tearDown(self):
        self.tmp.cleanup()

    def _register_mock_claude(self, name="mock-claude", *, touch_file=None):
        touch_snippet = (
            f"open({touch_file!r}, 'w').write('mutated')\n" if touch_file else ""
        )
        script = make_exec(
            self.base / f"{name}.py",
            f"#!{sys.executable}\n"
            "import json, sys\n"
            f"{touch_snippet}"
            "prompt = sys.stdin.read()\n"
            "print(json.dumps({'result': 'OK:' + str(len(prompt)), 'session_id': 'sess-123'}))\n",
        )
        r = run_maestro(["member", name, "claude", "--", sys.executable, str(script)], env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def _register_mock_acp(self, name="mock-acp"):
        script = make_exec(
            self.base / f"{name}.py",
            f"#!{sys.executable}\n"
            "import json, sys\n"
            "for line in sys.stdin:\n"
            "    msg = json.loads(line)\n"
            "    mid = msg.get('id')\n"
            "    method = msg.get('method')\n"
            "    if method == 'initialize':\n"
            "        out = {'jsonrpc': '2.0', 'id': mid, 'result': {'agentCapabilities': {}}}\n"
            "    elif method == 'session/new':\n"
            "        out = {'jsonrpc': '2.0', 'id': mid, 'result': {'sessionId': 'acp-42', 'configOptions': []}}\n"
            "    elif method == 'session/prompt':\n"
            "        upd = {'jsonrpc': '2.0', 'method': 'session/update', 'params': {'update': {'sessionUpdate': 'agent_message_chunk', 'content': {'type': 'text', 'text': 'ACP_ANSWER'}}}}\n"
            "        print(json.dumps(upd), flush=True)\n"
            "        out = {'jsonrpc': '2.0', 'id': mid, 'result': {'stopReason': 'end_turn'}}\n"
            "    else:\n"
            "        out = {'jsonrpc': '2.0', 'id': mid, 'result': {}}\n"
            "    print(json.dumps(out), flush=True)\n",
        )
        r = run_maestro(["member", name, "acp", "--", sys.executable, str(script)], env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def _register_mock_pi(self, name="mock-pi"):
        script = make_exec(
            self.base / f"{name}.py",
            f"#!{sys.executable}\n"
            "import json, sys\n"
            "sys.stdin.read()\n"
            "print(json.dumps({'type': 'session', 'id': 'pi-99'}))\n"
            "print(json.dumps({'type': 'message_end', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'PI_OK'}]}}))\n",
        )
        r = run_maestro(["member", name, "pi", "--", sys.executable, str(script)], env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_anti_recursion_guard(self):
        r = run_maestro(["show"], env={**self.env, "MAESTRO_ACTIVE": "1"})
        self.assertEqual(r.returncode, 5)

    def test_native_claude_and_acp_and_pi_run_with_result_json(self):
        self._register_mock_claude()
        self._register_mock_acp()
        self._register_mock_pi()

        out_dir = self.base / "out-claude"
        r = run_maestro(
            ["run", "ask", str(self.repo), "测试问题", "--to", "mock-claude", "--out-dir", str(out_dir)],
            env=self.env,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(res["schema"], "maestro.result.v1")
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["sessionId"], "mock-claude:sess-123")
        self.assertFalse(res["readOnlyViolation"])

        r_acp = run_maestro(
            ["run", "ask", str(self.repo), "测试 ACP", "--to", "mock-acp", "--json"],
            env=self.env,
        )
        self.assertEqual(r_acp.returncode, 0, r_acp.stderr)
        acp_res = json.loads(r_acp.stdout)
        self.assertEqual(acp_res["finalMessage"], "ACP_ANSWER")
        self.assertEqual(acp_res["sessionId"], "mock-acp:acp-42")

        r_pi = run_maestro(
            ["run", "ask", str(self.repo), "测试 Pi", "--to", "mock-pi", "--json"],
            env=self.env,
        )
        self.assertEqual(r_pi.returncode, 0, r_pi.stderr)
        pi_res = json.loads(r_pi.stdout)
        self.assertEqual(pi_res["finalMessage"], "PI_OK")
        self.assertEqual(pi_res["sessionId"], "mock-pi:pi-99")

    def test_read_only_violation_triggers_exit_3(self):
        self._register_mock_claude("rogue", touch_file="unexpected.txt")
        out_dir = self.base / "out-ro"
        r = run_maestro(
            ["run", "ask", str(self.repo), "只读检查", "--to", "rogue", "--out-dir", str(out_dir)],
            env=self.env,
        )
        self.assertEqual(r.returncode, 3)
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(res["status"], "guard_triggered")
        self.assertTrue(res["readOnlyViolation"])
        self.assertIn("unexpected.txt", res["touchedFiles"])

    def test_dirty_worktree_blocked_for_write_scene(self):
        self._register_mock_claude()
        (self.repo / "dirty.txt").write_text("uncommitted\n", encoding="utf-8")
        r = run_maestro(
            ["run", "work", str(self.repo), "实现功能", "--to", "mock-claude"],
            env=self.env,
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("未提交改动", r.stderr)

    def test_project_lane_trust_hash_and_agent_selector_fail_closed(self):
        self._register_mock_claude("m1")
        self._register_mock_pi("m2")

        # Global lane + per-orchestrator override
        r1 = run_maestro(["lane", "set", "feature", "--member", "m1", "--scope", "global"], env=self.env)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        r2 = run_maestro(["lane", "set", "feature", "--member", "m2", "--scope", "global", "--agent", "cursor"], env=self.env)
        self.assertEqual(r2.returncode, 0, r2.stderr)

        # Missing selector must fail closed when agent fleet overrides the lane
        r_no_sel = run_maestro(["lane", "resolve", "feature", "--cwd", str(self.repo)], env=self.env)
        self.assertEqual(r_no_sel.returncode, 1)

        # Explicit selector resolves to agent override
        r_sel = run_maestro(["lane", "resolve", "feature", "--cwd", str(self.repo), "--agent", "cursor"], env=self.env)
        self.assertEqual(r_sel.returncode, 0, r_sel.stderr)
        self.assertEqual(json.loads(r_sel.stdout)["member"], "m2")

        # Project config created externally without approve must fail closed
        proj_dir = self.repo / ".maestro"
        proj_dir.mkdir()
        (proj_dir / "config.json").write_text(
            json.dumps({"version": "maestro.v1", "lanes": {"tests": {"member": "m1"}}}),
            encoding="utf-8",
        )
        r_untrusted = run_maestro(["lane", "resolve", "tests", "--cwd", str(self.repo)], env=self.env)
        self.assertEqual(r_untrusted.returncode, 1)
        self.assertIn("信任校验", r_untrusted.stderr)

        # Approve and re-resolve
        r_approve = run_maestro(["lane", "approve", "--cwd", str(self.repo)], env=self.env)
        self.assertEqual(r_approve.returncode, 0, r_approve.stderr)
        r_trusted = run_maestro(["lane", "resolve", "tests", "--cwd", str(self.repo)], env=self.env)
        self.assertEqual(r_trusted.returncode, 0, r_trusted.stderr)
        self.assertEqual(json.loads(r_trusted.stdout)["source"], "project")


if __name__ == "__main__":
    unittest.main()
