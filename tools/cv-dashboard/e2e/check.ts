// `npm run ui:check`: build the page into a folder of its own, start the stage, run a flow's final_script.py on it and keep the
// pictures and the log in data/e2e/<flow>/final_runs/run_<n>. The live dashboard and its dist are never touched.
import { execFileSync, spawn } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readdirSync } from "node:fs";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { findChromium } from "../test/chromium.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const dash = path.resolve(here, "..");
const flow = process.argv[2]?.startsWith("--") || !process.argv[2] ? "apply-flow" : process.argv[2];
const extra = process.argv.slice(2).filter((a, i) => i > 0 || a.startsWith("--"));
if (!existsSync(path.join(here, flow, "final_script.py"))) throw new Error(`no flow ${flow} in e2e/`);

const dist = path.join(dash, "data/e2e/dist");
execFileSync("npx", ["vite", "build", "--outDir", dist, "--emptyOutDir"], { cwd: dash, stdio: ["ignore", "ignore", "inherit"] });
const runs = path.join(dash, "data/e2e", flow, "final_runs");
mkdirSync(runs, { recursive: true });
const n = Math.max(0, ...readdirSync(runs).map((d) => Number(/^run_(\d+)$/.exec(d)?.[1] ?? 0))) + 1;
const out = path.join(runs, `run_${n}`);
mkdirSync(out);
for (const f of ["final_script.py", "plan.md"]) copyFileSync(path.join(here, flow, f), path.join(out, f));

const stage = spawn(process.execPath, ["--disable-warning=ExperimentalWarning", "--import", "tsx", path.join(here, "stage.ts")], { cwd: dash, env: { ...process.env, CV_DASHBOARD_DIST: dist }, stdio: ["pipe", "pipe", "inherit"] });
const gone = new Promise<never>((_, no) => stage.once("exit", (c) => no(new Error(`the stage ended (${c})`))));
gone.catch(() => undefined);
const at = JSON.parse(await Promise.race([new Promise<string>((ok) => createInterface({ input: stage.stdout! }).once("line", ok)), gone])) as Record<string, string>;
const code = await new Promise<number>((ok) => {
  const args = ["run", "--no-project", "--with", "playwright", "python", path.join(out, "final_script.py"), "--url", at.url, "--forms", at.forms, "--mailbox", at.mailbox, "--chromium", findChromium() ?? "", ...extra];
  const c = spawn("uv", args, { cwd: out, stdio: "inherit" });
  c.on("error", (e) => (console.error(`uv: ${e.message}`), ok(1)));
  c.on("close", (x) => ok(x ?? 1));
});
stage.stdin!.end(); // the stage cleans up and ends
await gone.catch(() => undefined);
console.log(`\n${code ? "FAILED" : "passed"} · pictures and log: ${path.relative(process.cwd(), out)}`);
process.exit(code);
