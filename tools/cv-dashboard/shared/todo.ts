// The bell: what the candidate has to do now, from the kept mails and interviews and the statuses in 投遞表單.
import { FILL_LABEL, fillGroup, type Fill } from "./fills.js";
import { stageOf, urlKey } from "./jobs.js";
import type { FormMail, FormMailList, SubmissionRow } from "./pipeline.js";

export type TodoType = "interview" | "offer" | "invite" | "fill" | "stuck" | "form" | "reply" | "request" | "rejection" | "status";

export interface Todo {
  key: string;
  /** Auto fill: questions still open. */
  blank?: number;
  type: TodoType;
  /** Entry to mark as done; null = it goes away when the status is changed. */
  id: string | null;
  company: string;
  title: string;
  /** What to do, in one sentence. */
  text: string;
  date: string;
  /** The form, when its address is known. */
  link: string;
  mail: string | null;
  jd: string | null;
  /** The 投遞表單 row whose status is to be changed, and the status it gets. */
  sub: { row: number; url: string; status: string; to: "履歷送出" | "被拒絕" } | null;
}

export interface TodoList {
  checked: string | null;
  items: Todo[];
  followups: number;
}

const TEXT: Record<TodoType, string> = {
  interview: "準備面試",
  offer: "公司來信談 offer,看信後回覆",
  invite: "公司來信安排面試,看信後回覆時間",
  fill: "自動填表好了,請確認後送出",
  stuck: "自動填表卡住了",
  form: "填公司寄來的補充表單",
  reply: "面試中的公司來信,看看是不是結果或下一步",
  request: "公司要你補資料或做測驗,看信後回覆",
  rejection: "可能是拒絕信,看信後更新狀態",
  status: "公司已經收到你的申請,把狀態改成「已送出」",
};
const SURE_REJECTION = "公司拒絕了,把狀態改成「被拒絕」";
const ORDER = Object.keys(TEXT) as TodoType[];
const MAIL: Record<string, TodoType> = { offer: "offer", interview: "invite", request: "request", rejection: "rejection" };

const typeOf = (m: FormMail): TodoType => (m.kind === "interview" ? "interview" : m.kind === "mail" ? (MAIL[m.what ?? ""] ?? "reply") : "form");

/** ISO time → the local time the mails use. */
const local = (iso: string) => (iso ? new Date(iso).toLocaleString("sv-SE").replace(" ", "T").slice(0, 16) : "");

/** now: local time as "2027-01-01T13:40". */
export function todos(list: FormMailList, subs: SubmissionRow[], now: string, fills: Fill[] = []): TodoList {
  const items: Todo[] = [];
  const mailed = new Set<string>(), prep = new Set<string>();
  for (const m of [...list.items].sort((a, b) => b.date.localeCompare(a.date))) {
    const sub = (m.url ? subs.find((s) => s.url && urlKey(s.url) === urlKey(m.url!)) : undefined) ?? subs.find((s) => s.company === m.company && s.title === m.title);
    const status = sub?.status ?? m.status;
    if (m.kind !== "interview" && stageOf(status) === "closed") continue;
    const base = { company: m.company, title: m.title || (m.kind === "interview" ? m.subject : ""), date: m.date, jd: m.jd };
    const mail = m.kind === "interview" ? null : `https://mail.google.com/mail/#all/${m.id}`;
    // a mail thread of one company is one thing to do: its newest mail (also when that one is done)
    const same = `${m.company}|${m.title}`;
    const older = m.kind === "mail" && mailed.has(same);
    if (m.kind === "mail") mailed.add(same);
    if (m.kind !== "ack" && !m.done && !older && !(m.kind === "interview" && m.date.slice(0, 10) < now.slice(0, 10))) {
      const type = typeOf(m);
      items.push({ ...base, key: m.id, type, id: m.id, text: type === "rejection" && m.sure ? SURE_REJECTION : TEXT[type], link: m.link, mail,
        sub: type === "rejection" && sub ? { row: Number(sub.row), url: sub.url, status: sub.status, to: "被拒絕" } : null });
    }
    if ((m.kind === "ack" || m.kind === "form" || !m.kind) && sub && stageOf(sub.status) === "prep" && !prep.has(same)) {
      prep.add(same);
      items.push({ ...base, key: `status-${sub.row}`, type: "status", id: null, text: TEXT.status, link: "", mail, sub: { row: Number(sub.row), url: sub.url, status: sub.status, to: "履歷送出" } });
    }
  }
  for (const f of fills) {
    const group = fillGroup(f.state);
    if (f.dismissed || (group !== "confirm" && group !== "stuck")) continue;
    // sent or ended by hand meanwhile: nothing to confirm any more
    const row = subs.find((s) => s.jd === f.jd);
    if (row && stageOf(row.status) !== "prep") continue;
    const text = group === "stuck" ? `自動填表:${FILL_LABEL[f.state]}` : f.blank ? `自動填表好了,還有 ${f.blank} 題要你回答,再確認送出` : TEXT.fill;
    items.push({ key: `fill-${f.jd}`, type: group === "confirm" ? "fill" : "stuck", id: null, company: f.company, title: f.title, text, date: local(f.at), link: "", mail: null, jd: f.jd, sub: null, blank: f.blank });
  }
  const soonest = (a: Todo, b: Todo) => (a.type === "interview" ? a.date.localeCompare(b.date) : b.date.localeCompare(a.date));
  items.sort((a, b) => ORDER.indexOf(a.type) - ORDER.indexOf(b.type) || soonest(a, b));
  return { checked: list.checked, items, followups: list.followups ?? 0 };
}
