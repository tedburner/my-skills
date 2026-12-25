#!/usr/bin/env python3
"""Generate and verify multi-client plugin manifests from VERSION and skills/*/SKILL.md."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
HOMEPAGE = "https://github.com/tedburner/my-skills"
REPO_NAME = "my-skills"
DISPLAY_NAME = "My Skills"
OWNER_NAME = "tedburner"


def read_version(root: Path) -> str:
    version_file = root / "VERSION"
    if not version_file.is_file():
        raise FileNotFoundError(f"Missing {version_file}")
    version = version_file.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"Invalid semantic version in VERSION: {version!r}")
    return version


def parse_skill_frontmatter(skill_dir: Path) -> tuple[str, str]:
    entry = skill_dir / "SKILL.md"
    raw = entry.read_text(encoding="utf-8")
    front = re.match(r"^---\n(.*?)\n---\n", raw, re.S)
    if not front:
        raise ValueError(f"{entry}: missing frontmatter")
    meta = front.group(1)
    names = re.findall(r"^name: +([a-z0-9-]+) *$", meta, re.M)
    desc_matches = re.findall(r"^description: +(.+(?:\n[ \t]+.*)*)", meta, re.M)
    if len(names) != 1 or len(desc_matches) != 1:
        raise ValueError(f"{entry}: invalid name or description")
    desc = re.sub(r"^[>|][-+]?\n", "", desc_matches[0]).strip()
    desc = re.sub(r"\s+", " ", desc)
    return names[0], desc


def collect_skills(root: Path) -> list[tuple[str, str]]:
    skills_dir = root / "skills"
    folders = sorted(d for d in skills_dir.iterdir() if d.is_dir() and not d.name.startswith("."))
    return [parse_skill_frontmatter(folder) for folder in folders]


def render_json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def build_expected_files(root: Path) -> dict[Path, str]:
    version = read_version(root)
    skills = collect_skills(root)
    skill_names = [name for name, _ in skills]
    summary = (
        f"Personal Agent Skills collection for Claude Code, Codex, and Antigravity: "
        f"{', '.join(skill_names)}."
    )

    claude_plugins = [
        {
            "name": REPO_NAME,
            "description": (
                f"Installs the full {DISPLAY_NAME} toolkit ({len(skills)} skills): "
                f"{', '.join(f'/{REPO_NAME}:{name}' for name in skill_names)}."
            ),
            "version": version,
            "category": "development",
            "source": "./",
            "homepage": HOMEPAGE,
        }
    ]
    for name, desc in skills:
        claude_plugins.append(
            {
                "name": f"{REPO_NAME}-{name}",
                "description": desc,
                "version": version,
                "category": "development",
                "source": f"./skills/{name}",
                "homepage": HOMEPAGE,
                "skills": ["./"],
                "strict": False,
            }
        )

    claude_marketplace = {
        "$schema": "https://anthropic.com/claude-code/marketplace.schema.json",
        "name": REPO_NAME,
        "description": summary,
        "owner": {"name": OWNER_NAME},
        "plugins": claude_plugins,
    }

    codex_marketplace = {
        "name": REPO_NAME,
        "interface": {"displayName": DISPLAY_NAME},
        "plugins": [
            {
                "name": REPO_NAME,
                "source": {"source": "local", "path": "./"},
                "policy": {
                    "installation": "AVAILABLE",
                    "authentication": "ON_INSTALL",
                },
                "category": "Developer Tools",
            }
        ],
    }

    codex_plugin = {
        "name": REPO_NAME,
        "version": version,
        "description": summary,
        "homepage": HOMEPAGE,
    }

    antigravity_plugin = {
        "$schema": "https://antigravity.google/schemas/v1/plugin.json",
        "name": REPO_NAME,
        "version": version,
        "description": summary,
    }

    return {
        root / ".claude-plugin/marketplace.json": render_json(claude_marketplace),
        root / ".agents/plugins/marketplace.json": render_json(codex_marketplace),
        root / ".codex-plugin/plugin.json": render_json(codex_plugin),
        root / "plugin.json": render_json(antigravity_plugin),
    }


def sync_metadata(root: Path, check: bool = False) -> list[str]:
    expected = build_expected_files(root)
    drifted: list[str] = []
    for path, content in expected.items():
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        if current != content:
            rel = path.relative_to(root).as_posix()
            if check:
                drifted.append(rel)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
    return drifted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or verify multi-client plugin metadata.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root path.")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if generated files are out of date.")
    args = parser.parse_args(argv)

    try:
        drifted = sync_metadata(args.root.resolve(), check=args.check)
    except (OSError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if args.check:
        if drifted:
            for rel in drifted:
                print(f"[DRIFT] {rel} is out of date; run: python3 scripts/build_metadata.py", file=sys.stderr)
            return 1
        print("[PASS] Generated plugin metadata is up to date")
        return 0

    print("[OK] Regenerated plugin metadata from VERSION and skills/*/SKILL.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
