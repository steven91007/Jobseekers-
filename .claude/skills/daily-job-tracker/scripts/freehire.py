"""freehire.me as a second source for the daily search (2026-11-09, from ai-job-search's freehire-search skill).

A public JSON API over ~50 ATS platforms, no key: `GET /api/v1/agent/jobs/search` returns the full description in
the same call, so this source costs no model call and no page fetch. It is a personal project with no SLA: any
failure returns no jobs plus an error that the daily summary shows; the run never stops on it.

Queries: AI / ML / LLM titles, Python backend / platform titles, and German job titles (KI-Ingenieur,
Softwareentwickler Python …). A German title does not mean the job needs German; `posting_language=en` keeps only
postings written in English and german_gate.py still reads each JD. Countries DE / NL / IE / GB, the last N days.
Titles at Staff / Lead / Principal / Head / Director / Manager level (and internships) are dropped here, the same
rule as the skill. Each country is queried on its own: one combined query let ~900 UK hits crowd Germany out of the
top 50 (2026-11-09: 2 DE jobs combined, 28 per country). Aggregator redirect pages with a truncated description
(whatjobs, adzuna) are dropped. At most PIPELINE_FREEHIRE_MAX (25) jobs a day reach scoring, Germany first, then
NL, IE, UK, newest first; the rest are counted, not scored.

    python3 freehire.py [--hours 48] [--json]      # print what today's run would add (read-only)
Env: FREEHIRE_API_URL (self-hosted instance), PIPELINE_FREEHIRE=0 turns the source off in daily_pipeline.py.
"""
import argparse
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("FREEHIRE_API_URL", "https://freehire.me").rstrip("/") + "/api/v1/agent/jobs/search"
UA = "job-pipeline (personal use; freehire source)"
COUNTRIES = {"de": "德國", "nl": "荷蘭", "ie": "愛爾蘭", "gb": "英國"}
QUERIES = [  # uppercase OR, at most 5 alternatives per query (the API's limit)
    "title:AI engineer OR title:machine learning engineer OR title:ML engineer OR title:LLM engineer OR title:applied AI",
    "title:AI platform OR title:MLOps OR title:agent engineer OR title:GenAI OR title:computer vision engineer",
    "title:python developer OR title:python engineer OR title:backend engineer OR title:platform engineer OR title:automation engineer",
    "title:KI-Ingenieur OR title:KI Engineer OR title:KI-Entwickler OR title:Softwareentwickler KI OR title:Machine Learning Ingenieur",
    "title:Softwareentwickler Python OR title:Python-Entwickler OR title:Backend-Entwickler OR title:KI-Softwareentwickler OR title:Data Engineer KI",
]
EXCLUDED_TITLE = re.compile(
    r"\b(?:staff|lead|principal|head of|director|vp|vice president|distinguished|founding|tech lead|team lead|"
    r"engineering manager|manager|leader|leiter\w*|teamleitung|intern|internship|placement|werkstudent\w*|praktik\w*|"
    r"apprentice\w*|graduate)\b", re.I)
# freehire's title: match is loose ("title:AI platform" returned a FinTech sales role): the title must name the work
RELEVANT = re.compile(
    r"\b(?:ai|ki|ml|machine learning|deep learning|llm|genai|gen ai|agent\w*|agentic|mlops|computer vision|nlp|"
    r"data scien\w*|python|backend|back[- ]end|platform|automation|devops|software (?:engineer|developer)|"
    r"softwareentwickler\w*|\w*entwickler|\w*ingenieur)\b", re.I)
OFF_ROLE = re.compile(r"\b(?:analyst|sales|marketing|tester|testing|qa|support|speakers?|recruit\w*|account|business development|bdr)\b", re.I)
AGGREGATORS = re.compile(r"(?:^|\.)(?:whatjobs\.com|adzuna\.[a-z.]+)$", re.I)  # redirect pages, ~500-character text
EXCLUDED_SENIORITY = {"staff", "principal", "lead", "director", "executive", "manager", "head", "vp"}
MODES = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}
JD_LIMIT = 20000


def get(params, timeout=30, retries=3):
    """One API call. 429 / 5xx are retried (Retry-After honoured, ≤ 8 s); a connection error fails fast."""
    url = API + "?" + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if attempt < retries and (e.code == 429 or e.code >= 500):
                wait = e.headers.get("Retry-After") if e.headers else None
                time.sleep(min(8.0, float(wait) if wait and wait.isdigit() else 2.0 ** attempt))
                continue
            raise


def clean_url(u):
    """Drop utm_* tracking parameters, keep the ones that identify the job (gh_jid …)."""
    p = urllib.parse.urlsplit(u or "")
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(q), ""))


def to_job(j):
    """A freehire job → the daily search's job shape, or None when the skill's rules exclude it."""
    title, url = str(j.get("title") or "").strip(), str(j.get("url") or "").strip()
    enr = j.get("enrichment") or {}
    if not title or not re.match(r"https?://", url) or EXCLUDED_TITLE.search(title):
        return None
    if not RELEVANT.search(title) or OFF_ROLE.search(title):
        return None
    if AGGREGATORS.search(urllib.parse.urlsplit(url).netloc):
        return None
    if str(enr.get("seniority") or "").lower() in EXCLUDED_SENIORITY or j.get("requires_clearance") or enr.get("requires_clearance"):
        return None
    country = next((COUNTRIES[c] for c in (j.get("countries") or []) if c in COUNTRIES), None)
    if not country:
        return None
    cities = j.get("cities") or []
    posted = str(j.get("posted_at") or "")[:10] or None
    return {"company": str(j.get("company") or "").strip(), "title": title, "url": clean_url(url),
            "city": cities[0] if cities else str(j.get("location") or "").split(",")[0].strip(),
            "country": country, "mode": MODES.get(str(j.get("work_mode") or "").lower(), "未註明"),
            "posted": posted, "linkedin_url": "", "jd": str(j.get("description") or "")[:JD_LIMIT], "source": "freehire"}


def search(hours=48, queries=QUERIES, countries=COUNTRIES, limit=50, cap=None, getter=get, log=print):
    """{jobs, errors, raw, by_country, dropped}: each country queried on its own, deduped by URL, at most `cap`
    jobs (default PIPELINE_FREEHIRE_MAX = 25), Germany first, newest first within a country. Never raises."""
    cap = cap if cap is not None else int(os.environ.get("PIPELINE_FREEHIRE_MAX") or 25)
    days = max(1, math.ceil(hours / 24))
    found, seen, errors, raw, by_country = {c: [] for c in countries}, set(), [], 0, {}
    for c in countries:
        for q in queries:
            params = {"q": q, "countries": [c], "posted_within_days": days, "limit": limit,
                      "description_format": "text", "posting_language": "en"}
            try:
                data = (getter(params) or {}).get("data") or []
            except Exception as e:  # outage / API change: report, never stop the run
                errors.append(f"{c} {q[:30]}…: {str(e)[:120]}")
                continue
            raw += len(data)
            for j in data:
                job = to_job(j)
                if not job:
                    continue
                key = re.sub(r"^https?://(www\.)?", "", job["url"].split("#")[0].split("?")[0]).rstrip("/").lower()
                if key in seen:
                    continue
                seen.add(key)
                found[c].append(job)
        by_country[countries[c]] = len(found[c])
    jobs = []
    for c in countries:  # dict order = priority: DE, NL, IE, GB
        jobs += sorted(found[c], key=lambda j: j["posted"] or "", reverse=True)
    kept, dropped = jobs[:cap], len(jobs) - min(cap, len(jobs))
    log(f"freehire: {raw} 筆結果,{len(jobs)} 筆符合條件 {by_country},取 {len(kept)} 筆評分"
        + (f",{len(errors)} 個查詢失敗" if errors else ""))
    return {"jobs": kept, "errors": errors, "raw": raw, "by_country": by_country, "dropped": dropped}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=int, default=48)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = search(a.hours, log=lambda m: print(m, file=sys.stderr))
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for j in res["jobs"]:
            print(f"{j['posted'] or '—'} · {j['company'] or '(no company)'} · {j['title']} · {j['city']} {j['country']} · {j['url']}")
        for e in res["errors"]:
            print("error:", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
