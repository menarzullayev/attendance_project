#!/usr/bin/env bash
# SubagentStop hook — Sub-agent vazifasini tugatib qaytganda ishlaydi
# Maqsad: STATE.md ga sub-agent natijasi yozish, audit trail

set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-$(pwd)}"
cd "$PROJECT_ROOT"

# Read hook input
INPUT=$(cat 2>/dev/null || echo "{}")

TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
SUBAGENT=$(echo "$INPUT" | grep -oE '"subagent_type"\s*:\s*"[^"]*"' | sed 's/.*"\([^"]*\)"$/\1/' || echo "unknown")
DESCRIPTION=$(echo "$INPUT" | grep -oE '"description"\s*:\s*"[^"]*"' | sed 's/.*"\([^"]*\)"$/\1/' || echo "")

STATE_FILE="docs/STATE.md"

if [ ! -f "$STATE_FILE" ]; then
  exit 0
fi

EVENT="$TIMESTAMP [INFO]  Subagent '$SUBAGENT' returned: $DESCRIPTION"

# Append to events log inside the ```...``` block
TMP_FILE=$(mktemp)
awk -v event="$EVENT" '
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
    print event
    print
    opened = 0
    in_events = 0
    next
  }
  { print }
' "$STATE_FILE" > "$TMP_FILE"

mv "$TMP_FILE" "$STATE_FILE"

echo "✓ SubagentStop logged: $SUBAGENT"

exit 0
