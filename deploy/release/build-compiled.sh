#!/bin/bash
# Compiled release (decision 0008, ADR-016): our Python becomes Nuitka extension modules (.so) so the
# university server never holds readable source. Third-party libraries stay in the venv (uv.lock).
#   bash deploy/release/build-compiled.sh <repo-dir> <out-dir> <tag>
# Runs in ubuntu:22.04 (the server's glibc 2.35) as root; installs its toolchain on first use.
# Output: <out-dir>/attendance-<tag>-compiled.tgz (+ .sha256). Same layout as the source release
# (apps/backend, apps/dashboard, deploy/release), so activate.sh unpacks it unchanged.
# Kept as source: alembic/ (schema only), dashboard static/ (served to the browser anyway), shell scripts.
set -euo pipefail
SRC=$(cd "${1:?repo dir}" && pwd); OUT=${2:?out dir}; TAG=${3:?tag}
PY_VERSION=3.12.13      # the server's uv-managed CPython (same build => same ABI)
UV_VERSION=0.11.21
NUITKA_VERSION=4.4.3
TOOLS=/opt/nuitka
T0=$(date +%s)
el() { echo "elapsed $(( $(date +%s)-T0 ))s"; }

if [ ! -x $TOOLS/bin/python ]; then
    echo "toolchain: apt + uv $UV_VERSION + CPython $PY_VERSION + Nuitka $NUITKA_VERSION ($(el))"
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq >/dev/null
    apt-get install -y -qq --no-install-recommends gcc g++ make patchelf ccache curl ca-certificates >/dev/null
    command -v uv >/dev/null || curl -LsSf "https://astral.sh/uv/$UV_VERSION/install.sh" | env UV_INSTALL_DIR=/usr/local/bin sh >/dev/null 2>&1
    uv python install -q "$PY_VERSION"
    uv venv -q -p "$PY_VERSION" $TOOLS
    uv pip install -q -p $TOOLS/bin/python "nuitka==$NUITKA_VERSION" ordered-set zstandard
fi

STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
B=$SRC/apps/backend; D=$SRC/apps/dashboard
mkdir -p "$STAGE/apps/backend" "$STAGE/apps/dashboard" "$STAGE/deploy" "$OUT"
cp -r "$B/alembic" "$B/alembic.ini" "$B/pyproject.toml" "$B/uv.lock" "$STAGE/apps/backend/"
cp -r "$D/static" "$D/pyproject.toml" "$D/uv.lock" "$STAGE/apps/dashboard/"
cp -r "$SRC/deploy/release" "$STAGE/deploy/"
find "$STAGE" -name __pycache__ -prune -exec rm -rf {} +

# Units: top-level packages (dirs with __init__.py) and top-level modules of apps/backend, plus the
# dashboard app. tests/ and scripts/ are dev tools and are not shipped.
JOBS=()
for p in "$B"/*/__init__.py; do
    name=$(basename "$(dirname "$p")"); [ "$name" = tests ] || JOBS+=("backend pkg $name")
done
for m in "$B"/*.py; do JOBS+=("backend mod $(basename "$m" .py)"); done
JOBS+=("dashboard mod app")
N=${#JOBS[@]}; I=0
: > "$STAGE/apps/backend/.compiled-modules"
for job in "${JOBS[@]}"; do
    read -r app kind name <<<"$job"
    I=$((I+1)); now=$(( $(date +%s)-T0 ))
    eta=$([ $I -gt 1 ] && echo "$(( now*(N-I+1)/(I-1) ))s" || echo "Calculating...")
    echo "Progress: $I/$N ($(( 100*I/N ))%) $app/$name ($kind) | elapsed ${now}s | ETA: $eta"
    dir=$SRC/apps/$app; dest=$STAGE/apps/$app
    if [ "$kind" = pkg ]; then
        (cd "$dir" && $TOOLS/bin/python -m nuitka --module "$name" --include-package="$name" \
            --python-flag=no_docstrings --output-dir="$dest" --remove-output --quiet --jobs="$(nproc)")
        # every submodule, so the smoke test can import each one
        (cd "$dir" && find "$name" -name '*.py' | sed 's/\.py$//; s#/__init__$##; s#/#.#g') >> "$STAGE/apps/$app/.compiled-modules"
    else
        (cd "$dir" && $TOOLS/bin/python -m nuitka --module "$name.py" \
            --python-flag=no_docstrings --output-dir="$dest" --remove-output --quiet --jobs="$(nproc)")
        echo "$name" >> "$STAGE/apps/$app/.compiled-modules"
    fi
    rm -f "$dest/$name.pyi"
    ls "$dest/$name".cpython-312-*.so >/dev/null || { echo "FAIL: no .so for $app/$name"; exit 1; }
done

# Guard: no Python source may leave the build except the alembic migrations.
LEAK=$(cd "$STAGE" && find . -name '*.py' ! -path './apps/backend/alembic/*' | head -5)
[ -z "$LEAK" ] || { echo "FAIL: source would ship: $LEAK"; exit 1; }

TGZ=$OUT/attendance-$TAG-compiled.tgz
# member names without "./": deploy.sh extracts deploy/release/activate.sh by name
tar -czf "$TGZ" -C "$STAGE" --owner=0 --group=0 --sort=name apps deploy
(cd "$OUT" && sha256sum "$(basename "$TGZ")" > "$(basename "$TGZ").sha256")
echo "BUILT $TGZ $(du -h "$TGZ" | cut -f1), $N units, $(el)"
