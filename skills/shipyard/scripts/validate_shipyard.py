#!/usr/bin/env python3
"""Check one Shipyard directory without editing documents."""
import argparse
from pathlib import Path
import re
from urllib.parse import unquote

PHASES = {"设计", "概要设计", "详细设计", "任务拆解", "实施", "最终验收", "已完成", "已归档"}
STATES = {"进行中", "暂停", "阻塞", "待环境联调", "已完成", "已完成（带遗留）", "已归档"}
ITEM = re.compile(r"^### +\[([ xX])\] +(T-\d+[a-z]?|\d+\.)(?:[ \t]+(.*))?$", re.M)
ANCHOR = re.compile(r"""<a\s+id=["']([^"']+)["']\s*></a>""")
LINK = re.compile(r"\[[^\]\n]*\]\(([^)\n]+)\)")
ROW = re.compile(r"^\|\s*([^|\n]+?)\s*\|\s*([^|\n]*?)\s*\|[ \t]*$", re.M)
EXTERNAL = "最终验收（外部依赖）"


def clean(text):
    text = re.sub(r"^ *(```|~~~).*?^ *\1[ \t]*$", "", text, flags=re.S | re.M)
    return re.sub(r"`([^`\n]*)`", lambda m: m[1].replace("](", "] ("), text)


def validate(root):
    errors, warnings = [], []
    docs = {p.stem: clean(p.read_text(encoding="utf-8")) for p in root.glob("*.md")}
    primary = {"design", "hld"}.intersection(docs)
    if len(primary) != 1:
        return ["需要唯一状态文件 design.md 或 hld.md"], []
    main = primary.pop()
    main_header = re.split(r"^#{2,3}\s+|^<a\s+id=", docs[main], maxsplit=1, flags=re.M)[0]
    table = dict(ROW.findall(docs[main]))
    table.update(dict(ROW.findall(main_header)))
    phase, state = table.get("当前阶段"), table.get("项目状态")
    if phase not in PHASES or state not in STATES:
        errors.append("阶段或项目状态不符合枚举，旧归档先核对取代去向")
    if (phase == "已归档") != (state == "已归档"):
        errors.append("阶段与归档状态不一致")
    archived = phase == "已归档"
    if archived:
        targets = LINK.findall(table.get("取代去向", ""))
        if not targets and table.get("废弃原因", "") in ("", "无"):
            errors.append("归档缺少取代去向或废弃原因")
        for target in targets:
            replacement = (root / unquote(target.split("#")[0])).resolve()
            if replacement.name not in ("design.md", "hld.md") or replacement.parent == root.resolve():
                errors.append("取代去向应指向新方案目录")
    implementing = phase in {"实施", "最终验收", "已完成"}
    if main == "hld" and (implementing or phase == "任务拆解") and "lld" not in docs:
        if table.get("阶段例外", "") in ("", "无"):
            errors.append("完整模式缺少详细设计或阶段例外")
    if implementing and "tasks" not in docs:
        errors.append("当前阶段缺少 tasks.md")
    if (main == "design" and phase == "概要设计") or (main == "hld" and phase == "设计"):
        errors.append("阶段与模式不匹配")
    active, covered = set(), set()
    for name, text in docs.items():
        header_text = re.split(r"^#{2,3}\s+|^<a\s+id=", text, maxsplit=1, flags=re.M)[0]
        header_entries = ROW.findall(header_text)
        rows = dict(ROW.findall(text))
        rows.update(dict(header_entries))
        for field in ("当前阶段", "项目状态", "项目阶段与状态", "设计进度", "验收进度"):
            if sum(key == field for key, _ in header_entries) > 1:
                errors.append(f"{name}: 重复状态字段 {field}")
        ids = ANCHOR.findall(text)
        if len(set(ids)) != len(ids):
            errors.append(f"{name}: 重复锚点")
        for target in LINK.findall(text):
            if re.match(r"^[a-zA-Z][\w+.-]*:|^/", target):
                continue
            path, _, fragment = unquote(target).partition("#")
            dest = root / (path or name + ".md")
            if not dest.exists():
                errors.append(f"{name}: 失效链接 {target}")
            elif fragment and dest.suffix == ".md":
                content = clean(dest.read_text(encoding="utf-8"))
                headings = {re.sub(r"\s+", "-", t.strip().lower())
                            for t in re.findall(r"^#+ +(.+)$", content, re.M)}
                if fragment not in ANCHOR.findall(content) and fragment not in headings:
                    errors.append(f"{name}: 失效锚点 {target}")
        if name not in {"tasks", "design", "hld", "lld", "runbook"}:
            continue
        if name != main:
            if {"当前阶段", "项目状态"}.intersection(dict(header_entries)):
                errors.append(f"{name}: 重复定义项目状态")
            if main + ".md" not in LINK.findall(rows.get("项目阶段与状态", "")):
                errors.append(f"{name}: 状态表未引用 {main}.md")
        if name == "runbook":
            continue
        tasks = name == "tasks"
        if tasks and rows.get("清单状态") == "已授权跳过":
            if rows.get("确认依据与日期", "") in ("", "无") or "实施日志" not in text or "最终验收" not in text:
                errors.append("跳过任务拆解缺少授权依据、实施日志或最终验收")
            continue
        if tasks and implementing:
            if rows.get("清单状态") != "已确认" or rows.get("确认依据与日期", "") in ("", "无"):
                errors.append("缺少清单确认依据与日期")
        seen = set()
        total = done = local = local_done = 0
        if len(re.findall(r"^### +\[[ xX]\]", text, re.M)) != len(ITEM.findall(text)):
            errors.append(f"{name}: 条目编号格式错误")
        for match in ITEM.finditer(text):
            tick, number, title = match.groups()
            number = number.rstrip(".").lower()
            anchor = f"task-{number}" if tasks else f"{name}-{number}"
            key = f"{name}.md#{anchor}"
            if number in seen or tasks != number.startswith("t-") or not re.fullmatch(r"(?:t-)?[1-9]\d*[a-z]?", number):
                errors.append(f"{key}: 重复或错误编号")
            seen.add(number)
            if not re.search(r"""<a\s+id=["']""" + re.escape(anchor) + r"""["']\s*></a>\s*$""", text[:match.start()]):
                errors.append(f"{key}: 标题前缺少对应锚点")
            if (title or "").startswith("[废弃]"):
                continue
            body = re.split(r"^#{1,3} |^<a\s+id=", text[match.end():], maxsplit=1, flags=re.M)[0]
            complete = tick.lower() == "x"
            total += 1
            done += complete
            if name != main:
                source = "lld" if tasks and "lld" in docs else main
                allowed = {source} | ({"design"} if tasks and main == "design" else set())
                links = {link for link in LINK.findall(body)
                         if any(link.startswith(f"{base}.md#{base}-") for base in allowed)}
                if not links:
                    errors.append(f"{key}: 缺少设计回链")
                covered.update(links)
            if not tasks:
                active.add(key)
                continue
            if not re.search(r"验收阶段[：:]\s*" + EXTERNAL, body):
                local += 1
                local_done += complete
            record = re.sub(r"^[\s:：]+", "", body.partition("**验证记录**")[2])
            if complete and (not record or record.startswith(("待执行", "待验证", "未验证", "<"))):
                errors.append(f"{key}: 已勾选但缺少验证记录")
        if archived:
            continue
        expected = [(done, total)]
        if tasks:
            expected.append((local_done, local))
        field = "验收进度" if tasks else "设计进度"
        actual = [(int(a), int(b)) for a, b in re.findall(r"(\d+)\s*/\s*(\d+)", rows.get(field, ""))]
        print(f"{name} {field}: " + ", ".join(f"{a}/{b}" for a, b in expected))
        if actual != expected:
            errors.append(f"{name}: {field}与有效条目不符")
        if tasks and phase in {"最终验收", "已完成"} and local_done != local:
            errors.append("本地交付尚未完成")
        if tasks and state == "已完成" and total != done:
            errors.append("仍有未验收任务")
        if tasks and implementing and not total:
            errors.append("实施阶段缺少有效任务或跳过依据")
    if not archived and "tasks" in docs and dict(ROW.findall(docs["tasks"])).get("清单状态") != "已授权跳过":
        for missing in sorted(active - covered):
            warnings.append(f"{missing}: 未找到有效承接项")
        for stale in sorted(covered - active):
            errors.append(f"{stale}: 回链未指向有效设计点")
    return errors, warnings


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        errors, warnings = validate(args.directory)
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))
    for message in warnings:
        print("[WARN]", message)
    for message in errors:
        print("[ERROR]", message)
    raise SystemExit(int(bool(errors)))
