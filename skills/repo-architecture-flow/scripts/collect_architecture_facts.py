#!/usr/bin/env python3
"""Collect repository architecture facts for architecture diagram generation.

Cross-platform (Windows / macOS / Linux) using only the Python standard library.
Auto-discovers single-module and multi-module source/config layouts across
Java/Kotlin, Python, TypeScript/JavaScript, and Go, and redacts inline secrets.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from collections import Counter

CODE_EXTENSIONS = {".java", ".kt", ".kts", ".py", ".ts", ".tsx", ".js", ".jsx", ".go"}
CONFIG_EXTENSIONS = {".yml", ".yaml", ".properties", ".toml", ".json", ".ini", ".conf"}
BUILD_FILES = {
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
    "pyproject.toml",
    "requirements.txt",
    "setup.py",
    "package.json",
    "go.mod",
    "Cargo.toml",
}
SKIP_DIRS = {
    ".git",
    ".gradle",
    ".idea",
    ".vscode",
    ".venv",
    "venv",
    "env",
    "build",
    "dist",
    "out",
    "target",
    "node_modules",
    "vendor",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".next",
    ".nuxt",
    "coverage",
}
TEST_DIR_NAMES = {"test", "tests", "__tests__", "testdata", "fixtures"}
TEST_FILE_RE = re.compile(
    r"(?:^test_.*|.*_test\.(?:py|go)|.*\.(?:test|spec)\.[jt]sx?|.*Test(?:s)?\.(?:java|kt))$",
    re.IGNORECASE,
)
SENSITIVE_FILE_RE = re.compile(
    r"(?:^\.env(?:\..+)?$|.*(?:secret|credential|keystore|id_rsa|id_ed25519).*|.*\.(?:pem|key|p12|pfx)$)",
    re.IGNORECASE,
)
ARCH_DIR_KEYWORDS = {
    "interfaces",
    "application",
    "domain",
    "infrastructure",
    "controller",
    "controllers",
    "router",
    "routers",
    "api",
    "service",
    "services",
    "engine",
    "engines",
    "pipeline",
    "pipelines",
    "provider",
    "facade",
    "adapter",
    "adapters",
    "consumer",
    "job",
    "jobs",
    "scheduler",
    "graph",
    "agent",
    "agents",
}

PATTERNS: dict[str, re.Pattern[str]] = {
    "HTTP / RPC Entrypoints": re.compile(
        r"@(?:RestController|RequestMapping|GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping|"
        r"GrpcService|DubboService)\b|"
        r"class\s+\w*(?:Controller|Resource|Endpoint)\b|"
        r"@(?:app|router|bp)\.(?:get|post|put|delete|patch|websocket|route)\b|"
        r"\b(?:FastAPI|APIRouter)\s*\(|"
        r"@(?:Controller|Get|Post|Put|Delete|Patch)\s*\(|"
        r"\b(?:router|app)\.(?:GET|POST|PUT|DELETE|PATCH|Handle|HandleFunc)\s*\(|"
        r"\bRegister\w+Server\s*\("
    ),
    "MQ / Stream / Async Consumers": re.compile(
        r"@(?:KafkaListener|RabbitListener|RocketMQMessageListener|JmsListener|SqsListener|"
        r"EventPattern|MessagePattern)\b|"
        r"class\s+\w*(?:Consumer|Listener)\b|"
        r"@(?:celery\.task|shared_task)\b|"
        r"\b(?:KafkaConsumer|AIOKafkaConsumer|kafka\.NewReader|sarama\.NewConsumer)\b"
    ),
    "Scheduled Jobs & Workflow Graphs": re.compile(
        r"@(?:XxlJob|Scheduled|SchedulerLock)\b|"
        r"class\s+\w*(?:Job|JobHandler|TaskScheduler)\b|"
        r"\b(?:APScheduler|BackgroundScheduler|AsyncIOScheduler|cron\.New|StateGraph|CompiledGraph)\b"
    ),
    "Core Services / Engines / Pipelines": re.compile(
        r"\b(?:class|interface|type)\s+\w*(?:ApplicationService|DomainService|ServiceImpl|"
        r"Engine|Pipeline|Orchestrator|Processor|UseCase|Planner)\b"
    ),
    "Outbound RPC / HTTP / Model Clients": re.compile(
        r"@FeignClient\b|"
        r"\b(?:OkHttpClient|RestTemplate|WebClient|HttpClient|ManagedChannelBuilder|"
        r"httpx\.(?:Async)?Client|aiohttp\.ClientSession|requests\.(?:Session|get|post)|"
        r"OpenAI|AsyncOpenAI|ChatOpenAI|tritonclient)\b"
    ),
    "Persistence & Cache Adapters": re.compile(
        r"\b(?:MongoTemplate|RedisTemplate|StringRedisTemplate|JdbcTemplate|NamedParameterJdbcTemplate|"
        r"EntityManager|SqlSession|PrismaClient|createEngine|create_engine|AsyncSession|"
        r"motor\.motor_asyncio|pymongo\.MongoClient|redis\.Redis|gorm\.DB)\b|"
        r"\b(?:interface|class)\s+\w*(?:Repository|Mapper|Dao)\b"
    ),
}

CONFIG_KEY_RE = re.compile(
    r"\b(?:url|uri|host|port|topic|queue|bootstrap[-_.]?servers?|redis|mongodb|mysql|postgres|"
    r"kafka|rabbitmq|rocketmq|nacos|consul|etcd|feign|grpc|triton|milvus|elasticsearch|opensearch)\b[\"']?\s*[:=]",
    re.IGNORECASE,
)
CREDENTIAL = re.compile(
    r"""(?:password|passwd|pwd|secret|token|authorization|cookie|api[-_.]?key|access[-_.]?key(?:_id)?|private[-_.]?key|\bak|\bsk)["']?\s*[:=]"""
    r"|(?:bearer|basic)\s+\S+|://[^/\s]+@|-----BEGIN .*PRIVATE KEY-----", re.I)
MAX_FILE_BYTES = 1_000_000
META = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "tsconfig.json", "jsconfig.json", "openai.yaml"}
CONFIG = "Config & External Endpoints (Redacted)"


def redact_line(line: str) -> str:
    # A quoted credential may contain separators, escapes or whitespace.
    return "[REDACTED]" if CREDENTIAL.search(line) else line


def collect(root, source, resources, include_tests, limit):
    stats = Counter()
    sections = {name: [] for name in ["Top-Level Structure", "Detected Build Modules",
                                      "Architecture & Package Directories", *PATTERNS, CONFIG]}
    truncated = Counter()

    def add(section, value, cap=limit):
        if len(sections[section]) < cap:
            sections[section].append(value)
        else:
            truncated[section] += 1

    def unreadable(_):
        stats["unreadable"] += 1

    for dirname, dirs, names in os.walk(root, onerror=unreadable):
        base = Path(dirname)
        before = len(dirs)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".git")
                         and (include_tests or d.lower() not in TEST_DIR_NAMES)
                         and not (base / d).is_symlink())
        stats["skipped_dirs"] += before - len(dirs)
        relative = base.relative_to(root).as_posix()
        if base == root:
            for name in dirs:
                add("Top-Level Structure", name + "/")
            for name in sorted(names):
                if name in BUILD_FILES or name.startswith(("README", "AGENTS", "CLAUDE", "Makefile", "Dockerfile", "docker-compose")):
                    add("Top-Level Structure", name)
        modules = sorted(BUILD_FILES.intersection(names))
        if modules:
            add("Detected Build Modules", f"{relative} ({', '.join(modules)})", 60)
        in_source = base == source or source in base.parents
        in_config = base == resources or resources in base.parents
        if in_source and base != root and (base.name.lower() in ARCH_DIR_KEYWORDS or
                base.parent.name.lower() in {"interfaces", "application", "domain", "infrastructure"}):
            add("Architecture & Package Directories", relative, 120)

        for name in sorted(names):
            file = base / name
            if SENSITIVE_FILE_RE.match(name):
                stats["sensitive_files"] += 1
                continue
            if not include_tests and TEST_FILE_RE.match(name):
                stats["test_files"] += 1
                continue
            code = in_source and file.suffix.lower() in CODE_EXTENSIONS
            config = in_config and file.suffix.lower() in CONFIG_EXTENSIONS and name not in META
            if not (code or config):
                stats["out_of_scope"] += 1
                continue
            try:
                if file.is_symlink() or not file.is_file() or file.stat().st_size > MAX_FILE_BYTES:
                    stats["large_or_special"] += 1
                    continue
                data = file.read_bytes()
            except OSError as exc:
                unreadable(exc)
                continue
            for encoding in ("utf-8-sig", "gb18030", "latin-1"):
                try:
                    content = data.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            stats["files_read"] += 1
            rules = PATTERNS if code else {CONFIG: CONFIG_KEY_RE}
            for index, line in enumerate(content.splitlines(), 1):
                line = line.strip()
                if not line or line.startswith(("//", "#", "/*", "*", "<!--")):
                    continue
                for title, rule in rules.items():
                    match = rule.search(line)
                    if not match:
                        continue
                    hint = match.group().startswith(("class ", "interface ", "type "))
                    kind = "config" if config else ("name" if hint else "syntax")
                    snippet = redact_line(line)
                    if len(snippet) > 160:
                        snippet = snippet[:157] + "..."
                    add(title, {"path": file.relative_to(root).as_posix(), "line": index,
                                "kind": kind, "snippet": snippet})
    return {"source": source.relative_to(root).as_posix(), "resources": resources.relative_to(root).as_posix(),
            "stats": stats, "truncated": truncated, "sections": sections}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect architecture facts from a repository.")
    parser.add_argument("--root", default=".", help="Repository root. Defaults to current directory.")
    parser.add_argument(
        "--source-root",
        default=None,
        help="Optional source directory relative to --root. Defaults to scanning the whole repository.",
    )
    parser.add_argument(
        "--java-root",
        default=None,
        help="Legacy alias for --source-root (optional).",
    )
    parser.add_argument(
        "--resources-root",
        default=None,
        help="Optional config/resources directory relative to --root. Defaults to scanning the whole repository.",
    )
    parser.add_argument(
        "--include-tests",
        action="store_true",
        help="Include test directories and test files in pattern scans.",
    )
    parser.add_argument(
        "--max-items",
        type=int,
        default=60,
        help="Maximum matches printed per section (default: 60).",
    )
    parser.add_argument("--json", action="store_true", help="Emit structured evidence and coverage")
    args = parser.parse_args()
    if args.max_items < 1:
        parser.error("--max-items must be positive")
    return args


def main():
    args = parse_args()
    root = Path(args.root).resolve()
    source = (root / (args.source_root or args.java_root or ".")).resolve()
    resources = (root / (args.resources_root or ".")).resolve()
    for path in (root, source, resources):
        if not path.is_dir() or (path != root and root not in path.parents):
            raise SystemExit(f"Expected a directory within the repository: {path}")
    result = collect(root, source, resources, args.include_tests, args.max_items)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print("# Architecture Scan Facts")
    print(f"Source: {result['source']} | Resources: {result['resources']}")
    print("Scan counts:", json.dumps(result["stats"]))
    for title, items in result["sections"].items():
        print(f"\n## {title}")
        if not items:
            print("- none found")
        for item in items:
            if isinstance(item, str):
                print("-", item)
            else:
                print(f"- {item['path']}:{item['line']} [{item['kind']}] {item['snippet']}")
        if title in result["truncated"]:
            print(f"- truncated: {result['truncated'][title]} more")


if __name__ == "__main__":
    main()
