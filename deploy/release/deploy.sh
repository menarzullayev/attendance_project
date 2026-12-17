#!/bin/bash
# Deploy a release tag to the faceid server (decision 0001.A11 / 0002.B5). Run from a clone of this repo:
#   bash deploy/release/deploy.sh <tag> [--host <ssh-host>]
# Gate: the tag's commit must have a green "CI Status" check on GitHub, and CI must have attached the
# compiled release (attendance-<tag>-compiled.tgz, ADR-016) to the tag's GitHub release: only compiled
# code goes to the server, never the .py source (decision 0008). The server side
# (activate.sh) builds the venv from apps/backend/uv.lock (uv sync --locked), checkpoints the DB, switches the
# symlink, health-checks and rolls back automatically on failure.
set -u -o pipefail
TAG=${1:?usage: deploy.sh <tag> [--host <ssh-host>]}; shift
HOST=ai
while [ $# -gt 0 ]; do
    case $1 in --host) HOST=$2; shift ;; *) echo "unknown arg $1"; exit 2 ;; esac
    shift
done
REPO=menarzullayev/attendance_project
T0=$(date +%s)
step() { echo "[$1/4] $2  (elapsed $(( $(date +%s)-T0 ))s)"; }

step 1 "tag $TAG and CI gate"
SHA=$(git rev-parse -q --verify "refs/tags/$TAG^{commit}") || { echo "tag $TAG not found locally (git fetch --tags)"; exit 1; }
[ "$(git ls-remote origin "refs/tags/$TAG^{}" "refs/tags/$TAG" | head -1 | cut -f1)" != "" ] || { echo "tag $TAG is not pushed"; exit 1; }
CI=$(gh api "repos/$REPO/commits/$SHA/check-runs?check_name=CI%20Status" --jq '.check_runs[0].conclusion // "missing"')
[ "$CI" = success ] || { echo "CI Status for $SHA is '$CI': refusing to deploy"; exit 1; }
echo "    $TAG = ${SHA:0:7}, CI Status success"

step 2 "download the compiled release built by CI"
DL=$(mktemp -d); TB=$DL/attendance-$TAG-compiled.tgz
gh release download "$TAG" -R "$REPO" -D "$DL" -p "attendance-$TAG-compiled.tgz*" \
    || { echo "no compiled release for $TAG yet (CI job 'Compiled release'): refusing to deploy"; exit 1; }
(cd "$DL" && sha256sum -c --quiet "attendance-$TAG-compiled.tgz.sha256") || { echo "checksum mismatch: refusing to deploy"; exit 1; }
echo "    $(du -h "$TB" | cut -f1) $TB, sha256 ok"

step 3 "upload to $HOST"
# Unpredictable dir created atomically: a fixed /tmp name let another local user race in and swap
# the script that root runs below (RPT-3 S6). 755 so the app user can read the tarball, not write.
REMOTE=$(ssh -o BatchMode=yes "$HOST" 'd=$(mktemp -d /tmp/attendance-deploy.XXXXXXXXXX) && chmod 755 "$d" && echo "$d"') || exit 1
case $REMOTE in /tmp/attendance-deploy.??????????) ;; *) echo "bad remote dir: $REMOTE"; exit 1 ;; esac
scp -q "$TB" "$HOST:$REMOTE/release.tgz" || exit 1

step 4 "activate on $HOST (build venv, checkpoint, switch, health check, auto-rollback)"
ssh -o BatchMode=yes "$HOST" "cd $REMOTE && tar -xzf release.tgz deploy/release/activate.sh && chmod 644 release.tgz && sudo bash deploy/release/activate.sh '$TAG' $REMOTE/release.tgz; rc=\$?; rm -rf $REMOTE; exit \$rc"
rc=$?
rm -rf "$(dirname "$TB")"
echo "deploy.sh finished rc=$rc (elapsed $(( $(date +%s)-T0 ))s)"
exit $rc
