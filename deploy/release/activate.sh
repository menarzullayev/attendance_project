#!/bin/bash
# Server side of a release deploy (decision 0001.A11 / 0002.B5). Run as root (sudo) on the faceid box:
#   activate.sh <tag> <release-tarball>
# Steps: unpack -> venv (uv sync --locked) -> preflight -> DB checkpoint -> switch symlink -> restart
#        -> health check -> on failure: automatic rollback (previous release, DB restored if a migration ran).
# Needs an existing /home/attendance/attendance-current release (the one-time --first move from the
# legacy attendance-source tree was done 2026-12-08 and that tree is gone).
set -u -o pipefail
TAG=${1:?tag}; TARBALL=${2:?tarball}
APP_USER=attendance
AH=/home/$APP_USER
RELEASES=$AH/releases
CURRENT=$AH/attendance-current
HOME_DIR=$AH/data
INSTANCES=(in)
UNIT_DIR=$AH/.config/systemd/user
DROPIN_NAME=20-release.conf
HEALTH_SECS=${HEALTH_SECS:-120}
KEEP_RELEASES=3
R=$RELEASES/$TAG
T0=$(date +%s)
STEP=0; NSTEPS=8
step() { STEP=$((STEP+1)); echo "[$STEP/$NSTEPS] $*  (elapsed $(( $(date +%s)-T0 ))s)"; }
die() { echo "ABORT: $*" >&2; exit 1; }
as_app() { runuser -u "$APP_USER" -- env HOME="$AH" PATH="$AH/.local/bin:/usr/bin:/bin" "$@"; }
uctl() { as_app env XDG_RUNTIME_DIR=/run/user/$(id -u $APP_USER) systemctl --user "$@"; }
db_of() { local p; p=$(grep -hE '^DB_PATH=' "$HOME_DIR/$1.env" | cut -d= -f2-); [[ $p = /* ]] && echo "$p" || echo "$HOME_DIR/$p"; }
alembic_rev() { as_app python3.12 -c "import sqlite3,sys; c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True); print(','.join(r[0] for r in c.execute('select version_num from alembic_version')))" "$1" 2>/dev/null || echo none; }
log_of() { local p; p=$(grep -hE '^LOG_DIR=' "$HOME_DIR/$1.env" | cut -d= -f2-); [[ $p = /* ]] && echo "$p/app.log" || echo "$HOME_DIR/$p/app.log"; }

[ "$(id -u)" = 0 ] || die "run as root"
[ -f "$TARBALL" ] || die "tarball $TARBALL not found"
[ -e "$R" ] && die "release $R already exists (tags are immutable; make a new tag)"
[ -L "$CURRENT" ] || die "$CURRENT missing: no release to deploy over or roll back to"
PREV=$(readlink -f "$CURRENT")
echo "deploy $TAG; previous: $PREV"

step "unpack $TARBALL -> $R"
as_app mkdir -p "$RELEASES" "$R" && as_app tar -xzf "$TARBALL" -C "$R" || die "unpack failed"

# --no-install-project: a compiled release has no source for hatchling to build; PYTHONPATH finds our modules
step "venv: uv sync --locked --no-dev --no-install-project (apps/backend/uv.lock)"
( cd "$R/apps/backend" && as_app uv sync --locked --no-dev --no-install-project --python 3.12 -q ) || { rm -rf "$R"; die "uv sync failed, release removed, production untouched"; }
PY=$R/apps/backend/.venv/bin/python

# Entry points are called through main(): `python -m` cannot run a compiled (.so) module, this works for both.
step "preflight: import runner + verify_fixes (temp home, no production data)"
( cd "$R/apps/backend" && as_app env PYTHONPATH=. "$PY" -c "import runner" ) || { rm -rf "$R"; die "import failed, release removed"; }
( cd "$R/apps/backend" && as_app env PYTHONPATH=. "$PY" -c "import sys, verify_fixes; sys.exit(verify_fixes.main())" >"$R/verify_fixes.log" 2>&1 ) \
    || { tail -5 "$R/verify_fixes.log"; rm -rf "$R"; die "verify_fixes failed, release removed"; }

step "DB checkpoint (online sqlite backup) + record alembic revision"
declare -A REV_BEFORE
for i in "${INSTANCES[@]}"; do
    DB=$(db_of "$i"); REV_BEFORE[$i]=$(alembic_rev "$DB")
    as_app python3.12 -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()" "$DB" "$R/predeploy-$i.db" \
        || die "checkpoint of $DB failed, production untouched"
    echo "    $i: $DB -> $R/predeploy-$i.db ($(du -h "$R/predeploy-$i.db" | cut -f1)), alembic ${REV_BEFORE[$i]}"
done

switch_to() {  # $1 = release dir
    as_app ln -sfn "$1" "$CURRENT.tmp" && as_app mv -T "$CURRENT.tmp" "$CURRENT"
    # rewritten on every switch so it always matches this script
    as_app mkdir -p "$UNIT_DIR/attendance@.service.d"
    B=$CURRENT/apps/backend; S=$B/.venv/lib/python3.12/site-packages/nvidia
    # CUDA 13 wheels share nvidia/cu13/lib; CUDA 12 ones had a dir each. Both, so rollbacks keep the GPU.
    LD=$(printf "$S/%s/lib:" cu13 cudnn cublas cufft curand cuda_nvrtc cuda_runtime nvjitlink cusparse); LD=${LD%:}
    as_app tee "$UNIT_DIR/attendance@.service.d/$DROPIN_NAME" >/dev/null <<EOF
# Installed by deploy/release/activate.sh: run the release behind the attendance-current symlink.
[Service]
WorkingDirectory=$B
Environment=PYTHONPATH=$B
Environment=LD_LIBRARY_PATH=$LD
# Telegram alerts (0001.A9): token and admin ids, file kept 600 by the owner; optional
EnvironmentFile=-$AH/.config/attendance/telegram.env
ExecStart=
ExecStart=$B/.venv/bin/python -c "import sys, runner; sys.exit(runner.main())"
EOF
    uctl daemon-reload
}

log_marks() { for i in "${INSTANCES[@]}"; do echo "$i=$(wc -l < "$(log_of "$i")")"; done; }

healthy() {  # $1 = "inst=line ..." marks. Every instance active HEALTH_SECS, no extra restarts, startup logged, no Traceback
    local marks=$1 i n m
    declare -A N0
    for i in "${INSTANCES[@]}"; do N0[$i]=$(uctl show "attendance@$i" -p NRestarts --value); done
    for ((s=0; s<HEALTH_SECS; s+=10)); do
        sleep 10
        for i in "${INSTANCES[@]}"; do
            [ "$(uctl is-active "attendance@$i")" = active ] || { echo "    $i not active"; return 1; }
            n=$(uctl show "attendance@$i" -p NRestarts --value)
            [ "$n" = "${N0[$i]}" ] || { echo "    $i restarted ($n)"; return 1; }
        done
        echo "    health $((s+10))/${HEALTH_SECS}s ok"
    done
    for i in "${INSTANCES[@]}"; do
        L=$(log_of "$i"); m=$(tr ' ' '
' <<<"$marks" | sed -n "s/^$i=//p")
        [ "$(wc -l < "$L")" -ge "${m:-0}" ] || m=0  # log rotated meanwhile: read it whole
        NEW=$(tail -n +"$((m+1))" "$L")  # app.log is JSON lines; lines after the restart mark
        grep -q "workers started" <<<"$NEW" || { echo "    $i: no 'workers started' after restart"; return 1; }
        grep -q "Traceback" <<<"$NEW" && { echo "    $i: Traceback in app.log after restart"; return 1; }
    done
    return 0
}

restart_all() {
    for i in "${INSTANCES[@]}"; do
        uctl restart "attendance@$i"
        # the Telegram bot (attendance-bot@) runs the same release; best effort, never fails a deploy
        if [ "$(uctl is-enabled "attendance-bot@$i" 2>/dev/null)" = enabled ]; then
            uctl restart "attendance-bot@$i" || echo "    warning: attendance-bot@$i restart failed"
        fi
    done
}

step "switch $CURRENT -> $R"
switch_to "$R"

step "restart workers"
MARKS=$(log_marks); restart_all

step "health check (${HEALTH_SECS}s)"
if healthy "$MARKS"; then
    step "prune releases (keep $KEEP_RELEASES newest)"
    ls -1dt "$RELEASES"/*/ | tail -n +$((KEEP_RELEASES+1)) | grep -v "^$(readlink -f "$CURRENT")/\?$" | while read -r old; do rm -rf "$old"; echo "    removed $old"; done
    echo "DEPLOYED $TAG (elapsed $(( $(date +%s)-T0 ))s)"
    exit 0
fi

echo "HEALTH FAILED -> automatic rollback to $PREV"
for i in "${INSTANCES[@]}"; do uctl stop "attendance@$i"; done
for i in "${INSTANCES[@]}"; do
    DB=$(db_of "$i"); AFTER=$(alembic_rev "$DB")
    if [ "$AFTER" != "${REV_BEFORE[$i]}" ]; then
        echo "    $i: alembic ${REV_BEFORE[$i]} -> $AFTER: restoring $R/predeploy-$i.db (rows written by the failed release are lost; copy kept as failed-$i.db)"
        as_app cp "$DB" "$R/failed-$i.db"
        rm -f "$DB-wal" "$DB-shm"
        as_app cp "$R/predeploy-$i.db" "$DB"
    fi
done
switch_to "$PREV"
MARKS=$(log_marks); restart_all
if healthy "$MARKS"; then echo "ROLLED BACK to $PREV, healthy. Release $R kept for diagnosis."; else echo "ROLLBACK UNHEALTHY: manual action needed"; fi
exit 1
