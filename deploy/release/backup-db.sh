#!/bin/bash
# Daily consistent backup of the attendance SQLite DB (online sqlite backup API, safe while the runner writes).
#   backup-db.sh [env-file]      default env: $ATTENDANCE_HOME/in.env
# Output: $BACKUP_DIR/attendance-in-YYYYMMDD-HHMMSS.db.gz (default ~/backups/db), integrity-checked, 14 newest kept.
# Off-host copy is NOT done here (separate owner decision, RPT-2 E06).
set -eu -o pipefail
AH=${ATTENDANCE_HOME:-$HOME/attendance-university-2026-06-12}
ENVF=${1:-$AH/in.env}
BACKUP_DIR=${BACKUP_DIR:-$HOME/backups/db}
KEEP=${KEEP:-14}
DB=$(grep -hE '^DB_PATH=' "$ENVF" | cut -d= -f2-)
[[ $DB = /* ]] || DB=$AH/$DB
[ -f "$DB" ] || { echo "DB not found: $DB" >&2; exit 1; }
mkdir -p "$BACKUP_DIR"
OUT=$BACKUP_DIR/attendance-in-$(date +%Y%m%d-%H%M%S).db
python3 -I - "$DB" "$OUT" <<'PY'
import sqlite3, sys
s = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True); d = sqlite3.connect(sys.argv[2])
s.backup(d)
ok = d.execute("pragma integrity_check").fetchone()[0]
d.close(); s.close()
if ok != "ok":
    sys.exit(f"integrity_check failed: {ok}")
PY
gzip -f "$OUT"
ls -1t "$BACKUP_DIR"/attendance-in-*.db.gz | tail -n +$((KEEP+1)) | xargs -r rm -f
echo "backup ok: $OUT.gz ($(du -h "$OUT.gz" | cut -f1)), kept newest $KEEP"
