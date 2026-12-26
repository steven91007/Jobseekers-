#!/usr/bin/env python3
"""Add hyperlinks to the candidate's Chinese and English CV (Google Drive view links) to a cover letter.

    build_letter.sh links --docx <CoverLetter_*.docx> --zh <url> --en <url> [--lang zh|en] [--pdf] [--json <layout>]

Taiwan jobs (candidate's rule 2026-11-18): the letter carries links to both CVs. The links go into the empty
paragraph right under the header rule (template paragraph 3), right-aligned, so the letter gets no extra line.
Re-running replaces the links (idempotent). build_letter_zh.py calls add_cv_links() when letter_zh.json has
"cv_links": {"zh": url, "en": url}. Runs under the Windows venv (python-docx); --pdf reuses build_letter.py.
"""
import argparse
import json
import sys
from pathlib import Path

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

LABELS = {"zh": ("履歷連結：", "中文履歷", "英文履歷"), "en": ("CV: ", "English", "Chinese (中文)")}
LINK, TEXT, SIZE = "1F5B89", "535353", "20"  # template header colours; 10 pt


def _rpr(color, underline=False):
    rpr = OxmlElement("w:rPr")
    f = OxmlElement("w:rFonts")
    for k in ("w:ascii", "w:hAnsi", "w:cs"):
        f.set(qn(k), "Constantia")
    f.set(qn("w:eastAsia"), "Microsoft JhengHei")
    rpr.append(f)
    b = OxmlElement("w:b")
    b.set(qn("w:val"), "0")
    rpr.append(b)
    c = OxmlElement("w:color")
    c.set(qn("w:val"), color)
    rpr.append(c)
    if underline:
        u = OxmlElement("w:u")
        u.set(qn("w:val"), "single")
        rpr.append(u)
    for k in ("w:sz", "w:szCs"):
        s = OxmlElement(k)
        s.set(qn("w:val"), SIZE)
        rpr.append(s)
    return rpr


def _run(text, color, underline=False):
    r = OxmlElement("w:r")
    r.append(_rpr(color, underline))
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def _target(d):
    """The paragraph right after the header rule (v:rect o:hr): empty, or holding earlier CV links."""
    P = d.paragraphs
    for i, p in enumerate(P[:8]):
        if 'o:hr="t"' in p._element.xml and i + 1 < len(P):
            nxt = P[i + 1]
            if nxt.text.strip() and not nxt._element.findall(qn("w:hyperlink")):
                sys.exit("cv_links: paragraph after the header rule is not empty; template changed?")
            return nxt
    # English letters (build_letter.py) keep no rule: paragraphs 2–3 are the empty header spacers; use 3
    if len(P) > 4 and not P[2].text.strip() and (not P[3].text.strip() or P[3]._element.findall(qn("w:hyperlink"))):
        return P[3]
    sys.exit("cv_links: header rule not found; template changed?")


THANKS = ("感謝您撥冗閱讀", "I appreciate your consideration")  # body paragraph the links go before
BODY_LABELS = {"zh": (("中文履歷：", "zh"), ("英文履歷：", "en")), "en": (("CV (English): ", "en"), ("CV (Chinese): ", "zh"))}


def short_url(url: str) -> str:
    """Drive view link without the ?usp=drivesdk tail (shorter on paper, opens the same file)."""
    return url.split("?")[0]


def _clear(p):
    for child in list(p._element):
        if child.tag != qn("w:pPr"):
            p._element.remove(child)


def add_cv_links(d, zh_url: str, en_url: str, lang: str = "zh") -> None:
    """Visible URLs in the body (candidate's rule 2026-11-18, second request): one paragraph right before the
    thank-you paragraph, '中文履歷：<url>' / '英文履歷：<url>' on two lines, clickable. Re-runs replace it; an earlier
    header link line (under the rule) is emptied."""
    import copy
    head = _target(d)
    if head._element.findall(qn("w:hyperlink")):
        _clear(head)
    P = d.paragraphs
    for p in P:  # earlier body link paragraph → drop
        if "drive.google.com" in p.text and any(p.text.startswith(lbl.rstrip()) for lbl, _ in BODY_LABELS[lang]):
            p._element.getparent().remove(p._element)
    P = d.paragraphs
    thanks = next((p for p in P if p.text.strip().startswith(THANKS)), None)
    if thanks is None:
        sys.exit("cv_links: thank-you paragraph not found; template changed?")
    new = copy.deepcopy(thanks._element)
    for child in list(new):
        if child.tag != qn("w:pPr"):
            new.remove(child)
    src = thanks.runs[0]._element.find(qn("w:rPr")) if thanks.runs else None
    urls = {"zh": zh_url, "en": en_url}

    def run(text, link=False):
        r = OxmlElement("w:r")
        rpr = copy.deepcopy(src) if src is not None else OxmlElement("w:rPr")
        if link:
            for tag in ("w:color", "w:u"):
                for old in rpr.findall(qn(tag)):
                    rpr.remove(old)
            c = OxmlElement("w:color"); c.set(qn("w:val"), LINK); rpr.append(c)
            u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rpr.append(u)
        r.append(rpr)
        t = OxmlElement("w:t"); t.set(qn("xml:space"), "preserve"); t.text = text
        r.append(t)
        return r

    for i, (label, key) in enumerate(BODY_LABELS[lang]):
        if i:
            br = OxmlElement("w:r"); br.append(OxmlElement("w:br")); new.append(br)
        new.append(run(label.rstrip()))
        br = OxmlElement("w:r"); br.append(OxmlElement("w:br")); new.append(br)  # URL on its own line, never split
        h = OxmlElement("w:hyperlink")
        h.set(qn("r:id"), thanks.part.relate_to(urls[key], RT.HYPERLINK, is_external=True))
        h.append(run(short_url(urls[key]), link=True))
        new.append(h)
    thanks._element.addprevious(new)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docx", required=True, type=Path)
    ap.add_argument("--zh", required=True, help="Chinese CV link")
    ap.add_argument("--en", required=True, help="English CV link")
    ap.add_argument("--lang", choices=("zh", "en"), default="zh", help="letter language (labels, order)")
    ap.add_argument("--pdf", action="store_true")
    ap.add_argument("--json", type=Path, help="layout check result (with --pdf)")
    a = ap.parse_args()
    d = docx.Document(str(a.docx))
    add_cv_links(d, a.zh, a.en, a.lang)
    d.save(str(a.docx))
    print(f"links -> {a.docx}")
    if not a.pdf:
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_letter import check, to_pdf
    pdf = to_pdf(a.docx)
    result = check(pdf)
    if a.json:
        a.json.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"pdf -> {pdf}\nLAYOUT: {result.get('status')}")
    return 0 if result.get("status") != "FAIL" else 1


if __name__ == "__main__":
    sys.exit(main())
