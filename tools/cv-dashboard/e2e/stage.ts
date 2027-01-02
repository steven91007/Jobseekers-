// The stage for the UI check: the real dashboard server with invented applications, a fake Google Sheet, a fake Gmail, a fake
// Claude, local application forms and a headless apply browser of its own. Nothing of the candidate is read, nothing leaves
// this machine. `npx tsx e2e/stage.ts` prints one JSON line when it is ready and ends with Ctrl+C.
import { execFileSync, spawn } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { FORM } from "../test/fixtures/form-page.js";
import { makeRepo, type FakeApp } from "./repo.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const dash = path.resolve(here, "..");
const root = mkdtempSync(path.join(tmpdir(), "cvd-stage-"));
const at = (...p: string[]) => path.join(root, ...p);
const freePort = () =>
  new Promise<number>((ok) => {
    const s = createServer().listen(0, "127.0.0.1", () => {
      const p = (s.address() as AddressInfo).port;
      s.close(() => ok(p));
    });
  });
const listen = async (s: http.Server) => {
  await new Promise<void>((r) => s.listen(0, "127.0.0.1", r));
  return `http://127.0.0.1:${(s.address() as AddressInfo).port}`;
};

// ---- the companies' forms: a real submit is counted here
const posts: string[] = [];
const site = http.createServer((req, res) => {
  const company = req.url!.split("/")[1];
  if (req.method === "POST") posts.push(company);
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  if (req.url === "/posts") return void res.end(JSON.stringify(posts));
  res.end(req.method === "POST" ? "<h1>Thank you for applying</h1><p>Your application has been received.</p>" : FORM.replace('action="/sent"', `action="/${company}/sent"`).replace("About the job", `${company}: about the job`));
});
const mails: string[] = [];
const gmail = http.createServer(async (req, res) => {
  let b = "";
  for await (const c of req) b += c;
  if (req.url === "/sent") return void res.end(JSON.stringify(mails));
  if (req.method === "GET") return void res.end("{}");
  mails.push(/^To: (.*)$/m.exec(Buffer.from(JSON.parse(b).raw, "base64url").toString())?.[1] ?? "?");
  res.end(JSON.stringify({ id: `m${mails.length}` }));
});

const FAKE_CLAUDE = `#!/usr/bin/env node
const a = process.argv.slice(2), p = a[a.indexOf("-p") + 1] ?? "", all = a.join(" ");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const tool = (t) => console.log(JSON.stringify({ type: "user", message: { content: [{ type: "tool_result", content: t }] } }));
const end = (o) => console.log(JSON.stringify({ type: "result", is_error: false, total_cost_usd: 0, structured_output: o }));
const no = { claim: "no", quote: "", url: "" }, yes = (quote) => ({ claim: "yes", quote, url: "https://team.example/people" });
const person = (o) => ({ linkedin: "", location: "Berlin", role: "manager", named_manager: no, leads_team: no, works_there: no, level_fits: no, same_place: no, recent: no, ...o });
await wait(Number(process.env.STAGE_AI_MS ?? 1500));
if (p.includes("<questions>")) {
  const qs = JSON.parse(p.match(/<questions>([\\s\\S]*?)<\\/questions>/)[1]);
  end({ answers: qs.map((q) => ({ n: q.n, answer: q.question.startsWith("Are you authorized") ? ["Yes"] : [], why: "要你自己決定" })) });
} else if (all.includes("person_search")) {
  tool("Anna Muster, Head of AI, leads the AI platform team in Berlin since 2026. Rita Recruit, Talent Partner for engineering.");
  end({ note: "", people: [person({ name: "Rita Recruit", title: "Talent Partner", role: "recruiter", works_there: yes("Rita Recruit, Talent Partner") }),
    person({ name: "Anna Muster", title: "Head of AI", leads_team: { ...yes("leads the AI platform team"), claim: "exact" }, works_there: yes("Anna Muster, Head of AI"), same_place: yes("platform team in Berlin") })] });
} else if (all.includes("--allowedTools=WebSearch,WebFetch")) {
  tool("Address format: jane_doe@team.example is how they write addresses.");
  end({ address: "", domain: "team.example", format: "first_last", format_quote: "jane_doe@team.example is how they write addresses" });
} else end({ subject: "AI Engineer application", body: "Dear Anna Muster,\\n\\nI build retrieval and agent systems in Python, used by 3 teams. My CV is attached.\\n\\nBest regards\\nAlex Doe" });
`;

const NAMES: [string, string, string, string, string, number][] = [
  ["Vitrine Media", "AI Engineer", "Paris", "France", "法國", 7],
  ["Beispiel AI", "AI Engineer", "Berlin", "Germany", "德國", 9],
  ["Muster Robotics", "Machine Learning Engineer (Python, Robotics Platform)", "Munich", "Germany", "德國", 8],
  ["Voorbeeld Health", "AI Agent Engineer", "Amsterdam", "Netherlands", "荷蘭", 8],
  ["Sample Bank", "Python Backend Engineer", "Dublin", "Ireland", "愛爾蘭", 7],
  ["Demo Mobility", "AI Platform Engineer", "Hamburg", "Germany", "德國", 7],
  ["Exempel Cloud", "Senior AI Engineer", "London", "United Kingdom", "英國", 8],
  ["Probe Energy", "LLM Engineer", "Cologne", "Germany", "德國", 7],
  ["Fiktiv Logistics", "AI Automation Engineer", "Rotterdam", "Netherlands", "荷蘭", 9],
  ["Attrappe Games", "AI Engineer, Tools", "Berlin", "Germany", "德國", 7],
];

async function main(): Promise<void> {
  const forms = await listen(site), mailbox = await listen(gmail);
  const [port, cdp] = [await freePort(), await freePort()];
  const apps: FakeApp[] = NAMES.map(([company, title, city, country, zh, score], i) => {
    const jd = company.replace(/\W/g, "");
    return { jd, company, title, city, country, zh, score, url: i ? `${forms}/${jd.toLowerCase()}/jobs/${i + 1}` : "https://www.linkedin.com/jobs/view/1" };
  });
  const dirOf = makeRepo(root, apps);

  const store = at("store"), data = at("data"), sheetCfg = at("sheet.json"), claude = at("fake-claude.mjs");
  for (const d of [store, data]) mkdirSync(d);
  writeFileSync(claude, FAKE_CLAUDE);
  chmodSync(claude, 0o755);
  writeFileSync(path.join(store, "profile.json"), JSON.stringify({ profile: { firstName: "Alex", lastName: "Doe", email: "alex@example.com", phone: "+49 30 1234567", linkedInUrl: "https://linkedin.example/alex", location: { city: "", country: "Germany" } } }));
  writeFileSync(path.join(store, "answers.json"), JSON.stringify({ answers: {} }));
  writeFileSync(at("forms.json"), JSON.stringify({ checked: new Date().toISOString().slice(0, 16), items: [] }));

  // fills of before: one waits for a login, one was filled but its tab is gone
  const before = (jd: string, s: object) => {
    mkdirSync(path.join(data, "apply", jd), { recursive: true });
    const t = new Date(Date.now() - 3 * 3_600_000).toISOString();
    writeFileSync(path.join(data, "apply", jd, "status.json"), JSON.stringify({ reachedReview: false, submitted: false, pendingCount: null, url: apps.find((a) => a.jd === jd)!.url, startedAt: t, finishedAt: t, ...s }));
  };
  before("FiktivLogistics", { state: "blocked_login", blocker: "網站要先登入才能填表" });
  before("AttrappeGames", { state: "filled_awaiting_confirm", reachedReview: true, requiredBlank: 1, targetId: "gone" });

  const sheetProc = spawn("python3", [path.join(dash, "../pipeline/fake_sheets/server.py"), "--port", "0"], { stdio: ["ignore", "pipe", "inherit"] });
  const line = await new Promise<string>((ok) => createInterface({ input: sheetProc.stdout! }).once("line", ok));
  const sheet = `http://127.0.0.1:${line.split(" ")[1]}`;
  const call = async (action: string, extra: object = {}) => {
    const r = (await (await fetch(`${sheet}/`, { method: "POST", body: JSON.stringify({ action, ...extra }) })).json()) as { ok: boolean; error?: string };
    if (!r.ok) throw new Error(`fake sheet: ${r.error}`);
  };
  writeFileSync(sheetCfg, JSON.stringify({ api_base: sheet, access_token: "fake-token", sheet_url: "https://docs.google.com/spreadsheets/d/FAKE/edit" }));
  await call("setup_pipeline");
  const today = new Date().toLocaleDateString("sv-SE");
  await call("pipeline_append", { rows: [
    { company: "Nieuw Labs", title: "AI Engineer", url: "https://jobs.example/new-1", type: "AI agent", city: "Utrecht", country: "荷蘭", mode: "hybrid", score: 8, reasons: ["Agent 經驗"], date: today },
  ] });
  await call("submissions_append", { rows: apps.map((a) => ({ company: a.company, title: a.title, url: a.url, type: "AI agent", source: "每日", city: a.city, country: a.zh, mode: "hybrid", score: a.score, ats: 80 + a.score, app_dir: dirOf(a), cv: "CV", cv_label: "CV" })) });

  // only what the server needs: no key, no live switch, no real Sheet, store or browser of the candidate
  const env: NodeJS.ProcessEnv = Object.fromEntries(["HOME", "PATH", "TMPDIR", "LANG", "USER"].filter((k) => process.env[k]).map((k) => [k, process.env[k]]));
  Object.assign(env, {
    NODE_ENV: "production", NODE_OPTIONS: "--disable-warning=ExperimentalWarning", CV_REPO_ROOT: root, CV_DASHBOARD_DATA: data, CV_DASHBOARD_PORT: String(port),
    CV_DASHBOARD_ORIGINS: `http://127.0.0.1:${port}`, CV_DASHBOARD_DIST: process.env.CV_DASHBOARD_DIST ?? path.join(dash, "dist"),
    CLAUDE_BIN: claude, AI_JOB_TRACKER_SHEET_CONFIG: sheetCfg, TRACKER_DB: at("tracker.db"), HM_GMAIL_API: `${mailbox}/messages`, HM_SENT_DB: at("sent.sqlite"),
    APPLY_CDP_PORT: String(cdp), APPLY_HEADLESS: "1", APPLY_BROWSER_DIR: at("profile"), JOB_APPLY_STORE: store, JOB_APPLY_PLUGIN_ROOT: "",
    GREENHOUSE_TEST_ORIGIN: forms, POSTING_CHECK: path.join(dash, "test/fixtures/fake-posting.py"), FORM_MEMORY_FILE: at("memory.json"),
    FORM_MAIL_FILE: at("forms.json"), COVER_LETTERS_DIR: at("letters"), PHD_REPORTS_DIR: "", PIPELINE_SHOW_SINCE: today,
  });
  execFileSync("bash", [path.join(dash, "scripts/apply-browser.sh")], { env });
  const server = spawn(process.execPath, ["--import", "tsx", path.join(dash, "server/index.ts")], { cwd: dash, env, stdio: ["ignore", "ignore", "inherit"] });
  const url = `http://127.0.0.1:${port}`;

  let ending = false;
  const stop = async (code = 0) => {
    if (ending) return;
    ending = true;
    const v = (await fetch(`http://127.0.0.1:${cdp}/json/version`).then((r) => r.json(), () => null)) as { webSocketDebuggerUrl: string } | null;
    if (v) {
      const ws = new WebSocket(v.webSocketDebuggerUrl);
      await new Promise((r) => (ws.onopen = r));
      ws.send(JSON.stringify({ id: 1, method: "Browser.close" }));
      await new Promise((r) => setTimeout(r, 800));
    }
    server.kill();
    sheetProc.kill();
    rmSync(root, { recursive: true, force: true, maxRetries: 5 });
    process.exit(code);
  };
  for (const s of ["SIGINT", "SIGTERM"] as const) process.on(s, () => void stop());
  process.stdin.on("end", () => void stop()).resume(); // the check that started it is gone
  server.on("exit", () => void stop(1));

  for (let i = 0; ; i++) {
    if (await fetch(`${url}/api/apply/fills`).then((r) => r.ok, () => false)) break;
    if (i > 60) return void stop(1);
    await new Promise((r) => setTimeout(r, 250));
  }
  console.log(JSON.stringify({ url, forms, mailbox, sheet, root, cdp }));
}
main().catch((e) => {
  console.error(e);
  rmSync(root, { recursive: true, force: true });
  process.exit(1);
});
