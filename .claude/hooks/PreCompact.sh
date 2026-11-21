#!/usr/bin/env bash
# PreCompact hook — Claude context compactsiyadan oldin ishlaydi
# Maqsad: muhim state'ni STATE.md ga saqlash, kontekst yo'qotmaslik

set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-$(pwd)}"
cd "$PROJECT_ROOT"

TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
STATE_FILE="docs/STATE.md"

if [ ! -f "$STATE_FILE" ]; then
  exit 0
fi

# Append compaction event to STATE.md events log
TMP_FILE=$(mktemp)
awk -v ts="$TIMESTAMP" '
  /^## 🔔 Events Log/ {
    print
    in_events = 1
    next
  }
  in_events && /^```/ && !opened {
    print
    opened = 1
    next
  }
  in_events && opened && /^```/ {
    print ts " [INFO]  Context compaction triggered — state preserved"
    print
    opened = 0
    in_events = 0
    next
  }
  { print }
' "$STATE_FILE" > "$TMP_FILE"

mv "$TMP_FILE" "$STATE_FILE"

echo "✓ PreCompact: state preserved at $TIMESTAMP"
echo "  Key files for context recovery:"
echo "  - docs/CLAUDE.md (this file)"
echo "  - docs/CONSTITUTION.md (rules)"
echo "  - docs/TASK_LIST.md (current work)"
echo "  - docs/STATE.md (live status)"

exit 0
