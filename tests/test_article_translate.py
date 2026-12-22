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

    def test_split_preserves_frontmatter_headings_tables_and_code_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "article.md"
            work_dir = base / "work"
            out_file = base / "merged.md"

            src.write_text(
                "---\n"
                "# yaml comment should not count as markdown heading\n"
                "title: Original Title\n"
                "url: https://example.com/post\n"
                "---\n\n"
                "# Intro\n\n"
                + ("alpha " * 35)
                + "\n\n"
                "## Data Table\n\n"
                "| Col A | Col B |\n"
                "| --- | --- |\n"
                "| 1 | 2 |\n\n"
                "## Code Sample\n\n"
                "```python\n"
                "def greet():\n"
                "    return 'hello'\n"
                "```\n\n"
                "![architecture diagram](images/arch.png)\n",
                encoding="utf-8",
            )

            res_stats = run_helper("stats", str(src))
            self.assertEqual(res_stats.returncode, 0, res_stats.stderr)
            stats_data = json.loads(res_stats.stdout)
            self.assertTrue(stats_data["has_frontmatter"])
            self.assertEqual(stats_data["heading_count"], 3)
            self.assertEqual(stats_data["image_count"], 1)

            res_split = run_helper("split", str(src), str(work_dir), "--max-words", "30")
            self.assertEqual(res_split.returncode, 0, res_split.stderr)
            split_data = json.loads(res_split.stdout)
            self.assertTrue(split_data["has_frontmatter"])
            self.assertGreaterEqual(split_data["chunk_count"], 2)
            self.assertTrue((work_dir / "frontmatter.md").is_file())
            self.assertTrue((work_dir / "chunks.md").is_file())
            self.assertTrue((work_dir / ".translate-work-marker").is_file())

            # Verify no chunk ends with an orphaned heading and code fence stays intact.
            all_chunk_texts = []
            for meta in split_data["chunks"]:
                chunk_text = (work_dir / meta["file"]).read_text(encoding="utf-8")
                all_chunk_texts.append(chunk_text)
                last_non_empty = [ln.strip() for ln in chunk_text.splitlines() if ln.strip()][-1]
                self.assertFalse(last_non_empty.startswith("#"), f"Orphaned heading in {meta['file']}")
                self.assertEqual(chunk_text.count("```") % 2, 0, f"Unbalanced fence in {meta['file']}")

            # Simulate translated frontmatter and chunks, then merge and verify.
            (work_dir / "frontmatter.t2.md").write_text(
                "---\nsourceTitle: Original Title\nsourceUrl: https://example.com/post\ntitle: 译文标题\n---\n",
                encoding="utf-8",
            )
            for idx, chunk_text in enumerate(all_chunk_texts, start=1):
                (work_dir / f"chunk-{idx:02d}.t2.md").write_text(chunk_text, encoding="utf-8")

            res_merge = run_helper("merge", str(work_dir), str(out_file))
            self.assertEqual(res_merge.returncode, 0, res_merge.stderr)
            merge_data = json.loads(res_merge.stdout)
            self.assertEqual(merge_data["frontmatter_source"], "frontmatter.t2.md")
            self.assertTrue(out_file.read_text(encoding="utf-8").startswith("---\nsourceTitle: Original Title"))

            res_verify = run_helper("verify", str(src), str(out_file), "--strict-paragraphs")
            self.assertEqual(res_verify.returncode, 0, res_verify.stdout)
            verify_data = json.loads(res_verify.stdout)
            self.assertTrue(verify_data["ok"])
            self.assertEqual(verify_data["images"], ["![architecture diagram](images/arch.png)"])

    def test_verify_url_counts_images_frontmatter_and_substring_glossary(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "src.md"
            dst_ok = base / "dst_ok.md"
            dst_bad = base / "dst_bad.md"
            glossary = base / "glossary.md"

            src.write_text(
                "---\ntitle: Demo\n---\n\n"
                "# Title\n\n"
                "Read [a](https://example.com/x) and https://example.com/x about Agent.\n\n"
                "![pic](img/a.png)\n",
                encoding="utf-8",
            )
            # Forbidden term "智能" is a substring of target term "智能体".
            glossary.write_text("- Agent → 智能体 | 禁用: 智能\n", encoding="utf-8")

            dst_ok.write_text(
                "---\nsourceTitle: Demo\ntitle: 示例\n---\n\n"
                "# 标题\n\n"
                "阅读 [a](https://example.com/x) 和 https://example.com/x 了解智能体。\n\n"
                "![图](img/a.png)\n",
                encoding="utf-8",
            )
            res_ok = run_helper("verify", str(src), str(dst_ok), "--glossary", str(glossary))
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout)

            # Missing frontmatter, dropped second URL occurrence, dropped image, standalone forbidden term.
            dst_bad.write_text(
                "# 标题\n\n"
                "阅读 [a](https://example.com/x) 了解智能体与普通智能。\n",
                encoding="utf-8",
            )
            res_bad = run_helper("verify", str(src), str(dst_bad), "--glossary", str(glossary))
            self.assertNotEqual(res_bad.returncode, 0)
            joined = "\n".join(json.loads(res_bad.stdout)["errors"])
            self.assertIn("YAML frontmatter missing", joined)
            self.assertIn("Image count mismatch", joined)
            self.assertIn("URL missing or reduced", joined)
            self.assertIn("Forbidden glossary variant", joined)

    def test_next_chunk_minimal_context_glossary_and_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "work"
            work_dir.mkdir()
            (work_dir / "frontmatter.md").write_text("---\ntitle: Demo\n---\n", encoding="utf-8")
            (work_dir / "glossary.md").write_text(
                "- Agentic Workflow → 智能体工作流\n- Quantum Computing → 量子计算\n",
                encoding="utf-8",
            )
            (work_dir / "chunk-01.src.md").write_text(
                "Sentence one. Sentence two. Sentence three. Sentence four.", encoding="utf-8"
            )
            (work_dir / "chunk-01.t2.md").write_text(
                "第一句。第二句。第三句。第四句。", encoding="utf-8"
            )
            (work_dir / "chunk-02.src.md").write_text(
                "This section explains Agentic Workflow in practice.", encoding="utf-8"
            )

            res = run_helper("next", str(work_dir), "--context-sentences", "2")
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertFalse(data["completed"])
            self.assertTrue(data["pending_frontmatter"])
            self.assertEqual((data["done"], data["total"], data["index"]), (1, 2, 2))
            self.assertEqual(data["src_file"], "chunk-02.src.md")
            self.assertEqual(data["t2_file"], "chunk-02.t2.md")
            self.assertNotIn("Sentence one.", data["prev_context"]["source_tail"])
            self.assertIn("Sentence four.", data["prev_context"]["source_tail"])
            self.assertIn("第四句。", data["prev_context"]["translated_tail"])
            # Only matched glossary term is returned, not unrelated Quantum Computing
            self.assertEqual([g["source"] for g in data["matched_glossary"]], ["Agentic Workflow"])

            # Complete chunk-02 and frontmatter -> completed == True
            (work_dir / "chunk-02.t2.md").write_text("本节介绍智能体工作流的实践。", encoding="utf-8")
            (work_dir / "frontmatter.t2.md").write_text("---\nsourceTitle: Demo\n---\n", encoding="utf-8")
            done_res = run_helper("next", str(work_dir))
            self.assertEqual(done_res.returncode, 0, done_res.stderr)
            done_data = json.loads(done_res.stdout)
            self.assertTrue(done_data["completed"])
            self.assertFalse(done_data["pending_frontmatter"])
            self.assertEqual(done_data["remaining"], 0)


if __name__ == "__main__":
    unittest.main()
