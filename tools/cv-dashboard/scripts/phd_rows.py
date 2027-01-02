#!/usr/bin/env python3
"""The PhD posts of the newest phd-search reports (`python -m phd` → reports/**/phd_<date>.xlsx) as JSON.
Usage: phd_rows.py DIR…   Newest report of each folder, sheet AI與資工相關; the newer report wins. Standard library only."""
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
KEYS = {"AI/CS 相關": "fit", "國家": "country", "來源類別": "group", "大學/機構": "university", "職缺": "title", "刊登日": "posted",
        "截止日": "deadline", "德語": "german", "德語程度": "level", "德語原文": "quote", "德語說明": "why", "評分": "score", "評分原因": "reasons", "類型": "kind", "相關關鍵字": "words", "連結": "url"}
SHEET = "AI與資工相關"


def rows(path):
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = ["".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        book = ET.fromstring(z.read("xl/workbook.xml"))
        rid = next((s.get(REL) for s in book.iterfind("m:sheets/m:sheet", NS) if s.get("name") == SHEET), None)
        if rid is None:
            return
        target = rels[rid].lstrip("/")
        head = {}
        for n, row in enumerate(ET.fromstring(z.read(target if target.startswith("xl/") else "xl/" + target)).iterfind("m:sheetData/m:row", NS)):
            cells = {}
            for c in row.iterfind("m:c", NS):
                v = c.find("m:v", NS)
                text = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t")) if c.get("t") == "inlineStr" else (v.text or "") if v is not None else ""
                cells[re.match(r"[A-Z]+", c.get("r")).group()] = shared[int(text)] if c.get("t") == "s" else text
            if n == 0:
                head = {col: KEYS[t] for col, t in cells.items() if t in KEYS}
            else:
                yield {k: ("" if cells.get(col, "") == "未標示" else cells.get(col, "")) for col, k in head.items()}


def first_seen(folder):
    """{address: day} from data/phd/seen.json next to the reports: when a post without a date first showed up."""
    try:
        seen = json.loads((Path(folder).parent / "data" / "phd" / "seen.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {address(u): d for posts in seen.values() for u, d in posts.items()}


def address(url):
    return re.sub(r"^https?://", "", url).rstrip("/").lower()


def main(dirs):
    seen = {k: v for d in dirs for k, v in first_seen(d).items()}
    newest = {}
    for d in dirs:
        for p in Path(d).rglob("phd_*.xlsx"):
            if re.fullmatch(r"phd_\d{4}-\d\d-\d\d", p.stem) and p.stem > getattr(newest.get(p.parent), "stem", ""):
                newest[p.parent] = p
    out = {}
    for p in sorted(newest.values(), key=lambda p: p.stem):
        for r in rows(p):
            if re.match(r"https?://", r.get("url", "")):
                out[r["url"]] = {**r, "seen": "" if seen.get(address(r["url"])) == "baseline" else seen.get(address(r["url"]), p.stem[4:])}
    print(json.dumps({"rows": list(out.values()), "date": max((p.stem[4:] for p in newest.values()), default="")}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
