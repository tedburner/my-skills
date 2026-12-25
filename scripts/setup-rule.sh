#!/usr/bin/env bash
# Idempotently install a my-skills rule into Claude Code, Antigravity, or Codex.
#
# Usage:
#   scripts/setup-rule.sh <rule-name> [claude-code|antigravity|codex]
#
# Examples:
#   scripts/setup-rule.sh anti-patterns claude-code
#   scripts/setup-rule.sh my-skills-routing antigravity
#   scripts/setup-rule.sh anti-patterns codex
set -euo pipefail

RULE="${1:-}"
TARGET="${2:-claude-code}"
MY_SKILLS_REF="${MY_SKILLS_REF:-main}"
REPO_RAW="https://raw.githubusercontent.com/tedburner/my-skills/${MY_SKILLS_REF}/rules/${RULE}.md"

if [ -z "$RULE" ]; then
  echo "Usage: setup-rule.sh <rule-name> [claude-code|antigravity|codex]" >&2
  exit 1
fi

case "$RULE" in
  *[!a-z0-9-]* | -* | *- | "")
    echo "Error: rule-name must match [a-z0-9][a-z0-9-]*[a-z0-9]." >&2
    exit 1
    ;;
esac

case "$TARGET" in
  claude-code|antigravity|codex) ;;
  *)
    echo "Error: target must be one of claude-code, antigravity, codex." >&2
    exit 1
    ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCAL_RULE="${SCRIPT_DIR}/../rules/${RULE}.md"

STAGED="$(mktemp -t my-skills-rule.XXXXXX)"
cleanup() {
  rm -f "$STAGED"
}
trap cleanup EXIT

if [ -f "$LOCAL_RULE" ]; then
  cp "$LOCAL_RULE" "$STAGED"
else
  if ! command -v curl >/dev/null 2>&1; then
    echo "Error: curl is required when installing outside a local checkout." >&2
    exit 1
  fi
  if ! curl -fsSL "$REPO_RAW" -o "$STAGED"; then
    echo "Error: failed to fetch $REPO_RAW; existing rules left untouched." >&2
    exit 1
  fi
fi

install_file_rule() {
  local dest="$1"
  mkdir -p "$(dirname "$dest")"
  local tmp="${dest}.tmp.$$"
  cp "$STAGED" "$tmp"
  mv "$tmp" "$dest"
  echo "[OK] Installed rule '${RULE}' -> ${dest}"
}

install_codex_block() {
  local dest="${HOME}/.codex/AGENTS.md"
  mkdir -p "$(dirname "$dest")"
  [ -f "$dest" ] || : > "$dest"

  local start_marker="<!-- my-skills:rule:${RULE}:start -->"
  local end_marker="<!-- my-skills:rule:${RULE}:end -->"
  local tmp="${dest}.tmp.$$"

  awk -v s="$start_marker" -v e="$end_marker" '
    $0 == s { skip = 1; next }
    $0 == e { skip = 0; next }
    !skip { print }
  ' "$dest" > "$tmp"

  {
    [ -s "$tmp" ] && printf '\n'
    printf '%s\n' "$start_marker"
    cat "$STAGED"
    printf '\n%s\n' "$end_marker"
  } >> "$tmp"

  mv "$tmp" "$dest"
  echo "[OK] Updated marked block '${RULE}' in ${dest}"
}

case "$TARGET" in
  claude-code) install_file_rule "${HOME}/.claude/rules/${RULE}.md" ;;
  antigravity) install_file_rule "${HOME}/.gemini/config/rules/${RULE}.md" ;;
  codex) install_codex_block ;;
esac
