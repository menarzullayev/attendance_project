#!/usr/bin/env bash
# Post-build sanity checks for attendance-server onefile binary.
# Usage: bash scripts/verify_binary_contents.sh [path/to/attendance-server]

set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${1:-$ROOT/dist/binary/attendance-server}"

if [[ ! -f "$BIN" ]]; then
  echo "FAIL: binary not found: $BIN"
  exit 1
fi

echo "=== Binary bundle audit ==="
ls -lh "$BIN"
echo ""

FAIL=0
check_absent() {
  local pattern="$1"
  local label="$2"
  if strings "$BIN" | grep -q "$pattern"; then
    echo "WARN: found $label ($pattern)"
    FAIL=1
  else
    echo "OK:   absent $label"
  fi
}

# numpy.testing module is required by scipy; bulk test suite is not.
check_absent "numpy/tests/test_" "numpy test suite files"
check_absent "alembic/testing" "alembic.testing"
check_absent "aiosqlite/tests" "aiosqlite.tests"
check_absent "matplotlib/testing" "matplotlib.testing"
check_absent "onnxruntime/transformers" "onnxruntime.transformers"
check_absent "IStorageBackend" "dead IStorageBackend import"
check_absent "infrastructure.storage" "dead infrastructure.storage"

echo ""
if [[ "$FAIL" -eq 0 ]]; then
  echo "PASS: no known bloat/dead-import markers in binary"
else
  echo "FAIL: binary contains bloat or dead-import markers (see WARN above)"
  exit 1
fi
