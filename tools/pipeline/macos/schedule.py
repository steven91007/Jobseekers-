#!/usr/bin/env python3
"""macOS schedule of the job pipeline (launchd LaunchAgents of the logged-in user; no admin rights needed).

    python3 tools/pipeline/macos/schedule.py install     # write + load all agents (again = update)
    python3 tools/pipeline/macos/schedule.py install dashboard   # only this one (also: uninstall NAME)
    python3 tools/pipeline/macos/schedule.py test        # Pages, Safari, notification as a background job (no Sheet)
    python3 tools/pipeline/macos/schedule.py status      # loaded? last exit code
    python3 tools/pipeline/macos/schedule.py run daily   # start one now (daily | forms | morning | watchdog | dashboard)
    python3 tools/pipeline/macos/schedule.py uninstall
    python3 tools/pipeline/macos/schedule.py show        # print the plists, change nothing

Times are the Mac's local time (it must be Asia/Taipei): daily 00:00 · forms 00:30 · morning Mon–Fri 07:30 · watchdog 06:30 09:00
13:30 18:30. A start missed during sleep runs on wake; one missed while the Mac was off does not run. `caffeinate`
keeps the Mac awake during a run, but nothing here wakes it: see README section 10.
Only one computer may have the schedule on: both would write the same Sheet.
dashboard: tools/cv-dashboard on 127.0.0.1:5174, started at login and restarted when it stops. It is always on, so its
`caffeinate` also keeps the Mac from idle sleep all day (the display may sleep). Needs `npm ci && npm run build` once.
"""
import os
import plistlib
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
AGENTS = Path.home() / "Library" / "LaunchAgents"
PREFIX = "local.jobpipeline."


def at(hour, minute, days=(None,)):
    return [dict({"Hour": hour, "Minute": minute}, **({} if d is None else {"Weekday": d})) for d in days]


JOBS = {
    "daily": (["/bin/bash", "tools/pipeline/run_daily.sh"], at(0, 0)),
    "forms": (["python3", ".claude/skills/morning-run/scripts/form_mail.py", "scan", "--apply"], at(0, 30)),
    "morning": (["/bin/bash", "tools/pipeline/run_morning.sh"], at(7, 30, range(1, 6))),
    "watchdog": (["python3", "tools/pipeline/watchdog.py"], at(6, 30) + at(9, 0) + at(13, 30) + at(18, 30)),
    "dashboard": (["npm", "--prefix", "tools/cv-dashboard", "run", "start:live"], None),  # None: always on
}


def plist(name, repo=REPO, home=None):
    home = home or Path.home()
    cmd, when = JOBS[name]
    log = str(repo / "data" / "pipeline" / "logs" / f"launchd_{name}.log")
    return {
        "Label": PREFIX + name,
        # env: finds python3 in the PATH below (launchd itself does not search it)
        "ProgramArguments": ["/usr/bin/caffeinate", "-is", "/usr/bin/env", *cmd],
        "WorkingDirectory": str(repo),
        **({"StartCalendarInterval": when} if when else {"RunAtLoad": True, "KeepAlive": True}),
        "EnvironmentVariables": {
            "PATH": f"{home}/.npm-global/bin:{home}/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8"},
        "StandardOutPath": log, "StandardErrorPath": log,
        "ProcessType": "Interactive",  # no background throttling of CPU and network
    }


def selftest():
    """Runs inside launchd: macOS keeps the "wants to control …" permissions per starting program, so a test from a
    terminal says nothing about the scheduled run."""
    sys.path[:0] = [str(REPO / "tools" / "pipeline"), str(REPO / ".claude/skills/daily-job-tracker/scripts")]
    import browser_jd
    import watchdog
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([str(REPO / ".venv/bin/python"), str(REPO / ".claude/skills/tailor-cv/scripts/pages_pdf.py"),
                            str(REPO / "cv/template/CV_template_v4.docx"), f"{tmp}/test.pdf"], capture_output=True, text=True)
        print("Pages: " + ("OK" if r.returncode == 0 else "FAILED " + r.stderr.strip()[-300:]), flush=True)
    url = "https://www.python.org/about/"
    try:
        text, why = browser_jd.parse_output(browser_jd.run_safari(url, 90), url)
    except subprocess.TimeoutExpired:
        text, why = None, "no answer in 90 s"
    print("Safari: " + ("OK" if text else f"FAILED {why}"), flush=True)
    watchdog.toast("求職 pipeline", "Mac 背景測試完成")
    print("END", flush=True)


def run_selftest(domain):
    label, log = PREFIX + "test", Path(tempfile.gettempdir()) / "jobpipeline_test.log"
    p = plist("watchdog")
    p.update(Label=label, RunAtLoad=True, StandardOutPath=str(log), StandardErrorPath=str(log),
             ProgramArguments=["/usr/bin/caffeinate", "-is", "/usr/bin/env", "python3", str(Path(__file__).resolve()), "_test"])
    del p["StartCalendarInterval"]
    log.unlink(missing_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".plist") as f:
        f.write(plistlib.dumps(p))
        f.flush()
        launchctl("bootout", f"{domain}/{label}")
        r = launchctl("bootstrap", domain, f.name)
        if r.returncode:
            sys.exit(r.stderr.strip())
        print("macOS may ask to control Pages and Safari: click Allow (up to 5 minutes) …", flush=True)
        for _ in range(300):
            if log.exists() and "END" in log.read_text().splitlines():
                break
            time.sleep(1)
        launchctl("bootout", f"{domain}/{label}")
    out = log.read_text() if log.exists() else ""
    print(out or "no output")
    return 0 if "Pages: OK" in out and "Safari: OK" in out else 1


def launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def main(argv):
    cmd = argv[0] if argv else ""
    domain = f"gui/{os.getuid()}"
    names = [n for n in JOBS if n == argv[1]] if len(argv) == 2 else list(JOBS)
    if not names:
        sys.exit(f"unknown job {argv[1]}; one of: {', '.join(JOBS)}")
    if cmd == "show":
        for name in JOBS:
            print(plistlib.dumps(plist(name)).decode())
    elif cmd == "install":
        tz = os.path.realpath("/etc/localtime")
        if not tz.endswith("Asia/Taipei"):
            sys.exit(f"time zone is {tz}, the schedule needs Asia/Taipei")
        AGENTS.mkdir(parents=True, exist_ok=True)
        (REPO / "data" / "pipeline" / "logs").mkdir(parents=True, exist_ok=True)
        if "dashboard" in names and not (REPO / "tools/cv-dashboard/dist/index.html").exists():
            sys.exit("dashboard is not built: cd tools/cv-dashboard && npm ci && npm run build")
        for name in names:
            path = AGENTS / f"{PREFIX}{name}.plist"
            path.write_bytes(plistlib.dumps(plist(name)))
            launchctl("bootout", f"{domain}/{PREFIX}{name}")  # not loaded yet: fails, fine
            for _ in range(20):  # a running service needs a moment to stop; bootstrap fails until then
                r = launchctl("bootstrap", domain, str(path))
                if r.returncode == 0:
                    break
                time.sleep(0.5)
            if r.returncode:
                sys.exit(f"{name}: {r.stderr.strip()}")
            print(f"loaded {path.name}")
    elif cmd == "test":
        return run_selftest(domain)
    elif cmd == "_test":
        selftest()
    elif cmd == "uninstall":
        for name in names:
            launchctl("bootout", f"{domain}/{PREFIX}{name}")
            (AGENTS / f"{PREFIX}{name}.plist").unlink(missing_ok=True)
            print(f"removed {PREFIX}{name}")
    elif cmd == "status":
        for name in JOBS:
            r = launchctl("print", f"{domain}/{PREFIX}{name}")
            info = [ln.strip() for ln in r.stdout.splitlines() if ln.strip().startswith(("state =", "last exit code ="))]
            print(f"{name}: " + (" · ".join(info) if r.returncode == 0 else "not loaded"))
    elif cmd == "run" and len(argv) == 2 and argv[1] in JOBS:
        r = launchctl("kickstart", f"{domain}/{PREFIX}{argv[1]}")
        print(r.stderr.strip() or f"started {argv[1]}")
        return r.returncode
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
