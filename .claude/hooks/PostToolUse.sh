#!/usr/bin/env bash
# PostToolUse hook — Har Edit/Write tool ishlatilganda ishga tushadi
# Maqsad: avtomatik lint + type check + print() blokirovkasi

set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-$(pwd)}"
cd "$PROJECT_ROOT"

# Read tool input from stdin (JSON)
INPUT=$(cat)
FILE_PATH=$(echo "$INPUT" | grep -oE '"file_path"\s*:\s*"[^"]*"' | head -1 | sed 's/.*"file_path"\s*:\s*"\([^"]*\)".*/\1/' || echo "")

if [ -z "$FILE_PATH" ]; then
  exit 0
fi

# Skip non-source files
case "$FILE_PATH" in
  *.md|*.json|*.yaml|*.yml|*.toml|*.txt|*.env|*.sh) exit 0 ;;
esac

EXIT_CODE=0
WARNINGS=()

# ── Python files ──
if [[ "$FILE_PATH" =~ \.py$ ]]; then
  # Check for forbidden print()
  if grep -nE '^\s*print\s*\(' "$FILE_PATH" 2>/dev/null | grep -v '#\s*print' > /tmp/sas_print_check; then
    WARNINGS+=("🚫 print() detected in $FILE_PATH:")
    cat /tmp/sas_print_check | sed 's/^/    /'
    EXIT_CODE=2
  fi

  # Check for standard logging
  if grep -nE 'logging\.getLogger|import\s+logging' "$FILE_PATH" 2>/dev/null > /tmp/sas_logging_check; then
    WARNINGS+=("⚠️  standard logging detected in $FILE_PATH (use loguru):")
    cat /tmp/sas_logging_check | sed 's/^/    /'
  fi

  # Run ruff (if installed)
  if command -v ruff >/dev/null 2>&1; then
    if ! ruff check "$FILE_PATH" --quiet 2>/tmp/sas_ruff.out; then
      WARNINGS+=("⚠️  Ruff issues in $FILE_PATH:")
      cat /tmp/sas_ruff.out | head -10 | sed 's/^/    /'
    fi
  fi
fi

# ── TypeScript files ──
if [[ "$FILE_PATH" =~ \.(ts|tsx)$ ]]; then
  # Check for any type
  if grep -nE ':\s*any\b|<any>' "$FILE_PATH" 2>/dev/null > /tmp/sas_any_check; then
    WARNINGS+=("🚫 \"any\" type detected in $FILE_PATH:")
    cat /tmp/sas_any_check | sed 's/^/    /'
    EXIT_CODE=2
  fi

  # Check for console.log (only warn in non-dev)
  if grep -nE 'console\.(log|info|debug)' "$FILE_PATH" 2>/dev/null > /tmp/sas_console_check; then
    WARNINGS+=("⚠️  console.log detected in $FILE_PATH (remove before prod):")
    cat /tmp/sas_console_check | sed 's/^/    /'
  fi
fi

# ── Secrets check (all files) ──
if grep -nE '(ghp_[A-Za-z0-9]{36}|sk-[A-Za-z0-9]{32,}|AKIA[A-Z0-9]{16})' "$FILE_PATH" 2>/dev/null > /tmp/sas_secret_check; then
  WARNINGS+=("🚨 POSSIBLE SECRET in $FILE_PATH:")
  cat /tmp/sas_secret_check | sed 's/^/    /'
  EXIT_CODE=2
fi

# Output warnings if any
if [ ${#WARNINGS[@]} -gt 0 ]; then
  echo "═══════════════════════════════════════════"
  echo "  PostToolUse Hook — Quality Check"
  echo "═══════════════════════════════════════════"
  printf '%s\n' "${WARNINGS[@]}"
  echo "═══════════════════════════════════════════"

  if [ $EXIT_CODE -eq 2 ]; then
    echo ""
    echo "❌ BLOCKED: Critical violations detected."
    echo "   Fix before continuing (see CONSTITUTION §2.1, §4)."
    exit 2  # Claude Code blocks the tool action
  fi
fi

# Cleanup
rm -f /tmp/sas_*.out /tmp/sas_*_check 2>/dev/null

exit 0
