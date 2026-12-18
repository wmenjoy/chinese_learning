#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"
GUARD="$(resolve_guard)" || exit 0
# 扫描暂存区敏感文件名
while IFS= read -r f; do
  [[ -z "$f" ]] && continue
  echo "{\"hook_event_name\":\"PreToolUse\",\"tool_name\":\"Write\",\"tool_input\":{\"path\":\"$f\"}}" \
    | python3 "$GUARD" --stdin-json --host generic --event PreToolUse --mode block || exit 1
done < <(git diff --cached --name-only --diff-filter=ACM 2>/dev/null || true)
