#!/usr/bin/env python3
"""macOS: .docx → .pdf with Apple Pages, or LibreOffice when Pages fails (used by build_cv.py and build_letter.py; needs lxml).

    pages_pdf.py <in.docx> <out.pdf>

Pages 16.0 began to crash on every CV on 2027-01-02. After a failure LibreOffice is used straight away for RETRY_DAYS, so that
one broken app does not cost every CV a timeout. PDF_ENGINE=pages or PDF_ENGINE=libreoffice forces one of them.

Pages runs in the user's GUI session through AppleScript. The first run asks "… wants to control Pages": allow it.
One conversion at a time across processes (flock), like the Word lock on Windows.

Pages replaces a font that is not on the Mac with one of its own choice, which moves lines. So a temporary copy of the
.docx is converted, in which each missing Windows font is replaced by the closest macOS font (FONTS) and a few layout
details are rewritten (tidy). The .docx that is sent out stays as it is.
"""
import fcntl
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

APPS = ("/Applications/Pages.app", "/Applications/Pages Creator Studio.app")
TIMEOUT = 180
SOFFICE = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
RETRY_DAYS = 7  # Pages failed → LibreOffice at once for this long
PAGES_BROKEN = Path.home() / "Library/Caches/cv_pages_broken"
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
  with timeout of __WAIT__ seconds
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


def widen(xml):
    """document.xml for LibreOffice: it sets text a hair wider than Word and Pages, so a full Skills row wrapped: the gap
    between two columns gives 6 pt to the text. And it keeps the space above a heading that opens the second column."""
    from lxml import etree

    root = etree.fromstring(xml)
    for cols in root.iter(W + "cols"):
        if cols.get(W + "num") == "2" and int(cols.get(W + "space") or 720) > 300:
            cols.set(W + "space", str(int(cols.get(W + "space") or 720) - 120))
    for p in root.iter(W + "p"):
        space = p.find(f"{W}pPr/{W}spacing")
        if space is not None and any(b.get(W + "type") == "column" for b in p.iter(W + "br")):
            space.set(W + "before", "0")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def prepare(src, dst, subs, fix=tidy):
    """Copy a .docx for the converter: document.xml through fix(), and every quoted font name in `subs` replaced."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                data = fix(data)
            if item.filename.startswith("word/") and item.filename.endswith(".xml"):
                text = data.decode("utf-8")
                for font, sub in subs.items():
                    text = re.sub(f'"{re.escape(font)}"', f'"{sub}"', text)
                data = text.encode("utf-8")
            zout.writestr(item, data)


def with_pages(docx, pdf, tmp, runner, wait=150):
    pages = app()
    if not pages:
        raise RuntimeError("Pages is not installed (App Store → Pages)")
    copy = Path(tmp) / docx.name
    prepare(docx, copy, missing_fonts())
    script = SCRIPT.replace("__APP__", pages).replace("__WAIT__", str(wait))
    r = runner(["osascript", "-e", script, str(copy), str(pdf)], capture_output=True, text=True, timeout=wait + 30)
    if r.returncode:
        raise RuntimeError(f"Pages export failed: {(r.stderr or '').strip()[:400]}")


def with_libreoffice(docx, pdf, tmp, runner):
    work = Path(tmp) / "lo"
    work.mkdir()
    copy = work / docx.name
    prepare(docx, copy, missing_fonts(), widen)
    # a profile of its own: a LibreOffice window the candidate has open does not take the job
    r = runner([SOFFICE, f"-env:UserInstallation={(work / 'profile').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir",
                str(work), str(copy)], capture_output=True, text=True, timeout=TIMEOUT)
    made = copy.with_suffix(".pdf")
    if r.returncode or not made.exists():
        raise RuntimeError(f"LibreOffice export failed: {(r.stderr or r.stdout or '').strip()[:400]}")
    shutil.move(str(made), str(pdf))


def pages_broken():
    try:
        return time.time() - PAGES_BROKEN.stat().st_mtime < RETRY_DAYS * 86400
    except OSError:
        return False


def convert(docx, pdf, runner=subprocess.run):
    """Writes the PDF; returns the name of the program that made it."""
    docx, pdf = Path(docx).resolve(), Path(pdf).resolve()
    office = os.path.exists(SOFFICE)
    engine = os.environ.get("PDF_ENGINE", "").lower()
    if engine == "libreoffice" and not office:
        raise RuntimeError("LibreOffice is not installed")
    with open(os.path.join(tempfile.gettempdir(), "cv_pages_convert.lock"), "a+") as lock, \
            tempfile.TemporaryDirectory(prefix="pages_pdf_") as tmp:
        fcntl.flock(lock, fcntl.LOCK_EX)  # released when the file closes
        started = time.time()

        def written(name):
            if not pdf.exists() or pdf.stat().st_mtime < started - 2:  # an older PDF must not pass as the new one
                raise RuntimeError(f"{name} reported no error but did not write {pdf}")
            return name

        if not (engine == "libreoffice" or (engine != "pages" and office and (pages_broken() or not app()))):
            try:
                with_pages(docx, pdf, tmp, runner, wait=45 if office and engine != "pages" else 150)
                return written("Pages")
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                if engine == "pages" or not office:
                    raise
                print(f"{exc}; using LibreOffice", file=sys.stderr)
                PAGES_BROKEN.parent.mkdir(parents=True, exist_ok=True)
                PAGES_BROKEN.touch()
        with_libreoffice(docx, pdf, tmp, runner)
        return written("LibreOffice")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(f"pdf  -> {sys.argv[2]} ({convert(sys.argv[1], sys.argv[2])})")
