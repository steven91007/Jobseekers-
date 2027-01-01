#!/usr/bin/env python3
"""macOS: .docx → .pdf with Apple Pages (used by build_cv.py and build_letter.py; needs lxml).

    pages_pdf.py <in.docx> <out.pdf>

Pages runs in the user's GUI session through AppleScript. The first run asks "… wants to control Pages": allow it.
One conversion at a time across processes (flock), like the Word lock on Windows.

Pages replaces a font that is not on the Mac with one of its own choice, which moves lines. So a temporary copy of the
.docx is converted, in which each missing Windows font is replaced by the closest macOS font (FONTS) and a few layout
details are rewritten (tidy). The .docx that is sent out stays as it is.
"""
import fcntl
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

APPS = ("/Applications/Pages.app", "/Applications/Pages Creator Studio.app")
TIMEOUT = 180
# font name in the .docx → (file name start that shows it is installed, macOS font used when it is not)
FONTS = {
    "Bahnschrift": ("bahnschrift", "DIN Alternate"),
    "Constantia": ("constan", "Charter"),
    "Microsoft JhengHei": ("msjh", "PingFang TC"),
    "Segoe UI Symbol": ("seguisym", "Apple Symbols"),
}
FONT_DIRS = [Path.home() / "Library/Fonts", Path("/Library/Fonts")]
# __APP__ must be a literal: AppleScript compiles the words `export` and `PDF` from that app's dictionary
SCRIPT = """
on run argv
  set src to POSIX file (item 1 of argv)
  set dst to POSIX file (item 2 of argv)
  with timeout of 150 seconds
    tell application "__APP__"
      set d to open src
      try
        export d to dst as PDF with properties {image quality:Best}
      on error msg number n
        close d saving no
        error msg number n
      end try
      close d saving no
    end tell
  end timeout
end run
"""


def app():
    return next((a for a in APPS if os.path.isdir(a)), None)


def missing_fonts(dirs=None):
    names = [f.name.lower() for d in (dirs or FONT_DIRS) if d.is_dir() for f in d.rglob("*")]
    return {font: sub for font, (stem, sub) in FONTS.items() if not any(n.startswith(stem) for n in names)}


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
COLUMN_BREAK = ('<w:p xmlns:w="%s"><w:pPr><w:spacing w:before="0" w:after="0" w:line="2" w:lineRule="exact"/></w:pPr>'
                '<w:r><w:rPr><w:sz w:val="2"/></w:rPr><w:br w:type="column"/></w:r></w:p>' % W[1:-1])


def tidy(xml):
    """document.xml with a few things rewritten that Pages lays out differently from Word (compared 2026-12-26)."""
    from lxml import etree  # in the project venv (python-docx needs it)

    root = etree.fromstring(xml)
    body = root.find(W + "body")
    if body is None:
        return xml
    text = lambda p: "".join(p.itertext(W + "t")).strip()

    def break_before(p):
        p.addprevious(etree.fromstring(COLUMN_BREAK))
        space = p.find(f"{W}pPr/{W}spacing")
        if space is not None:  # Word drops the space above the first line of a column
            space.set(W + "before", "0")

    # 1. boxed line with a right tab (job title … dates): Pages fills only between the indents and counts the tab from
    #    the left one, so the text touched the edge and the dates wrapped. No indents, the text moved in by first line.
    for p in body.iter(W + "p"):
        ppr = p.find(W + "pPr")
        ind = ppr.find(W + "ind") if ppr is not None else None
        if ind is None or ppr.find(W + "pBdr") is None or ppr.find(f"{W}tabs/{W}tab[@{W}val='right']") is None:
            continue
        ind.set(W + "firstLine", ind.get(W + "left") or "0")
        ind.set(W + "left", "0")
        ind.set(W + "right", "0")
    # 2. a column break inside a heading: Pages draws the heading's rule once more under the first column
    for p in list(body.iterfind(W + "p")):
        for br in list(p.iterfind(f"{W}r/{W}br[@{W}type='column']")):
            br.getparent().remove(br)
            break_before(p)
    # 3. two-column section without a column break: Word balances it, Pages may not (one line per entry here)
    section = []
    for el in list(body):
        section.append(el)
        sect = el if el.tag == W + "sectPr" else el.find(f"{W}pPr/{W}sectPr")
        if sect is None:
            continue
        cols = sect.find(W + "cols")
        lines = [p for p in section if p.tag == W + "p" and text(p)]
        has_break = any(b.get(W + "type") == "column" for p in section for b in p.iter(W + "br"))
        if cols is not None and cols.get(W + "num") == "2" and not has_break and len(lines) > 1:
            break_before(lines[(len(lines) + 1) // 2])
        section = []
        if el.tag == W + "p" and not text(el) and el.find(f"{W}pPr/{W}spacing") is not None:
            el.find(f"{W}pPr/{W}spacing").set(W + "line", "2")  # the empty line that ends a section takes no room
            el.find(f"{W}pPr/{W}spacing").set(W + "lineRule", "exact")
    # 4. line breaks after the last word: an empty line that can open a second page
    paragraphs = [p for p in body.iterfind(W + "p") if text(p)]
    for el in reversed(list(paragraphs[-1].iter(W + "t", W + "br"))) if paragraphs else ():
        if el.tag == W + "t" and (el.text or "").strip():
            break
        if el.tag == W + "br" and el.get(W + "type") is None:
            el.getparent().remove(el)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def prepare(src, dst, subs):
    """Copy a .docx for Pages: document.xml through tidy(), and every quoted font name in `subs` replaced."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                data = tidy(data)
            if item.filename.startswith("word/") and item.filename.endswith(".xml"):
                text = data.decode("utf-8")
                for font, sub in subs.items():
                    text = re.sub(f'"{re.escape(font)}"', f'"{sub}"', text)
                data = text.encode("utf-8")
            zout.writestr(item, data)


def convert(docx, pdf, runner=subprocess.run):
    pages = app()
    if not pages:
        raise RuntimeError("Pages is not installed (App Store → Pages)")
    docx, pdf = Path(docx).resolve(), Path(pdf).resolve()
    with open(os.path.join(tempfile.gettempdir(), "cv_pages_convert.lock"), "a+") as lock, \
            tempfile.TemporaryDirectory(prefix="pages_pdf_") as tmp:
        fcntl.flock(lock, fcntl.LOCK_EX)  # released when the file closes
        copy = Path(tmp) / docx.name
        prepare(docx, copy, missing_fonts())
        started = time.time()
        r = runner(["osascript", "-e", SCRIPT.replace("__APP__", pages), str(copy), str(pdf)], capture_output=True,
                   text=True, timeout=TIMEOUT)
        if r.returncode:
            raise RuntimeError(f"Pages export failed: {(r.stderr or '').strip()[:400]}")
        if not pdf.exists() or pdf.stat().st_mtime < started - 2:  # an older PDF must not pass as the new one
            raise RuntimeError(f"Pages reported no error but did not write {pdf}")
    return pdf


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(f"pdf  -> {convert(sys.argv[1], sys.argv[2])} (Pages)")
