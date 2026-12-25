"""German-language gate: does this job need German? Decided from the ORIGINAL JD, before any fit scoring.

The candidate's German is not confirmed, so a posting that requires it must never reach 每日職缺. A model reads the
JD and has to quote the line it relied on verbatim; the code then checks that decision:

- a "required" quote must exist in the JD text;
- a German-language posting that does not say English is enough counts as required (the working language is German);
- a sentence that plainly demands German (hard_lines) and that the model did not explain away becomes "unclear". It
  counts as "preferred" only under a real nice-to-have heading. "Fluent in German and English" after a bullet ending
  in "is a plus" stays a requirement: that exact misreading let BeNeering through on 2026-11-05.

Verdicts: required (excluded) · preferred · none · unclear (kept, score ≤ 4, flagged for the candidate).
A verdict read from a search summary instead of the original carries source="summary" and is flagged too.
Cached by URL key + text hash in data/pipeline/german.json.
"""
import hashlib
import json
import os
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
RULES_VERSION = 1
VERDICTS = ["required", "preferred", "none"]
TEXT_LIMIT = 20000
IMPLIED_QUOTE = "(整份 JD 以德文撰寫,未說明英文即可)"

PROMPT = """\
You check ONE thing about job postings: must the hire know German? Read the whole posting, including its structure
(which heading each line sits under). Ignore everything else about the job.

verdict:
- "required": the job needs German at any level, stated or clearly implied. Examples: "Fluent in German and English",
  "Fluent German", "business-level German", "Verhandlungssicheres Deutsch", "sehr gute Deutschkenntnisse",
  "Deutsch in Wort und Schrift", "German C1/B2", "Native-level German", "you run workshops in German",
  "you will talk to our German customers in their language". A line listed among the requirements is a requirement
  even when the line before it ends in "is a plus": "a plus" only counts for the sentence it belongs to.
  A posting written entirely in German that never says English is enough is also required (quote "" in that case).
- "preferred": the JD itself says German is optional: "German is a plus", "nice to have", "von Vorteil", "wünschenswert",
  "not required", or the line sits under a heading such as "Nice to have" / "Bonus".
- "none": German language skills are not mentioned as a skill at all, or the JD says English is enough.

These are NOT language requirements: "based in Germany", "German company", "German customers/market/sites" (with no
language demand), "Deutschlandticket", "German language learning budget" or free language courses, and anything from
another job on the page (similar-jobs lists, sidebars, footers, site navigation such as "Learning German (B1 exam)").

quote: copy the single sentence you relied on, character for character, from the JD. Use "" when verdict is "none" and
no sentence says English is enough. Never paraphrase and never translate.
why: one short phrase in Traditional Chinese (繁體中文).

Each job lists the sentences that mention German, as a checklist: look at every one before you answer.
Return JSON matching the schema: {"jobs": [one object per job, same order, echo the job's id]}.
"""

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["jobs"],
    "properties": {"jobs": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "verdict", "quote", "why"],
        "properties": {"id": {"type": "string"}, "verdict": {"type": "string", "enum": VERDICTS},
                       "quote": {"type": "string"}, "why": {"type": "string"}}}}},
}

GERMAN = re.compile(r"\bgerman\b|\bdeutsch\b|deutschkenntnisse|deutschsprachig|\bgerman-speaking\b", re.I)
DEMAND = (r"fluen\w*|native|mother tongue|business[- ]level|proficien\w*|required|requirement|must|essential|mandatory|"
          r"excellent|very good|good|strong|solid|\b[ABC][12]\b|speak\w*|written|spoken|"
          r"sehr gut\w*|gut\w*|flie(?:ß|ss)end\w*|verhandlungssicher\w*|mutterspra\w*|wort und schrift|erforderlich|"
          r"voraussetzung|zwingend|kenntnisse|sicher\w*")
DEMAND_RE = re.compile(rf"\b(?:{DEMAND})", re.I)
# The sentence itself says German is optional, or it is not about the hire's skill at all.
OPTIONAL = re.compile(
    r"\bplus\b|nice[- ]to[- ]have|\bbonus\b|advantage|not (?:a )?(?:required|requirement|mandatory|necessary|needed)|"
    r"\boptional\b|\bpreferred\b|desirable|beneficial|helpful|von vorteil|wünschenswert|idealerweise|\bideally\b|\bgerne\b|"
    r"kein muss|nicht erforderlich|nicht zwingend|\bno german\b|without german|ohne deutsch|\bwelcome\b|"
    r"(?:learning|language) (?:budget|course|class|lesson)|sprachkurs|deutschkurs|learn(?:ing)? german|german (?:lessons|classes|courses?)",
    re.I)
NOT_LANGUAGE = re.compile(
    r"german (?:\w+ )?(?:compan\w+|market\w*|sites?|law|tax|citizen\w*|customers?|clients?|office\w*|engineering|startup\w*|"
    r"manufactur\w*|seed|mittelstand|healthtech)|deutsche[rsnm]?\b|learning german \(", re.I)
NICE_HEADING = re.compile(
    r"^\W*(?:(?:what'?s\s+)?nice[- ]to[- ]have\w*|bonus(?: points?)?|(?:it'?s\s+)?(?:a\s+)?plus(?: points?)?|preferred(?: qualifications?)?|"
    r"optional|von vorteil|wünschenswert|das wäre (?:schön|toll)|kein muss)\W*$", re.I)
REQUIRED_HEADING = re.compile(
    r"^\W*(?:who you are|what you(?:'ll)? bring|what we(?:'re| are) looking for|your profile|requirements?|qualifications?|"
    r"must[- ]haves?|muss|you have|about you|dein profil|ihr profil|anforderungen|das bringst du mit|das bringen sie mit)\W*$", re.I)
GERMAN_WORDS = re.compile(r"\b(?:und|der|die|das|mit|für|wir|du|sie|von|auf|ist|bei|oder|eine|ein|zu|im|den)\b", re.I)
ENGLISH_WORDS = re.compile(r"\b(?:and|the|with|for|we|you|of|to|in|our|your|is|or)\b", re.I)


def sha(text):
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:16]


def sentences(text):
    out = []
    for line in (text or "").splitlines():
        out += [s.strip() for s in re.split(r"(?<=[.;!?])\s+", line) if s.strip()]
    return out


def mentions(text):
    """Every sentence that names the German language (verbatim, in order, no duplicates)."""
    return list(dict.fromkeys(s for s in sentences(text) if GERMAN.search(s)))


def hard_lines(text):
    """Sentences that plainly demand German: a demand word next to the language name and nothing making it optional."""
    out = []
    for s in mentions(text):
        if OPTIONAL.search(s) or NOT_LANGUAGE.search(s):
            continue
        near = any(DEMAND_RE.search(s[max(0, m.start() - 45):m.end() + 45]) for m in GERMAN.finditer(s))
        if near and s not in out:
            out.append(s)
    return out


def is_german_posting(text):
    """Most of the posting's running text is German. Site chrome is English, hence the low ratio."""
    de, en = len(GERMAN_WORDS.findall(text or "")), len(ENGLISH_WORDS.findall(text or ""))
    return de >= 30 and de > en * 0.5


def _norm(s):
    return re.sub(r"[\W_]+", " ", s or "", flags=re.UNICODE).strip().lower()


def in_text(quote, text):
    q = _norm(quote)
    return bool(q) and q in _norm(text)


def _same(quote, sentence):
    q, s = _norm(quote), _norm(sentence)
    return bool(q) and (q in s or s in q)


def under_nice_heading(text, sentence):
    """Walk up from the sentence to the nearest heading; only a nice-to-have heading makes it optional."""
    lines = (text or "").splitlines()
    at = next((i for i, ln in enumerate(lines) if _same(sentence, ln)), None)
    if at is None:
        return False
    for ln in reversed(lines[max(0, at - 30):at]):
        if NICE_HEADING.match(ln.strip()):
            return True
        if REQUIRED_HEADING.match(ln.strip()):
            return False
    return False


def judge(text, res, source):
    """Check the model's answer against the JD text; res=None means no model answer (dry run or a failed call)."""
    res = res or {}
    verdict, quote, why = res.get("verdict"), str(res.get("quote") or "").strip(), str(res.get("why") or "").strip()
    hard, posting_de = hard_lines(text), is_german_posting(text)

    def out(v, q=quote, w=why):
        return {"verdict": v, "quote": q, "why": w, "source": source, "rules": RULES_VERSION}

    quoted = in_text(quote, text)
    if verdict == "required":
        if quoted:
            return out("required")
        if posting_de:
            return out("required", IMPLIED_QUOTE, why or "全文德文")
        if hard:
            return out("required", hard[0], why or "JD 明確要求德語")
        return out("unclear", quote, "模型判定需要德語,但引文不在 JD 內")
    if posting_de and not quoted:
        return out("required", IMPLIED_QUOTE, "全文德文,未說明英文即可")
    suspect = [h for h in hard if not (verdict == "preferred" and _same(quote, h) and under_nice_heading(text, h))]
    if suspect:
        if not res:  # no model to weigh it: a plain demand counts
            return out("required", suspect[0], "JD 明確要求德語(語言審核未取得模型回覆,依規則判定)")
        return out("unclear", suspect[0], "JD 有德語要求字句,與模型判定不一致")
    if not res:
        return out("unclear", "", "語言審核未取得模型回覆")
    if verdict == "preferred" and not quoted:
        return out("none", "", why)
    return out(verdict if verdict in VERDICTS else "unclear")


def prompt_for(batch):
    parts = []
    for item in batch:
        found = mentions(item["text"])
        lines = "\n".join("- " + s[:300] for s in found[:30]) or "(none)"
        parts.append(f"### Job id={item['_id']}\nCompany: {item.get('company', '')}\nTitle: {item.get('title', '')}\n"
                     f"Sentences that mention German:\n{lines}\nJD text:\n{item['text'][:TEXT_LIMIT]}")
    return f"{PROMPT}\n# Jobs ({len(batch)})\n" + "\n\n".join(parts) + "\n"


def cache_file():
    return Path(os.environ.get("PIPELINE_DATA") or REPO / "data" / "pipeline") / "german.json"


def load_cache(path=None):
    try:
        return json.loads(Path(path or cache_file()).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def excluded_keys(path=None):
    """URL keys already judged as requiring German, so the daily search does not open them again."""
    return {k for k, v in load_cache(path).items() if v.get("verdict") == "required"}


def check(items, runner=None, dry_run=False, cache_path=None, batch_size=5, log=print):
    """items: [{key, text, source, company?, title?}] → {key: gate}. A failed batch falls back to the rules alone."""
    path = Path(cache_path or cache_file())
    cache = load_cache(path)
    gates, todo = {}, []
    for item in items:
        hit = cache.get(item["key"])
        if not dry_run and hit and hit.get("text_sha") == sha(item["text"]) and hit.get("rules") == RULES_VERSION:
            gates[item["key"]] = hit
        else:
            todo.append(item)
    for b in range(0, len(todo), batch_size):
        chunk = [{**it, "_id": str(i)} for i, it in enumerate(todo[b:b + batch_size])]
        answers = {}
        if not dry_run and runner is not None:
            try:
                got = runner(prompt_for(chunk), schema=SCHEMA)
                answers = {str(x.get("id")): x for x in got.get("jobs", [])}
            except Exception as e:  # never stops the run; judge() answers from the rules
                log(f"german gate batch failed: {e}")
        for it in chunk:
            res = answers.get(it["_id"])
            if dry_run and not hard_lines(it["text"]):  # a dry run has no model, so only the rules can exclude
                res = {"verdict": "none", "quote": "", "why": "(dry-run)"}
            gate = judge(it["text"], res, it.get("source") or "summary")
            gates[it["key"]] = gate
            if res and not dry_run:  # only a real model answer is worth keeping
                cache[it["key"]] = {**gate, "text_sha": sha(it["text"]), "url": it.get("url", ""),
                                    "company": it.get("company", ""), "title": it.get("title", "")}
        if answers and not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(path)
    return gates
