// 職缺 (#/): every job in one list with where its application stands — 每日職缺 and 投遞表單 together, the 興趣職缺 and
// PhD posts that have no application yet too. Switch 台灣 / 海外 / 博士 at the top, then filter by stage.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { STATUS, countryZh, mergeJobs, urlKey, type Job, type Region, type Stage } from "../../shared/jobs";
import { STATUSES, type Decision, type PhdRow } from "../../shared/pipeline";
import { fillGroup, type Fill } from "../../shared/fills";
import type { TrackedApp } from "../../shared/report";
import { api } from "../api";
import { ApplyButton } from "./ApplyBits";
import { ApplyDesk } from "./ApplyDesk";
import { BulkBar, FillBadge, FillBar, FillPanel, confirmText, useFills } from "./FillPanel";
import { FormMailPanel } from "./FormMailPanel";
import { HistoryPanel } from "./HistoryPanel";
import { MakeCvButton, useMakeJobs } from "./MakeButtons";
import { LinkOrText, NoteEdit, ReferralList, Updating, errText, referralTone, sheetLink, statusTone, typeTone, useList } from "./pipelineBits";
import { STATUS_CHANGED, TODO_CHANGED, changed } from "./TodoBell";
import { Badge, Modal, scoreColor } from "./ui";

const REGIONS: { id: Region; label: string; hint: string }[] = [
  { id: "overseas", label: "海外", hint: "台灣以外的工作" },
  { id: "taiwan", label: "台灣", hint: "台灣的工作" },
  { id: "phd", label: "博士", hint: "德國、荷蘭的博士職缺" },
];
const STAGES: { id: Stage; label: string; hint: string }[] = [
  { id: "new", label: "新職缺", hint: "還沒做履歷" },
  { id: "prep", label: "待投遞", hint: "履歷做好了,還沒送出" },
  { id: "sent", label: "已送出", hint: "等公司回覆" },
  { id: "active", label: "面試中", hint: "面試或 offer" },
  { id: "closed", label: "已結束", hint: "被拒絕、不投或已關閉" },
];
type SortKey = "new" | "fit" | "ats" | "deadline" | "company";
const atsOf = (j: Job) => (j.sub && j.sub.ats !== "" && j.sub.ats != null && !Number.isNaN(Number(j.sub.ats)) ? Number(j.sub.ats) : null);
/** One scale for the sort: the score of the posting, else the ATS score, else the PhD fit. */
const fitOf = (j: Job) => j.score ?? (j.phd ? (j.phd.fit === "高" ? 8 : 5) : (atsOf(j) ?? -10) / 10);
const newest = (a: Job, b: Job) => b.date.localeCompare(a.date) || Number(b.sub?.row ?? 0) - Number(a.sub?.row ?? 0);
const SORTS: Record<SortKey, { label: string; cmp: (a: Job, b: Job) => number }> = {
  new: { label: "最新優先", cmp: newest },
  fit: { label: "評分高到低(沒評分的看 ATS)", cmp: (a, b) => fitOf(b) - fitOf(a) || newest(a, b) },
  ats: { label: "ATS 高到低", cmp: (a, b) => (atsOf(b) ?? -1) - (atsOf(a) ?? -1) || newest(a, b) },
  deadline: { label: "快截止優先", cmp: (a, b) => (a.phd?.deadline || "9999").localeCompare(b.phd?.deadline || "9999") || newest(a, b) },
  company: { label: "公司名稱", cmp: (a, b) => a.company.localeCompare(b.company, "zh-Hant") },
};

/** Only posts nobody acted on: an application never disappears. */
const needsGerman = (j: Job) => j.phd?.german === "要求德語" && !j.sub && !j.interest;

interface Filter {
  region: Region;
  stage: Stage | "all";
  country: string;
  q: string;
  sort: SortKey;
  /** Also the PhD posts that ask for German (left out like the daily run does). */
  german: boolean;
  /** Only the PhD posts that say German is not needed. */
  noGerman: boolean;
}
const START: Filter = { region: "overseas", stage: "all", country: "", q: "", sort: "new", german: false, noGerman: false };
const FILTER_KEY = "cvd-jobs-filter";
const PAGE = 40;
const UNKNOWN = "國家未註明";

/** The filter survives a visit to a CV page and back (this browser tab only). */
function savedFilter(): Filter {
  try {
    const f = { ...START, ...(JSON.parse(sessionStorage.getItem(FILTER_KEY) ?? "{}") as Partial<Filter>) };
    return {
      ...f,
      region: REGIONS.some((r) => r.id === f.region) ? f.region : START.region,
      stage: STAGES.some((s) => s.id === f.stage) ? f.stage : "all",
      sort: f.sort in SORTS ? f.sort : "new",
    };
  } catch {
    return START;
  }
}

const TONE: Partial<Record<Stage, string>> = { new: "badge-info", prep: "badge-warn", sent: "badge-info" };
const toneOf = (j: Job) => TONE[j.stage] ?? (j.sub ? statusTone(j.sub.status) : "badge-neutral");
const OPEN_LABEL: Record<Stage, string> = { new: "詳細", prep: "詳細", sent: "查看進度", active: "查看進度", closed: "查看紀錄" };

/** German for a PhD post, as the candidate has to read it: label and tone. */
function germanOf(p: PhdRow): { label: string; tone: string } {
  if (p.german === "未要求德語") return { label: "不需德語", tone: "badge-ok" };
  if (p.german === "德語加分") return { label: "德語加分,非必要", tone: "badge-ok" };
  if (p.german === "要求德語") return { label: `需要德語${p.level ? ` ${p.level}` : ""}`, tone: "badge-bad" };
  if (p.german === "德文公告,沒寫明") return { label: "德文公告,沒寫要不要德語", tone: "badge-warn" };
  return { label: "德語待確認", tone: "badge-warn" };
}

/** Deadline and language of a PhD post: what can rule it out, as labels. */
function PhdLimits({ p }: { p: PhdRow }) {
  const days = p.deadline ? Math.round((Date.parse(p.deadline) - Date.parse(new Date().toLocaleDateString("sv-SE"))) / 86_400_000) : null;
  return (
    <span className="phd-limits">
      {days === null ? <Badge>截止日未標示</Badge> : <Badge tone={days <= 7 ? "badge-bad" : days <= 21 ? "badge-warn" : "badge-neutral"}>{days === 0 ? "今天截止" : days <= 21 ? `剩 ${days} 天` : `截止 ${p.deadline}`}</Badge>}
      <Badge tone={germanOf(p).tone}>{germanOf(p).label}</Badge>
    </span>
  );
}

/** 想申請: the PhD post goes to 興趣職缺, whose run reads, scores and prepares it. */
function PhdAdd({ p, onAdded }: { p: PhdRow; onAdded: () => void }) {
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const add = async () => {
    setBusy(true);
    setErr(null);
    try {
      const r = await api.pipelineAddInterest(p.url, "博士職缺");
      if (!r.added.length && r.skipped[0]?.reason !== "duplicate") throw new Error(r.skipped[0]?.reason ?? "沒有加入");
      setAsk(false);
      onAdded();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button className="btn-sm btn-primary" onClick={() => (setErr(null), setAsk(true))}>
        想申請
      </button>
      {ask && (
        <Modal
          title={`想申請 · ${p.university}`}
          onClose={() => setAsk(false)}
          closeLabel="取消"
          actions={
            <button className="btn-primary btn-sm" onClick={add} disabled={busy}>
              {busy ? "加入中…" : "加入"}
            </button>
          }
        >
          <p>會加到「興趣職缺」。下一次每日流程(午夜)會讀職缺、評分,並做履歷和求職信,會用到 Claude 額度。</p>
          {germanOf(p).tone !== "badge-ok" && <p className="badge-warn make-note">{germanOf(p).label}。確定需要德語的職缺會被略過。</p>}
          {err && <div className="error">{err}</div>}
        </Modal>
      )}
    </>
  );
}

/** 狀態 as a menu: shown at once, written to the Sheet in the background. A posting without an application waits for its row. */
function StatusSelect({ j, onPick }: { j: Job; onPick: (status: string) => Promise<void> }) {
  const now = j.sub ? j.sub.status || "準備中" : "";
  const [saving, setSaving] = useState<string | null>(null);
  const change = async (status: string) => {
    setSaving(status);
    await onPick(status);
    setSaving(null);
  };
  return (
    <span className="status-pick">
      <select
        className={j.sub ? toneOf(j) : "badge-neutral"}
        value={saving ?? now}
        disabled={saving !== null && !j.sub}
        onChange={(e) => void change(e.target.value)}
        aria-label={`${j.company}的投遞狀態`}
        title="改了就直接寫進 Google Sheet"
        aria-busy={saving !== null}
      >
        {!j.sub && <option value="">改狀態…</option>}
        {(STATUSES.includes(now) || !now ? STATUSES : [now, ...STATUSES]).map((s) => (
          <option key={s} value={s}>
            {STATUS[s] ?? s}
          </option>
        ))}
      </select>
      {saving !== null && <span className="muted">儲存中…</span>}
    </span>
  );
}

interface Save {
  saving?: Decision;
  error?: string;
}

interface ItemProps {
  j: Job;
  make: ReturnType<typeof useMakeJobs>;
  sheetUrl: string | null;
  /** The decision of this row being saved, or why it was not. */
  save?: Save;
  onDecide: (url: string, d: Decision) => void;
  onNote: (url: string, note: string) => Promise<void>;
  onChanged: () => void;
  onStatus: (j: Job, status: string) => Promise<void>;
  history?: TrackedApp;
  onHistory: () => void;
  onOpenRun?: (jd: string, runId: string) => void;
  open: boolean;
  onToggle: () => void;
  fill?: Fill;
  runsKey: string;
  onFilled: () => void;
  /** Choosing several to fill: whether this one is taken; null = it cannot be. */
  picking: boolean;
  pick?: { on: boolean; full: boolean; set: (on: boolean) => void } | null;
}

/** An application whose form can be filled now. */
const fillable = (j: Job, f?: Fill) => !!j.sub?.jd && j.stage === "prep" && (!f || ["failed", "lost", "submit_failed", "blocked_login", "blocked_captcha", "blocked_mfa"].includes(f.state));

function JobItem({ j, make, sheetUrl, save, onDecide, onNote, onChanged, onStatus, history, onHistory, onOpenRun, open, onToggle, fill, runsKey, onFilled, pick, picking }: ItemProps) {
  const { sub, daily, interest, phd } = j;
  const lead = daily ?? interest;
  const ats = atsOf(j);
  const mode = sub?.mode || lead?.mode || "";
  const where = [j.city && j.city !== "未註明" && countryZh(j.city) !== j.country ? j.city : "", mode === "未註明" ? "" : mode].filter(Boolean).join(" · ");
  const refs = sub?.referrals?.length ?? 0;
  const type = sub?.type || lead?.type || "";
  const jd = sub?.jd;
  const ready = fill?.state === "filled_awaiting_confirm" && j.stage === "prep";
  const openLabel = open ? "收起" : ready ? confirmText(fill!) : OPEN_LABEL[j.stage];
  const decided = daily?.decision === "是" || daily?.decision === "否";
  const choice = daily && (
    <span className="job-choice">
      {(["是", "否"] as const).map((d) => (
        <button
          key={d}
          className={`btn-sm pipe-dec ${d === "是" ? "yes" : "no"}`}
          aria-pressed={daily.decision === d}
          disabled={save?.saving !== undefined}
          onClick={() => onDecide(daily.url, daily.decision === d ? "未確認" : d)}
          title={daily.decision === d ? "再按一次取消這個決定" : d === "是" ? "要投:每日流程會做履歷" : "不投:移到「已結束」"}
        >
          {save?.saving === d ? "儲存中…" : d === "是" ? "要投" : "不投"}
        </button>
      ))}
    </span>
  );
  return (
    <article className={`sub-item stage-${j.stage}${open ? " open" : ""}`} data-jd={jd || undefined}>
      <div className="sub-row">
        {pick && (
          <label className="sub-pick">
            <input type="checkbox" checked={pick.on} disabled={!pick.on && pick.full} onChange={(e) => pick.set(e.target.checked)} aria-label={`選 ${j.company} ${j.title} 填表`} />
          </label>
        )}
        <button className="sub-toggle" onClick={onToggle} aria-expanded={open}>
          {j.score !== null ? (
            <span className="sub-ats" title="職缺評分(滿分 10)">
              <b style={{ color: scoreColor(j.score * 10) }}>{j.score}</b>
              <small>/10</small>
            </span>
          ) : phd ? (
            <span className="sub-ats" title="和 AI、資工的相關程度(用關鍵字判斷)">
              <b style={{ color: scoreColor(phd.fit === "高" ? 80 : 60) }}>{phd.fit}</b>
              <small>相關</small>
            </span>
          ) : (
            <span className="sub-ats" title="ATS 分數">
              <b style={{ color: scoreColor(ats) }}>{ats == null ? "—" : Math.round(ats)}</b>
              <small>ATS</small>
            </span>
          )}
          <span className="sub-text">
            <span className="sub-company">{j.company || "(未填公司)"}</span>
            <span className="sub-title">{j.title || j.url}</span>
            <span className="sub-meta">
              {j.region !== "taiwan" && <span className="sub-country">{j.country || UNKNOWN}</span>}
              {[where, j.date].filter(Boolean).join(" · ")}
            </span>
            {phd && <PhdLimits p={phd} />}
          </span>
          <span className="sub-state">
            {(!j.sub || j.status === "不投") && <Badge tone={toneOf(j)}>{j.status}</Badge>}
            {fill && (j.stage === "prep" || fillGroup(fill.state) === "working") && <FillBadge f={fill} />}
            {sub?.referral_status ? (
              <Badge tone={referralTone(sub.referral_status)}>內推 {sub.referral_status}</Badge>
            ) : (
              refs > 0 && <span className="sub-refs">內推 {refs} 位</span>
            )}
          </span>
          <span className="sub-chevron" aria-hidden>
            ›
          </span>
        </button>
        <div className="sub-links">
          {sub && <StatusSelect j={j} onPick={(s) => onStatus(j, s)} />}
          {j.url && (
            <a className="btn btn-sm" href={j.url} target="_blank" rel="noreferrer">
              職缺 ↗
            </a>
          )}
          {jd && !open && !picking && fillable(j, fill) && <ApplyButton lazy jd={jd} company={j.company} onStarted={onFilled} onRefused={onFilled} />}
          {jd && (
            <button className={`btn-sm${!open && ready ? " btn-primary" : ""}`} onClick={onToggle} aria-expanded={open} aria-label={`${openLabel} ${j.company} ${j.title}`} title="填表、送出、聯絡用人主管都在這裡">
              {openLabel}
            </button>
          )}
          {!sub && daily && !decided && j.stage === "new" && choice}
          {!sub && lead && j.stage === "new" && (decided || !daily) && (
            <MakeCvButton url={lead.url} tab={daily ? "daily" : "interest"} company={j.company || "職缺"} state={lead.state} make={make} />
          )}
          {!sub && !lead && phd && <PhdAdd p={phd} onAdded={onChanged} />}
        </div>
      </div>
      {save?.error && <div className="error job-err">{save.error}</div>}
      {open && (
        <div className="sub-detail">
          {jd && <ApplyDesk jd={jd} company={j.company} title={j.title} runsKey={runsKey} onOpenRun={onOpenRun} onChanged={onFilled} />}
          {(sub?.cv_url || sub?.cover_letter_url) && !jd && (
            <div className="row-actions job-docs">
              {sub.cv_url && (
                <a className="btn btn-sm" href={sub.cv_url} target="_blank" rel="noreferrer">
                  履歷 PDF ↗
                </a>
              )}
              {sub.cover_letter_url && (
                <a className="btn btn-sm" href={sub.cover_letter_url} target="_blank" rel="noreferrer">
                  求職信 PDF ↗
                </a>
              )}
            </div>
          )}
          <div className="pipe-kvs">
            {type && <Badge tone={typeTone(type)}>{type}</Badge>}
            {phd && <Badge>{phd.kind}</Badge>}
            {phd && <Badge>{phd.group}</Badge>}
            {sub?.source && <Badge tone={sub.source === "興趣" ? "badge-warn" : "badge-neutral"}>{sub.source}</Badge>}
            {j.score !== null && ats !== null && <span className="muted">ATS {Math.round(ats)}</span>}
            {(sub?.notion_url || lead?.notion_url) && (
              <a className="notion-link" href={sub?.notion_url || lead?.notion_url} target="_blank" rel="noreferrer">
                Notion ↗
              </a>
            )}
            {sheetLink(sheetUrl, lead?.submission_row_url) && (
              <a className="notion-link" href={sheetLink(sheetUrl, lead?.submission_row_url)!} target="_blank" rel="noreferrer">
                投遞表單 ↗
              </a>
            )}
            {sub && !sub.cv_url && <LinkOrText label="CV" text={sub.cv} />}
            {sub && !sub.cover_letter_url && <LinkOrText label="求職信" text={sub.cover_letter} />}
            {sub && <LinkOrText label="履歷版本" text={sub.resume_version ?? ""} url={sub.resume_version_url} />}
          </div>
          {phd?.reasons && <div className="muted">評分原因:{phd.reasons}</div>}
          {phd && (phd.quote || phd.why) && (
            <div className="muted">
              德語要求:{phd.why}
              {phd.quote && <> 原文:「{phd.quote}」</>}
            </div>
          )}
          {phd?.words && <div className="muted">相關關鍵字:{phd.words}</div>}
          {lead?.reasons && <div className="pipe-reasons">{lead.reasons}</div>}
          {daily ? <NoteEdit value={daily.note} onSave={(n) => onNote(daily.url, n)} /> : interest?.note && <div className="pipe-note-text">備註:{interest.note}</div>}
          {daily && (j.stage === "new" || j.stage === "prep" || daily.decision === "否") && (
            <div className="pipe-actions">
              <span className="muted">要投嗎?</span>
              {choice}
            </div>
          )}
          {!sub && j.url && (
            <div className="pipe-actions">
              <span className="muted">已經自己投了?</span>
              <StatusSelect j={j} onPick={(s) => onStatus(j, s)} />
            </div>
          )}
          {history && <HistoryPanel a={history} onChanged={onHistory} />}
          {sub?.process && (
            <div className="pipe-process">
              <span className="muted">求職過程</span>
              <div>{sub.process}</div>
            </div>
          )}
          {sub && <ReferralList r={sub} onSent={onChanged} />}
          {sub?.app_dir && (
            <div className="pipe-dir">
              <span className="muted">檔案位置</span> <span className="mono faint">{sub.app_dir}</span>
            </div>
          )}
        </div>
      )}
    </article>
  );
}

const loadPhd = async () => ({ ...(await api.pipelinePhd()), sheetUrl: null });

interface Props {
  onOpenRun?: (jd: string, runId: string) => void;
  /** #/job/<jd>: open this application. */
  focus: string | null;
  runs: { jd: string; mode: string; key: string }[];
}

export function JobsView({ onOpenRun, focus, runs }: Props) {
  const [reloadKey, setReloadKey] = useState(0);
  const refresh = useCallback(() => setReloadKey((k) => k + 1), []);
  useEffect(() => {
    window.addEventListener(STATUS_CHANGED, refresh);
    return () => window.removeEventListener(STATUS_CHANGED, refresh);
  }, [refresh]);
  const subs = useList(api.pipelineSubmissions, reloadKey);
  const daily = useList(api.pipelineDaily, reloadKey);
  const interest = useList(api.pipelineInterest, reloadKey);
  const phd = useList(loadPhd, reloadKey);
  const make = useMakeJobs(refresh);
  const [tracked, setTracked] = useState<Map<string, TrackedApp>>(new Map());
  const loadHistory = useCallback(
    () => void api.history().then((d) => setTracked(new Map(d.applications.filter((a) => a.url).map((a) => [urlKey(a.url), a]))), () => undefined), // extra detail: the list works without it
    [],
  );
  useEffect(loadHistory, [loadHistory, reloadKey]);
  const [f, setF] = useState<Filter>(savedFilter);
  const [limit, setLimit] = useState(PAGE);
  const [saves, setSaves] = useState<Record<string, Save>>({});
  const set = (p: Partial<Filter>) => {
    setF((x) => ({ ...x, ...p }));
    setLimit(PAGE);
  };
  useEffect(() => {
    try {
      sessionStorage.setItem(FILTER_KEY, JSON.stringify(f));
    } catch {
      /* storage unavailable */
    }
  }, [f]);

  const all = useMemo(
    () => mergeJobs(subs.data?.rows ?? [], daily.data?.rows ?? [], interest.data?.rows ?? [], phd.data?.rows ?? []),
    [subs.data, daily.data, interest.data, phd.data],
  );
  const listed = useMemo(() => all.filter((j) => f.german || !needsGerman(j)), [all, f.german]);
  const nGerman = useMemo(() => all.filter(needsGerman).length, [all]);
  const inRegion = useMemo(() => listed.filter((j) => j.region === f.region), [listed, f.region]);
  const country = inRegion.some((j) => (j.country || UNKNOWN) === f.country) ? f.country : "";
  const found = useMemo(() => {
    const words = f.q.toLowerCase().split(/\s+/).filter(Boolean);
    return inRegion.filter((j) => {
      if (f.region === "phd" && f.noGerman && j.phd && germanOf(j.phd).tone !== "badge-ok") return false;
      const text = `${j.company} ${j.title} ${j.city} ${j.country} ${j.sub?.type ?? ""} ${j.phd?.words ?? ""}`.toLowerCase();
      return words.every((w) => text.includes(w));
    });
  }, [inRegion, f.q, f.region, f.noGerman]);
  /** Every country of the region, with the number a tap would show (search + stage). */
  const countries = useMemo(() => {
    const n = new Map<string, number>(), all = new Map<string, number>();
    for (const j of inRegion) all.set(j.country || UNKNOWN, (all.get(j.country || UNKNOWN) ?? 0) + 1);
    for (const j of found) if (f.stage === "all" || j.stage === f.stage) n.set(j.country || UNKNOWN, (n.get(j.country || UNKNOWN) ?? 0) + 1);
    return [...all].sort((a, b) => Number(a[0] === UNKNOWN) - Number(b[0] === UNKNOWN) || b[1] - a[1]).map(([c]) => [c, n.get(c) ?? 0] as const);
  }, [inRegion, found, f.stage]);
  /** Region + country + search; the stage tiles count these. */
  const matched = useMemo(() => found.filter((j) => !country || (j.country || UNKNOWN) === country), [found, country]);
  const fillRuns = runs.filter((r) => r.mode === "apply").map((r) => r.key).join();
  const { list: fillList, error: fillErr, load: loadFills } = useFills(fillRuns);
  const fills = useMemo(() => new Map((fillList?.fills ?? []).map((x) => [x.jd, x])), [fillList]);
  const over = useMemo(() => new Set(all.filter((j) => j.sub?.jd && j.stage !== "prep").map((j) => j.sub!.jd!)), [all]);
  const maxFills = fillList?.max ?? 5;
  const [openKey, setOpenKey] = useState<string | null>(null);
  const [picks, setPicks] = useState<string[] | null>(null);
  const [pickErr, setPickErr] = useState<string[]>([]);
  const [bulk, setBulk] = useState(false);
  /** Something was filled or sent: the fills, the Sheet row and the bell. */
  const onFilled = useCallback(() => {
    loadFills();
    refresh();
    changed(TODO_CHANGED);
  }, [loadFills, refresh]);
  const sort = f.sort === "deadline" && f.region !== "phd" ? "new" : f.sort;
  const shown = useMemo(() => matched.filter((j) => f.stage === "all" || j.stage === f.stage || j.key === openKey).sort(SORTS[sort].cmp), [matched, f.stage, sort, openKey]); // the open one stays, also when it was just sent
  /** Show one application wherever it is: its region, no filter, opened, on the screen. */
  const [goal, setGoal] = useState<string | null>(focus);
  useEffect(() => setGoal(focus), [focus]);
  const openJob = (jd: string) => (setGoal(null), setTimeout(() => setGoal(jd)));

  const patch = (url: string, p: { decision?: Decision; note?: string }) =>
    daily.setData((d) => (d ? { ...d, rows: d.rows.map((r) => (r.url === url ? { ...r, ...p } : r)) } : d));
  const onDecide = async (url: string, decision: Decision) => {
    setSaves((m) => ({ ...m, [url]: { saving: decision } }));
    try {
      await api.pipelineDecision(url, decision); // shown after it is saved: the row stays in place, also with an error
      patch(url, { decision });
      setSaves(({ [url]: _, ...rest }) => rest);
    } catch (e) {
      setSaves((m) => ({ ...m, [url]: { error: `決定沒有存到:${errText(e)}` } }));
    }
  };
  /** One write after the other: the next one names the status the one before it set. */
  const writing = useRef<Promise<unknown>>(Promise.resolve());
  const [statusErr, setStatusErr] = useState<string[]>([]);
  const onStatus = async (j: Job, status: string) => {
    if (j.sub) subs.setData((d) => (d ? { ...d, rows: d.rows.map((r) => (r.row === j.sub!.row ? { ...r, status } : r)) } : d));
    const save = writing.current.then(() =>
      api.pipelineStatus({
        url: j.url, row: j.sub ? Number(j.sub.row) : undefined, company: j.company, title: j.title, city: j.city, country: j.country,
        type: j.daily?.type || j.interest?.type || "", status, from: j.sub?.status,
      }),
    );
    writing.current = save.catch(() => undefined);
    try {
      await save;
      if (!j.sub) refresh();
      changed(TODO_CHANGED);
      setTimeout(loadHistory, 15_000); // the database follows the Sheet a few seconds later
    } catch (e) {
      // said at the top of the page: with a filter on, the row may have left the list already
      setStatusErr((l) => [...l, `${j.company} 的狀態沒有存到:${errText(e)}`]);
      refresh(); // show what the Sheet has
    }
  };
  const onNote = async (url: string, note: string) => {
    await api.pipelineNote(url, note);
    patch(url, { note });
  };

  const sources = [
    { name: "投遞表單", l: subs },
    { name: "每日職缺", l: daily },
    { name: "興趣職缺", l: interest },
    { name: "博士職缺", l: phd },
  ];
  const waiting = sources.some((s) => s.l.loading && !s.l.data);
  const sheetUrl = subs.data?.sheetUrl ?? daily.data?.sheetUrl ?? null;
  const ready = !sources.slice(0, 3).some((s) => s.l.loading && !s.l.data);
  useEffect(() => {
    if (!goal || !ready) return;
    const j = all.find((x) => x.sub?.jd === goal);
    if (!j) {
      if (!waiting) window.location.hash = `#/app/${encodeURIComponent(goal)}`; // no row in the Sheet: its own page has the same tools
      return;
    }
    setOpenKey(j.key);
    if (!shown.some((x) => x.key === j.key)) return void setF((x) => ({ ...x, region: j.region, stage: "all", country: "", q: "" }));
    const at = shown.findIndex((x) => x.key === j.key);
    if (at >= limit) return void setLimit(at + 10);
    const jd = goal;
    setGoal(null);
    // after the row has opened
    setTimeout(() => document.querySelector(`[data-jd="${CSS.escape(jd)}"]`)?.scrollIntoView({ block: "start" }), 50);
  }, [goal, ready, waiting, all, shown, limit]);
  const canFill = shown.filter((j) => fillable(j, fills.get(j.sub?.jd ?? "")));
  return (
    <>
      <div className="page-head jobs-head">
        <div>
          <h1>職缺</h1>
          <div className="muted">所有職缺和投遞狀況。點一列看細節。</div>
        </div>
        <div className="row-actions">
          {sheetUrl && (
            <a className="btn btn-sm" href={sheetUrl} target="_blank" rel="noreferrer">
              Google Sheet ↗
            </a>
          )}
          <button className="btn-sm" onClick={refresh}>
            重新整理
          </button>
        </div>
      </div>
      {sources.some((s) => s.l.loading && s.l.data) && <Updating />}
      {sources.map((s) => s.l.error && <div key={s.name} className="error">{`${s.name}讀取失敗:${s.l.error}`}</div>)}
      {statusErr.length > 0 && (
        <div className="error" role="alert">
          {statusErr.map((m, i) => (
            <div key={i}>{m}</div>
          ))}
          <button className="btn-sm" onClick={() => setStatusErr([])}>
            知道了
          </button>
        </div>
      )}
      <FillPanel fills={fillList?.fills ?? []} error={fillErr} max={maxFills} full={!!fillList && fillList.open >= fillList.maxOpen} over={over} onOpen={openJob} onChanged={loadFills} />
      <FormMailPanel jobs={all} onOpenRun={onOpenRun} />
      <div className="region-tabs" role="group" aria-label="地區">
        {REGIONS.map((r) => (
          <button key={r.id} aria-pressed={f.region === r.id} title={r.hint} onClick={() => set({ region: r.id, country: "", stage: "all", sort: r.id === "phd" ? "deadline" : "new" })}>
            {r.label} <span className="n">{waiting ? "…" : listed.filter((j) => j.region === r.id).length}</span>
          </button>
        ))}
      </div>
      {!ready ? (
        <div className="loading">載入中…</div>
      ) : (
        <>
          {f.region === "phd" && (
            <p className="muted phd-note">
              {phd.data?.date ? `${phd.data.date} 的搜尋結果。評分(滿分 10)和德國職缺的德語要求都是讀過公告全文判斷的,點開可以看原因。` : phd.loading ? "讀取博士職缺中…" : "還沒有博士搜尋的結果。"}
              <label className="form-remember">
                <input type="checkbox" checked={f.noGerman} onChange={(e) => set({ noGerman: e.target.checked })} /> 只看不需要德語的
              </label>
              {nGerman > 0 && (
                <label className="form-remember">
                  <input type="checkbox" checked={f.german} onChange={(e) => set({ german: e.target.checked })} /> 也顯示需要德語的({nGerman})
                </label>
              )}
            </p>
          )}
          <div className="stage-tiles" role="group" aria-label="依投遞狀況篩選">
            {STAGES.map((s) => (
              <button key={s.id} className={`stage-tile stage-${s.id}`} aria-pressed={f.stage === s.id} onClick={() => set({ stage: f.stage === s.id ? "all" : s.id })} title={s.hint}>
                <span className="n">{matched.filter((j) => j.stage === s.id).length}</span>
                <span className="l">{s.label}</span>
                <span className="h">{s.hint}</span>
              </button>
            ))}
          </div>
          {f.region !== "taiwan" && countries.length > 1 && (
            <div className="pipe-filter country-chips" role="group" aria-label="國家">
              <button className="btn-sm" aria-pressed={!country} onClick={() => set({ country: "" })}>
                所有國家
              </button>
              {countries.map(([c, n]) => (
                <button key={c} className="btn-sm" aria-pressed={country === c} onClick={() => set({ country: country === c ? "" : c })}>
                  {c} <span className="faint">{n}</span>
                </button>
              ))}
            </div>
          )}
          <div className="sub-tools">
            <input type="search" value={f.q} onChange={(e) => set({ q: e.target.value })} placeholder="搜尋公司、職稱或城市" aria-label="搜尋公司、職稱或城市" />
            {f.region !== "taiwan" && countries.length > 1 && (
              <select className="country-select" value={country} onChange={(e) => set({ country: e.target.value })} aria-label="國家">
                <option value="">所有國家</option>
                {countries.map(([c, n]) => (
                  <option key={c} value={c}>
                    {c}({n})
                  </option>
                ))}
              </select>
            )}
            <select value={sort} onChange={(e) => set({ sort: e.target.value as SortKey })} aria-label="排序">
              {(Object.keys(SORTS) as SortKey[])
                .filter((k) => k !== "deadline" || f.region === "phd")
                .map((k) => (
                  <option key={k} value={k}>
                    {SORTS[k].label}
                  </option>
                ))}
            </select>
            {!picks && !bulk && matched.some((j) => fillable(j, fills.get(j.sub?.jd ?? ""))) && (
              <button className="btn-sm btn-primary" onClick={() => (setBulk(true), setPickErr([]))} title="把這個清單裡能自動填的表都填好,不會送出">
                全部自動填
              </button>
            )}
            {canFill.length > 1 && !picks && !bulk && (
              <button className="btn-sm" onClick={() => (setPicks([]), setPickErr([]))} title={`選幾份一起填表,最多 ${maxFills} 份`}>
                一次填多份
              </button>
            )}
            <span className="muted sub-count">{shown.length} 筆</span>
            {(f.q !== "" || country !== "" || f.stage !== "all") && (
              <button className="btn-sm btn-ghost" onClick={() => set({ stage: "all", q: "", country: "" })}>
                清除篩選
              </button>
            )}
          </div>
          {bulk && (
            <BulkBar
              jobs={matched.filter((j) => fillable(j, fills.get(j.sub?.jd ?? ""))).map((j) => ({ jd: j.sub!.jd!, company: j.company, score: fitOf(j) }))}
              fills={fills}
              max={maxFills}
              maxOpen={fillList?.maxOpen ?? 20}
              onCancel={() => setBulk(false)}
              onDone={(failed) => (setBulk(false), setPickErr(failed), onFilled())}
            />
          )}
          {pickErr.length > 0 && (
            <div className="error" role="alert">
              {pickErr.map((m) => <div key={m}>沒有開始填:{m}</div>)}
              <button className="btn-sm" onClick={() => setPickErr([])}>知道了</button>
            </div>
          )}
          {shown.length === 0 ? (
            <div className="empty panel">{inRegion.length ? "沒有符合條件的職缺" : "這一類目前沒有職缺"}</div>
          ) : (
            <div className="sub-list panel">
              {shown.slice(0, limit).map((j) => (
                <JobItem key={j.key} j={j} make={make} sheetUrl={sheetUrl} save={j.daily && saves[j.daily.url]} onDecide={onDecide} onNote={onNote} onChanged={refresh} onStatus={onStatus} open={openKey === j.key} onToggle={() => setOpenKey((k) => (k === j.key ? null : j.key))}
                  fill={j.sub?.jd ? fills.get(j.sub.jd) : undefined} runsKey={j.sub?.jd ? runs.filter((r) => r.jd === j.sub!.jd).map((r) => r.key).join() : ""} onFilled={onFilled}
                  picking={picks !== null}
                  pick={picks && fillable(j, fills.get(j.sub?.jd ?? "")) ? { on: picks.includes(j.sub!.jd!), full: picks.length >= maxFills, set: (on) => setPicks((p) => (on ? [...(p ?? []), j.sub!.jd!] : (p ?? []).filter((x) => x !== j.sub!.jd))) } : null}
                  history={j.sub && j.url ? tracked.get(urlKey(j.url)) : undefined} onHistory={loadHistory} onOpenRun={onOpenRun} />
              ))}
            </div>
          )}
          {shown.length > limit && (
            <button className="sub-more" onClick={() => setLimit((n) => n + PAGE)}>
              再顯示 {Math.min(PAGE, shown.length - limit)} 筆(還有 {shown.length - limit} 筆)
            </button>
          )}
          {picks && (
            <FillBar
              picked={picks.map((jd) => ({ jd, company: all.find((j) => j.sub?.jd === jd)?.company ?? jd }))}
              max={maxFills}
              onCancel={() => setPicks(null)}
              onDone={(failed) => (setPicks(null), setPickErr(failed), onFilled())}
            />
          )}
        </>
      )}
    </>
  );
}
