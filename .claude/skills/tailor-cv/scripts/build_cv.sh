#!/usr/bin/env bash
# WSL / macOS wrapper: runs build_cv.py with the project's Windows venv, converting every
# argument that is an existing POSIX path (or whose parent dir exists) to a
# Windows path so python.exe / Word can open it.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/../../../.." && pwd)"
if [[ "$(uname)" == Darwin ]]; then  # macOS: the venv python reads POSIX paths itself
  PY="$PROJECT_ROOT/.venv/bin/python"
  native() { printf '%s\n' "$1"; }
else
  PY="$PROJECT_ROOT/.venv/Scripts/python.exe"
  native() { wslpath -w "$1"; }
fi

if [[ ! -x "$PY" ]]; then
  echo "build_cv.sh: venv python not found at $PY" >&2
  exit 1
fi

args=()
for a in "$@"; do
  if [[ "$a" == /* ]] && { [[ -e "$a" ]] || [[ -d "$(dirname "$a")" ]]; }; then
    args+=("$(native "$a")")
  else
    args+=("$a")
  fi
done

exec "$PY" "$(native "$HERE/build_cv.py")" "${args[@]}"
