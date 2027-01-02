"""freehire.me as a second source for the daily search (2026-11-09, from ai-job-search's freehire-search skill).

A public JSON API over ~50 ATS platforms, no key: `GET /api/v1/agent/jobs/search` returns the full description in
the same call, so this source costs no model call and no page fetch. It is a personal project with no SLA: any
failure returns no jobs plus an error that the daily summary shows; the run never stops on it.

Queries: AI / ML / LLM titles, Python backend / platform titles, and German job titles (KI-Ingenieur,
Softwareentwickler Python …). A German title does not mean the job needs German; `posting_language=en` keeps only
postings written in English and german_gate.py still reads each JD. Countries DE / NL / IE / GB / AU and Abu Dhabi / Dubai, the last N days.
Titles at Staff / Lead / Principal / Head / Director / Manager level (and internships) are dropped here, the same
rule as the skill. Each country is queried on its own: one combined query let ~900 UK hits crowd Germany out of the
top 50 (2026-11-09: 2 DE jobs combined, 28 per country). Aggregator redirect pages with a truncated description
(whatjobs, adzuna) are dropped. At most PIPELINE_FREEHIRE_MAX (25) jobs a day reach scoring, Germany first, then
NL, IE, UK, newest first; the rest are counted, not scored. Australia (candidate, 2026-12-25) has 5 places of its own:
as the last country it would never get one of the 25. Abu Dhabi and Dubai (candidate, 2027-01-01) have 5 each, and each
is asked for on its own, or Dubai (twice as many jobs) would crowd Abu Dhabi out. By city only: the API joins a country and a city with OR.
Ireland has 6 and the UK 10 since the candidate asked for more jobs there (2027-01-01): of 42 fitting UK jobs that day, most lost
their place to Germany. Large employers are asked for by name in bigco.py.

Since 2026-11-27 the API leaves `url` empty and offers only a redirect (/api/v1/go/…) that robots.txt closes to programs.
direct_url() builds the posting's own link from `source` + `external_id`; where that is not possible the job's freehire
page is the link. Before this fix (2026-12-25) every job without a url was dropped: four weeks with 0 jobs.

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
from concurrent.futures import ThreadPoolExecutor

API = os.environ.get("FREEHIRE_API_URL", "https://freehire.me").rstrip("/") + "/api/v1/agent/jobs/search"
UA = "job-pipeline (personal use; freehire source)"
COUNTRIES = {"de": "德國", "nl": "荷蘭", "ie": "愛爾蘭", "gb": "英國", "au": "澳洲", "ae": "阿聯酋"}
CITIES = {"ae": [["Abu Dhabi", "Abu Dhabi Emirate", "Abu Dhabi City", "Masdar City"],  # only these two cities, one query each
                 ["Dubai", "Dubai Internet City", "Dubai Silicon Oasis", "Dubai International Financial Centre", "Business Bay"]]}
OWN_PLACES = {"愛爾蘭": 6, "英國": 10, "澳洲": 5, "Abu Dhabi": 5, "Dubai": 5}  # jobs a day and source, outside the shared cap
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
AGGREGATOR_SOURCES = re.compile(r"^(?:whatjobs|adzuna|careerjet)\b", re.I)
MODES = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}
JD_LIMIT = 20000


WORK = re.compile(r"\b(?:engineer\w*|engineering|developer|scientist|architect|researcher|programmer|technical staff|sre|"
                  r"\w*entwickler\w*|\w*ingenieur\w*|\w*architekt\w*)\b", re.I)
CORE = re.compile(r"\b(?:ai|ki|ml|machine learning|deep learning|llms?|genai|gen ai|generative|agents?|agentic|mlops|computer vision|"
                  r"nlp|python|back[- ]?end|platform|automation|integrations?|devops|infrastructure|site reliability|sre|cloud)\b", re.I)
GENERIC = re.compile(r"\b(?:software (?:engineer|developer)|softwareentwickler\w*|full[- ]?stack|forward deployed|applied scientist|"
                     r"research engineer|technical staff)\b", re.I)
OTHER_STACK = re.compile(r"\b(?:front[- ]?end|ios|android|mobile|flutter|react native|\.net|c#|java|php|ruby|salesforce|sap abap|embedded|"
                         r"firmware|hardware|electrical|mechanical|mechatronics?|network engineer|solutions? engineer|pre-?sales|"
                         r"security)\b", re.I)
STUDENT = re.compile(r"\b(?:\w*student\w*|thesis|abschlussarbeit|masterarbeit|bachelorarbeit|trainee|ausbildung)\b", re.I)
OUR_JD = re.compile(r"\bpython\b", re.I)


def title_ok(title):
    """"core" (the title names the skill's work), "generic" (a software engineer whose JD must mention Python) or None."""
    title = title.split("@")[0]  # "Product Engineer @Krause Automation": the employer is not the job
    if STUDENT.search(title) or EXCLUDED_TITLE.search(title) or OFF_ROLE.search(title) or not WORK.search(title):
        return None
    if CORE.search(title):
        return None if OTHER_STACK.search(title) and not re.search(r"\b(?:ai|ml|llm|python|machine learning)\b", title, re.I) else "core"
    return "generic" if GENERIC.search(title) and not OTHER_STACK.search(title) else None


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


def split_id(j):
    """(source, board, id) of a job: external_id is "board:id" ("host/site:/job/path" for Workday)."""
    board, _, ident = str(j.get("external_id") or "").rpartition(":") if j.get("source") != "workday" else \
        str(j.get("external_id") or "").partition(":")
    return str(j.get("source") or ""), board, ident


def direct_url(j):
    """The posting's own page; the job's freehire page when the platform's link cannot be built; "" without either."""
    source, board, ident = split_id(j)
    if source == "linkedin" and ident.isdigit():
        return f"https://www.linkedin.com/jobs/view/{ident}"
    if board and ident:
        made = {"ashby": f"https://jobs.ashbyhq.com/{board}/{ident}", "lever": f"https://jobs.lever.co/{board}/{ident}",
                "greenhouse": f"https://job-boards.greenhouse.io/{board}/jobs/{ident}",
                "smartrecruiters": f"https://jobs.smartrecruiters.com/{board}/{ident}",
                "personio": f"https://{board}.jobs.personio.com/job/{ident}", "workable": f"https://apply.workable.com/j/{ident}",
                "workday": f"https://{board}{ident}"}.get(source)
        if made:
            return made
    return f"https://freehire.me/jobs/{j['public_slug']}" if j.get("public_slug") else ""


def board_of(j):
    """(platform, slug) of the careers page a job comes from, in careers.py's terms, else None."""
    source, board, _ = split_id(j)
    if not board or source not in ("ashby", "greenhouse", "lever", "smartrecruiters", "personio", "recruitee", "workable", "workday"):
        return None
    return source, {"personio": f"{board}.jobs.personio.com", "workday": board.replace(".myworkdayjobs.com", "")}.get(source, board)


def to_job(j):
    """A freehire job → the daily search's job shape, or None when the skill's rules exclude it."""
    title, url = str(j.get("title") or "").strip(), str(j.get("url") or "").strip() or direct_url(j)
    enr = j.get("enrichment") or {}
    if not title or not re.match(r"https?://", url) or EXCLUDED_TITLE.search(title):
        return None
    if not RELEVANT.search(title) or OFF_ROLE.search(title):
        return None
    kind = title_ok(title)
    if not kind or (kind == "generic" and not OUR_JD.search(str(j.get("description") or ""))):
        return None
    if AGGREGATORS.search(urllib.parse.urlsplit(url).netloc) or AGGREGATOR_SOURCES.search(str(j.get("source") or "")):
        return None
    if str(enr.get("seniority") or "").lower() in EXCLUDED_SENIORITY or j.get("requires_clearance") or enr.get("requires_clearance"):
        return None
    import careers  # here, not above: careers imports this module
    cities = j.get("cities") or []
    where = [*cities, str(j.get("location") or "")]
    country = next((COUNTRIES[c] for c in COUNTRIES if c in (j.get("countries") or [])  # our order: Germany first
                    and (c not in CITIES or any(careers.uae_city(w) for w in where))), None)
    if not country:
        return None
    city = cities[0] if cities else str(j.get("location") or "").split(",")[0].strip()
    if len(j.get("countries") or []) > 1:  # "San Francisco" is not where the Australian opening is
        city = next((c for c in cities if careers.country_of(c) == country), "")
    if country == "阿聯酋":  # also listed as "Abu Dhabi Emirate" or "Business Bay"
        city = careers.uae_city(" / ".join(where))
    posted = str(j.get("posted_at") or "")[:10] or None
    return {"company": str(j.get("company") or "").strip(), "title": title, "url": clean_url(url),
            "city": city,
            "country": country, "mode": MODES.get(str(j.get("work_mode") or "").lower(), "未註明"),
            "posted": posted, "linkedin_url": "", "jd": str(j.get("description") or "")[:JD_LIMIT], "source": "freehire"}


def areas(c):
    """The API's place filters for one of COUNTRIES, one search each."""
    return [{"cities": x} for x in CITIES[c]] if c in CITIES else [{"countries": [c]}]


def places(cap):
    """take(job) → True while the job's place still has room: OWN_PLACES countries and cities their own, the others share `cap`."""
    import careers
    left = {**OWN_PLACES, None: cap}

    def take(job):
        k = careers.uae_city(job["city"]) or "Dubai" if job["country"] == "阿聯酋" else job["country"]
        k = k if k in OWN_PLACES else None
        left[k] -= 1
        return left[k] >= 0
    return take


def search(hours=48, queries=QUERIES, countries=COUNTRIES, limit=50, cap=None, getter=get, log=print):
    """{jobs, errors, raw, by_country, dropped}: each country queried on its own, deduped by URL, at most `cap`
    jobs (default PIPELINE_FREEHIRE_MAX = 25) plus OWN_PLACES, Germany first, newest first within a country. Never raises."""
    cap = cap if cap is not None else int(os.environ.get("PIPELINE_FREEHIRE_MAX") or 25)
    days = max(1, math.ceil(hours / 24))
    found, seen, errors, raw, by_country = {c: [] for c in countries}, set(), [], 0, {}
    for c in countries:
        for q, area in [(q, a) for a in areas(c) for q in queries]:
            params = {"q": q, **area, "posted_within_days": days, "limit": limit,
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
    for c in countries:  # dict order = priority: DE, NL, IE, GB, AU, AE
        jobs += sorted(found[c], key=lambda j: j["posted"] or "", reverse=True)
    kept = list(filter(places(cap), jobs))
    dropped = len(jobs) - len(kept)
    log(f"freehire: {raw} 筆結果,{len(jobs)} 筆符合條件 {by_country},取 {len(kept)} 筆評分"
        + (f",{len(errors)} 個查詢失敗" if errors else ""))
    return {"jobs": kept, "errors": errors, "raw": raw, "by_country": by_country, "dropped": dropped}


def boards(days=30, pages=4, getter=get):
    """{(platform, slug): company} of the careers pages behind the relevant jobs of the last `days` days."""
    def page(a):
        return (getter({"q": a[1], **a[0], "posted_within_days": days, "limit": 50, "offset": 50 * a[2],
                        "posting_language": "en"}) or {}).get("data") or []
    out = {}
    with ThreadPoolExecutor(4) as pool:
        for data in pool.map(page, [(area, q, n) for c in COUNTRIES for area in areas(c) for q in QUERIES for n in range(pages)]):
            for j in data:
                if board_of(j) and title_ok(str(j.get("title") or "")):
                    out.setdefault(board_of(j), str(j.get("company") or ""))
    return out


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
