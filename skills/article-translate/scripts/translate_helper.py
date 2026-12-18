#!/usr/bin/env python3
"""Cross-platform deterministic helper for the article-translate skill.

Subcommands:
  init    Initialize a temporary translation working directory with a safety marker.
  stats   Compute word/CJK counts, Markdown structure stats, route and delivery mode.
  merge   Concatenate chunk-NN.t2.md files in numeric order into the target output file.
  verify  Validate headings, code blocks, placeholders, URLs, paragraphs, and glossary.
  cleanup Safely remove a verified temporary translation working directory.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import sys

MARKER_NAME = ".translate-work-marker"

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
HEADING_RE = re.compile(r"^[ \t]*(#{1,6})[ \t]+\S")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WORD_RE = re.compile(r"\b[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*\b")
SENTENCE_SPLIT_RE = re.compile(r"[.!?。！？]+(?:\s|$)")
PLACEHOLDER_RE = re.compile(
    r"\{\{[^{}\s]+\}\}|\{[A-Za-z_][A-Za-z0-9_.-]*\}|%\([A-Za-z_][A-Za-z0-9_]*\)[sdif]|%[sdif]"
)
MD_LINK_URL_RE = re.compile(r"\]\((https?://[^)\s]+)\)")
BARE_URL_RE = re.compile(r"(?<![(\w])(https?://[^\s<>)\"']+)")
CHUNK_FILE_RE = re.compile(r"^chunk-(\d+)\.t2\.md$")


def parse_markdown_structure(text: str) -> dict:
    """Split Markdown into prose lines and structural metadata without external deps."""
    lines = text.splitlines()
    in_fence = False
    fence_char = ""
    fence_len = 0

    headings: list[int] = []
    code_langs: list[str] = []
    prose_lines: list[str] = []
    paragraph_count = 0
    in_paragraph = False

    for line in lines:
        fence_match = FENCE_RE.match(line)
        if not in_fence and fence_match:
            in_fence = True
            fence_token = fence_match.group(1)
            fence_char = fence_token[0]
            fence_len = len(fence_token)
            lang = fence_match.group(2).strip().split()[0].lower() if fence_match.group(2).strip() else ""
            code_langs.append(lang)
            in_paragraph = False
            continue
        if in_fence:
            if fence_match:
                token = fence_match.group(1)
                rest = fence_match.group(2).strip()
                if token[0] == fence_char and len(token) >= fence_len and not rest:
                    in_fence = False
            continue

        heading_match = HEADING_RE.match(line)
        if heading_match:
            headings.append(len(heading_match.group(1)))
            prose_lines.append(line)
            in_paragraph = False
            continue

        if line.strip():
            if not in_paragraph:
                paragraph_count += 1
                in_paragraph = True
            prose_lines.append(line)
        else:
            in_paragraph = False

    prose_text = "\n".join(prose_lines)
    # Strip inline code spans before counting placeholders and URLs in prose.
    prose_no_inline_code = re.sub(r"`[^`\n]+`", "", prose_text)

    placeholders = Counter(PLACEHOLDER_RE.findall(prose_no_inline_code))
    urls = Counter()
    for url in MD_LINK_URL_RE.findall(prose_no_inline_code):
        urls[url.rstrip(".,;:")] += 1
    for url in BARE_URL_RE.findall(prose_no_inline_code):
        cleaned = url.rstrip(".,;:")
        if cleaned not in urls:
            urls[cleaned] += 1

    return {
        "headings": headings,
        "code_langs": code_langs,
        "paragraph_count": paragraph_count,
        "prose_text": prose_text,
        "placeholders": placeholders,
        "urls": urls,
    }


def compute_stats(text: str) -> dict:
    structure = parse_markdown_structure(text)
    prose = structure["prose_text"]
    cjk_count = len(CJK_RE.findall(prose))
    word_count = len(WORD_RE.findall(prose))
    non_empty_chunks = [s.strip() for s in SENTENCE_SPLIT_RE.split(prose.strip()) if s.strip()]
    sentence_count = len(non_empty_chunks) if prose.strip() else 0

    if (
        sentence_count <= 3
        and word_count <= 120
        and cjk_count <= 200
        and len(structure["headings"]) == 0
        and len(structure["code_langs"]) == 0
    ):
        route = "short"
    elif word_count > 2000 or cjk_count > 3000:
        route = "chunked"
    else:
        route = "standard"

    delivery = "file" if (word_count > 3500 or cjk_count > 5000) else "inline"

    return {
        "word_count": word_count,
        "cjk_count": cjk_count,
        "sentence_count": sentence_count,
        "paragraph_count": structure["paragraph_count"],
        "heading_count": len(structure["headings"]),
        "code_block_count": len(structure["code_langs"]),
        "route": route,
        "delivery": delivery,
    }


def parse_glossary(path: Path) -> list[dict]:
    entries: list[dict] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(("- ", "* ")):
            line = line[2:].strip()
        forbid_part = ""
        if "|" in line:
            line, forbid_part = line.split("|", 1)
            line = line.strip()
        sep = "→" if "→" in line else ("->" if "->" in line else None)
        if not sep:
            continue
        src, dst = (part.strip().strip("`") for part in line.split(sep, 1))
        if not src or not dst:
            continue
        forbidden: list[str] = []
        if forbid_part:
            forbid_clean = re.sub(r"^(?:禁用|forbid|avoid)\s*[:：]?\s*", "", forbid_part.strip(), flags=re.I)
            forbidden = [item.strip().strip("`") for item in re.split(r"[,，、/]", forbid_clean) if item.strip()]
        entries.append({"source": src, "target": dst, "forbidden": forbidden})
    return entries


def term_present(term: str, text: str) -> bool:
    if re.fullmatch(r"[A-Za-z0-9_ .-]+", term):
        pattern = r"(?<![A-Za-z0-9_])" + re.escape(term) + r"(?![A-Za-z0-9_])"
        return bool(re.search(pattern, text, flags=re.I))
    return term in text


def verify_translation(
    source_text: str,
    translated_text: str,
    glossary_entries: list[dict] | None = None,
    strict_paragraphs: bool = False,
) -> dict:
    src = parse_markdown_structure(source_text)
    dst = parse_markdown_structure(translated_text)
    errors: list[str] = []
    warnings: list[str] = []

    if not translated_text.strip():
        errors.append("Translated output is empty.")

    if src["headings"] != dst["headings"]:
        errors.append(
            f"Heading mismatch: source has {len(src['headings'])} headings {src['headings']}, "
            f"translated has {len(dst['headings'])} headings {dst['headings']}."
        )

    if len(src["code_langs"]) != len(dst["code_langs"]):
        errors.append(
            f"Fenced code block count mismatch: source={len(src['code_langs'])}, "
            f"translated={len(dst['code_langs'])}."
        )
    elif src["code_langs"] != dst["code_langs"]:
        warnings.append(
            f"Code block language tags differ: source={src['code_langs']}, translated={dst['code_langs']}."
        )

    for token, count in src["placeholders"].items():
        if dst["placeholders"].get(token, 0) < count:
            errors.append(
                f"Placeholder missing or reduced: {token} (source={count}, "
                f"translated={dst['placeholders'].get(token, 0)})."
            )

    for url in src["urls"]:
        if url not in translated_text:
            errors.append(f"URL missing or altered in translation: {url}")

    src_p = src["paragraph_count"]
    dst_p = dst["paragraph_count"]
    if strict_paragraphs:
        if src_p != dst_p:
            errors.append(f"Paragraph count mismatch (strict): source={src_p}, translated={dst_p}.")
    else:
        tolerance = max(2, int(src_p * 0.25))
        if abs(src_p - dst_p) > tolerance:
            warnings.append(
                f"Paragraph count differs noticeably: source={src_p}, translated={dst_p}."
            )

    if glossary_entries:
        for entry in glossary_entries:
            src_term = entry["source"]
            dst_term = entry["target"]
            if term_present(src_term, src["prose_text"]):
                if not term_present(dst_term, dst["prose_text"]):
                    errors.append(
                        f"Glossary term missing: '{src_term}' expected '{dst_term}' in translation."
                    )
            for bad in entry["forbidden"]:
                if term_present(bad, dst["prose_text"]):
                    errors.append(
                        f"Forbidden glossary variant found: '{bad}' (expected '{dst_term}' for '{src_term}')."
                    )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "source_headings": len(src["headings"]),
            "translated_headings": len(dst["headings"]),
            "source_paragraphs": src_p,
            "translated_paragraphs": dst_p,
            "source_code_blocks": len(src["code_langs"]),
            "translated_code_blocks": len(dst["code_langs"]),
        },
    }


def cmd_init(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    marker = work_dir / MARKER_NAME
    marker.write_text("article-translate work directory\n", encoding="utf-8")
    print(json.dumps({"ok": True, "work_dir": str(work_dir)}, ensure_ascii=False))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    src_path = Path(args.source_file)
    if not src_path.is_file():
        print(json.dumps({"ok": False, "error": f"Source file not found: {src_path}"}, ensure_ascii=False))
        return 1
    result = compute_stats(src_path.read_text(encoding="utf-8"))
    result["ok"] = True
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    if not work_dir.is_dir():
        print(json.dumps({"ok": False, "error": f"Work directory not found: {work_dir}"}, ensure_ascii=False))
        return 1
    chunk_items: list[tuple[int, Path]] = []
    for item in work_dir.iterdir():
        if not item.is_file():
            continue
        match = CHUNK_FILE_RE.match(item.name)
        if match:
            chunk_items.append((int(match.group(1)), item))
    if not chunk_items:
        print(json.dumps({"ok": False, "error": "No chunk-NN.t2.md files found."}, ensure_ascii=False))
        return 1
    chunk_items.sort(key=lambda pair: pair[0])
    merged = "\n\n".join(path.read_text(encoding="utf-8").strip() for _, path in chunk_items) + "\n"
    out_path = Path(args.output_file)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(merged, encoding="utf-8")
    print(
        json.dumps(
            {"ok": True, "chunks_merged": len(chunk_items), "output_file": str(out_path.resolve())},
            ensure_ascii=False,
        )
    )
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    src_path = Path(args.source_file)
    dst_path = Path(args.translated_file)
    if not src_path.is_file() or not dst_path.is_file():
        print(json.dumps({"ok": False, "error": "Source or translated file not found."}, ensure_ascii=False))
        return 1
    glossary_entries = None
    if args.glossary:
        glossary_path = Path(args.glossary)
        if not glossary_path.is_file():
            print(json.dumps({"ok": False, "error": f"Glossary file not found: {glossary_path}"}, ensure_ascii=False))
            return 1
        glossary_entries = parse_glossary(glossary_path)
    result = verify_translation(
        src_path.read_text(encoding="utf-8"),
        dst_path.read_text(encoding="utf-8"),
        glossary_entries=glossary_entries,
        strict_paragraphs=args.strict_paragraphs,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


def cmd_cleanup(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).resolve()
    if not work_dir.is_dir():
        print(json.dumps({"ok": False, "error": f"Work directory not found: {work_dir}"}, ensure_ascii=False))
        return 1
    has_marker = (work_dir / MARKER_NAME).is_file()
    if not has_marker and work_dir.name != ".translate-work":
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": f"Refusing to remove unverified directory without {MARKER_NAME}: {work_dir}",
                },
                ensure_ascii=False,
            )
        )
        return 1
    shutil.rmtree(work_dir)
    print(json.dumps({"ok": True, "removed": str(work_dir)}, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Helper CLI for article-translate skill.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize a temporary working directory.")
    p_init.add_argument("work_dir")
    p_init.set_defaults(func=cmd_init)

    p_stats = sub.add_parser("stats", help="Analyze source file length and structure.")
    p_stats.add_argument("source_file")
    p_stats.set_defaults(func=cmd_stats)

    p_merge = sub.add_parser("merge", help="Merge chunk-NN.t2.md files into one file.")
    p_merge.add_argument("work_dir")
    p_merge.add_argument("output_file")
    p_merge.set_defaults(func=cmd_merge)

    p_verify = sub.add_parser("verify", help="Verify translation structure and glossary.")
    p_verify.add_argument("source_file")
    p_verify.add_argument("translated_file")
    p_verify.add_argument("--glossary", default=None)
    p_verify.add_argument("--strict-paragraphs", action="store_true")
    p_verify.set_defaults(func=cmd_verify)

    p_clean = sub.add_parser("cleanup", help="Safely remove a temporary working directory.")
    p_clean.add_argument("work_dir")
    p_clean.set_defaults(func=cmd_cleanup)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
