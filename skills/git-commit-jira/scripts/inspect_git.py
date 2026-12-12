#!/usr/bin/env python3
"""Read-only Jira commit inspection. No network, staging or raw file excerpts."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

LIMIT = 2 * 1024 * 1024
PRIVATE = re.compile(r"(^|/)(\.env(?:\..*)?|.*(?:credential|service-account).*|id_rsa|id_ed25519|.*\.(?:pem|key|p12|pfx))$", re.I)
SECRET = re.compile(
    rb"""(?:password|passwd|secret|api[_-]?key|token|authorization|access[_-]?key(?:_id)?)["']?\s*[:=]\s*["']?\S"""
    rb"|://[^\s/:]+:[^\s/@]+@|-----BEGIN [^-\n]*PRIVATE KEY-----|Bearer\s+\S+", re.I)
NOISE = {".DS_Store", ".idea", ".vscode", "__pycache__", "Thumbs.db", ".zcode"}


def git(*args, optional=False):
    proc = subprocess.run(["git", "--no-optional-locks", *args], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE)
    if proc.returncode and not (optional and proc.returncode == 1):
        raise ValueError(f"git {args[0]} failed (exit {proc.returncode})")
    return proc.stdout


def inspect(path, staged):
    file = Path(path)
    if PRIVATE.search(path):
        return "sensitive-name"
    if NOISE.intersection(file.parts):
        return "noise"
    try:
        if staged:
            if int(git("cat-file", "-s", ":" + path)) > LIMIT:
                return "large"
            data = git("cat-file", "blob", ":" + path)
        else:
            if file.is_symlink() or not file.is_file():
                return "special"
            with file.open("rb") as stream:
                data = stream.read(LIMIT + 1)
    except (OSError, ValueError):
        return "unreadable"
    if len(data) > LIMIT:
        return "large"
    if b"\0" in data:
        return "binary"
    if SECRET.search(data):
        return "possible-secret"
    return None


def changes():
    fields = iter(git("status", "--porcelain=v1", "-zuall").split(b"\0"))
    for field in fields:
        if not field:
            continue
        xy, path = field[:2].decode(), os.fsdecode(field[3:])
        item = {"xy": xy, "path": path, "flags": {}}
        if set(xy) & {"R", "C"}:
            item["from"] = os.fsdecode(next(fields))
        if "U" in xy or xy in ("AA", "DD"):
            item["conflict"] = True
        else:
            for i, label in enumerate(("index", "worktree")):
                if xy[i] in " D" or (i == 0 and xy == "??"):
                    continue
                flag = inspect(path, i == 0)
                if flag:
                    item["flags"][label] = flag
        yield item


def tracking(branch, head):
    if not branch:
        return {"state": "detached"}
    if not head:
        return {"state": "unborn"}
    ref = "refs/heads/" + branch
    fmt = "%(refname)%00%(upstream)%00%(upstream:remotename)%00%(upstream:remoteref)"
    rows = git("for-each-ref", "--format=" + fmt, ref).decode().splitlines()
    tracked = next((row for row in rows if row.startswith(ref + "\0")), None)
    if not tracked:
        raise ValueError("Branch changed during inspection")
    _, upstream, remote, target = tracked.split("\0")
    if not upstream:
        configured = git("config", "--get", f"branch.{branch}.merge", optional=True)
        return {"state": "unresolved" if configured else "unset"}
    result = {"upstream": upstream, "remote": remote, "target": target}
    if not git("rev-parse", "--verify", "--quiet", upstream, optional=True):
        return dict(result, state="missing")
    behind, ahead = map(int, git("rev-list", "--left-right", "--count", upstream + "...HEAD").split())
    return dict(result, state="cached", ahead=ahead, behind=behind)


def candidates(branch, head):
    def keys(text):
        matches = re.findall(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9_]*-\d+)(?![A-Za-z0-9])", text)
        return list(dict.fromkeys(value.upper() for value in matches))

    subjects = git("log", "-5", "--format=%s").decode(errors="replace") if head else ""
    return {"branch": keys(branch), "history": keys(subjects)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    os.chdir(args.root)
    os.chdir(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\r\n")))
    branch = git("symbolic-ref", "--quiet", "HEAD", optional=True).decode().strip().removeprefix("refs/heads/")
    head = git("rev-parse", "--verify", "--quiet", "HEAD", optional=True).decode().strip()
    files = list(changes())
    result = {"branch": branch, "head": head, "tracking": tracking(branch, head),
              "jira_candidates": candidates(branch, head),
              "files": files, "conflicts": [f["path"] for f in files if f.get("conflict")]}
    print(json.dumps(result, indent=2))
    return int(bool(result["conflicts"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(f"Inspection failed: {error}")
