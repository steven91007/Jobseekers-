"""Pure text rules: is this a PhD post, when was it posted, does it fit, does it need German. No network."""
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".claude/skills/daily-job-tracker/scripts"))
import german_gate  # noqa: E402

PHD = re.compile(r"\bph\.?\s?-?d\b|(?<!post)(?<!post-)(?<!post )doctoral|(?<!post)(?<!post-)doctorate|(?<!post)(?<!post-)doktorand|promovend|promotionss?t(?:elle|udent)|"
                 r"pr(?:ä|ae)doc|\bpre-?doc|zur promotion|early[- ]stage researcher|(?<!\w)promotion\)|promotions(?:option|absicht|möglichkeit)|promotion möglich|"
                 r"(?<!mit )(?<!health )(?<!\w)(?-i:Promotion) (?:im|in|zu[rm]?|über|»|adaptive)\W", re.I)
POSTDOC = re.compile(r"post-?\s?do[ck]|habilitation|^\W*(?:\w\S*\s+){0,2}(?:junior|full |assistant |associate )?-?profess(?:ur|or)|\bW ?[123]\b|tenure|group leader", re.I)
# In Germany most PhD contracts are advertised as plain research-staff jobs: the ad itself has to say so.
STAFF = re.compile(r"wiss\w*\.?[\s\-*:/()a-z]{0,14}(?:mitarbeit|besch(?:ä|ae)ftigt|personal)|akademische\S*\s+(?:mitarbeit|besch)|"
                   r"research (?:assistant|associate|staff|fellow)|scientific (?:staff|assistant|employee|co-?worker)|academic (?:staff|employee|assistant)|"
                   r"wissenschaftler|\bwimi\b|^\W*(?:(?:mehrere|junior) )?researcher\b", re.I)
NOT_STAFF = re.compile(r"wissenschaftsunterst|student(?:ische|ische\w*|\s+assistant|\s+research)|hilfskr|\bWHK\b|\bSHK\b|nicht-?wissenschaft|non-?scientific|"
                       r"technische\S* (?:mitarb|besch)|hiwi|initiativbewerbung|speculative application|unsolicited|initiative application|\bintern(?:ship)?\b|master'?s? ?(?:thesis|arbeit)", re.I)
DOCTORATE = re.compile(r"\bPromotions?(?:vorhaben|projekt|verfahren|möglichkeit\w*|studi\w+|abschluss|phase)?\b|[Pp]romovier\w*|Doktorarbeit|Dissertation|dissertation|"
                       r"\b[Pp][Hh]\.?\s?[Dd]\b|(?<![Pp]ost)(?<![Pp]ost-)[Dd]octora(?:l|te)\b")
HAS_ONE = re.compile(r"abgeschlossen|erfolgreich|cum laude|überdurchschn|sehr gut|vorliegen|qualifizierte promotion|completed|successful|excellent|"
                     r"hold(?:s|ing)? an? |possess|fortgeschritten|gender|health|equal|nach der|after|post|from your $|"
                     r"(?:equivalent|comparable) (?:to|with) an? $|\bob-?tained (?:your|a) |submitted (?:your|a) |bescheinigung[^.]{0,40}wann die ", re.I)
WANTS_ONE = re.compile(r"^\W*(?:in \w+ )?(?:ist |wird )?(?:erwünscht|erforderlich|voraus|von vorteil|mit (?:summa|magna)|required|is required|(?:degree )?is desirable|or equivalent|abgegeben wurde)", re.I)
QUALIFY = re.compile(r"(?:eigene\w*|wissenschaftliche\w*|weitere\w*) (?:wissenschaftliche\w* )?(?:weiter)?qualifi\w+|qualifi(?:zierungs|kations)stelle", re.I)


def leads_to_phd(text):
    """A research-staff ad that offers a doctorate, as opposed to one that asks for a finished one."""
    if re.search(r"\bplus (?:a )?doctorate", text):  # Hamburg's fixed words for a post that needs one
        return False
    asks = False
    for m in DOCTORATE.finditer(text):
        if HAS_ONE.search(text[max(0, m.start() - 60):m.start()]) or WANTS_ONE.search(text[m.end():m.end() + 45]):
            asks = True
        else:
            return True
    return not asks and bool(QUALIFY.search(text))


MENU_URL = re.compile(r"/(?:education|studium|study|studies|research|forschung|nachwuchs\w*|overzicht|zitate|graduate[^/]*|phd-?programme?s?|promovieren)(?:/|$)", re.I)
APPLY = [re.compile(p, re.I) for p in (r"\bappl(?:y|ication)|bewerb|sollicit", r"deadline|frist|closing date|closes on|apply before|bis zum|until|uiterlijk|voor \d",
                                       r"TV-?L|E\s?13|salary|entgelt|€|gross|vergütung|scale|salaris|bruto", r"contract|vertrag|befristet|fte|fixed-term|teilzeit|vollzeit|dienstverband|uur per week|hours per week")]

MONTHS = {m: i for i, names in enumerate(
    ["jan januar january januari", "feb februar february februari", "mar mär mrz märz march maart", "apr april", "may mai mei", "jun juni june",
     "jul juli july", "aug august augustus", "sep sept september", "oct okt oktober october", "nov november", "dec dez december dezember"], 1) for m in names.split()}
_M = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE = re.compile(rf"(?P<y>20\d\d)-(?P<m>\d\d)-(?P<d>\d\d)|(?P<d2>\d{{1,2}})[./-]\s?(?P<m2>\d{{1,2}})[./-]\s?(?P<y2>20\d\d|\d\d(?!\d))|"
                  rf"(?P<d3>\d{{1,2}})(?:\.|st|nd|rd|th)?\s+(?P<m3>{_M})\.?,?\s+(?P<y3>20\d\d)|(?P<m4>{_M})\.?\s+(?P<d4>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y4>20\d\d)", re.I)
UNTIL = re.compile(r"deadline|bewerbungsfrist|\bfrist|bewerbungsschluss|clos(?:es|ing)|apply (?:by|before|until)|bis (?:zum|spätestens)|until|before|"
                   r"no later than|application (?:end|period)|endet am|reageer|sollicit\w* (?:tot|voor)", re.I)
POSTED = re.compile(r"(?:ver(?:ö|oe)ffentlich\w*|publi(?:shed|shing|cation|catie)\w*|posted|placed|online seit|ausschreibung vom|date of publication|"
                    r"erstellt|geplaatst|posting date|eingestellt am|datum)\W", re.I)

# "befristet bis zum 31.12.2027" is the end of the contract, not of the application period
CONTRACT_END = re.compile(r"\b(?:befrist\w*|fixed[- ]term|limited)\b(?:(?!bewerb|appl|deadline)[^:;]){0,45}\b(?:bis|until)\b[^:;.\d]{0,12}$", re.I)


def dates(text):
    """[(position, end, date)] of every full date in the text."""
    out = []
    for m in DATE.finditer(text or ""):
        g = m.groupdict()
        for s in ("", "2", "3", "4"):
            if g.get("d" + s):
                mon = g["m" + s]
                y = int(g["y" + s])
                try:
                    out.append((m.start(), m.end(), dt.date(y + 2000 if y < 100 else y, int(mon) if mon.isdigit() else MONTHS[mon.lower()], int(g["d" + s]))))
                except ValueError:
                    pass
    return out


def when(text, today):
    """(posted, deadline), read only from dates that stand right behind a word saying what they are."""
    posted = deadline = None
    for start, _, d in dates(text):
        before = text[max(0, start - 70):start]
        if CONTRACT_END.search(before):
            continue
        until = max((m.start() for m in UNTIL.finditer(before)), default=-1)
        pub = max((m.start() for m in POSTED.finditer(before)), default=-1)
        if until > pub and abs((d - today).days) < 400:
            deadline = deadline or d
        elif pub > until and dt.timedelta(0) <= today - d < dt.timedelta(400):
            posted = posted or d
    return posted, deadline


def listing_date(text, today):
    """A past date in a list row that nothing labels: most lists print the publication date there."""
    free = [d for s, _, d in dates(text) if not UNTIL.search(text[max(0, s - 50):s]) and not re.search(r"start|ab |from|beginn", text[max(0, s - 25):s], re.I)]
    past = [d for d in free if dt.timedelta(0) <= today - d < dt.timedelta(200)]
    return past[0] if len(past) == 1 else None


def title_kind(title):
    """'phd' (says so), 'staff' (the ad must be read), or None."""
    if NOT_STAFF.search(title):
        return None
    if re.match(r"\W*(?:EngD\b|(?:assistant|associate|full)\W.{0,40}professor)", title, re.I):
        return None
    if POSTDOC.search(title[:70]) and not PHD.search(title[:40]):
        return None
    if PHD.search(title):
        return None if re.fullmatch(r"\W*(?:ph\.?d\.?|doctoral|doktorand\w*)?\s*(?:\(\d+\)|positions?|programmes?|candidates?|students?|programs?|vacancies)?\W*", title, re.I) else "phd"
    if POSTDOC.search(title):
        return None
    return "staff" if STAFF.search(title) else None


def is_ad(text):
    return sum(bool(p.search(text)) for p in APPLY) >= 2


# ---- fit with an AI / software profile ----
AI = {k: re.compile(p, re.I) for k, p in {
    "AI": r"artificial intelligence|künstliche\w* intelligenz|\bAI\b|\bKI\b|\bKI-|\bAI-", "machine learning": r"machine[- ]learning|maschinelle\w* lern|\b(?-i:ML)\b",
    "deep learning": r"deep[- ]learning|neural network|neuronale\w* netz", "LLM": r"\bLLMs?\b|language models?|sprachmodell|foundation models?|transformer models?",
    "NLP": r"\bNLP\b|natural language processing|computational linguistics|computerlinguistik", "computer vision": r"computer vision|bildverarbeitung|image analysis|visual recognition",
    "generative": r"generative (?:AI|KI|model)", "reinforcement learning": r"reinforcement learning", "agents": r"multi-?agent|agentic|AI agents?|autonomous agents?",
    "data science": r"data science|data scien|datenwissenschaft"}.items()}
CS = {k: re.compile(p, re.I) for k, p in {
    "computer science": r"computer science|informatik|informatica|computing science", "software": r"software", "robotics": r"robot", "security": r"cyber|cryptograph|IT-sicherheit",
    "algorithms": r"algorithm", "programming": r"\bpython\b|\bC\+\+|programming skills|programmierkenntnisse", "HPC": r"high-performance computing|quantum comput|quantencomput",
    "data": r"data engineering|databases?\b|datenbank|digital twin|digitaler zwilling"}.items()}


def fit(title, body):
    """(高|中|低, matched words). High: the title is about AI, or the ad is full of it."""
    in_title = [k for k, p in AI.items() if p.search(title)]
    ai = [k for k, p in AI.items() if len(p.findall(body)) >= (2 if k == "AI" else 1)]
    cs_title = [k for k, p in CS.items() if p.search(title)]
    cs = [k for k, p in CS.items() if p.search(body)]
    words = list(dict.fromkeys(in_title + cs_title + ai + cs))
    if in_title or len(ai) >= 4 or (len(ai) >= 3 and "computer science" in cs):
        return "高", words
    if cs_title or (len(ai) >= 2 or set(ai) - {"AI", "data science"}) and "computer science" in cs:
        return "中", words
    return "低", words


def german(text):
    if len(text) < 300:
        return "未讀到內文"
    hard = german_gate.hard_lines(text)
    if hard:
        return "要求德語"
    if german_gate.is_german_posting(text):
        return "德文公告,可用英文" if re.search(r"englisch", text, re.I) and re.search(r"(?:deutsch|englisch)\w*\s*(?:oder|/|bzw\.?|or)\s*(?:deutsch|englisch)|arbeitssprache\w*[^.]{0,30}englisch", text, re.I) else "德文公告,需確認"
    return "未要求德語"


# ---- where is it: for boards and posts that cover the whole world ----
NL_PLACE = re.compile(r"\b(?:netherlands|nederland|dutch|holland|amsterdam|delft|eindhoven|utrecht|leiden|groningen|nijmegen|radboud|twente|enschede|maastricht|wageningen|rotterdam|tilburg|the hague|den haag|TU/e|CWI)\b", re.I)
DE_PLACE = re.compile(r"\b(?:germany|deutschland|german|berlin|m(?:ü|u|ue)nchen|munich|TUM|LMU|hamburg|k(?:ö|oe)ln|cologne|frankfurt|stuttgart|leipzig|dresden|t(?:ü|u|ue)bingen|heidelberg|freiburg|karlsruhe|KIT|"
                      r"darmstadt|aachen|RWTH|bonn|dortmund|bochum|duisburg|essen|d(?:ü|u|ue)sseldorf|saarbr(?:ü|u|ue)cken|saarland|kaiserslautern|mainz|mannheim|w(?:ü|u|ue)rzburg|erlangen|n(?:ü|u|ue)rnberg|nuremberg|FAU|"
                      r"augsburg|passau|bayreuth|bamberg|regensburg|ulm|konstanz|g(?:ö|oe?)ttingen|hann?over|braunschweig|bremen|oldenburg|osnabr(?:ü|u|ue)ck|kiel|l(?:ü|u|ue)beck|rostock|greifswald|potsdam|magdeburg|halle|"
                      r"jena|weimar|heilbronn|st\.? ingbert|hildesheim|l(?:ü|u|ue)neburg|cottbus|clausthal|ilmenau|chemnitz|kassel|marburg|gie(?:ß|ss)en|bielefeld|paderborn|m(?:ü|ue)nster|siegen|wuppertal|trier|koblenz|j(?:ü|u|ue)lich|garching|DFKI|fraunhofer|max[- ]planck|helmholtz)\b", re.I)


def place(text):
    """'DE', 'NL' or None: whichever is named first."""
    hits = [(m.start(), c) for c, p in (("DE", DE_PLACE), ("NL", NL_PLACE)) if (m := p.search(text))]
    return min(hits)[1] if hits else None
