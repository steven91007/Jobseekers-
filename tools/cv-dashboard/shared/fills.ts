// Auto fill of every application in one list: running, waiting for the candidate, stuck, sent.
import type { ApplyState } from "./types.js";

/** lost = it was filled, but its tab is closed: to be filled again. */
export type FillState = ApplyState | "queued" | "running" | "lost";

export interface Fill {
  jd: string;
  company: string;
  title: string;
  state: FillState;
  /** Place in the queue. */
  position: number | null;
  runId: string | null;
  at: string;
  /** Required questions that are still empty. */
  blank: number;
  why: string;
  /** Hidden from the lists by the candidate (知道了). */
  dismissed: boolean;
}

export interface FillList {
  max: number;
  /** Filled forms that wait in an open tab, and how many of them make a batch wait. */
  open: number;
  maxOpen: number;
  fills: Fill[];
}

/** What 全部自動填 can do with an application: program = filled without AI; ai = an AI run; the others are left out. */
export type BulkKind = "program" | "ai" | "portal" | "account" | "no_url" | "no_cv" | "unsupported";
export interface BulkItem {
  jd: string;
  kind: BulkKind;
  /** false: the AI run writes the cover letter first. */
  letter: boolean;
}
export const BULK_SKIP: Record<Exclude<BulkKind, "program" | "ai"> | "stuck", string> = {
  portal: "在 LinkedIn / Indeed,要你自己開",
  account: "要先登入會員(104、Cake 等)",
  no_url: "沒有職缺網址",
  no_cv: "沒有履歷檔",
  unsupported: "公司代號是中文,還不支援",
  stuck: "之前卡住或沒填成,要先處理",
};
/** The form was never opened: the browser could not be reached. */
const NO_BROWSER = /browser (connection|not controllable)|(attach|connect)\w* to the (host )?(browser|chromium)/i;
/** Never filled, or its tab is gone. One that got stuck would only get stuck again. */
export const bulkState = (f?: Pick<Fill, "state" | "dismissed"> & { why?: string }): "ready" | "stuck" | "no" =>
  !f ? "ready" : f.state === "lost" || (f.state === "failed" && NO_BROWSER.test(f.why ?? "")) ? (f.dismissed ? "no" : "ready") : fillGroup(f.state) === "stuck" ? "stuck" : "no";

export type FillGroup = "working" | "confirm" | "stuck" | "done";
export const fillGroup = (s: FillState): FillGroup =>
  s === "queued" || s === "running" || s === "submitting" ? "working" : s === "filled_awaiting_confirm" ? "confirm" : s === "submitted" || s === "job_closed" ? "done" : "stuck";

export const FILL_LABEL: Record<FillState, string> = {
  queued: "排隊填表",
  running: "填表中",
  filled_awaiting_confirm: "填好了,等你確認",
  submitting: "送出中",
  submitted: "已送出",
  blocked_login: "卡住:需要登入",
  blocked_captcha: "卡住:要通過真人驗證",
  blocked_mfa: "卡住:需要驗證碼",
  job_closed: "職缺已關閉,沒有投",
  submit_uncertain: "不確定有沒有送出",
  failed: "沒有填成",
  submit_failed: "送出失敗",
  lost: "表單已關掉,要重新填",
};
/** What the candidate reads: a form with open questions is not called finished. */
export const fillText = (f: Pick<Fill, "state" | "position" | "blank">) =>
  f.state === "queued" && f.position ? `排隊填表 · 第 ${f.position} 個` : f.state === "filled_awaiting_confirm" && f.blank ? `填好了,剩 ${f.blank} 題要你答` : FILL_LABEL[f.state];
export const FILL_TONE: Record<FillGroup, string> = { working: "badge-info", confirm: "badge-warn", stuck: "badge-bad", done: "badge-ok" };
