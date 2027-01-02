// Pipeline page: rows of the Google Sheet tabs 每日職缺 / 興趣職缺 / 投遞表單 as the Python backend
// returns them (English keys, `row` = sheet row, `<key>_url` = HYPERLINK target of a link column).

export type JobType = "AI agent" | "ML learning" | "automation" | "";
export type Decision = "未確認" | "是" | "否";
/** 狀態 in 投遞表單, in the order of an application (sheets_api.py STATUSES). */
export const STATUSES = ["準備中", "履歷送出", "第一關面試", "第二關面試", "第三關面試", "第四關面試", "第五關面試", "收到Offer", "被拒絕", "主動拒絕", "職缺已關閉"];
export const JOB_CLOSED = "職缺已關閉";
export const DECISIONS: Decision[] = ["未確認", "是", "否"];

interface SheetRowBase {
  row: number;
  date: string;
  url: string;
  company: string;
  title: string;
  type: JobType | string;
  city: string;
  country: string;
  mode: string;
  /** 1–10, or "" when not scored yet. */
  score: number | "";
  reasons: string;
  note: string;
  submission_row: string;
  submission_row_url?: string;
  notion: string;
  notion_url?: string;
}

/** 每日職缺 */
export interface DailyRow extends SheetRowBase {
  decision: Decision | "";
  /** 待決定 | 已產 CV | 已投遞 | 略過 | 失敗 */
  state: string;
}

/** 興趣職缺; state "" = not processed by the daily run yet. */
export interface InterestRow extends SheetRowBase {
  state: string;
}

/** 投遞表單 */
export interface SubmissionRow {
  row: number;
  date: string;
  company: string;
  title: string;
  url: string;
  type: string;
  source: string;
  city: string;
  country: string;
  mode: string;
  ats: string | number;
  cv: string;
  cv_url?: string;
  cover_letter: string;
  cover_letter_url?: string;
  status: string;
  app_dir: string;
  notion: string;
  notion_url?: string;
  /** Dashboard application key resolved from app_dir (server side); null = no CV view to link. */
  jd: string | null;
  // 求職追蹤表 columns copied into 投遞表單 (absent on an older deployment)
  seq?: string;
  industry?: string;
  scale?: string;
  conditions?: string;
  /** "City, Country / Mode" */
  location?: string;
  /** 求職過程: dated lines such as "- 11/02 CV + cover letter 產生 (ATS 75.8)". */
  process?: string;
  /** 內推人: lines "name (title) — URL". */
  referrers?: string;
  /** 內推狀態, e.g. "⚠️等待回覆" / "✅同意" / "❌拒絕" / "". */
  referral_status?: string;
  /** 履歷版本 (+ link to the Notion 投遞紀錄 row). */
  resume_version?: string;
  resume_version_url?: string;
  referral_message?: string;
  /** Parsed 內推資料; the first entry is the recommended one. */
  referrals?: Referral[];
}

export type ReferralGroup = "team" | "manager" | "taiwanese";

export interface Referral {
  name: string;
  title?: string;
  /** LinkedIn profile. */
  url?: string;
  why?: string;
  group?: ReferralGroup | string;
  /** The long referral message. */
  full?: string;
  /** The connection-request note (≤ 280 chars). */
  note?: string;
}

export interface PipelineList<T> {
  rows: T[];
  /** The spreadsheet itself (from the config file; never the token). */
  sheetUrl: string | null;
  /** The server's last list, older than the Sheet may be now; a fresh one is being read. */
  stale?: boolean;
}

export interface InterestAppendResult {
  added: { url: string; row: number }[];
  skipped: { url: string; reason: "duplicate" | "no url" | string; tab?: string }[];
}

/** 產生履歷 on a job that has no application yet (POST /api/pipeline/make-cv). */
export interface MakeJob {
  url: string;
  tab: "daily" | "interest";
  state: "queued" | "running" | "done" | "failed";
  at: string;
  message: string;
}

/** One PhD post of the phd-search report. Dates are "" when the page does not give them. */
export interface PhdRow {
  /** How well it fits AI / computer science, by keywords: 高 | 中. */
  fit: string;
  country: string;
  /** 大學 | AI 研究中心 | … */
  group: string;
  university: string;
  title: string;
  posted: string;
  deadline: string;
  /** 未要求德語 | 德語加分 | 要求德語 | 德文公告,沒寫明 | 德語待確認 | 未讀到內文 (the keyword rule also writes 德文公告,需確認 / 可用英文) */
  german: string;
  /** The level asked for ("C1"), the sentence of the ad that decides, and why. Missing in reports before 2027-01-02. */
  level?: string;
  quote?: string;
  why?: string;
  /** 1-10 as text ("" = not scored), for a doctorate (`phd/score.py`), and the part marks with the reasons. */
  score?: string;
  reasons?: string;
  kind: string;
  words: string;
  url: string;
  /** Day of the report it was last in. */
  seen: string;
}

export interface PhdList {
  rows: PhdRow[];
  /** Day of the newest report; "" = no report found. */
  date: string;
}

/** Something that waits for the candidate (form_mail.py): a mail, or an interview of the next 7 days. */
export interface FormMail {
  /** Gmail message id, or cal… for an interview. */
  id: string;
  /** form: asks for another form · mail: needs a look (see what) · ack: the company has the application · interview. */
  kind?: "form" | "mail" | "ack" | "interview";
  what?: string;
  /** The judge is at least 95 % sure of `what`. */
  sure?: boolean;
  /** The posting, to find its 投遞表單 row. */
  url?: string;
  /** "2027-01-01T13:40" */
  date: string;
  subject: string;
  company: string;
  title: string;
  /** Dashboard application key; null = no application found for it. */
  jd: string | null;
  status: string;
  /** Only an address on a known recruiting or form service; "" = open the mail. */
  link: string;
  /** When the candidate marked it as filled in. */
  done: string | null;
}

export interface FormMailList {
  /** Last time the mailbox was read; null = never. */
  checked: string | null;
  items: FormMail[];
  /** Applications without an answer for more than 10 days (and up to 45). */
  followups?: number;
}
