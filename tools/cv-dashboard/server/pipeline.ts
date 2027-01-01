// Pipeline page backend: the Google Sheet tabs 每日職缺 / 興趣職缺 / 投遞表單 through the Python backend
// (daily-job-tracker push_to_sheet.py → Google Sheets API with the shared Google login). Credentials stay
// with Python; only sheet_url from the config reaches the browser.
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  DECISIONS,
  STATUSES,
  type DailyRow,
  type Decision,
  type InterestAppendResult,
  type InterestRow,
  type PipelineList,
  type SubmissionRow,
} from "../shared/pipeline.js";
import { listApplicationRecs } from "./application.js";
import { PYTHON, REPO_ROOT, relToRepo, resolveAppDir } from "./config.js";
import { stageOf, urlKey } from "../shared/jobs.js";
import { syncSoon } from "./tracker.js";

export class PipelineError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export const PUSH_TO_SHEET = path.join(REPO_ROOT, ".claude", "skills", "daily-job-tracker", "scripts", "push_to_sheet.py");
const SHEET_TIMEOUT_MS = 180_000;

/** Read at call time so AI_JOB_TRACKER_SHEET_CONFIG can change (tests) without a restart. */
export function sheetConfigPath(): string {
  return process.env.AI_JOB_TRACKER_SHEET_CONFIG ?? path.join(os.homedir(), ".config", "ai-job-tracker", "sheet.json");
}

export const NOT_LIVE_MESSAGE =
  "Pipeline 未連正式 Google Sheet:用 npm run dev:live(或 start:live)啟動;測試請設 AI_JOB_TRACKER_SHEET_CONFIG";
export const AUTH_MESSAGE = "Google 授權失效或未設定:執行 google_auth.py --auth";

const live = () => process.env.PIPELINE_SHEET_LIVE === "1";

/** The real Sheet only with an explicit opt-in (PIPELINE_SHEET_LIVE=1, npm run dev:live / start:live)
 *  or an explicit config path (tests and the fake server). Checked before any file read or spawn. */
function requireSheet(): void {
  const explicit = process.env.AI_JOB_TRACKER_SHEET_CONFIG;
  if (!explicit && !live()) throw new PipelineError(503, NOT_LIVE_MESSAGE);
  if (explicit && !existsSync(explicit)) throw new PipelineError(503, `找不到 Google Sheet 設定檔:${explicit}`);
}

type SheetResult = Record<string, unknown>;

/**
 * One action through `push_to_sheet.py --action NAME -` (body JSON on stdin, result JSON on stdout;
 * exit ≠ 0 = error with "Sheet error: …" on stderr). `--live` only with PIPELINE_SHEET_LIVE=1.
 */
export async function sheetAction(action: string, extra: Record<string, unknown> = {}): Promise<SheetResult> {
  if (action.endsWith("_list")) {
    await Promise.allSettled(writes); // a read never misses an edit that is still being written
    return runAction(action, extra);
  }
  const w = runAction(action, extra);
  writes.add(w);
  try {
    return await w;
  } finally {
    writes.delete(w);
    edited();
  }
}

const writes = new Set<Promise<unknown>>();

async function runAction(action: string, extra: Record<string, unknown>): Promise<SheetResult> {
  requireSheet();
  const argv = ["-I", PUSH_TO_SHEET, "--action", action, "-", ...(live() ? ["--live"] : [])];
  const { code, stdout, stderr } = await new Promise<{ code: number | null; stdout: string; stderr: string }>((resolve, reject) => {
    const child = spawn(PYTHON, argv, { cwd: REPO_ROOT, env: { ...process.env, PYTHONIOENCODING: "utf-8" }, stdio: ["pipe", "pipe", "pipe"] });
    let out = "";
    let err = "";
    const timer = setTimeout(() => child.kill("SIGTERM"), SHEET_TIMEOUT_MS);
    child.stdout.setEncoding("utf-8").on("data", (c: string) => (out += c));
    child.stderr.setEncoding("utf-8").on("data", (c: string) => (err += c));
    child.on("error", (e) => {
      clearTimeout(timer);
      reject(new PipelineError(502, `無法執行 push_to_sheet.py:${e.message}`));
    });
    child.on("close", (c) => {
      clearTimeout(timer);
      resolve({ code: c, stdout: out, stderr: err });
    });
    child.stdin.on("error", () => undefined); // child exited before reading stdin
    child.stdin.end(JSON.stringify(extra));
  });
  if (code !== 0) {
    if (/google_auth\.py --auth|python3-google-auth-oauthlib/.test(stderr)) throw new PipelineError(503, AUTH_MESSAGE);
    const msg = stderr.trim().split("\n").filter(Boolean).at(-1)?.replace(/^Sheet error:\s*/, "") || `exit ${code}`;
    throw new PipelineError(502, `Google Sheet 錯誤:${msg}`);
  }
  try {
    return JSON.parse(stdout) as SheetResult;
  } catch {
    throw new PipelineError(502, "push_to_sheet.py 的輸出不是 JSON");
  }
}

function sheetUrl(): string | null {
  try {
    const cfg = JSON.parse(readFileSync(sheetConfigPath(), "utf-8")) as { sheet_url?: unknown };
    return typeof cfg.sheet_url === "string" ? cfg.sheet_url : null;
  } catch {
    return null;
  }
}

export function validHttpUrl(v: unknown): string | null {
  if (typeof v !== "string") return null;
  const s = v.trim();
  if (!s || s.length > 2000) return null;
  try {
    const u = new URL(s);
    return u.protocol === "http:" || u.protocol === "https:" ? s : null;
  } catch {
    return null;
  }
}

function requireUrl(v: unknown): string {
  const u = validHttpUrl(v);
  if (!u) throw new PipelineError(400, "需要有效的 http(s) 連結");
  return u;
}

function rows<T>(r: SheetResult, key = "rows"): T[] {
  return Array.isArray(r[key]) ? (r[key] as T[]) : [];
}

export async function dailyList(): Promise<PipelineList<DailyRow>> {
  const r = await sheetAction("pipeline_list", { all: true });
  // Same rule as the Sheet (daily_pipeline.py show_score): low scores are not shown, unless a CV is still to be made.
  const least = Number(process.env.PIPELINE_SHOW_SCORE || 7);
  const sinceEnv = process.env.PIPELINE_SHOW_SINCE || "2026-12-01";
  const since = sinceEnv === "0" ? "" : sinceEnv;
  const shown = rows<DailyRow>(r).filter(
    (x) => (typeof x.score !== "number" || x.score >= least || (x.decision === "是" && x.state === "待決定")) && !(x.date && x.date < since),
  );
  return { rows: shown, sheetUrl: sheetUrl() };
}

export async function interestList(): Promise<PipelineList<InterestRow>> {
  const r = await sheetAction("interest_list", { all: true });
  return { rows: rows<InterestRow>(r), sheetUrl: sheetUrl() };
}

/** app_dir ("cv/applications/<dir>" with or without a sub-folder such as /v3_cards) → applications.jd. */
export function resolveSubmissionJd(appDirText: string, recs: { jd: string; dir: string }[]): string | null {
  const norm = (d: string) => relToRepo(resolveAppDir(d.trim())).replace(/\/+$/, "");
  if (!appDirText.trim()) return null;
  const want = norm(appDirText);
  const same = (have: string) => have === want || have.startsWith(want + "/") || want.startsWith(have + "/");
  // Sheet rows written before the country folders (2026-11-08) hold cv/applications/<dir>: match on the dated folder name.
  const dated = (p: string) => p.split("/").find((s) => /^\d{8}_/.test(s)) ?? null;
  const hit = recs.find((r) => same(norm(r.dir))) ?? recs.find((r) => dated(norm(r.dir)) !== null && dated(norm(r.dir)) === dated(want));
  return hit?.jd ?? null;
}

export async function submissionsList(): Promise<PipelineList<SubmissionRow>> {
  const r = await sheetAction("submissions_list");
  let recs: { jd: string; dir: string }[] = [];
  try {
    recs = listApplicationRecs();
  } catch {
    /* library DB unavailable: rows still show, without CV links */
  }
  const out = rows<Omit<SubmissionRow, "jd">>(r).map((s) => ({ ...s, jd: resolveSubmissionJd(String(s.app_dir ?? ""), recs) }));
  return { rows: out, sheetUrl: sheetUrl() };
}

// ---------------------------------------------------------------- last lists (a Sheet read takes 3–10 s)

const LISTS = { daily: dailyList, interest: interestList, submissions: submissionsList };
export type ListName = keyof typeof LISTS;
type AnyList = PipelineList<unknown> & { stale?: boolean };
const last = new Map<ListName, AnyList>();
const loading = new Map<ListName, Promise<AnyList>>();
const readAt = new Map<ListName, number>();
let edits = 0;

/** A write through this server: the kept lists are old. The live server reads them again in the background. */
function edited(): void {
  edits++;
  syncSoon();
  const had = [...last.keys()];
  last.clear();
  loading.clear();
  if (live()) for (const n of had) void list(n).catch(() => undefined);
}

/** cached: the last list at once, marked stale (the page then asks again without it); else a fresh read.
 *  since: a list read before this moment does not count (something outside this server wrote to the Sheet). */
export function list(name: ListName, cached = false, since = 0): Promise<AnyList> {
  const kept = (readAt.get(name) ?? 0) >= since ? last.get(name) : undefined;
  if (cached && kept) return Promise.resolve({ ...kept, stale: true });
  const running = loading.get(name);
  if (running) return running;
  const at = edits, began = Date.now();
  const p: Promise<AnyList> = (LISTS[name]() as Promise<AnyList>)
    .then((r) => {
      if (at === edits) {
        last.set(name, r);
        readAt.set(name, began);
      }
      return r;
    })
    .finally(() => {
      if (loading.get(name) === p) loading.delete(name);
    });
  loading.set(name, p);
  return p;
}

/** At the start of the live server, so the first visit does not wait. */
export function warmLists(): void {
  if (live()) for (const n of Object.keys(LISTS) as ListName[]) void list(n).catch(() => undefined);
}

async function updateDaily(row: Record<string, unknown>): Promise<{ url: string; row: number }> {
  const r = await sheetAction("pipeline_update", { rows: [row] });
  const updated = rows<{ url: string; row: number }>(r, "updated");
  if (updated.length) return updated[0];
  if (rows(r, "not_found").length) throw new PipelineError(404, "每日職缺找不到這個連結");
  const rej = rows<{ bad?: string[] }>(r, "rejected")[0];
  throw new PipelineError(400, `Google Sheet 拒絕更新:${(rej?.bad ?? []).join(", ") || "未知原因"}`);
}

export async function setDecision(body: unknown): Promise<{ url: string; row: number }> {
  const b = (body ?? {}) as Record<string, unknown>;
  const url = requireUrl(b.url);
  if (!DECISIONS.includes(b.decision as Decision)) throw new PipelineError(400, `決定必須是 ${DECISIONS.join(" / ")}`);
  return updateDaily({ url, decision: b.decision });
}

export async function setNote(body: unknown): Promise<{ url: string; row: number }> {
  const b = (body ?? {}) as Record<string, unknown>;
  const url = requireUrl(b.url);
  if (typeof b.note !== "string") throw new PipelineError(400, "備註必須是文字");
  if (b.note.length > 2000) throw new PipelineError(400, "備註太長(最多 2000 字)");
  return updateDaily({ url, note: b.note });
}

export async function addInterest(body: unknown): Promise<InterestAppendResult> {
  const b = (body ?? {}) as Record<string, unknown>;
  const url = requireUrl(b.url);
  if (b.note !== undefined && typeof b.note !== "string") throw new PipelineError(400, "備註必須是文字");
  const note = typeof b.note === "string" ? b.note.trim().slice(0, 2000) : "";
  const r = await sheetAction("interest_append", { rows: [{ url, note }] });
  return { added: rows(r, "added"), skipped: rows(r, "skipped") };
}

/** 狀態 chosen on the 職缺 page → 投遞表單 (a posting without an application gets its row). `from` is the status the page
 *  showed: when the Sheet has another one by now, nothing is written. */
export async function setStatus(body: unknown): Promise<{ url: string; row: number; status: string }> {
  const b = (body ?? {}) as Record<string, unknown>;
  const text = (k: string) => (typeof b[k] === "string" ? (b[k] as string).slice(0, 500) : "");
  if (!STATUSES.includes(text("status"))) throw new PipelineError(400, "沒有這個狀態");
  const row = typeof b.row === "number" && Number.isInteger(b.row) && b.row > 1 ? b.row : undefined;
  const url = b.url || !row ? requireUrl(b.url) : undefined;
  const add = row ? undefined : Object.fromEntries(["company", "title", "city", "country", "type"].map((k) => [k, text(k)]));
  const r = await sheetAction("change_status", {
    rows: [{ url, row, company: text("company"), status: text("status"), ...(typeof b.from === "string" ? { from: b.from } : {}), add }],
  });
  const done = rows<{ url: string; row: number; status: string }>(r, "updated")[0];
  if (done) return done;
  const why = rows<{ why?: string; current?: string }>(r, "skipped")[0];
  if (why?.why === "changed") throw new PipelineError(409, `Sheet 上的狀態已經是「${why.current || "空白"}」,沒有改。請重新整理再選一次`);
  throw new PipelineError(404, "投遞表單找不到這個職缺");
}

/** The posting was gone before applying: 狀態 → 職缺已關閉, only while the row is still 準備中. */
export async function markClosed(job: { url: string; app_dir: string; why: string }): Promise<{ ok: boolean; why: string }> {
  const r = await sheetAction("change_status", {
    rows: [{ url: job.url, app_dir: job.app_dir, status: "職缺已關閉", auto: true, line: `職缺已關閉(投遞前檢查:${job.why})` }],
  });
  return { ok: rows(r, "updated").length > 0, why: rows<{ why?: string }>(r, "skipped")[0]?.why ?? "" };
}

/** What 投遞表單 says about an application before it is filled or sent: the same posting already sent (any row), or null. */
export async function alreadyApplied(jd: string, url: string | null): Promise<{ status: string; row: number } | null> {
  const { rows: subs } = await submissionsList();
  const same = subs.filter((s) => s.jd === jd || (url && s.url && urlKey(s.url) === urlKey(url)));
  const hit = same.find((s) => s.status !== "職缺已關閉" && stageOf(s.status) !== "prep");
  return hit ? { status: hit.status, row: hit.row } : null;
}

/** 「標記已送出」 on a referral candidate: 內推狀態 = ⚠️等待回覆 and a dated 求職過程 line (push_to_sheet.py referral_sent). */
export async function referralSent(body: unknown): Promise<{ url: string; row: number }> {
  const b = (body ?? {}) as Record<string, unknown>;
  const url = requireUrl(b.url);
  const name = typeof b.name === "string" ? b.name.trim() : "";
  if (!name || name.length > 200) throw new PipelineError(400, "需要內推人的名字");
  const r = await sheetAction("referral_sent", { rows: [{ url, name }] });
  const updated = rows<{ url: string; row: number }>(r, "updated");
  if (!updated.length) throw new PipelineError(404, "投遞表單找不到這個連結");
  return updated[0];
}
