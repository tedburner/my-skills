"""Read-only inventory, report validation and comparison. Python 3.9+."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import stat

SKIP = {".git", ".hg", ".svn", ".venv", "__pycache__", "node_modules"}
PRIORITIES = ("P0", "P1", "P2", "P3")


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def inventory(root):
    info = root.lstat()
    if linked(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError("Expected a directory, not a link")
    stack = [root]
    extensions, skipped = Counter(), Counter()
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        skipped["unreadable"] += 1
                        continue
                    if linked(info):
                        skipped["links"] += 1
                    elif stat.S_ISDIR(info.st_mode):
                        if entry.name in SKIP:
                            skipped[entry.name] += 1
                        else:
                            stack.append(entry.path)
                    elif stat.S_ISREG(info.st_mode):
                        suffix = Path(entry.name).suffix.lower()
                        extensions[suffix if re.fullmatch(r"\.[a-z0-9]{1,12}", suffix) else "other"] += 1
                    else:
                        skipped["special"] += 1
        except OSError:
            skipped["unreadable"] += 1
    return {"files": sum(extensions.values()), "extensions": extensions, "skipped": skipped}


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON key")
        obj[key] = value
    return obj


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def read_report(path):
    info = path.lstat()
    if linked(info) or not stat.S_ISREG(info.st_mode) or info.st_size > 8_000_000:
        raise ValueError("Expected a regular report file up to 8 MB")
    doc = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
    if not isinstance(doc, dict) or not all(nonempty(doc.get(k)) for k in ("project", "revision", "scope")):
        raise ValueError("Missing project, revision or scope")
    if doc.get("mode") not in ("quick", "diff", "full", "focus", "verify"):
        raise ValueError("Invalid review mode")
    if not isinstance(doc.get("gaps"), list) or not all(map(nonempty, doc["gaps"])):
        raise ValueError("Expected gaps as a list of non-empty strings")
    if not isinstance(doc.get("findings"), list):
        raise ValueError("Missing findings list")
    records = {}
    for i, row in enumerate(doc["findings"], 1):
        fields = ("id", "location", "evidence", "impact", "action")
        if not isinstance(row, dict) or not all(nonempty(row.get(k)) for k in fields):
            raise ValueError(f"Finding {i}: incomplete record")
        key = row["id"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", key) or key in records:
            raise ValueError(f"Finding {i}: invalid or duplicate id")
        status = row.get("status")
        if status == "confirmed":
            if row.get("priority") not in PRIORITIES:
                raise ValueError(f"Finding {i}: expected P0 to P3")
        elif status in ("pending", "resolved"):
            field = "missing" if status == "pending" else "verification"
            if "priority" not in row or row["priority"] is not None or not nonempty(row.get(field)):
                raise ValueError(f"Finding {i}: expected null priority and {field}")
        else:
            raise ValueError(f"Finding {i}: invalid status")
        records[key] = row
    return doc, records


def compare(before, after):
    old, a = read_report(before)
    new, b = read_report(after)
    if old["project"] != new["project"]:
        raise ValueError("Different projects")
    result = {"coverage_changed": any(old[k] != new[k] for k in ("scope", "mode", "gaps")),
              "added": sorted(b.keys() - a.keys()), "not_rechecked": sorted(a.keys() - b.keys()),
              "changed": {}, "unchanged": []}
    for key in sorted(a.keys() & b.keys()):
        if a[key] == b[key]:
            result["unchanged"].append(key)
        else:
            result["changed"][key] = {
                "before": [a[key]["status"], a[key]["priority"]],
                "after": [b[key]["status"], b[key]["priority"]],
                "fields": sorted(k for k in a[key].keys() | b[key].keys()
                                 if k not in a[key] or k not in b[key] or a[key][k] != b[key][k])}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("inventory", "validate", "compare"):
        sub = commands.add_parser(name)
        sub.add_argument("path", type=Path)
        if name == "compare":
            sub.add_argument("current", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "inventory":
            result = inventory(args.path)
        elif args.command == "validate":
            doc, rows = read_report(args.path)
            result = {"counts": Counter(r["priority"] or r["status"] for r in rows.values()),
                      "gaps": len(doc["gaps"])}
        else:
            result = compare(args.path, args.current)
    except (OSError, UnicodeError, RecursionError):
        parser.error("Cannot read input as a local directory or UTF-8 report")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
