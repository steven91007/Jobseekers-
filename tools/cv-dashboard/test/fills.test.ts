// Auto fills: five at once with slots of their own, the list of all fills, the message at the end, and what the bell shows.
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterAll, beforeAll, expect, it } from "vitest";
import { makeRepo, type FakeApp } from "../e2e/repo";
import { fillGroup, type Fill, type FillList } from "../shared/fills";
import type { SubmissionRow } from "../shared/pipeline";
import { todos } from "../shared/todo";
import { bulkState } from "../shared/fills";
import type { ClaudeRunner } from "../server/claude";

const root = mkdtempSync(path.join(tmpdir(), "cvd-fills-"));
const data = path.join(root, "data");
const APPS: FakeApp[] = Array.from({ length: 8 }, (_, i) => ({ jd: `J${i}`, company: `Demo ${i}`, title: "AI Engineer", city: "Berlin", country: "Germany", zh: "德國", score: 8, url: `https://demo.example/${i}` }));
Object.assign(process.env, { CV_REPO_ROOT: root, CV_DASHBOARD_DATA: data, APPLY_CDP_PORT: "9", MAX_OPEN_FORMS: "3" }); // port 9: no browser there
delete process.env.PIPELINE_SHEET_LIVE;
let runner: ClaudeRunner;
let base = "";
let stop = () => undefined as void;

beforeAll(async () => {
  makeRepo(root, APPS);
  const { ClaudeRunner } = await import("../server/claude");
  const { createApp } = await import("../server/http");
  runner = new ClaudeRunner({ maxConcurrent: 1 }); // fills: the default, five
  const { server } = createApp(runner);
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  stop = () => void server.close();
});
afterAll(() => {
  stop();
  rmSync(root, { recursive: true, force: true });
});

const sleeper = (jd: string, mode: "apply" | "edit") =>
  runner.start({ jd, appDir: root, target: { kind: "summary" }, instruction: mode, custom: { mode, command: process.execPath, prompt: () => "", argv: () => ["-e", "setTimeout(() => {}, 60000)"], cwd: root } as never });
const list = async () => (await (await fetch(`${base}/api/apply/fills`)).json()) as FillList;
const status = (jd: string, s: object) => {
  mkdirSync(path.join(data, "apply", jd), { recursive: true });
  writeFileSync(path.join(data, "apply", jd, "status.json"), JSON.stringify({ url: "https://demo.example/x", finishedAt: "2027-01-01T08:00:00Z", submitted: false, ...s }));
};

it("five fills run at once, the others wait their turn; an edit neither waits for them nor takes their place", async () => {
  const fills = APPS.slice(0, 7).map((a) => sleeper(a.jd, "apply"));
  const edits = [sleeper("J7", "edit"), sleeper("J7", "edit")];
  expect(fills.map((r) => r.status)).toEqual([...Array(5).fill("running"), "queued", "queued"]);
  expect(edits.map((r) => r.status)).toEqual(["running", "queued"]);
  const l = await list();
  expect(l.max).toBe(5);
  expect(l.fills).toHaveLength(7); // the edit is not one
  expect(Object.fromEntries(l.fills.map((f) => [f.jd, [f.state, f.position]]))).toMatchObject({ J0: ["running", null], J5: ["queued", 1], J6: ["queued", 2] });

  const ended = new Promise((r) => runner.once(`end:${fills[0].id}`, r));
  runner.cancel(fills[0].id);
  await ended;
  await expect.poll(() => fills[5].status).toBe("running"); // the place is taken by the next fill, not by the waiting edit
  expect(edits[1].status).toBe("queued");
  for (const r of [...fills, ...edits].reverse()) runner.cancel(r.id);
  await expect.poll(() => runner.list().filter((r) => r.status === "running" || r.status === "queued").length, { timeout: 10_000 }).toBe(0);
});

it("the list: a filled form whose tab is gone must be filled again; what was put away stays away until the next fill", async () => {
  status("J0", { state: "filled_awaiting_confirm", requiredBlank: 2 });
  status("J1", { state: "blocked_login", blocker: "login" });
  status("J2", { state: "submitted", submittedAt: "2027-01-01T09:00:00Z" });
  status("J3", { state: "submitting" });
  const by = Object.fromEntries((await list()).fills.map((f) => [f.jd, f]));
  expect([by.J0.state, by.J1.state, by.J1.why, by.J2.state]).toEqual(["lost", "blocked_login", "login", "submitted"]);
  expect((["lost", "blocked_login", "submitted", "running", "filled_awaiting_confirm"] as const).map(fillGroup)).toEqual(["stuck", "stuck", "done", "working", "confirm"]);

  const dismiss = (jd: string) => fetch(`${base}/api/applications/${jd}/apply/dismiss`, { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
  expect((await dismiss("J1")).status).toBe(200);
  expect((await dismiss("J3")).status).toBe(409); // being sent
  expect((await dismiss("J4")).status).toBe(409); // never filled
  expect((await list()).fills.find((f) => f.jd === "J1")!.dismissed).toBe(true);
  expect(JSON.parse(readFileSync(path.join(data, "apply", "J1", "status.json"), "utf-8"))).toMatchObject({ state: "blocked_login", blocker: "login" });
});

it("the message says how many questions are left", async () => {
  const { fillMessage } = await import("../server/fills");
  expect(fillMessage({ state: "filled_awaiting_confirm", requiredBlank: 0 })).toBe("自動填表好了,請確認後送出");
  expect(fillMessage({ state: "filled_awaiting_confirm", requiredBlank: 2 })).toContain("還有 2 題");
  expect(fillMessage({ state: "blocked_login" })).toBe("卡住:需要登入");
});

it("the bell: a filled form and a stuck one, until it is sent, put away or ended in the Sheet", () => {
  const fill = (p: Partial<Fill>): Fill => ({ jd: "J0", company: "Demo", title: "AI Engineer", state: "filled_awaiting_confirm", position: null, runId: null, at: "2027-01-01T08:00:00Z", blank: 0, why: "", dismissed: false, ...p });
  const types = (f: Fill, sheet = "準備中") => todos({ checked: null, items: [] }, [{ row: 2, jd: "J0", status: sheet, url: "https://demo.example/0" } as SubmissionRow], "2027-01-01T09:00", [f]).items.map((t) => t.type);
  expect(types(fill({}))).toEqual(["fill"]);
  expect(types(fill({ state: "lost" }))).toEqual(["stuck"]);
  expect(types(fill({ state: "running" }))).toEqual([]);
  expect(types(fill({ state: "submitted" }))).toEqual([]);
  expect(types(fill({ state: "failed", dismissed: true }))).toEqual([]);
  expect(types(fill({}), "履歷送出")).toEqual([]);
});

it("LinkedIn and Indeed are never opened by the fill browser", async () => {
  const { portalOf } = await import("../shared/portal");
  expect(["https://www.linkedin.com/jobs/view/1", "https://de.indeed.com/viewjob?jk=1", "https://secure.indeed.com/auth", "https://indeed.co.uk/x"].map(portalOf)).toEqual(["LinkedIn", "Indeed", "Indeed", "Indeed"]);
  for (const u of ["https://jobs.lever.co/linkedin.com", "https://notlinkedin.com/x", "https://linkedin.com.example/x", "", null]) expect(portalOf(u)).toBeNull();
  const r = await fetch(`${base}/api/applications/J5/apply`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ url: "https://www.linkedin.com/jobs/view/1", force: true }) });
  expect([r.status, (await r.json()).code]).toEqual([409, "portal"]);
});

it("全部自動填: what it can fill, and why it leaves the others out", async () => {
  const { quotaGone } = await import("../server/fills");
  const put = (jd: string, url: string) => {
    mkdirSync(path.join(data, "apply", jd), { recursive: true });
    writeFileSync(path.join(data, "apply", jd, "url.txt"), url);
  };
  put("J4", "https://job-boards.greenhouse.io/demo/jobs/1");
  put("J5", "https://www.linkedin.com/jobs/view/1");
  put("J6", "https://www.104.com.tw/job/abc");
  const kinds = Object.fromEntries(((await (await fetch(`${base}/api/apply/bulk`)).json()) as { jd: string; kind: string }[]).map((x) => [x.jd, x.kind]));
  expect(kinds).toMatchObject({ J5: "portal", J6: "account", J7: "ai" });
  expect(["program", "ai"]).toContain(kinds.J4); // ai when a letter must be written first
  const s = (state: Fill["state"], dismissed = false) => bulkState({ state, dismissed });
  expect([bulkState(undefined), s("lost"), s("lost", true), s("blocked_login"), s("failed"), s("submit_uncertain"), s("queued"), s("filled_awaiting_confirm"), s("submitted")]).toEqual(["ready", "ready", "no", "stuck", "stuck", "stuck", "no", "no", "no"]);
  expect(bulkState({ state: "failed", dismissed: false, why: "Browser connection failed: all 5 attempts timed out" })).toBe("ready");
  expect(["You've hit your limit · resets 3am", "Claude AI usage limit reached|1", "the form has a limit of 300 characters", null].map(quotaGone)).toEqual([true, true, false, false]);
});

it("a batch waits while enough forms are open, a fill by hand goes first, and the waiting ones can be stopped", async () => {
  let full = true;
  const batch = (jd: string) => runner.start({ jd, appDir: root, target: { kind: "summary" }, instruction: "batch", custom: { mode: "apply", command: process.execPath, prompt: () => "", argv: () => ["-e", "setTimeout(() => {}, 60000)"], cwd: root, hold: (n: number) => full || n >= 2 } as never });
  const b = ["J0", "J1", "J2", "J3"].map(batch);
  expect(b.map((r) => r.status)).toEqual(Array(4).fill("queued"));
  const hand = sleeper("J4", "apply");
  expect(hand.status).toBe("running");
  full = false;
  await list(); // the look at the browser lets them go on
  expect(b.map((r) => r.status)).toEqual(["running", "queued", "queued", "queued"]); // with the one by hand: 2
  const r = await fetch(`${base}/api/apply/bulk`, { method: "DELETE", headers: { "content-type": "application/json" } });
  expect(await r.json()).toEqual({ cancelled: 3 });
  expect(b.map((x) => x.status)).toEqual(["running", "cancelled", "cancelled", "cancelled"]);
  for (const x of [b[0], hand]) runner.cancel(x.id);
  const { tooManyOpen } = await import("../server/fills");
  expect([tooManyOpen(2), tooManyOpen(3)]).toEqual([false, true]);
});
