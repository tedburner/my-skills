#!/usr/bin/env python3
"""Check, summarize (--status), or sync anchors/progress (--sync) for a Shipyard directory."""
import argparse
import json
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


def validate(root, quiet=False):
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
        if not quiet:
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


def summarize_project(root):
    docs = {p.stem: clean(p.read_text(encoding="utf-8")) for p in root.glob("*.md")}
    primary = {"design", "hld"}.intersection(docs)
    if len(primary) != 1:
        return {"directory": str(root), "error": "需要唯一状态文件 design.md 或 hld.md"}
    main = primary.pop()
    main_header = re.split(r"^#{2,3}\s+|^<a\s+id=", docs[main], maxsplit=1, flags=re.M)[0]
    table = dict(ROW.findall(docs[main]))
    table.update(dict(ROW.findall(main_header)))
    phase, state = table.get("当前阶段"), table.get("项目状态")
    archived = phase == "已归档" or state == "已归档"

    progress = {}
    pending_design = []
    pending_local = []
    pending_external = []
    for name in ("design", "hld", "lld", "tasks"):
        if name not in docs:
            continue
        text = docs[name]
        is_tasks = name == "tasks"
        if is_tasks and dict(ROW.findall(text)).get("清单状态") == "已授权跳过":
            progress[name] = {"skipped": True}
            continue
        total = done = local = local_done = 0
        for match in ITEM.finditer(text):
            tick, raw_num, title = match.groups()
            title = (title or "").strip()
            if title.startswith("[废弃]"):
                continue
            num = raw_num.rstrip(".")
            complete = tick.lower() == "x"
            body = re.split(r"^#{1,3} |^<a\s+id=", text[match.end():], maxsplit=1, flags=re.M)[0]
            total += 1
            done += complete
            if is_tasks:
                is_ext = bool(re.search(r"验收阶段[：:]\s*" + EXTERNAL, body))
                if not is_ext:
                    local += 1
                    local_done += complete
                if not complete:
                    entry = {"id": num.upper(), "title": title}
                    (pending_external if is_ext else pending_local).append(entry)
            elif not complete:
                pending_design.append({"doc": f"{name}.md", "id": num, "title": title})
        stat = {"done": done, "total": total}
        if is_tasks:
            stat.update(local_done=local_done, local_total=local)
        progress[name] = stat

    errors, warnings = validate(root, quiet=True)
    result = {
        "directory": root.name,
        "mode": "lightweight" if main == "design" else "full",
        "primary": f"{main}.md",
        "phase": phase,
        "state": state,
        "archived": archived,
        "files": sorted(p.name for p in root.glob("*.md")),
        "progress": progress,
        "pending_design": pending_design,
        "pending_tasks_local": pending_local,
        "pending_tasks_external": pending_external,
        "errors": errors,
        "warnings": warnings,
    }
    if archived:
        result["replaced_by"] = table.get("取代去向", "")
        result["archive_reason"] = table.get("废弃原因", "")
    return result


def _insert_missing_anchors(raw_text, doc_name):
    is_tasks = doc_name == "tasks"
    lines = raw_text.splitlines(keepends=True)
    out = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    added = 0
    for line in lines:
        stripped = line.strip()
        fence = re.match(r"^[ \t]*(`{3,}|~{3,})(.*)$", line)
        if not in_fence and fence:
            in_fence = True
            fence_char = fence.group(1)[0]
            fence_len = len(fence.group(1))
            out.append(line)
            continue
        if in_fence:
            if fence and fence.group(1)[0] == fence_char and len(fence.group(1)) >= fence_len and not fence.group(2).strip():
                in_fence = False
            out.append(line)
            continue
        match = ITEM.match(stripped)
        if match:
            number = match.group(2).rstrip(".").lower()
            anchor = f"task-{number}" if is_tasks else f"{doc_name}-{number}"
            prev = next((ln.strip() for ln in reversed(out) if ln.strip()), "")
            expected_re = re.compile(r"""^<a\s+id=["']""" + re.escape(anchor) + r"""["']\s*></a>$""")
            if not expected_re.match(prev):
                if out and out[-1].strip():
                    out.append("\n")
                out.append(f'<a id="{anchor}"></a>\n\n')
                added += 1
        out.append(line)
    return "".join(out), added


def sync_project(root):
    docs = {p.stem: clean(p.read_text(encoding="utf-8")) for p in root.glob("*.md")}
    primary = {"design", "hld"}.intersection(docs)
    if len(primary) != 1:
        return {"ok": False, "error": "需要唯一状态文件 design.md 或 hld.md"}, 1
    main = primary.pop()
    main_header = re.split(r"^#{2,3}\s+|^<a\s+id=", docs[main], maxsplit=1, flags=re.M)[0]
    table = dict(ROW.findall(main_header))
    if table.get("当前阶段") == "已归档" or table.get("项目状态") == "已归档":
        return {"ok": True, "skipped": "archived", "updated_files": []}, 0

    updated_files = []
    anchors_added = 0
    progress_updated = []
    for name in ("design", "hld", "lld", "tasks"):
        path = root / f"{name}.md"
        if not path.is_file():
            continue
        original = path.read_text(encoding="utf-8")
        updated, added = _insert_missing_anchors(original, name)
        anchors_added += added

        cleaned = clean(updated)
        is_tasks = name == "tasks"
        if not (is_tasks and dict(ROW.findall(cleaned)).get("清单状态") == "已授权跳过"):
            total = done = local = local_done = 0
            for match in ITEM.finditer(cleaned):
                tick, _, title = match.groups()
                if (title or "").startswith("[废弃]"):
                    continue
                complete = tick.lower() == "x"
                total += 1
                done += complete
                if is_tasks:
                    body = re.split(r"^#{1,3} |^<a\s+id=", cleaned[match.end():], maxsplit=1, flags=re.M)[0]
                    if not re.search(r"验收阶段[：:]\s*" + EXTERNAL, body):
                        local += 1
                        local_done += complete
            field = "验收进度" if is_tasks else "设计进度"
            new_val = (f"有效任务完成 {done} / {total}（其中本地交付 {local_done} / {local}）"
                       if is_tasks else f"有效设计点已解决 {done} / {total}")
            split_match = re.search(r"^#{2,3}\s+|^<a\s+id=", updated, flags=re.M)
            cut = split_match.start() if split_match else len(updated)
            header_part, body_part = updated[:cut], updated[cut:]
            row_re = re.compile(r"^(\|\s*" + re.escape(field) + r"\s*\|\s*)([^|\n]*?)(\s*\|[ \t]*)$", re.M)
            new_header, count = row_re.subn(lambda m: f"{m.group(1)}{new_val}{m.group(3)}", header_part, count=1)
            if count and new_header != header_part:
                updated = new_header + body_part
                progress_updated.append(f"{name}.md: {new_val}")

        if updated != original:
            path.write_text(updated, encoding="utf-8")
            updated_files.append(f"{name}.md")

    errors, warnings = validate(root, quiet=True)
    return {
        "ok": not errors,
        "updated_files": updated_files,
        "anchors_added": anchors_added,
        "progress_updated": progress_updated,
        "errors": errors,
        "warnings": warnings,
    }, int(bool(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true",
                      help="Print a compact JSON recovery digest (supports one project or a parent directory)")
    mode.add_argument("--sync", action="store_true",
                      help="Deterministically sync progress counts and insert missing item anchors")
    args = parser.parse_args()
    try:
        if args.status:
            if not args.directory.is_dir():
                parser.error(f"Directory not found: {args.directory}")
            has_primary = any((args.directory / f).is_file() for f in ("design.md", "hld.md"))
            if has_primary:
                print(json.dumps(summarize_project(args.directory), ensure_ascii=False, indent=2))
            else:
                projects = [
                    summarize_project(sub)
                    for sub in sorted(args.directory.iterdir())
                    if sub.is_dir() and any((sub / f).is_file() for f in ("design.md", "hld.md"))
                ]
                print(json.dumps({"projects": projects}, ensure_ascii=False, indent=2))
            raise SystemExit(0)
        if args.sync:
            report, code = sync_project(args.directory)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            raise SystemExit(code)
        errors, warnings = validate(args.directory)
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))
    for message in warnings:
        print("[WARN]", message)
    for message in errors:
        print("[ERROR]", message)
    raise SystemExit(int(bool(errors)))
