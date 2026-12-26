---
name: interview-pack
description: Build the 面試預判包 (interview forecast pack) for one scheduled interview round — a 16:9 PPTX deck (14 slides — cover, game plan, metrics, 30/90/180-day deliverables, question and follow-up trees, motivation fix, fear section, interviewer and company intel, one-pager) plus an A4 one-page PDF "上場前 10 分鐘速讀" — from the invite and the finished application (CV picks, 10_interview.json, 02_company.json, CONF). Round-aware (hr-screen, hiring-manager, technical, system-design, panel, final), truth-checked numbers, sourced company facts, public-only interviewer facts. Use when the user says "面試預判包", "interview pack", "預判包", "有面試了", pastes an interview invite or calendar text, or the morning run lists an interview without a pack.
---

# /interview-pack

**Glossary** — `$D` the job's tailor-cv dir (`$DB status` → Dir) · `$DB` `python3 .claude/skills/tailor-cv/scripts/library_db.py`
· `$PK` `python3 SKILL_DIR/scripts/pack.py` · `$P` the pack dir `$D/11_pack/<round>/` (one per round: the next round's
invite gets its own dir, earlier packs stay) · `$SCHEMA` `SKILL_DIR/references/pack_schema.md` · examples (structure and
look only): `cv/template/面試預判包-HelloFresh-Senior-AI-Solutions-Engineer.pptx`, `cv/template/面試預判包-OnePager-A4.pdf`.
`cv/` is gitignored — never commit. The scripts never touch the network.

**Principles** — the same SoT as /interview-prep: candidate facts only from cited bullets, the submitted CV and CONF;
company facts only from `02_company.json` with their source id (查核日 = its `researched` date); interviewer facts only
public and professional, each with a URL. Missing → `TODO candidate:` or 未查, never a guess.

## Steps
| # | Step | Owner | Output |
|---|---|---|---|
| 0 | Resolve the application; prerequisites | Opus | `$D`, JD code |
| 1 | Invite → `$PK init` | Opus + script | `$P/invite.json` |
| 2 | `$PK context --jd <Co> [--round R]` | script | context (cap 19,500 chars) |
| 3 | Write `pack.json` per `$SCHEMA` | Opus | `$P/pack.json` |
| 4 | `$PK check --jd <Co>` → fix until `RESULT: OK` | script | — |
| 5 | `$PK build --jd <Co>` + `$PK preview --jd <Co>`; look at the PNGs and the PDF | script + Opus | `.pptx`, `.pdf`, `pack.md`, `preview/` |
| 6 | Report | Opus | ≤ 12 lines |

**0 · Resolve** — `$DB status` gives the JD code and `$D`. Needs `03_cv.md` (no row → stop: run /tailor-cv or /apply
first). Strongly wanted: `10_interview.json` (missing → offer /interview-prep first; without it motivation.original is
`none` and the trees have no prepared answers) and `02_company.json` (missing → offer /company-research; without it
company_intel says 未查).

**1 · Invite** — from the pasted mail / calendar text or the user's answers, extract: date + time and the company's
time zone (IANA, e.g. `Europe/Berlin`; the candidate's zone defaults to `Asia/Taipei` — set `--candidate-tz Europe/Berlin`
once the candidate lives in Germany), round (`hr-screen | hiring-manager | technical | system-design | panel | final`),
round number if stated, duration, format, language, interviewer name + title (+ profile URL) if given, what the
recruiter said to expect, one verbatim line worth quoting, the full process if stated. Ask only for date/time/round
when missing. Then
`$PK init --jd <Co> --round R --when "YYYY-MM-DD HH:MM" --tz Europe/Berlin [--duration 45] [--format …] [--language English]
[--interviewer-name … --interviewer-title … --interviewer-url …] [--expect "…"] [--quote "…"] [--process "…" …]
[--raw-file <scratchpad>/invite.txt] [--test]`. No `--process` → `02_company.json` interview_process is used and marked so.

**Interviewer intel (optional, before step 3)** — only when the invite names the interviewer: look up public
professional sources (LinkedIn headline, company blog, GitHub, conference talks) and keep each fact with its URL for
`interviewer.facts`. Nothing private (family, age, address, private social accounts), nothing inferred. If the search
finds nothing verifiable, `facts` stays empty and the `note` says so.

**2–3 · Context → write** — read ONLY the context output and `$SCHEMA` (the template examples define structure and
tone; never copy their content). Write `$P/pack.json` in one pass: 繁中 narrative, English questions/quotes/keywords;
weight the modules by the round (`$SCHEMA` → Round-aware); reported questions (R#) that fit the round first;
motivation ✗/✓ only when the on-file answer names another company or city, otherwise ✓ + tightened; numbers only
from evidence; no coaching clichés that are not grounded.

**4 · Check** — `$PK check` (exit 1 on error): schema and per-field width budgets (each field must fit its slide box);
round matches the invite and `cover.round_line` names it; bullet codes exist; every `src` is a 02_company.json source
id (a URL warns: unverifiable); **truth**: every number-like token (digits, %, ×, €, k/m/b; ranges expand) on the
candidate side is in the cited bullets/cards, `03_cv.md` or a cited CONF item (CONF-only warns), JD/company figures pass
only in a clause without a candidate reference and with the `src` cited; company_intel numbers must be in the cited
sources' facts; motivation.original is verbatim from `10_interview#N` / the cover letter, or `none`; another city in it
without `conflict: true` is an error; interviewer facts need a URL, no private data, and must be empty when the invite
has no name; round rules (hr-screen: salary + start/notice in logistics and a why-question; technical / system-design:
≥ 2 situational questions on design/trade-offs/debugging/coding; hiring-manager: deliverables, asks on success/90 days;
panel/final: warnings); reported questions fitting the round but unpractised warn; `TODO candidate:` items are listed.

**5 · Build** — `$PK build` re-runs the check (refuses on errors unless `--force`), writes `pack.md` and `render.json`,
then `build_pack.sh render` (Windows venv: python-pptx + Playwright) draws `面試預判包-<Co>-<Role>.pptx` (14 slides,
cream/terracotta template look; boxes shrink their font when the estimate says it would overflow — any `OVERFLOW` line
means shorten that field) and `面試預判包-<Co>-OnePager-A4.pdf` (re-rendered at smaller scale until it is exactly one
page). `$PK preview` renders every slide to `$P/preview/slide-NN.png` through LibreOffice: read 2–3 dense slides
(questions, fears, one-pager) and the PDF before reporting.

**6 · Report** — round + time line, paths of the PPTX/PDF/pack.md, check result, the `TODO candidate:` list (things
only the candidate can fill: baselines, personal reasons, salary), what is unknown (interviewer, process), and the next
step: practise with `/interview-prep` mock mode (`--stage hr|hm|tech` matching the round).

## Rules
- One pack per round dir; re-running `build` overwrites that round's outputs. A rescheduled interview → `init --force`.
- Test invites (`--test`) are marked TEST on the cover, the one-pager header and the footer.
- `$PK selftest` runs the schema/truth/round cases and a tiny build (both files, PDF = 1 page) under `cv/tmp/`.
- The morning run links `$D/11_pack/*/面試預判包-*-OnePager-A4.pdf` for an interview when present, else suggests
  `/interview-pack <Co>`.
