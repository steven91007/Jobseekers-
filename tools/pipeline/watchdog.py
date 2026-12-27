#!/usr/bin/env python3
"""Pipeline watchdog: notices a stuck, dead or missing run and says so. It never kills, restarts or reruns anything.

    python3 tools/pipeline/watchdog.py            # check now, print alerts, write data/pipeline/alerts/<day>.json,
                                                  # show a desktop notification when there is a new alert
    python3 tools/pipeline/watchdog.py --json     # machine-readable; exit 1 when an alert is open
    python3 tools/pipeline/watchdog.py --no-toast

Rules (data from daily_pipeline.py / proc.py; no model call, stdlib only):
  stuck       a child process in heartbeat.json runs longer than its timeout + 15 min (proc.run kills the group at
              the timeout, so this means the kill itself failed)
  dead        pipeline.lock is free but heartbeat.json still lists running children of a pid that no longer exists
  not-run     after 06:30 (Asia/Taipei) there is no ledger for today, or the day's search ran without a summary
  scheduler   the last "scheduler end (exit N)" line of logs/scheduler.log has N other than 0 or 3 (3 = lock busy)
  repeat-fail the same step failed on each of the last 2 days
Why: the 2026-11-23 batch hung 17 hours and nobody noticed until the candidate asked.

Files: reads heartbeat.json {"pid", "last", "procs": {label: {"started", "timeout"}}}, runs/<YYYY-MM-DD>.json,
logs/scheduler.log; writes alerts/<YYYY-MM-DD>.json {"checked", "open": [...], "alerts": [... + "first_seen"]}.
Env: PIPELINE_DATA, WATCHDOG_TOAST=0.
"""
import argparse
import base64
import datetime as dt
import fcntl
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[2]
TZ = ZoneInfo("Asia/Taipei")
GRACE = 15 * 60
DUE = dt.time(6, 30)
POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"


def data_dir():
    return Path(os.environ.get("PIPELINE_DATA") or REPO / "data" / "pipeline")


def read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def lock_held(path):
    """True when another process holds pipeline.lock (taken non-blocking, let go at once)."""
    if not Path(path).exists():
        return False
    try:
        with open(path, "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, ValueError, TypeError):
        return False


def check(now=None, data=None):
    data = data or data_dir()
    now = now or dt.datetime.now(TZ)
    alerts = []
    hb = read_json(data / "heartbeat.json") or {}
    procs = hb.get("procs") or {}
    held = lock_held(data / "pipeline.lock")
    for label, p in procs.items():
        ran = now.timestamp() - float(p.get("started") or now.timestamp())
        limit = float(p.get("timeout") or 0)
        if ran > limit + GRACE:
            alerts.append({"rule": "stuck", "msg": f"{label} 已執行 {ran / 60:.0f} 分鐘,超過逾時 {limit / 60:.0f} 分鐘 + 15"})
    if procs and not held and not pid_alive(hb.get("pid")):
        alerts.append({"rule": "dead", "msg": f"pid {hb.get('pid')} 已不存在,仍記錄 {len(procs)} 個子程序({', '.join(list(procs)[:3])})"})

    day = now.date().isoformat()
    ledger = read_json(data / "runs" / f"{day}.json")
    if now.time() >= DUE and not held:
        if not ledger:
            alerts.append({"rule": "not-run", "msg": f"{day} 沒有 daily pipeline 紀錄(04:00 排程沒跑?)"})
        elif "search" in (ledger.get("steps") or {}) and not (ledger["steps"].get("summary") or {}).get("text"):
            alerts.append({"rule": "not-run", "msg": f"{day} 的 pipeline 沒有跑完(沒有今日摘要)"})

    try:
        text = (data / "logs" / "scheduler.log").read_text(encoding="utf-8", errors="replace")
        ends = re.findall(r"^=== (\S+ \S+) scheduler end \(exit (-?\d+)\) ===$", text, re.M)
        if ends and ends[-1][1] not in ("0", "3"):
            alerts.append({"rule": "scheduler", "msg": f"排程 {ends[-1][0]} 結束碼 {ends[-1][1]}"})
    except OSError:
        pass

    steps = []
    for k in (0, 1):
        led = read_json(data / "runs" / f"{(now.date() - dt.timedelta(days=k)).isoformat()}.json") or {}
        steps.append({f.get("step") for f in led.get("failures") or [] if f.get("step")})
    for step in sorted(steps[0] & steps[1]):
        alerts.append({"rule": "repeat-fail", "msg": f"「{step}」連續 2 天失敗"})
    return alerts


def toast(title, body):
    """Desktop notification. Best effort: osascript on macOS, else a WinRT toast through PowerShell (text as base64)."""
    if os.environ.get("WATCHDOG_TOAST") == "0":
        return
    if sys.platform == "darwin":
        script = "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"
        try:
            subprocess.run(["osascript", "-e", script, title, body], capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            pass
        return
    if not os.path.exists(POWERSHELL):
        return
    b = lambda s: base64.b64encode(s.encode("utf-8")).decode()
    ps = f"""
$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b(title)}'))
$m=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b(body)}'))
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$n=$x.GetElementsByTagName('text'); [void]$n.Item(0).AppendChild($x.CreateTextNode($t)); [void]$n.Item(1).AppendChild($x.CreateTextNode($m))
$app='{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""
    try:
        subprocess.run([POWERSHELL, "-NoProfile", "-EncodedCommand", base64.b64encode(ps.encode("utf-16-le")).decode()],
                       capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def record(alerts, now, data=None, notify=True):
    """Write today's alert file; returns the alerts new since the last check (only those get a toast)."""
    path = (data or data_dir()) / "alerts" / f"{now.date().isoformat()}.json"
    prev = read_json(path) or {"alerts": []}
    seen = {a["msg"] for a in prev["alerts"]}
    new = [dict(a, first_seen=now.isoformat(timespec="minutes")) for a in alerts if a["msg"] not in seen]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"checked": now.isoformat(timespec="minutes"), "open": alerts,
                                "alerts": prev["alerts"] + new}, ensure_ascii=False, indent=1), encoding="utf-8")
    if new and notify:
        toast("求職 pipeline 需要注意", " · ".join(a["msg"] for a in new)[:240])
    return new


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-toast", action="store_true")
    a = ap.parse_args(argv)
    now = dt.datetime.now(TZ)
    alerts = check(now)
    record(alerts, now, notify=not a.no_toast)
    if a.json:
        print(json.dumps({"checked": now.isoformat(timespec="minutes"), "alerts": alerts}, ensure_ascii=False))
    else:
        print("\n".join(f"⚠️ [{x['rule']}] {x['msg']}" for x in alerts) or "watchdog: 沒有異常")
    return 1 if alerts else 0


if __name__ == "__main__":
    sys.exit(main())
