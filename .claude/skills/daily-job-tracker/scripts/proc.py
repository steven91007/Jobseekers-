"""Run a child process so that a timeout really ends it, and record what is running for the watchdog.

Why: subprocess.run(timeout=…) kills only the direct child. A headless `claude -p` starts codex / node children that
keep the stdout pipe open, so the follow-up communicate() can wait forever (the 2026-11-23 batch sat 17 hours with
no log line). Here the child gets its own session (process group); on timeout the whole group gets SIGTERM, then
SIGKILL.

heartbeat.json (data/pipeline/) says which process runs, since when, and with which timeout:
    {"pid": 12345, "last": 1795600000.0, "procs": {"cv_pipeline-…": {"started": 1795599000.0, "timeout": 5400}}}
tools/pipeline/watchdog.py reads it: a process past its timeout + grace, or a dead pid holding the lock, is an alert.
"""
import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

PARENT_SESSION_VARS = ["CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION",
                       "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN",
                       "CLAUDE_CODE_EXECPATH", "CLAUDE_CODE_SSE_PORT"]
GRACE = 10  # s between SIGTERM and SIGKILL, and for the last read of the pipes
_LOCK = threading.Lock()  # --parallel CV runs share one heartbeat file


def claude_env():
    """The environment of a headless `claude -p`: without the marks of the Claude session that started us."""
    env = dict(os.environ)
    for k in PARENT_SESSION_VARS:
        env.pop(k, None)
    return env


def data_dir():
    default = Path(__file__).resolve().parents[4] / "data" / "pipeline"
    return Path(os.environ.get("PIPELINE_DATA") or default)


def heartbeat_path():
    return data_dir() / "heartbeat.json"


def beat(start=None, end=None, **fields):
    """Merge fields into heartbeat.json (pid + time always); start/end add or drop one entry of `procs`.
    Never raises: the watchdog is a helper, not a gate."""
    with _LOCK:
        _beat(start, end, fields)


def _beat(start, end, fields):
    try:
        p = heartbeat_path()
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if d.get("pid") != os.getpid():
            d = {}
        d.update(fields)
        procs = d.setdefault("procs", {})
        if start:
            procs[start[0]] = start[1]
        if end:
            procs.pop(end, None)
        d.update(pid=os.getpid(), last=time.time())
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def _kill_group(proc):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        try:
            proc.wait(timeout=GRACE)
            return
        except subprocess.TimeoutExpired:
            continue


def run(cmd, timeout, label="", input=None, **kw):
    """Like subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input), but a timeout ends
    the whole process group before subprocess.TimeoutExpired is raised. Extra kwargs go to Popen (cwd, env, errors)."""
    kw.setdefault("text", True)
    label = label or f"{os.path.basename(str(cmd[0]))}-{time.time():.0f}"
    beat(start=(label, {"started": time.time(), "timeout": timeout}))
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, **kw)
    try:
        try:
            out, err = proc.communicate(input=input, timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_group(proc)
            try:
                out, err = proc.communicate(timeout=GRACE)
            except subprocess.TimeoutExpired:  # something outside the group still holds the pipe: stop reading
                out, err = "", ""
            raise subprocess.TimeoutExpired(cmd, timeout, output=out, stderr=err)
    finally:
        beat(end=label)
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
