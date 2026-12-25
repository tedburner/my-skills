#!/usr/bin/env python3
"""Validate the repository's simple skill metadata, links, inventory and source."""
import json
from pathlib import Path
import re
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\[[^\]\n]*\]\(([^)\n]+)\)")
RESOURCE = re.compile(r"(?:scripts|references)/[\w.-]+\.(?:py|md)\b")
SHELL_ONLY = re.compile(r"2>/dev/null\s*\|\|\s*true|<<['\"]?EOF\b|(?<!\")@\{u\}")


def table(path):
    text = path.read_text(encoding="utf-8")
    start = text.find("| 技能名称")
    if start < 0:
        return []
    return text[start:].split("\n\n", 1)[0].splitlines()


def check_skill(folder):
    entry = folder / "SKILL.md"
    raw = entry.read_text(encoding="utf-8")
    front = re.match(r"^---\n(.*?)\n---\n", raw, re.S)
    if not front:
        yield "missing frontmatter"
        return
    # The repository uses unquoted names and plain or folded descriptions.
    meta = front.group(1)
    names = re.findall(r"^name: +([a-z0-9-]+) *$", meta, re.M)
    desc = re.findall(r"^description: +(.+(?:\n[ \t]+.*)*)", meta, re.M)
    if names != [folder.name] or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", folder.name) or len(folder.name) > 64:
        yield "invalid name"
    if re.search(r"^\s*version\s*:", meta, re.M):
        yield "frontmatter must not declare version (use root VERSION)"
    description = re.sub(r"^[>|][-+]?\n", "", desc[0]).strip() if len(desc) == 1 else ""
    if not description or len(description) > 1024 or re.search(r"[<>]", description):
        yield "invalid description"
    if len(raw.splitlines()) > 300:
        print(f"[WARN] {entry}: over 300 lines")
    if len(raw.encode("utf-8")) > 10240:
        print(f"[WARN] {entry}: over 10 KB ({len(raw.encode('utf-8'))} bytes)")
    fences = re.findall(r"^(`{3,}[^\n]*)$", raw, re.M)
    for open_fence in fences[0::2]:
        if re.fullmatch(r"`{3,}\s*", open_fence):
            yield "SKILL.md: untagged code fence (add language tag or use plain prose)"
            break
    metadata = folder / "agents/openai.yaml"
    ui = metadata.read_text(encoding="utf-8") if metadata.is_file() else ""
    values = {k: json.loads(v) for k, v in re.findall(r"^  (\w+): (\".*\")$", ui, re.M)}
    if (not ui.startswith("interface:\n") or not values.get("display_name")
            or not 25 <= len(values.get("short_description", "")) <= 64
            or not re.search(r"\$" + re.escape(folder.name) + r"(?![\w-])", values.get("default_prompt", ""))):
        yield "invalid interface metadata"
    if re.search(r"^disable-model-invocation:\s*true\s*$", meta, re.M):
        if not re.search(r"^\s*allow_implicit_invocation:\s*false\s*$", ui, re.M):
            yield "disable-model-invocation requires allow_implicit_invocation: false in agents/openai.yaml"
    hardcoded_script = re.compile(rf"\bskills/{re.escape(folder.name)}/scripts/")
    for doc in [entry, *(folder / "references").glob("*.md")]:
        text = doc.read_text(encoding="utf-8")
        if SHELL_ONLY.search(text):
            yield f"{doc.name}: nonportable shell example"
        if hardcoded_script.search(text):
            yield f"{doc.name}: hardcoded repo script path (use <skill-dir>/scripts/...)"
        for resource in set(RESOURCE.findall(text)):
            if not (folder / resource).is_file():
                yield f"{doc.name}: missing {resource}"
        prose = re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)
        for target in LINK.findall(prose):
            path = unquote(target.partition("#")[0])
            if not path or re.match(r"^\w+:", path):
                continue
            # Shipyard templates link to the user's future project documents.
            if folder.name == "shipyard" and doc.name.endswith("-template.md") and path in {
                "design.md", "tasks.md", "hld.md", "lld.md"
            }:
                continue
            dest = (doc.parent / path).resolve()
            if folder.resolve() not in dest.parents or not dest.is_file():
                yield f"{doc.name}: broken or external resource {target}"


def validate(root):
    errors = []
    folders = sorted(d for d in (root / "skills").iterdir() if d.is_dir() and not d.name.startswith("."))
    try:
        inventory = table(root / "README.md")
        guide = table(root / "AGENTS.md")
    except OSError as exc:
        return [str(exc)]
    commands = re.findall(r"`/([\w-]+)`", "\n".join(inventory))
    skill_names = [d.name for d in folders]
    if not inventory or inventory != guide or sorted(commands) != skill_names:
        errors.append("Inventory mismatch")
    resolver = root / "skills/RESOLVER.md"
    if resolver.is_file():
        resolver_text = resolver.read_text(encoding="utf-8")
        route_rows = re.findall(r"^\|\s*`([a-z0-9-]+)`\s*\|\s*`/([a-z0-9-]+)`\s*\|", resolver_text, re.M)
        if not route_rows or any(a != b for a, b in route_rows) or sorted(a for a, _ in route_rows) != skill_names:
            errors.append("Resolver mismatch: skills/RESOLVER.md must match skills/*")
    elif (root / "VERSION").is_file():
        errors.append("Missing skills/RESOLVER.md")
    for folder in folders:
        try:
            errors.extend(f"{folder.name}: {issue}" for issue in check_skill(folder))
        except (OSError, ValueError) as exc:
            errors.append(f"{folder.name}: {exc}")
    for path in [*root.glob("skills/*/scripts/*.py"), *root.glob("scripts/*.py"), *root.glob("tests/*.py")]:
        try:
            compile(path.read_bytes(), str(path), "exec")
        except (SyntaxError, OSError) as exc:
            errors.append(str(exc))
    return errors


if __name__ == "__main__":
    issues = validate(ROOT)
    for issue in issues:
        print("[ERROR]", issue)
    if not issues:
        print("[PASS] Skill metadata, resources, inventories and Python syntax")
    raise SystemExit(int(bool(issues)))
