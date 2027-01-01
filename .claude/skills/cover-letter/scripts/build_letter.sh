#!/usr/bin/env bash
# WSL / macOS wrapper: `plan` / `check-ats` → letter_plan.py / letter_check.py (WSL python3);
# everything else runs build_letter.py with the project's Windows venv, converting every
# argument that is an existing POSIX path (or whose parent dir exists) to a
# Windows path so python.exe / Word can open it.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# keyword plan / check run in WSL python3 (stdlib; read the experience DB), no path conversion
case "${1:-}" in
  plan)      shift; exec python3 "$HERE/letter_plan.py" "$@" ;;
  check-ats) shift; exec python3 "$HERE/letter_check.py" "$@" ;;
esac
PROJECT_ROOT="$(cd "$HERE/../../../.." && pwd)"
if [[ "$(uname)" == Darwin ]]; then  # macOS: the venv python reads POSIX paths itself
  PY="$PROJECT_ROOT/.venv/bin/python"
  native() { printf '%s\n' "$1"; }
else
  PY="$PROJECT_ROOT/.venv/Scripts/python.exe"
  native() { wslpath -w "$1"; }
fi

if [[ ! -x "$PY" ]]; then
  echo "build_letter.sh: venv python not found at $PY" >&2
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

SCRIPT="build_letter.py"
if [[ "${args[0]:-}" == "build-zh" ]]; then  # Taiwan job: Chinese letter (build_letter_zh.py)
  SCRIPT="build_letter_zh.py"; args=("${args[@]:1}")
elif [[ "${args[0]:-}" == "links" ]]; then  # Taiwan job: CV links (zh + en) under the header rule
  SCRIPT="cv_links.py"; args=("${args[@]:1}")
fi
exec "$PY" "$(native "$HERE/$SCRIPT")" "${args[@]}"
