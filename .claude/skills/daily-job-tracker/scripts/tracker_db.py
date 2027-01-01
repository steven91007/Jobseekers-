#!/usr/bin/env python3
"""The history behind the Google Sheet: when every application changed its stage, and the notes of each interview.

    python3 tracker_db.py sync [--live]     # read the Sheet, record what changed since the last time
    python3 tracker_db.py dump              # {"applications": […], "synced_at": …} for the report page
    python3 tracker_db.py interview -       # JSON on stdin: {app, round, held_on, format, interviewer, notes, feedback, reflection, rating}
    python3 tracker_db.py event-date -      # JSON on stdin: {id, on_date}  (correct the day of one change)

SQLite, data/pipeline/tracker.db (TRACKER_DB overrides), never in git. The Sheet stays the place where 狀態 is read and
written, by the web page, the mail check, the daily run and by hand; `sync` turns each difference into an event, so no
writer has to know about this file. The date of a change is the dated 求職過程 line that goes with it, else the day it
was noticed. A change back to an earlier stage is a correction: the later events are kept but marked void and do not count.
"""
import datetime as dt
import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sheets_api as S  # noqa: E402

REPO = Path(__file__).resolve().parents[4]
ENDED = "結束追蹤"  # 結束追蹤日期 filled while 狀態 keeps the furthest stage (the tracker's rule after an interview)
OFFER = "收到Offer"
SCHEMA = """
CREATE TABLE IF NOT EXISTS application (
  id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, url TEXT, company TEXT, title TEXT, city TEXT, country TEXT, type TEXT,
  source TEXT, app_dir TEXT, tab TEXT, sheet_row INTEGER, status TEXT, gone INTEGER NOT NULL DEFAULT 0, first_seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stage_event (
  id INTEGER PRIMARY KEY, app INTEGER NOT NULL REFERENCES application(id), status TEXT NOT NULL,
  on_date TEXT,                 -- NULL = nobody wrote the day down
  seen INTEGER NOT NULL,        -- 1 = the day the change was noticed, not a written date
  source TEXT NOT NULL,         -- web | mail | sheet | import
  evidence TEXT NOT NULL,       -- status|date as first recorded: the same line is never added twice
  note TEXT NOT NULL DEFAULT '', void INTEGER NOT NULL DEFAULT 0, recorded_at TEXT NOT NULL,
  UNIQUE (app, evidence));
CREATE TABLE IF NOT EXISTS interview (
  id INTEGER PRIMARY KEY, app INTEGER NOT NULL REFERENCES application(id), round INTEGER NOT NULL, held_on TEXT,
  format TEXT NOT NULL DEFAULT '', interviewer TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
  feedback TEXT NOT NULL DEFAULT '', reflection TEXT NOT NULL DEFAULT '', rating INTEGER, updated_at TEXT NOT NULL,
  UNIQUE (app, round));
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def db_path():
    if os.environ.get("AI_JOB_TRACKER_SHEET_CONFIG") and not (os.environ.get("TRACKER_DB") or os.environ.get("PIPELINE_DATA")):
        raise SystemExit("測試用的 Sheet 不能寫進正式的資料庫:請設 TRACKER_DB")
    return Path(os.environ.get("TRACKER_DB") or Path(os.environ.get("PIPELINE_DATA") or REPO / "data" / "pipeline") / "tracker.db")


def connect(path=None):
    path = Path(path or db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    if new:
        path.chmod(0o600)
    return con


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


# ---- 求職過程 → events -------------------------------------------------------

DAY = re.compile(r"(?<![\d/.])(?:(20\d\d)[-/])?(\d{1,2})(?:-|/{1,2})(\d{1,2})(?![\d/%])")
ROUND = re.compile(r"第\s*([一二三四五1-5])\s*(?:關|輪|次面)|(?<![一-鿿])([一二三四五])面|\b(first|second|third|1st|2nd|3rd)[ -](?:round|interview)", re.I)
ROUND_N = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3}
INTERVIEW = ["第一關面試", "第二關面試", "第三關面試", "第四關面試", "第五關面試"]


def stage_of(text):
    """The stage one dated note tells about, or None (a mail, a rebuilt CV, a referral …)."""
    t = text.strip()
    if re.search(r"主動拒絕|婉拒|withdr", t, re.I):
        return "主動拒絕"
    if S.JOB_CLOSED in t:
        return S.JOB_CLOSED
    if re.search(r"被拒|拒絕(?!信件)|感謝信|感謝函|reject", t, re.I):
        return "被拒絕"
    if re.search(r"收到\s*offer|\boffer\b.*(?:收到|received)", t, re.I):
        return OFFER
    m = ROUND.search(t)
    if m:
        w = (m[1] or m[2] or m[3]).lower()
        return INTERVIEW[(int(w) if w.isdigit() else ROUND_N[w]) - 1]
    if re.search(r"phone call|phone screen|面試(?!準備|預判|包)", t, re.I) and not re.search(r"要|時間不|約|邀", t):
        return INTERVIEW[0]
    if re.search(r"referral|內推|follow-?up|感謝", t, re.I):
        return None
    if re.search(r"\bappl(?:y|ied)\b|投遞|\bsent\b|送出", t, re.I):
        return "履歷送出"
    if re.search(r"(?:CV|letter).*產生|新增\(每日|加入追蹤|從網頁加入", t):
        return "準備中"
    return None


def parse_process(text, today):
    """[(stage, ISO day, source, note)] from the 求職過程 cell. A day without a year is the latest one not after today."""
    out = []
    for line in str(text or "").splitlines():
        days = list(DAY.finditer(line))
        for i, m in enumerate(days):
            note = line[m.end():days[i + 1].start() if i + 1 < len(days) else None].strip(" -:,,、")
            if m[1] and i and not note:
                continue
            stage = stage_of(note)
            if not stage:
                continue
            try:
                day = dt.date(int(m[1] or today[:4]), int(m[2]), int(m[3]))
                if not m[1] and day.isoformat() > today:
                    day = day.replace(year=day.year - 1)
            except ValueError:
                continue
            if day.isoformat() <= today:
                src = "web" if re.search(r"網頁|dashboard", note) else "mail" if "信件自動判讀" in note else "sheet"
                out.append((stage, day.isoformat(), src, note[:200]))
    return out


# ---- sync --------------------------------------------------------------------

def rank(status):
    return S.stage_rank(status)


def grouped(rows):
    """{key: [rows]} — one application per posting address; rows without one are told apart by company + title + order."""
    out, count = {}, {}
    for r in rows:
        if not (r.get("company") or r.get("title")):
            continue
        key = S.job_key(r["url"]) if r.get("url") else None
        if not key:
            pair = S.pair_key(r.get("company"), r.get("title"))
            n = count[(r["tab"], pair)] = count.get((r["tab"], pair), 0) + 1
            key = pair + (f"#{n}" if n > 1 else "")
        out.setdefault(key, []).append(r)
    return out


def sync(con, rows, today=None):
    """Record what changed. Returns {"applications", "new", "changed"}."""
    today = today or S.today()
    groups, stamp = grouped(rows), now()
    known = {r["key"]: dict(r) for r in con.execute("SELECT * FROM application")}
    if known and len(groups) < len(known) * 0.5:
        raise RuntimeError(f"Sheet 只讀到 {len(groups)} 筆,資料庫有 {len(known)} 筆:這次不同步")
    first = not known
    out = {"applications": len(groups), "new": 0, "changed": 0}
    with con:
        for key, rs in groups.items():
            # 投遞表單 is read last and wins; an older tab only adds its dated notes
            lead = rs[-1]
            status = str(lead.get("status") or "").strip() or "準備中"
            val = {"url": lead.get("url") or "", "app_dir": lead.get("app_dir") or "", "tab": lead["tab"], "sheet_row": lead["row"],
                   **{k: next((str(r[k]) for r in reversed(rs) if r.get(k)), "") for k in ("company", "title", "city", "country", "type", "source")}}
            old = known.get(key)
            if old:
                app = old["id"]
                con.execute("UPDATE application SET gone=0, " + ", ".join(f"{k}=:{k}" for k in val) + " WHERE id=:id", {**val, "id": app})
            else:
                out["new"] += 1
                app = con.execute("INSERT INTO application (key, status, first_seen, " + ", ".join(val) + ") VALUES (:key, :status, :seen, "
                                  + ", ".join(f":{k}" for k in val) + ")", {**val, "key": key, "status": status, "seen": today}).lastrowid

            def add(stage, day, source, note="", seen=0):
                con.execute("INSERT OR IGNORE INTO stage_event (app, status, on_date, seen, source, evidence, note, recorded_at) VALUES (?,?,?,?,?,?,?,?)",
                            (app, stage, day, seen, source, f"{stage}|{day or ''}", note, stamp))

            def correct(stage):
                """`stage` was set after the events on record: the ones it contradicts did not happen."""
                a = None if S.is_final(stage) else rank(stage)
                for e in con.execute("SELECT id, status FROM stage_event WHERE app=? AND void=0 AND status<>?", (app, stage)).fetchall():
                    ends = e["status"] == ENDED or (S.is_final(e["status"]) and e["status"] != OFFER)
                    if ends or (a is not None and (rank(e["status"]) or 0) > a):
                        con.execute("UPDATE stage_event SET void=1 WHERE id=?", (e["id"],))

            live = lambda stage: con.execute("SELECT 1 FROM stage_event WHERE app=? AND status=? AND void=0", (app, stage)).fetchone()
            for r in rs:
                for stage, day, source, note in parse_process(r.get("process"), today):
                    # a day without a year was given one when it was first read; a year later it is still that event
                    if con.execute("SELECT 1 FROM stage_event WHERE app=? AND evidence LIKE ?", (app, f"{stage}|____{day[4:]}")).fetchone():
                        continue
                    add(stage, day, "import" if first else source, note)
                    if old and "(網頁)" in note:
                        correct(stage)  # chosen on the page, also when it was changed twice between two syncs
                if r.get("status") == "準備中" and not live("準備中") and S.to_date(r.get("date")):
                    add("準備中", str(r["date"])[:10], "import" if first else "sheet")
            moved = old and old["status"] != status
            if moved:
                out["changed"] += 1
                a, b = rank(status), rank(old["status"])
                if (b is not None and a is not None and a < b) or S.is_final(old["status"]):
                    correct(status)
                con.execute("UPDATE application SET status=? WHERE id=?", (status, app))
            if not live(status):
                # written down today but taken back once: valid again
                again = con.execute("UPDATE stage_event SET void=0 WHERE app=? AND status=? AND on_date=?", (app, status, today)).rowcount
                if not again:
                    add(status, today if moved else None, "import" if first else "sheet", seen=1 if moved else 0)
            end = S.to_date(lead.get("end_date"))
            if end and not S.is_final(status) and not any(live(x) for x in (*S.FINAL_STATUSES, ENDED)):
                add(ENDED, end.iso if hasattr(end, "iso") else str(lead["end_date"])[:10], "import" if first else "sheet")
            if not old and any(lead.get(k) for k in ("interview_notes", "interview_reflection", "interview_feedback")):
                top = max([INTERVIEW.index(e["status"]) + 1 for e in con.execute("SELECT status FROM stage_event WHERE app=? AND void=0", (app,))
                           if e["status"] in INTERVIEW], default=1)
                con.execute("INSERT OR IGNORE INTO interview (app, round, notes, reflection, feedback, updated_at) VALUES (?,?,?,?,?,?)",
                            (app, top, lead.get("interview_notes") or "", lead.get("interview_reflection") or "",
                             lead.get("interview_feedback") or "", stamp))
        for key, a in known.items():
            if key not in groups and not a["gone"]:
                con.execute("UPDATE application SET gone=1 WHERE id=?", (a["id"],))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('synced_at', ?)", (stamp,))
    return out


def backup(con, keep=14):
    """One copy a day next to the file: the interview notes are not only in the Sheet."""
    folder = Path(con.execute("PRAGMA database_list").fetchone()[2]).parent / "tracker_backup"
    folder.mkdir(exist_ok=True)
    target = folder / f"tracker_{S.today()}.db"
    target.unlink(missing_ok=True)
    with closing(sqlite3.connect(target)) as copy:
        con.backup(copy)
    target.chmod(0o600)
    for old in sorted(folder.glob("tracker_*.db"))[:-keep]:
        old.unlink()


def dump(con):
    apps = {r["id"]: {**{k: r[k] for k in ("id", "url", "company", "title", "city", "country", "type", "source", "app_dir", "status", "tab")},
                      "events": [], "interviews": []} for r in con.execute("SELECT * FROM application WHERE gone=0")}
    for e in con.execute("SELECT * FROM stage_event WHERE void=0 ORDER BY on_date IS NULL, on_date, id"):
        if e["app"] in apps:
            apps[e["app"]]["events"].append({"id": e["id"], "status": e["status"], "date": e["on_date"], "seen": bool(e["seen"]), "source": e["source"], "note": e["note"]})
    for i in con.execute("SELECT * FROM interview ORDER BY round"):
        if i["app"] in apps:
            apps[i["app"]]["interviews"].append({k: i[k] for k in ("round", "held_on", "format", "interviewer", "notes", "feedback", "reflection", "rating")})
    meta = con.execute("SELECT value FROM meta WHERE key='synced_at'").fetchone()
    return {"applications": list(apps.values()), "synced_at": meta[0] if meta else None}


# ---- edits from the web page -------------------------------------------------

def day(v):
    if v in (None, ""):
        return None
    try:
        return dt.date.fromisoformat(str(v)).isoformat()
    except ValueError:
        raise SystemExit("日期格式要是 YYYY-MM-DD")


def save_interview(con, j):
    """Keep the notes of one round; returns what the Sheet row needs (push: interview_note)."""
    app = con.execute("SELECT * FROM application WHERE id=?", (int(j.get("app") or 0),)).fetchone()
    n = int(j.get("round") or 0)
    if app is None or not 1 <= n <= 5:
        raise SystemExit("找不到這個申請或這一關")
    rating = int(j["rating"]) if j.get("rating") not in (None, "") else None
    if rating is not None and not 1 <= rating <= 5:
        raise SystemExit("自評要是 1 到 5")
    text = {k: str(j.get(k) or "").strip()[:8000] for k in ("format", "interviewer", "notes", "feedback", "reflection")}
    last = con.execute("SELECT held_on, notes, feedback, reflection FROM interview WHERE app=? AND round=?", (app["id"], n)).fetchone()
    with con:
        con.execute("INSERT INTO interview (app, round, held_on, format, interviewer, notes, feedback, reflection, rating, updated_at) "
                    "VALUES (:app,:round,:held_on,:format,:interviewer,:notes,:feedback,:reflection,:rating,:at) ON CONFLICT (app, round) DO UPDATE SET "
                    "held_on=:held_on, format=:format, interviewer=:interviewer, notes=:notes, feedback=:feedback, reflection=:reflection, rating=:rating, updated_at=:at",
                    {**text, "app": app["id"], "round": n, "held_on": day(j.get("held_on")), "rating": rating, "at": now()})
    return {"tab": app["tab"], "row": app["sheet_row"], "company": app["company"], "title": app["title"], "url": app["url"],
            "before": dict(last) if last else {}, "round": n, "held_on": day(j.get("held_on")),
            **{k: text[k] for k in ("notes", "feedback", "reflection")}}


def set_event_date(con, j):
    with con:
        n = con.execute("UPDATE stage_event SET on_date=?, seen=0 WHERE id=? AND void=0", (day(j.get("on_date")), int(j.get("id") or 0))).rowcount
    if not n:
        raise SystemExit("找不到這筆紀錄")
    return {"ok": True}


def main(args):
    live = "--live" in args
    args = [a for a in args if a != "--live"]
    cmd = args[0] if args else ""
    with closing(connect()) as con:
        if cmd == "sync":
            if not live and not os.environ.get("AI_JOB_TRACKER_SHEET_CONFIG"):
                sys.exit("預設不連正式 Google Sheet:加 --live")
            import push_to_sheet as sheet
            out = sync(con, sheet.pipeline("tracker_rows")["rows"])
            backup(con)
        elif cmd == "dump":
            out = dump(con)
        elif cmd == "interview":
            out = save_interview(con, json.load(sys.stdin))
        elif cmd == "event-date":
            out = set_event_date(con, json.load(sys.stdin))
        else:
            sys.exit(__doc__)
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
