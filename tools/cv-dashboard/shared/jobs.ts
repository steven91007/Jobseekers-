// One list of jobs for the 職缺 page: the 投遞表單 rows, plus the 每日職缺 / 興趣職缺 / PhD posts that have no application yet.
import type { DailyRow, InterestRow, PhdRow, SubmissionRow } from "./pipeline.js";

export type Region = "taiwan" | "overseas" | "phd";
export type Stage = "new" | "prep" | "sent" | "active" | "closed";

export interface Job {
  key: string;
  region: Region;
  stage: Stage;
  /** Shown status, e.g. 履歷送出 or 還沒做履歷. */
  status: string;
  country: string;
  city: string;
  company: string;
  title: string;
  url: string;
  date: string;
  score: number | null;
  sub?: SubmissionRow;
  daily?: DailyRow;
  interest?: InterestRow;
  phd?: PhdRow;
}

const COUNTRY_ZH: Record<string, string> = {
  taiwan: "台灣", 臺灣: "台灣", germany: "德國", "united kingdom": "英國", uk: "英國", netherlands: "荷蘭", "the netherlands": "荷蘭", ireland: "愛爾蘭",
  australia: "澳洲", "united arab emirates": "阿聯酋", uae: "阿聯酋", "united states": "美國", usa: "美國", canada: "加拿大", 未註明: "",
};
const TAIWAN = /taiwan|taipei|hsinchu|taichung|tainan|kaohsiung|taoyuan|台灣|臺灣|[台臺][北中南東]|新[北竹]|高雄|桃園|基隆|苗栗|彰化|雲林|嘉義|屏東|宜蘭|花蓮|南投/i;
const TAIWAN_SITE = /^https?:\/\/(?:[\w-]+\.)*(?:104\.com\.tw|1111\.com\.tw|cake\.me|cakeresume\.com|yourator\.co)\//i;
const PHD = /\bph\.?\s?-?d\b|(?<!post)(?<!post-)\bdoctoral\b|doktorand|promotionsstelle|promovend|博士(?!後)/i;

export const isPhd = (title: string) => PHD.test(title);
export const countryZh = (c: string | undefined): string => COUNTRY_ZH[(c ?? "").trim().toLowerCase()] ?? (c ?? "").trim();

/** Places as people write them in the older rows: a city, a code, "Germany (hybrid)". */
const PLACES: [string, RegExp][] = [
  ["德國", /german|deutsch|德國|berlin|(?<!都)柏林|m(?:unich|ünchen)|慕尼黑|明興|hamburg|漢堡|dresden|darmstadt|frankfurt|法蘭克福|köln|cologne|科隆|stuttgart|baden|nordrhein|北萊茵|hess|赫森|leipzig|bonn|d[üu]sseldorf|karlsruhe|heidelberg|n[üu]rnberg|aachen|亞琛|hannover|bayern|巴伐利亞/i],
  ["荷蘭", /\bNL\b|netherlands|荷蘭|amsterdam|阿姆斯特丹|utrecht|rotterdam|鹿特丹|eindhoven|hague|海牙|delft|leiden|hilversum|groningen/i],
  ["英國", /\bUK\b|united kingdom|england|英國|london|倫敦|manchester|cambridge/i],
  ["愛爾蘭", /ireland|愛爾蘭|dublin|都柏林/i],
  ["澳洲", /australia|澳洲|sydney|melbourne|雪梨|墨爾本/i],
  ["阿聯酋", /\bUAE\b|united arab emirates|阿聯酋|abu[ -]?dhabi|阿布達比|阿布扎比|dubai|杜拜/i],
  ["捷克", /czech|捷克|prague|布拉格/i],
];
const placeIn = (text: string) => PLACES.find(([, re]) => re.test(text))?.[0] ?? "";

/** 台灣 or another country in Chinese; "" when nothing says where the job is. */
export function countryOf(r: { country?: string; city?: string; url?: string; app_dir?: string }): string {
  const c = countryZh(r.country);
  if (TAIWAN.test(c)) return "台灣";
  if (placeIn(c)) return placeIn(c);
  if (c && !/remote|遠端|office|hybrid|on-?site/i.test(c)) return c;
  if (TAIWAN.test(r.city ?? "") || /\/Taiwan\//.test(r.app_dir ?? "") || TAIWAN_SITE.test(r.url ?? "")) return "台灣";
  return placeIn(r.city ?? "");
}

/** The same posting under two addresses: tracking parameters, www, a final slash. */
export function urlKey(url: string): string {
  try {
    const li = /linkedin\.com\/jobs\/view\/(?:[^/?#]*-)?(\d+)/.exec(url) ?? /linkedin\.com\/jobs\/.*[?&]currentJobId=(\d+)/.exec(url);
    if (li) return `li:${li[1]}`;
    const u = new URL(url);
    for (const k of [...u.searchParams.keys()]) if (/^(utm_\w+|gh_src|src|source|ref|refid|trk|trackingid|jobsource|lipi|fbclid|gclid)$/i.test(k)) u.searchParams.delete(k);
    u.searchParams.sort();
    const route = /^#(?!:~:)(?:!?\/|.*\d)/.test(u.hash) ? u.hash : ""; // a job named only after the # (single-page career sites)
    return `${u.hostname.replace(/^www\./, "")}${u.pathname.replace(/\/+$/, "")}${u.search}${route}`;
  } catch {
    return url.trim();
  }
}

export function stageOf(status: string): Stage {
  if (!status || /準備中/.test(status)) return "prep";
  if (/拒絕|不考慮|已關閉/.test(status)) return "closed";
  return /履歷送出/.test(status) ? "sent" : "active";
}

const num = (s: unknown): number | null => (s === "" || s == null || Number.isNaN(Number(s)) ? null : Number(s));
/** "Munich, Germany" → munich, germany; 未註明 → nothing. */
const places = (s: string) => (s ?? "").toLowerCase().split(/[,/();·|]+/).map((x) => x.trim()).filter((x) => x && x !== "未註明");
/** Nothing known on one side, or a place in common. */
const agree = (a: string, b: string) => !places(a).length || !places(b).length || places(a).some((x) => places(b).includes(x));
const RANK: Record<Stage, number> = { closed: 0, new: 1, prep: 2, sent: 3, active: 4 };
const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

/** Where a posting without an application stands. */
function leadStage(state: string, decision = ""): Pick<Job, "stage" | "status"> {
  if (decision === "否") return { stage: "closed", status: "不投" };
  if (state === "略過") return { stage: "closed", status: "略過" };
  if (state === "失敗") return { stage: "new", status: "履歷沒有做成" };
  if (state === "已投遞") return { stage: "sent", status: "已送出" };
  if (state === "已產 CV") return { stage: "prep", status: "待投遞" };
  return { stage: "new", status: decision === "是" || state === "待產 CV" ? "排隊做履歷" : decision ? "等你決定" : "還沒做履歷" };
}

/** The Sheet's words → the words of the stage tiles. */
export const STATUS: Record<string, string> = { 準備中: "待投遞", 履歷送出: "已送出" };

/** `least`: 興趣職缺 rows under this score are left out like in the Sheet, unless their CV is still to be made. */
export function mergeJobs(subs: SubmissionRow[], daily: DailyRow[], interest: InterestRow[], phd: PhdRow[], least = 7): Job[] {
  const jobs: Job[] = subs.map((s) => ({
    key: `s${s.row}`, region: "overseas", stage: stageOf(s.status), status: STATUS[s.status] ?? (s.status || "待投遞"), country: countryOf(s), city: s.city, company: s.company,
    title: s.title, url: s.url, date: s.date, score: null, sub: s,
  }));
  const byUrl = new Map<string, Job>();
  const phdUrls = new Set(phd.map((p) => urlKey(p.url)));
  const byRow = new Map<number, Job>();
  for (const j of jobs) {
    if (j.url) byUrl.set(urlKey(j.url), j);
    byRow.set(Number(j.sub!.row), j);
  }
  /** The application of a posting: the same address, else the 投遞表單 row its link names (when the company agrees),
   *  else the same company and title. */
  const find = (r: DailyRow | InterestRow) => {
    const hit = byUrl.get(urlKey(r.url));
    if (hit) return hit;
    const linked = byRow.get(Number(/[?&#]range=A(\d+)/.exec(r.submission_row_url ?? "")?.[1]));
    if (linked && (!r.company || same(linked.company, r.company))) return linked;
    if (!r.company || !r.title) return undefined;
    const alike = jobs.filter((j) => j.sub && same(j.company, r.company) && same(j.title, r.title));
    // the same title in another city or country is another job; two candidates = no guess
    const [one] = alike;
    return alike.length === 1 && agree(one.country, countryOf(r)) && agree(one.city, r.city) ? one : undefined;
  };
  const add = (r: DailyRow | InterestRow, field: "daily" | "interest") => {
    const hit = find(r);
    const score = num(r.score);
    if (hit) {
      if (field === "daily") hit.daily = r as DailyRow;
      else hit.interest = r as InterestRow;
      hit.score ??= score;
      hit.country ||= countryOf(r);
      if (!hit.sub) {
        // the same posting in both tabs: the one that got further says where it stands
        const at = leadStage(r.state);
        const stopped = hit.daily?.decision === "否" || (hit.daily?.state === "略過" && at.stage === "new" && r.state !== "待產 CV");
        if (RANK[at.stage] > RANK[hit.stage] && (!stopped || at.stage === "sent")) Object.assign(hit, at);
      } else if (field === "daily" && hit.stage === "prep" && (r as DailyRow).decision === "否") Object.assign(hit, { stage: "closed", status: "不投" });
      return;
    }
    if (field === "interest" && score !== null && score < least && !["", "待產 CV"].includes(r.state) && !phdUrls.has(urlKey(r.url))) return;
    const j: Job = {
      key: `${field[0]}${urlKey(r.url)}`, region: "overseas", ...leadStage(r.state, field === "daily" ? (r as DailyRow).decision : ""), country: countryOf(r), city: r.city,
      company: r.company, title: r.title, url: r.url, date: r.date, score, [field]: r,
    };
    jobs.push(j);
    byUrl.set(urlKey(r.url), j);
  };
  for (const r of daily) add(r, "daily");
  for (const r of interest) add(r, "interest");
  for (const p of phd) {
    const hit = byUrl.get(urlKey(p.url));
    if (hit) {
      hit.phd = p;
      hit.score = num(p.score) ?? hit.score; // the score for a doctorate, like its neighbours in the list
      hit.country ||= countryZh(p.country);
      hit.company ||= p.university; // a link just added to 興趣職缺 has no name yet
      hit.title ||= p.title;
      hit.date ||= p.posted || p.seen;
      continue;
    }
    const j: Job = {
      key: `p${urlKey(p.url)}`, region: "phd", stage: "new", status: "還沒申請", country: countryZh(p.country), city: "", company: p.university, title: p.title, url: p.url,
      date: p.posted || p.seen, score: num(p.score), phd: p,
    };
    jobs.push(j);
    byUrl.set(urlKey(p.url), j);
  }
  for (const j of jobs) j.region = j.phd || PHD.test(j.title) ? "phd" : j.country === "台灣" ? "taiwan" : "overseas";
  return jobs;
}
