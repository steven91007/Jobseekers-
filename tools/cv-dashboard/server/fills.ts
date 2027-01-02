// The auto fills of all applications (shared/fills.ts), and the message when one has ended.
import { spawn } from "node:child_process";
import { existsSync, readdirSync } from "node:fs";
import path from "node:path";
import { FILL_LABEL, type BulkItem, type Fill, type FillList, type FillState } from "../shared/fills.js";
import { needsMember, portalOf } from "../shared/portal.js";
import type { ApplyStatusFile, ClaudeRunSummary } from "../shared/types.js";
import { appDir, listApplicationRecs } from "./application.js";
import { APPLY_DIR, CDP_ENDPOINT, applyDir, findCoverLetter, jobUrl, pluginRoot, readFields, sameTab, writeStatus, type Tab } from "./apply.js";
import { findPdf, readJson } from "./artifacts.js";
import { MAX_CONCURRENT_FILLS, MAX_OPEN_FORMS } from "./config.js";
import { greenhouseUrl } from "./greenhouse.js";

/** Open tabs of the apply browser; [] when it is not running, null when it does not answer in time. */
async function openTabs(): Promise<Tab[] | null> {
  try {
    return (await (await fetch(`${CDP_ENDPOINT}/json/list`, { signal: AbortSignal.timeout(2000) })).json()) as Tab[];
  } catch (e) {
    return (e as Error).name === "TimeoutError" ? null : [];
  }
}

/** Filled forms with an open tab, as of the last look at the browser. */
let open = 0;
export const tooManyOpen = (running: number): boolean => open + running >= MAX_OPEN_FORMS;

/** Every application with how 全部自動填 would treat it. */
export function bulkList(): BulkItem[] {
  const root = pluginRoot();
  return listApplicationRecs().map((rec) => {
    const item = (kind: BulkItem["kind"], letter = true): BulkItem => ({ jd: rec.jd, kind, letter });
    if (!/^[\w.-]+$/.test(rec.jd)) return item("unsupported");
    const dir = appDir(rec);
    const { url } = jobUrl(rec.jd, dir);
    if (!url) return item("no_url");
    if (portalOf(url)) return item("portal");
    if (needsMember(url)) return item("account");
    if (!findPdf(dir)) return item("no_cv");
    const letter = !!findCoverLetter(rec) || !root;
    return item(greenhouseUrl(url) && letter ? "program" : "ai", letter);
  });
}

/** The AI said that the account has no quota left: the rest of a batch would fail the same way. */
export const quotaGone = (text: string | null): boolean => /(hit|reached) your .{0,20}limit|usage limit reached|limit .{0,40}resets/i.test(text ?? "");

export async function fillList(runs: ClaudeRunSummary[]): Promise<FillList> {
  const live = new Map(runs.filter((r) => r.mode === "apply" && (r.status === "running" || r.status === "queued")).map((r) => [r.jd, r]));
  const jds = new Set(live.keys());
  if (existsSync(APPLY_DIR)) for (const d of readdirSync(APPLY_DIR)) if (existsSync(path.join(APPLY_DIR, d, "status.json"))) jds.add(d);
  const tabs = await openTabs();
  // place among the waiting fills only: other runs have their own slots
  const waiting = [...live.values()].filter((r) => r.status === "queued").sort((a, b) => (a.position ?? 0) - (b.position ?? 0));
  const fills: Fill[] = [];
  for (const rec of listApplicationRecs()) {
    if (!jds.has(rec.jd)) continue;
    const base = { jd: rec.jd, company: rec.company || rec.jd, title: rec.title ?? "" };
    const run = live.get(rec.jd);
    if (run) {
      fills.push({ ...base, state: run.status as "running" | "queued", position: run.status === "queued" ? waiting.indexOf(run) + 1 : null, runId: run.id, at: run.startedAt ?? run.queuedAt ?? "", blank: 0, why: "", dismissed: false });
      continue;
    }
    const st = readJson<ApplyStatusFile & { dismissed?: boolean }>(path.join(applyDir(rec.jd), "status.json"));
    if (!st) continue;
    const gone = st.pageLost || (st.state === "filled_awaiting_confirm" && tabs !== null && !tabs.some((t) => sameTab(t, st.url, st.targetId)));
    const state: FillState = gone && st.state !== "submitted" ? "lost" : st.state;
    const fields = readFields(applyDir(rec.jd));
    fills.push({
      ...base, state, position: null, runId: null, at: st.submittedAt ?? st.finishedAt ?? "", why: st.submitError || st.blocker || "", dismissed: st.dismissed === true,
      blank: state === "filled_awaiting_confirm" ? (fields ? fields.filter((f) => f.source === "blank" && f.required).length : (st.requiredBlank ?? 0)) : 0,
    });
  }
  if (tabs !== null) open = fills.filter((f) => f.state === "filled_awaiting_confirm").length;
  return { max: MAX_CONCURRENT_FILLS, open, maxOpen: MAX_OPEN_FORMS, fills: fills.sort((a, b) => b.at.localeCompare(a.at)) };
}

/** 知道了: out of the lists until the next fill. A filled form and one being sent stay. */
export function dismissFill(jd: string): boolean {
  const file = path.join(applyDir(jd), "status.json");
  const st = readJson<ApplyStatusFile>(file);
  if (!st || st.state === "submitting") return false;
  writeStatus(file, { ...st, dismissed: true } as ApplyStatusFile);
  return true;
}

/** One sentence for the message when a fill has ended. */
export function fillMessage(st: Pick<ApplyStatusFile, "state" | "requiredBlank">): string {
  if (st.state !== "filled_awaiting_confirm") return FILL_LABEL[st.state];
  return st.requiredBlank ? `自動填表好了,還有 ${st.requiredBlank} 題要你回答,再確認送出` : "自動填表好了,請確認後送出";
}

/** A message of macOS on the computer that fills. Only in the real server; the texts go in as arguments, not as script. */
export function notifyMac(title: string, text: string): void {
  if (process.platform !== "darwin" || process.env.PIPELINE_SHEET_LIVE !== "1" || process.env.VITEST) return;
  spawn("osascript", ["-e", "on run a", "-e", "display notification (item 2 of a) with title (item 1 of a) sound name \"Glass\"", "-e", "end run", title, text], { stdio: "ignore" }).on("error", () => undefined);
}
