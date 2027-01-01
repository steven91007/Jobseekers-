// The form questions on the web page: read with their options, answered into the real page, remembered, and filled by
// the AI step. Real Chromium (own profile and port) on local fixture forms shaped like Greenhouse, Lever and Ashby.
import { execFileSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import http from "node:http";
import { tmpdir } from "node:os";
import path from "node:path";
import type { AddressInfo } from "node:net";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import type { FormField, FormMemory, FormSuggestResult, FormView } from "../shared/form";
import { findChromium } from "./chromium";

const dataDir = mkdtempSync(path.join(tmpdir(), "cvd-form-"));
const PORT = 10300 + Math.floor(Math.random() * 400);
const memFile = path.join(dataDir, "form_memory.json");
const llmFile = path.join(dataDir, "llm.json");
const seenPrompt = path.join(dataDir, "prompt.txt");
const fakeLlm = path.join(dataDir, "fake-llm.mjs");
writeFileSync(fakeLlm, `#!/usr/bin/env node
import { readFileSync, writeFileSync } from "node:fs";
const a = process.argv; const p = a[a.indexOf("-p") + 1];
writeFileSync(${JSON.stringify(seenPrompt)}, a[a.indexOf("--system-prompt") + 1] + "\\n" + p);
const rules = JSON.parse(readFileSync(${JSON.stringify(llmFile)}, "utf-8"));
const qs = JSON.parse(p.match(/<questions>([\\s\\S]*?)<\\/questions>/)[1]);
const answers = qs.map((q) => { const r = rules.find((x) => q.question.startsWith(x.q)); return { n: q.n, answer: r ? r.a : [], why: r ? "以前回答過" : "你要自己決定" }; });
console.log(JSON.stringify({ is_error: false, structured_output: { answers } }));
`);
chmodSync(fakeLlm, 0o755);
Object.assign(process.env, {
  CV_DASHBOARD_DATA: dataDir, FORM_MEMORY_FILE: memFile, CLAUDE_BIN: fakeLlm, APPLY_CDP_PORT: String(PORT), APPLY_HEADLESS: "1",
  APPLY_BROWSER_DIR: path.join(dataDir, "profile"),
});

const combo = (id: string, label: string, options: string[]) => `
  <div class="field"><label id="${id}-l" for="${id}">${label}</label>
  <div class="select__control"><div class="select__single-value" id="${id}-v"></div>
  <input id="${id}" role="combobox" aria-expanded="false" aria-required="true" aria-labelledby="${id}-l" aria-controls="${id}-list" autocomplete="off"></div>
  <div id="${id}-menu"></div></div>
  <script>(() => { const i = document.getElementById("${id}"), m = document.getElementById("${id}-menu"), v = document.getElementById("${id}-v"), O = ${JSON.stringify(options)};
    const shut = () => { m.innerHTML = ""; i.setAttribute("aria-expanded", "false"); i.value = ""; };
    const draw = () => { m.innerHTML = '<div role="listbox" id="${id}-list">' + O.filter((o) => o.toLowerCase().includes(i.value.toLowerCase())).slice(0, 30).map((o) => '<div role="option">' + o + "</div>").join("") + "</div>"; i.setAttribute("aria-expanded", "true");
      for (const e of m.querySelectorAll("[role=option]")) e.onmousedown = (ev) => { if (!ev.isTrusted) return; v.textContent = e.textContent; setTimeout(shut); if ("${id}" === "visa") document.getElementById("extra").hidden = e.textContent !== "Yes"; }; };
    i.closest(".select__control").onmousedown = (ev) => { if (!ev.isTrusted) return; setTimeout(() => { i.focus(); i.getAttribute("aria-expanded") === "true" ? shut() : draw(); }, 60); };
    i.oninput = draw; i.onkeydown = (e) => e.key === "Escape" && shut(); })()</script>`;
const COUNTRIES = Array.from({ length: 80 }, (_, i) => `Land ${i}`).concat("Taiwan");
const FORM = `<!doctype html><meta charset="utf-8"><body><form method="post" action="/apply" style="width:600px">
  <label for="fn">First Name *</label><input id="fn" required value="Alex">
  ${combo("visa", "Will you now or in the future require sponsorship? *", ["Yes", "No"])}
  <div id="extra" hidden><label for="ex">Which visa do you need?</label><input id="ex"></div>
  ${combo("land", "Country of birth *", COUNTRIES)}
  <ul><li class="application-question"><div class="application-label">Are you bound by a non-compete agreement?<span>✱</span></div>
    <div class="application-field"><ul><li><label><input type="radio" name="cards[1]" value="a" required><span>Yes, I am</span></label></li><li><label><input type="radio" name="cards[1]" value="b"><span>No</span></label></li></ul></div></li>
  <li class="application-question"><div class="application-label">Which languages do you speak?</div>
    <div class="application-field"><label><input type="checkbox" name="lang" value="1">English</label><label><input type="checkbox" name="lang" value="2">German</label><label><input type="checkbox" name="lang" value="3">Mandarin</label></div></li></ul>
  <div><label>Can you work from Berlin?</label><div class="yesno"><button type="button" onclick="pick(this)">Yes</button><button type="button" onclick="pick(this)">No</button><input type="checkbox" tabindex="-1" style="display:none"></div></div>
  <label for="src">How did you hear about us?</label><select id="src"><option value="">Please select</option><option value="l">LinkedIn</option><option value="o">Other</option></select>
  <label for="from">Available from *</label><input id="from" type="date" required>
  <label for="why">Describe one project</label><textarea id="why"></textarea>
  <label><input type="checkbox" id="priv" required> I agree to the privacy policy</label>
  <div style="position:absolute;left:-9999px" aria-hidden="true"><label for="hp">Leave this empty</label><input id="hp"></div>
  <textarea name="g-recaptcha-response" id="g-recaptcha-response"></textarea>
  <label for="cv">Resume</label><input id="cv" type="file">
  <button type="submit">Submit application</button></form>
  <script>function pick(b) { for (const x of b.parentElement.querySelectorAll("button")) x.className = x === b ? "_active" : ""; }
  window.events = []; document.getElementById("why").addEventListener("input", (e) => events.push(e.isTrusted));</script>`;
const posts: string[] = [];
const site = http.createServer((req, res) => {
  if (req.method === "POST") posts.push(req.url!);
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
  res.end(FORM);
});

/** Any two applications in Germany from the library DB. */
let ONE = "";
let TWO = "";
let base = "";
let fx = "";
let stop = () => undefined as void;
const H = { "content-type": "application/json", origin: "http://127.0.0.1:5173" };
const api = async <T = any>(p: string, body?: unknown, method = body === undefined ? "GET" : "POST"): Promise<{ status: number; body: T }> => {
  const r = await fetch(`${base}/api/${p}`, { method, headers: H, body: body === undefined ? undefined : JSON.stringify(body) });
  return { status: r.status, body: (await r.json()) as T };
};
const q = (v: FormView, start: string) => v.fields.find((f) => f.label.startsWith(start)) as FormField;

async function openTab(jd: string, fields: unknown[] = []) {
  const t = (await (await fetch(`http://127.0.0.1:${PORT}/json/new?${encodeURIComponent(`${fx}/${jd}`)}`, { method: "PUT" })).json()) as { id: string; webSocketDebuggerUrl: string };
  await new Promise((r) => setTimeout(r, 700));
  const dir = path.join(dataDir, "apply", jd);
  mkdirSync(dir, { recursive: true });
  writeFileSync(path.join(dir, "status.json"), JSON.stringify({ state: "filled_awaiting_confirm", url: `${fx}/${jd}`, targetId: t.id, submitControl: { text: "Submit application" } }));
  writeFileSync(path.join(dir, "fields.json"), JSON.stringify(fields));
  return async (expression: string) => {
    const ws = new WebSocket(t.webSocketDebuggerUrl);
    await new Promise((r) => (ws.onopen = r));
    const v = await new Promise<any>((r) => {
      ws.onmessage = (m) => r(JSON.parse(String(m.data)));
      ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression, returnByValue: true } }));
    });
    ws.close();
    return v.result.result.value;
  };
}

describe.skipIf(!findChromium())("form questions on the web page (local fixture, real Chromium)", () => {
  beforeAll(async () => {
    const { createApp } = await import("../server/http");
    const { listApplicationRecs } = await import("../server/application");
    [ONE, TWO] = listApplicationRecs().filter((r) => r.country === "Germany" && /^[\w-]+$/.test(r.jd)).map((r) => r.jd);
    const { server } = createApp();
    await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
    await new Promise<void>((r) => site.listen(0, "127.0.0.1", r));
    base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
    fx = `http://127.0.0.1:${(site.address() as AddressInfo).port}`;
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

  it("no open form: says so instead of failing", async () => {
    expect((await api<FormView>(`applications/${ONE}/apply/form`)).body).toMatchObject({ open: false, fields: [] });
    expect((await api(`applications/${ONE}/apply/form`, { key: "x", answer: ["y"] })).status).toBe(409);
  });

  it("reads every question with its options, and writes each kind of answer into the page", async () => {
    const page = await openTab(ONE, [{ label: "First Name", value: "Alex", source: "profile", required: true }, { label: "Describe one project", value: "", source: "blank" }]);
    let v = (await api<FormView>(`applications/${ONE}/apply/form`)).body;
    expect(v.fields.map((f) => [f.label, f.type, f.required])).toEqual([
      ["First Name", "text", true],
      ["Will you now or in the future require sponsorship?", "combobox", true],
      ["Country of birth", "combobox", true],
      ["Are you bound by a non-compete agreement?", "radio", true],
      ["Which languages do you speak?", "checkboxes", false],
      ["Can you work from Berlin?", "radio", false],
      ["How did you hear about us?", "select", false],
      ["Available from", "date", true],
      ["Describe one project", "textarea", false],
      ["I agree to the privacy policy", "checkbox", true],
      ["Resume", "file", false],
    ]);
    expect(q(v, "Will you").options).toEqual(["Yes", "No"]);
    expect(q(v, "Are you").options).toEqual(["Yes, I am", "No"]);
    expect(q(v, "Which lang").options).toEqual(["English", "German", "Mandarin"]);
    expect(q(v, "How did").options).toEqual(["LinkedIn", "Other"]);
    expect(q(v, "First")).toMatchObject({ value: ["Alex"], source: "profile", memory: null });

    const say = async (start: string, answer: string[], remember = true) => {
      const r = await api<FormView>(`applications/${ONE}/apply/form`, { key: q(v, start).key, answer, remember });
      expect(r, start).toMatchObject({ status: 200 });
      v = r.body;
      expect(q(v, start), start).toMatchObject({ value: answer });
    };
    await say("Will you", ["Yes"]);
    expect(q(v, "Which visa")).toMatchObject({ type: "text", source: "blank" }); // a follow-up question shows at once
    await say("Will you", ["No"]);
    await say("Country", ["Taiwan"]); // not in the first 30: typed to filter
    await say("Are you", ["No"]);
    await say("Which lang", ["English", "Mandarin"]);
    await say("Which lang", ["English"]);
    await say("Can you", ["Yes"]);
    await say("How did", ["LinkedIn"]);
    await say("Available", ["2027-03-01"]);
    await say("Describe", ["Line one\nLine two"], false);
    await say("I agree", ["yes"]);
    expect(await page(`JSON.stringify([document.getElementById("land-v").textContent, document.querySelector("input[type=radio]:checked").value, document.getElementById("src").value, document.getElementById("from").value, document.getElementById("why").value, document.getElementById("priv").checked, events.every(Boolean) && events.length > 0])`))
      .toBe(JSON.stringify(["Taiwan", "b", "l", "2027-03-01", "Line one\nLine two", true, true]));
    expect(q(v, "Will you").source).toBe("you");

    const mem = (await api<FormMemory[]>("form-memory")).body;
    expect(mem.find((m) => m.question.startsWith("Will you"))).toMatchObject({ answer: ["No"], options: ["Yes", "No"], country: "Germany" });
    expect(mem.filter((m) => m.question.startsWith("Which lang"))).toHaveLength(1); // the newest answer replaced the older one
    expect(mem.some((m) => m.question.startsWith("Describe"))).toBe(false); // remember: false
    expect(statSync(memFile).mode & 0o777).toBe(0o600);

    // refused: an option that is not on the form, a file, a question that is gone; nothing is remembered
    const bad = async (start: string, answer: string[]) => (await api(`applications/${ONE}/apply/form`, { key: start === "gone" ? "gone" : q(v, start).key, answer })).status;
    expect([await bad("Are you", ["Maybe"]), await bad("Country", ["Atlantis"]), await bad("Resume", ["x.pdf"]), await bad("gone", ["x"])]).toEqual([409, 409, 400, 409]);
    expect((await api<FormMemory[]>("form-memory")).body).toHaveLength(mem.length);

    // typed in the browser window: offered for saving
    await page(`document.getElementById("why").value = "typed by hand"; 1`);
    writeFileSync(path.join(dataDir, "apply", ONE, "fields.json"), JSON.stringify([{ label: "Describe one project", value: "", source: "blank" }]));
    expect(q((await api<FormView>(`applications/${ONE}/apply/form`)).body, "Describe").unsaved).toBe(true);
  }, 60_000);

  it("next form: the AI fills blanks from the saved answers, leaves the rest, and never submits", async () => {
    const page = await openTab(TWO);
    writeFileSync(llmFile, JSON.stringify([
      { q: "Will you", a: ["No"] }, { q: "Are you bound", a: ["No"] }, { q: "How did", a: ["Newspaper"] }, { q: "Available", a: ["2027-03-01"] },
    ]));
    const v = (await api<FormView>(`applications/${TWO}/apply/form`)).body;
    expect(q(v, "Will you")).toMatchObject({ value: [], memory: ["No"] }); // the exact question was answered before
    expect(q(v, "Describe").memory).toBeNull();
    const r = (await api<FormSuggestResult>(`applications/${TWO}/apply/form/suggest`, {})).body;
    expect(r.filled.map((f) => f.label.slice(0, 8))).toEqual(["Will you", "Are you ", "Availabl"]);
    expect(r.failed.map((f) => f.label.slice(0, 7))).toEqual(["How did"]); // an option the form does not have
    expect(r.left.map((f) => f.label)).toContain("Describe one project");
    expect(q(r.view, "Will you")).toMatchObject({ value: ["No"], source: "ai" });
    const prompt = readFileSync(seenPrompt, "utf-8");
    expect(prompt).toContain("Work permit, visa, sponsorship");
    expect(prompt).toContain('"answer": [\n   "Taiwan"');
    expect(await page("location.pathname")).toBe(`/${TWO}`);
    expect(posts).toEqual([]);
  }, 60_000);

  it("我的回答: edit and delete; other sites are refused", async () => {
    const [m] = (await api<FormMemory[]>("form-memory")).body;
    expect((await api<FormMemory[]>(`form-memory/${m.id}`, { answer: ["changed"] })).body.find((x) => x.id === m.id)!.answer).toEqual(["changed"]);
    expect((await api(`form-memory/${m.id}`, { answer: [" "] })).status).toBe(400);
    expect((await api<FormMemory[]>(`form-memory/${m.id}`, undefined, "DELETE")).body.some((x) => x.id === m.id)).toBe(false);
    expect((await fetch(`${base}/api/form-memory`, { headers: { origin: "https://evil.example" } })).status).toBe(403);
  });
});
