#!/usr/bin/env bash
# Scheduled entry point of the morning run (Windows run_morning.ps1 → wsl.exe --cd <repo> -- bash -l tools/pipeline/run_morning.sh).
# classifier = Jev (TypeSafe), regex fallback. Writes cv/digest/YYYY-MM-DD.md, the Google token refresh, and (--apply,
# the candidate's choice 2026-11-05) the status changes Jev is sure of: Sheet 狀態 + linked Notion 投遞紀錄 row.
# --label 工作投遞 adds that Gmail label to the application mails (kept in the inbox; needs the gmail.modify scope);
# --label-messages puts LinkedIn recruiter messages (InMail, message replies) under their own label instead.
set -u
cd "$(dirname "$0")/../.."
mkdir -p data/pipeline/logs
{
  echo "=== $(date '+%F %T') morning start ==="
  CLAUDE_SCHEDULED=1 python3 .claude/skills/morning-run/scripts/morning.py run --classifier jev --apply --label 工作投遞 --label-messages "LinkedIn 工作訊息" "$@"
  echo "=== $(date '+%F %T') morning end (exit $?) ==="
} >> data/pipeline/logs/morning.log 2>&1
