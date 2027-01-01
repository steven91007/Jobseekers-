// 待補填表單 routes: the list file, marking through the real form_mail.py, and no mailbox access outside the live server.
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import type { AddressInfo } from "node:net";
import { afterAll, beforeAll, expect, it } from "vitest";

const dir = mkdtempSync(path.join(tmpdir(), "cvd-forms-"));
const file = path.join(dir, "forms.json");
process.env.CV_DASHBOARD_DATA = dir;
process.env.FORM_MAIL_FILE = file;
delete process.env.PIPELINE_SHEET_LIVE;
let base = "";
let close: () => void = () => undefined;
const post = (p: string, body: unknown) =>
  fetch(`${base}/api/pipeline/form-mail${p}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

beforeAll(async () => {
  const { createApp } = await import("../server/http.js");
  const { server } = createApp();
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  close = () => server.close();
});
afterAll(() => {
  close();
  rmSync(dir, { recursive: true, force: true });
});

it("lists, marks and unmarks", async () => {
  const get = async () => (await fetch(`${base}/api/pipeline/form-mail`)).json();
  expect(await get()).toEqual({ checked: null, items: [] });
  writeFileSync(file, JSON.stringify({ checked: "2027-01-01T00:30:00+08:00", items: [{ id: "a1", date: "2027-01-01T13:40", done: null }] }));
  expect((await get()).items).toHaveLength(1);
  const r = await post("/done", { id: "a1" });
  expect(r.status).toBe(200);
  expect((await r.json()).items[0].done).toBeTruthy();
  expect(JSON.parse(readFileSync(file, "utf-8")).items[0].done).toBeTruthy();
  expect((await (await post("/done", { id: "a1", undo: true })).json()).items[0].done).toBeNull();
  expect((await post("/done", { id: "nope" })).status).toBe(404);
  expect((await post("/done", { id: "--undo" })).status).toBe(400);
});

it("does not read the mailbox outside the live server", async () => {
  expect((await post("/scan", {})).status).toBe(503);
});
