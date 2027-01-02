// 待補填表單: mails that ask the candidate to fill in another form. form_mail.py (morning-run) reads Gmail at 00:30 and keeps
// the list; this reads the list, checks the last days on request and marks an entry as filled in. Never opens a form.
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import type { FormMailList, SubmissionRow } from "../shared/pipeline.js";
import type { Fill } from "../shared/fills.js";
import { todos, type TodoList } from "../shared/todo.js";
import { PYTHON, REPO_ROOT } from "./config.js";
import { NOT_LIVE_MESSAGE, PipelineError, list } from "./pipeline.js";

const SCRIPT = path.join(REPO_ROOT, ".claude", "skills", "morning-run", "scripts", "form_mail.py");
const listFile = () => process.env.FORM_MAIL_FILE ?? path.join(REPO_ROOT, "data", "morning", "form_requests.json");

export function formMail(): FormMailList {
  const file = listFile();
  if (!existsSync(file)) return { checked: null, items: [] };
  try {
    return JSON.parse(readFileSync(file, "utf-8")) as FormMailList;
  } catch {
    throw new PipelineError(502, "待補填表單的清單讀不出來");
  }
}

/** The bell. Without the Sheet the kept statuses are used: a mail is still shown. */
export async function todoList(fills: Fill[]): Promise<TodoList> {
  const mails = formMail(); // its 00:30 run also writes statuses, which the kept list does not know
  const subs = await list("submissions", true, Date.parse(mails.checked ?? "") || 0).then((l) => l.rows as SubmissionRow[], () => []);
  return todos(mails, subs, new Date().toLocaleString("sv-SE").replace(" ", "T").slice(0, 16), fills);
}

function run(args: string[]): Promise<FormMailList> {
  return new Promise((resolve, reject) => {
    const child = spawn(PYTHON, ["-I", SCRIPT, ...args], { cwd: REPO_ROOT, stdio: ["ignore", "pipe", "pipe"] });
    let out = "", err = "";
    const timer = setTimeout(() => child.kill("SIGTERM"), 180_000);
    child.stdout.setEncoding("utf-8").on("data", (c: string) => (out += c));
    child.stderr.setEncoding("utf-8").on("data", (c: string) => (err += c));
    child.on("error", (e) => (clearTimeout(timer), reject(new PipelineError(502, `信箱檢查沒有執行:${e.message}`))));
    child.on("close", (code) => {
      clearTimeout(timer);
      if (code !== 0) return reject(new PipelineError(code === 1 ? 404 : 502, err.trim().split("\n").at(-1) || "信箱檢查逾時"));
      try {
        resolve(JSON.parse(out) as FormMailList);
      } catch {
        reject(new PipelineError(502, "信箱檢查的輸出不是 JSON"));
      }
    });
  });
}

let scanning: Promise<FormMailList> | null = null;
/** One check at a time; a second click waits for the same one. */
export function formMailScan(): Promise<FormMailList> {
  if (process.env.PIPELINE_SHEET_LIVE !== "1") throw new PipelineError(503, NOT_LIVE_MESSAGE);
  scanning ??= run(["scan", "--days", "3"]).finally(() => (scanning = null));
  return scanning;
}

export function formMailDone(body: unknown): Promise<FormMailList> {
  const b = (body ?? {}) as Record<string, unknown>;
  if (typeof b.id !== "string" || !/^[0-9a-zA-Z]{1,64}$/.test(b.id)) throw new PipelineError(400, "需要信件 id");
  return run(["done", b.id, ...(b.undo === true ? ["--undo"] : [])]);
}
