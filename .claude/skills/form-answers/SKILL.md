---
name: form-answers
description: Answer the questions on one job's application form, fast — the candidate pastes the questions (one per line or the raw form text), and this writes a ready-to-paste answer for each from the candidate profile, the experience library and that application's CV, marking what only the candidate can decide (salary figure, notice period, start date) instead of inventing it. Never opens, fills or submits a form; the candidate applies with their own tool and pastes the answers. Writes $D/08_form_answers.json + .md. Use when the user pastes application-form questions, says "表單問題", "幫我回答投遞問題", "form questions", "application questions", or the CV dashboard's 表單問答 button runs it.
---

# /form-answers — answers for an application form (no filling)

Since 2026-11-03 the candidate applies with an external tool and only needs the answers. This replaces
the dashboard's Auto apply fill run. **Never open, fill or submit a form.** Speed matters: one writer
(you), no multi-writer, no Codex, no judge. Typical run: 1–3 minutes.

## Input
- **Job**: a company name, an application dir under `cv/applications/` or a dashboard jd. Find `$D` =
  the newest `cv/applications/*_<Company>_*` dir that matches (if two roles at one company match and the
  questions do not say which, ask in chat; headless runs get `$D` in the prompt). No `$D` → answer from
  the profile and library only, and say so.
- **Questions**: pasted text. Split it into questions yourself — one per line, or the form's visible
  labels when the paste is raw page text. Keep each question's exact wording. Ignore pure contact
  fields (name, email, phone, address, CV upload) unless asked; list them under "skipped" in the .md.
- A word or character limit in the question ("max 500 characters", "in 100 words") overrides the default.

## Sources (read these, nothing else for facts)
0. `cv/profile/standing_answers.md` — the standing answers below.
1. `cv/profile/candidate_profile.md` — contact, visa, relocation, languages, salary rule, open TODOs.
2. `$D/03_cv.md` — the projects this application already shows (prefer them), `$D/01_jd.md` (or `jd.md`),
   `$D/02_company.md` if present (company facts for "why us").
3. `cv/profile/library_seed.json`, `cv/profile/candidate_confirmations.md`, and
   `python3 .claude/skills/tailor-cv/scripts/library_db.py cards | card <CODE> | bullet <CODE>`.

Truth rules (same as the CV): no metric, tool, employer, title or date that is not in those files.
MaterialCheck: only phase 1 is in production (CONF-an); never imply phases 2–3 shipped. No company
fact that is not in the JD or `02_company.md`.

## Standing answers (candidate-confirmed; use as is)
The table is in `cv/profile/standing_answers.md` (private, gitignored: personal answers such as visa, notice period,
start date and links). Read it first. File missing → those questions are `needs_you`; never guess them.

Salary: a dropdown or range → the middle option. A free field: **never invent a figure** — kind
`needs_you`, answer empty, note "填你的期望年薪(EUR 稅前)". Any profile fact still marked TODO is `needs_you` too;
when a later confirmation gives the fact, use it.
Anything else the sources cannot answer → `needs_you` with a one-line note on what is needed.

## Writing the free-text answers
- English unless the question is in German (then German, simple and correct; flag it in the note).
- Default ≤ 120 words; first sentence answers the question directly. No headers, no bullet lists unless
  the form clearly wants a list. Concrete: one project, what the candidate built, a confirmed number.
- "Why this company / role": one JD duty or product fact + the matching project from `$D/03_cv.md`.
- "Describe a project / production system": pick the project from `03_cv.md` whose bullets best match
  the question; give context → what the candidate did → result with the confirmed metric.
- Yes/no and choice questions: give the option text exactly, plus a short phrase only if the form has
  a text box for it.
- No banned CV words (passionate, leverage, spearheaded, cutting-edge, synergy, dynamic).

## Output
`$D/08_form_answers.json` (headless runs: the path given in the prompt):
```json
{"company": "...", "title": "...", "generatedAt": "<ISO>",
 "answers": [{"question": "<exact>", "answer": "<paste-ready text, or empty>",
              "kind": "standing" | "generated" | "needs_you",
              "words": <n>, "sources": ["MC1", "CONF-i3", "03_cv.md"], "note": "<short, Traditional Chinese, or empty>"}],
 "skipped": ["<contact/upload fields not answered>"]}
```
`$D/08_form_answers.md`: the same as a list — `### <question>` then the answer as plain text (easy to
copy), then `> 來源/備註`. Re-runs replace both files; keep earlier answers for questions not asked again
only if the prompt says "add".

In chat, reply in 繁體中文 with each question followed by its answer in a code block (one block per
answer, so it copies cleanly), `needs_you` items listed first under「需要你決定」, and the file path.
