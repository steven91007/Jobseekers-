# pack.json — schema, budgets and writing rules (/interview-pack step 3)

The writer (Opus) reads **only** `pack.py context` output and this file, then writes `$P/pack.json`
(`$P` = `$D/11_pack/<round>/`). Budgets are width units (one CJK character = 1, one ASCII character = 0.55);
`pack.py check` fails any field over its budget, because the field must fit its PPTX box.

## Evidence keys (allowed on every object marked ✚)
`bullets` (library codes: `VI1`), `conf` (`CONF-ap1`), `src` (02_company.json source ids `S3`, or a URL).
Evidence is inherited by nested objects. Every number on the candidate side must appear with the same unit in a cited
bullet (body, metric, its card context), the submitted `03_cv.md`, or a cited CONF item (CONF-only numbers warn).
A company or JD number passes only in a clause with no candidate reference (我/你/I/my/we/our; 你們 = the company is
fine) and only if the block cites the `src` holding it. `company_intel` numbers must be in the cited sources' facts.
Structure numbers are free where they are structure: 30/90/180 in deliverables, 60 (秒自介), 30 (秒答案), 10 (分鐘).

## Schema
```
jd, round                          JD code; the invite's round (hr-screen | hiring-manager | technical | system-design | panel | final)
cover ✚        team_city 46 · round_line 66 (must name the round's 中文 label, e.g. 用人主管) · process_line 76
               · quote 84 (the invite's verbatim line if given; else a ✦ framing of the round, never a fake quote)
game_plan[3] ✚ head 24 · why 120         three 作戰判斷: company situation (with src) ↔ the candidate's story (with bullets)
game_plan_takeaway 46
metrics        A..E ✚ {kpis[2-3] 36 each, how 92}   A Business Impact · B Adoption & Usage · C Quality & Reliability ·
               D Cost Efficiency · E Enablement & Scale; `how` = how to mention it from the candidate's evidence
               hidden[2] ✚ {head 16, text 120}      兩個隱形考核 · takeaway 46
deliverables   "30"/"90"/"180" ✚ {items[2-3] 56 each, hook 72}  hook = a sentence tying it to evidence · takeaway 56
questions      behavioural[2] ✚ {q 56, tag 16?, flow 130, keywords[3-5] 30, followups[2] {q 34, a 80}, reported "R2"?}
               behavioural_takeaway 56
               situational[3] ✚ {q 50, framework 92, keywords[2-4] 30, followup {q 34, a 80}, reported?}
               situational_takeaway 56
               motivation ✚ {original {from, text 160, conflict bool, why 90}, corrected[3] 72, logistics 80}
               asks[3] 46
fears          english ✚ {mindset 140, intro_60s 270 (English), rescue[2-3] {when 18, phrases[1-2] 70}}
               conflict ✚ {advice 46, candidates[1-2] 66, skeleton 66, closer 60}
               abroad ✚ {reframe 46, quote 170 (English), visa 110 (English)}
               senior ✚ {answer 230 (English), pillars[3] ✚ {name 22, evidence 72}, takeaway 56}
interviewer    {name 40, title 60, facts[0-4] {text 84, url}, meaning[3] 84, note 70}
company_intel[3] ✚ {label 10, text 96}  (src required)        company_takeaway 64
onepager ✚     positioning 150 (English) · metrics[3] 44 · hooks[3] 44 · keywords[5] 30 ·
               quick_questions[6] ✚ {q 26, a 96} · must_say[3] 64 · checklist[2-4] 40
```
The deck draws the time line, company, role, 查核日 and source names itself (from invite.json and 02_company.json).

## Writing rules
- 繁體中文 narrative, English for interview questions, quotes, keywords and anything the candidate will say aloud.
  Address the candidate as 你; the company as 你們 / the company name.
- **Round-aware.** The context's "this round weights" line decides the emphasis: hr-screen → motivation, logistics
  (salary, notice, start, visa, location) and communication; hiring-manager → impact, first 30/90/180 days, judgment,
  success criteria in the asks; technical → situational questions on design, trade-offs, debugging, coding;
  system-design → design questions with requirements, scaling, failure modes; panel → one consistent story for
  several audiences; final → values, conflict, seniority, why this company and city. `check` enforces the minimum.
- **Reported questions** (`reported R#` in the context) fitting this round go first as behavioural/situational items
  with `reported: "R#"`; they are never evidence.
- **Motivation.** `original.from` = `10_interview#N` (a motivation/intro item), `cover_letter`, or `none`.
  `original.text` is a verbatim excerpt (`…` may join pieces). ✗/✓: set `conflict: true` only when the on-file answer
  names another company or city than this job (then `why` says what is wrong); otherwise `conflict: false`, the deck
  shows it as ✓ and `corrected` tightens it. A reason the library does not hold is `TODO candidate: …`, never invented.
- **Numbers** only from the evidence above. Plans (deliverables) carry no invented targets ("快 50%", "2–3 個團隊").
  A metric whose baseline is unknown says so (`baseline TODO candidate`).
- **Gaps** from the context's Gaps list are said plainly ("沒做過，直說") with the adjacent work and a learning plan.
- **Interviewer.** No name in the invite → `name ""`, `facts []`, `note` says 面試官未知, `meaning` = what this role
  (HR / HM / engineer / panel) usually probes. With a name: only public, professional facts (LinkedIn headline, company
  blog, GitHub, talks), each with its URL; nothing private, nothing inferred; `note` says what could not be verified.
- **Company intel**: three items (e.g. 財務 / AI 布局 / product or 軟體平台), each a sourced fact from the context with
  `src`; missing area → say 未查 in the text rather than fill it. `company_takeaway` = the one fact worth citing aloud.
- No coaching clichés without evidence behind them; every takeaway should be usable in the room.
- MaterialCheck: only phase 1 is in production; phases 2–3 are the plan (CONF-an). Cloud = API consumer only.
