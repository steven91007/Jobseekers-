---
name: cover-letter
description: Write a cover letter (動機信) for one job from the candidate's .docx template — change only the job title, the experience paragraph (one CV project, naming the required JD concepts the CV lacks), the company/industry sentence and the destination country, build DOCX/PDF + keyword check, then Codex scores it (HR fit, personalisation, keyword complementarity, CV consistency) with one revision. Separate from /tailor-cv. Use when the user says "cover letter", "動機信", "motivation letter" or gives a JD for a letter.
---

# /cover-letter

Separate from `/tailor-cv`: own template, own scripts, own output folder. It may **read** a job's
`cv/applications/*/jd.md` as input, but never writes into `cv/applications/` and never edits the CV
library.

**Glossary** — `$TPL` `cv/template/cover_letter/CHIYI_HSU_COVER_LETTER.docx` · `$D`
`cv/cover_letters/<Country>/<YYYYMMDD>_<Co>_<Role>/` (same `<Country>` folder as the application) · `$LIB` `cv/profile/library_seed.json` (SoT; query via tailor-cv `library_db.py`, never the legacy `bullet_library.md`) · `$CONF`
`cv/profile/candidate_confirmations.md` · `$APP` the job's tailor-cv dir (`$DB status` → Dir, usually
`cv/applications/<…>/v3_cards/`; holds `01_jd.md`, `03_cv.md`, `07_job_keywords.json`) · `$PLAN`
`$D/letter_plan.json` · **Codex** = `Agent(subagent_type: "codex:codex-rescue")`,
prompt starts `--fresh`, review-only, no Notion. `cv/` is gitignored — never commit.

## The four slots (everything else stays word-for-word)
| Slot | Where in `$TPL` | Rule |
|---|---|---|
| `title` | header line, "dedicated … who", "As a/an … with" | JD title, strip "(m/w/d)"-style tags; article a/an is fixed by the script. Over ~32 chars the header wraps → use the shortest title the JD itself uses (e.g. HelloFresh "Marketing Automation Engineer") |
| `company_line` | replaces the paragraph-3 opening "Your international orientation and diverse team fascinate me, …" | one sentence, **≤ 190 characters** (the original is 133; the page has ~1–2 spare lines): name the company, its industry/product, one concrete fact from the JD or company page (the plan's `company_facts`), and why that draws the candidate. It must use a **business noun from the JD** (what the company sells/does, e.g. "payment orchestration", "real-estate marketplace", "decision platform") — not only a tech word. It must lead into the next sentence ("As a <title> with a multicultural background, I have worked closely with colleagues across …"). No new metrics, no claims beyond `$LIB`/`$CONF`. |
| `experience` | paragraph 2, "As you will see from my CV, …" | Written **from `$PLAN`** (step 1). Keep the opening "As you will see from my CV, I have six years of industry experience building and deploying production AI systems, with a focus on …". Focus list (4–5 items) = the plan's `letter_should_name` concepts first, in the JD's exact spelling (`write`), then the CV's top Skills nouns. Achievement sentence = **one project** from the plan's `cv_cards` (the CV's picked cards — same project name, users, scale as the CV), built from that card's bullets; name the remaining `letter_should_name` concepts there where that card's bullets prove them (`evidence_on_cv`). Facts only from `$LIB` / `$CONF` and this job's `03_cv.md`; ≤ 2 metrics, each already on the CV or CONF-confirmed; MaterialCheck is a POC (never "in production"). End with the ownership sentence. ≤ 620 chars (page room). Each JD term once — no stuffing. |
| `country` | "am relocating to <country>, and can start on March 1st, 2027" (Australia: "I am open to relocating to Australia", no date — CONF-av2, automatic; Abu Dhabi / Dubai: write `the United Arab Emirates`, same sentence, no date) and the paragraph-3 regions phrase: Germany → "Germany and Asia"; the Netherlands / United Kingdom / Ireland / Australia / the United Arab Emirates → "Germany, the Netherlands, and Asia" (CONF-ak1, automatic) | country of the job location (remote roles: the country the JD requires) . The visa sentence follows automatically (CONF-i3): Germany / the Netherlands / Ireland → "I do not need visa sponsorship."; United Kingdom / Australia → "I will need visa sponsorship."; the United Arab Emirates → no visa sentence (not confirmed by the candidate); any other country → build stops, ask the candidate. |

Outside the slots, the template's claims (lives in Taiwan, start date March 1st, 2027 — CONF-ba1, never repeat it in `experience`; none for Australia and the United Arab Emirates) are the candidate's wording — never change
them here; if Codex flags one, report it to the user.
The name line also carries, right-aligned (right tab stop), the hyperlinked labels "LinkedIn | GitHub |
Personal Website" (added to `$TPL` 2026-11-03, same URLs as the CV contact line); fixed template text, not a slot.

## Steps
| # | Step | Owner | Output |
|---|---|---|---|
| 0 | Setup: JD via URL / file / text, or an existing `cv/applications/*/jd.md` (read-only) | Opus | `$D/jd.md` |
| 1 | Plan (`build_letter.sh plan`) → title + country by rule; `company_line` + `experience`: Sonnet writes from `mw.py prompt --block letter`, Codex reviews once, Sonnet revises once (no Fable judge) | script + multi-writer | `$PLAN`, `$D/mw/letter/`, `$D/slots.json` |
| 2 | Build + layout QC + keyword check (`check-ats`) | script | `.docx`, `.pdf`, `layout.json`, `letter.txt`, `letter_check.md` |
| 3 | Score | Codex | `$D/review.md` |
| 4 | Revise slots once (only if REVISE) → step 2 | Opus | — |
| 5 | Report | Opus | `$D/summary.md` (≤ 15 lines) |

**1 · Plan → slots**
```bash
bash SKILL_DIR/scripts/build_letter.sh plan --jd <Co> --out <abs $D>/letter_plan.json   # [--dir <abs $APP>]
```
Reads `$APP/07_job_keywords.json`, `03_cv.md`, `01_jd.md` + `jd.md` and the experience DB (read-only). Per JD
concept: weight, claim, which terms are literally on the CV (same whole-word rule as the CV's ATS check),
evidence (bullets/Skills on the CV vs elsewhere), JD spelling. **`letter_should_name`** (≤ 4, ranked):
required concepts that are covered/SoT-supported but have no required term on the CV → align's `summary`
rows (proven only via a tool name) → covered concepts missing a required JD spelling → (filler) preferred /
keyword concepts. Also `cv_cards` (the CV's picked cards + bullet codes; `library_body: false` = the CV
predates a library edit — follow the CV's wording) and `company_facts`. No `07_job_keywords.json` (job never
ran /tailor-cv) → write one into `$D` per tailor-cv `references/ats_keywords.md` from `jd.md` and pass
`--keywords <abs $D>/07_job_keywords.json` to `plan` and `check-ats`; say so in the report.
A `letter_should_name` entry whose claim is `SoT-supported` needs wording the evidence proves (no metric);
if none of the card's bullets proves it, drop it rather than stretch. Unsure of a fact → list it for the
candidate, never guess.
Then `python3 .claude/skills/multi-writer/scripts/mw.py prompt --block letter --app <abs $APP> --letter <abs $D>
--out <abs $D>/mw/letter`, then **single writer + one review** (A/B test 2026-11-02, `cv/experiments/ab_20261102`:
4 jobs, blind Opus + Codex judges, multi-writer won 2/4, avg 49.1 vs 47.6 of 60 — "about the same", ~1/5 the cost):
1. Sonnet writer — `Agent(subagent_type: "general-purpose", model: "sonnet")`: *"Read ONLY `<abs $D>/mw/letter/prompt.md`,
   follow its task exactly, write only the 'Reply ONLY' JSON to `<abs $D>/mw/letter/out_sonnet_draft.md`."*
2. Codex review — `codex:codex-rescue`, `--fresh`, review-only: reads `prompt.md` + the draft; checks truth vs SoT,
   hard rules (exact opening, ≤ 190 / ≤ 620 chars, one sentence for `company_line`, ONE achievement sentence,
   4–5 focus items in plan order, each JD term once, MaterialCheck: only phase 1 live, never phases 2–3), JD fit, weakest
   HR/HM phrase; ≤ 5 fixes. Save as `<abs $D>/mw/letter/codex_review.md`.
3. The same Sonnet writer (SendMessage) revises ONCE → `<abs $D>/mw/letter/out_sonnet.md`. Truth beats style;
   invented product/customer names or figures not in `company_facts` are dropped, never reworded.
Copy the final slots into `slots.json`.

**2 · Build**
```bash
bash SKILL_DIR/scripts/build_letter.sh build --template <abs $TPL> --slots <abs $D>/slots.json \
  --out <abs $D>/CoverLetter_AmoHsu_<Co>.docx --pdf
bash SKILL_DIR/scripts/build_letter.sh check --pdf <abs $D>/CoverLetter_AmoHsu_<Co>.pdf --json <abs $D>/layout.json
```
```bash
bash SKILL_DIR/scripts/build_letter.sh check-ats --jd <Co> --letter <abs $D>/CoverLetter_AmoHsu_<Co>.docx \
  --txt-out <abs $D>/letter.txt --md <abs $D>/letter_check.md --json <abs $D>/letter_check.json
```
`WARN slot …` = a slot did not match the template (template changed?) → stop and tell the user.
Layout FAIL → shorten `company_line` (1 page, header title + e-mail on one line).
`check-ats` (advisory, exit 0): table per JD term (required first) · on CV · in letter · concept · claim, and
required/all coverage CV-only / letter-only / union; `FLAG over-claim?` (a gap / do-not-claim term in the
letter — fine only where it describes the company) and `FLAG stuffing?` (a JD term ≥ 3×). Expect the
letter to add the plan's `letter_should_name` terms; a missing one → reword the slot once, never stuff.

**3 · Score (Codex)** — read `jd.md`, `slots.json`, `letter.txt`, `letter_plan.json`, `letter_check.md`,
`$APP/03_cv.md`, `$LIB` (`cv/profile/library_seed.json`), `$CONF`.
- **Personalisation** 0–100: company + industry named correctly, concrete JD/company fact, reads as written for this job.
- **HR fit** 0–100: title match, motivation credibility, location/relocation clarity, tone, length.
- **Keyword complementarity** 0–100: does the letter add required JD concepts the CV lacks
  (`letter_check.md` letter-only, the plan's `letter_should_name`) in the JD's spelling, naturally —
  penalise stuffing (term lists without a verb, a term ≥ 3×, a term the evidence does not prove).
- **CV consistency** 0–100: the `experience` project is one of the CV's cards with the same facts (name,
  users, scale); no metric that is not on the CV or CONF-confirmed; MaterialCheck: only phase 1 live (CONF-an); no tool the
  SoT does not list; list conflicts (template text outside the slots: report only).
- **VERDICT** `READY` | `REVISE` + ≤ 3 edits, all inside the four slots.

Output ≤ 30 lines: `PERSONALISATION`, `HR`, `COMPLEMENTARITY`, `CONSISTENCY`, `VERDICT`, edits.

**4 · Revise** — apply in-slot edits that stay truthful; one round only, no second review; re-run step 2
(build + check + `check-ats`).
**5 · Report** — slots, scores, verdict, applied/rejected edits, consistency flags, required-term union
coverage CV → CV + letter (`letter_check.md`), concepts the letter names, paths. Reply 4–6 lines.

## Taiwan job: Chinese letter (candidate's rule 2026-11-09)
A job in Taiwan gets a Traditional Chinese letter instead of the English one (the English template's move-to-Germany +
visa sentence does not apply). `$D` = `cv/cover_letters/Taiwan/<same dir as the application>/`. Fact source = the job's
`03_cv_zh.md` (no Chinese CV yet → `03_cv.md`, translated faithfully). Reference letter:
`cv/cover_letters/Taiwan/<newest>/letter_zh.json`.
1. Sonnet writes `$D/letter_zh.json` — keys `name` `<cv/profile/name_zh.txt>(Amo Hsu)` · `title` (JD title, ≤ 22 Chinese / 30 Latin chars,
   header line) · `greeting` 招募負責人您好: · `p1` opener question + 以下簡單介紹我的經驗。 · `p2` 如履歷所示,我有 6 年業界經驗, +
   4–5 JD skills the CV proves + ONE CV card (same name/users/scale, ≤ 2 CV metrics), ≤ 230 chars · `p3` the employer as
   the JD describes it (agency job → the client, never the agency) + one JD fact + the Europe/Asia collaboration
   sentence, ≤ 190 chars · `p4` team player · no `p5` (no 我目前居住在台灣 / location sentence — candidate's rule 2026-11-11) · `p6` 感謝您撥冗閱讀,期待您的回覆。 · `closing`
   敬祝 順心\n`<cv/profile/name_zh.txt>(Amo Hsu)`. Truth: a skill listed only under 技術專長 is not a shipped project; "全程負責設計、上線、維護與異常處理"
   belongs to the FastAPI AI services card only.
   **No gaps in the letter** (candidate's rule 2026-11-24): never write what the candidate lacks, has not done or still
   has to learn — no 「…是我仍需補足的能力」, 「並持續學習 X」, 「我的背景並非 X」, 「我的經驗以 X 為主」, "I have not yet…",
   "eager to learn X". A JD skill the CV does not prove is simply left out (not disclaimed); the letter states only
   what the candidate has done. Codex must not ask for such a sentence; if it flags an over-claim, delete the claim.
2. Codex (review-only) checks truth vs the CV + wording (台灣科技業 tone, no 翻譯腔, no Mainland terms, not casual) →
   per-key fixes; apply them (2026-11-09: 7 → 9/10 naturalness, 3 over-claims caught on the first letter).
3. Build: `bash SKILL_DIR/scripts/build_letter.sh build-zh --template <abs $TPL> --letter <abs $D>/letter_zh.json
   --out <abs $D>/CoverLetter_AmoHsu_<Co>_ZH.docx --pdf --json <abs $D>/layout_zh.json` (full-width punctuation,
   Microsoft JhengHei, no hanging punctuation, spacer paragraphs dropped → one page). Layout FAIL → shorten p2/p3.
4. CV links (candidate's rule 2026-11-18): every Taiwan letter carries links to both CVs (Google Drive view links,
   `drive_upload.py --upload "<Company>" <CV pdf> <CV_ZH pdf>`; same file name → same link) as **visible URLs in
   the body** (candidate, same day: 「把連結秀出來在內文當中」): one paragraph right before 感謝您撥冗閱讀 /
   "I appreciate your consideration" — 中文履歷： ↵ <url> ↵ 英文履歷： ↵ <url> (English letter: "CV (English):" /
   "CV (Chinese):"), URLs without `?usp=drivesdk`, clickable. Layout FAIL on an English letter → drop the empty
   spacer paragraphs between body paragraphs. Either put
   `"cv_links": {"zh": <url>, "en": <url>}` into `letter_zh.json` before step 3, or add them to a built letter:
   `bash SKILL_DIR/scripts/build_letter.sh links --docx <abs letter .docx> --zh <url> --en <url> [--lang en] --pdf`.
   The daily pipeline does this itself (`letter_cv_links`, before the letter's Drive upload). Two jobs at one company
   with the same CV file names must use separate Drive folders, or one job's link shows the other job's CV.
