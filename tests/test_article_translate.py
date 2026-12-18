import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "skills/article-translate/scripts/translate_helper.py"


def run_helper(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(HELPER), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class ArticleTranslateHelperTests(unittest.TestCase):
    def test_stats_routes_and_delivery_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)

            short_doc = base / "short.md"
            short_doc.write_text("Hello world. This is a quick test.", encoding="utf-8")
            res = run_helper("stats", str(short_doc))
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["route"], "short")
            self.assertEqual(data["delivery"], "inline")

            medium_doc = base / "medium.md"
            medium_doc.write_text("# Title\n\n" + ("word " * 500) + "\n", encoding="utf-8")
            res = run_helper("stats", str(medium_doc))
            self.assertEqual(res.returncode, 0)
            data = json.loads(res.stdout)
            self.assertEqual(data["route"], "standard")
            self.assertEqual(data["delivery"], "inline")

            long_doc = base / "long.md"
            long_doc.write_text("# Title\n\n" + ("word " * 2200) + "\n", encoding="utf-8")
            res = run_helper("stats", str(long_doc))
            self.assertEqual(res.returncode, 0)
            data = json.loads(res.stdout)
            self.assertEqual(data["route"], "chunked")
            self.assertEqual(data["delivery"], "inline")

            very_long_doc = base / "very_long.md"
            very_long_doc.write_text("# 标题\n\n" + ("中" * 5200) + "\n", encoding="utf-8")
            res = run_helper("stats", str(very_long_doc))
            self.assertEqual(res.returncode, 0)
            data = json.loads(res.stdout)
            self.assertEqual(data["route"], "chunked")
            self.assertEqual(data["delivery"], "file")

    def test_init_merge_numeric_order_and_safe_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "custom-work"
            out_file = Path(tmp) / "final.md"

            res_init = run_helper("init", str(work_dir))
            self.assertEqual(res_init.returncode, 0)
            self.assertTrue((work_dir / ".translate-work-marker").is_file())

            # Create chunk-1, chunk-2, chunk-10 to verify numeric sorting.
            (work_dir / "chunk-10.t2.md").write_text("第十块内容。", encoding="utf-8")
            (work_dir / "chunk-1.t2.md").write_text("# 标题", encoding="utf-8")
            (work_dir / "chunk-2.t2.md").write_text("第二块内容。", encoding="utf-8")

            res_merge = run_helper("merge", str(work_dir), str(out_file))
            self.assertEqual(res_merge.returncode, 0, res_merge.stderr)
            self.assertEqual(
                out_file.read_text(encoding="utf-8"),
                "# 标题\n\n第二块内容。\n\n第十块内容。\n",
            )

            res_clean = run_helper("cleanup", str(work_dir))
            self.assertEqual(res_clean.returncode, 0)
            self.assertFalse(work_dir.exists())

    def test_cleanup_refuses_unmarked_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            unrelated = Path(tmp) / "important-dir"
            unrelated.mkdir()
            (unrelated / "keep.txt").write_text("do not delete", encoding="utf-8")

            res = run_helper("cleanup", str(unrelated))
            self.assertNotEqual(res.returncode, 0)
            self.assertTrue(unrelated.exists())

    def test_verify_pass_and_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "src.md"
            dst_ok = base / "dst_ok.md"
            dst_bad = base / "dst_bad.md"
            glossary = base / "glossary.md"

            src.write_text(
                "# Overview\n\n"
                "Welcome {user}, read [docs](https://example.com/guide) about Agentic Workflow.\n\n"
                "```python\nprint('hi')\n```\n",
                encoding="utf-8",
            )
            glossary.write_text(
                "- Agentic Workflow → 智能体工作流 | 禁用: 代理工作流\n",
                encoding="utf-8",
            )
            dst_ok.write_text(
                "# 概述\n\n"
                "欢迎 {user}，阅读[文档](https://example.com/guide)了解智能体工作流。\n\n"
                "```python\nprint('hi')\n```\n",
                encoding="utf-8",
            )
            res_ok = run_helper(
                "verify",
                str(src),
                str(dst_ok),
                "--glossary",
                str(glossary),
                "--strict-paragraphs",
            )
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout)
            self.assertTrue(json.loads(res_ok.stdout)["ok"])

            # Bad translation: missing heading, dropped placeholder, altered URL, forbidden term.
            dst_bad.write_text(
                "欢迎，阅读[文档](https://example.com/other)了解代理工作流。\n",
                encoding="utf-8",
            )
            res_bad = run_helper(
                "verify",
                str(src),
                str(dst_bad),
                "--glossary",
                str(glossary),
                "--strict-paragraphs",
            )
            self.assertNotEqual(res_bad.returncode, 0)
            payload = json.loads(res_bad.stdout)
            self.assertFalse(payload["ok"])
            joined = "\n".join(payload["errors"])
            self.assertIn("Heading mismatch", joined)
            self.assertIn("Fenced code block count mismatch", joined)
            self.assertIn("Placeholder missing", joined)
            self.assertIn("URL missing", joined)
            self.assertIn("Forbidden glossary variant", joined)


if __name__ == "__main__":
    unittest.main()
