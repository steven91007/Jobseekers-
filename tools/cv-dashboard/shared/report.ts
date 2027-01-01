// The numbers of the 統計 page, from the history database (tracker_db.py dump). Counted per application, by the furthest
// stage that is on record: a rejection after the first interview still counts as an interview reached. Applications still
// waiting are never counted as failed.
import { countryOf, isPhd, type Region } from "./jobs.js";

export interface StageEvent {
  id: number;
  status: string;
  /** null: nobody wrote the day down. */
  date: string | null;
  /** The day the change was noticed, not a written one. */
  seen: boolean;
  source: "web" | "mail" | "sheet" | "import";
  note: string;
}
export interface Interview {
  round: number;
  held_on: string | null;
  format: string;
  interviewer: string;
  notes: string;
  feedback: string;
  reflection: string;
  rating: number | null;
}
export interface TrackedApp {
  id: number;
  url: string;
  company: string;
  title: string;
  city: string;
  country: string;
  type: string;
  source: string;
  app_dir: string;
  status: string;
  tab: string;
  events: StageEvent[];
  interviews: Interview[];
}
export interface TrackerDump {
  applications: TrackedApp[];
  synced_at: string | null;
}

export const ROUNDS = ["第一關面試", "第二關面試", "第三關面試", "第四關面試", "第五關面試"];
const OFFER = "收到Offer";
const ENDS = ["被拒絕", "主動拒絕", "職缺已關閉", "不考慮", "結束追蹤"];

export interface Progress {
  sent: boolean;
  /** Highest interview round on record, 0 = none. */
  round: number;
  offer: boolean;
  /** How it ended; "" = still open. */
  end: "" | "rejected" | "withdrawn" | "ended";
  sentOn: string | null;
  firstOn: string | null;
  rejectedOn: string | null;
}

export function progress(a: TrackedApp): Progress {
  const has = (s: string) => a.events.find((e) => e.status === s);
  const round = ROUNDS.reduce((n, s, i) => (a.status === s || has(s) ? i + 1 : n), 0);
  const offer = a.status === OFFER || Boolean(has(OFFER));
  const rejected = has("被拒絕");
  const closed = ENDS.find((s) => a.status === s || has(s));
  return {
    // a rejection only follows an application, also when nobody wrote down that it was sent
    sent: a.status === "履歷送出" || Boolean(has("履歷送出")) || round > 0 || offer || a.status === "被拒絕" || Boolean(rejected),
    round,
    offer,
    end: !closed ? "" : closed === "被拒絕" ? "rejected" : closed === "主動拒絕" || closed === "不考慮" ? "withdrawn" : "ended",
    sentOn: has("履歷送出")?.date ?? null,
    firstOn: ROUNDS.map((s) => has(s)?.date).find(Boolean) ?? null,
    rejectedOn: rejected?.date ?? null,
  };
}

export const regionOf = (a: TrackedApp): Region => (isPhd(a.title) ? "phd" : countryOf(a) === "台灣" ? "taiwan" : "overseas");

export interface Step {
  from: string;
  to: string;
  /** Applications that got to `from`. */
  reached: number;
  advanced: number;
  /** Ended at `from`: rejected, withdrawn, tracking stopped. */
  stopped: number;
  waiting: number;
  /** advanced ÷ reached. */
  rate: number | null;
  /** advanced ÷ (advanced + stopped): only the ones with an answer. */
  answered: number | null;
}
const ratio = (a: number, b: number) => (b ? a / b : null);

/** 已送出 → 第一關 → 第二關 … as far as anybody got, then 有面試 → Offer. An offer without the next round on record is not counted
 *  as having passed it: that application leaves the step instead. */
export function funnel(apps: TrackedApp[]): Step[] {
  const sent = apps.map(progress).filter((p) => p.sent);
  const step = (from: string, to: string, at: Progress[], passed: (p: Progress) => boolean): Step => {
    const up = at.filter(passed).length;
    const stopped = at.filter((p) => !passed(p) && p.end).length;
    return { from, to, reached: at.length, advanced: up, stopped, waiting: at.length - up - stopped, rate: ratio(up, at.length), answered: ratio(up, up + stopped) };
  };
  const top = Math.max(1, ...sent.map((p) => p.round));
  const steps = ROUNDS.slice(0, top).map((to, k) =>
    step(k ? ROUNDS[k - 1] : "履歷送出", to, sent.filter((p) => p.round > k || (p.round === k && !p.offer)), (p) => p.round > k));
  return [...steps, step("有面試", OFFER, sent.filter((p) => p.round || p.offer), (p) => p.offer)];
}

const gap = (a: string | null, b: string | null) => (a && b && b >= a ? Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000) : null);
export function spread(days: (number | null)[]): { n: number; median: number | null; p75: number | null } {
  const d = days.filter((x): x is number => x !== null).sort((a, b) => a - b);
  const at = (q: number) => (d.length ? d[Math.min(d.length - 1, Math.ceil(q * d.length) - 1)] : null);
  return { n: d.length, median: at(0.5), p75: at(0.75) };
}

export interface Group {
  name: string;
  sent: number;
  interviews: number;
  offers: number;
  rejected: number;
  waiting: number;
}
export function groupBy(apps: TrackedApp[], name: (a: TrackedApp, p: Progress) => string): Group[] {
  const out = new Map<string, Group>();
  for (const a of apps) {
    const p = progress(a);
    if (!p.sent) continue;
    const k = name(a, p);
    const g = out.get(k) ?? { name: k, sent: 0, interviews: 0, offers: 0, rejected: 0, waiting: 0 };
    g.sent++;
    if (p.round || p.offer) g.interviews++;
    if (p.offer) g.offers++;
    if (p.end === "rejected") g.rejected++;
    if (!p.end && !p.offer) g.waiting++;
    out.set(k, g);
  }
  return [...out.values()];
}

/** Everything the page shows for one set of applications. `today`: YYYY-MM-DD. */
export function report(apps: TrackedApp[], today: string) {
  const all = apps.map((a) => ({ a, p: progress(a) }));
  const sent = all.filter((x) => x.p.sent);
  const quiet = sent.filter((x) => !x.p.round && !x.p.end && !x.p.offer && x.p.sentOn && (gap(x.p.sentOn, today) ?? 0) >= 30).length;
  return {
    sent: sent.length,
    interviews: sent.filter((x) => x.p.round || x.p.offer).length,
    offers: sent.filter((x) => x.p.offer).length,
    rejected: sent.filter((x) => x.p.end === "rejected").length,
    waiting: sent.filter((x) => !x.p.end && !x.p.offer).length,
    /** Sent at least 30 days ago, no answer on record. */
    quiet,
    preparing: all.filter((x) => !x.p.sent && !x.p.end).length,
    /** The posting closed or was dropped before it was sent. */
    missed: all.filter((x) => !x.p.sent && x.p.end).length,
    undated: sent.filter((x) => !x.p.sentOn).length,
    funnel: funnel(apps),
    toInterview: spread(sent.map((x) => gap(x.p.sentOn, x.p.firstOn))),
    toRejection: spread(sent.filter((x) => !x.p.round).map((x) => gap(x.p.sentOn, x.p.rejectedOn))),
    months: groupBy(apps, (_, p) => p.sentOn?.slice(0, 7) ?? "日期未記錄").sort((a, b) => a.name.localeCompare(b.name)),
    countries: groupBy(apps, (a) => countryOf(a) || "未註明").sort((a, b) => b.sent - a.sent),
  };
}
