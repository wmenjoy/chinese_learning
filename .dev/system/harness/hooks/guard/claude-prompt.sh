#!/usr/bin/env bash
set -euo pipefail
export DEV_GUARD_HOST=claude
export DEV_GUARD_EVENT=UserPromptSubmit
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$SCRIPT_DIR/run-command.sh"
