"""PhD positions in Germany and the Netherlands, read from the vacancy pages of universities, AI centres and research
institutes, two research-community boards, and public posts on Bluesky and Mastodon.

    python -m phd                 # posts of the last 7 days + everything still open → reports/phd_YYYY-MM-DD.xlsx / .md
    python -m phd --days 14 --only tum,delft

No commercial job board, no login. A model is asked two things about the fitting posts: does a post in Germany need German
(german.py), and how well does it fit the candidate, 1 to 10 (score.py). --no-model leaves both out. One request at a time per host; robots.txt is honoured; sites that answer with a
bot check are listed as "請手動看" and are not worked around. data/phd/seen.json remembers when a post was first seen,
so pages without a publication date still show what is new from the second run on.
"""
import argparse
import datetime as dt
import html
import io
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup

from . import german, rules, score, social

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "phd"
UA = "phd-search/1.0 (personal job search)"
GAP, TIMEOUT, WORKERS, MAX_PAGES, MAX_DETAILS = 0.3, 20, 32, 10, 150
MANUAL = {"blocked": "網站拒絕自動讀取,請手動看", "script": "職缺由 JavaScript 載入,沒有可讀的資料,請手動看"}
COUNTRY = {"NL": "荷蘭", "DE": "德國"}
VAGUE = re.compile(r"^\W*(?:mehr|weiter\w*|details?|more|read more|zum? .*|zur .*|hier|here|pdf|download|view|link|apply.*|bewerben|jetzt.*|english|deutsch|en|de|.{0,3})\W*(?:\(pdf.*)?$", re.I)
PAGE = re.compile(r"[?&](?:page|startrow|seite|p|o|offset|b_start(?::int)?|[^=&]*(?:currentPage|%5Bpage%5D|\[page\]))=\d+|/stellenausschreibungen/\d\?|/(?:seite|page)/\d+/?(?:$|[?#])", re.I)


class Refused(Exception):
    pass


class Robots:
    """robots.txt with * and $ (the standard library ignores them); the longest matching rule decides."""

    def __init__(self, text=""):
        groups, agents, fresh = {}, [], True
        for line in text.splitlines():
            k, _, v = (x.strip() for x in line.split("#")[0].partition(":"))
            k = k.lower()
            if k == "user-agent":
                agents = agents + [v.lower()] if fresh else [v.lower()]
                fresh = True
                groups.setdefault(v.lower(), [])
            elif k in ("allow", "disallow", "crawl-delay"):
                fresh = False
                for a in agents:
                    groups[a].append((k, v))
        mine = groups.get("phd-search", groups.get("*", []))
        self.rules = [(len(v), k == "allow", re.compile(re.escape(v).replace(r"\*", ".*").replace(r"\$", "$") if v.endswith("$") else re.escape(v).replace(r"\*", ".*"))) for k, v in mine if v and k != "crawl-delay"]
        self.delay = next((float(v) for k, v in mine if k == "crawl-delay" and re.fullmatch(r"\d+(?:\.\d+)?", v)), 0)

    def ok(self, url):
        p = urlsplit(url)
        path = (p.path or "/") + ("?" + p.query if p.query else "")
        return max(((n, allow) for n, allow, r in self.rules if r.match(path)), default=(0, True))[1]


class Web:
    def __init__(self):
        self.locks, self.guard, self.robots = {}, threading.Lock(), {}
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.s.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=WORKERS, max_retries=1))

    def lane(self, host):
        with self.guard:
            return self.locks.setdefault(host, threading.Lock())

    def allowed(self, url):
        p = urlsplit(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self.robots:
            try:
                r = self.s.get(base + "/robots.txt", timeout=10)
                self.robots[base] = Robots(r.text if r.ok and "<html" not in r.text[:300].lower() else "")
            except requests.RequestException:
                self.robots[base] = Robots()
        return self.robots[base].ok(url)

    def pause(self, url):
        rp = self.robots.get("{0.scheme}://{0.netloc}".format(urlsplit(url)))
        return max(GAP, min(rp.delay if rp else 0, 10))

    def get(self, url, headers=None, **post):
        with self.lane(urlsplit(url).netloc):
            if not post and not self.allowed(url):
                raise Refused("robots.txt 不允許")
            r = self.s.post(url, timeout=TIMEOUT, **post) if post else self.s.get(url, timeout=TIMEOUT, headers=headers)
            time.sleep(self.pause(url))
        if r.status_code in (401, 403, 429):
            raise Refused(f"HTTP {r.status_code}")
        r.raise_for_status()
        if "anubis" in r.text[:9000].lower() and "within.website" in r.text:
            raise Refused("反機器人驗證")
        if "charset" not in r.headers.get("Content-Type", "").lower():
            r.encoding = r.apparent_encoding if len(r.content) < 400_000 else "utf-8"
        return r


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).replace("\xad", "").strip()


def key(url):
    p = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(p.query) if not re.match(r"(?:utm_|locale$|lang$|style$|cHash|P_|menuid|SESSID)", k)]
    return urlunsplit(("https", p.netloc.lower(), p.path.rstrip("/"), urlencode(q), ""))


def row(title, url, ctx="", body="", posted=None, deadline=None):
    return {"title": clean(title), "url": url, "ctx": ctx, "body": body, "posted": posted, "deadline": deadline}


def read_links(page, base):
    """(rows, further list pages). The context of a link is the largest box around it that holds no other post."""
    soup = BeautifulSoup(page, "html.parser")
    pages = [urljoin(base, a["href"]) for n in soup(["nav", "footer"]) for a in n.find_all("a", href=PAGE)]  # "next page" often sits in a nav
    pages = [p for p in pages if urlsplit(p)[:3] == urlsplit(base)[:3]]
    for t in soup(["nav", "footer", "script", "style"]):
        t.decompose()
    for t in soup("header"):
        if not t.decomposed and not t.find_parent(["a", "article", "li"]):
            t.decompose()
    for t in soup.find_all(attrs={"data-url": re.compile("^https?://")}):  # rows that open by script (TU Hamburg)
        if not t.find("a", href=True):
            t.append(soup.new_tag("a", href=t["data-url"]))
    for t in soup.find_all(onclick=re.compile(r"window\.open\('https?://")):  # UFZ
        if not t.find("a", href=True):
            t.append(soup.new_tag("a", href=re.search(r"window\.open\('([^']+)", t["onclick"]).group(1)))
    rows, more = {}, pages
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"].strip()).split("#")[0]
        if not url.startswith("http") or key(url) == key(base) and not PAGE.search(url):
            continue
        if PAGE.search(url) and urlsplit(url).netloc == urlsplit(base).netloc:
            more.append(url)
            continue
        text, box = clean(a.get_text(" ")), a
        label = re.match(r"mehr erfahren zu (.+)", clean(a.get("aria-label")))
        text = label.group(1) if label else text
        for up in list(a.parents)[:7]:
            if up.name in ("body", "main", "[document]", "ul", "ol", "tbody", "table"):
                break
            others = {key(urljoin(base, x["href"])) for x in up.find_all("a", href=True) if not re.match(r"mailto:|#|tel:", x["href"])}
            if len(others) > 2 or len(up.get_text()) > 1500:
                break
            box = up
        ctx = clean(box.get_text(" "))
        title, inner = text, a.find(["h2", "h3", "h4", "h5"])
        head = clean(inner.get_text(" ")) if inner else ""
        if rules.title_kind(head) or rules.POSTDOC.search(head):  # the whole card is the link: its heading is the title
            title = head
        elif VAGUE.match(text) or not rules.title_kind(text):
            head = box.find(["h2", "h3", "h4", "h5", "strong", "b"]) if box is not a else None
            if head and len(clean(head.get_text(" "))) > 12:
                title = clean(head.get_text(" "))
            elif VAGUE.match(text) or len(ctx) < 400 and rules.title_kind(ctx):
                title = ctx
        if not rules.title_kind(title):
            slug = re.sub(r"[-_]+", " ", unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]))
            if slug.count(" ") >= 4 and rules.title_kind(slug) and not re.search(r"\.\w{2,4}$", slug):
                title = slug
        title = re.split(r" (?:Academic staff (?:PhD|PostDoc|Research)|Personal type:|Bewerbungsfrist:|https?://)", title)[0]  # card details behind the title
        r = row(title[:260], url, ctx[:1500])
        old = rows.get(key(url))
        if not old or (rules.title_kind(r["title"]) and not rules.title_kind(old["title"])):
            rows[key(url)] = r
    return list(rows.values()), more


def from_html(web, u):
    rows, todo, done, first = {}, list(u["urls"]), set(), None
    while todo and len(done) < MAX_PAGES:
        url = todo.pop(0)
        if key(url) in done:
            continue
        done.add(key(url))
        try:
            r = web.get(url)
        except Exception as e:
            first = first or e
            continue
        found, more = read_links(r.text, r.url)
        for m in BITE.finditer(r.text):  # many German universities embed the b-ite job list in their page
            customer, listing = m.group(1) or m.group(3), m.group(2) or m.group(4)
            if not NOT_RESEARCH.search(listing) and (customer, listing) not in done:
                done.add((customer, listing))
                found += from_bite(web, {"urls": [f"{customer}/{listing}"]})
        for x in found:
            rows.setdefault(key(x["url"]), x)
        todo += [m for m in more if key(m) not in done and m not in todo]
    if not rows and first:
        raise first
    return list(rows.values())


BITE = re.compile(r'data-bite-jobs-api-listing="([\w-]+):([\w.-]+)|cs-assets\.b-ite\.com/([\w-]+)/jobs-api/([\w.-]+?)\.min\.js')
NOT_RESEARCH = re.compile(r"alert|technisch|verwaltung|ausbildung|azubi|stud|hilfskr|prof|hochschulle|atm$|it-listing|stipend|unterst", re.I)


def from_bite(web, u):
    customer, listing = u["urls"][0].split("/")
    js = web.get(f"https://cs-assets.b-ite.com/{customer}/jobs-api/{listing}.min.js").text
    tokens = re.findall(r'key:\s*"([0-9a-f]{40})"', js) + re.findall(r'"([0-9a-f]{40})"', js)  # the page's own public listing id
    if not tokens:
        raise ValueError(f"b-ite listing {customer}/{listing}: no key")
    out = []
    for locale in ("de", "en"):
        d = web.get("https://jobs.b-ite.com/api/v1/postings/search", json={"key": tokens[0], "channel": 0, "locale": locale, "page": {"offset": 0, "num": 500}}).json()
        for j in d.get("jobPostings") or []:
            body = clean(" ".join(v for v in (j.get("custom") or {}).values() if isinstance(v, str)))
            out.append(row(j["title"], j["url"], ctx=body[:300], body=body if len(body) > 1200 else "", posted=(j.get("startsOn") or "")[:10] or None, deadline=(j.get("endsOn") or "")[:10] or None))
    return out


def from_hp(web, u):
    slug, out = u["urls"][0], []
    pick = lambda v: next((x["translation"] for want in ("en-US", "de-DE") for x in v or [] if x["languageKey"] == want and x["translation"].strip()), "")
    for j in web.get(f"https://api.career.hidden-professionals.de/company/listjobs/{slug}").json():
        title = pick([x for x in j["name"] if x["languageKey"] == "de-DE"]) or pick(j["name"])
        about = " · ".join(filter(None, (pick(j.get(k)) for k in ("department", "contractType", "category", "careerLevel", "extent", "costCenter"))))
        out.append(row(title, j["advertUrl"], ctx=about, posted=(j.get("startDateUtc") or "")[:10] or None, deadline=(j.get("endDateUtc") or "")[:10] or None))
    return out


def from_goe(web, u):
    out = []
    for j in web.get(u["urls"][0]).json()["rows"]:
        d = rules.dates(j.get("frist") or "")
        out.append(row(clean(j["titelEng"]) or clean(j["titel"]), f"https://www.uni-goettingen.de/en/644546.html?details={j['id']}",
                       ctx=clean(j.get("institut")) + " · " + str(j.get("besoldGrp")), deadline=d[0][2].isoformat() if d else None))
    return out


def from_sitemap(web, u):
    """The job portal's own sitemap; the title stands in the address (SuccessFactors) or on the page."""
    out = []
    for loc in re.findall(r"<loc>([^<]+)", web.get(u["urls"][0]).text):
        url = html.unescape(loc)
        m = re.search(r"/job/([^/]+)/\d+", url)
        if v := re.search(r"/job/view/\d+/([^?]+)", url):
            out.append(row(unquote(v.group(1)).replace("-", " "), url))
        elif m:
            out.append(row(re.sub(r"\bmwd\b", "m/w/d", re.sub(r"-\d{5}$", "", unquote(m.group(1))).replace("-", " ")), url))
        elif "ac=jobad" in url:
            r = web.get(url)
            t = BeautifulSoup(r.text, "html.parser")
            out.append(row((t.h1 or t.title).get_text(" "), url))
    return out


def from_rss(web, u):
    out = []
    for i in BeautifulSoup(web.get(u["urls"][0]).text, "xml").find_all("item"):
        d = rules.dates(i.pubDate.get_text()) if i.pubDate else []
        out.append(row(i.title.get_text(), i.link.get_text().strip(), body=clean(i.description.get_text()) if i.description else "", posted=d[0][2].isoformat() if d else None))
    return out


def from_kit(web, u):
    return [row(j["pageTitle"] or j["position"], j["jobPublicationURL"], ctx=clean(j.get("subtitle"))) for j in web.get(u["urls"][0]).json()]


def from_wur(web, u):
    """The vacancies sit in the page as escaped JSON."""
    t = web.get(u["urls"][0]).text.replace('\\"', '"')
    out = []
    for m in re.finditer(r'"id":\d+,"title":"([^"]+)","language":"(\w+)","path":"([^"]+)"', t):
        end = re.search(r'"endDate":"(\d{4}-\d\d-\d\d)', t[m.end():m.end() + 6000].split('"id":')[0])
        out.append(row(m.group(1), urljoin(u["urls"][0], m.group(3)), deadline=end and end.group(1)))
    return out


def from_mpg(web, u):
    """The job board of all Max Planck institutes; its "show more" button returns the next rows."""
    out, n = [], 0
    while n < 400:
        found = BeautifulSoup(web.get(f"{u['urls'][0]}?limit=20&offset={n}", headers={"X-Requested-With": "XMLHttpRequest"}).text, "html.parser").select("li.teaser")
        for li in found:
            a, d = li.find("a", href=True), rules.dates(li.get_text(" "))
            out.append(row(a.get_text(" "), urljoin(u["urls"][0], a["href"]), ctx=clean(li.get_text(" ")), posted=d[0][2].isoformat() if d else None))
        if not found:
            break
        n += len(found)
    return out


def from_dfki(web, u):
    r = web.get(u["urls"][0])
    r.encoding = "cp1252"
    out = []
    for j in r.json()["jobs"]:
        p = j["publication"]["internet"]
        out.append(row(j["title"], j["weblink"], posted=(p.get("publish_date") or "")[:10] or None, deadline=(p.get("closing_date") or "")[:10] or None))
    return out


def from_fzj(web, u):
    """The JSON behind the page: the page itself shows only the first 25 jobs. Each job links to its ad on the recruiting site.
    The English and the German list share the job number: a job in both is kept once, from the first list."""
    out = {}
    for url in u["urls"]:
        p = urlsplit(url)
        d = web.get(f"{p.scheme}://{p.netloc}/++api++{p.path}?b_size=500", headers={"Accept": "application/json"}).json()
        for j in d["items"]:
            if j["@type"] == "Joboffer":
                ad = j.get("description") or ""
                out.setdefault(j["@id"].rsplit("/", 1)[-1], row(j["title"], ad if ad.startswith("https://") else j["@id"]))
    return list(out.values())


def from_hamburg(web, u):
    """The script behind the page carries the German and the English list as JSON. Many titles only name the paragraph of the law, so the unit is added."""
    js, out = web.get(u["urls"][1]).text, []
    for m in re.finditer(r"\bvar JOBS_(?:DE|EN)\s*=\s*(?=\{)", js):
        for j in json.JSONDecoder().raw_decode(js, m.end())[0].get("jobPostings") or []:
            unit = clean(j["custom"].get("unterbereich"))
            if not j["custom"].get("intern"):  # internal posts are for staff only
                out.append(row(j["title"] + (f" – {unit}" if unit and unit not in j["title"] else ""), j["url"]))
    if not out:
        raise ValueError("no job list in the script")
    return out


def from_board(web, u):
    """Boards of a research community cover the world: keep what is in Germany or the Netherlands."""
    out = []
    for x in from_html(web, u):
        c = rules.place(x["ctx"]) or rules.place(x["title"])
        if c and rules.title_kind(x["title"]):
            out.append({**x, "country": c})
    return out


PDF_TITLE = re.compile(r"((?:Wissenschaftliche\S*|Akademische\S*)\s+(?:Mitarbeit|Beschäftigt)\S*[^.!?]{0,140}|(?:Research (?:Assistant|Associate)|Ph\.?D|Doctoral)[^.!?]{0,140})", re.I)


def from_pdf(web, u):
    """Pages whose links only carry a reference number: the title is read from the PDF."""
    rows = from_html(web, u)
    for x in rows:
        if not rules.title_kind(x["title"]) and re.search(r"\.pdf($|\?)", x["url"], re.I) and not re.search(
                r"prof[._]?\d|W[123]_|hilfskr|SHK|WHK|lehrauftr|lfba|daten|hinweis|professur|leitbild|flyer", x["url"], re.I):
            try:
                detail(web, x)
            except Exception:
                continue
            m = PDF_TITLE.search(x["body"][:2500])
            if m:
                x["title"] = clean(m.group(1))[:200]
    return rows


READERS = {"html": from_html, "bite": from_bite, "hp": from_hp, "goe": from_goe, "sitemap": from_sitemap, "rss": from_rss, "kit": from_kit, "wur": from_wur, "pdf": from_pdf, "mpg": from_mpg, "dfki": from_dfki, "fzj": from_fzj, "hamburg": from_hamburg, "board": from_board}


def page_text(r):
    """(text, posted, deadline) of an ad: HTML or PDF."""
    if r.content[:5] == b"%PDF-":
        from pypdf import PdfReader
        return clean(" ".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages[:6])), None, None
    soup = BeautifulSoup(r.text, "html.parser")
    posted = deadline = None
    for s in soup.find_all("script", type="application/ld+json"):
        for f, k in (("datePosted", "p"), ("validThrough", "d")):
            m = re.search(rf'"{f}"\s*:\s*"([^"]+)"', s.string or "")
            d = rules.dates(m.group(1)) if m else []
            if d and k == "p":
                posted = d[0][2].isoformat()
            elif d:
                deadline = d[0][2].isoformat()
    meta = soup.find(attrs={"itemprop": "datePosted"})
    if meta and not posted:
        raw = meta.get("content") or meta.get("datetime") or meta.get_text()
        m = re.match(r"\w{3} (\w{3}) (\d\d) .* (20\d\d)$", raw.strip())  # SuccessFactors: "Wed Dec 23 02:00:00 UTC 2026"
        d = rules.dates(f"{m.group(2)} {m.group(1)} {m.group(3)}" if m else raw)
        posted = d[0][2].isoformat() if d else None
    for t in soup(["nav", "header", "footer", "script", "style", "form"]):
        t.decompose()
    main = soup.find("main") or soup.find(attrs={"role": "main"}) or soup
    text = clean(main.get_text(" "))
    return (text if len(text) > 400 else clean(soup.get_text(" "))), posted, deadline


def detail(web, x):
    if x["body"]:
        return
    f = DATA / "cache" / (sha1(key(x["url"]).encode()).hexdigest() + ".json")
    if f.exists() and time.time() - f.stat().st_mtime < 3 * 86400:
        got = json.loads(f.read_text())
    else:
        hp = re.search(r"/(tu-darmstadt|jgu|gu-frankfurt)/job/(\d+)", x["url"])
        goe = re.search(r"uni-goettingen\.de/.*details=(\d+)", x["url"])
        p = d = None
        if hp:
            j = web.get(f"https://api.career.hidden-professionals.de/job/details?slug={hp.group(1)}&jobofferId={hp.group(2)}&isInternal=false").json()
            text = clean(json.dumps(j.get("google4JobsData") or "", ensure_ascii=False).replace("\\n", " ").replace("\\r", " ")) + " " + clean(json.dumps(j.get("content"), ensure_ascii=False))
        elif goe:
            text = clean(json.dumps(web.get(f"https://www.uni-goettingen.de/api/v1/get/vacancies/{goe.group(1)}").json(), ensure_ascii=False).replace("\\n", " "))
        else:
            text, p, d = page_text(web.get(x["url"]))
        got = {"text": text[:20000], "posted": p, "deadline": d}
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(got, ensure_ascii=False))
    x["body"], x["posted"], x["deadline"] = got["text"], x["posted"] or got["posted"], x["deadline"] or got["deadline"]


def judge(x, today):
    """The finished post, or the reason it is dropped."""
    kind = rules.title_kind(x["title"])
    body = x["body"]
    until_filled = (x["deadline"] or "") > (today + dt.timedelta(days=730)).isoformat()  # "2050-01-01": open until somebody is found
    if until_filled:
        x = {**x, "deadline": None}
    if x["deadline"] and x["deadline"] < today.isoformat():
        return "已截止"
    if body and not rules.is_ad(body) and (kind == "staff" or len(body) >= 600 or re.search(r"/bewerben/|apply", x["url"])):
        return "不是職缺頁"
    if kind == "staff" and not rules.PHD.search(x["ctx"]):
        if not body:
            return "研究職,讀不到是否可讀博"
        if not rules.leads_to_phd(body):
            return "研究職,未提到博士"
    posted, deadline = rules.when(x["ctx"] + " . " + body, today)
    src = "頁面標示" if x["posted"] or posted else ""
    posted = min(filter(None, (x["posted"], posted and posted.isoformat())), default=None)  # a re-post keeps its first date
    if not posted:
        d = rules.listing_date(x["ctx"], today)
        posted, src = (d.isoformat(), "列表日期") if d else (None, "")
    deadline = x["deadline"] or (deadline and deadline.isoformat())
    if deadline and deadline < today.isoformat():
        return "已截止"
    if not deadline and not until_filled and posted and posted < (today - dt.timedelta(days=180)).isoformat():
        return "刊登超過半年且無截止日"
    level, words = rules.fit(x["title"], body or x["ctx"])
    return {"title": x["title"], "url": x["url"], "kind": "明確博士職缺" if kind == "phd" else "研究職,可攻讀博士", "posted": posted, "posted_src": src,
            "deadline": deadline, "fit": level, "words": words, "german": rules.german(body), "level": "", "quote": "", "why": "", "score": None, "reasons": "", "body": body}


def university(web, u, today):
    st = {"u": u, "status": "ok", "listed": 0, "candidates": 0, "dropped": {}, "posts": [], "errors": 0}
    if u["reader"] in MANUAL:
        return {**st, "status": MANUAL[u["reader"]]}
    try:
        rows = READERS[u["reader"]](web, u)
    except Exception as e:
        return {**st, "status": f"讀取失敗:{type(e).__name__} {str(e)[:90]}"}
    rows = list({key(x["url"]): x for x in reversed(rows)}.values())[::-1]
    st["listed"] = len(rows)
    cand = [x for x in rows if rules.title_kind(x["title"]) and (u["reader"] == "board" or not rules.MENU_URL.search(urlsplit(x["url"]).path))]
    st["candidates"] = len(cand)
    if len(cand) > MAX_DETAILS:
        cand.sort(key=lambda x: rules.title_kind(x["title"]) != "phd")
        st["dropped"]["超過單校讀取上限"] = len(cand) - MAX_DETAILS
        cand = cand[:MAX_DETAILS]
    seen = set()
    for x in cand:
        try:
            detail(web, x)
        except Exception as e:
            if isinstance(e, requests.HTTPError) and e.response.status_code in (404, 410):
                st["dropped"]["廣告已下架"] = st["dropped"].get("廣告已下架", 0) + 1
                continue
            st["errors"] += 1
        p = judge(x, today)
        if isinstance(p, str):
            st["dropped"][p] = st["dropped"].get(p, 0) + 1
        elif (k := (re.sub(r"\W+", "", p["title"].lower()), p["deadline"])) not in seen or not p["title"]:
            seen.add(k)
            st["posts"].append({**p, "university": u["name"], "country": COUNTRY[x.get("country") or u["country"]], "group": u["group"]})
    if not rows:
        st["status"] = "頁面沒有職缺連結(可能由 JavaScript 載入),請手動看"
    elif not cand:
        st["status"] = "讀到頁面,但沒有博士職缺連結"
    return st


def load():
    out = []
    for name, group in (("universities.txt", "大學"), ("sources.txt", "")):
        for line in (Path(__file__).parent / name).read_text(encoding="utf-8").splitlines():
            if m := re.match(r"\[(.+)\]$", line):
                group = m.group(1)
            elif line.strip() and not line.startswith("#"):
                i, c, n, r, urls = (x.strip() for x in line.split(" | "))
                out.append({"id": i, "country": c, "name": n, "reader": r, "urls": urls.split(), "group": group})
    return out


def merge(res):
    """One ad found at several places is kept once, at the first of them (universities come first)."""
    seen = {}
    for r in res:
        keep = []
        for p in r["posts"]:
            name = re.sub(r"\W+", "", p["title"].lower())
            ids = {key(p["url"])} | ({name} if len(name) > 30 and p["kind"] == "明確博士職缺" else set())
            if r["u"]["group"] != "大學" and any(seen.get(i, r["u"]["id"]) != r["u"]["id"] for i in ids):  # two universities may use the same words
                r["dropped"]["其他來源已有"] = r["dropped"].get("其他來源已有", 0) + 1
                continue
            for i in ids:
                seen[i] = r["u"]["id"]
            keep.append(p)
        r["posts"] = keep


def remember(posts, today, path=None):
    """Set first_seen. The first time a university is read nobody can tell which of its posts are new: "baseline"."""
    path = path or DATA / "seen.json"
    seen = json.loads(path.read_text()) if path.exists() else {}
    known = set(seen)
    for p in posts:
        old = seen.setdefault(p["university"], {})
        p["first_seen"] = old.setdefault(key(p["url"]), today.isoformat() if p["university"] in known else "baseline")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(seen, ensure_ascii=False, indent=0))


def recent(p, today, days):
    since = (today - dt.timedelta(days=days)).isoformat()
    return p["posted"] >= since if p["posted"] else p["first_seen"] != "baseline" and p["first_seen"] >= since


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m phd", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--only", help="comma separated ids from universities.txt / sources.txt")
    ap.add_argument("--no-social", action="store_true", help="skip the Bluesky / Mastodon posts")
    ap.add_argument("--no-model", action="store_true", help="no score, and the German requirement by keywords only")
    ap.add_argument("--out", type=Path, default=ROOT / "reports")
    a = ap.parse_args(argv)
    today, t0, web = dt.date.today(), time.time(), Web()
    unis = [u for u in load() if not a.only or u["id"] in a.only.split(",")]
    with ThreadPoolExecutor(WORKERS) as pool:
        talk = None if a.only or a.no_social else pool.submit(social.leads, web, today, clean, key)
        res = list(pool.map(lambda u: university(web, u, today), unis))
    leads, talk_status = talk.result() if talk else ([], {})
    merge(res)
    posts = [p for r in res for p in r["posts"]]
    remember(posts, today)
    for p in posts:
        p["recent"] = recent(p, today, a.days)
    run = None if a.no_model else german.model(DATA)
    read = run and german.check(posts, run, DATA / "german.json")
    scored = run and score.check(posts, run, DATA / "score.json")
    posts.sort(key=lambda p: (-(p["score"] or 0), "高中低".index(p["fit"]), not p["recent"], p["deadline"] or "9999"))
    from .report import write
    known = {key(p["url"]) for p in posts}
    leads = [p for p in leads if not {key(x) for x in p["links"]} & known]
    files = write(res, posts, today, a.days, a.out, leads, talk_status)
    for r in res:
        print(f"{r['u']['id']:9}{len(r['posts']):4} 筆 / 候選 {r['candidates']:3} / 連結 {r['listed']:4}  {r['status']}  {r['dropped'] or ''}{' 讀取錯誤 ' + str(r['errors']) if r['errors'] else ''}")
    if talk:
        print(f"社群貼文線索 {len(leads)} 則  {talk_status}")
    if read:
        print(f"德語要求:新讀 {read[0]} 筆,沒讀到 {read[1]} 筆(先用關鍵字判斷)")
        print(f"評分:新評 {scored[0]} 筆,沒評到 {scored[1]} 筆")
    print(f"{len(unis)} 個來源,{len(posts)} 筆開放中,{sum(p['recent'] for p in posts)} 筆近 {a.days} 天;{time.time() - t0:.0f} 秒\n" + "\n".join(map(str, files)))
    return 0
