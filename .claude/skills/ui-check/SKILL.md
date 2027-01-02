---
name: ui-check
description: Check the CV dashboard's page by clicking through it in a browser (CUAWright style - plan, script, screenshots) and let Codex review the user experience from the pictures. Runs on invented data with a fake Sheet, a fake Gmail and local forms; nothing real is filled, sent or mailed. Use after every change to tools/cv-dashboard/src, server/form.ts, server/greenhouse.ts, server/apply.ts or server/fills.ts, and when the user says "ui check", "測試頁面", "檢查介面", "review UI".
---

# UI check of the dashboard

Part of the development loop: no change of the page is finished, committed or deployed before this passes.

```bash
cd tools/cv-dashboard
npm run typecheck
npm test                 # or the test files of what changed
npm run ui:check         # about a minute; pictures in data/e2e/apply-flow/final_runs/run_<n>/
npm run ui:review        # Codex reads the newest pictures → ux_review.md beside them
```

1. **Plan first.** `e2e/<flow>/plan.md` lists the critical points. New behaviour = a new point there and an assert plus a
   screenshot (`note(...)`) in `e2e/<flow>/final_script.py`. A found bug gets a point too, so that it cannot come back.
2. **Run** `ui:check`. It builds into `data/e2e/dist`, never into `dist` (the live server serves that at once).
3. **Open every screenshot** (Read) and tick its critical point only when the picture shows it. A green assert is not enough:
   text on top of other text, a wrong word or a confusing order passes every assert.
4. **Review** with `ui:review` when the look or the flow changed. Check each finding against the code. Take what makes the next
   step clearer or an action safer; leave out what goes against what the user asked for, and say so in the report.
5. Fix, run again, then deploy (`tools/pipeline/README.md`, only when no run is active).

Another page or flow: a new folder in `e2e/` with the same two files, then `npm run ui:check -- <flow>` and
`npm run ui:review -- <flow>`. To explore a page before writing the script use the `cuawright-web` skill (project plugin
`cuawright@cuawright`) against the stage: `npm run ui:stage` prints its addresses and runs until Ctrl+C.

Never point a script at the real dashboard (port 5174) or the real apply browser (port 9223): a click there is real.
