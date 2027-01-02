// Greenhouse forms filled by the program: which answers it gives by itself, and one whole fill through the API in a real
// Chromium (own profile and port) on a local copy of the form's shape. Nothing may be submitted.
import { execFileSync } from "node:child_process";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import { tmpdir } from "node:os";
import path from "node:path";
import type { AddressInfo } from "node:net";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import type { FormMemory } from "../shared/form";
import type { ApplyField, ClaudeRun } from "../shared/types";
import type { Facts } from "../server/greenhouse";
import type { RawField } from "../server/form";
import { findChromium } from "./chromium";
import { FORM } from "./fixtures/form-page";

const dataDir = mkdtempSync(path.join(tmpdir(), "cvd-gh-"));
const PORT = 10800 + Math.floor(Math.random() * 400);
const store = path.join(dataDir, "store");
const seen = path.join(dataDir, "seen.txt");
const fakeLlm = path.join(dataDir, "fake-llm.mjs");
writeFileSync(fakeLlm, `#!/usr/bin/env node
import { appendFileSync } from "node:fs";
const a = process.argv, p = a[a.indexOf("-p") + 1];
if (!p.includes("<questions>")) { appendFileSync(${JSON.stringify(seen)}, "AI RUN " + p.slice(0, 300)); process.exit(0); }
appendFileSync(${JSON.stringify(seen)}, p);
const qs = JSON.parse(p.match(/<questions>([\\s\\S]*?)<\\/questions>/)[1]);
console.log(JSON.stringify({ is_error: false, total_cost_usd: 0.04, structured_output: { answers: qs.map((q) => ({ n: q.n, answer: q.question.startsWith("Are you authorized") ? ["Yes"] : [], why: "你要自己決定" })) } }));
`);
chmodSync(fakeLlm, 0o755);
mkdirSync(store);
writeFileSync(path.join(store, "profile.json"), JSON.stringify({ profile: { firstName: "Alex", lastName: "Doe", email: "alex@example.com", phone: "+49 30 1234567", linkedInUrl: "https://linkedin.com/in/alex", githubUrl: "https://github.com/alex", portfolioUrl: "https://alex.example", location: { city: "", country: "Germany" } } }));
writeFileSync(path.join(store, "answers.json"), JSON.stringify({ answers: { g: { question: "What gender do you identify as?", aliases: ["gender"], value: "Male", state: "sensitive" }, x: { question: "Old question?", value: "old", state: "draft" } } }));
Object.assign(process.env, {
  CV_DASHBOARD_DATA: dataDir, FORM_MEMORY_FILE: path.join(dataDir, "memory.json"), CLAUDE_BIN: fakeLlm, APPLY_CDP_PORT: String(PORT), APPLY_HEADLESS: "1",
  APPLY_BROWSER_DIR: path.join(dataDir, "profile"), JOB_APPLY_STORE: store, JOB_APPLY_PLUGIN_ROOT: "", COVER_LETTERS_DIR: path.join(dataDir, "letters"),
  POSTING_CHECK: path.resolve(__dirname, "fixtures/fake-posting.py"), CV_SHEET_PUSH: path.resolve(__dirname, "fixtures/fake-sheet-push.py"), FAKE_SHEET_OUT: path.join(dataDir, "sheet.jsonl"),
});
delete process.env.PIPELINE_SHEET_LIVE;

const field = (label: string, type: RawField["type"] = "text", options: string[] = [], required = true): RawField => ({ key: label, label, type, options, value: [], required });

describe("what the program answers by itself", async () => {
  const { choose, greenhouseUrl, knownAnswer, loadFacts } = await import("../server/greenhouse");
  const facts: Facts = loadFacts(store, "/nonexistent");
  const mem = (question: string, answer: string[], country = "Germany"): FormMemory => ({ id: "1", question, type: "select", options: [], answer, company: "A", country, at: "2026-01-01" });
  const ans = (f: RawField, m: FormMemory[] = []) => knownAnswer(f, facts, "Germany", m)?.answer ?? null;

  it("takes only Greenhouse's own form pages", () => {
    expect(greenhouseUrl("https://job-boards.eu.greenhouse.io/acme/jobs/123")).toBeTruthy();
    expect(greenhouseUrl("https://boards.greenhouse.io/acme/jobs/123?gh_src=x")).toBeTruthy();
    for (const u of ["https://job-boards.greenhouse.io/acme", "https://careers.acme.com/jobs/1?gh_jid=1", "https://job-boards.greenhouse.io.evil.com/acme/jobs/1", "https://jobs.lever.co/acme/1", "x"]) expect(greenhouseUrl(u)).toBeNull();
  });

  it("fixed fields, phone country, source, salary", () => {
    expect(ans(field("First Name"))).toEqual(["Alex"]);
    expect(ans(field("Preferred First Name"))).toEqual(["Alex"]);
    expect(ans(field("Preferred First Name", "text", [], false))).toBeNull();
    expect(ans(field("LinkedIn Profile"))).toEqual(["https://linkedin.com/in/alex"]);
    const codes = ["Austria +43", "Germany +49", "Taiwan +886", "France +33", "Spain +34", "Italy +39"];
    expect(ans(field("Country", "combobox", codes))).toEqual(["Germany +49"]);
    expect(ans(field("Country", "combobox", ["Germany", "France"]))).toBeNull();
    expect(ans(field("How did you hear about Acme?", "combobox", ["Friend", "Job board"]))).toEqual(["Job board"]);
    expect(ans(field("What are your salary expectations?"))).toEqual(["0"]);
    expect(ans(field("Expected salary", "select", ["40-50k", "50-60k", "60-70k"]))).toEqual(["50-60k"]);
    expect(ans(field("Is this range in line with your salary expectations?", "select", ["Yes", "No"]))).toBeNull();
  });

  it("stored answers need the same question; the candidate's own answers the same country too", () => {
    expect(ans(field("What gender do you identify as?", "combobox", ["Female", "Male"]))).toEqual(["Male"]);
    expect(ans(field("What gender does your manager have?", "combobox", ["Female", "Male"]))).toBeNull();
    expect(ans(field("Old question?"))).toBeNull(); // not confirmed
    const visa = field("Do you need sponsorship?", "combobox", ["Yes", "No"]);
    expect(ans(visa, [mem("Do you need sponsorship?", ["No"])])).toEqual(["No"]);
    expect(ans(visa, [mem("Do you need sponsorship?", ["No"], "Australia")])).toBeNull();
    expect(ans(visa, [mem("Do you need sponsorship?", ["Maybe"])])).toBeNull();
    expect(ans(visa)).toBeNull();
    expect(choose(["No, I do not", "Yes"], "No")).toBe("No, I do not");
    expect(choose(["No, never", "No, not now"], "No")).toBeNull();
    expect(choose(["Not a veteran", "Yes"], "No")).toBeNull();
  });
});

describe.skipIf(!findChromium())("one whole fill (local form, real Chromium)", () => {
  let base = "";
  let fx = "";
  let jd = "";
  let stop = () => undefined as void;
  const posts: string[] = [];
  const site = http.createServer((req, res) => {
    if (req.method === "POST") posts.push(req.url!);
    if (req.url === "/acme/jobs/404") return void res.writeHead(302, { location: "/acme?error=true" }).end();
    res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
    res.end(req.url === "/acme/jobs/1" ? FORM : "<h1>Jobs</h1>");
  });
  const fill = async (url: string): Promise<ClaudeRun> => {
    const r = await fetch(`${base}/api/applications/${jd}/apply`, { method: "POST", headers: { "content-type": "application/json", origin: "http://127.0.0.1:5173" }, body: JSON.stringify({ url, force: true }) });
    const b = await r.json();
    expect([r.status, b]).toMatchObject([202, {}]);
    await (await fetch(`${base}/api/claude/${b.runId}/stream`)).text();
    return (await fetch(`${base}/api/claude/${b.runId}`)).json();
  };
  const info = async () => (await fetch(`${base}/api/applications/${jd}/apply`)).json();
  const tabs = async () => ((await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()) as { id: string; type: string; url: string; webSocketDebuggerUrl: string }[]).filter((t) => t.type === "page");

  beforeAll(async () => {
    await new Promise<void>((r) => site.listen(0, "127.0.0.1", r));
    fx = `http://127.0.0.1:${(site.address() as AddressInfo).port}`;
    process.env.GREENHOUSE_TEST_ORIGIN = fx;
    const { createApp } = await import("../server/http");
    const { appDir, listApplicationRecs } = await import("../server/application");
    const { findPdf } = await import("../server/artifacts");
    jd = listApplicationRecs().find((r) => r.country === "Germany" && /^[\w-]+$/.test(r.jd) && findPdf(appDir(r)))!.jd;
    const { server } = createApp();
    await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
    base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
    execFileSync("bash", [path.resolve(__dirname, "../scripts/apply-browser.sh")], { env: process.env });
    stop = () => void server.close();
  }, 30_000);
  afterAll(async () => {
    const v = (await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json()) as { webSocketDebuggerUrl: string };
    const ws = new WebSocket(v.webSocketDebuggerUrl);
    await new Promise((r) => (ws.onopen = r));
    ws.send(JSON.stringify({ id: 1, method: "Browser.close" }));
    await new Promise((r) => setTimeout(r, 800));
    stop();
    site.close();
    rmSync(dataDir, { recursive: true, force: true });
  });

  it("fills in its own tab, asks the AI only about the rest, and stops before the submit button", async () => {
    const before = await tabs();
    const run = await fill(`${fx}/acme/jobs/1`);
    expect([run.status, run.costUsd]).toEqual(["succeeded", 0.04]);
    const i = await info();
    expect(i.status).toMatchObject({ state: "filled_awaiting_confirm", submitted: false, submitControl: { text: "Submit application" }, formType: "Greenhouse", requiredBlank: 2 });
    expect(i.canSubmit).toBe(true);
    const by = Object.fromEntries((i.fields as ApplyField[]).map((f) => [f.label, [f.value, f.source]]));
    expect(by).toMatchObject({
      "First Name": ["Alex", "profile"], Email: ["alex@example.com", "profile"], Country: ["Germany +49", "profile"], Phone: ["+49 30 1234567", "profile"],
      "Location (City)": ["", "blank"], "Cover Letter": ["", "blank"], Certificates: ["", "blank"],
      "Are you authorized to work in the country for which you are applying?": ["Yes", "ai"], "I identify my ethnicity as": ["", "blank"], "What gender do you identify as?": ["Male", "answers"],
    });
    expect(by["Resume/CV"][0]).toMatch(/\.pdf$/);
    expect(i.screenshots.map((s: { name: string }) => s.name)).toEqual(["step-01.png", "review.png"]);
    const asked = readFileSync(seen, "utf-8");
    expect(asked).toContain("ethnicity");
    for (const s of ["First Name", "gender", "Location"]) expect(asked.match(/<questions>[\s\S]*<\/questions>/)![0]).not.toContain(s);
    const after = await tabs();
    expect(after).toHaveLength(before.length + 1);
    expect(after.find((t) => t.id === i.status.targetId)?.url).toBe(`${fx}/acme/jobs/1`);
    expect(posts).toEqual([]);
  }, 60_000);

  it("the guard is in the page: a click on Submit asks first", async () => {
    const t = (await tabs()).find((x) => x.url.endsWith("/acme/jobs/1"))!;
    const ws = new WebSocket(t.webSocketDebuggerUrl);
    await new Promise((r) => (ws.onopen = r));
    const message = await new Promise<string>((ok) => {
      ws.onmessage = (m) => {
        const d = JSON.parse(String(m.data));
        if (d.method === "Page.javascriptDialogOpening") {
          ws.send(JSON.stringify({ id: 3, method: "Page.handleJavaScriptDialog", params: { accept: false } }));
          ok(d.params.message);
        }
      };
      ws.send(JSON.stringify({ id: 1, method: "Page.enable" }));
      ws.send(JSON.stringify({ id: 2, method: "Runtime.evaluate", params: { expression: `document.querySelector("button[type=submit]").click()` } }));
    });
    expect(message).toContain("Job-apply guard");
    await new Promise((r) => setTimeout(r, 500));
    ws.close();
    expect(posts).toEqual([]);
  }, 20_000);

  it("a posting that is gone is closed, an unknown page goes to the AI run", async () => {
    const n = (await tabs()).length;
    await fill(`${fx}/acme/jobs/404`);
    expect((await info()).status).toMatchObject({ state: "job_closed", submitted: false });
    expect(existsSync(seen) && readFileSync(seen, "utf-8")).not.toContain("AI RUN");
    await fill(`${fx}/acme/jobs/2`);
    expect(readFileSync(seen, "utf-8")).toContain("AI RUN Fill the job application form");
    expect((await tabs()).length).toBe(n); // no empty tabs left behind
    expect(posts).toEqual([]);
  }, 60_000);
});
