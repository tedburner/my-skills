#!/usr/bin/env python3
"""Cross-platform deterministic helper for the article-translate skill.

Subcommands:
  init    Initialize a temporary translation working directory with a safety marker.
  stats   Compute word/CJK counts, Markdown structure stats, route and delivery mode.
  split   Split a Markdown article at safe block boundaries into chunk-NN.src.md files.
  next    Return the next untranslated chunk with minimal previous context and matched glossary.
  merge   Concatenate optional frontmatter and chunk-NN.t2.md files in numeric order.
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

MARKER_NAME = ".translate-work-marker"

FRONTMATTER_RE = re.compile(r"\A(---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z))", re.S)
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
HEADING_RE = re.compile(r"^[ \t]*(#{1,6})[ \t]+\S")
TABLE_LINE_RE = re.compile(r"^[ \t]*\|.*\|[ \t]*$")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WORD_RE = re.compile(r"\b[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*\b")
SENTENCE_SPLIT_RE = re.compile(r"[.!?。！？]+(?:\s|$)")
PLACEHOLDER_RE = re.compile(
    r"\{\{[^{}\s]+\}\}|\{[A-Za-z_][A-Za-z0-9_.-]*\}|%\([A-Za-z_][A-Za-z0-9_]*\)[sdif]|%[sdif]"
)
MD_LINK_URL_RE = re.compile(r"\]\((https?://[^)\s]+)\)")
BARE_URL_RE = re.compile(r"(?<![(\w])(https?://[^\s<>)\"']+)")
MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
WIKI_IMAGE_RE = re.compile(r"!\[\[[^\]]+\]\]")
CHUNK_FILE_RE = re.compile(r"^chunk-(\d+)\.t2\.md$")
SRC_CHUNK_FILE_RE = re.compile(r"^chunk-(\d+)\.src\.md$")


def split_frontmatter(text: str) -> tuple[str, str]:
    """Separate optional leading YAML frontmatter from Markdown body."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return "", text
    return match.group(1), text[match.end():]


def parse_markdown_structure(text: str) -> dict:
    """Split Markdown into prose lines and structural metadata without external deps."""
    _, body = split_frontmatter(text)
    lines = body.splitlines()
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
                fence_close = fence_match.group(1)
                rest = fence_match.group(2).strip()
                if fence_close[0] == fence_char and len(fence_close) >= fence_len and not rest:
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
    # Strip inline code spans before counting placeholders, URLs, and images in prose.
    prose_no_inline_code = re.sub(r"`[^`\n]+`", "", prose_text)

    placeholders = Counter(PLACEHOLDER_RE.findall(prose_no_inline_code))
    urls = Counter()
    for url in MD_LINK_URL_RE.findall(prose_no_inline_code):
        urls[url.rstrip(".,;:")] += 1
    prose_without_md_links = MD_LINK_URL_RE.sub("]()", prose_no_inline_code)
    for url in BARE_URL_RE.findall(prose_without_md_links):
        urls[url.rstrip(".,;:")] += 1

    images = MD_IMAGE_RE.findall(prose_no_inline_code) + WIKI_IMAGE_RE.findall(prose_no_inline_code)

    return {
        "headings": headings,
        "code_langs": code_langs,
        "paragraph_count": paragraph_count,
        "prose_text": prose_text,
        "placeholders": placeholders,
        "urls": urls,
        "images": images,
    }


def _block_counts(block: str) -> tuple[int, int]:
    return len(WORD_RE.findall(block)), len(CJK_RE.findall(block))


def split_markdown_blocks(body: str) -> list[str]:
    """Group Markdown body into indivisible blocks (code fences, tables, paragraphs).

    Headings are merged with the immediately following block so a heading is never
    orphaned at the end of a chunk.
    """
    lines = body.splitlines()
    raw_blocks: list[tuple[bool, str]] = []  # (is_heading, content)
    buf: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    in_table = False

    def flush(is_heading: bool = False) -> None:
        if buf:
            text = "\n".join(buf).strip("\n")
            if text.strip():
                raw_blocks.append((is_heading, text))
            buf.clear()

    for line in lines:
        fence_match = FENCE_RE.match(line)
        if not in_fence and fence_match:
            flush()
            in_table = False
            in_fence = True
            fence_seq = fence_match.group(1)
            fence_char = fence_seq[0]
            fence_len = len(fence_seq)
            buf.append(line)
            continue
        if in_fence:
            buf.append(line)
            if fence_match:
                fence_close = fence_match.group(1)
                rest = fence_match.group(2).strip()
                if fence_close[0] == fence_char and len(fence_close) >= fence_len and not rest:
                    in_fence = False
                    flush()
            continue

        if TABLE_LINE_RE.match(line):
            if not in_table:
                flush()
                in_table = True
            buf.append(line)
            continue
        if in_table:
            flush()
            in_table = False

        if HEADING_RE.match(line):
            flush()
            buf.append(line)
            flush(is_heading=True)
            continue

        if not line.strip():
            flush()
            continue

        buf.append(line)

    flush()

    # Attach each heading block to the following block so headings are never orphaned.
    grouped: list[str] = []
    pending_headings: list[str] = []
    for is_heading, block in raw_blocks:
        if is_heading:
            pending_headings.append(block)
        elif pending_headings:
            grouped.append("\n\n".join([*pending_headings, block]))
            pending_headings.clear()
        else:
            grouped.append(block)
    if pending_headings:
        if grouped:
            grouped[-1] = grouped[-1] + "\n\n" + "\n\n".join(pending_headings)
        else:
            grouped.append("\n\n".join(pending_headings))
    return grouped


def pack_chunks(blocks: list[str], max_words: int = 700, max_cjk: int = 1000) -> list[str]:
    """Pack indivisible blocks into chunks without exceeding target word/CJK budgets."""
    chunks: list[str] = []
    current: list[str] = []
    cur_words = 0
    cur_cjk = 0

    for block in blocks:
        b_words, b_cjk = _block_counts(block)
        if current and (cur_words + b_words > max_words or cur_cjk + b_cjk > max_cjk):
            chunks.append("\n\n".join(current) + "\n")
            current = [block]
            cur_words = b_words
            cur_cjk = b_cjk
        else:
            current.append(block)
            cur_words += b_words
            cur_cjk += b_cjk

    if current:
        chunks.append("\n\n".join(current) + "\n")
    return chunks


def compute_stats(text: str) -> dict:
    frontmatter, _ = split_frontmatter(text)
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
        and not frontmatter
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
        "image_count": len(structure["images"]),
        "has_frontmatter": bool(frontmatter),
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
    src_fm, _ = split_frontmatter(source_text)
    dst_fm, _ = split_frontmatter(translated_text)
    src = parse_markdown_structure(source_text)
    dst = parse_markdown_structure(translated_text)
    errors: list[str] = []
    warnings: list[str] = []

    if not translated_text.strip():
        errors.append("Translated output is empty.")

    if src_fm and not dst_fm:
        errors.append("YAML frontmatter missing in translation.")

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

    if len(src["images"]) != len(dst["images"]):
        errors.append(
            f"Image count mismatch: source={len(src['images'])}, translated={len(dst['images'])}."
        )

    for placeholder, count in src["placeholders"].items():
        if dst["placeholders"].get(placeholder, 0) < count:
            errors.append(
                f"Placeholder missing or reduced: {placeholder} (source={count}, "
                f"translated={dst['placeholders'].get(placeholder, 0)})."
            )

    for url, count in src["urls"].items():
        dst_count = dst["urls"].get(url, 0)
        if dst_count < count:
            errors.append(
                f"URL missing or reduced in translation: {url} (source={count}, translated={dst_count})."
            )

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
                check_text = dst["prose_text"]
                if bad != dst_term and bad in dst_term:
                    check_text = check_text.replace(dst_term, "")
                if term_present(bad, check_text):
                    errors.append(
                        f"Forbidden glossary variant found: '{bad}' (expected '{dst_term}' for '{src_term}')."
                    )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "images": dst["images"],
        "summary": {
            "source_headings": len(src["headings"]),
            "translated_headings": len(dst["headings"]),
            "source_paragraphs": src_p,
            "translated_paragraphs": dst_p,
            "source_code_blocks": len(src["code_langs"]),
            "translated_code_blocks": len(dst["code_langs"]),
            "image_count": len(dst["images"]),
        },
    }


def _ensure_work_dir(work_dir: Path) -> Path:
    resolved = work_dir.resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    marker = resolved / MARKER_NAME
    if not marker.exists():
        marker.write_text("article-translate work directory\n", encoding="utf-8")
    return resolved


def cmd_init(args: argparse.Namespace) -> int:
    work_dir = _ensure_work_dir(Path(args.work_dir))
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


def cmd_split(args: argparse.Namespace) -> int:
    src_path = Path(args.source_file)
    if not src_path.is_file():
        print(json.dumps({"ok": False, "error": f"Source file not found: {src_path}"}, ensure_ascii=False))
        return 1
    work_dir = _ensure_work_dir(Path(args.work_dir))
    raw = src_path.read_text(encoding="utf-8")
    frontmatter, body = split_frontmatter(raw)

    if frontmatter:
        (work_dir / "frontmatter.md").write_text(frontmatter, encoding="utf-8")

    blocks = split_markdown_blocks(body)
    chunks = pack_chunks(blocks, max_words=args.max_words, max_cjk=args.max_cjk)
    if not chunks:
        print(json.dumps({"ok": False, "error": "Source body is empty."}, ensure_ascii=False))
        return 1

    manifest_lines = ["# Chunks Manifest", ""]
    chunk_meta: list[dict] = []
    width = max(2, len(str(len(chunks))))
    for idx, content in enumerate(chunks, start=1):
        fname = f"chunk-{idx:0{width}d}.src.md"
        (work_dir / fname).write_text(content, encoding="utf-8")
        words, cjk = _block_counts(content)
        first_line = next((ln.strip() for ln in content.splitlines() if ln.strip()), "")[:60]
        manifest_lines.append(f"- `{fname}`: {words} words / {cjk} CJK — {first_line}")
        chunk_meta.append({"index": idx, "file": fname, "words": words, "cjk": cjk, "preview": first_line})

    (work_dir / "chunks.md").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "work_dir": str(work_dir),
                "has_frontmatter": bool(frontmatter),
                "chunk_count": len(chunks),
                "chunks": chunk_meta,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def tail_sentences(text: str, count: int = 3, max_chars: int = 600) -> str:
    """Extract the last `count` prose sentences for lightweight cross-chunk continuity."""
    prose = parse_markdown_structure(text)["prose_text"].strip()
    if not prose:
        return ""
    parts = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+|\n+", prose) if s.strip()]
    snippet = " ".join(parts[-max(1, count):]) if parts else prose
    if len(snippet) > max_chars:
        snippet = "..." + snippet[-max_chars:]
    return snippet


def cmd_next(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    if not work_dir.is_dir():
        print(json.dumps({"ok": False, "error": f"Work directory not found: {work_dir}"}, ensure_ascii=False))
        return 1
    src_items: list[tuple[int, Path]] = []
    for item in work_dir.iterdir():
        if not item.is_file():
            continue
        match = SRC_CHUNK_FILE_RE.match(item.name)
        if match:
            src_items.append((int(match.group(1)), item))
    if not src_items:
        print(json.dumps({"ok": False, "error": "No chunk-NN.src.md files found."}, ensure_ascii=False))
        return 1
    src_items.sort(key=lambda pair: pair[0])

    pending_frontmatter = (work_dir / "frontmatter.md").is_file() and not (work_dir / "frontmatter.t2.md").is_file()
    total = len(src_items)
    done = 0
    next_pos = None
    for pos, (_, src_path) in enumerate(src_items):
        t2_path = work_dir / src_path.name.replace(".src.md", ".t2.md")
        if t2_path.is_file() and t2_path.read_text(encoding="utf-8").strip():
            done += 1
        elif next_pos is None:
            next_pos = pos

    if next_pos is None:
        print(
            json.dumps(
                {
                    "ok": True,
                    "completed": True,
                    "pending_frontmatter": pending_frontmatter,
                    "done": done,
                    "total": total,
                    "remaining": 0,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    idx, src_path = src_items[next_pos]
    t2_name = src_path.name.replace(".src.md", ".t2.md")
    content = src_path.read_text(encoding="utf-8")

    prev_context = None
    if next_pos > 0:
        prev_idx, prev_src_path = src_items[next_pos - 1]
        prev_t2_path = work_dir / prev_src_path.name.replace(".src.md", ".t2.md")
        prev_context = {
            "index": prev_idx,
            "source_tail": tail_sentences(prev_src_path.read_text(encoding="utf-8"), args.context_sentences),
            "translated_tail": (
                tail_sentences(prev_t2_path.read_text(encoding="utf-8"), args.context_sentences)
                if prev_t2_path.is_file()
                else ""
            ),
        }

    glossary_path = Path(args.glossary) if args.glossary else (work_dir / "glossary.md")
    matched_glossary: list[dict] = []
    if glossary_path.is_file():
        for entry in parse_glossary(glossary_path):
            if term_present(entry["source"], content):
                matched_glossary.append(entry)

    print(
        json.dumps(
            {
                "ok": True,
                "completed": False,
                "pending_frontmatter": pending_frontmatter,
                "done": done,
                "total": total,
                "remaining": total - done,
                "index": idx,
                "src_file": src_path.name,
                "t2_file": t2_name,
                "prev_context": prev_context,
                "matched_glossary": matched_glossary,
                "content": content,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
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

    frontmatter_prefix = ""
    frontmatter_source = None
    for candidate in ("frontmatter.t2.md", "frontmatter.md"):
        fm_path = work_dir / candidate
        if fm_path.is_file():
            frontmatter_prefix = fm_path.read_text(encoding="utf-8").strip() + "\n\n"
            frontmatter_source = candidate
            break

    merged = frontmatter_prefix + "\n\n".join(path.read_text(encoding="utf-8").strip() for _, path in chunk_items) + "\n"
    out_path = Path(args.output_file)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(merged, encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "chunks_merged": len(chunk_items),
                "frontmatter_source": frontmatter_source,
                "output_file": str(out_path.resolve()),
            },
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

    p_split = sub.add_parser("split", help="Split Markdown into safe block-boundary chunks.")
    p_split.add_argument("source_file")
    p_split.add_argument("work_dir")
    p_split.add_argument("--max-words", type=int, default=700)
    p_split.add_argument("--max-cjk", type=int, default=1000)
    p_split.set_defaults(func=cmd_split)

    p_next = sub.add_parser("next", help="Get next untranslated chunk with minimal context and matched glossary.")
    p_next.add_argument("work_dir")
    p_next.add_argument("--glossary", default=None, help="Optional glossary path (defaults to <work_dir>/glossary.md)")
    p_next.add_argument("--context-sentences", type=int, default=3)
    p_next.set_defaults(func=cmd_next)

    p_merge = sub.add_parser("merge", help="Merge optional frontmatter and chunk-NN.t2.md files.")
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
