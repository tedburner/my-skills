from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/shipyard/scripts/validate_shipyard.py"

DESIGN = """| 当前阶段 | 实施 |
| 项目状态 | 进行中 |
| 设计进度 | 有效设计点已解决 1 / 1 |

<a id="design-1"></a>

### [x] 1. 输入校验
"""
TASKS = """| 项目阶段与状态 | 见 [设计](design.md) |
| 清单状态 | 已确认 |
| 确认依据与日期 | 2026-12-12 用户确认 |
| 验收进度 | 有效任务完成 1 / 2（其中本地交付 1 / 1） |

<a id="task-t-1"></a>

### [x] T-1 本地实现

- 回链：[设计](design.md#design-1)

**验证记录**

2026-12-12 单测通过。

<a id="task-t-2"></a>

### [ ] T-2 [废弃] 已拆分

<a id="task-t-2a"></a>

### [ ] T-2a 联调

- 回链：[设计](design.md#design-1)
- 验收阶段：最终验收（外部依赖）
"""


class Shipyard(unittest.TestCase):
    def check(self, status=0, **docs):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in docs.items():
                (Path(tmp) / (name + ".md")).write_text(text, encoding="utf-8")
            proc = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPT, tmp],
                                  capture_output=True, encoding="utf-8")
            self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stdout

    def test_light_and_full(self):
        self.check(design=DESIGN.replace("实施", "设计"))
        self.assertIn("1/2, 1/1", self.check(design=DESIGN, tasks=TASKS))
        hld = DESIGN.replace("design", "hld")
        self.check(hld=hld.replace("实施", "概要设计"))
        lld = ('| 项目阶段与状态 | [HLD](hld.md) |\n' + DESIGN[DESIGN.index("| 设计进度"):].replace("design", "lld")
               + "\n[回链](hld.md#hld-1)")
        tasks = TASKS.replace("design.md#", "lld.md#").replace("#design-1", "#lld-1").replace("design.md", "hld.md")
        self.assertNotIn("WARN", self.check(hld=hld, lld=lld, tasks=tasks))

    def test_blockers(self):
        for invalid in [TASKS.replace("1 / 2", "0 / 2"), TASKS.replace("design-1", "design-3"),
                        TASKS.replace("2026-12-12 单测通过。", "待执行。"),
                        TASKS.replace("**验证记录**\n\n2026-12-12 单测通过。", "**验证记录**：待执行"),
                        TASKS.replace("task-t-2a", "task-t-1"), TASKS.replace("T-2a", "T-1")]:
            self.check(1, design=DESIGN, tasks=invalid)
        # Business table in body mentioning 当前阶段 should not trigger duplicate status error
        design_with_body_table = DESIGN + "\n## A. 状态流转\n\n| 当前阶段 | 说明 |\n| --- | --- |\n| 初始 | 正常 |\n"
        self.check(0, design=design_with_body_table, tasks=TASKS)
        self.check(1, design=DESIGN)
        self.check(1, design=DESIGN, hld=DESIGN)
        self.check(1, design=DESIGN.replace("进行中", "随意"), tasks=TASKS)

    def test_archive_and_exception(self):
        archive = DESIGN.replace("实施", "已归档").replace("进行中", "已归档")
        self.check(1, design=archive)
        self.check(design=archive + "\n| 废弃原因 | 需求取消 |")
        self.check(1, design=archive + "\n| 取代去向 | [新](../missing/design.md) |")
        skip = ("| 项目阶段与状态 | [设计](design.md) |\n| 清单状态 | 已授权跳过 |\n"
                "| 确认依据与日期 | 用户 2026-12-12 确认 |\n## 实施日志\n## 最终验收")
        self.check(design=DESIGN, tasks=skip)
        self.check(1, design=DESIGN, tasks=skip.replace("实施日志", "其他"))

    def test_status_and_sync(self):
        import json

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "demo-proj"
            proj.mkdir()
            # Missing anchor + stale progress counts
            (proj / "design.md").write_text(
                "| 当前阶段 | 实施 |\n| 项目状态 | 进行中 |\n| 设计进度 | 有效设计点已解决 0 / 0 |\n\n"
                "### [x] 1. 输入校验\n\n### [ ] 2. 限流策略\n",
                encoding="utf-8",
            )
            (proj / "tasks.md").write_text(
                "| 项目阶段与状态 | 见 [设计](design.md) |\n| 清单状态 | 已确认 |\n"
                "| 确认依据与日期 | 2026-12-12 用户确认 |\n| 验收进度 | 有效任务完成 0 / 0（其中本地交付 0 / 0） |\n\n"
                "### [x] T-1 本地实现\n\n- 回链：[设计](design.md#design-1)\n\n**验证记录**\n\n2026-12-12 单测通过。\n\n"
                "### [ ] T-2 联调\n\n- 回链：[设计](design.md#design-2)\n- 验收阶段：最终验收（外部依赖）\n",
                encoding="utf-8",
            )

            # --sync adds missing anchors and recalculates progress counts
            sync_proc = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPT, proj, "--sync"],
                                       capture_output=True, encoding="utf-8")
            self.assertEqual(sync_proc.returncode, 0, sync_proc.stdout + sync_proc.stderr)
            sync_data = json.loads(sync_proc.stdout)
            self.assertTrue(sync_data["ok"])
            self.assertEqual(sync_data["anchors_added"], 4)
            self.assertEqual(sorted(sync_data["updated_files"]), ["design.md", "tasks.md"])

            # --status on single project
            st_proc = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPT, proj, "--status"],
                                     capture_output=True, encoding="utf-8")
            self.assertEqual(st_proc.returncode, 0, st_proc.stdout + st_proc.stderr)
            st = json.loads(st_proc.stdout)
            self.assertEqual(st["mode"], "lightweight")
            self.assertEqual(st["progress"]["design"], {"done": 1, "total": 2})
            self.assertEqual(st["progress"]["tasks"], {"done": 1, "total": 2, "local_done": 1, "local_total": 1})
            self.assertEqual([d["id"] for d in st["pending_design"]], ["2"])
            self.assertEqual([t["id"] for t in st["pending_tasks_external"]], ["T-2"])

            # --status on parent directory lists projects
            parent_proc = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPT, root, "--status"],
                                         capture_output=True, encoding="utf-8")
            self.assertEqual(parent_proc.returncode, 0, parent_proc.stdout + parent_proc.stderr)
            listed = json.loads(parent_proc.stdout)["projects"]
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["directory"], "demo-proj")

            # Archived project is skipped by --sync
            arch = root / "archived-proj"
            arch.mkdir()
            (arch / "design.md").write_text(
                "| 当前阶段 | 已归档 |\n| 项目状态 | 已归档 |\n| 废弃原因 | 已取消 |\n\n### [ ] 1. 旧项\n",
                encoding="utf-8",
            )
            arch_proc = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPT, arch, "--sync"],
                                       capture_output=True, encoding="utf-8")
            self.assertEqual(arch_proc.returncode, 0, arch_proc.stdout + arch_proc.stderr)
            self.assertEqual(json.loads(arch_proc.stdout)["skipped"], "archived")
