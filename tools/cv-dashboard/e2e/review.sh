#!/usr/bin/env bash
# npm run ui:review [-- <flow>]: Codex looks at the pictures of the newest run of a flow and judges the experience.
# The pictures come from the stage (e2e/stage.ts), so no private data goes out. Writes ux_review.md next to them.
set -euo pipefail
cd "$(dirname "$0")/.."
FLOW="${1:-apply-flow}"
RUN="$(ls -d "data/e2e/$FLOW/final_runs"/run_* 2>/dev/null | sort -V | tail -1)"
[ -n "$RUN" ] || { echo "run 'npm run ui:check' first" >&2; exit 1; }
ARGS=()
for f in "$RUN"/screenshots/*.png; do ARGS+=(-i "$f"); done
{ cat e2e/review-prompt.md; echo; echo "## Plan"; cat "$RUN/plan.md"; echo; echo "## Pictures in order"; ls "$RUN/screenshots"; } |
  codex exec -s read-only --skip-git-repo-check -o "$RUN/ux_review.md" "${ARGS[@]}" - >"$RUN/ux_review.log" 2>&1
cat "$RUN/ux_review.md"
echo "→ $RUN/ux_review.md"
