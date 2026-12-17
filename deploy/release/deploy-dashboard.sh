#!/bin/bash
# Deploy the review dashboard (~/dashboard on the faceid server) from a tag's compiled release (ADR-016).
#   bash deploy/release/deploy-dashboard.sh <tag> [--host <ssh-host>]
# Same gate as deploy.sh: green "CI Status" and the CI-built attendance-<tag>-compiled.tgz. The server side
# (activate-dashboard.sh, run as the app user) backs up, installs app.<abi>.so + static, removes app.py,
# restarts attendance-dashboard, checks it and restores the backup if the check fails.
set -u -o pipefail
TAG=${1:?usage: deploy-dashboard.sh <tag> [--host <ssh-host>]}; shift
HOST=faceid-attendance
[ "${1:-}" = --host ] && HOST=${2:?--host needs a value}
REPO=menarzullayev/attendance_project
T0=$(date +%s)
step() { echo "[$1/3] $2  (elapsed $(( $(date +%s)-T0 ))s)"; }

step 1 "tag $TAG: CI gate + compiled release"
SHA=$(git rev-parse -q --verify "refs/tags/$TAG^{commit}") || { echo "tag $TAG not found locally (git fetch --tags)"; exit 1; }
CI=$(gh api "repos/$REPO/commits/$SHA/check-runs?check_name=CI%20Status" --jq '.check_runs[0].conclusion // "missing"')
[ "$CI" = success ] || { echo "CI Status for $SHA is '$CI': refusing to deploy"; exit 1; }
DL=$(mktemp -d); trap 'rm -rf "$DL"' EXIT
gh release download "$TAG" -R "$REPO" -D "$DL" -p "attendance-$TAG-compiled.tgz*" \
    || { echo "no compiled release for $TAG: refusing to deploy"; exit 1; }
(cd "$DL" && sha256sum -c --quiet "attendance-$TAG-compiled.tgz.sha256") || { echo "checksum mismatch"; exit 1; }

step 2 "upload to $HOST"
REMOTE=$(ssh -o BatchMode=yes "$HOST" 'd=$(mktemp -d /tmp/dashboard-deploy.XXXXXXXXXX) && echo "$d"') || exit 1
case $REMOTE in /tmp/dashboard-deploy.??????????) ;; *) echo "bad remote dir: $REMOTE"; exit 1 ;; esac
scp -q "$DL/attendance-$TAG-compiled.tgz" "$HOST:$REMOTE/release.tgz" || exit 1

step 3 "install on $HOST (backup, install, restart, check, restore on failure)"
ssh -o BatchMode=yes "$HOST" "cd $REMOTE && tar -xzf release.tgz apps/dashboard deploy/release/activate-dashboard.sh && bash deploy/release/activate-dashboard.sh $REMOTE '$TAG'; rc=\$?; rm -rf $REMOTE; exit \$rc"
rc=$?
echo "deploy-dashboard.sh finished rc=$rc (elapsed $(( $(date +%s)-T0 ))s)"
exit $rc
