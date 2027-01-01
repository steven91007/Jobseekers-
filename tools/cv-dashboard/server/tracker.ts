// The history database (daily-job-tracker tracker_db.py, SQLite): when each application changed its stage, interview notes.
// Every writer changes the Sheet; a sync soon after an edit here, when the report opens, and every night turns the differences
// into dated events.
import { spawn } from "node:child_process";
import path from "node:path";
import type { TrackerDump } from "../shared/report.js";
import { PYTHON, REPO_ROOT } from "./config.js";
import { PipelineError, sheetAction } from "./pipeline.js";

const TRACKER = path.join(REPO_ROOT, ".claude", "skills", "daily-job-tracker", "scripts", "tracker_db.py");
const live = () => process.env.PIPELINE_SHEET_LIVE === "1";
const ready = () => live() || Boolean(process.env.AI_JOB_TRACKER_SHEET_CONFIG && process.env.TRACKER_DB);

function run(args: string[], input?: unknown): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const child = spawn(PYTHON, ["-I", TRACKER, ...args], { cwd: REPO_ROOT, stdio: ["pipe", "pipe", "pipe"] });
    let out = "", err = "";
    const timer = setTimeout(() => child.kill("SIGTERM"), 120_000);
    child.stdout.setEncoding("utf-8").on("data", (c: string) => (out += c));
    child.stderr.setEncoding("utf-8").on("data", (c: string) => (err += c));
    child.on("error", (e) => (clearTimeout(timer), reject(new PipelineError(502, `資料庫程式沒有執行:${e.message}`))));
    child.on("close", (code) => {
      clearTimeout(timer);
      if (code !== 0) return reject(new PipelineError(code === 1 && !/Traceback/.test(err) ? 400 : 502, err.trim().split("\n").at(-1) || `exit ${code}`));
      try {
        resolve(JSON.parse(out));
      } catch {
        reject(new PipelineError(502, "資料庫程式的輸出不是 JSON"));
      }
    });
    child.stdin.on("error", () => undefined);
    child.stdin.end(input === undefined ? "" : JSON.stringify(input));
  });
}

let syncing: Promise<unknown> | null = null;
let again = false;
export function sync(): Promise<unknown> {
  if (syncing) {
    again = true; // an edit during a sync may have been missed by it
    return syncing;
  }
  syncing = (async () => {
    do {
      again = false;
      await run(["sync", ...(live() ? ["--live"] : [])]);
    } while (again);
  })().finally(() => (syncing = null));
  return syncing;
}

let timer: NodeJS.Timeout | null = null;
/** After an edit: once, when the editing pauses. A failure is caught up by the next sync. */
export function syncSoon(ms = 4000): void {
  if (!ready()) return;
  if (timer) clearTimeout(timer);
  timer = setTimeout(() => {
    timer = null;
    void sync().catch((e) => console.error(`tracker sync: ${String((e as Error).message ?? e)}`));
  }, ms);
  timer.unref();
}

/** fresh: read the Sheet first (a few seconds); else what the database has now. */
export async function trackerDump(fresh: boolean): Promise<TrackerDump> {
  if (fresh) await sync();
  return (await run(["dump"])) as TrackerDump;
}

/** Saved in the database first; then the Sheet's 面試紀錄 / 面試回饋 / 面試反思 get the same text. */
export async function saveInterview(body: unknown): Promise<{ sheet: boolean }> {
  const row = (await run(["interview", "-"], body)) as Record<string, unknown>;
  const r = await sheetAction("interview_note", row).catch(() => ({ updated: false }));
  return { sheet: (r as { updated?: boolean }).updated === true };
}

export const setEventDate = (body: unknown) => run(["event-date", "-"], body);
