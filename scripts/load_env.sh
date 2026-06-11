#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────
# Attendance — load local config from .env (single source of secrets).
#
# Usage (source it, do not execute):
#     source "$ROOT/scripts/load_env.sh"
#
# Reads $SAS_ENV_FILE (default: <repo>/.env), exports every key, and
# fails fast — without printing any value — if a required secret is
# missing or still a placeholder. The .env file is gitignored.
# ─────────────────────────────────────────────────────────────────

_SAS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
_ENV_FILE="${SAS_ENV_FILE:-$_SAS_ROOT/.env}"

if [ ! -f "$_ENV_FILE" ]; then
    echo "✗ Config fayl topilmadi: $_ENV_FILE" >&2
    echo "  Repo ichida tayyor in.env / out.env bor — shulardan birini tahrirlang." >&2
    exit 1
fi

# Export every assignment from the config file.
set -a
# shellcheck disable=SC1090
. "$_ENV_FILE"
set +a

# ─── Validate required secrets (never echo the values) ───
_sas_missing=()
_sas_require() {
    local name="$1"
    local val="${!name:-}"
    if [ -z "$val" ] || [[ "$val" == *__CHANGE_ME__* ]] || [[ "$val" == *USER:PASSWORD* ]]; then
        _sas_missing+=("$name")
    fi
}

_sas_require DB_PASSWORD
_sas_require CAMERA_SOURCE
if [ "${MASTER_SYNC_ENABLED:-false}" = "true" ]; then
    _sas_require YII2_API_TOKEN
fi

if [ "${#_sas_missing[@]}" -gt 0 ]; then
    echo "✗ $_ENV_FILE da quyidagilar to'ldirilmagan: ${_sas_missing[*]}" >&2
    echo "  .env ni oching va har bir qiymatni kiriting (qiymatlar bu yerda ko'rsatilmaydi)." >&2
    exit 1
fi
