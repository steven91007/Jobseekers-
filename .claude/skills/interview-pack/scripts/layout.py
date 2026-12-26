"""layout.py - the pack.json schema, per-field text budgets and the text-width measure (stdlib).

Shared by pack.py (WSL python3: `check` enforces the budgets) and render_pack.py (Windows venv: the PPTX/PDF
renderer shrinks a box's font when the estimate says it would overflow). One width unit = one CJK character;
ASCII counts 0.55 (Calibri averages ~0.5 em, rounded up so the estimate errs on the safe side).

Spec leaves:  S(budget)            a non-empty string, at most `budget` width units
              S(budget, opt=True)  may be empty
              L(lo, hi, item)      a list of lo..hi items
              D({...}, ev=True)    an object; ev=True allows evidence keys bullets/conf/src (lists of codes)
"""
import unicodedata


def char_w(c):
    if c in "\n\r":
        return 0
    if unicodedata.east_asian_width(c) in ("W", "F"):
        return 1.0
    return 0.55


def width(text):
    return sum(char_w(c) for c in str(text or ""))


class S:
    def __init__(self, budget, opt=False):
        self.budget, self.opt = budget, opt


class L:
    def __init__(self, lo, hi, item):
        self.lo, self.hi, self.item = lo, hi, item


class D:
    def __init__(self, fields, ev=False, opt=False):
        self.fields, self.ev, self.opt = fields, ev, opt


EV_KEYS = ("bullets", "conf", "src")
ROUNDS = {  # key -> (中文 label, what the round weights; shown in the context and checked in `check`)
    "hr-screen": ("HR 初篩", "motivation, logistics (start date, notice, salary, visa, location), communication, English"),
    "hiring-manager": ("用人主管", "impact and ownership, how you would run the first 30/90/180 days, judgment, team fit"),
    "technical": ("技術面", "depth on the JD's core concepts, trade-offs, debugging, possibly live coding"),
    "system-design": ("系統設計", "requirements, architecture, scaling, failure modes, trade-offs on a product-shaped problem"),
    "panel": ("Panel 面試", "several interviewers at once: one story per audience, crisp hand-offs, consistency"),
    "final": ("終面／文化", "values, conflict, seniority, motivation for this company and city, mutual fit"),
}
ROUND_ALIASES = {"hr": "hr-screen", "recruiter": "hr-screen", "hm": "hiring-manager", "tech": "technical",
                 "coding": "technical", "design": "system-design", "culture": "final", "final/culture": "final",
                 "onsite": "panel"}

FOLLOWUP = D({"q": S(34), "a": S(80)})
SPEC = D({
    "jd": S(40), "round": S(20),
    "cover": D({"team_city": S(46), "round_line": S(66), "process_line": S(76), "quote": S(84)}, ev=True),
    "game_plan": L(3, 3, D({"head": S(24), "why": S(120)}, ev=True)),
    "game_plan_takeaway": S(46),
    "metrics": D({
        **{k: D({"kpis": L(2, 3, S(36)), "how": S(92)}, ev=True) for k in "ABCDE"},
        "hidden": L(2, 2, D({"head": S(16), "text": S(120)}, ev=True)),
        "takeaway": S(46),
    }),
    "deliverables": D({
        **{k: D({"items": L(2, 3, S(56)), "hook": S(72)}, ev=True) for k in ("30", "90", "180")},
        "takeaway": S(56),
    }),
    "questions": D({
        "behavioural": L(2, 2, D({"q": S(56), "tag": S(16, opt=True), "flow": S(130), "keywords": L(3, 5, S(30)),
                                  "followups": L(2, 2, FOLLOWUP), "reported": S(12, opt=True)}, ev=True)),
        "behavioural_takeaway": S(56),
        "situational": L(3, 3, D({"q": S(50), "framework": S(92), "keywords": L(2, 4, S(30)), "followup": FOLLOWUP,
                                  "reported": S(12, opt=True)}, ev=True)),
        "situational_takeaway": S(56),
        "motivation": D({
            "original": D({"from": S(30), "text": S(160, opt=True), "conflict": None, "why": S(90, opt=True)}),
            "corrected": L(3, 3, S(72)), "logistics": S(80),
        }, ev=True),
        "asks": L(3, 3, S(46)),
    }),
    "fears": D({
        "english": D({"mindset": S(140), "intro_60s": S(270),
                      "rescue": L(2, 3, D({"when": S(18), "phrases": L(1, 2, S(70))}))}, ev=True),
        "conflict": D({"advice": S(46), "candidates": L(1, 2, S(66)), "skeleton": S(66), "closer": S(60)}, ev=True),
        "abroad": D({"reframe": S(46), "quote": S(170), "visa": S(110)}, ev=True),
        "senior": D({"answer": S(230), "pillars": L(3, 3, D({"name": S(22), "evidence": S(72)}, ev=True)),
                     "takeaway": S(56)}, ev=True),
    }),
    "interviewer": D({"name": S(40, opt=True), "title": S(60, opt=True),
                      "facts": L(0, 4, D({"text": S(84), "url": S(300)})),
                      "meaning": L(3, 3, S(84)), "note": S(70)}),
    "company_intel": L(3, 3, D({"label": S(10), "text": S(96)}, ev=True)),
    "company_takeaway": S(64),
    "onepager": D({
        "positioning": S(150),
        "metrics": L(3, 3, S(44)), "hooks": L(3, 3, S(44)), "keywords": L(5, 5, S(30)),
        "quick_questions": L(6, 6, D({"q": S(26), "a": S(96)}, ev=True)),
        "must_say": L(3, 3, S(64)), "checklist": L(2, 4, S(40)),
    }, ev=True),
}, ev=True)


def walk(spec, val, path, errs, budgets_only=False):
    """Schema + budget validation. -> None (appends to errs)."""
    if spec is None:
        return
    if isinstance(spec, S):
        if not isinstance(val, str):
            errs.append(f"{path}: expected a string")
            return
        if not val.strip() and not spec.opt:
            errs.append(f"{path}: empty")
        w = width(val)
        if w > spec.budget:
            errs.append(f"{path}: too long for its box ({w:.0f} > {spec.budget} width units; CJK=1, ASCII=0.55)")
        return
    if isinstance(spec, L):
        if not isinstance(val, list):
            errs.append(f"{path}: expected a list")
            return
        if not spec.lo <= len(val) <= spec.hi:
            errs.append(f"{path}: {len(val)} items (need {spec.lo}-{spec.hi})")
        for i, v in enumerate(val):
            walk(spec.item, v, f"{path}[{i}]", errs)
        return
    if isinstance(spec, D):
        if not isinstance(val, dict):
            errs.append(f"{path}: expected an object")
            return
        for k, sub in spec.fields.items():
            if k not in val:
                if not (isinstance(sub, S) and sub.opt) and sub is not None:
                    errs.append(f"{path}.{k}: missing" if path else f"{k}: missing")
                continue
            walk(sub, val[k], f"{path}.{k}" if path else k, errs)
        extra = set(val) - set(spec.fields) - (set(EV_KEYS) if spec.ev else set())
        if extra:
            errs.append(f"{path or 'top'}: unknown keys {sorted(extra)}")
        if spec.ev:
            for k in EV_KEYS:
                if k in val and not (isinstance(val[k], list) and all(isinstance(x, str) for x in val[k])):
                    errs.append(f"{path}.{k}: must be a list of strings")
