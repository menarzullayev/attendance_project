#!/usr/bin/env bash
# SessionStart hook — Claude Code yangi sessiya boshlaganda ishlaydi
# Maqsad: loyiha context'ni avtomatik yuklash, holatni ko'rsatish

set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-$(pwd)}"
cd "$PROJECT_ROOT"

# ANSI colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo "════════════════════════════════════════════════════════════"
echo "  🚀 Sammu Attendance System (Attendance) — Claude Session Started"
echo "════════════════════════════════════════════════════════════"
echo ""

# ── Git status ──
echo -e "${BLUE}▎ Git Status${NC}"
if git rev-parse --git-dir > /dev/null 2>&1; then
  BRANCH=$(git branch --show-current 2>/dev/null || echo "detached")
  CHANGES=$(git status --porcelain 2>/dev/null | wc -l)
  LAST_COMMIT=$(git log -1 --pretty=format:"%h %s (%cr)" 2>/dev/null || echo "no commits")

  echo "  Branch: $BRANCH"
  echo "  Uncommitted changes: $CHANGES files"
  echo "  Last commit: $LAST_COMMIT"
else
  echo -e "  ${YELLOW}⚠ Not a git repo yet${NC} — initialize before push"
fi
echo ""

# ── TASK_LIST status ──
if [ -f "docs/TASK_LIST.md" ]; then
  echo -e "${BLUE}▎ Task Status${NC}"
  TODO_COUNT=$(grep -c "⬜" docs/TASK_LIST.md 2>/dev/null || echo 0)
  PROGRESS_COUNT=$(grep -c "🟡" docs/TASK_LIST.md 2>/dev/null || echo 0)
  REVIEW_COUNT=$(grep -c "🔵" docs/TASK_LIST.md 2>/dev/null || echo 0)
  DONE_COUNT=$(grep -c "✅" docs/TASK_LIST.md 2>/dev/null || echo 0)
  BLOCKED_COUNT=$(grep -c "🔴" docs/TASK_LIST.md 2>/dev/null || echo 0)

  echo "  ⬜ TO DO:        $TODO_COUNT"
  echo "  🟡 IN PROGRESS:  $PROGRESS_COUNT"
  echo "  🔵 IN REVIEW:    $REVIEW_COUNT"
  echo "  ✅ DONE:         $DONE_COUNT"
  if [ "$BLOCKED_COUNT" -gt 0 ]; then
    echo -e "  ${YELLOW}🔴 BLOCKED:      $BLOCKED_COUNT${NC}"
  fi
fi
echo ""

# ── Environment ──
echo -e "${BLUE}▎ Environment${NC}"
if [ -f ".env" ]; then
  ENV=$(grep -E "^ENVIRONMENT=" .env 2>/dev/null | cut -d= -f2 || echo "unknown")
  echo "  Active: $ENV"
else
  echo -e "  ${YELLOW}⚠ .env file missing — run: cp config/dev.env .env${NC}"
fi
echo ""

# ── Critical files check ──
echo -e "${BLUE}▎ Critical Documents${NC}"
for doc in CONSTITUTION.md STACK.md TASK_LIST.md STATE.md AGENTS.md; do
  if [ -f "docs/$doc" ]; then
    echo -e "  ${GREEN}✓${NC} docs/$doc"
  else
    echo -e "  ${YELLOW}✗${NC} docs/$doc (MISSING)"
  fi
done
echo ""

# ── Recent STATE.md events ──
if [ -f "docs/STATE.md" ]; then
  echo -e "${BLUE}▎ Recent Events (last 3)${NC}"
  grep -E "^\d{4}-\d{2}-\d{2}T" docs/STATE.md 2>/dev/null | tail -3 | sed 's/^/  /'
  echo ""
fi

echo -e "${GREEN}► READY${NC} — Read CLAUDE.md first, then proceed."
echo "════════════════════════════════════════════════════════════"

exit 0
