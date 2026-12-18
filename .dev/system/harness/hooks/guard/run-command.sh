#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"
GUARD="$(resolve_guard)" || { echo "[dev-guard] 找不到 guard.py，为防卡死已放行" >&2; exit 0; }
HOST="${DEV_GUARD_HOST:-generic}"
EVENT="${DEV_GUARD_EVENT:-PreToolUse}"
exec python3 "$GUARD" --stdin-json --host "$HOST" --event "$EVENT"
