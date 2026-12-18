#!/usr/bin/env bash
# 定位体系本体中的 scripts/guard.py
set -euo pipefail
resolve_guard() {
  local here root cand
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  for cand in \
    "$here/../../../scripts/guard.py" \
    "$here/../../scripts/guard.py" \
    "$(git rev-parse --show-toplevel 2>/dev/null)/.dev/system/scripts/guard.py" \
    "$HOME/.dev-system/scripts/guard.py"
  do
    if [[ -f "$cand" ]]; then
      echo "$cand"
      return 0
    fi
  done
  return 1
}
