#!/usr/bin/env python3
"""Read-only commit inspection. No network, staging or raw file excerpts."""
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
    rb"""(?:password|passwd|secret|api[_-]?key|token|authorization|access[_-]?key(?:_id)?)["']?\s*[:=]\s*["'][^"'\s]{4,}["']"""
    rb"|^[ \t]*[A-Z0-9_]*(?:PASSWORD|PASSWD|SECRET|API_KEY|TOKEN|ACCESS_KEY[A-Z0-9_]*)[ \t]*=[ \t]*[^\s#\"']{6,}"
    rb"|\b(?:AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{16,})\b"
    rb"|://[^\s/:]+:[^\s/@]+@|-----BEGIN [^-\n]*PRIVATE KEY-----|Bearer\s+[A-Za-z0-9._~+/=-]{4,}", re.I | re.M)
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


KEY = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9_]*-\d+)(?![A-Za-z0-9]|\.\d)")
PREFIX = re.compile(r"(?:(?:feat|fix|perf|refactor|revert|test|docs|ci|build|style|chore)"
                    r"(?:\(|:\s*|\s+))?[\[【(]?", re.I)


def issue_keys(text):
    return list(dict.fromkeys(m.upper() for m in KEY.findall(text)
                              if m.partition("-")[0].upper() not in
                              {"V", "VERSION", "RELEASE", "UTF", "ISO", "CVE", "RFC"}))


def recent_changes(head):
    if not head:
        return
    # An empty NUL-delimited field starts each header. Paths can contain newlines.
    raw = git("log", "--no-merges", "-20", "--no-color", "--no-show-signature",
              "--format=%x00%H%x00%ae%x00%s", "--name-only", "--no-renames", "-z", head, "--")
    fields = iter(raw.removesuffix(b"\0").split(b"\0")) if raw else iter(())
    marker = next(fields, None)
    while marker is not None:
        oid, author, subject = next(fields, None), next(fields, None), next(fields, None)
        if marker or not oid or author is None or subject is None:
            raise ValueError("Unexpected git log format")
        name = next(fields, None)
        paths = set()
        if name:
            name = name.removeprefix(b"\n")
        while name:
            paths.add(os.fsdecode(name))
            name = next(fields, None)
        marker = name
        yield oid.decode()[:12], author.lower(), subject.decode(errors="replace"), paths


def jira_scope(files, selected):
    if selected:
        unknown = set(selected) - {f["path"] for f in files}
        if unknown:
            raise ValueError("Expected changed paths relative to the repository root")
        return set(selected)
    staged = {f["path"] for f in files if f["xy"][0] not in " ?"}
    return staged or {f["path"] for f in files if not f["flags"]}


def jira_analysis(branch, head, scope):
    email = (os.environ.get("GIT_AUTHOR_EMAIL", "").encode() or
             git("config", "--get", "user.email", optional=True).strip()).lower()
    history, evidence = {}, {}
    sample = matches = recent5_matches = 0
    for sample, (oid, author, subject, paths) in enumerate(recent_changes(head), 1):
        keys = issue_keys(subject)
        history.update(dict.fromkeys(keys))
        # A mention in the middle of a title does not establish the format.
        first = KEY.search(subject)
        if not first or first[1].upper() not in keys or not PREFIX.fullmatch(subject[:first.start()]):
            continue
        matches += 1
        if sample <= 5:
            recent5_matches += 1
        if len(keys) != 1:
            continue
        key = keys[0]
        entry = evidence.setdefault(key, {"key": key, "count": 0, "latest": sample,
                                         "same_author": 0, "overlap": set(), "related": [],
                                         "recent_related": 0, "latest_commit": oid, "subjects": []})
        entry["count"] += 1
        if len(entry["subjects"]) < 3:
            entry["subjects"].append(subject)
        if email and author == email:
            entry["same_author"] += 1
        overlap = paths & scope
        if overlap:
            entry["overlap"].update(overlap)
            entry["related"].append(oid)
            if sample <= 5:
                entry["recent_related"] += 1

    ranked = sorted(evidence.values(), key=lambda e: (
        -len(e["overlap"]), -e["recent_related"], -len(e["related"]),
        -e["same_author"], -e["count"], e["latest"]))
    for entry in ranked:
        entry["overlap"] = sorted(entry["overlap"])
    # The agent must still verify the intent against the selected diff.
    lead = None
    if ranked and not issue_keys(branch):
        top = ranked[0]
        author_ok = (not email) or top["same_author"] > 0
        if (author_ok and top["recent_related"] >= 2 and len(top["overlap"]) * 2 >= len(scope)
                and not any(e["recent_related"] >= 2 for e in ranked[1:])):
            lead = top["key"]
    likely_jira = (sample >= 3 and matches * 10 >= sample * 7) or (sample >= 5 and recent5_matches >= 4)
    return ({"branch": issue_keys(branch), "history": list(history)},
            {"sample": sample, "matching_titles": matches,
             "likely_jira": likely_jira,
             "scope": sorted(scope), "ranked": ranked, "review_key": lead})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--path", action="append", help="Changed repo-relative path for Jira ranking (repeatable)")
    args = parser.parse_args()
    os.chdir(args.root)
    os.chdir(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\r\n")))
    branch = git("symbolic-ref", "--quiet", "HEAD", optional=True).decode().strip().removeprefix("refs/heads/")
    head = git("rev-parse", "--verify", "--quiet", "HEAD", optional=True).decode().strip()
    files = list(changes())
    candidates, analysis = jira_analysis(branch, head, jira_scope(files, args.path))
    result = {"branch": branch, "head": head, "tracking": tracking(branch, head),
              "jira_candidates": candidates, "jira_analysis": analysis,
              "files": files, "conflicts": [f["path"] for f in files if f.get("conflict")]}
    print(json.dumps(result, indent=2))
    return int(bool(result["conflicts"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(f"Inspection failed: {error}")
