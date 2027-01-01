#!/usr/bin/env python3
"""What waits for the candidate: mails that ask for another form ("we want to ask you a few more questions … complete the
form"), other company mails that need a look, and the interviews of the next 7 days.

    python3 form_mail.py scan [--days 14] [--dry] [--apply]   # read Gmail + Calendar, update the list, print it as JSON
    python3 form_mail.py done ID [--undo]           # the candidate filled it in (ID = Gmail message id, or cal… for an interview)

The list is data/morning/form_requests.json (gitignored, chmod 600; env FORM_MAIL_FILE); the 職缺 page (forms) and
the bell (everything) of the CV dashboard show it. Runs every day at 00:30 (launchd job `forms`) and from the page's 檢查信箱 button. Forms are found by
regex; what a company's mail says (rejection, invitation …) is judged like in the morning run: Jev, with its answers cached and
shared, or regex without a key. No mail text goes into the list. A form is never opened, filled or submitted.
--apply (the 00:30 run): the morning run's auto-apply, every night: a 狀態 that Jev is ≥ 95 % sure of (rejection, invitation, receipt)
is written to the Sheet under the same checks (references/inbox_rules.md). The page's button never writes one.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import fcntl
import hashlib
import html
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import morning as M  # noqa: E402

KEEP_DAYS = {"form": 90, "mail": 21, "ack": 21}
RATE_RE = re.compile(r"rate your|feedback|survey|問卷|滿意度", re.I)
# An "if you have any further questions" line must not match: the questions have to be ours to answer.
FORM_RE = re.compile(
    r"ask you (a few|a couple( of)?|some|several|additional|more|further|the following)\b[^.?!]{0,30}questions?|"
    r"(have|with) (a few|a couple( of)?|some|several) (more |additional |further |follow[- ]?up |quick |short )*questions for you|"
    r"\banswer(ing)? (the |these |our |a few |a couple( of)? |some |several |following |additional |more |further |short |quick |screening |follow[- ]?up )+questions?|"
    r"\b(complete|fill (in|out)|submit) (the |this |our |a |an |following |short |brief |quick |online |attached |linked |application |additional |screening |pre-?screening |candidate )+(form|questionnaire)\b|"
    r"\b(fragebogen|formular)\b[^.?!]{0,60}(ausfüllen|auszufüllen|beantworten)|"
    r"(folgenden?|einige|ein paar|weitere) (weitere |kurze )?fragen (zu )?beantworten", re.I)
# not about the application itself, or nothing left to do
NOT_RE = re.compile(r"candidate experience|(feedback|satisfaction|experience|diversity) (survey|form|questionnaire)|"
                    r"rate your experience|how did we do|zufriedenheit|"
                    r"thank(s| you) for (completing|filling|submitting|answering)", re.I)
FORM_HOSTS = ["typeform.com", "tally.so", "jotform.com", "forms.gle", "forms.office.com", "forms.cloud.microsoft"]
FORM_PATH = re.compile(r"/(q|questions?|questionnaires?|forms?|surveys?|screening|fragebogen)(/|$|\?)", re.I)
NOT_LINK = re.compile(r"unsubscribe|privacy|abmelden|\.(png|jpe?g|gif|svg|css)(\?|$)", re.I)


def store_path() -> Path:
    return Path(os.environ.get("FORM_MAIL_FILE") or M.PIPE_DATA.parent / "morning" / "form_requests.json")


def load(path: Path) -> dict:
    """A damaged file stops the run: writing over it would lose what was marked done."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"checked": None, "items": []}


class Locked:
    """The 00:30 run and the page may write at the same time."""

    def __enter__(self):
        p = store_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(p.with_suffix(".lock"), "w")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return p

    def __exit__(self, *_):
        self.f.close()


def save(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def raw_text(payload: dict) -> str:
    """Every text part with its markup, so that href targets are kept."""
    out, stack = [], [payload or {}]
    while stack:
        part = stack.pop(0)
        if str(part.get("mimeType", "")).startswith("text/") and part.get("body", {}).get("data"):
            out.append(base64.urlsafe_b64decode(part["body"]["data"] + "==").decode("utf-8", "replace"))
        stack += part.get("parts") or []
    return "\n".join(out)


def form_link(raw: str, doms: list[str]) -> str:
    """The form's address, only on a known recruiting or form service over https; "" = open the mail instead."""
    for u in dict.fromkeys(re.findall(r"https://[^\s\"'<>()\]]+", html.unescape(raw))):
        u = u.rstrip(".,;")
        try:
            parts = urlsplit(u)
            host = (parts.hostname or "").lower()
        except ValueError:
            continue
        if NOT_LINK.search(u) or parts.username:
            continue
        on = lambda ds: any(host == d or host.endswith("." + d) for d in ds)
        if on(FORM_HOSTS) or (host == "docs.google.com" and parts.path.startswith("/forms/")) or (on(doms) and FORM_PATH.search(parts.path)):
            return u
    return ""


def asks_for_form(text: str) -> bool:
    return bool(FORM_RE.search(text)) and not NOT_RE.search(text) and M.classify(text)[0] not in ("rejection", "offer")


def find(mails: list[dict], rows: list[dict], apps: list[dict], doms: list[str], full) -> list[dict]:
    """full(id) -> the Gmail payload with its parts. Kept: a mail of a recruiting service or a tracked company."""
    match, out = M.company_matcher(rows, apps), []
    for m in mails:
        if M.is_job_alert(m) or M.LI_MSG_FROM.search(m.get("from") or ""):
            continue
        mp = M.mail_parts(m, doms)
        hit = match(mp["display"] + " " + mp["text"], "" if mp["via_ats"] else mp["dom"],
                    M.ats_subdomain(mp["dom"], doms) if mp["via_ats"] else "")
        if not (hit or mp["via_ats"]):
            continue
        payload = None
        if not m.get("body"):   # fetch_gmail read only the snippet
            payload = full(m["id"])
            mp["text"] += " " + M.body_text(payload)
        if not asks_for_form(mp["text"]):
            continue
        hit, _ = M.refine_row(hit, mp["text"], m.get("subject") or "", rows)
        same = [a for a in apps if hit and M.norm_co(a["company"]) == M.norm_co(hit["company"])]
        named = [a for a in same if M.clean_title(a["title"]) == M.clean_title(hit.get("title"))]
        app = named[0] if named else same[0] if len(same) == 1 else None
        sender = re.sub(r"<.*?>|\"", "", mp["from"]).strip()
        out.append({"id": m["id"], "kind": "form", "url": (hit.get("url") or "") if hit else "", "date": str(m.get("date") or "")[:16], "subject": m.get("subject") or "",
                    "company": hit["company"] if hit else sender, "title": (hit.get("title") or "") if hit else "",
                    "jd": app["jd"] if app else None, "status": (hit.get("status") or "") if hit else "",
                    "link": form_link(raw_text(payload or full(m["id"])), doms)})
    return out


def company_mails(kept: list[dict], rows: list[dict]) -> list[dict]:
    """Of the mails morning.inbox() kept, those about an open application the candidate has to read: what = offer | interview |
    rejection | request | reply (anything else from a company that is interviewing). kind "ack": the company has the application,
    but the Sheet still says 準備中."""
    url = {(r["tab"], r["row"]): r.get("url") or "" for r in rows}
    out = []
    for m in kept:
        status = m["status"] or ""
        if not m["company"] or "拒絕" in status or "關閉" in status or m["kind"] == "message" or RATE_RE.search(m["subject"] or ""):
            continue
        kind, what = "mail", m["kind"]
        if what == "ack":
            if status not in ("", "準備中"):
                continue
            kind = "ack"
        elif what in ("other", "review"):
            if "面試" not in status:
                continue
            what = "reply"
        sure = m.get("classifier") in ("jev", "linkedin") and (m.get("prob") or 0) >= M.AUTO_MIN_PROB and not m.get("company_unsure") \
            and not m.get("row_unsure")
        out.append({"id": m["id"], "kind": kind, "what": what, "sure": sure, "date": "", "subject": m["subject"] or "", "company": m["company"],
                    "title": m["title"] or "", "jd": m["jd"], "status": status, "link": "", "url": url.get((m["tab"], m["row"]), "")})
    return out


def interviews(events: list[dict], today: dt.date, rows: list[dict], con) -> list[dict]:
    out = []
    for e in events:
        c = M.calendar([e], today, rows, con)
        for x in c["today"] + c["week"]:
            start = M.to_dt(e["start"]).isoformat()[:16]
            out.append({"id": "cal" + hashlib.sha1(f"{start}{x['summary']}".encode()).hexdigest()[:16], "kind": "interview", "date": start,
                        "subject": x["summary"] or "", "company": x["company"] or x["summary"] or "", "title": "", "jd": x["jd"],
                        "status": "", "link": "", "url": ""})
    return out


def merge(old: dict, found: list[dict], now: dt.datetime) -> dict:
    """New mails are added; what the candidate marked stays."""
    items = {x["id"]: {"kind": "form", **x} for x in old.get("items", []) if x.get("kind") != "interview"}
    past = {x["id"]: x.get("done") for x in old.get("items", [])}   # the calendar is read whole: a moved interview goes
    for f in found:
        items[f["id"]] = {**f, "done": past.get(f["id"])}
    oldest = {k: (now - dt.timedelta(days=d)).date().isoformat() for k, d in KEEP_DAYS.items()}
    kept = [x for x in items.values() if x["date"][:10] >= oldest.get(x["kind"], "")]
    return {"checked": now.isoformat(timespec="seconds"), "items": sorted(kept, key=lambda x: x["date"], reverse=True)}


def scan(days: int, dry: bool, apply: bool = False) -> dict:
    now = dt.datetime.now(M.TZ)
    con = M.ro_connect()
    rows, apps = M.tracker_rows(), M.applications(con)
    http = M.google_http("gmail")
    full = lambda i: http.request("GET", f"{M.GMAIL}/{i}?format=full").get("payload", {})
    mails = M.fetch_gmail(now.date() - dt.timedelta(days=days), rows)
    found = find(mails, rows, apps, M.ats_domains(), full)
    client = M.jev_client_or_none()
    kept, forms, when = M.inbox(mails, rows, con, "jev" if client else "regex", client), {x["id"] for x in found}, {m["id"]: m["date"][:16] for m in mails}
    if client:
        if dry:
            print("會改的狀態:" + ("、".join(f"{m['company']} → {m['proposed_status']}" for m in M.auto_plan(kept)[0]) or "沒有"), file=sys.stderr)
        elif apply:
            res = M.auto_apply(kept)
            print("已改狀態:" + ("、".join(f"{m['company']} → {m['applied']}" for m in res["applied"]) or "沒有"), file=sys.stderr)
            for e in res["errors"]:
                print(f"狀態沒有改成:{e}", file=sys.stderr)
    found += [{**x, "date": when[x["id"]]} for x in company_mails(kept, rows) if x["id"] not in forms]
    try:
        found += interviews(M.fetch_calendar(now.date()), now.date(), rows, con)
    except Exception as e:  # the mails still count; the interviews known so far stay
        print(f"行事曆沒有讀到:{str(e)[:200]}", file=sys.stderr)
        found += [x for x in load(store_path())["items"] if x.get("kind") == "interview"]
    # checked = after the writes above: the page reads the Sheet again when its copy is older
    extra = {"followups": len(M.followups(now.date(), rows, con)["due"]), "checked": dt.datetime.now(M.TZ).isoformat(timespec="seconds")}
    if dry:
        return {**merge({}, found, now), **extra}
    with Locked() as p:
        data = {**merge(load(p), found, now), **extra}
        save(p, data)
    return data


def mark(mail_id: str, undo: bool) -> dict:
    with Locked() as p:
        data = load(p)
        hit = next((x for x in data["items"] if x["id"] == mail_id), None)
        if not hit:
            sys.exit("找不到這封信")
        hit["done"] = None if undo else dt.datetime.now(M.TZ).isoformat(timespec="seconds")
        save(p, data)
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan")
    p.add_argument("--days", type=int, default=14)
    p.add_argument("--dry", action="store_true", help="print only, write nothing")
    p.add_argument("--apply", action="store_true", help="also write the 狀態 changes Jev is sure of")
    p = sub.add_parser("done")
    p.add_argument("id")
    p.add_argument("--undo", action="store_true")
    a = ap.parse_args(argv)
    try:
        data = mark(a.id, a.undo) if a.cmd == "done" else scan(a.days, a.dry, a.apply)
    except Exception as e:  # login, network, damaged file: one line, no traceback
        print(f"信箱檢查失敗:{type(e).__name__}: {str(e)[:200]}", file=sys.stderr)
        return 2
    print(json.dumps(data, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
