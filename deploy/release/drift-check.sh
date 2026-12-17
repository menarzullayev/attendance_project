#!/bin/bash
# Drift check: is the release on the server byte-identical to what was shipped for a tag? (read-only on the server)
#   bash deploy/release/drift-check.sh <tag> [--host <ssh-host>]
# Reference: the tag's compiled release from GitHub (ADR-016) when it exists, else the tag's git blobs (LF)
# for the older source releases. Compares sha256 of every file under apps/backend and deploy/release with
# ~/releases/<tag> on the server. .venv, caches and deploy leftovers are ignored.
# Exit 0 = 0 diff; 1 = drift (diff shown); 2 = usage/ssh error.
set -u -o pipefail
TAG=${1:?usage: drift-check.sh <tag> [--host <ssh-host>]}; shift
HOST=faceid-attendance
[ "${1:-}" = --host ] && HOST=${2:?--host needs a value}
REPO=menarzullayev/attendance_project
git rev-parse -q --verify "refs/tags/$TAG^{commit}" >/dev/null || { echo "tag $TAG not found (git fetch --tags)"; exit 2; }

TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
# reference manifest: path<TAB>sha256
if gh release download "$TAG" -R "$REPO" -D "$TMP" -p "attendance-$TAG-compiled.tgz*" 2>/dev/null; then
    (cd "$TMP" && sha256sum -c --quiet "attendance-$TAG-compiled.tgz.sha256") || { echo "compiled release checksum mismatch"; exit 2; }
    mkdir "$TMP/x" && tar -xzf "$TMP/attendance-$TAG-compiled.tgz" -C "$TMP/x" apps/backend deploy/release || exit 2
    REF="compiled release $TAG"
    (cd "$TMP/x" && find apps/backend deploy/release -type f -print0 | xargs -0 sha256sum) \
        | awk '{h=$1; $1=""; sub(/^ /,""); sub(/^\*/,""); printf "%s\t%s\n", $0, h}' | sort > "$TMP/tag.txt"  # *: binary mode (Git Bash)
else
    REF="tag $TAG (source)"
    git ls-tree -r --name-only "$TAG" -- apps/backend deploy/release | while IFS= read -r f; do
        printf '%s\t%s\n' "$f" "$(git show "$TAG:$f" | sha256sum | cut -d' ' -f1)"
    done | sort > "$TMP/tag.txt"
fi

# server manifest, same format; read-only (find + sha256sum)
ssh -o BatchMode=yes "$HOST" "cd ~/releases/$TAG 2>/dev/null && find apps/backend deploy/release -type f \
    ! -path '*/.venv/*' ! -path '*/__pycache__/*' ! -name '*.pyc' ! -name 'predeploy-*.db' ! -name 'failed-*.db' ! -name 'verify_fixes.log' \
    -print0 | xargs -0 sha256sum | awk '{h=\$1; \$1=\"\"; sub(/^ /,\"\"); printf \"%s\t%s\n\", \$0, h}'" | sort > "$TMP/srv.txt" \
    || { echo "ssh to $HOST failed or ~/releases/$TAG missing"; exit 2; }
[ -s "$TMP/srv.txt" ] || { echo "no files listed on $HOST:~/releases/$TAG"; exit 2; }

if diff -u "$TMP/tag.txt" "$TMP/srv.txt" > "$TMP/d.txt"; then
    echo "NO DRIFT: $HOST:~/releases/$TAG == $REF ($(wc -l < "$TMP/tag.txt") files, 0 diff)"
    exit 0
fi
echo "DRIFT between $REF (-) and $HOST (+):"; cat "$TMP/d.txt"
exit 1
