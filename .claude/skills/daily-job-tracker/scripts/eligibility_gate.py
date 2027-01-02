"""Eligibility gate: may the candidate hold this job at all? Decided by rules from the JD text, quote attached.

Separate from fit and from German (german_gate.py). Facts (cv/profile/candidate_confirmations.md, CONF-i3): no
sponsorship is needed for Germany, the Netherlands, Ireland or Taiwan; the United Kingdom and Australia
(2026-12-25) need sponsorship. In the Emirates (Abu Dhabi and Dubai, 2027-01-01) the employer normally arranges the visa; the candidate holds none. The candidate is not an EU/UK/US citizen and holds no security clearance. Taken from ai-job-search's Eligibility Gate
(04-job-evaluation.md), with two of its rules:

- the United Kingdom and Australia (candidate's rule, 2027-01-02): only a posting that says outright that it gives no sponsorship
  fails; one that says nothing changes nothing ("none"); one that offers it is a "pass" and earns a point (score_jobs.BONUS);
- one that only asks for an existing right to work says nothing about sponsorship: "unverified", with the quote, no points lost;
- an Emirates posting: "UAE nationals only" and a required Arabic fail; one that wants people already in the country or on
  their own visa is "unverified", with the quote;
- a sentence counts only when it demands something (must / required / eligible to obtain …) and is not optional
  ("a plus", under a nice-to-have heading) or negated ("no clearance required", "we sponsor visas").

Verdicts: fail (score ≤ 3, ⛔ reason with the quote) · unverified (⚠ reason) · pass (sponsorship
offered there) · none (nothing found). The quote is always a sentence of the JD, so it cannot be invented.
"""
import re

import german_gate

DEMAND = re.compile(
    r"\b(?:must|required|require[sd]?|requirement|need(?:s|ed)? to|mandatory|essential|necessary|prerequisite|"
    r"eligib\w*|able to (?:obtain|get|hold|pass)|willing(?:ness)? to undergo|subject to|only (?:open|available)|exclusively|"
    r"(?:be|are)\s+(?:an?\s+)?(?:eu|eea|uk|british|us|u\.s\.|german|dutch|irish|swiss|australian)\s+(?:citizen|national))\b|"
    r"erforderlich|voraussetzung|zwingend|notwendig", re.I)
HOLDS = re.compile(r"\b(?:hold|holds|holding|have|has|possess\w*|active|current|valid)\b", re.I)  # "Hold active SC clearance"
CLEARANCE = re.compile(
    r"\b(?:security|sc|dv|nato|top[- ]secret|secret|government|federal|national security|eu secret)\s+(?:level\s+)?clearance\b|"
    r"\bclearance\s+(?:level|required|is required|eligib\w*)\b|\bsecurity[- ]cleared\b|\bNV[12]\b|\bAGSVA\b|\bbaseline\s+clearance\b|\bts/sci\b|"
    r"sicherheitsüberprüfung|sicherheitsueberpruefung|\bÜ\s?[123]\b|\bVS-NfD\b|geheimschutz", re.I)
CITIZEN = re.compile(
    r"\b(?:eu|eea|uk|british|us|u\.s\.|american|german|dutch|irish|swiss|european|australian)\s+(?:citizen(?:ship)?s?|nationals?|nationality|passport(?: holder)?s?)\b|"
    r"\bcitizenship\b|\bpermanent resid\w+\b|\b(?:green card|settled status|indefinite leave to remain)\b|staatsangehörigkeit|staatsbürgerschaft", re.I)
NO_SPONSOR = re.compile(
    r"\b(?:unable|not able|cannot|can't|can not|do not|don't|does not|doesn't|will not|won't|are not able|is not able)\s+(?:to\s+)?"
    r"(?:offer|provide|support|sponsor|consider)\w*\s+(?:any\s+)?(?:visa|work permit|work visa|sponsorship|immigration|applicants who require)|"
    r"\bno\s+(?:visa\s+)?sponsorship\b(?! (?:sentence|mention|info\w*|statement))|\bsponsorship\s+(?:is\s+)?(?:not|un)\s*(?:available|offered|provided|possible)\b|"
    r"\bwithout\s+(?:the\s+need\s+for\s+|requiring\s+|needing\s+)?(?:\w+\s+)?(?:visa\s+)?sponsorship\b|"
    r"\b(?:unable|not able|cannot|can not|can['’]t|(?:do|does|will|is|are)\s+not|(?:do|does|wo|is|are)n['’]t)\b(?![^.;\n]{0,45}\b(?:guarantee|hesitate|only)\b)[^.;\n]{0,45}\bsponsor\w*|"
    r"\bnot being able to (?:offer|provide|support)\b[^.;\n]{0,25}\bsponsor\w*|\bmust not (?:require|need)\b[^.;\n]{0,25}\bsponsor\w*", re.I)
# asks for the right to work, and does not say whether the company would sponsor it
WORK_RIGHTS = re.compile(
    r"\b(?:must|need to|required to)\s+(?:already\s+)?(?:have|hold|possess)\s+(?:the\s+|a\s+|an\s+)?(?:(?:existing|current|valid|full|unrestricted|ongoing),?\s+(?:and\s+)?)*"
    r"(?:right to work|work(?:ing)? rights|work permit|work authori[sz]ation)\b|"
    r"\bright to work in the uk\b[^.]{0,40}\b(?:required|essential|must)\b", re.I)
SPONSOR_OK = re.compile(
    r"\b(?:we|will|can|happy to|able to|do)\s+(?:offer|provide|support|sponsor)\w*\s+(?:visa|work permit|sponsorship|skilled worker)|"
    r"\b(?:visa\s+)?sponsorship\s+(?:is\s+)?(?:available|offered|provided|possible)\b|\bskilled worker (?:visa )?sponsor\b|"
    r"\bvisa support\b|\bconsider\s+(?:visa\s+)?sponsorship\b|\bvisa sponsorship (?:where|if) (?:applicable|required|needed|eligible)\b|\bsponsor(?:s|ing)? (?:your |a |the |work )?visas?\b", re.I)
NEGATED = re.compile(
    r"\bno\s+(?:security\s+)?clearance\s+(?:is\s+)?(?:required|needed|necessary)\b|\bclearance\s+(?:is\s+)?not\s+(?:required|needed)\b|"
    r"\bcitizenship\s+(?:is\s+)?not\s+(?:required|needed|a requirement)\b|\bregardless of (?:citizenship|nationality)\b|"
    r"\b(?:all|any) nationalit\w+\b|\bequal opportunit\w*\b|\bwithout regard to\b|\bdiscriminat\w*\b|"
    r"\bprotected (?:veteran|characteristic|status)\b|\bE-?Verify\b", re.I)
EXPORT = re.compile(r"\bsponsorship for an export licen[cs]e\b", re.I)
UK_NAMES = {"英國", "united kingdom", "uk", "england", "scotland", "wales", "northern ireland", "great britain", "gb", "britain"}
AU_NAMES = {"澳洲", "澳大利亞", "australia", "au"}
AE_NAMES = {"阿聯酋", "阿拉伯聯合大公國", "united arab emirates", "the united arab emirates", "uae", "ae"}
EMIRATI = re.compile(r"\b(?:uae|emirati)\s+(?:nationals?|citizens?|nationality)\b|\bemiratis?\s+only\b", re.I)
RESERVED = re.compile(r"\b(?:only|exclusively|reserved|restricted|limited to|must|required|open to|dedicated to)\b", re.I)
EVERYONE = re.compile(r"\b(?:expat\w*|residents?|non-?nationals?|prefer\w*|priority|encourage\w*)\b", re.I)
ARABIC_WORK = r"[ -]+(?:\w+[ -]+)?(?:models?|llms?|nlp|data\w*|text|content|speech|ocr|corp\w+|products?|users?)\b"  # the work, not the worker
ARABIC = re.compile(
    r"\b(?:fluen\w+|proficien\w+|native|bilingual|excellent|strong|required|must|mandatory|essential|speak\w*)\b[^.;\n]{0,60}\barabic\b(?!{W})|"
    r"\barabic\b(?!{W})[^.;\n]{0,40}\b(?:required|mandatory|essential|must|fluen\w+|proficien\w+|speak\w*|native)\b".replace("{W}", ARABIC_WORK), re.I)
ARABIC_OPTIONAL = re.compile(r"\b(?:english|one|either)\b[^.;\n]{0,20}\bor\b[^.;\n]{0,20}\barabic\b|\barabic\s+or\s+english\b|\bprefer\w*\b|\basset\b", re.I)
IN_COUNTRY = re.compile(
    r"\b(?:must|only|required|need to|should)\b[^.;\n]{0,60}\b(?:based|located|residing|resident|living|present)\b[^.;\n]{0,30}\b(?:uae|emirates|abu dhabi|dubai)\b|"
    r"\b(?:uae|emirates|abu dhabi|dubai)[- ](?:based|resident)\w*\b[^.;\n]{0,30}\bonly\b|"
    r"\b(?:own|valid|existing|transferable)\s+(?:\w+\s+){0,2}visa\b", re.I)
# "Australian citizen, permanent resident or a valid work visa": a visa is enough, but one must already hold it
VISA_ENOUGH = re.compile(r"\bor\b[^.;]{0,60}\b(?:visa|work(?:ing)? rights|work permit|right to work)\b", re.I)
CAN_GET_VISA = re.compile(r"\b(?:obtain|get|apply for|eligible for|sponsor\w*)\b", re.I)  # "… or able to obtain a work visa"
WHY = {"clearance": "需要安全許可(通常限本國公民)", "citizenship": "限特定國籍、公民或永久居民",
       "sponsorship": "英國職缺不提供簽證贊助(你需要 sponsorship)",
       "sponsorship_au": "澳洲職缺不提供簽證贊助(你需要 sponsorship)",
       "arabic": "需要阿拉伯語(你的資料沒有)"}


AE_VISA = re.compile(r"\b(?:employment|work|residen\w+|family)\s+visa\b[^.;\n]{0,40}\b(?:provided|included|covered|sponsored|arranged)\b|"
                     r"\b(?:provide|cover|sponsor|arrange|include)\w*\b[^.;\n]{0,40}\b(?:employment|work|residen\w+)\s+visa\b", re.I)


def is_uk(country):
    return str(country or "").strip().casefold() in UK_NAMES


def is_au(country):
    return str(country or "").strip().casefold() in AU_NAMES


def is_ae(country):
    return str(country or "").strip().casefold() in AE_NAMES


def _check_ae(text):
    refused = offered = None
    for s in german_gate.sentences(text):
        if ARABIC.search(s) and not ARABIC_OPTIONAL.search(s) and not _optional(text, s):
            return {"verdict": "fail", "kind": "arabic", "quote": s[:300], "why": WHY["arabic"]}
        if NEGATED.search(s):
            continue
        if EMIRATI.search(s) and RESERVED.search(s) and not EVERYONE.search(s) and not _optional(text, s):
            return {"verdict": "fail", "kind": "citizenship", "quote": s[:300], "why": WHY["citizenship"]}
        if (NO_SPONSOR.search(s) or WORK_RIGHTS.search(s) or IN_COUNTRY.search(s)) and not _optional(text, s):
            refused = refused or s
        elif SPONSOR_OK.search(s) or AE_VISA.search(s):
            offered = offered or s
    if refused:
        return {"verdict": "unverified", "kind": "sponsorship", "quote": refused[:300],
                "why": "阿聯酋職缺可能只收人已在當地或自備簽證的人,投遞前要確認"}
    if offered:
        return {"verdict": "pass", "kind": "sponsorship", "quote": offered[:300], "why": "阿聯酋職缺提供工作簽證"}
    return {"verdict": "unverified", "kind": "sponsorship", "quote": "", "why": "阿聯酋職缺未提工作簽證(通常由雇主辦理),投遞前要確認"}


def _optional(text, s):
    return (bool(german_gate.OPTIONAL.search(s)) and not NO_SPONSOR.search(s)) or german_gate.under_nice_heading(text, s)


def check(text, country=""):
    """{verdict, kind, quote, why} for one JD."""
    text = text or ""
    uk, au = is_uk(country), is_au(country)
    offered = refused = rights = None
    for s in german_gate.sentences(text):
        if NEGATED.search(s) or s.endswith("?") or EXPORT.search(s):  # a question of the form says nothing about the company
            continue
        if SPONSOR_OK.search(s) and not NO_SPONSOR.search(s):
            offered = offered or s
            continue
        for kind, rx in (("clearance", CLEARANCE), ("citizenship", CITIZEN)):
            if au and kind == "citizenship" and VISA_ENOUGH.search(s):
                if DEMAND.search(s) and not CAN_GET_VISA.search(s) and not _optional(text, s):
                    rights = rights or s
                continue
            demand = DEMAND.search(s) or (kind == "clearance" and HOLDS.search(s))
            if rx.search(s) and demand and not _optional(text, s):
                return {"verdict": "fail", "kind": kind, "quote": s[:300], "why": WHY[kind]}
        if (uk or au) and not _optional(text, s):
            if NO_SPONSOR.search(s):
                refused = refused or s
            elif WORK_RIGHTS.search(s):
                rights = rights or s
    if uk or au:
        where = "英國" if uk else "澳洲"
        if refused:  # said outright: nothing else in the ad takes it back
            return {"verdict": "fail", "kind": "sponsorship", "quote": refused[:300], "why": WHY["sponsorship" if uk else "sponsorship_au"]}
        if offered and not rights:
            return {"verdict": "pass", "kind": "sponsorship", "quote": offered[:300], "why": where + "職缺提供簽證贊助"}
        if rights:
            return {"verdict": "unverified", "kind": "sponsorship", "quote": rights[:300],
                    "why": where + ("職缺提到贊助,但也要求已有工作權,投遞前要確認" if offered else "職缺要求已有工作權,沒說能不能贊助簽證")}
    if is_ae(country):  # clearance and other nationalities were checked above
        return _check_ae(text)
    return {"verdict": "none", "kind": None, "quote": "", "why": ""}


def reason(gate):
    """Sheet reason line, or None."""
    if gate.get("verdict") == "fail":
        return f"⛔ 資格不符:{gate['why']}「{gate['quote'][:120]}」"
    if gate.get("verdict") == "pass" and gate.get("quote"):
        return f"✅ {gate['why']}「{gate['quote'][:120]}」"
    if gate.get("verdict") == "unverified":
        return "⚠️ " + gate["why"] + (f"「{gate['quote'][:120]}」" if gate["quote"] else "")
    return None
