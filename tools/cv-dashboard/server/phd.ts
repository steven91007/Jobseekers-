// PhD posts for the 職缺 page: the newest phd-search reports (Excel files of `python -m phd`), read only. The nightly run
// writes reports/ here; without a report here, every worktree of this repo is looked at (PHD_REPORTS_DIR overrides).
import { execFile } from "node:child_process";
import { existsSync, readdirSync } from "node:fs";
import path from "node:path";
import { promisify } from "node:util";
import type { PhdList, PhdRow } from "../shared/pipeline.js";
import { DASHBOARD_DIR, PYTHON, REPO_ROOT } from "./config.js";

const run = promisify(execFile);

async function reportDirs(): Promise<string[]> {
  const set = process.env.PHD_REPORTS_DIR;
  if (set !== undefined) return set.split(path.delimiter).filter(Boolean);
  const own = path.join(REPO_ROOT, "reports");
  if (existsSync(own) && readdirSync(own).some((f) => /^phd_.*\.xlsx$/.test(f))) return [own];
  const { stdout } = await run("git", ["worktree", "list", "--porcelain"], { cwd: REPO_ROOT }).catch(() => ({ stdout: `worktree ${REPO_ROOT}` }));
  return stdout.split("\n").filter((l) => l.startsWith("worktree ")).map((l) => path.join(l.slice(9), "reports"));
}

export async function phdList(): Promise<PhdList> {
  const dirs = (await reportDirs()).filter(existsSync);
  if (!dirs.length) return { rows: [], date: "" };
  const { stdout } = await run(PYTHON, ["-I", path.join(DASHBOARD_DIR, "scripts", "phd_rows.py"), ...dirs], { maxBuffer: 50e6, timeout: 30_000 });
  const got = JSON.parse(stdout) as { rows: PhdRow[]; date: string };
  const today = new Date().toLocaleDateString("sv-SE"); // local YYYY-MM-DD
  return { date: got.date, rows: got.rows.filter((r) => !r.deadline || r.deadline >= today) };
}
