"""List project metadata as JSON. Exit 1 for incomplete scans, 2 for invalid input."""
import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

SKIP = {".git", ".venv", "venv", "__pycache__", "node_modules", "vendor",
        ".next", ".turbo", ".cache", "dist", "build", "target"}
RULES = {"agents.md", "agents.override.md", "claude.md", "claude.local.md",
         "gemini.md", ".cursorrules", ".windsurfrules", "copilot-instructions.md"}
RULE_DIRS = {(".claude", "rules"), (".cursor", "rules"), (".github", "instructions")}


def git_summary(root, errors):
    def run(*args):
        result = subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
             "-C", str(root), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=20, check=True, env=dict(os.environ, LC_ALL="C"))
        return os.fsdecode(result.stdout).rstrip("\n")

    try:
        top = run("rev-parse", "--show-toplevel")
        status = run("status", "--porcelain=v1", "--no-renames", "-z", "--", ".")
        return {"root": top, "status_entries_in_scope": status.count("\0")}
    except FileNotFoundError:
        return {"state": "git-unavailable"}
    except (OSError, subprocess.SubprocessError) as exc:
        if isinstance(exc, subprocess.CalledProcessError) and b"not a git repository" in exc.stderr:
            return {"state": "not-repository"}
        errors.append("git: " + type(exc).__name__)
        return {"state": "unknown"}


def inventory(root):
    errors = []
    report = {"root": str(root), "root_entries": [], "rules": [], "markdown": [],
              "links": {}, "skipped": [], "errors": errors}

    def inspect(path, ancestors=False):
        name = str(path) if ancestors else path.relative_to(root).as_posix()
        try:
            info = path.lstat()
            linked = stat.S_ISLNK(info.st_mode) or (
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            if linked:
                try:
                    path.stat()
                    report["links"][name] = "exists"
                except FileNotFoundError:
                    report["links"][name] = "broken"
                except OSError:
                    report["links"][name] = "unresolved"
                    raise
            elif stat.S_ISDIR(info.st_mode):
                if not ancestors:
                    if path.name in SKIP:
                        report["skipped"].append(name)
                    else:
                        pending.append(path)
                return
            elif not stat.S_ISREG(info.st_mode):
                return
            if not ancestors and path.suffix.lower() in {".md", ".mdx"}:
                report["markdown"].append(name)
            parts = path.relative_to(root).parts if not ancestors else ()
            if (ancestors or path.name.lower() in RULES or
                    any(parts[i:i+2] in RULE_DIRS for i in range(len(parts)-2))):
                report["rules"].append(name)
        except OSError as exc:
            if not (ancestors and isinstance(exc, FileNotFoundError)):
                errors.append(f"{name}: {exc.strerror}")

    pending = [root]
    while pending:
        folder = pending.pop()
        try:
            for path in folder.iterdir():
                if folder == root:
                    report["root_entries"].append(path.name)
                inspect(path)
        except OSError as exc:
            errors.append(f"{folder}: {exc.strerror}")

    for folder in root.parents:
        for name in ("AGENTS.md", "AGENTS.override.md", "CLAUDE.md",
                     "CLAUDE.local.md", "GEMINI.md"):
            inspect(folder / name, ancestors=True)
    report["git"] = git_summary(root, errors)
    for value in report.values():
        if isinstance(value, list):
            value.sort()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    if not args.project.is_dir():
        parser.error("expected an existing project directory")
    report = inventory(args.project.resolve())
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    print()
    return int(bool(report["errors"]))


if __name__ == "__main__":
    sys.exit(main())
