#!/bin/bash
# Smoke test of a compiled release (ADR-016), run right after build-compiled.sh in the same container:
#   bash deploy/release/smoke-compiled.sh <attendance-<tag>-compiled.tgz> <repo-dir>
# 1. venv from the shipped uv.lock; of the CUDA wheels only the runtime (onnxruntime-gpu 1.27 cannot even be
#    imported without libcudart.so.13); with no GPU here it runs on the CPU provider
# 2. every compiled module imports and really is compiled (__compiled__)
# 3. the server preflight: import runner + verify_fixes.main()
# 4. the repo's backend unit tests and dashboard tests, run against the compiled modules
set -euo pipefail
TGZ=$(readlink -f "${1:?tarball}"); SRC=$(cd "${2:?repo dir}" && pwd)
PY_VERSION=3.12.13
T0=$(date +%s); N=5
step() { echo "[$1/$N] $2  (elapsed $(( $(date +%s)-T0 ))s)"; }
X=$(mktemp -d); trap 'rm -rf "$X"' EXIT
tar -xzf "$TGZ" -C "$X"
B=$X/apps/backend; D=$X/apps/dashboard
# AI models (release v1-models, fetched by CI): the detector tests then run real inference on the CPU.
# Our model_paths resolve <release root>/models, i.e. $X/models.
M=${MODELS_DIR:-$SRC/models}
[ -d "$M/insightface" ] && ln -s "$(readlink -f "$M")" "$X/models" || echo "warning: no models at $M"

step 1 "venvs from uv.lock (--extra dev for pytest; CUDA runtime only)"
NO_CUDA=$(sed -n 's/^name = "\(nvidia-[^"]*\)"$/--no-install-package \1/p' "$B/uv.lock" | grep -v "nvidia-cuda-runtime$")
# shellcheck disable=SC2086
(cd "$B" && uv sync -q --locked --extra dev --no-install-project --python "$PY_VERSION" $NO_CUDA)
(cd "$D" && uv sync -q --locked --extra dev --no-install-project --python "$PY_VERSION")
export LD_LIBRARY_PATH=$B/.venv/lib/python3.12/site-packages/nvidia/cu13/lib

step 2 "import every compiled module"
check_imports() {  # $1 app dir
    (cd "$1" && PYTHONPATH=. .venv/bin/python - <<'EOF'
import importlib, sys
# verify_capture_e2e is a manual server tool: importing it copies the live DB (its module-level code)
SKIP = {"verify_capture_e2e"}
names = [n.strip() for n in open(".compiled-modules") if n.strip() and n.strip() not in SKIP]
for i, name in enumerate(names, 1):
    m = importlib.import_module(name)
    top = sys.modules[name.split(".")[0]]
    assert getattr(top, "__compiled__", None) is not None, f"{name} is not compiled"
print(f"    {len(names)} modules imported, all compiled")
EOF
    )
}
check_imports "$B"; check_imports "$D"

step 3 "preflight as on the server: import runner + verify_fixes.main()"
(cd "$B" && PYTHONPATH=. .venv/bin/python -c "import runner" \
    && PYTHONPATH=. .venv/bin/python -c "import sys, verify_fixes; sys.exit(verify_fixes.main())" > "$X/verify_fixes.log" 2>&1) \
    || { tail -20 "$X/verify_fixes.log"; echo "FAIL: preflight"; exit 1; }
echo "    $(tail -1 "$X/verify_fixes.log")"

step 4 "backend unit tests against the compiled modules"
cp -r "$SRC/apps/backend/tests" "$B/tests"
# pipefail: a failing pytest fails the smoke test even though its output goes through tail
(cd "$B" && PYTHONPATH=. .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider 2>&1 | tail -3)

step 5 "dashboard tests against the compiled app"
cp -r "$SRC/apps/dashboard/tests" "$D/tests"
(cd "$D" && PYTHONPATH=.:../backend .venv/bin/python -m pytest tests -q -p no:cacheprovider 2>&1 | tail -3)
echo "SMOKE OK (elapsed $(( $(date +%s)-T0 ))s)"
