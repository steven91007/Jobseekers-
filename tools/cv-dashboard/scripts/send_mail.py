#!/usr/bin/env python3
"""Send ONE prepared mail through Gmail, at most once. Called by server/hm.ts after the candidate confirmed the preview.

    send_mail.py check                    may this Google login send?
    send_mail.py send <dir>               <dir>/mail.json {jd, to, subject, body, files:[{name, sha256}]} + the files
    send_mail.py bounce <jd> <to>         did that mail come back? {"state": none|other|no, "text"}; none = no such address
    send_mail.py look <jd> <to>           a send with unknown end: is the mail in Gmail's Sent folder?

One row per (application, recipient) in data/hm/sent.sqlite is reserved before Gmail is called; it is never reused on its
own. No retries: an error after delivery would send a second mail. Output: one JSON line {"state": sent|unknown|failed|already}.
"""
import base64
import email
import hashlib
import json
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "daily-job-tracker" / "scripts"))
API = os.environ.get("HM_GMAIL_API", "https://gmail.googleapis.com/gmail/v1/users/me/messages")
DB = Path(os.environ.get("HM_SENT_DB") or ROOT / "tools" / "cv-dashboard" / "data" / "hm" / "sent.sqlite")
ADDRESS = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24}$")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def done(state, **more):
    print(json.dumps({"state": state, **more}, ensure_ascii=False))
    sys.exit(0)


def token():
    if "HM_GMAIL_API" in os.environ:  # tests: a local server, never the real login
        return "test"
    import google_auth
    return google_auth.Http().token()


def call(method, url, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=20, isolation_level=None)
    os.chmod(DB, 0o600)
    con.execute("CREATE TABLE IF NOT EXISTS mails(jd TEXT, recipient TEXT, state TEXT, subject TEXT, gmail_id TEXT, at TEXT, PRIMARY KEY(jd, recipient))")
    return con


def send(folder):
    m = json.loads((folder / "mail.json").read_text(encoding="utf-8"))
    to, subject, body = m["to"], m["subject"], m["body"]
    if not ADDRESS.match(to):
        done("failed", error="收件地址格式不對")
    if re.search(r"[\r\n]", subject) or not subject.strip() or not body.strip():
        done("failed", error="主旨或內文不對")
    msg = EmailMessage()
    msg["To"], msg["Subject"], msg["Message-ID"] = to, subject, f"<{uuid.uuid4()}@mail.gmail.com>"
    msg.set_content(body)
    for f in m["files"]:
        raw = (folder / Path(f["name"]).name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != f["sha256"]:
            done("failed", error=f"附件 {f['name']} 和確認時不一樣")
        msg.add_attachment(raw, maintype="application", subtype="pdf", filename=f["name"])
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    try:
        token()  # a login problem shows before the address is reserved
    except Exception as e:
        done("failed", error=str(e)[:200])
    con = db()
    try:
        con.execute("INSERT INTO mails VALUES(?,?,?,?,?,?)", (m["jd"], to.lower(), "sending", subject, "", now()))
    except sqlite3.IntegrityError:
        row = con.execute("SELECT state, at FROM mails WHERE jd=? AND recipient=?", (m["jd"], to.lower())).fetchone()
        done("already", was=row[0], at=row[1])
    where = (m["jd"], to.lower())
    try:
        out = call("POST", f"{API}/send", {"raw": raw})
    except urllib.error.HTTPError as e:
        text = e.read()[:300].decode("utf-8", "replace")
        if 400 <= e.code < 500 and e.code != 408:  # refused: nothing was sent, another try is allowed
            con.execute("DELETE FROM mails WHERE jd=? AND recipient=?", where)
            done("failed", error=f"Gmail 拒絕({e.code}):{text}")
        con.execute("UPDATE mails SET state='unknown' WHERE jd=? AND recipient=?", where)
        done("unknown", error=f"Gmail 回 {e.code}")
    except Exception as e:
        con.execute("UPDATE mails SET state='unknown' WHERE jd=? AND recipient=?", where)
        done("unknown", error=str(e)[:200])
    at = now()
    con.execute("UPDATE mails SET state='sent', gmail_id=?, at=? WHERE jd=? AND recipient=?", (out.get("id", ""), at, *where))
    done("sent", at=at, id=out.get("id", ""))


def look(jd, to):
    con = db()
    row = con.execute("SELECT state, subject, at FROM mails WHERE jd=? AND recipient=?", (jd, to.lower())).fetchone()
    if not row:
        done("failed", error="沒有這封信的紀錄")
    if row[0] == "sent":
        done("sent", at=row[2])
    q = urllib.parse.urlencode({"q": f'in:sent to:{to} subject:"{row[1]}" newer_than:30d', "maxResults": 5})
    hits = call("GET", f"{API}?{q}").get("messages") or []
    if hits:
        con.execute("UPDATE mails SET state='sent', gmail_id=? WHERE jd=? AND recipient=?", (hits[0]["id"], jd, to.lower()))
        done("sent", at=row[2])
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(row[2])).total_seconds()
    if age < 120:  # the Sent folder can lag behind
        done("unknown", error="寄件備份裡還沒有,請過兩分鐘再查")
    con.execute("DELETE FROM mails WHERE jd=? AND recipient=?", (jd, to.lower()))
    done("failed", error="寄件備份裡沒有這封信,可以再寄")


NO_ADDRESS = re.compile(r"\b5\.1\.(?:0|1|6|10)\b|user unknown|unknown user|no such user|(?:does not|doesn't) exist|address (?:could not|couldn't) be found|recipient (?:address rejected: access denied|not ?found)", re.I)


def report(msg, to):
    """What a delivery report says about `to`: none | other, or None when it is no final refusal (a delay, other mail)."""
    parts = [p for p in msg.walk() if p.get_content_type() == "message/delivery-status"]
    for part in parts:
        for s in part.get_payload():
            who = [str(s.get(k, "")).split(";")[-1].strip().strip("<>").lower() for k in ("Final-Recipient", "Original-Recipient")]
            if str(s.get("Action", "")).strip().lower() != "failed" or to.lower() not in who:
                continue
            why = " ".join(str(s.get("Diagnostic-Code") or s.get("Status") or "").split())
            # 5.7.x is a policy refusal, whatever its text says
            return ("none" if NO_ADDRESS.search(why) and not re.search(r"\b5\.7\.\d", why) else "other"), why[:200]
    return None


def bounce(jd, to):
    row = db().execute("SELECT at FROM mails WHERE jd=? AND recipient=?", (jd, to.lower())).fetchone()
    if not row:
        done("no")
    since = int(datetime.fromisoformat(row[0]).timestamp()) - 60
    q = urllib.parse.urlencode({"q": f'in:anywhere -in:sent "{to}" after:{since}', "maxResults": 10})
    for hit in call("GET", f"{API}?{q}").get("messages") or []:
        raw = call("GET", f"{API}/{hit['id']}?format=raw").get("raw", "")
        msg = email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        if not re.match(r"mailer-daemon@|postmaster@|microsoftexchange", parseaddr(str(msg["From"]))[1], re.I):
            continue
        found = report(msg, to)
        if found:
            done(found[0], text=found[1])
    done("no")


def check():
    if "HM_GMAIL_API" in os.environ:
        done("ok")
    import google_auth
    done("ok" if google_auth.GMAIL_MODIFY in google_auth.granted_scopes() else "no")


if __name__ == "__main__":
    a = sys.argv[1:]
    {"send": lambda: send(Path(a[1])), "look": lambda: look(a[1], a[2]), "bounce": lambda: bounce(a[1], a[2]), "check": check}[a[0]]()
