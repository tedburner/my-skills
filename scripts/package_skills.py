#!/usr/bin/env python3
"""Build or dry-run verify a release ZIP strictly from packaging.allowlist."""
from __future__ import annotations

import argparse
from fnmatch import fnmatch
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_NAMES = {".DS_Store", "Thumbs.db", ".git", "dist", "__pycache__"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".zip", ".miora"}


def load_allowlist(root: Path) -> list[str]:
    allowlist_path = root / "packaging.allowlist"
    if not allowlist_path.is_file():
        raise FileNotFoundError(f"Missing {allowlist_path}")
    patterns = []
    for raw in allowlist_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        patterns.append(line)
    if not patterns:
        raise ValueError("packaging.allowlist is empty")
    return patterns


def is_excluded(rel_path: str) -> bool:
    parts = Path(rel_path).parts
    if any(part in EXCLUDED_NAMES for part in parts):
        return True
    if Path(rel_path).suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    return False


def matches_pattern(rel_path: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        prefix = pattern[:-3].rstrip("/")
        return rel_path == prefix or rel_path.startswith(prefix + "/")
    return fnmatch(rel_path, pattern)


def collect_package_files(root: Path) -> tuple[list[Path], list[str]]:
    patterns = load_allowlist(root)
    matched: list[Path] = []
    hit_counts = {p: 0 for p in patterns}

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if is_excluded(rel):
            continue
        hits = [p for p in patterns if matches_pattern(rel, p)]
        if hits:
            matched.append(path)
            for p in hits:
                hit_counts[p] += 1

    unmatched_patterns = [p for p, count in hit_counts.items() if count == 0]
    return matched, unmatched_patterns


def verify_package_coverage(root: Path, files: list[Path], unmatched_patterns: list[str]) -> list[str]:
    errors: list[str] = []
    if unmatched_patterns:
        errors.append(f"Allowlist patterns matched 0 files: {', '.join(unmatched_patterns)}")
    rel_set = {p.relative_to(root).as_posix() for p in files}
    for skill_dir in sorted((root / "skills").iterdir()):
        if skill_dir.is_dir() and not skill_dir.name.startswith("."):
            entry = f"skills/{skill_dir.name}/SKILL.md"
            if entry not in rel_set:
                errors.append(f"Missing skill entrypoint in package: {entry}")
    return errors


def build_zip(root: Path, files: list[Path], output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, path.relative_to(root).as_posix())
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Package or dry-run check repository assets from packaging.allowlist.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root path.")
    parser.add_argument("--check", action="store_true", help="Verify allowlist coverage without writing a ZIP.")
    parser.add_argument("--output", type=Path, help="Output ZIP path (defaults to dist/my-skills-<version>.zip).")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    try:
        files, unmatched = collect_package_files(root)
        errors = verify_package_coverage(root, files, unmatched)
    except (OSError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if errors:
        for err in errors:
            print(f"[ERROR] {err}", file=sys.stderr)
        return 1

    if args.check:
        print(f"[PASS] Allowlist package check ok ({len(files)} files)")
        return 0

    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    out_path = args.output or (root / f"dist/my-skills-{version}.zip")
    build_zip(root, files, out_path)
    print(f"[OK] Built {out_path} ({len(files)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
