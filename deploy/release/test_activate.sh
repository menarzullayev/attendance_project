#!/bin/bash
# Self-test for activate.sh in a throwaway container (never on the server):
#   docker run --rm -v "<repo>/deploy/release:/t:ro" python:3.12 bash /t/test_activate.sh
# Fakes systemd (user units) with a script; uses real uv, runuser and SQLite. Mini releases with no deps.
set -u
pip install -q --root-user-action=ignore uv >/dev/null 2>&1 || { echo "uv install failed"; exit 2; }
useradd -m attendance
A=/home/attendance; H=$A/data
install -d -o attendance "$H/data" "$H/logs/attendance-in" "$A/releases" "$A/releases/v0/apps/backend" "$A/.local/bin"
ln -s $A/releases/v0 $A/attendance-current; chown -h attendance $A/attendance-current  # the release already live
ln -s "$(command -v uv)" $A/.local/bin/uv; ln -s "$(command -v python3)" $A/.local/bin/python3.12
printf 'DB_PATH=data/attendance-in.db\nLOG_DIR=logs/attendance-in\n' > "$H/in.env"
su attendance -c "python3 -c \"import sqlite3; c=sqlite3.connect('$H/data/attendance-in.db'); c.execute('create table alembic_version(version_num text)'); c.execute(\\\"insert into alembic_version values('r1')\\\"); c.execute('create table events(id integer)'); c.commit()\""
touch "$H/logs/attendance-in/app.log"; chown attendance "$H/logs/attendance-in/app.log"

# fake `systemctl --user`: restart "runs" whichever tree the unit points at
cat > /usr/bin/systemctl <<'EOF'
#!/bin/bash
S=/tmp/fake-systemd; mkdir -p $S; [ "$1" = --user ] && shift
A=/home/attendance; H=$A/data; LOG=$H/logs/attendance-in/app.log
tree() { readlink -f $A/attendance-current; }
case $1 in
  daemon-reload) ;;
  stop) echo inactive > $S/state ;;
  restart) echo active > $S/state; echo 0 > $S/nrestarts; T=$(tree); echo "$T" >> $S/started
           if [ -f "$T/BAD" ]; then
               python3 -c "import sqlite3; c=sqlite3.connect('$H/data/attendance-in.db'); c.execute(\"update alembic_version set version_num='r2'\"); c.execute('insert into events values (99)'); c.commit()"
               echo '{"text": "Traceback (most recent call last)"}' >> $LOG
           else echo '{"text": "workers started"}' >> $LOG; fi ;;
  is-active) cat $S/state 2>/dev/null || echo inactive ;;
  show) cat $S/nrestarts 2>/dev/null || echo 0 ;;
esac
EOF
chmod +x /usr/bin/systemctl

mkrel() {  # $1 tag, $2 good|bad -> /tmp/$1.tgz
    local d=/tmp/src-$1; mkdir -p $d/apps/backend
    printf '[project]\nname = "mini"\nversion = "0"\nrequires-python = ">=3.12"\ndependencies = []\n' > $d/apps/backend/pyproject.toml
    (cd $d/apps/backend && uv lock -q)
    printf 'def main():\n    print("runner ok")\n    return 0\n' > $d/apps/backend/runner.py
    printf 'def main():\n    print("verify ok")\n    return 0\n' > $d/apps/backend/verify_fixes.py
    [ "$2" = bad ] && touch $d/BAD
    tar -czf /tmp/$1.tgz -C $d .
}
FAILS=0
check() { if eval "$2"; then echo "  PASS $1"; else echo "  FAIL $1"; FAILS=$((FAILS+1)); fi; }
run() { HEALTH_SECS=20 bash /t/activate.sh "$@" > /tmp/out.txt 2>&1; RC=$?; tail -3 /tmp/out.txt | sed 's/^/    | /'; }
rev() { python3 -c "import sqlite3; print(sqlite3.connect('$H/data/attendance-in.db').execute('select version_num from alembic_version').fetchone()[0])"; }
DROPIN=$A/.config/systemd/user/attendance@.service.d/20-release.conf

echo "1) good v1 over the live v0"; mkrel v1 good; run v1 /tmp/v1.tgz
check "rc 0" '[ $RC = 0 ]'; check "current -> v1" '[ "$(readlink -f $A/attendance-current)" = $A/releases/v1 ]'
check "drop-in installed" '[ -f $DROPIN ] && grep -qF "ExecStart=$A/attendance-current/apps/backend/.venv/bin/python -c \"import sys, runner; sys.exit(runner.main())\"" $DROPIN'
check "drop-in loads telegram.env" 'grep -qx "EnvironmentFile=-$A/.config/attendance/telegram.env" $DROPIN'
check "checkpoint made" '[ -f $A/releases/v1/predeploy-in.db ]'

echo "2) bad v2 with a migration -> rollback to v1, DB restored"; mkrel v2 bad; run v2 /tmp/v2.tgz
check "rc 1" '[ $RC = 1 ]'; check "current back on v1" '[ "$(readlink -f $A/attendance-current)" = $A/releases/v1 ]'
check "alembic restored r1" '[ "$(rev)" = r1 ]'; check "failed DB kept" '[ -f $A/releases/v2/failed-in.db ]'
check "rolled back + healthy" 'grep -q "ROLLED BACK to $A/releases/v1, healthy" /tmp/out.txt'

echo "3) same tag again refused"; run v1 /tmp/v1.tgz; check "rc 1 + exists" '[ $RC = 1 ] && grep -q "already exists" /tmp/out.txt'

echo "4) good v3, v4 -> prune keeps 3 newest"; mkrel v3 good; run v3 /tmp/v3.tgz; sleep 1; mkrel v4 good; run v4 /tmp/v4.tgz
check "rc 0" '[ $RC = 0 ]'; check "current -> v4" '[ "$(readlink -f $A/attendance-current)" = $A/releases/v4 ]'
check "3 releases left" '[ $(ls $A/releases | wc -l) = 3 ]'; check "oldest v1 pruned" '[ ! -e $A/releases/v1 ]'

echo "5) no attendance-current -> refused before touching anything"
L=$(readlink $A/attendance-current); rm $A/attendance-current; N=$(wc -l < /tmp/fake-systemd/started); mkrel v5 good; run v5 /tmp/v5.tgz
check "rc 1 + missing" '[ $RC = 1 ] && grep -q "attendance-current missing" /tmp/out.txt'; check "no restart" '[ $(wc -l < /tmp/fake-systemd/started) = $N ]'
check "nothing unpacked" '[ ! -e $A/releases/v5 ]'
ln -s "$L" $A/attendance-current; chown -h attendance $A/attendance-current

echo "6) broken lock -> aborted before touching production"; mkrel v6 good; sed -i 's/^version = "0"/version = "1"/' /tmp/src-v6/apps/backend/pyproject.toml; tar -czf /tmp/v6.tgz -C /tmp/src-v6 .
N=$(wc -l < /tmp/fake-systemd/started); run v6 /tmp/v6.tgz
check "rc 1, uv sync failed" '[ $RC = 1 ] && grep -q "uv sync failed" /tmp/out.txt'; check "no restart" '[ $(wc -l < /tmp/fake-systemd/started) = $N ]'
check "release removed" '[ ! -e $A/releases/v6 ]'

echo; [ $FAILS = 0 ] && echo "ALL PASSED" || { echo "$FAILS FAILED"; exit 1; }
