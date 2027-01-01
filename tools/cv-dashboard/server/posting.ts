// Is the posting still there? Asked before the form is filled, so a closed job is not applied to (posting_check.py: one
// plain GET; "unknown" = the page cannot be read this way, the fill run then sees for itself).
import { execFile } from "node:child_process";
import path from "node:path";
import { promisify } from "node:util";
import { PYTHON, REPO_ROOT } from "./config.js";

const SCRIPT = process.env.POSTING_CHECK ?? path.join(REPO_ROOT, ".claude", "skills", "daily-job-tracker", "scripts", "posting_check.py");

export async function checkPosting(url: string): Promise<{ state: "open" | "closed" | "unknown"; why: string }> {
  try {
    const { stdout } = await promisify(execFile)(PYTHON, [SCRIPT, url], { timeout: 60_000 });
    return JSON.parse(stdout) as { state: "open" | "closed" | "unknown"; why: string };
  } catch {
    return { state: "unknown", why: "檢查程式沒有執行" };
  }
}
