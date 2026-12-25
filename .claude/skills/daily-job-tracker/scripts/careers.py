"""Company careers pages as the first source of the daily search (2026-12-25; order: careers pages → Indeed → the rest).

Most careers pages run on a hiring platform with a public job feed, so nothing is scraped and no model is called:
Greenhouse, Lever, Ashby, SmartRecruiters, Personio, Recruitee, Workable, Workday. The feed lists open jobs only and
carries the full JD, so score_jobs reads the original text without fetching the page again.

The companies live in data/pipeline/careers.json (private, not in git):
    {"companies": [{"name": "Parloa", "ats": "ashby", "slug": "parloa", "enabled": true}, …]}
Workday slugs are "tenant.wdN/Site". Set "enabled": false to stop following one. --discover adds the boards seen in the
archived JDs and past runs; it never changes an entry that is already there. Repost agencies (REPOSTERS) are added
disabled.

Same rules as the skill: DE / NL / IE / GB, no Staff / Lead / Principal / Manager titles, jobs of the last N hours. A JD
written in German that never mentions English is dropped here; every other language decision stays with german_gate.py.
At most PIPELINE_CAREERS_MAX (25) jobs a day reach scoring: Germany first, at most 3 titles per company, newest first.
Jobs already tracked are removed before the cap, so what is over the cap today can still come tomorrow.

    python3 careers.py --discover                  # build / extend the company list
    python3 careers.py [--hours 48] [--json]       # print what a run would add (read-only)
PIPELINE_CAREERS=0 turns the source off in daily_pipeline.py.
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import freehire  # noqa: E402
import german_gate  # noqa: E402
import jd_guard  # noqa: E402
import score_jobs  # noqa: E402

UA = "job-pipeline (personal use; careers source)"
WORKERS = 8
TIMEOUT = 15
WORKDAY_GAP = 2  # seconds
MAX_DETAILS = 15  # detail requests per board and run (SmartRecruiters, Personio, Workday)
PER_COMPANY = 3
JD_LIMIT = freehire.JD_LIMIT
PRIORITY = ["德國", "荷蘭", "愛爾蘭", "英國"]
WORKDAY_QUERIES = ["python", "machine learning", "AI engineer"]
REPOSTERS = {"jobgether", "bjakcareer", "true-talent-solutions-partners"}  # other companies' jobs, or one ad in many countries

# ---- which boards: found in the data the pipeline already has -----------------
BOARD_LINKS = {
    "greenhouse": r"(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/(?!embed\b)([\w-]+)",
    "lever": r"jobs\.lever\.co/([\w-]+)",
    "lever-eu": r"jobs\.eu\.lever\.co/([\w-]+)",
    "ashby": r"jobs\.ashbyhq\.com/([\w.-]+)",
    "smartrecruiters": r"(?:jobs|careers)\.smartrecruiters\.com/(?!external-referrals\b)([\w-]+)",
    "personio": r"\b([\w-]+\.jobs\.personio\.(?:de|com))\b",
    "recruitee": r"\b([\w-]+)\.recruitee\.com",
    "workable": r"apply\.workable\.com/(?!j/|api/)([\w-]+)",
    "workday": r"\b([\w-]+\.wd\d+)\.myworkdayjobs\.com/(?:wday/cxs/[\w-]+/)?(?i:[a-z]{2}-[a-z]{2}/)?(?!wday\b|(?i:[a-z]{2}-[a-z]{2})\b)([\w-]+)",
}


def companies_file():
    return score_jobs.DATA / "careers.json"


def load_companies(path=None):
    path = Path(path or companies_file())
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("companies", [])


def boards_in(text):
    """{(ats, slug)} linked anywhere in a text."""
    out = set()
    for ats, rx in BOARD_LINKS.items():
        for m in re.finditer(rx, text):
            out.add((ats, "/".join(m.groups())))
    return out


def discover(path=None, data=None):
    """Add the boards linked in the archived JDs and past runs; returns the new entries. Only jd/ and runs/ are read:
    data/pipeline also holds large browser files."""
    path, data = Path(path or companies_file()), Path(data or score_jobs.DATA)
    companies = load_companies(path)
    have = {(c["ats"], c["slug"].lower()) for c in companies}
    new = []
    for folder in ("jd", "runs"):
        for f in sorted((data / folder).glob("*.json")):
            for ats, slug in sorted(boards_in(f.read_text(encoding="utf-8", errors="replace"))):
                if (ats, slug.lower()) in have:
                    continue
                have.add((ats, slug.lower()))
                name = re.split(r"[./]", slug)[0]
                new.append({"name": name, "ats": ats, "slug": slug, "enabled": slug.lower() not in REPOSTERS})
    if new:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"companies": companies + new}, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    return new


# ---- places ------------------------------------------------------------------
CODES = {"de": "德國", "nl": "荷蘭", "ie": "愛爾蘭", "gb": "英國", "uk": "英國"}
COUNTRY_WORDS = [("德國", r"germany|deutschland"), ("荷蘭", r"netherlands|nederland|holland"),
                 ("愛爾蘭", r"(?<!northern )ireland"), ("英國", r"united kingdom|england|scotland|wales|northern ireland|\buk\b|\bgb\b")]
CITY_WORDS = [
    ("德國", r"berlin|munich|münchen|hamburg|frankfurt|cologne|köln|stuttgart|düsseldorf|dusseldorf|leipzig|dresden|nuremberg|"
             r"nürnberg|hannover|hanover|karlsruhe|bonn|heidelberg|mannheim|aachen|darmstadt|bremen|dortmund|essen|freiburg|"
             r"augsburg|regensburg|potsdam|ulm|münster|walldorf|wolfsburg|ingolstadt|jena|kiel|mainz|wiesbaden|paderborn|bielefeld"),
    ("荷蘭", r"amsterdam|rotterdam|utrecht|eindhoven|the hague|den haag|delft|veldhoven|groningen|leiden|nijmegen|hilversum"),
    ("愛爾蘭", r"dublin|galway|limerick|\bcork\b"),
    ("英國", r"london|manchester|edinburgh|glasgow|cambridge|oxford|bristol|leeds|birmingham|belfast|cardiff|liverpool|sheffield"),
]
# "Dublin, OH", "Cambridge, MA", "London, Ontario": a namesake across the Atlantic
ELSEWHERE = re.compile(r"\b(?:USA?|U\.S\.|United States|Canada|Ontario|Australia|CA|MA|OH|ON|CT|NH|NJ|NY|TX|KY)\b")


def country_of(text, code=""):
    """The target country of one location string (or its ISO code), else None."""
    code = str(code or "").strip().lower()
    if code in CODES:
        return CODES[code]
    text = str(text or "")
    if len(code) == 2 or ELSEWHERE.search(text):
        return None
    for words in (COUNTRY_WORDS, CITY_WORDS):
        for country, rx in words:
            if re.search(rf"(?:{rx})", text, re.I) if words is COUNTRY_WORDS else re.search(rf"\b(?:{rx})\b", text, re.I):
                return country
    return None


def place(locations):
    """(country, city) of the best location in [(text, code)]: Germany first, as everywhere in this search."""
    hits = [(country_of(t, c), str(t or "").split(",")[0].strip()) for t, c in locations]
    hits = [h for h in hits if h[0]]
    return min(hits, key=lambda h: PRIORITY.index(h[0])) if hits else (None, "")


# ---- titles ------------------------------------------------------------------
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
    if STUDENT.search(title) or freehire.EXCLUDED_TITLE.search(title) or freehire.OFF_ROLE.search(title) or not WORK.search(title):
        return None
    if CORE.search(title):
        return None if OTHER_STACK.search(title) and not re.search(r"\b(?:ai|ml|llm|python|machine learning)\b", title, re.I) else "core"
    return "generic" if GENERIC.search(title) and not OTHER_STACK.search(title) else None


# ---- the platforms: each returns stubs, `detail` fills in what the list lacks --
class RateLimited(Exception):
    """Workday refused this run: the remaining Workday boards are left for the next one."""


WORKDAY_LANE = threading.Lock()


def request(url, body=None, timeout=TIMEOUT, retries=2):
    """GET (or POST a JSON body) → text. 429 / 5xx are retried (Retry-After honoured, ≤ 8 s). Workday counts requests
    across all its customers (8 boards at once: HTTP 429, 2026-12-25), so those go one at a time, WORKDAY_GAP apart, and
    search() stops asking after the first refusal."""
    if urllib.parse.urlsplit(url).netloc.endswith(".myworkdayjobs.com"):
        with WORKDAY_LANE:
            time.sleep(WORKDAY_GAP)
            try:
                return _request(url, body, timeout, retries=0)
            except urllib.error.HTTPError as e:
                raise RateLimited(f"HTTP {e.code}") if e.code == 429 else e
    return _request(url, body, timeout, retries)


def _request(url, body, timeout, retries):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if data:
        headers["Content-Type"] = "application/json"
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if attempt < retries and (e.code == 429 or e.code >= 500):
                wait = e.headers.get("Retry-After") if e.headers else None
                time.sleep(min(8.0, float(wait) if wait and wait.isdigit() else 2.0 ** attempt))
                continue
            raise


def mode_of(word, remote=False):
    word = re.sub(r"[^a-z]", "", str(word or "").lower())
    return {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}.get(word) or ("Remote" if remote else "未註明")


def stub(title, url, locations, posted, mode="未註明", body="", company="", detail=None):
    """body = the JD's HTML (or a plain-text list of parts); detail = where to read it when the list has none."""
    return {"title": re.sub(r"\s+", " ", str(title or "")).strip(), "url": url, "locations": locations,
            "posted": str(posted or "")[:10] or None, "mode": mode, "body": body, "company": company, "detail": detail}


def greenhouse(c, get):
    out = []
    for j in json.loads(get(f"https://boards-api.greenhouse.io/v1/boards/{c['slug']}/jobs?content=true"))["jobs"]:
        url = j["absolute_url"]
        if "gh_jid=" in url:  # a company page whose id sits in the query: url_key drops queries, all its jobs would be one
            url = f"https://job-boards.greenhouse.io/{c['slug']}/jobs/{j['id']}"
        where = (j.get("location") or {}).get("name", "")
        locs = [(x, "") for x in re.split(r"\s*[;|]\s*| or ", where)]
        out.append(stub(j["title"], url, locs, j.get("first_published"), mode_of("", "remote" in where.lower()),
                        html.unescape(j.get("content") or ""), j.get("company_name") or ""))
    return out


def lever(c, get):
    host = "api.eu.lever.co" if c["ats"] == "lever-eu" else "api.lever.co"
    out = []
    for j in json.loads(get(f"https://{host}/v0/postings/{c['slug']}?mode=json")):
        cat = j.get("categories") or {}
        names = cat.get("allLocations") or [cat.get("location") or ""]
        locs = [(n, j.get("country") if len(names) == 1 else "") for n in names]
        lists = "".join(f"<h3>{x.get('text', '')}</h3><ul>{x.get('content', '')}</ul>" for x in j.get("lists") or [])
        created = dt.datetime.fromtimestamp(j["createdAt"] / 1000, dt.timezone.utc).date().isoformat() if j.get("createdAt") else None
        out.append(stub(j["text"], j["hostedUrl"], locs, created, mode_of(j.get("workplaceType")),
                        (j.get("description") or "") + lists + (j.get("additional") or "")))
    return out


def ashby(c, get):
    out = []
    for j in json.loads(get(f"https://api.ashbyhq.com/posting-api/job-board/{c['slug']}"))["jobs"]:
        if j.get("isListed") is False:
            continue
        locs = []
        for x in [j] + (j.get("secondaryLocations") or []):
            land = ((x.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or ""
            locs.append((f"{x.get('location') or ''}, {land}".strip(", "), land if len(land) == 2 else ""))
        out.append(stub(j["title"], j["jobUrl"], locs, j.get("publishedAt"), mode_of(j.get("workplaceType"), j.get("isRemote")),
                        j.get("descriptionHtml") or ""))
    return out


def smartrecruiters(c, get):
    out, base = [], f"https://api.smartrecruiters.com/v1/companies/{c['slug']}/postings"
    for code in ("de", "nl", "ie", "gb"):
        for offset in (0, 100):  # newest first; two pages per country cover the window
            page = json.loads(get(f"{base}?limit=100&offset={offset}&country={code}"))
            for j in page.get("content") or []:
                loc = j.get("location") or {}
                out.append(stub(j["name"], f"https://jobs.smartrecruiters.com/{c['slug']}/{j['id']}",
                                [(loc.get("city") or "", loc.get("country"))], j.get("releasedDate"),
                                mode_of("hybrid" if loc.get("hybrid") else "", loc.get("remote")),
                                company=(j.get("company") or {}).get("name", ""), detail=f"{base}/{j['id']}"))
            if page.get("totalFound", 0) <= offset + 100:
                break
    return out


def smartrecruiters_detail(s, get):
    d = json.loads(get(s["detail"]))
    parts = (d.get("jobAd") or {}).get("sections") or {}
    s["body"] = "".join(f"<h3>{p.get('title', '')}</h3>{p.get('text', '')}" for p in parts.values() if p.get("text"))
    s["url"] = str(d.get("postingUrl") or s["url"]).split("?")[0]


def personio(c, get):
    out = []
    for j in json.loads(get(f"https://{c['slug']}/search.json")):
        url = f"https://{c['slug']}/job/{j['id']}"
        offices = j.get("offices") or [j.get("office") or ""]
        out.append(stub(j["name"], url, [(o, "") for o in offices], None, mode_of("", "remote" in " ".join(offices).lower()),
                        company=j.get("subcompany") or "", detail=url))
    return out


def page_detail(s, get):
    """The job page's own JobPosting data (JD, date)."""
    p = score_jobs.posting(get(s["detail"]))
    s["body"], s["posted"] = html.escape(p["text"]).replace("\n", "<br>"), p["posted"]


def recruitee(c, get):
    out = []
    for j in json.loads(get(f"https://{c['slug']}.recruitee.com/api/offers/"))["offers"]:
        mode = "Remote" if j.get("remote") else "Hybrid" if j.get("hybrid") else "On-site" if j.get("on_site") else "未註明"
        out.append(stub(j["title"], j["careers_url"], [(j.get("location") or j.get("city") or "", j.get("country_code"))],
                        j.get("published_at") or j.get("created_at"), mode,
                        (j.get("description") or "") + (j.get("requirements") or ""), j.get("company_name") or ""))
    return out


def workable(c, get):
    d = json.loads(get(f"https://apply.workable.com/api/v1/widget/accounts/{c['slug']}?details=true"))
    return [stub(j["title"], j["url"], [(x.get("city") or x.get("country") or "", x.get("countryCode")) for x in j.get("locations") or []]
                 or [(f"{j.get('city')}, {j.get('country')}", "")], j.get("published_on"), mode_of("", j.get("telecommuting")),
                 j.get("description") or "", d.get("name") or "") for j in d.get("jobs") or []]


def workday_age(text):
    """Days since "Posted Today" / "Posted Yesterday" / "Posted 6 Days Ago" / "Posted 30+ Days Ago"."""
    text = str(text or "").lower()
    if "today" in text:
        return 0
    if "yesterday" in text:
        return 1
    m = re.search(r"(\d+)\+? day", text)
    return int(m.group(1)) if m else None


def workday(c, get):
    host, site = c["slug"].split("/", 1)
    base = f"https://{host}.myworkdayjobs.com"
    api = f"{base}/wday/cxs/{host.split('.')[0]}/{site}"
    out, seen = [], set()
    for q in WORKDAY_QUERIES:
        for j in json.loads(get(f"{api}/jobs", {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q})).get("jobPostings") or []:
            path, age = j.get("externalPath"), workday_age(j.get("postedOn"))
            if not path or path in seen:
                continue
            seen.add(path)
            posted = (dt.date.fromisoformat(score_jobs.today_iso()) - dt.timedelta(days=age)).isoformat() if age is not None else None
            where = j.get("locationsText") or ""
            # "3 Locations" says nothing yet: the detail names the country
            out.append(stub(j["title"], f"{base}/{site}{path}", None if re.match(r"\d+ ", where) else [(where, "")], posted,
                            detail=f"{api}{path}"))
    return out


def workday_detail(s, get):
    d = json.loads(get(s["detail"]))["jobPostingInfo"]
    land = d.get("country") or {}
    code = ((d.get("jobRequisitionLocation") or {}).get("country") or {}).get("alpha2Code")
    s["locations"] = [(f"{d.get('location') or ''}, {land.get('descriptor', '')}", code)] + \
                     [(x, "") for x in d.get("additionalLocations") or []]
    s["body"], s["mode"] = d.get("jobDescription") or "", mode_of(d.get("remoteType"))


READERS = {"greenhouse": (greenhouse, None), "lever": (lever, None), "lever-eu": (lever, None), "ashby": (ashby, None),
           "smartrecruiters": (smartrecruiters, smartrecruiters_detail), "personio": (personio, page_detail),
           "recruitee": (recruitee, None), "workable": (workable, None), "workday": (workday, workday_detail)}


# ---- one board → jobs in the daily search's shape -----------------------------
def german_only(text):
    """A JD written in German that never mentions English: needs German whatever else it says."""
    return german_gate.is_german_posting(text) and not re.search(r"\benglis\w*", text, re.I)


def to_job(s, c):
    """A stub with its body → a job, or the reason it is dropped (str)."""
    country, city = place(s["locations"] or [])
    if not country:
        return "地點"
    text, hidden = jd_guard.visible(s["body"])
    text = text.strip()[:JD_LIMIT]
    if len(text) < 400:
        return "沒有 JD"
    if title_ok(s["title"]) == "generic" and not OUR_JD.search(text):
        return "職稱"
    if german_only(text):
        return "德文 JD"
    jd = score_jobs.jd_text(text, posted=s["posted"], hidden=hidden, final_url=s["url"])
    return {"company": s["company"] or c["name"], "title": s["title"], "url": freehire.clean_url(s["url"]), "city": city,
            "country": country, "mode": s["mode"], "posted": s["posted"], "linkedin_url": "", "jd": jd,
            "jd_source": "original", "source": "careers"}


def read_board(c, since, known, get):
    """{jobs, listed, dropped: {reason: n}} of one company; raises when its feed cannot be read."""
    reader, detail = READERS[c["ats"]]
    stubs, jobs, dropped = reader(c, get), [], {}

    def drop(why):
        dropped[why] = dropped.get(why, 0) + 1
    details = 0
    for s in stubs:
        if not title_ok(s["title"]):
            drop("職稱")
        elif s["posted"] and s["posted"] < since:
            drop("太舊")
        elif s["locations"] is not None and not place(s["locations"])[0]:
            drop("地點")
        elif score_jobs.url_key(s["url"]) in known:
            drop("已追蹤")
        else:
            if detail:
                if details >= MAX_DETAILS:
                    drop("超過單一公司讀取上限")
                    continue
                details += 1
                detail(s, get)
                if s["posted"] and s["posted"] < since:
                    drop("太舊")
                    continue
                if score_jobs.url_key(s["url"]) in known:
                    drop("已追蹤")
                    continue
            job = to_job(s, c)
            if isinstance(job, str):
                drop(job)
            else:
                jobs.append(job)
    return {"jobs": jobs, "listed": len(stubs), "dropped": dropped}


def title_key(job):
    return re.sub(r"\(.*?\)|[^a-z0-9äöüß+#]+", " ", job["title"].lower()).strip()


def pick(jobs, cap):
    """At most `cap` jobs: Germany first, newest first; PER_COMPANY titles per company; one title in several cities is
    one job with `_cities`."""
    jobs = sorted(jobs, key=lambda j: j["posted"] or "", reverse=True)
    jobs.sort(key=lambda j: PRIORITY.index(j["country"]))
    groups, order, per = {}, [], {}
    for j in jobs:
        k = (j["company"].lower(), title_key(j))
        if k in groups:
            groups[k].append(j["city"])
            continue
        groups[k] = [j["city"]]
        order.append((k, j))
    out = []
    for k, j in order:
        if per.get(k[0], 0) >= PER_COMPANY or len(out) >= cap:
            continue
        per[k[0]] = per.get(k[0], 0) + 1
        cities = list(dict.fromkeys(x for x in groups[k] if x))
        out.append({**j, "_cities": cities} if len(cities) >= 2 else j)
    return out, len(order) - len(out)


def search(hours=48, known=(), companies=None, cap=None, get=request, log=print):
    """{jobs, errors, boards, listed, by_country, dropped, reasons}. One unreadable board is an error line, never a stop."""
    cap = cap if cap is not None else int(os.environ.get("PIPELINE_CAREERS_MAX") or 25)
    todo = [c for c in (load_companies() if companies is None else companies) if c.get("enabled", True)]
    todo.sort(key=lambda c: c["ats"] == "workday")  # the slow lane last, so it never holds up the others
    cut = next((i for i, c in enumerate(todo) if c["ats"] == "workday"), len(todo))
    lane = todo[cut:]
    if lane:  # start with another company each day: a refusal must not always hit the same ones
        turn = dt.date.fromisoformat(score_jobs.today_iso()).toordinal() % len(lane)
        todo[cut:] = lane[turn:] + lane[:turn]
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).date().isoformat()

    limited = threading.Event()

    def one(c):
        if c["ats"] == "workday" and limited.is_set():
            return c, None, RateLimited
        try:
            return c, read_board(c, since, known, get), None
        except RateLimited:
            limited.set()
            return c, None, RateLimited
        except Exception as e:  # a closed board, a changed feed, an unknown platform
            return c, None, f"{c.get('name')}({c.get('ats')}): {type(e).__name__} {str(e)[:100]}"
    found, errors, listed, reasons, refused = [], [], 0, {}, []
    with ThreadPoolExecutor(WORKERS) as pool:
        for c, r, err in pool.map(one, todo):
            if err is RateLimited:
                refused.append(c["name"])
                continue
            if err:
                errors.append(err)
                continue
            found += r["jobs"]
            listed += r["listed"]
            for why, n in r["dropped"].items():
                reasons[why] = reasons.get(why, 0) + n
    if refused:
        errors.append(f"Workday 限流(HTTP 429),今天略過 {len(refused)} 家:{'、'.join(refused)}")
    jobs, over = pick(found, cap)
    by_country = {c: sum(1 for j in jobs if j["country"] == c) for c in PRIORITY}
    log(f"careers: {len(todo)} 家官網共 {listed} 筆,{len(found)} 筆符合條件,取 {len(jobs)} 筆評分 {by_country}"
        + (f",{len(errors)} 項讀取問題" if errors else ""))
    return {"jobs": jobs, "errors": errors, "boards": len(todo), "listed": listed, "by_country": by_country, "dropped": over,
            "reasons": reasons}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--discover", action="store_true", help="add the boards found in data/pipeline to careers.json")
    ap.add_argument("--hours", type=int, default=48)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.discover:
        new = discover()
        for c in new:
            print(f"+ {c['name']} · {c['ats']} · {c['slug']}" + ("" if c["enabled"] else " · 停用(轉載商)"))
        print(f"{len(new)} 家新增,共 {len(load_companies())} 家:{companies_file()}")
        return 0
    t0 = time.time()
    lists = sorted((score_jobs.DATA / "runs").glob("*.known_urls.txt"))  # what the last daily run knew as tracked
    known = set(lists[-1].read_text(encoding="utf-8").split("\n")) if lists else set()
    res = search(a.hours, known, log=lambda m: print(m, file=sys.stderr))
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    for j in res["jobs"]:
        cities = "、".join(j.get("_cities") or [j["city"]])
        print(f"{j['posted'] or '—'} · {j['company']} · {j['title']} · {cities} {j['country']} · {j['mode']} · {j['url']}")
    print(f"排除:{res['reasons']};超過每家 3 筆或每日上限:{res['dropped']};{time.time() - t0:.0f} 秒")
    for e in res["errors"]:
        print("error:", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
