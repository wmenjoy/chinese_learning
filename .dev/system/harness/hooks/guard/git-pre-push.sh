#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/common.sh"
GUARD="$(resolve_guard)" || exit 0
# 拒绝强制推送参数
if [[ "${1:-}" == *force* ]] || [[ "$*" == *"--force"* ]]; then
  echo "{\"hook_event_name\":\"PreToolUse\",\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"git push --force\"}}" \
    | python3 "$GUARD" --stdin-json --host generic --event PreToolUse --mode block || exit 1
fi
while read -r local_ref local_sha remote_ref remote_sha; do
  :
done
exit 0
