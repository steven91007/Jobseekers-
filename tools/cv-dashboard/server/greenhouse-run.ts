// One Greenhouse fill as a process of the run queue: node --import tsx greenhouse-run.ts <plan.json>
// Prints the run log in the same format as a headless Claude run. A form it does not know goes to the AI run.
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { type ApplyPlan, applyArgv, applyPrompt } from "./apply.js";
import { CLAUDE_BIN } from "./config.js";
import type { AppRec } from "./db.js";
import { NotThisForm, fillGreenhouse, loadFacts } from "./greenhouse.js";
import { llmSpent } from "./mock.js";

const { rec, appDir, plan } = JSON.parse(readFileSync(process.argv[2], "utf-8")) as { rec: AppRec; appDir: string; plan: ApplyPlan };
const t0 = Date.now();
const print = (o: unknown) => console.log(JSON.stringify(o));
const say = (text: string) => print({ type: "assistant", message: { content: [{ type: "text", text }] } });
try {
  const st = await fillGreenhouse(rec, appDir, plan, loadFacts(), say);
  print({
    type: "result", subtype: st.state === "failed" ? "error" : "success", is_error: st.state === "failed", num_turns: 1,
    result: st.state === "job_closed" ? String(st.blocker) : `填好 ${st.filledCount} 欄,空白 ${st.pendingCount} 欄(必填 ${st.requiredBlank}),沒有送出`,
    total_cost_usd: llmSpent.usd, duration_ms: Date.now() - t0,
  });
  process.exit(0);
} catch (e) {
  if (!(e instanceof NotThisForm)) throw e;
  say(`${e.message},改用 AI 填表`);
  const child = spawn(CLAUDE_BIN, applyArgv(applyPrompt(rec, plan), plan), { cwd: plan.outDir, stdio: ["ignore", "inherit", "inherit"] });
  child.on("close", (code) => process.exit(code ?? 1));
  child.on("error", (err) => { console.error(err.message); process.exit(1); });
}
