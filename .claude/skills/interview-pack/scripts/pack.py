#!/usr/bin/env python3
"""pack.py - 面試預判包 (interview forecast pack) for one scheduled interview round (stdlib; WSL python3).

  init     --jd <Co> --round R --when "YYYY-MM-DD HH:MM" --tz Europe/Berlin [--candidate-tz Asia/Taipei]
           [--duration 45] [--format "video (Teams)"] [--language English] [--interviewer-name N]
           [--interviewer-title T] [--interviewer-url U] [--expect "…"] [--quote "…"] [--process "…" …]
           [--raw-file invite.txt] [--test] [--force]         -> $D/11_pack/<round>/invite.json
  context  --jd <Co> [--round R]                               capped context for the writer (Opus)
  check    --jd <Co> [--round R] [--json pack.json]            schema, budgets, truth, sources, round (exit 1 on error)
  build    --jd <Co> [--round R] [--force]                     check + pack.md + PPTX + A4 one-pager PDF
  preview  --jd <Co> [--round R]                               PPTX -> PNG per slide (LibreOffice) for a visual check
  selftest                                                      schema + truth cases + a tiny build in a temp dir

Pack dir = $D/11_pack/<round>/ (one per round; a new invite for the next round gets its own dir).
`--round` defaults to the most recently modified round dir. The script never calls the network.
"""
import argparse, datetime as dt, glob, json, os, re, shutil, subprocess, sys, tempfile
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, *[".."] * 4))
IP_DIR = os.path.join(ROOT, ".claude", "skills", "interview-prep", "scripts")
sys.path.insert(0, HERE)
sys.path.insert(0, IP_DIR)
import layout  # noqa: E402
import truth  # noqa: E402
import interview_prep as ip  # noqa: E402  (app, picks, lib, gap_sections, profile_excerpt, cap, read)
from company_research import _load as company_json, excerpt as company_excerpt, PRIVATE  # noqa: E402

PROFILE = os.path.join(ROOT, "cv", "profile", "candidate_profile.md")
BUILD_SH = os.path.join(HERE, "build_pack.sh")
CTX_CAP = 19500
TZ_LABEL = {"Asia/Taipei": "台灣", "Europe/Berlin": "德國", "Europe/Amsterdam": "荷蘭", "Europe/Dublin": "愛爾蘭",
            "Europe/London": "英國", "Europe/Paris": "法國", "Europe/Zurich": "瑞士", "Europe/Vienna": "奧地利",
            "Europe/Stockholm": "瑞典", "Europe/Oslo": "挪威", "Europe/Copenhagen": "丹麥", "Europe/Madrid": "西班牙",
            "Europe/Warsaw": "波蘭", "UTC": "UTC"}
WEEK = "一二三四五六日"
CITIES = ("Amsterdam", "Rotterdam", "Utrecht", "Eindhoven", "Berlin", "Munich", "München", "Hamburg", "Frankfurt",
          "Cologne", "Köln", "Stuttgart", "Düsseldorf", "Dublin", "London", "Manchester", "Cambridge", "Edinburgh",
          "Paris", "Zurich", "Vienna", "Mülheim-Kärlich", "Barcelona", "Lisbon", "Stockholm", "Copenhagen", "Oslo")
CAND_MARK = re.compile(r"我|你(?!們)|妳(?!們)|候選人|\b(?:I|I'm|I've|I'd|My|Me|We|Our)\b|\b(?:my|me|we|our|ours|myself)\b")
CLAUSE = re.compile(r"[。；;！？!?\n]|(?<=[a-z\)])\.\s")
# per-block plain numbers that are structure, not claims ("first 30 days", "60-second intro")
NEUTRAL = {"deliverables": {"30", "90", "180"}, "fears.english": {"60"}, "fears.senior": {"30"},
           "onepager": {"10", "30", "60", "90"}, "questions.asks": {"30", "90"}, "questions.situational": {"90"}}
PROFILE_OK = ("cover", "questions.motivation", "questions.asks", "fears.abroad", "fears.english", "onepager")
INVITE_OK = ("cover", "onepager", "interviewer")
ROUND_RULES = {
    # round -> list of (path, regex, message, level)
    "hr-screen": [("questions.motivation.logistics", r"salary|薪|compensation|TODO", "an HR screen asks salary: logistics must cover it (or say TODO candidate)", "error"),
                  ("questions.motivation.logistics", r"notice|預告|start|到職|2027", "an HR screen asks start date / notice: logistics must cover it", "error"),
                  ("onepager.quick_questions", r"[Ww]hy|動機|為何|為什麼", "an HR screen opens with motivation: one quick question must be a why-question", "error")],
    "hiring-manager": [("questions.asks", r"90|success|成功|first|team|團隊|roadmap|priorit|優先", "HM asks should probe success criteria / first 90 days / team priorities", "warn"),
                       ("deliverables", r"\S", "", "error")],
    "technical": [("questions.situational", r"design|architect|trade-?off|latency|throughput|debug|code|coding|test|scal|設計|架構|取捨|除錯|效能",
                   "a technical round: situational questions must be technical (design, trade-offs, debugging, coding)", "error2")],
    "system-design": [("questions.situational", r"design|architect|scal|trade-?off|latency|throughput|failure|設計|架構|擴展|取捨|故障",
                       "a system-design round: situational questions must be design questions", "error2")],
    "panel": [("interviewer.note", r"panel|多位|several|多人|面試官們|interviewers", "a panel: the interviewer note should say several interviewers and how to handle them", "warn")],
    "final": [("questions.asks", r"cultur|value|team|文化|價值|團隊|grow|成長", "a final/culture round: asks should cover culture, values or team", "warn")],
}


# ---------------------------------------------------------------- helpers
def read(p):
    return ip.read(p)


def jload(p):
    return json.load(open(p, encoding="utf-8"))


def norm_round(r):
    r = (r or "").strip().lower()
    r = layout.ROUND_ALIASES.get(r, r)
    if r not in layout.ROUNDS:
        sys.exit(f"unknown round '{r}' (use one of {', '.join(layout.ROUNDS)})")
    return r


def pack_root(d):
    return os.path.join(d, "11_pack")


def pack_dir(jd, rnd=None, must=True):
    _, _, _, d = ip.app(jd)
    root = pack_root(d)
    if rnd:
        p = os.path.join(root, norm_round(rnd))
    else:
        dirs = sorted((x for x in glob.glob(os.path.join(root, "*")) if os.path.isfile(os.path.join(x, "invite.json"))),
                      key=os.path.getmtime)
        if not dirs:
            if must:
                sys.exit(f"no invite yet under {root} — run `pack.py init --jd {jd} --round … --when …` first")
            return None
        p = dirs[-1]
    if must and not os.path.isfile(os.path.join(p, "invite.json")):
        sys.exit(f"no invite.json in {p} — run `pack.py init` first")
    return p


def times(inv):
    """-> dict(date, cand_line, co_line, line): the cover's time line for both time zones."""
    tz, ctz = inv.get("tz") or "Europe/Berlin", inv.get("candidate_tz") or "Asia/Taipei"
    t = dt.datetime.strptime(inv["when"], "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(tz))
    c = t.astimezone(ZoneInfo(ctz))
    lab = lambda z: TZ_LABEL.get(z, z.split("/")[-1].replace("_", " "))  # noqa: E731
    cd = f"{c.month}/{c.day}（{WEEK[c.weekday()]}）"
    line = f"{cd}{lab(ctz)}時間 {c:%H:%M} ＝ {lab(tz)}時間 {t:%H:%M}（{t.tzname()}）"
    if c.date() != t.date():
        line = f"{cd}{lab(ctz)}時間 {c:%H:%M} ＝ {t.month}/{t.day}（{WEEK[t.weekday()]}）{lab(tz)}時間 {t:%H:%M}（{t.tzname()}）"
    if ctz == tz:
        line = f"{cd}{t:%H:%M}（{t.tzname()}）"
    return {"date": t.date().isoformat(), "line": line, "co": f"{lab(tz)} {t:%H:%M}", "cand": f"{lab(ctz)} {c:%H:%M}",
            "short": f"{lab(tz)} {t:%H:%M} ＝ {lab(ctz)} {c:%H:%M}" if ctz != tz else f"{t:%H:%M}"}


def invite_text(inv):
    iv = inv.get("interviewer") or {}
    parts = [inv.get("when", ""), times(inv)["line"], inv.get("format", ""), inv.get("language", ""),
             str(inv.get("duration_min") or ""), iv.get("name", ""), iv.get("title", ""), inv.get("expect", ""),
             inv.get("quote", ""), " ".join(inv.get("process") or []), inv.get("raw", "")]
    return "\n".join(p for p in parts if p)


def conf_relevant(n=1600):
    """CONF items about relocation, visa, notice, start date, languages (logistics answers cite these)."""
    items, skipped, _ = truth.conf_items()
    keys = re.compile(r"visa|sponsor|\bmov(?:e|es|ing)\b|relocat|notice period|start date|\bEnglish\b|\bGerman\b|Blue Card|right to work", re.I)
    out = []
    for k, texts in items.items():
        if k in skipped:
            continue
        for t in texts:
            if keys.search(t) and not truth.SKIP_MARK.search(t):
                out.append(f"- CONF-{k}: {t}")
    return ip.cap("\n".join(reversed(out)), n)   # newest first: later rounds supersede earlier ones


def cover_letter_text(jd, company):
    """The submitted cover letter's plain text, '' when none: $D/letter.txt or cv/cover_letters/*_<Co>_*/letter.txt."""
    _, _, _, d = ip.app(jd)
    cands = [os.path.join(d, "letter.txt")]
    first = re.sub(r"\W+", "", (company or jd).split()[0])
    for key in (first, jd):  # cv/cover_letters/<dir> or cv/cover_letters/<Country>/<dir>
        hits = [*glob.glob(os.path.join(ROOT, "cv", "cover_letters", f"*_{key}_*", "letter.txt")),
                *glob.glob(os.path.join(ROOT, "cv", "cover_letters", "*", f"*_{key}_*", "letter.txt"))]
        cands += sorted(hits, key=os.path.getmtime, reverse=True)
    for p in cands:
        t = read(p)
        if t.strip():
            return t, os.path.relpath(p, ROOT)
    return "", ""


def interview_items(d):
    p = os.path.join(d, "10_interview.json")
    try:
        return jload(p)
    except Exception:
        return []


def src_facts(cj, ids):
    """Company facts in 02_company.json that cite any of `ids` (plus those sources' titles and dates)."""
    ids = set(ids)
    out = []
    for sec in ("snapshot", "product_team", "tech_stack", "news", "hooks", "risks", "interview_process", "questions"):
        for it in cj.get(sec) or []:
            if set(it.get("src") or []) & ids:
                out += [str(it.get(k) or "") for k in ("text", "headline", "date", "company_fact", "tech", "evidence", "question")]
    for s in cj.get("sources") or []:
        if s.get("id") in ids:
            out += [s.get("title") or "", s.get("published") or ""]
    return "\n".join(x for x in out if x)


# ---------------------------------------------------------------- init
def cmd_init(a):
    jd, company, title, d = ip.app(a.jd)
    rnd = norm_round(a.round)
    try:
        dt.datetime.strptime(a.when, "%Y-%m-%d %H:%M")
        ZoneInfo(a.tz), ZoneInfo(a.candidate_tz)
    except Exception as e:
        sys.exit(f"bad --when/--tz: {e} (format 'YYYY-MM-DD HH:MM', IANA zones such as Europe/Berlin)")
    out = os.path.join(pack_root(d), rnd)
    p = os.path.join(out, "invite.json")
    if os.path.exists(p) and not a.force:
        sys.exit(f"{p} exists (use --force to replace it)")
    cj = company_json(jd) or {}
    process = a.process or [x.get("text", "") for x in cj.get("interview_process") or []]
    inv = {"jd": jd, "company": company, "title": title, "round": rnd, "round_no": a.round_no, "when": a.when,
           "tz": a.tz, "candidate_tz": a.candidate_tz, "duration_min": a.duration, "format": a.format or "",
           "language": a.language or "", "interviewer": {"name": a.interviewer_name or "", "title": a.interviewer_title or "",
                                                         "url": a.interviewer_url or ""},
           "expect": a.expect or "", "quote": a.quote or "", "process": process,
           "process_source": "invite" if a.process else ("02_company.json interview_process" if process else ""),
           "test": bool(a.test), "raw": read(a.raw_file) if a.raw_file else "",
           "created": dt.date.today().isoformat()}
    os.makedirs(out, exist_ok=True)
    json.dump(inv, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"wrote {p}\n{times(inv)['line']} · {layout.ROUNDS[rnd][0]}" + (" · TEST INVITE" if inv["test"] else ""))


# ---------------------------------------------------------------- context
def cmd_context(a):
    jd, company, title, d = ip.app(a.jd)
    pdir = pack_dir(jd, a.round)
    inv = jload(os.path.join(pdir, "invite.json"))
    rnd = inv["round"]
    con = ip.db()
    S = []
    tm = times(inv)
    iv = inv.get("interviewer") or {}
    S.append(("Invite (this round)", "\n".join(x for x in [
        f"- round: {rnd} = {layout.ROUNDS[rnd][0]}" + (f" (round {inv['round_no']})" if inv.get("round_no") else "")
        + (" · TEST INVITE" if inv.get("test") else ""),
        f"- time: {tm['line']}" + (f" · {inv['duration_min']} min" if inv.get("duration_min") else ""),
        f"- format / language: {inv.get('format') or '?'} / {inv.get('language') or '?'}",
        f"- interviewer: {iv.get('name') or '面試官未知 (no name in the invite)'}" + (f", {iv['title']}" if iv.get("title") else "")
        + (f" · {iv['url']}" if iv.get("url") else ""),
        f"- said to expect: {inv.get('expect')}" if inv.get("expect") else "",
        f"- invite quote (verbatim): {inv.get('quote')}" if inv.get("quote") else "- invite quote: (none; cover.quote = a one-line ✦ framing of the round, no fake quote)",
        f"- process ({inv.get('process_source') or 'unknown'}): " + " | ".join(inv.get("process") or ["unknown"]),
        f"- this round weights: {layout.ROUNDS[rnd][1]}",
        f"- raw invite: {ip.cap(inv['raw'], 700)}" if inv.get("raw") else ""] if x)))
    S.append(("JD brief (01_jd.md)", ip.cap(read(os.path.join(d, "01_jd.md")), 1400)))
    cj = company_json(jd) or {}
    if cj:
        srcs = "\n".join(f"- {s['id']}: {s.get('publisher', '')} · {s.get('title', '')[:90]} · {s.get('published', '')}"
                         for s in cj.get("sources") or [])
        S.append((f"Company research (researched {cj.get('researched')} = 查核日; cite src ids)",
                  company_excerpt(jd, 2400) + "\n" + ip.cap(srcs, 1200)))
        risks = "\n".join(f"- {r.get('kind')}: {r.get('text')} [{','.join(r.get('src') or [])}]" for r in cj.get("risks") or [])
        news = "\n".join(f"- {n.get('date')}: {n.get('headline')}. {n.get('text')} [{','.join(n.get('src') or [])}]"
                         for n in cj.get("news") or [])
        S.append(("Company facts with numbers (news, risks; numbers usable only with these src ids)", ip.cap(news + "\n" + risks, 1400)))
    else:
        S.append(("Company research", "(no 02_company.json: company_intel must say 公司情報未查 — run /company-research first)"))
    rc, delta = ip.lib("render", "--jd", jd, "--part", "delta")
    heads = [l for l in delta.splitlines() if l.strip() and not l.startswith("- ")]
    S.append(("Scope line + card contexts as submitted", ip.cap("\n".join(heads), 800) if rc == 0 else "(render failed)"))
    bl = []
    for kind, code, lead in ip.picks(jd):
        if kind == "bullet":
            b = con.execute("select project_code,body,metric,conf from bullets where code=?", (code,)).fetchone()
            if b:
                bl.append(f"- **{code}** (card {b[0]}) {lead} | {b[1]} | metric: {b[2] or '-'} | {b[3] or '-'}")
    S.append(("Picked bullets (cite these codes in `bullets`)", ip.cap("\n".join(bl), 2400)))
    cvt = read(os.path.join(d, "03_cv.md"))
    oncv = cvt + "\n" + "\n".join(truth.corpus_for(con, c, cvt) for k, c, _ in ip.picks(jd) if k == "bullet")
    cl = []
    for kind, code, _ in ip.picks(jd):
        if kind == "card":
            p = con.execute("select name,metrics from projects where code=?", (code,)).fetchone()
            cl.append(truth.card_metrics_line(code, p[0], p[1], oncv))
    S.append(("Picked cards (metrics on this CV)", ip.cap("\n".join(cl), 600)))
    m = re.search(r"\*\*PROFESSIONAL PROFILE\*\*\s*(.+?)\n\*\*", cvt, re.S)
    roles = [l for l in cvt.splitlines() if re.match(r"\*\*[^*]+\*\*\s+\|", l) or l.startswith("- **~") or l.startswith("- **8")]
    S.append(("CV profile + roles (03_cv.md)", ip.cap((m.group(1).strip() if m else "") + "\n" + "\n".join(roles), 900)))
    qa = interview_items(d)
    if qa:
        by = {}
        for i, q in enumerate(qa, 1):
            by.setdefault(q.get("kind"), []).append((i, q))
        lines = []
        for k in ("motivation", "intro", "behavioural", "project", "technical", "system-design", "gap", "ask"):
            for i, q in by.get(k, []):
                ans = ip.cap(q.get("answer", ""), {"motivation": 900, "intro": 260}.get(k, 110))
                lines.append(f"- 10_interview#{i} [{k}{' · reported ' + q['reported'] if q.get('reported') else ''} · "
                             f"bullets {q.get('bullets') or '-'}] {q['question']} → {ans}")
        S.append(("Prepared answers on file (10_interview.json; motivation/intro in full = the on-file answers)", ip.cap("\n".join(lines), 4600)))
    else:
        S.append(("Prepared answers on file", "(no 10_interview.json — run /interview-prep first; motivation.original.from = none)"))
    lt, lp = cover_letter_text(jd, company)
    S.append(("Cover letter on file", f"({lp}) " + ip.cap(lt, 900) if lt else "(none)"))
    rc, gaps = ip.lib("gaps", "--jd", jd)
    if rc == 0:
        gl = ["Never claim these; name them honestly when asked:"]
        for code, name, terms, _ in ip.gap_sections(gaps):
            gl.append(f"- {code} {name}: {', '.join(terms) if terms else '(no term)'}")
        S.append(("Gaps", ip.cap("\n".join(gl), 800)))
    S.append(("CONF items: relocation, visa, notice, start, languages (cite in `conf`)", conf_relevant(1100)))
    S.append(("Candidate profile (selected)", ip.profile_excerpt(1300)))
    out = [f"# Interview-pack context: {company} · {title} · {layout.ROUNDS[rnd][0]} (JD `{jd}`)",
           f"Pack dir: `{pdir}` · write `pack.json` there (schema: references/pack_schema.md)", ""]
    for h, b in S:
        out += [f"## {h}", b, ""]
    text = "\n".join(out)
    if len(text) > CTX_CAP:
        text = text[:CTX_CAP - 20] + "\n…[context cut]"
    print(text)


# ---------------------------------------------------------------- check
def leaves(val):
    """All strings under val (dicts/lists), skipping evidence keys and urls."""
    if isinstance(val, str):
        yield val
    elif isinstance(val, list):
        for v in val:
            yield from leaves(v)
    elif isinstance(val, dict):
        for k, v in val.items():
            if k not in layout.EV_KEYS + ("url", "from", "reported"):
                yield from leaves(v)


def blocks(val, path="", ev=None):
    """-> [(path, own_strings, bullets, conf, src)] with evidence inherited from enclosing objects."""
    ev = ev or ([], [], [])
    out = []
    if isinstance(val, dict):
        mine = tuple(sorted(set(ev[i]) | set(val.get(k) or [])) for i, k in enumerate(layout.EV_KEYS))
        own = []
        for k, v in val.items():
            if k in layout.EV_KEYS + ("url", "from", "reported"):
                continue
            p = f"{path}.{k}" if path else k
            if isinstance(v, str):
                own.append((p, v))
            else:
                out += blocks(v, p, mine)
        if own:
            out.insert(0, (path, own, *mine))
    elif isinstance(val, list):
        own = []
        for i, v in enumerate(val):
            p = f"{path}[{i}]"
            if isinstance(v, str):
                own.append((p, v))
            else:
                out += blocks(v, p, ev)
        if own:
            out.insert(0, (path, own, *ev))
    return out


def under(path, prefixes):
    return any(path == p or path.startswith(p + ".") or path.startswith(p + "[") for p in prefixes)


class Ctx:
    """Everything `check` needs about one application; built once (the selftest reuses it)."""
    def __init__(self, jd):
        self.jd, self.company, self.title, self.d = ip.app(jd)
        self.con = ip.db()
        self.bullets = {r[0] for r in self.con.execute("select code from bullets")}
        self.cv = read(os.path.join(self.d, "03_cv.md"))
        self.jd_text = read(os.path.join(self.d, "jd.md")) + "\n" + read(os.path.join(self.d, "01_jd.md"))
        self.profile = re.sub(r"<!--.*?-->", "", read(PROFILE), flags=re.S)
        self.conf, self.conf_skipped, _ = truth.conf_items()
        self.cj = company_json(self.jd) or {}
        self.src_ids = {s.get("id") for s in self.cj.get("sources") or []}
        self.qa = interview_items(self.d)
        self.letter, self.letter_path = cover_letter_text(self.jd, self.company)
        self.office = self.cj.get("office_city") or ""


def conf_numbers(ctx, refs, label, warns):
    nums = {}
    for ref in refs:
        for key in truth.conf_refs(ref if ref.startswith("CONF") else "CONF-" + ref):
            texts = ctx.conf.get(key) if re.search(r"\d", key) else \
                [x for k, v in ctx.conf.items() if re.fullmatch(re.escape(key) + r"\d+", k) for x in v]
            if texts is None:
                warns.append(f"{label}: cites CONF-{key}, not in candidate_confirmations.md")
                continue
            if key in ctx.conf_skipped:
                warns.append(f"{label}: CONF-{key} is {ctx.conf_skipped[key]}; its numbers are not accepted")
                continue
            for x in texts:
                if not truth.SKIP_MARK.search(x):
                    for t in truth.numbers(x):
                        nums.setdefault(t, set()).add("CONF-" + key)
    return nums


def norm_ws(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


def check_pack(pack, inv, ctx):
    """-> (errors, warnings)."""
    errs, warns = [], []
    layout.walk(layout.SPEC, pack, "", errs)
    if errs:
        return errs, warns   # shape first; the content checks below assume the schema
    rnd = inv.get("round")
    if pack.get("round") != rnd:
        errs.append(f"round: pack says '{pack.get('round')}', the invite says '{rnd}' (one pack per round dir)")
    if pack.get("jd") != ctx.jd:
        errs.append(f"jd: pack says '{pack.get('jd')}', application is '{ctx.jd}'")
    label = layout.ROUNDS.get(rnd, ("?",))[0]
    if label not in pack["cover"]["round_line"] and rnd not in pack["cover"]["round_line"]:
        errs.append(f"cover.round_line must name the round ('{label}')")
    inv_txt = invite_text(inv)
    tm = times(inv)
    # ---- evidence codes
    for path, own, bl, cf, sr in blocks(pack):
        for b in bl:
            if b not in ctx.bullets:
                errs.append(f"{path}: unknown bullet code {b}")
        for s in sr:
            if s.startswith("http"):
                warns.append(f"{path}: src is a URL not in 02_company.json sources ({s[:60]}); the script cannot verify its numbers")
            elif s not in ctx.src_ids:
                errs.append(f"{path}: src {s} is not a source id in 02_company.json")
    # ---- truth check per block
    cand_base = ctx.cv
    for path, own, bl, cf, sr in blocks(pack):
        top = path.split(".")[0].split("[")[0]
        side = "company" if top == "company_intel" else "interviewer" if top == "interviewer" else "candidate"
        hard = cand_base + "\n" + "\n".join(truth.corpus_for(ctx.con, b, ctx.cv) for b in bl)
        if under(path, PROFILE_OK):
            hard += "\n" + ctx.profile
        if under(path, INVITE_OK):
            hard += "\n" + inv_txt
        hard_n = truth.numbers(hard)
        neutral = set().union(*[v for k, v in NEUTRAL.items() if under(path, (k,))] or [set()])
        company = src_facts(ctx.cj, [s for s in sr if not s.startswith("http")]) + "\n" + ctx.jd_text + "\n" + inv_txt
        company_n = truth.numbers(company)
        cnums = conf_numbers(ctx, cf, path, warns)
        for p, text in own:
            if "TODO candidate" in text:
                warns.append(f"{p}: TODO candidate: {text[text.find('TODO candidate'):][:70]}")
            for clause in CLAUSE.split(text):
                cand = bool(CAND_MARK.search(clause))
                for tok in dict.fromkeys(truth.toks(clause)):
                    if tok[1] == "" and tok[0] in neutral:
                        continue
                    if side == "company":
                        if tok not in company_n:
                            errs.append(f"{p}: number '{truth.fmt(tok)}' not in the cited sources' facts ({','.join(sr) or 'no src'})")
                        continue
                    if side == "interviewer":
                        if tok not in truth.numbers(inv_txt):
                            warns.append(f"{p}: number '{truth.fmt(tok)}' about the interviewer: verify it on the cited URL")
                        continue
                    if tok in hard_n:
                        continue
                    if tok in cnums:
                        warns.append(f"{p}: number '{truth.fmt(tok)}' only in {', '.join(sorted(cnums[tok]))}: confirm it is current")
                        continue
                    if tok in company_n and not cand:
                        if not sr and tok not in truth.numbers(ctx.jd_text + inv_txt):
                            errs.append(f"{p}: company number '{truth.fmt(tok)}' needs a src id")
                        continue
                    if tok in company_n:
                        errs.append(f"{p}: number '{truth.fmt(tok)}' is a company/JD figure in a clause about the candidate: '{clause.strip()[:60]}'")
                    else:
                        errs.append(f"{p}: number '{truth.fmt(tok)}' not in cited bullets ({','.join(bl) or 'none'}), 03_cv.md, "
                                    f"cited CONF or the cited sources")
    # ---- company intel: every item needs a source
    for i, c in enumerate(pack["company_intel"]):
        if not c.get("src"):
            errs.append(f"company_intel[{i}]: no src (every company fact needs a 02_company.json source id or a URL)")
    if not ctx.cj:
        warns.append("no 02_company.json: company_intel cannot be verified — run /company-research")
    # ---- interviewer: public, professional, with URL; nothing when the name is unknown
    iv, ivi = pack["interviewer"], inv.get("interviewer") or {}
    if not ivi.get("name"):
        if iv.get("name"):
            errs.append(f"interviewer.name '{iv['name']}' is not in the invite (add it to invite.json first)")
        if iv["facts"]:
            errs.append("interviewer.facts must be empty when the invite names no interviewer (write role-based meaning instead)")
        if "未知" not in iv["note"] and "unknown" not in iv["note"].lower():
            errs.append("interviewer.note must say 面試官未知 when the invite names no interviewer")
    elif norm_ws(iv.get("name")) != norm_ws(ivi.get("name")):
        errs.append(f"interviewer.name '{iv.get('name')}' differs from the invite's '{ivi.get('name')}'")
    for i, f in enumerate(iv["facts"]):
        if not re.match(r"https?://", f.get("url") or ""):
            errs.append(f"interviewer.facts[{i}]: needs a public URL")
        if PRIVATE.search(f.get("text", "")) or re.search(r"\b(?:age|married|wife|husband|kids|children|religio|home address|phone)\b|年齡|婚|小孩|住址|電話|宗教", f.get("text", ""), re.I):
            errs.append(f"interviewer.facts[{i}]: private data (only public professional background)")
    # ---- motivation: the on-file answer, verbatim
    mo = pack["questions"]["motivation"]["original"]
    src = (mo.get("from") or "").strip()
    if not isinstance(mo.get("conflict"), bool):
        errs.append("questions.motivation.original.conflict must be true or false")
    if src == "none":
        if mo.get("text", "").strip():
            errs.append("questions.motivation.original: from=none but text is set")
        if mo.get("conflict"):
            errs.append("questions.motivation.original: conflict=true needs an on-file answer")
    else:
        m = re.fullmatch(r"10_interview#(\d+)", src)
        if m:
            n = int(m.group(1))
            if not 1 <= n <= len(ctx.qa):
                errs.append(f"questions.motivation.original.from {src}: no such item in 10_interview.json")
                base = ""
            else:
                base = ctx.qa[n - 1].get("answer", "")
                if ctx.qa[n - 1].get("kind") not in ("motivation", "intro"):
                    warns.append(f"questions.motivation.original.from {src} is a '{ctx.qa[n - 1].get('kind')}' item")
        elif src == "cover_letter":
            base = ctx.letter
            if not base:
                errs.append("questions.motivation.original.from=cover_letter but no letter.txt on file")
        else:
            errs.append(f"questions.motivation.original.from must be '10_interview#N', 'cover_letter' or 'none' (got '{src}')")
            base = ""
        if base:
            for piece in [x for x in re.split(r"…|\.\.\.", mo.get("text", "")) if x.strip()]:
                if norm_ws(piece).strip(" .,;") not in norm_ws(base):
                    errs.append(f"questions.motivation.original.text is not verbatim from {src}: '{piece.strip()[:50]}…'")
                    break
        t = mo.get("text", "")
        other = [c for c in CITIES if c.lower() in t.lower() and c.lower() not in (ctx.office + " " + ctx.jd_text).lower()]
        if other and not mo.get("conflict"):
            errs.append(f"questions.motivation.original names {other} (not this job's city): set conflict=true and say why")
        if mo.get("conflict") and not mo.get("why", "").strip():
            errs.append("questions.motivation.original.conflict=true needs `why`")
    # ---- round awareness
    for path, rx, msg, level in ROUND_RULES.get(rnd, []):
        node = pack
        for k in path.split("."):
            node = node.get(k) if isinstance(node, dict) else None
        texts = list(leaves(node)) if node is not None else []
        if level == "error2":
            hits = sum(1 for x in (node or []) if re.search(rx, " ".join(leaves(x)), re.I))
            if hits < 2:
                errs.append(f"round {rnd}: {msg} ({hits}/3 match)")
            continue
        if not any(re.search(rx, x, re.I) for x in texts):
            (errs if level == "error" else warns).append(f"round {rnd}: {path}: {msg or 'required'}")
    proc = " ".join(inv.get("process") or []) + " " + inv.get("expect", "")
    if rnd in ("technical", "system-design") and re.search(r"coding|hackerrank|leetcode|take-home|online test|live code", proc, re.I) \
            and not re.search(r"coding|hackerrank|leetcode|白板|手寫|take-home|live code", json.dumps(pack, ensure_ascii=False), re.I):
        warns.append(f"round {rnd}: the process mentions a coding test; the pack never prepares for it")
    # ---- reported questions for this stage
    used = {r for q in pack["questions"]["behavioural"] + pack["questions"]["situational"] for r in ip.csv(q.get("reported"))}
    ids = {r.get("id"): r for r in ctx.cj.get("interview_reports") or []}
    for r in used - set(ids):
        errs.append(f"questions: reported {r} is not an interview_reports id")
    stage_map = {"hr-screen": ("recruiter",), "hiring-manager": ("hiring-manager",), "technical": ("technical", "coding"),
                 "system-design": ("system-design",), "panel": ("onsite", "team"), "final": ("team", "onsite")}
    for rid, r in ids.items():
        if rid not in used and r.get("stage") in stage_map.get(rnd, ()) + ("unknown",):
            warns.append(f"reported {rid} ({r.get('stage')}) fits this round but no question practises it: {r.get('question', '')[:60]}")
    # ---- time sanity
    if tm["date"] < dt.date.today().isoformat():
        warns.append(f"the interview date {tm['date']} is in the past")
    return errs, warns


def resolve_json(a):
    if getattr(a, "json", None):
        return a.json
    return os.path.join(pack_dir(a.jd, a.round), "pack.json")


def cmd_check(a):
    p = resolve_json(a)
    try:
        pack = jload(p)
    except Exception as e:
        sys.exit(f"ERROR cannot read {p}: {e}")
    inv = jload(os.path.join(os.path.dirname(os.path.abspath(p)), "invite.json"))
    errs, warns = check_pack(pack, inv, Ctx(pack.get("jd") or a.jd))
    for w in warns:
        print("WARN ", w)
    for e in errs:
        print("ERROR", e)
    print("RESULT:", "FAIL" if errs else "OK", f"({len(errs)} errors, {len(warns)} warnings)")
    sys.exit(1 if errs else 0)


# ---------------------------------------------------------------- build
def safe(s):
    return re.sub(r"[^\w]+", "-", s or "", flags=re.A).strip("-")


def out_names(company, title):
    co = safe(company.split()[0]) if company else "Company"
    return f"面試預判包-{co}-{safe(title)}.pptx", f"面試預判包-{co}-OnePager-A4.pdf"


def render_model(pack, inv, ctx):
    """pack + computed fields -> what render_pack.py draws."""
    cj = ctx.cj
    srcmap = {s["id"]: s for s in cj.get("sources") or []}

    def src_label(ids):
        by = {}   # publisher -> ids, so "Inderes (S3, S2)" instead of the publisher twice
        for i in ids:
            s = srcmap.get(i)
            by.setdefault((s.get("publisher") or s.get("title", "")[:40]) if s else i, []).append(i)
        return "／".join(k if k in v else f"{k} ({', '.join(v)})" for k, v in by.items())
    pptx, pdf = out_names(ctx.company, ctx.title)
    return {"pack": pack, "company": ctx.company, "title": ctx.title, "round": inv["round"],
            "round_label": layout.ROUNDS[inv["round"]][0], "times": times(inv), "test": bool(inv.get("test")),
            "researched": cj.get("researched") or "未查", "interviewer_name": (inv.get("interviewer") or {}).get("name") or "",
            "src_labels": [src_label(c.get("src") or []) for c in pack["company_intel"]],
            "pptx": pptx, "pdf": pdf}


def md(model):
    p, t = model["pack"], model["times"]
    q, f = p["questions"], p["fears"]
    ev = lambda o: (" `" + " · ".join(x for x in [",".join(o.get("bullets") or []), ",".join(o.get("conf") or []),  # noqa: E731
                                              ",".join(o.get("src") or [])] if x) + "`") if any(o.get(k) for k in layout.EV_KEYS) else ""
    L = [f"# 面試預判包 · {model['company']} · {model['title']}" + ("（TEST INVITE）" if model["test"] else ""), "",
         f"- 面試時間：{t['line']}", f"- 這一關：{p['cover']['round_line']}", f"- 後續關卡：{p['cover']['process_line']}",
         f"- {p['cover']['team_city']}", f"- ✦ {p['cover']['quote']}", "", "## 戰略 · GAME PLAN", ""]
    for i, g in enumerate(p["game_plan"], 1):
        L.append(f"{i:02d}. **{g['head']}** — {g['why']}{ev(g)}")
    L += [f"\n✦ {p['game_plan_takeaway']}", "", "## 模組一 · METRICS 預測", ""]
    names = {"A": "Business Impact", "B": "Adoption & Usage", "C": "Quality & Reliability", "D": "Cost Efficiency", "E": "Enablement & Scale"}
    for k in "ABCDE":
        m = p["metrics"][k]
        L.append(f"- **{k} · {names[k]}**：{' · '.join(m['kpis'])} — {m['how']}{ev(m)}")
    L += [f"- 💡 {h['head']}：{h['text']}{ev(h)}" for h in p["metrics"]["hidden"]]
    L += [f"\n✦ {p['metrics']['takeaway']}", "", "## 模組二 · 交付物預測", ""]
    for k in ("30", "90", "180"):
        x = p["deliverables"][k]
        L.append(f"- **{k} 天**：{'；'.join(x['items'])}。掛鉤：{x['hook']}{ev(x)}")
    L += [f"\n✦ {p['deliverables']['takeaway']}", "", "## 模組三 · 猜題與追問樹", "", "### 行為題"]
    for b in q["behavioural"]:
        L += [f"- **{b['q']}**" + (f"（{b['tag']}）" if b.get("tag") else "") + ev(b), f"  - {b['flow']}",
              f"  - 關鍵詞：{' · '.join(b['keywords'])}"] + [f"  - 追問：{x['q']} → {x['a']}" for x in b["followups"]]
    L += [f"\n✦ {q['behavioural_takeaway']}", "", "### 情境題"]
    for s in q["situational"]:
        L += [f"- **{s['q']}**{ev(s)}", f"  - {s['framework']}", f"  - 關鍵詞：{' · '.join(s['keywords'])}",
              f"  - 追問：{s['followup']['q']} → {s['followup']['a']}"]
    mo = q["motivation"]
    o = mo["original"]
    L += [f"\n✦ {q['situational_takeaway']}", "", "### 動機題"]
    if o["from"] != "none":
        L.append(f"- {'✗' if o['conflict'] else '✓'} 檔案上的原版（{o['from']}）：{o['text']}" + (f" → {o['why']}" if o.get("why") else ""))
    L += [f"- ✓ 修正版：" + " ".join(f"{i}. {x}" for i, x in enumerate(mo["corrected"], 1)) + ev(mo), f"- {mo['logistics']}",
          f"- ✦ 反問三題：{' · '.join(q['asks'])}", "", "## 恐懼專區", ""]
    e = f["english"]
    L += [f"- **英文罩門**：{e['mindset']}", f"  - 60 秒自介：*{e['intro_60s']}*"]
    L += [f"  - {r['when']}：" + " ".join(f"*\"{x}\"*" for x in r["phrases"]) for r in e["rescue"]]
    c = f["conflict"]
    L += [f"- **衝突題**：{c['advice']}" + "".join(f"\n  - {x}" for x in c["candidates"]) + f"\n  - 骨架：{c['skeleton']}\n  - 收尾：{c['closer']}{ev(c)}"]
    ab = f["abroad"]
    L += [f"- **憑什麼去國外**：{ab['reframe']} *{ab['quote']}* {ab['visa']}{ev(ab)}"]
    s = f["senior"]
    L += [f"- **Senior 該有什麼能力**：*{s['answer']}*"] + [f"  - {x['name']}：{x['evidence']}{ev(x)}" for x in s["pillars"]]
    iv = p["interviewer"]
    L += ["", f"## 情報 · INTERVIEWER：{iv['name'] or '面試官未知'}" + (f"（{iv['title']}）" if iv.get("title") else ""), ""]
    L += [f"- {x['text']} ({x['url']})" for x in iv["facts"]] + [f"{i}. {x}" for i, x in enumerate(iv["meaning"], 1)] + [f"⚠ {iv['note']}"]
    L += ["", f"## 情報 · COMPANY（查核日 {model['researched']}）", ""]
    L += [f"- **{c['label']}**：{c['text']}（{lab}）" for c, lab in zip(p["company_intel"], model["src_labels"])]
    L += [f"\n✦ {p['company_takeaway']}", "", "## 模組四 · ONE-PAGER", ""]
    op = p["onepager"]
    L += [f"Positioning: *{op['positioning']}*", "", "- 3 個必提 Metrics：" + "；".join(op["metrics"]),
          "- 3 個故事掛鉤：" + "；".join(op["hooks"]), "- 5 個高頻關鍵詞：" + " · ".join(op["keywords"])]
    L += [f"- Q{i} {x['q']}：{x['a']}" for i, x in enumerate(op["quick_questions"], 1)]
    L += ["- 必背三句：" + " ｜ ".join(op["must_say"]), "- 行前檢查：" + "　".join(op["checklist"]), "",
          f"_本準備包的經歷素材均來自經歷庫（experience library）、已送出的履歷與確認紀錄，未虛構任何經歷。外部資訊均可查證，查核日 {model['researched']}。_"]
    return "\n".join(L) + "\n"


def run_render(model_path, outdir, extra=()):
    r = subprocess.run(["bash", BUILD_SH, "render", model_path, outdir, *extra], capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode:
        print(r.stderr.strip()[-3000:], file=sys.stderr)
    return r.returncode


def cmd_build(a):
    pdir = pack_dir(a.jd, a.round)
    pack = jload(os.path.join(pdir, "pack.json"))
    inv = jload(os.path.join(pdir, "invite.json"))
    ctx = Ctx(pack.get("jd") or a.jd)
    errs, warns = check_pack(pack, inv, ctx)
    print(f"check: {len(errs)} errors, {len(warns)} warnings")
    if errs and not a.force:
        for e in errs:
            print("ERROR", e)
        sys.exit("fix the errors (pack.py check) or pass --force")
    model = render_model(pack, inv, ctx)
    open(os.path.join(pdir, "pack.md"), "w", encoding="utf-8").write(md(model))
    mp = os.path.join(pdir, "render.json")
    json.dump(model, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    rc = run_render(mp, pdir)
    if rc:
        sys.exit(rc)
    print(f"wrote {os.path.join(pdir, 'pack.md')}")


def cmd_preview(a):
    pdir = pack_dir(a.jd, a.round)
    model = jload(os.path.join(pdir, "render.json"))
    r = subprocess.run(["bash", BUILD_SH, "preview", os.path.join(pdir, model["pptx"]), os.path.join(pdir, "preview")],
                       capture_output=True, text=True)
    print(r.stdout.strip(), r.stderr.strip()[-2000:])
    sys.exit(r.returncode)


# ---------------------------------------------------------------- selftest
def fixture(jd, company):
    """A minimal valid pack for the selftest: few numbers, all from VI1 (84–89%) and the profile."""
    fu = lambda: [{"q": "怎麼量的？", "a": "說明評估方式與資料切分"}, {"q": "哪部分是你做的？", "a": "誠實切分個人負責的部分"}]  # noqa: E731
    k = lambda: {"kpis": ["指標一", "指標二"], "how": "用既有證據說明", "bullets": ["VI1"]}  # noqa: E731
    d = lambda: {"items": ["觀察工作流", "第一個原型"], "hook": "掛鉤既有經驗", "bullets": ["VI1"]}  # noqa: E731
    return {
        "jd": jd, "round": "hiring-manager",
        "cover": {"team_city": "Team · City", "round_line": "第一關 · 用人主管 · 英文", "process_line": "後續關卡未知", "quote": "主管想聽 ownership"},
        "game_plan": [{"head": f"判斷{i}", "why": "公司需求對上你的故事", "bullets": ["VI1"]} for i in (1, 2, 3)],
        "game_plan_takeaway": "數字要能講出怎麼量",
        "metrics": {**{x: k() for x in "ABCDE"}, "hidden": [{"head": "Discovery", "text": "找對問題"}, {"head": "信任", "text": "回頭客"}],
                    "takeaway": "類別 → KPI → 效果"},
        "deliverables": {**{x: d() for x in ("30", "90", "180")}, "takeaway": "If I joined, in the first month I would probably…"},
        "questions": {
            "behavioural": [{"q": "Walk me through a project.", "tag": "開場", "flow": "問題 → 做法 → detectors reach 84–89% accuracy",
                             "keywords": ["MLflow", "YOLO", "evaluation"], "followups": fu(), "bullets": ["VI1"]},
                            {"q": "Tell me about data work.", "flow": "資料 → 標註 → 重訓", "keywords": ["labelling", "HITL", "data"],
                             "followups": fu(), "bullets": ["VI1"]}],
            "behavioural_takeaway": "追問指向數字、個人貢獻、失敗",
            "situational": [{"q": f"Situational {i}?", "framework": "先觀察再原型", "keywords": ["discovery", "baseline"],
                             "followup": {"q": "沒人用呢？", "a": "把它嵌進工作流"}} for i in (1, 2, 3)],
            "situational_takeaway": "題目 → 框架 → 追問",
            "motivation": {"original": {"from": "none", "text": "", "conflict": False, "why": ""},
                           "corrected": ["理由一", "理由二", "理由三"], "logistics": "2027-01-01 到德國，預告期一個月", "conf": ["CONF-ap1"]},
            "asks": ["What would a great first 90 days look like?", "How is success measured?", "團隊優先順序？"]},
        "fears": {"english": {"mindset": "聽的是清楚，不是文法", "intro_60s": "I'm an AI engineer.",
                              "rescue": [{"when": "聽不懂時", "phrases": ["Could you rephrase that?"]},
                                         {"when": "需要思考時", "phrases": ["Let me think for a second."]}]},
                  "conflict": {"advice": "不要答沒有", "candidates": ["技術路線分歧"], "skeleton": "情境 → 分歧 → 行動 → 結果", "closer": "Disagree on the whiteboard."},
                  "abroad": {"reframe": "工作早就跨國", "quote": "Users in Germany and Asia.", "visa": "No sponsorship needed for Germany."},
                  "senior": {"answer": "Own ambiguity, make trade-offs explicit, multiply others.",
                             "pillars": [{"name": n, "evidence": "證據", "bullets": ["VI1"]} for n in ("Own", "Trade-offs", "Multiply")],
                             "takeaway": "三個字訣"}},
        "interviewer": {"name": "", "title": "", "facts": [], "meaning": ["角色期待一", "角色期待二", "角色期待三"], "note": "面試官未知：邀請未提供姓名"},
        "company_intel": [{"label": "公司", "text": "公司概況", "src": ["S1"]}, {"label": "財務", "text": "營收概況", "src": ["S2"]},
                          {"label": "AI", "text": "AI 布局", "src": ["S4"]}],
        "company_takeaway": "面試引用一件就夠",
        "onepager": {"positioning": "I build production ML systems.", "metrics": ["84–89% accuracy", "指標二", "指標三"],
                     "hooks": ["故事一", "故事二", "故事三"], "keywords": ["MLOps", "MLflow", "Docker", "CI/CD", "YOLO"],
                     "quick_questions": [{"q": f"Q{i}", "a": "答題要點"} for i in range(1, 7)],
                     "must_say": ["Could you rephrase that?", "Own ambiguity.", "What would a great first 90 days look like?"],
                     "checklist": ["時間確認 ✓", "鏡頭收音 ✓"], "bullets": ["VI1"]},
    }


def cmd_selftest(a):
    jd = "TOMRA"
    ctx = Ctx(jd)
    inv = {"jd": jd, "round": "hiring-manager", "when": "2026-12-01 10:00", "tz": "Europe/Berlin", "candidate_tz": "Asia/Taipei",
           "interviewer": {"name": "", "title": ""}, "process": [], "expect": "", "quote": "", "test": True}
    base = fixture(jd, ctx.company)
    ok = True

    def case(name, mutate, want_err, inv_over=None):
        nonlocal ok
        import copy
        p = copy.deepcopy(base)
        mutate(p)
        iv = dict(inv, **(inv_over or {}))
        errs, _ = check_pack(p, iv, ctx)
        hit = [e for e in errs if re.search(want_err, e)] if want_err else errs
        good = bool(hit) if want_err else not errs
        print(("PASS " if good else "FAIL ") + name + (f": {hit[0][:110]}" if hit else (f": {errs[0][:110]}" if errs and not want_err else "")))
        ok &= good

    def setp(path, val):
        def f(p):
            node = p
            keys = re.findall(r"[^.\[\]]+", path)
            for k in keys[:-1]:
                node = node[int(k)] if k.isdigit() else node[k]
            last = keys[-1]
            if last.isdigit():
                node[int(last)] = val
            else:
                node[last] = val
        return f
    case("valid fixture passes", lambda p: None, None)
    case("invented candidate number", setp("game_plan.0.why", "你把準確率提升 37%"), r"'37%' not in cited")
    case("library number passes with its bullet", setp("game_plan.0.why", "你的 detectors reach 84–89% accuracy"), None)
    case("unit differs (84–89 bare)", setp("game_plan.0.why", "你做到 84 到 89 分"), r"'84' not in cited")
    case("company figure laundered onto the candidate", lambda p: (setp("game_plan.1.why", "你的模型吞吐提升 33×")(p),
                                                                   p["game_plan"][1].__setitem__("src", ["S5"])), r"company/JD figure in a clause about the candidate")
    case("company figure in a company clause with src passes", lambda p: (setp("game_plan.1.why", "TOMRA 的 UBC 應用達人工 33× 產能。對上你的 pipeline")(p),
                                                                          p["game_plan"][1].__setitem__("src", ["S5"])), None)
    case("company_intel number not in cited source", setp("company_intel.1.text", "營收成長 77%"), r"not in the cited sources")
    case("company_intel number in cited source passes", setp("company_intel.1.text", "2Q26 Recycling 營收年減 11%，訂單 +40%"), None)
    case("unknown src id", setp("company_intel.0.src", ["S99"]), r"S99 is not a source id")
    case("company_intel without src", setp("company_intel.0.src", []), r"no src")
    case("unknown bullet code", setp("game_plan.0.bullets", ["ZZ9"]), r"unknown bullet")
    case("motivation original not verbatim", setp("questions.motivation.original",
                                                  {"from": "10_interview#3", "text": "I always wanted to live in Amsterdam.", "conflict": True, "why": "城市不對"}), r"not verbatim")
    mot = next((i for i, q in enumerate(ctx.qa, 1) if q.get("kind") == "motivation"), 0)
    if mot:
        piece = " ".join(ctx.qa[mot - 1]["answer"].split()[:12])
        case("motivation original verbatim from 10_interview passes", setp("questions.motivation.original",
                                                                           {"from": f"10_interview#{mot}", "text": piece + "…", "conflict": False, "why": ""}), None)
    saved = ctx.qa
    ctx.qa = [{"kind": "motivation", "answer": "I want to move to Amsterdam because the Netherlands is very international."}]
    case("on-file answer naming another city needs conflict=true", setp("questions.motivation.original",
         {"from": "10_interview#1", "text": "I want to move to Amsterdam", "conflict": False, "why": ""}), r"set conflict=true")
    case("conflict=true with why passes", setp("questions.motivation.original",
         {"from": "10_interview#1", "text": "I want to move to Amsterdam", "conflict": True, "why": "職缺在德國，不是荷蘭"}), None)
    ctx.qa = saved
    case("interviewer facts without a name in the invite", setp("interviewer.facts", [{"text": "LinkedIn headline", "url": "https://example.com"}]), r"must be empty")
    case("interviewer fact without URL", setp("interviewer.facts", [{"text": "LinkedIn headline", "url": "linkedin"}]), r"public URL",
         {"interviewer": {"name": "Jane Doe", "title": "EM"}})
    case("round mismatch", setp("round", "technical"), r"round: pack says")
    case("hr-screen without salary", lambda p: (setp("round", "hr-screen")(p), setp("cover.round_line", "第一關 · HR 初篩")(p)),
         r"salary", {"round": "hr-screen"})
    case("technical round without technical situational questions", lambda p: (setp("round", "technical")(p), setp("cover.round_line", "技術面")(p)),
         r"situational questions must be technical", {"round": "technical"})
    case("text over budget", setp("game_plan.0.head", "很" * 40), r"too long")
    case("missing section", lambda p: p.pop("fears"), r"fears: missing")
    # tiny build into a temp dir
    tdir = os.path.join(ROOT, "cv", "tmp")   # under cv/ (gitignored) so the Windows renderer can write there
    os.makedirs(tdir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="pack_selftest_", dir=tdir)
    try:
        model = render_model(base, inv, ctx)
        model["pptx"], model["pdf"] = "selftest.pptx", "selftest.pdf"
        open(os.path.join(tmp, "pack.md"), "w", encoding="utf-8").write(md(model))
        mp = os.path.join(tmp, "render.json")
        json.dump(model, open(mp, "w", encoding="utf-8"), ensure_ascii=False)
        rc = run_render(mp, tmp)
        good = rc == 0 and all(os.path.getsize(os.path.join(tmp, f)) > 1000 for f in ("selftest.pptx", "selftest.pdf"))
        print(("PASS " if good else "FAIL ") + f"tiny build -> selftest.pptx + selftest.pdf (1 page) in {tmp}")
        ok &= good
    finally:
        if ok and not a.keep:
            shutil.rmtree(tmp, ignore_errors=True)
    print("SELFTEST", "OK" if ok else "FAIL")
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("init")
    p.add_argument("--jd", required=True); p.add_argument("--round", required=True); p.add_argument("--round-no", type=int)
    p.add_argument("--when", required=True); p.add_argument("--tz", default="Europe/Berlin"); p.add_argument("--candidate-tz", default="Asia/Taipei")
    p.add_argument("--duration", type=int); p.add_argument("--format"); p.add_argument("--language")
    p.add_argument("--interviewer-name"); p.add_argument("--interviewer-title"); p.add_argument("--interviewer-url")
    p.add_argument("--expect"); p.add_argument("--quote"); p.add_argument("--process", action="append")
    p.add_argument("--raw-file"); p.add_argument("--test", action="store_true"); p.add_argument("--force", action="store_true")
    p.set_defaults(f=cmd_init)
    for name, f in (("context", cmd_context), ("check", cmd_check), ("build", cmd_build), ("preview", cmd_preview)):
        p = sp.add_parser(name); p.add_argument("--jd", required=True); p.add_argument("--round")
        if name == "check":
            p.add_argument("--json")
        if name == "build":
            p.add_argument("--force", action="store_true")
        p.set_defaults(f=f)
    p = sp.add_parser("selftest"); p.add_argument("--keep", action="store_true"); p.set_defaults(f=cmd_selftest)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
