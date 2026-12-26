#!/usr/bin/env python3
"""Chinese cover letter (Taiwan job): fill the English template's layout with a Traditional Chinese letter.

    build_letter.sh build-zh --template <CHIYI_HSU_COVER_LETTER.docx> --letter <$D/letter_zh.json> \
        --out <$D/CoverLetter_AmoHsu_<Co>_ZH.docx> --pdf [--json <$D/layout_zh.json>]

letter_zh.json keys (strings, half-width punctuation is fine — it becomes full-width ，；：（）？／ here, except the
thousands comma in 2,750): name, title, greeting, p1 (opener), p2 (如履歷所示…), p3 (company + collaboration),
p4 (team player), p6 (thanks), closing ("敬祝 順心\\n<cv/profile/name_zh.txt>(Amo Hsu)"). No p5: the candidate dropped the
location sentence (2026-11-11), so the template's location paragraph is removed; an old p5 key is ignored.

Keeps the template's header (hyperlinked LinkedIn | GitHub | Personal Website, e-mail, rule), sets Microsoft JhengHei
for CJK, turns off hanging punctuation (a full-width ， at a line end would cross the margin) and drops the three
tab-only spacer paragraphs (Chinese lines are taller; without that the closing spills to page 2). The move-to-Germany
and visa sentence of the English letter has no slot here, and neither does a where-I-live sentence.
Runs under the Windows venv (python-docx, docx2pdf, PyMuPDF); `--pdf` / layout check reuse build_letter.py.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ZH_FONT = "Microsoft JhengHei"
KEYS = ("name", "title", "greeting", "p1", "p2", "p3", "p4", "p6", "closing")
SLOTS = ((4, "greeting"), (6, "p1"), (7, "p2"), (9, "p3"), (11, "p4"), (13, "p6"))
SPACERS = (10, 8, 5)  # template paragraphs holding only tabs
LOCATION = 12  # template location/visa paragraph: removed (no location sentence, 2026-11-11)


def full_width(s: str) -> str:
    s = re.sub(r"(?<!\d),|,(?!\d)", "，", s)
    for a, b in ((";", "；"), (":", "："), ("?", "？"), ("(", "（"), (")", "）"), ("/", "／")):
        s = s.replace(a, b)
    return s


def _zh_paragraph(p) -> None:
    for r in p._element.iter(qn("w:r")):
        r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), ZH_FONT)
    ppr = p._element.get_or_add_pPr()
    el = ppr.find(qn("w:overflowPunct"))
    if el is None:
        el = OxmlElement("w:overflowPunct")
        ppr.insert(0, el)
    el.set(qn("w:val"), "0")


def _set_text(p, text: str) -> None:
    p.runs[0].text = text
    for r in p.runs[1:]:
        r.text = ""


def build(template: Path, letter: dict, out: Path) -> None:
    missing = [k for k in KEYS if not str(letter.get(k, "")).strip()]
    if missing:
        sys.exit(f"letter_zh.json: missing {missing}")
    d = docx.Document(str(template))
    P = d.paragraphs
    if "concern" not in P[4].text or not P[7].text.startswith("As you will see"):
        sys.exit("template changed: paragraph map no longer matches (greeting = 4, experience = 7)")
    P[0].runs[0].text = full_width(letter["name"])        # the hyperlink runs after it stay
    P[1].runs[0].text = full_width(letter["title"])
    P[1].runs[1].text = " " * 20 + P[1].runs[1].text.strip()  # keep the e-mail on the title line
    for i, k in SLOTS:
        _set_text(P[i], full_width(letter[k]))
    _set_text(P[14], full_width(letter["closing"]) + "\n")
    for p in P:
        _zh_paragraph(p)
    for i in sorted((*SPACERS, LOCATION), reverse=True):
        el = P[i]._element
        el.getparent().remove(el)
    links = letter.get("cv_links") or {}
    if links.get("zh") and links.get("en"):  # Drive links to both CVs (candidate's rule 2026-11-18)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from cv_links import add_cv_links
        add_cv_links(d, links["zh"], links["en"], "zh")
    d.save(str(out))
    print(f"built -> {out}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", required=True, type=Path)
    ap.add_argument("--letter", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--pdf", action="store_true")
    ap.add_argument("--json", type=Path, help="layout check result (with --pdf)")
    a = ap.parse_args()
    build(a.template, json.loads(a.letter.read_text(encoding="utf-8")), a.out)
    if not a.pdf:
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_letter import check, to_pdf
    pdf = to_pdf(a.out)
    result = check(pdf)
    if a.json:
        a.json.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"pdf -> {pdf}\nLAYOUT: {result.get('status')}")
    return 0 if result.get("status") != "FAIL" else 1


if __name__ == "__main__":
    sys.exit(main())
