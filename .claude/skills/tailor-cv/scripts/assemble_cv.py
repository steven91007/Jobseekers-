"""Step 3 of /tailor-cv: assemble 03_cv.md from the v4 template + library picks.

    python3 assemble_cv.py --dir <abs $D> --headline "<JD TITLE>  |  <AREA>  •  <AREA>" \
        --country Germany --picks "scope=…;card=…;bullet=…;skill_row=…" [--summary "<line 5>"] [--force]
    python3 assemble_cv.py --jd <Co> [--dir <abs $D>] [--force]

Copies cv/template/CV_template_v4.md (CRLF), sets the headline (L2) and the contact line (L3,
"Taiwan, relocating to Germany | phone | …", with the job's own country: destination()), replaces the Skills rows and the Delta block with
`library_db.py render --picks … --part all` (verbatim), and keeps the template Summary unless
--summary is given. A Taiwan job (--country Taiwan) gets euro amounts in NT$ (to_twd). Everything else in the template stays byte-identical, as the skill requires.

A PhD / research post (by its title or headline) also gets the paper of cv/profile/publication_line.txt under EDUCATION.

--jd reads picks, headline, title, country and dir from the DB (`library_db.py record`) and keeps the
current Summary line of <dir>/03_cv.md if there is one. Before writing, `library_db.py fit` checks
every rendered line against the template's measured limits; a line over the limit stops the write
(exit 1) unless --force.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TPL = ROOT / "cv" / "template" / "CV_template_v4.md"
# The CV contact line (L3: location | phone | email | links) is private: it lives in the gitignored profile, never in
# this public repo. One line, exactly as it should appear on the CV (hyperlinks as in build_cv.py LINK_RE).
CONTACT_FILE = ROOT / "cv" / "profile" / "contact_line.txt"
# A job in Taiwan shows the Taiwan location and phone instead (candidate's rule, 2026-11-04).
CONTACT_FILE_TW = ROOT / "cv" / "profile" / "contact_line_taiwan.txt"
# A PhD or research post also shows the candidate's paper, one line at the end of EDUCATION (candidate's rule, 2027-01-02).
# Private file, one line; without it nothing is added.
PUBLICATION_FILE = ROOT / "cv" / "profile" / "publication_line.txt"
RESEARCH = re.compile(r"ph\.?\s?d\b|doctora|doktorand|promotion\b|research|wissenschaft|forsch|promovend|onderzoek", re.I)
TAIWAN = {"taiwan", "tw", "台灣", "臺灣", "taiwan (r.o.c.)", "republic of china"}


def is_taiwan(country: str | None) -> bool:
    return str(country or "").strip().lower() in TAIWAN


# A Taiwan job shows euro amounts in New Taiwan dollars (candidate's rule, 2026-11-08: "€7.6B" → "NT$275B").
# Fixed rate, rounded to 3 significant figures; last market quote ≈ 36.6 (2026-09), forecasts 35–37.5.
EUR_TWD = 36.2
EURO_AMOUNT = re.compile(r"€\s?(\d+(?:\.\d+)?)\s?([KMB])\b")


def to_twd(text: str) -> str:
    """'€7.6B' → 'NT$275B', '€25K' → 'NT$905K' (3 significant figures, same unit letter)."""
    def sub(m: re.Match) -> str:
        v = float(m.group(1)) * EUR_TWD
        return f"NT${float(f'{v:.3g}'):g}{m.group(2)}"
    return re.sub(r"\b([Aa]) (?=NT\$)", r"\1n ", EURO_AMOUNT.sub(sub, text))  # "a €7.6B" → "an NT$275B"


# The file is written for Germany; for a job elsewhere the line names that country, like the cover letter does (candidate's
# rule, 2027-01-02). Short forms: the line must fit beside the photo.
HOME = "relocating to Germany"
DESTINATION = {"germany": HOME, "united kingdom": "relocating to the UK", "uk": "relocating to the UK", "ireland": "relocating to Ireland",
               "netherlands": "moving to the Netherlands"}


def destination(country: str | None) -> str:
    key = re.sub(r"^the ", "", str(country or "germany").strip().lower().replace("-", " "))
    return DESTINATION.get(key, "open to relocation")


def contact_line(country: str | None = None) -> str:
    CONTACT_FILE = CONTACT_FILE_TW if is_taiwan(country) else globals()["CONTACT_FILE"]
    try:
        line = CONTACT_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        sys.exit(f"missing {CONTACT_FILE}: put the CV contact line there (gitignored), e.g. "
                 "'Taiwan, relocating to Germany | +49 … | name@example.com | [LinkedIn](https://…)'")
    if not line or "\n" in line:
        sys.exit(f"{CONTACT_FILE} must hold exactly one non-empty line")
    return line if is_taiwan(country) else line.replace(HOME, destination(country), 1)


def publication_line(*titles: str | None) -> str:
    """The paper for a PhD / research post (told by its title or the headline), else ""."""
    if not any(RESEARCH.search(t or "") for t in titles) or not PUBLICATION_FILE.exists():
        return ""
    line = PUBLICATION_FILE.read_text(encoding="utf-8").strip()
    if "\n" in line:
        sys.exit(f"{PUBLICATION_FILE} must hold one line")
    return line


def render(picks: str) -> tuple[list[str], list[str]]:
    out = subprocess.run([sys.executable, str(HERE / "library_db.py"), "render", "--picks", picks, "--part", "all"],
                         capture_output=True, text=True, check=True).stdout.splitlines()
    skills = [l for l in out if l.startswith("**") and ":**" in l]   # card titles have "** — ", never ":**"
    delta = [l for l in out if l not in skills and l.strip()]
    return skills, delta


def assemble(app_dir: Path, headline: str, country: str, picks: str, summary: str | None, title: str | None = None) -> Path:
    lines = TPL.read_bytes().decode("utf-8").split("\r\n")
    lines[1] = f"**{headline}**"
    lines[2] = contact_line(country)  # a Taiwan job gets the Taiwan location + phone
    if summary:
        lines[4] = summary
    skills, delta = render(picks)
    # Skills rows: the contiguous **Label:** block after TECHNICAL SKILLS
    s0 = next(i for i, l in enumerate(lines) if l.startswith("**TECHNICAL SKILLS**")) + 1
    s1 = s0
    while lines[s1].startswith("**") and ":**" in lines[s1]:
        s1 += 1
    lines[s0:s1] = skills
    # Delta block: scope line … up to the next role heading
    d0 = next(i for i, l in enumerate(lines) if l.startswith("Owns the team"))
    d1 = next(i for i, l in enumerate(lines) if l.startswith("**AI Algorithm Engineer**"))
    lines[d0:d1] = delta
    paper = publication_line(title, headline)
    if paper:
        edu = next(i for i, l in enumerate(lines) if l.startswith("**EDUCATION**"))
        end = next(i for i in range(edu + 1, len(lines)) if re.fullmatch(r"\*\*[A-Z &]+\*\*|", lines[i].strip()))
        lines.insert(end, paper)
    if is_taiwan(country):
        lines = [to_twd(l) for l in lines]
    out = app_dir / "03_cv.md"
    out.write_bytes("\r\n".join(lines).encode("utf-8"))
    return out


def from_db(jd: str) -> dict[str, str | None]:
    sys.path.insert(0, str(HERE))
    import library_db as L
    con = L.connect()
    try:
        row = con.execute("SELECT * FROM applications WHERE jd=?", (jd,)).fetchone()
        if not row:
            sys.exit(f"error: no recorded application {jd!r} (library_db.py record first)")
        return {"dir": str(L.app_path(row["dir"])), "headline": row["headline"], "title": row["title"], "country": row["country"],
                "picks": L.picks_to_spec(L.recorded_picks(con, jd))}
    finally:
        con.close()


def fit(picks: str) -> bool:
    r = subprocess.run([sys.executable, str(HERE / "library_db.py"), "fit", "--picks", picks],
                       capture_output=True, text=True)
    if r.returncode:
        print(r.stdout + r.stderr, end="")
    return r.returncode == 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jd", help="recorded application: picks, headline, country and dir from the DB")
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--headline")
    ap.add_argument("--title", help="job title; a PhD / research post gets the line of cv/profile/publication_line.txt")
    ap.add_argument("--country")
    ap.add_argument("--picks")
    ap.add_argument("--summary")
    ap.add_argument("--force", action="store_true", help="write even when fit reports a line over the limit")
    a = ap.parse_args()
    if a.jd:
        rec = from_db(a.jd)
        a.dir = a.dir or Path(rec["dir"])
        a.headline, a.country, a.picks = a.headline or rec["headline"], a.country or rec["country"], a.picks or rec["picks"]
        a.title = a.title or rec["title"]
        cur = a.dir / "03_cv.md"
        if a.summary is None and cur.exists():
            a.summary = cur.read_bytes().decode("utf-8").split("\r\n")[4]
    missing = [k for k in ("dir", "headline", "country", "picks") if not getattr(a, k)]
    if missing:
        ap.error("missing " + ", ".join("--" + k for k in missing) + (" (not recorded for --jd)" if a.jd else ""))
    if not fit(a.picks) and not a.force:
        sys.exit("not written: a line is over the template limit (other lead/context variant, or --force)")
    out = assemble(a.dir, a.headline, a.country, a.picks, a.summary, a.title)
    n_b = sum(1 for l in out.read_bytes().decode("utf-8").split("\r\n") if l.startswith("- **"))
    print(f"wrote {out} ({n_b} bullets)")


if __name__ == "__main__":
    main()
