#!/bin/bash
# Drift check: is the release on the server byte-identical to a git tag? (read-only on the server)
#   bash deploy/release/drift-check.sh <tag> [--host <ssh-host>]
# Compares sha256 of every file under apps/backend and deploy/release (git blobs, so LF) with the
# same tree in ~/releases/<tag> on the server. .venv, caches and deploy leftovers are ignored.
# Exit 0 = 0 diff; 1 = drift (diff shown); 2 = usage/ssh error.
set -u -o pipefail
TAG=${1:?usage: drift-check.sh <tag> [--host <ssh-host>]}; shift
HOST=faceid-attendance
[ "${1:-}" = --host ] && HOST=${2:?--host needs a value}
git rev-parse -q --verify "refs/tags/$TAG^{commit}" >/dev/null || { echo "tag $TAG not found (git fetch --tags)"; exit 2; }

TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
# local manifest: path<TAB>sha256 of the blob in the tag
git ls-tree -r --name-only "$TAG" -- apps/backend deploy/release | while IFS= read -r f; do
    printf '%s\t%s\n' "$f" "$(git show "$TAG:$f" | sha256sum | cut -d' ' -f1)"
done | sort > "$TMP/tag.txt"

# server manifest, same format; read-only (find + sha256sum)
ssh -o BatchMode=yes "$HOST" "cd ~/releases/$TAG 2>/dev/null && find apps/backend deploy/release -type f \
    ! -path '*/.venv/*' ! -path '*/__pycache__/*' ! -name '*.pyc' ! -name 'predeploy-*.db' ! -name 'failed-*.db' ! -name 'verify_fixes.log' \
    -print0 | xargs -0 sha256sum | awk '{h=\$1; \$1=\"\"; sub(/^ /,\"\"); printf \"%s\t%s\n\", \$0, h}'" | sort > "$TMP/srv.txt" \
    || { echo "ssh to $HOST failed or ~/releases/$TAG missing"; exit 2; }
[ -s "$TMP/srv.txt" ] || { echo "no files listed on $HOST:~/releases/$TAG"; exit 2; }

if diff -u "$TMP/tag.txt" "$TMP/srv.txt" > "$TMP/d.txt"; then
    echo "NO DRIFT: $HOST:~/releases/$TAG == tag $TAG ($(wc -l < "$TMP/tag.txt") files, 0 diff)"
    exit 0
fi
echo "DRIFT between tag $TAG (-) and $HOST (+):"; cat "$TMP/d.txt"
exit 1
