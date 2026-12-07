#!/bin/bash
# Deploy a release tag to the faceid server (decision 0001.A11 / 0002.B5). Run from a clone of this repo:
#   bash deploy/release/deploy.sh <tag> [--first] [--host <ssh-host>]
# Gate: the tag's commit must have a green "CI Status" check on GitHub. The server side
# (activate.sh) builds the venv from apps/backend/uv.lock (uv sync --locked), checkpoints the DB, switches the
# symlink, health-checks and rolls back automatically on failure.
set -u -o pipefail
TAG=${1:?usage: deploy.sh <tag> [--first] [--host <ssh-host>]}; shift
FIRST=""; HOST=ai
while [ $# -gt 0 ]; do
    case $1 in --first) FIRST=--first ;; --host) HOST=$2; shift ;; *) echo "unknown arg $1"; exit 2 ;; esac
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

step 2 "archive apps/backend + deploy/release"
TB=$(mktemp -d)/attendance-$TAG.tgz
git archive --format=tar.gz -o "$TB" "$TAG" apps/backend deploy/release || exit 1
echo "    $(du -h "$TB" | cut -f1) $TB"

step 3 "upload to $HOST"
REMOTE=/tmp/attendance-deploy-$TAG
ssh -o BatchMode=yes "$HOST" "rm -rf $REMOTE && mkdir -p $REMOTE" && scp -q "$TB" "$HOST:$REMOTE/release.tgz" || exit 1

step 4 "activate on $HOST (build venv, checkpoint, switch, health check, auto-rollback)"
ssh -o BatchMode=yes "$HOST" "cd $REMOTE && tar -xzf release.tgz deploy/release/activate.sh && chmod 644 release.tgz && sudo bash deploy/release/activate.sh '$TAG' $REMOTE/release.tgz $FIRST; rc=\$?; rm -rf $REMOTE; exit \$rc"
rc=$?
rm -rf "$(dirname "$TB")"
echo "deploy.sh finished rc=$rc (elapsed $(( $(date +%s)-T0 ))s)"
exit $rc
