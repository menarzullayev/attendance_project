#!/bin/bash
# Server side of deploy-dashboard.sh, run as the app user: activate-dashboard.sh <unpacked-dir> <tag>
# Prints only status codes: no names, photos or secrets.
set -u -o pipefail
SRC=${1:?unpacked dir}/apps/dashboard; TAG=${2:?tag}
D=$HOME/dashboard
BK=$D/backup-$(date +%Y%m%d-%H%M%S)
die() { echo "ABORT: $*" >&2; exit 1; }
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

SO=$(ls "$SRC"/app.cpython-312-*.so 2>/dev/null) || die "no compiled app in the release"
[ -d "$D/static" ] || die "$D/static missing"
mkdir -p "$BK" && cp -a "$D/static" "$BK/" || die "backup failed"
for f in "$D"/app.py "$D"/app.cpython-312-*.so; do [ -f "$f" ] && cp -a "$f" "$BK/"; done
echo "    backup: $BK"

install_new() {
    rm -f "$D"/app.cpython-312-*.so && install -m 644 "$SO" "$D/" && cp -r "$SRC/static/." "$D/static/" \
        && rm -rf "$D/app.py" "$D/__pycache__"
}
check() {  # login page up, API closed without login, open with it
    local i; for i in $(seq 1 20); do sleep 1; [ "$(code http://127.0.0.1:8080/)" = 200 ] && break; done
    [ "$(systemctl --user is-active attendance-dashboard)" = active ] || { echo "    not active"; return 1; }
    [ "$(code http://127.0.0.1:8080/)" = 200 ] || { echo "    / not 200"; return 1; }
    [ "$(code http://127.0.0.1:8080/api/days)" = 401 ] || { echo "    /api/days without login not 401"; return 1; }
    [ "$(set -a; . "$D/dashboard.env"; code -u "${DASH_USER:-review}:${DASH_PASS:-}" http://127.0.0.1:8080/api/days)" = 200 ] \
        || { echo "    /api/days with login not 200"; return 1; }
    echo "    / 200, /api/days 401 without login, 200 with login"
}

install_new || die "install failed (backup in $BK)"
systemctl --user restart attendance-dashboard
if check; then
    PID=$(systemctl --user show -p MainPID --value attendance-dashboard)
    grep -q "app.cpython-312" "/proc/$PID/maps" 2>/dev/null || echo "    warning: the running dashboard has not loaded the compiled app"
    echo "DASHBOARD $TAG active (compiled)"; exit 0
fi
echo "CHECK FAILED -> restoring $BK"
rm -f "$D"/app.cpython-312-*.so; cp -a "$BK"/app* "$D/" 2>/dev/null; rm -rf "$D/static" && cp -a "$BK/static" "$D/"
systemctl --user restart attendance-dashboard
if check; then echo "RESTORED previous dashboard, healthy"; else echo "RESTORE UNHEALTHY: manual action needed"; fi
exit 1
