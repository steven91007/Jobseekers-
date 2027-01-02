"""Score + classify job postings against the candidate's real experience with one model call per batch (run_model).

Input rows: [{company, title, url, jd?, jd_source?}] — the ORIGINAL page is always tried first (plain HTTP, JSON-LD
JobPosting preferred); `jd` (a search summary) is only the fallback for a page that blocks robots or needs login,
e.g. LinkedIn, which is not worked around. Neither → error "JD 無法取得". jd_source="original" = `jd` is already the page.
Output per row: {url, company, title, type, score, band, reasons[≤3, 繁體中文], location{city,country,mode},
min_years, level_excluded, german_required, german{verdict,quote,why,source}, eligibility{verdict,kind,quote,why},
guard{flagged,verdict,counts}, posted, deadline, source, scored_at}, or
{url, company, title, excluded: "german", german, reasons} (exclude_german=True, not scored), or
{url, company, title, expired: <why>, posted, deadline} (the page says the job is closed: not scored), or {url, error}.

Before any model reads a JD (2026-11-09, borrowed from ai-job-search):
- jd_guard.py drops hidden HTML, invisible characters and instruction-shaped lines; a flagged JD gets a ⚠ reason;
- the page's own state is read: HTTP 410, a redirect to a listing page, a "no longer available" banner or a
  JSON-LD validThrough in the past → expired. Every fetched JD is archived in data/pipeline/jd/<hash>.json with
  datePosted / validThrough (posted / deadline), so later steps can sweep expired rows without fetching;
- language is decided by german_gate.py, eligibility (clearance / citizenship / UK sponsorship) by
  eligibility_gate.py; a posting older than 30 days gets a ⚠ reason.

Score vs action (2026-11-20, from career-ops): `score`/`band` stay the 1–10 fit (blockers still cap it so sorting sinks
them); `fit_score` is the fit before caps, `blockers` lists the hard stops (german / eligibility / level), and `action`
(apply · consider · research_first · skip) is decided separately: a blocker → skip, a doubt (suspicious legitimacy,
right to work asked for, German unclear) → research_first. `must_haves` carries importance + evidence per JD need
(a "proven" row needs a card code; a missing critical must-have caps the fit at 7), `confidence` says how far to trust
the number (summary-only JD or ≥3 unknown must-haves = low), `legitimacy` is high / caution / suspicious.

Score = fit of the candidate's REAL experience (library cards/bullets/skills + confirmed facts) to the JD's
must-haves, not keyword count: 8–10 apply · 5–7 maybe · ≤4 skip. Cached by URL key in data/pipeline/scores.json.

    python3 score_jobs.py rows.json [--out scored.json] [--batch 5] [--dry-run] [--no-cache] [--keep-german]

Env: CODEX_BIN (default `codex`), PIPELINE_DATA (default <repo>/data/pipeline), SCORE_MODEL (codex -m, optional),
SCORE_ENGINE (opus | codex: who reads and scores; the other one steps in when the quota is used up), CLAUDE_BIN.
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # also under `python3 -I`
import proc  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))  # also under `python3 -I` (no script dir on sys.path)
import eligibility_gate  # noqa: E402
import german_gate  # noqa: E402
import jd_guard  # noqa: E402

REPO = Path(__file__).resolve().parents[4]
LIBDB = REPO / ".claude" / "skills" / "tailor-cv" / "scripts" / "library_db.py"
DATA = Path(os.environ.get("PIPELINE_DATA") or REPO / "data" / "pipeline")
TYPES = ["AI agent", "ML learning", "automation"]
MODES = ["Hybrid", "Remote", "On-site", "未註明"]
IMPORTANCE = ["critical", "high", "preferred"]
EVIDENCE = ["proven", "partly", "missing", "unknown"]
ACTIONS = ["apply", "consider", "research_first", "skip"]
JD_LIMIT = 20000  # page text with site chrome: the language line can sit past 8 000 characters
STALE_DAYS = 30
BONUS = 1  # points for a UK or Australian posting that offers visa sponsorship (candidate's rule, 2027-01-02)
# A closed posting usually says so near the top; looked for in the first EXPIRED_SPAN characters of the visible page.
EXPIRED_SPAN = 2500
EXPIRED_RE = re.compile(
    r"\b(?:this|the)\s+(?:job|position|posting|vacancy|role|opening|job posting|job ad)\s+(?:is\s+)?(?:no longer|not)\s+"
    r"(?:available|active|open|accepting|online)\b|\bno longer accepting applications\b|"
    r"\b(?:position|job|role|vacancy|posting)\s+has\s+(?:already\s+)?(?:been\s+)?(?:filled|closed|expired|removed)\b|"
    r"\b(?:this\s+)?(?:job|posting|vacancy|job ad)\s+(?:has\s+)?expired\b|\bapplications?\s+(?:are|is)\s+(?:now\s+)?closed\b|"
    r"\bstelle\s+ist\s+(?:leider\s+)?(?:nicht mehr|bereits)\s+(?:verfügbar|aktiv|besetzt|vergeben|online)\b|"
    r"\b(?:stellenanzeige|anzeige|stellenangebot)\s+ist\s+(?:nicht mehr\s+\w+|abgelaufen)\b|"
    r"\bvacature\s+is\s+(?:niet meer beschikbaar|gesloten|vervuld)\b", re.I)

# Facts from cv/profile/candidate_confirmations.md that decide eligibility (not CV claims).
CANDIDATE_FACTS = """\
- 6 years of industry experience (Jan 2021 – present; CONF-i2). Current employer: Delta Electronics (Taiwan); earlier Mirle Automation.
- English C1 (confirmed). German: not confirmed (treat a German-language requirement as NOT met).
- Lives in Taiwan, is relocating to Germany, can start on 2027-03-01 (CONF-ba1). Visa: no sponsorship needed for Germany, the Netherlands, Ireland; the United Kingdom and Australia require sponsorship (CONF-i3, CONF-av1), which the employer can give: a JD there that says nothing about it is a normal JD.
- Australia is in scope (candidate, 2026-12-25).
- Abu Dhabi and Dubai (United Arab Emirates) are in scope (candidate, 2027-01-01); the rest of the Emirates is not. The candidate holds no work visa there; employers normally arrange it, so a JD that says nothing about visas is evidence "unknown", not a blocker.
- Arabic: not in the profile (treat a required Arabic as NOT met).
- Lives and works in Taiwan until the move. A job located in Taiwan is in scope (candidate's rule, 2026-11-07) and needs no visa or sponsorship.
- MaterialCheck: phase 1 in production, used by 200+ NPE and engineers (CONF-an); phases 2–3 not delivered."""

RUBRIC = """\
You score job postings for ONE candidate. Use ONLY the candidate profile below (project cards, bullets,
skills, confirmed facts). Do not assume skills that are not listed.

For each job:
1. List the JD's must-haves (required skills, years, domain, language, location/visa constraints).
2. For each must-have (max 8, most important first) fill must_haves: importance = critical (the JD's core duty or a
   hard requirement) / high / preferred (nice-to-have); evidence = proven (name the card/bullet code, e.g. DT1, PS2) /
   partly / missing / unknown (the JD is unclear or the profile cannot tell). Never write "proven" without a code, and
   never guess "unknown" into a pass: an unknown critical must-have is not a match.
3. score (integer 1–10) = how well the candidate's REAL experience covers the must-haves:
   - 9–10: nearly every must-have is proven by production work on the cards; the core duty matches a card.
   - 8: core duty matches; at most one minor must-have only partly covered.
   - 5–7: some core must-haves proven, others missing or only adjacent (maybe apply).
   - 3–4: core duty is outside the profile (different stack/domain) or several hard must-haves missing.
   - 1–2: unrelated role, or a hard blocker (location outside DE/NL/IE/UK/AU/Abu Dhabi/Dubai/Taiwan without remote-from-there).
   A critical must-have that is "missing" caps the score at 7. Keyword overlap alone never raises the score. German is judged separately before scoring: do not score it.
   Visa (UK, Australia): judge the fit as if the candidate could work there. Never list sponsorship, visa or right to work in
   must_haves, never lower the score for it, and do not mention it in reasons. The code reads what the JD says about it.
   Minimum years > 6 or a title level of Staff/Lead/Principal/Head/Director/VP/Manager → level_excluded=true, score ≤ 4.
4. type — the job's main work: "AI agent" (LLM agents, agentic workflows, RAG, tool calling, GenAI apps),
   "ML learning" (model training, computer vision, ML research/engineering, MLOps for models),
   "automation" (Python backend/integration, workflow/RPA, platform/DevOps, data pipelines).
5. reasons: up to 3 short bullets in Traditional Chinese (繁體中文), each naming a concrete match or gap
   (e.g. "LangGraph 採購信件 agent(DT1)直接對應 agent 開發職責", "要求 Kubernetes 生產經驗,履歷沒有"). Keep
   English tool/job names in English.
6. location: city in English as the JD writes it (e.g. "Berlin", "Munich"), country in Traditional Chinese (德國/荷蘭/英國/愛爾蘭/澳洲/阿聯酋/台灣/其他國家名), mode one of
   Hybrid / Remote / On-site / 未註明.
7. min_years: the minimum years the JD requires (integer) or null if not stated.
8. company, title: as the JD states them (English, strip "(m/w/d)"); echo the given values when present.

Return JSON matching the schema: {"jobs": [one object per job, same order, echo the job's id]}.
"""

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["jobs"],
    "properties": {"jobs": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["id", "company", "title", "type", "score", "reasons", "location", "min_years", "level_excluded",
                     "must_haves"],
        "properties": {
            "id": {"type": "string"},
            "company": {"type": "string"},
            "title": {"type": "string"},
            "type": {"type": "string", "enum": TYPES},
            "score": {"type": "integer", "minimum": 1, "maximum": 10},
            "reasons": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
            "location": {"type": "object", "additionalProperties": False, "required": ["city", "country", "mode"],
                         "properties": {"city": {"type": "string"}, "country": {"type": "string"},
                                        "mode": {"type": "string", "enum": MODES}}},
            "min_years": {"type": ["integer", "null"]},
            "level_excluded": {"type": "boolean"},
            "must_haves": {"type": "array", "maxItems": 8, "items": {
                "type": "object", "additionalProperties": False, "required": ["need", "importance", "evidence", "card"],
                "properties": {"need": {"type": "string"},
                               "importance": {"type": "string", "enum": IMPORTANCE},
                               "evidence": {"type": "string", "enum": EVIDENCE},
                               "card": {"type": "string"}}}},
        }}}},
}


def url_key(u):
    """Port of apps_script.gs urlKey_ (LinkedIn job id, else host+path without query)."""
    s = str(u or "").strip()
    m = re.search(r"linkedin\.com/jobs/view/(?:[^/?#]*-)?(\d+)", s) or re.search(r"linkedin\.com/jobs/.*[?&]currentJobId=(\d+)", s)
    if m:
        return "li:" + m.group(1)
    s = s.split("#")[0].split("?")[0]
    return re.sub(r"^https?://(www\.)?", "", s, flags=re.I).rstrip("/").lower()


def band(score):
    return "apply" if score >= 8 else "maybe" if score >= 5 else "skip"


def sha(text):
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:16]


def now():
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


# ---- JD text ----------------------------------------------------------------

def html_to_text(raw):
    """Visible text of an HTML page: script/style/head and hidden elements dropped (jd_guard.visible)."""
    return jd_guard.visible(raw)[0]


def iso_date(v):
    """YYYY-MM-DD from a JSON-LD date ("2026-12-31T23:59:59Z" too), else None. Never guessed from other shapes."""
    m = re.match(r"\s*(\d{4}-\d{2}-\d{2})", str(v or ""))
    return m.group(1) if m else None


def today_iso():
    return dt.datetime.now(dt.timezone.utc).astimezone().date().isoformat()


def jsonld_posting(raw):
    """The schema.org JobPosting embedded in the page: just this job, without sidebars or similar-jobs lists."""
    for m in re.finditer(r"(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>", raw):
        try:
            stack = [json.loads(m.group(1).strip())]
        except ValueError:
            continue
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack += x
            elif isinstance(x, dict):
                kind = x.get("@type")
                if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
                    return x
                if "@graph" in x:
                    stack.append(x["@graph"])
    return None


def posting(raw):
    """{text, page, hidden, posted, deadline} of a job page. text = the JobPosting fields when they hold a real
    description, else the visible page; page = the visible page (where a "no longer available" banner sits)."""
    page, hidden = jd_guard.visible(raw)
    job = jsonld_posting(raw)
    out = {"text": page, "page": page, "hidden": hidden, "posted": None, "deadline": None}
    if job:
        out["posted"], out["deadline"] = iso_date(job.get("datePosted")), iso_date(job.get("validThrough"))
        parts = [job.get(k) for k in ("description", "responsibilities", "qualifications", "skills", "experienceRequirements")]
        body, more = [], []
        for p in parts:
            if isinstance(p, str):
                t, h = jd_guard.visible(html.unescape(p))
                body.append(t)
                more += h
        body = "\n".join(body)
        # Some boards cut the JobPosting description short (Arm: 679 characters); a client-rendered page has no visible text.
        if len(body) >= 1500 or len(body) > len(page):
            out["text"], out["hidden"] = body, hidden + more
    return out


def posting_text(raw):
    """JD text of a job page: JobPosting fields when they hold a real description, else the visible page."""
    return posting(raw)["text"]


class JDText(str):
    """A fetched JD plus what the page said about itself. An empty JDText is falsy (no usable text) but still says
    why: status "expired" (the posting is closed) or "unreachable" (nothing is known; retry another day)."""
    status, why, posted, deadline, final_url = "ok", "", None, None, ""
    hidden = ()


def jd_text(text, **attrs):
    t = JDText(text)
    for k, v in attrs.items():
        setattr(t, k, v)
    return t


def _segments(u):
    return [s for s in urllib.parse.urlsplit(u or "").path.split("/") if s]


def redirected_to_listing(url, final):
    """The job URL now lands on one of its parent paths (a board or careers page), or on an error page."""
    if not final or final.rstrip("/") == (url or "").rstrip("/"):
        return False
    if re.search(r"[?&](?:error|gh_error)=true", final, re.I):
        return True
    a, b = _segments(url), _segments(final)
    return len(b) < len(a) and a[:len(b)] == b


def page_state(url, final, p, today=None):
    """("expired", why) when the page itself says the job is closed, else ("ok", "")."""
    if redirected_to_listing(url, final):
        return "expired", "職缺連結轉址到列表頁"
    if p.get("deadline") and p["deadline"] < (today or today_iso()):
        return "expired", f"截止日 {p['deadline']} 已過"
    m = EXPIRED_RE.search((p.get("page") or "")[:EXPIRED_SPAN])
    if m:
        return "expired", f"頁面寫著「{m.group(0)}」"
    return "ok", ""


def is_indeed(url):
    return bool(re.match(r"https?://(?:[^/?#]*\.)?indeed\.[a-z.]+(?:[/?#:]|$)", url or "", re.I))


def fetch_jd(url, timeout=30, retry_wait=10):
    """Plain GET (one retry when rate limited). Returns a JDText: the text (≥ 400 characters) with status ok or
    expired, or an empty JDText with status expired (HTTP 410, closed page) or unreachable (blocked, login wall,
    404, timeout, too short). None for LinkedIn, which blocks fetching and is not worked around. Indeed is not opened
    either (robots.txt): its JD came through the connector (indeed.py) and is read from the archive."""
    if re.search(r"linkedin\.com", url or "", re.I):
        return None
    if is_indeed(url):
        rec = load_jd(url) or {}
        return jd_text(rec["text"], posted=rec.get("posted")) if rec.get("text") else \
            jd_text("", status="unreachable", why="Indeed 頁面不開放程式讀取")
    gdoc = re.match(r"https?://docs\.google\.com/document/d/([\w-]+)", url or "")
    if gdoc:  # a JD the candidate pasted into a shared Google Doc: the /edit page is a JS shell, read the text export
        return _fetch_gdoc(url, gdoc.group(1), timeout)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (job-pipeline; personal use)",
                                               "Accept-Language": "en"})
    raw, final = None, url
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
                final = r.geturl()
            break
        except urllib.error.HTTPError as e:
            if e.code == 410:
                return jd_text("", status="expired", why="HTTP 410 Gone")
            if e.code not in (429, 503) or attempt:
                return jd_text("", status="unreachable", why=f"HTTP {e.code}")  # a 404 is unreachable, not expired
            time.sleep(retry_wait)
        except Exception as e:
            return jd_text("", status="unreachable", why=type(e).__name__)
    p = posting(raw or "")
    status, why = page_state(url, final, p)
    text = p["text"][:JD_LIMIT] if len(p["text"]) >= 400 else ""
    if not text and status == "ok":
        status, why = "unreachable", "頁面太短(需登入或由 JavaScript 產生)"
    return jd_text(text, status=status, why=why, hidden=p["hidden"], posted=p["posted"], deadline=p["deadline"],
                   final_url=final)


def _fetch_gdoc(url, doc_id, timeout=30):
    """Plain-text export of a Google Doc shared as "anyone with the link". A private doc answers with the sign-in
    page (HTML) → unreachable. A doc is never "expired": it has no posting state."""
    exp = f"https://docs.google.com/document/d/{doc_id}/export?format=txt"
    try:
        with urllib.request.urlopen(urllib.request.Request(exp, headers={"User-Agent": "Mozilla/5.0"}),
                                    timeout=timeout) as r:
            ctype = r.headers.get_content_type()
            raw = r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
    except urllib.error.HTTPError as e:
        return jd_text("", status="unreachable", why=f"Google Doc HTTP {e.code}")
    except Exception as e:
        return jd_text("", status="unreachable", why=type(e).__name__)
    text = raw.lstrip("﻿").replace("\r\n", "\n").strip()
    if ctype != "text/plain" or len(text) < 400:
        return jd_text("", status="unreachable", why="Google Doc 未公開分享或內容太短")
    return jd_text(re.sub(r"\n{3,}", "\n\n", text)[:JD_LIMIT], status="ok", final_url=url)


# ---- JD archive -------------------------------------------------------------

def jd_path(url, jd_dir=None):
    return Path(jd_dir or DATA / "jd") / (sha(url_key(url)) + ".json")


def load_jd(url, jd_dir=None):
    """The archived JD of a posting ({url, key, source, fetched_at, posted, deadline, status, why, guard, text}) or None."""
    try:
        return json.loads(jd_path(url, jd_dir).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def save_jd(url, text, source, jd_dir=None, **meta):
    """Archive the text a model read (cleaned) with the page's own dates. Rewritten only when something changed."""
    path = jd_path(url, jd_dir)
    old = load_jd(url, jd_dir) or {}
    rec = {"url": url, "key": url_key(url), "source": source, "posted": meta.get("posted") or old.get("posted"),
           "deadline": meta.get("deadline") or old.get("deadline"), "status": meta.get("status", "ok"),
           "why": meta.get("why", ""), "guard": meta.get("guard"), "text_sha": sha(text), "text": text}
    if {k: v for k, v in old.items() if k != "fetched_at"} == rec:
        return
    rec["fetched_at"] = now()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def stale_reason(posted, today=None, days=STALE_DAYS):
    """⚠ reason for a posting older than `days` (age is a signal, never a veto), else None."""
    if not posted:
        return None
    try:
        age = (dt.date.fromisoformat(today or today_iso()) - dt.date.fromisoformat(posted)).days
    except ValueError:
        return None
    return f"⚠️ 刊登於 {posted}({age} 天前),可能已不在招" if age > days else None


# ---- candidate profile ------------------------------------------------------

def libdb(*args):
    p = subprocess.run([sys.executable, str(LIBDB), *args], capture_output=True, text=True, cwd=REPO, timeout=120)
    if p.returncode:
        raise RuntimeError(f"library_db.py {' '.join(args)} failed: {p.stderr.strip()[:300]}")
    return p.stdout.strip()


def degrees(path=None):
    """The candidate's degrees, from the private profile (never written in this public code). None found → nothing is claimed."""
    try:
        lines = Path(path or REPO / "cv" / "profile" / "candidate_profile.md").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [re.sub(r"<!--.*?-->", "", ln).strip() for ln in lines if re.match(r"- Education:", ln)]


def build_profile():
    cards = libdb("cards")
    codes = [ln.split(" · ", 1)[0].strip() for ln in cards.splitlines() if " · " in ln]
    detail = "\n\n".join(libdb("card", c) for c in codes)
    skills = "\n".join(ln for ln in libdb("skills", "--rows").splitlines() if ln.startswith("**"))
    seed = REPO / "cv" / "profile" / "library_seed.json"
    facts = json.loads(seed.read_text(encoding="utf-8")).get("facts", []) if seed.exists() else []
    return "\n\n".join([
        "## Confirmed facts\n" + "\n".join([CANDIDATE_FACTS, *degrees(), *("- " + f for f in facts)]),
        "## Project cards (summary)\n" + cards,
        "## Project cards with bullets\n" + detail,
        "## Skills rows\n" + skills,
    ])


# ---- scoring ----------------------------------------------------------------

def prompt_for(batch, profile):
    jobs = "\n\n".join(
        f"### Job id={j['_id']}\nCompany: {j.get('company', '')}\nTitle: {j.get('title', '')}\nURL: {j.get('url', '')}\n"
        f"JD text:\n{(j.get('jd') or '')[:JD_LIMIT]}" for j in batch)
    return f"{RUBRIC}\n# Candidate profile\n{profile}\n\n# Jobs ({len(batch)})\n{jobs}\n"


def run_codex(prompt, timeout=900, schema=None):
    codex = os.environ.get("CODEX_BIN", "codex")
    with tempfile.TemporaryDirectory() as tmp:
        schema_file = Path(tmp) / "schema.json"
        out = Path(tmp) / "out.json"
        schema_file.write_text(json.dumps(schema or SCHEMA), encoding="utf-8")
        cmd = [codex, "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
               "--output-schema", str(schema_file), "-o", str(out), "-C", tmp]
        if os.environ.get("SCORE_MODEL"):
            cmd += ["-m", os.environ["SCORE_MODEL"]]
        p = proc.run(cmd + ["-"], timeout, label="codex_score", input=prompt, cwd=tmp)  # kills the group on timeout
        if p.returncode or not out.exists():
            raise RuntimeError(f"codex exec failed ({p.returncode}): {(p.stderr or p.stdout).strip()[-400:]}")
        text = out.read_text(encoding="utf-8").strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise RuntimeError("codex returned no JSON: " + text[:200])
    return json.loads(m.group(0))


def run_opus(prompt, timeout=900, schema=None):
    """The same question to Claude Opus: one headless `claude -p` without tools, MCP servers, settings or a saved session."""
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [os.environ.get("CLAUDE_BIN", "claude"), "-p", "--model", "opus", "--output-format", "json",
               "--json-schema", json.dumps(schema or SCHEMA), "--tools", "", "--strict-mcp-config", "--setting-sources", "",
               "--no-session-persistence", "--system-prompt", "You judge job postings and answer only with the JSON asked for."]
        p = proc.run(cmd, timeout, label=f"opus_score-{threading.get_ident()}", input=prompt, cwd=tmp, env=proc.claude_env())
    try:
        res = json.loads(p.stdout)
    except ValueError:
        res = {"is_error": True, "result": p.stderr or p.stdout}
    got = res.get("structured_output")
    if p.returncode or res.get("is_error") or not isinstance(got, dict):
        raise RuntimeError(f"claude -p failed ({p.returncode}): {str(res.get('result')).strip()[-400:]}")
    return got


QUOTA = re.compile(r"(?:usage|session|weekly|hourly|5-hour|opus)[\w -]{0,20} limit|hit your [\w -]{0,20}limit|limit reached", re.I)


def run_model(prompt, timeout=900, schema=None):
    """SCORE_ENGINE (opus | codex, default codex) answers; when its quota is used up, the other one does. The answer says who
    it was ("by"). Both used up → an error that says "usage limit"."""
    first = "opus" if os.environ.get("SCORE_ENGINE") == "opus" else "codex"
    for name in (first, "codex" if first == "opus" else "opus"):
        try:
            return {**(run_opus if name == "opus" else run_codex)(prompt, timeout=timeout, schema=schema), "by": name}
        except RuntimeError as e:
            if not QUOTA.search(str(e)):
                raise
    raise RuntimeError("usage limit: Opus 和 Codex 的額度都用完了")


def fake_score(job):
    """Dry-run: deterministic score from the URL, type from title words. No model call."""
    h = int(hashlib.sha1(job["url"].encode()).hexdigest(), 16)
    t = (job.get("title", "") + " " + (job.get("jd") or "")[:500]).lower()
    typ = "AI agent" if re.search(r"agent|llm|genai|gen ai|rag", t) else \
        "ML learning" if re.search(r"machine learning|\bml\b|vision|mlops|data scien", t) else "automation"
    return {"company": job.get("company") or "(dry-run) Company", "title": job.get("title") or "(dry-run) Title",
            "type": typ, "score": 3 + h % 7, "reasons": ["(dry-run) 假評分,未呼叫 Codex"],
            "location": {"city": job.get("city", ""), "country": job.get("country", ""), "mode": "未註明"},
            "min_years": None, "level_excluded": False, "must_haves": []}


def german_reason(gate):
    return "要求德語:「" + (gate.get("quote") or "")[:120] + "」"


def with_flag(reasons, flag):
    """Add a flag within the 3-reason limit; the last reason may be the level/years one, so it stays."""
    return (reasons if len(reasons) < 3 else [reasons[0], reasons[-1]]) + [flag]


ACTION_TAG = {"apply": "投遞", "consider": "可考慮", "research_first": "先查證", "skip": "略過"}


def tagged_reasons(sc):
    """The Sheet has no action column: show the action (and a low confidence) as a tag in front of the first reason."""
    reasons = list(sc.get("reasons") or [])
    if not sc.get("action"):
        return reasons
    tag = "[" + ACTION_TAG[sc["action"]] + ("·信心低" if sc.get("confidence") == "low" else "") + "] "
    return [tag + reasons[0]] + reasons[1:] if reasons else [tag.strip()]


def clean_must_haves(items):
    """Keep well-formed rows; a "proven" row with no card code is only "partly" (evidence must be citable)."""
    out = []
    for m in (items or [])[:8]:
        if not isinstance(m, dict) or not str(m.get("need") or "").strip():
            continue
        imp = m.get("importance") if m.get("importance") in IMPORTANCE else "high"
        ev = m.get("evidence") if m.get("evidence") in EVIDENCE else "unknown"
        card = str(m.get("card") or "").strip()
        if ev == "proven" and not card:
            ev = "partly"
        out.append({"need": str(m["need"]).strip()[:140], "importance": imp, "evidence": ev, "card": card})
    return out


def legitimacy(job, source, today=None):
    """career-ops Block G, from signals already in hand: high / caution / suspicious. Never changes the score.
    Suspicious needs hard evidence (a hidden-instruction JD, or a posting older than 60 days); one soft signal is caution."""
    soft, hard = [], []
    guard = job.get("_guard") or {}
    if guard.get("flagged"):
        (hard if guard.get("hidden") else soft).append("JD 含隱藏內容" if guard.get("hidden") else "JD 含可疑內容")
    posted = job.get("_posted")
    if posted:
        try:
            age = (dt.date.fromisoformat(today or today_iso()) - dt.date.fromisoformat(posted)).days
        except ValueError:
            age = 0
        if age > 60:
            hard.append(f"刊登 {age} 天")
        elif age > STALE_DAYS:
            soft.append(f"刊登 {age} 天")
    if source != "dry-run" and job.get("jd_source") != "original":
        soft.append("只讀到搜尋摘要")
    return {"tier": "suspicious" if hard else "caution" if soft else "high", "signals": hard + soft}


def confidence(job, must_haves):
    """How far the score can be trusted (separate from the score): the JD source plus how many must-haves are unknown."""
    unknown = sum(1 for m in must_haves if m["evidence"] == "unknown")
    if job.get("jd_source") != "original" or not must_haves or unknown >= 3:
        return "low"
    return "medium" if unknown or (job.get("_guard") or {}).get("flagged") else "high"


def decide(fit, score, blockers, legit, elig, gate):
    """Action is separate from the number (career-ops): a hard blocker means skip, a doubt means research first."""
    if blockers:
        return "skip"
    if legit["tier"] == "suspicious" or elig.get("verdict") == "unverified" or gate.get("verdict") == "unclear":
        return "research_first"
    return "apply" if fit >= 8 else "consider" if fit >= 5 else "skip"


def finish(job, res, source, gate=None):
    gate = gate or {}
    score = max(1, min(10, int(res.get("score") or 1)))
    reasons = [str(r).strip() for r in (res.get("reasons") or []) if str(r).strip()][:3]
    loc = res.get("location") or {}
    must_haves = clean_must_haves(res.get("must_haves"))
    # a missing critical must-have caps the fit at 7, whatever the model said (a deterministic check on its number)
    if score >= 8 and any(m["importance"] == "critical" and m["evidence"] == "missing" for m in must_haves):
        score = 7
        reasons = with_flag(reasons, "核心需求「" + next(m["need"] for m in must_haves
                                                      if m["importance"] == "critical" and m["evidence"] == "missing")[:60] + "」履歷沒有,上限 7 分")
    fit_score = score  # the fit before any blocker caps it
    blockers = []
    if res.get("level_excluded") or (res.get("min_years") or 0) > 6:
        if score > 4:
            score = 4
            reasons = (reasons[:2] + ["職級或年資超出條件(>6 年或 Staff/Lead 級)"])
        blockers.append("level")
    elig = eligibility_gate.check(job.get("jd"), job.get("country") or loc.get("country"))
    if elig["verdict"] == "fail":
        score = min(score, 3)
        blockers.append("eligibility")
    elif elig["verdict"] == "pass" and not blockers and not eligibility_gate.is_ae(job.get("country") or loc.get("country")):
        score = min(10, score + BONUS)
    # the German flags below stay last; these go in before them
    for flag in (eligibility_gate.reason(elig), jd_guard.reason(job.get("_guard")), stale_reason(job.get("_posted"))):
        if flag:
            reasons = with_flag(reasons, flag)
    if gate.get("verdict") == "required":
        score = min(score, 3)
        blockers.append("german")
        reasons = with_flag(reasons, german_reason(gate))
    elif gate.get("verdict") == "unclear":
        score = min(score, 4)
        reasons = with_flag(reasons, "⚠️ 德語要求待確認:" + (gate.get("why") or "") + ("「" + gate["quote"][:120] + "」" if gate.get("quote") else ""))
    elif gate and gate.get("source") != "original":
        reasons = with_flag(reasons, "⚠️ 只讀到搜尋摘要,語言要求未核對 JD 原文")
    mode = loc.get("mode") if loc.get("mode") in MODES else "未註明"
    legit = legitimacy(job, source)
    return {"url": job["url"], "company": job.get("company") or res.get("company", ""),
            "title": job.get("title") or res.get("title", ""),
            "type": res.get("type") if res.get("type") in TYPES else "automation",
            "score": score, "band": band(score), "reasons": reasons,
            "fit_score": fit_score, "action": decide(max(fit_score, score) if elig["verdict"] == "pass" else fit_score, score, blockers, legit, elig, gate), "blockers": blockers,
            "must_haves": must_haves, "confidence": confidence(job, must_haves), "legitimacy": legit,
            "location": {"city": loc.get("city") or job.get("city", ""), "country": loc.get("country") or job.get("country", ""),
                         "mode": mode},
            "min_years": res.get("min_years"), "level_excluded": bool(res.get("level_excluded")),
            "german_required": gate.get("verdict") == "required", "german": gate, "eligibility": elig,
            "guard": jd_guard.summary(job["_guard"]) if job.get("_guard") else None,
            "posted": job.get("_posted"), "deadline": job.get("_deadline"),
            "source": source, "scored_at": now(), "jd_sha": job.get("_input_sha") or sha(job.get("jd"))}


def load_cache(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def save_cache(path, cache):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def expired_result(job, page):
    return {"url": job["url"], "company": job.get("company", ""), "title": job.get("title", ""),
            "expired": getattr(page, "why", "") or "職缺已關閉", "posted": getattr(page, "posted", None),
            "deadline": getattr(page, "deadline", None)}


def score_jobs(rows, dry_run=False, batch_size=5, use_cache=True, cache_path=None, fetch=fetch_jd, log=print,
               exclude_german=False, german_cache=None, jd_dir=None):
    """Return one result per input row (same order). Cache hits skip the model call.
    Each row's language is judged first, from the original JD when it can be fetched. exclude_german=True returns
    a job that requires German as {excluded: "german"} without scoring it (the daily search); otherwise it is
    scored and capped (a job the candidate picked themselves). A page that says the job is closed returns
    {expired} without scoring. Every JD is cleaned by jd_guard before a model reads it and archived in jd_dir
    (default: next to the score cache, data/pipeline/jd/)."""
    cache_path = Path(cache_path or DATA / "scores.json")
    jd_dir = Path(jd_dir) if jd_dir else cache_path.parent / "jd"
    cache = load_cache(cache_path)
    results = {}
    todo = []
    for i, row in enumerate(rows):
        job = dict(row)
        job["url"] = str(job.get("url") or "").strip()
        if not re.match(r"https?://", job["url"]):
            results[i] = {"url": job["url"], "error": "沒有職缺連結"}
            continue
        hit = cache.get(url_key(job["url"]))
        if (use_cache and hit and hit.get("source") != "dry-run" and hit.get("german")
                and hit.get("action")  # a result scored the old way (no action / must_haves) is scored again
                and (not job.get("jd") or hit.get("jd_sha") == sha(job["jd"]))):
            results[i] = {**hit, "cached": True}
            continue
        job["_input_sha"] = sha(job.get("jd"))
        page = job.get("jd") if job.get("jd_source") == "original" else None  # the caller fetched it (step_interest)
        if job.get("jd_source") != "original":
            page = fetch(job["url"]) if fetch and (not dry_run or not job.get("jd")) else None
            # a page shorter than the summary holds a stub, not the posting
            if page and getattr(page, "status", "ok") != "expired" and len(page) >= len(job.get("jd") or ""):
                job["jd"], job["jd_source"] = page, "original"
            else:
                job["jd_source"] = "summary"
        if getattr(page, "status", "ok") == "expired":  # the page itself says closed: no model call
            results[i] = expired_result(job, page)
            if page and not dry_run:
                save_jd(job["url"], jd_guard.guard(str(page))["text"], "original", jd_dir, status="expired",
                        why=page.why, posted=page.posted, deadline=page.deadline)
            continue
        if not job.get("jd"):
            results[i] = {"url": job["url"], "error": "JD 無法取得(頁面擋抓取或需登入)"}
            continue
        src = job["jd"]
        g = jd_guard.guard(str(src), "text", hidden=getattr(src, "hidden", ()) if job["jd_source"] == "original" else ())
        job["jd"], job["_guard"] = g["text"], g
        job["_posted"], job["_deadline"] = getattr(src, "posted", None), getattr(src, "deadline", None)
        if not job["jd"].strip():
            results[i] = {"url": job["url"], "error": "JD 清理後沒有內容(" + g["verdict"] + ")"}
            continue
        # a German demand hidden on the page must still reach the German gate (never the scorer)
        hidden_de = [s for b in g["hidden"] for s in german_gate.hard_lines(b) if not jd_guard.INSTRUCTION.search(s)]
        job["_gate_text"] = job["jd"] + ("\n" + "\n".join(dict.fromkeys(hidden_de)) if hidden_de else "")
        if g["flagged"]:
            log(f"{g['verdict']} · {job['url']}")
        if not dry_run:
            save_jd(job["url"], job["jd"], job["jd_source"], jd_dir, posted=job["_posted"], deadline=job["_deadline"],
                    guard=jd_guard.summary(g))
        job["_id"] = str(i)
        todo.append((i, job))
    gates = german_gate.check(
        [{"key": url_key(j["url"]), "url": j["url"], "text": j["_gate_text"], "source": j["jd_source"],
          "company": j.get("company", ""), "title": j.get("title", "")} for _, j in todo],
        runner=run_model, dry_run=dry_run, cache_path=german_cache, batch_size=batch_size, log=log)
    if exclude_german:
        kept = []
        for i, job in todo:
            gate = gates[url_key(job["url"])]
            if gate["verdict"] == "required":
                results[i] = {"url": job["url"], "company": job.get("company", ""), "title": job.get("title", ""),
                              "excluded": "german", "german": gate, "german_required": True, "reasons": [german_reason(gate)]}
            else:
                kept.append((i, job))
        todo = kept
    profile = None
    for b in range(0, len(todo), batch_size):
        chunk = todo[b:b + batch_size]
        if dry_run:
            out = {str(i): fake_score(j) for i, j in chunk}
            source = "dry-run"
        else:
            profile = profile or build_profile()
            try:
                got = run_model(prompt_for([j for _, j in chunk], profile))
                out = {str(x.get("id")): x for x in got.get("jobs", [])}
            except Exception as e:  # one failed batch never stops the run
                log(f"score batch failed: {e}")
                got, out = {}, {}
            source = got.get("by", "codex")
        for i, job in chunk:
            res = out.get(str(i))
            if not res:
                results[i] = {"url": job["url"], "error": "評分失敗(Codex 沒有回傳這筆)"}
                continue
            results[i] = finish(job, res, source, gates[url_key(job["url"])])
            if source != "dry-run":  # a dry run never touches the real cache
                cache[url_key(job["url"])] = results[i]
        if not dry_run:
            save_cache(cache_path, cache)
    return [results[i] for i in range(len(rows))]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rows")
    ap.add_argument("--out")
    ap.add_argument("--batch", type=int, default=5)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--keep-german", action="store_true", help="score a job that requires German instead of excluding it")
    ap.add_argument("--print-prompt", action="store_true", help="print the prompt for the first batch and exit")
    a = ap.parse_args()
    os.environ.setdefault("SCORE_ENGINE", "codex" if os.environ.get("CODEX_BIN") else "opus")
    rows = json.loads(Path(a.rows).read_text(encoding="utf-8"))
    if a.print_prompt:
        print(prompt_for([{**r, "_id": str(i)} for i, r in enumerate(rows[:a.batch])], build_profile()))
        return
    res = score_jobs(rows, dry_run=a.dry_run, batch_size=a.batch, use_cache=not a.no_cache,
                     exclude_german=not a.keep_german, log=lambda m: print(m, file=sys.stderr))
    text = json.dumps(res, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
