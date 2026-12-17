#!/usr/bin/env bash
set -euo pipefail
export DEV_GUARD_HOST=cursor
export DEV_GUARD_EVENT=beforeSubmitPrompt
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$SCRIPT_DIR/run-command.sh"
