// Pipeline page (#/pipeline/<tab>): the Google Sheet tabs 每日職缺 / 興趣職缺 / 投遞表單 through the
// Python backend (push_to_sheet.py → Sheets API). Decide 是/否 and write 備註 on the daily jobs, paste links of jobs you want,
// and see the submissions with their CV view and the 表單問答 button. Built for the phone too.
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { DailyRow, Decision, InterestAppendResult, PipelineList, Referral, SubmissionRow } from "../../shared/pipeline";
import { api } from "../api";
import { FormAnswersButton } from "./FormAnswers";
import { LetterButton, MakeCvButton, useMakeJobs } from "./MakeButtons";
import { Badge, scoreColor } from "./ui";

export type PipelineTab = "daily" | "interest" | "submissions";

/** label = the Google Sheet tab name. */
const TABS: Record<PipelineTab, { label: string; title: string; hint: string }> = {
  daily: { label: "每日職缺", title: "每日職缺", hint: "每天自動找到的 7 分以上職缺。決定與備註會直接寫回 Google Sheet。" },
  interest: { label: "興趣職缺", title: "興趣職缺", hint: "你自己貼的職缺連結,下一次每日流程會評分並產履歷。" },
  submissions: { label: "投遞表單", title: "投遞進度", hint: "每份申請走到哪一步。點一列看細節。" },
};

const errText = (e: unknown) => String((e as Error)?.message ?? e);

/** The server's last list shows at once; the fresh one from the Sheet replaces it a few seconds later. */
function useList<T>(load: (cached?: boolean) => Promise<PipelineList<T>>, reloadKey: number) {
  const [data, setRaw] = useState<PipelineList<T> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  /** Edits made on this page: a list read before an edit must not undo it on the screen. */
  const edits = useRef(0);
  const first = useRef(true); // a tab just opened; later loads are a refresh the candidate asked for
  const setData = useCallback((f: (d: PipelineList<T> | null) => PipelineList<T> | null) => {
    edits.current++;
    setRaw(f);
  }, []);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    (async () => {
      const now = await load(first.current);
      if (!alive) return;
      first.current = false;
      const at = edits.current;
      setRaw(now);
      if (!now.stale) return;
      const fresh = await load();
      if (alive && at === edits.current) setRaw(fresh);
    })()
      .catch((e) => alive && setError(errText(e)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [load, reloadKey]);
  return { data, setData, error, loading };
}

const Updating = () => (
  <div className="updating" role="status">
    更新中…
  </div>
);

/** sheet_url + "#gid=…&range=A3" (the 投遞表單列 link points inside the spreadsheet). */
function sheetLink(sheetUrl: string | null, href: string | undefined): string | null {
  if (!href) return null;
  if (/^https?:\/\//i.test(href)) return href;
  if (href.startsWith("#") && sheetUrl) return sheetUrl.split("#")[0] + href;
  return null;
}

function scoreBand(score: number | ""): { cls: string; label: string } {
  if (score === "" || score == null) return { cls: "band-none", label: "未評分" };
  if (score >= 8) return { cls: "band-apply", label: "建議投" };
  if (score >= 5) return { cls: "band-maybe", label: "可考慮" };
  return { cls: "band-skip", label: "略過" };
}

function typeTone(type: string): string {
  if (type === "AI agent") return "badge-info";
  if (type === "ML learning") return "badge-ok";
  if (type === "automation") return "badge-warn";
  return "badge-neutral";
}

function stateTone(state: string): string {
  if (state === "已投遞") return "badge-ok";
  if (state === "已產 CV" || state === "待產 CV") return "badge-info";
  if (state === "失敗") return "badge-bad";
  return "badge-neutral";
}

function statusTone(status: string): string {
  if (/offer/i.test(status)) return "badge-ok";
  if (/拒絕/.test(status)) return "badge-bad";
  if (/不考慮/.test(status)) return "badge-neutral";
  if (/準備中/.test(status)) return "badge-warn";
  return status ? "badge-info" : "badge-neutral";
}

const byDateThenScore = (a: { date: string; score?: number | "" }, b: { date: string; score?: number | "" }) =>
  b.date.localeCompare(a.date) || (typeof b.score === "number" ? b.score : -1) - (typeof a.score === "number" ? a.score : -1);

function Score({ score }: { score: number | "" }) {
  const band = scoreBand(score);
  return (
    <div className={`pipe-score ${band.cls}`} title={`評分 ${score === "" ? "—" : `${score}/10`}:${band.label}`}>
      <span className="n">{score === "" ? "—" : score}</span>
      <span className="l">{band.label}</span>
    </div>
  );
}

function Place({ r }: { r: { date: string; city: string; country: string; mode: string } }) {
  const where = [r.city, r.country].filter(Boolean).join(", ");
  return <div className="pipe-meta muted">{[r.date, where, r.mode].filter(Boolean).join(" · ")}</div>;
}

function JobLink({ url, company, title }: { url: string; company: string; title: string }) {
  const label = company || title ? [company, title].filter(Boolean).join(" · ") : url;
  return (
    <a className="pipe-job" href={url} target="_blank" rel="noreferrer">
      {label} ↗
    </a>
  );
}

function RowLinks({ r, sheetUrl }: { r: { notion_url?: string; submission_row: string; submission_row_url?: string }; sheetUrl: string | null }) {
  const sub = sheetLink(sheetUrl, r.submission_row_url);
  return (
    <>
      {r.notion_url && (
        <a className="notion-link" href={r.notion_url} target="_blank" rel="noreferrer">
          Notion ↗
        </a>
      )}
      {r.submission_row &&
        (sub ? (
          <a className="notion-link" href={sub} target="_blank" rel="noreferrer">
            投遞表單 {r.submission_row} ↗
          </a>
        ) : (
          <span className="faint">投遞表單 {r.submission_row}</span>
        ))}
    </>
  );
}

// ---------- 每日職缺 ----------

type DecisionFilter = Decision | "全部";
const FILTERS: DecisionFilter[] = ["未確認", "是", "否", "全部"];
const decisionOf = (r: DailyRow): Decision => (r.decision === "是" || r.decision === "否" ? r.decision : "未確認");

function NoteEdit({ value, onSave }: { value: string; onSave: (note: string) => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(value);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await onSave(text.trim());
      setEditing(false);
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  if (!editing)
    return (
      <button
        className={`pipe-note btn-ghost${value ? "" : " empty-note"}`}
        onClick={() => {
          setText(value);
          setErr(null);
          setEditing(true);
        }}
        title="點一下編輯備註"
      >
        {value ? (
          <>
            <span className="label">備註</span> {value}
          </>
        ) : (
          "+ 備註"
        )}
      </button>
    );
  return (
    <div className="pipe-note-edit">
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={3}
        autoFocus
        aria-label="備註"
        placeholder="例如:強調 RAG 專案、先問簽證"
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void save();
          if (e.key === "Escape") setEditing(false);
        }}
      />
      <div className="row-actions">
        <button className="btn-primary btn-sm" onClick={save} disabled={busy}>
          {busy ? "儲存中…" : "儲存"}
        </button>
        <button className="btn-sm" onClick={() => setEditing(false)} disabled={busy}>
          取消
        </button>
      </div>
      {err && <div className="error">備註沒有存到:{err}</div>}
    </div>
  );
}

function DailyTab({ reloadKey, onSheet, onMade }: { reloadKey: number; onSheet: (u: string | null) => void; onMade: () => void }) {
  const { data, setData, error, loading } = useList(api.pipelineDaily, reloadKey);
  const make = useMakeJobs(onMade);
  const [filter, setFilter] = useState<DecisionFilter>("全部");
  /** Cards changed here stay visible under the current filter until the next refresh. */
  const [touched, setTouched] = useState<Set<string>>(new Set());
  const [rowErr, setRowErr] = useState<Record<string, string>>({});
  useEffect(() => onSheet(data?.sheetUrl ?? null), [data, onSheet]);
  useEffect(() => setTouched(new Set()), [reloadKey]);

  const patch = useCallback(
    (url: string, p: Partial<DailyRow>) => setData((d) => (d ? { ...d, rows: d.rows.map((r) => (r.url === url ? { ...r, ...p } : r)) } : d)),
    [setData],
  );
  const counts = useMemo(() => {
    const c: Record<DecisionFilter, number> = { 未確認: 0, 是: 0, 否: 0, 全部: 0 };
    for (const r of data?.rows ?? []) {
      c[decisionOf(r)]++;
      c.全部++;
    }
    return c;
  }, [data]);
  const shown = useMemo(
    () => (data?.rows ?? []).filter((r) => filter === "全部" || decisionOf(r) === filter || touched.has(r.url)).sort(byDateThenScore),
    [data, filter, touched],
  );

  const decide = async (r: DailyRow, d: Decision) => {
    const prev = r.decision;
    setTouched((t) => new Set(t).add(r.url));
    setRowErr(({ [r.url]: _, ...rest }) => rest);
    patch(r.url, { decision: d });
    try {
      await api.pipelineDecision(r.url, d);
    } catch (e) {
      patch(r.url, { decision: prev });
      setRowErr((m) => ({ ...m, [r.url]: `決定沒有存到:${errText(e)}` }));
    }
  };

  if (loading && !data) return <div className="loading">載入中…</div>;
  if (error && !data) return <div className="error">無法載入每日職缺:{error}</div>;
  return (
    <>
      {loading && data && <Updating />}
      {error && <div className="error">重新整理失敗:{error}</div>}
      <div className="pipe-filter" role="group" aria-label="依決定篩選">
        <span className="muted">決定</span>
        {FILTERS.map((f) => (
          <button key={f} className="btn-sm" aria-pressed={filter === f} onClick={() => setFilter(f)}>
            {f} <span className="faint">{counts[f]}</span>
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <div className="empty panel">{counts.全部 ? `沒有「${filter}」的職缺` : "每日職缺目前是空的"}</div>
      ) : (
        <div className="pipe-list">
          {shown.map((r) => {
            const dec = decisionOf(r);
            return (
              <article key={r.url} className={`pipe-card panel dec-${dec === "是" ? "yes" : dec === "否" ? "no" : "open"}`}>
                <Score score={r.score} />
                <div className="pipe-main">
                  <div className="pipe-head">
                    {r.type && <Badge tone={typeTone(r.type)}>{r.type}</Badge>}
                    <JobLink url={r.url} company={r.company} title={r.title} />
                  </div>
                  <Place r={r} />
                  {r.reasons && <div className="pipe-reasons">{r.reasons}</div>}
                  <NoteEdit
                    value={r.note}
                    onSave={async (note) => {
                      await api.pipelineNote(r.url, note);
                      patch(r.url, { note });
                    }}
                  />
                  <div className="pipe-actions">
                    <Badge tone={stateTone(r.state)}>{r.state || "—"}</Badge>
                    <RowLinks r={r} sheetUrl={data?.sheetUrl ?? null} />
                    <span className="spacer" />
                    <MakeCvButton url={r.url} tab="daily" company={r.company} state={r.state} make={make} />
                    {(["是", "否"] as const).map((d) => (
                      <button
                        key={d}
                        className={`pipe-dec ${d === "是" ? "yes" : "no"}`}
                        aria-pressed={dec === d}
                        onClick={() => decide(r, dec === d ? "未確認" : d)}
                        title={dec === d ? "再按一次改回未確認" : d === "是" ? "要投:每日流程會產 CV" : "不投"}
                      >
                        {d}
                      </button>
                    ))}
                  </div>
                  {rowErr[r.url] && <div className="error">{rowErr[r.url]}</div>}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </>
  );
}

// ---------- 興趣職缺 ----------

function InterestTab({ reloadKey, onSheet, onAdded }: { reloadKey: number; onSheet: (u: string | null) => void; onAdded: () => void }) {
  const make = useMakeJobs(onAdded);
  const { data, error, loading } = useList(api.pipelineInterest, reloadKey);
  const [url, setUrl] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ tone: string; text: string } | null>(null);
  useEffect(() => onSheet(data?.sheetUrl ?? null), [data, onSheet]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const u = url.trim();
    if (!/^https?:\/\/\S+$/i.test(u)) {
      setResult({ tone: "badge-bad", text: "請貼上 http(s) 開頭的職缺連結" });
      return;
    }
    setBusy(true);
    setResult(null);
    try {
      const r: InterestAppendResult = await api.pipelineAddInterest(u, note.trim());
      if (r.added.length) {
        setResult({ tone: "badge-ok", text: `已加入興趣職缺(第 ${r.added[0].row} 列),下一次每日流程會評分並產 CV` });
        setUrl("");
        setNote("");
        onAdded();
      } else {
        const s = r.skipped[0];
        setResult({
          tone: "badge-warn",
          text: s?.reason === "duplicate" ? `已經在「${s.tab ?? "Sheet"}」裡,沒有重複加入` : `沒有加入:${s?.reason ?? "未知原因"}`,
        });
      }
    } catch (err) {
      setResult({ tone: "badge-bad", text: `沒有加入:${errText(err)}` });
    } finally {
      setBusy(false);
    }
  };

  const rows = useMemo(() => [...(data?.rows ?? [])].sort(byDateThenScore), [data]);
  return (
    <>
      <form className="pipe-paste panel" onSubmit={submit}>
        <label htmlFor="pipe-url">
          <b>貼連結</b> <span className="muted">想投但每日流程沒找到的職缺</span>
        </label>
        <input id="pipe-url" type="url" inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" required />
        <input type="text" value={note} onChange={(e) => setNote(e.target.value)} placeholder="備註(選填)" aria-label="備註(選填)" />
        <button className="btn-primary" type="submit" disabled={busy || !url.trim()}>
          {busy ? "加入中…" : "加入"}
        </button>
        {result && (
          <div className={`badge ${result.tone} pipe-result`} role="status">
            {result.text}
          </div>
        )}
      </form>
      {loading && !data ? (
        <div className="loading">載入中…</div>
      ) : error && !data ? (
        <div className="error">無法載入興趣職缺:{error}</div>
      ) : (
        <>
          {loading && data && <Updating />}
      {error && <div className="error">重新整理失敗:{error}</div>}
          {rows.length === 0 ? (
            <div className="empty panel">還沒有興趣職缺。貼上一個連結試試。</div>
          ) : (
            <div className="pipe-list">
              {rows.map((r) => (
                <article key={r.url} className="pipe-card panel">
                  <Score score={r.score} />
                  <div className="pipe-main">
                    <div className="pipe-head">
                      {r.type && <Badge tone={typeTone(r.type)}>{r.type}</Badge>}
                      <JobLink url={r.url} company={r.company} title={r.title} />
                    </div>
                    <Place r={r} />
                    {r.note && (
                      <div className="pipe-note-text">
                        <span className="label">備註</span> {r.note}
                      </div>
                    )}
                    {r.reasons && <div className="pipe-reasons">{r.reasons}</div>}
                    <div className="pipe-actions">
                      <Badge tone={stateTone(r.state)}>{r.state || "尚未處理(等每日流程)"}</Badge>
                      <RowLinks r={r} sheetUrl={data?.sheetUrl ?? null} />
                      <span className="spacer" />
                      {(!r.state || r.state === "待產 CV" || r.state === "失敗") && <MakeCvButton url={r.url} tab="interest" company={r.company || "興趣職缺"} state={r.state} make={make} />}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </>
  );
}

// ---------- 投遞表單 ----------

function LinkOrText({ label, text, url }: { label: string; text: string; url?: string }) {
  if (!text && !url) return null;
  return (
    <span className="pipe-kv">
      <span className="muted">{label}</span>{" "}
      {url ? (
        <a href={url} target="_blank" rel="noreferrer">
          {text || "開啟"} ↗
        </a>
      ) : (
        <span className="mono">{text}</span>
      )}
    </span>
  );
}

function SubmissionApply({ jd, company, onOpenRun }: { jd: string; company: string; onOpenRun?: (jd: string, runId: string) => void }) {
  return <FormAnswersButton jd={jd} company={company} onStarted={(runId) => onOpenRun?.(jd, runId)} />;
}

const GROUP_LABEL: Record<string, string> = { team: "同團隊", manager: "主管", taiwanese: "台灣人" };

function referralTone(status: string): string {
  if (status.includes("✅")) return "badge-ok";
  if (status.includes("❌")) return "badge-bad";
  if (status.includes("⚠")) return "badge-warn";
  return "badge-neutral";
}

/** Clipboard API needs a secure context (localhost or the https Tailscale URL); fall back to a hidden textarea. */
async function copyText(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
    return;
  } catch {
    /* fall through */
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  const ok = document.execCommand("copy");
  ta.remove();
  if (!ok) throw new Error("瀏覽器不允許複製");
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<"idle" | "ok" | "err">("idle");
  return (
    <button
      className="btn-sm"
      onClick={() =>
        copyText(text).then(
          () => setState("ok"),
          () => setState("err"),
        ).finally(() => setTimeout(() => setState("idle"), 1800))
      }
    >
      {state === "ok" ? "已複製 ✓" : state === "err" ? "複製失敗" : label}
    </button>
  );
}

function ReferralList({ r, onSent }: { r: SubmissionRow; onSent: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const list = r.referrals ?? [];
  if (!list.length) return null;
  const markSent = async (p: Referral) => {
    setBusy(p.name);
    setErr(null);
    try {
      await api.pipelineReferralSent(r.url, p.name);
      setSent(p.name);
      onSent();
    } catch (e) {
      setErr(`沒有標記成功:${errText(e)}`);
    } finally {
      setBusy(null);
    }
  };
  return (
    <details className="pipe-refs" open={!r.referral_status}>
      <summary>
        內推候選 {list.length} 位{r.referral_status ? ` · ${r.referral_status}` : ""}
      </summary>
      <ul>
        {list.map((p, i) => (
          <li key={`${p.name}-${i}`} className={i === 0 ? "first" : undefined}>
            <div className="pipe-head">
              {i === 0 && <Badge tone="badge-ok">推薦</Badge>}
              {p.group && <Badge tone="badge-neutral">{GROUP_LABEL[p.group] ?? p.group}</Badge>}
              {p.url ? (
                <a className="pipe-job" href={p.url} target="_blank" rel="noreferrer">
                  {p.name}
                  {p.title ? ` · ${p.title}` : ""} ↗
                </a>
              ) : (
                <b>
                  {p.name}
                  {p.title ? ` · ${p.title}` : ""}
                </b>
              )}
            </div>
            {p.why && <div className="muted pipe-why">{p.why}</div>}
            <div className="pipe-actions">
              {p.full && <CopyButton text={p.full} label="複製完整訊息" />}
              {p.note && <CopyButton text={p.note} label={`複製邀請附言(${[...p.note].length} 字)`} />}
              <button className="btn-sm" onClick={() => markSent(p)} disabled={busy !== null} title="內推狀態改成 ⚠️等待回覆,並在求職過程記一行">
                {busy === p.name ? "標記中…" : sent === p.name ? "已標記 ✓" : "標記已送出"}
              </button>
            </div>
          </li>
        ))}
      </ul>
      {err && <div className="error">{err}</div>}
    </details>
  );
}

type Stage = "prep" | "sent" | "active" | "closed";
const STAGES: { id: Stage; label: string; hint: string }[] = [
  { id: "prep", label: "待投遞", hint: "履歷做好了,還沒送出" },
  { id: "sent", label: "已送出", hint: "等公司回覆" },
  { id: "active", label: "面試中", hint: "面試或 offer" },
  { id: "closed", label: "已結束", hint: "被拒絕或不考慮" },
];

function stageOf(status: string): Stage {
  if (!status || /準備中/.test(status)) return "prep";
  if (/拒絕|不考慮/.test(status)) return "closed";
  return /履歷送出/.test(status) ? "sent" : "active";
}

const COUNTRY_ZH: Record<string, string> = { Taiwan: "台灣", Germany: "德國", "United Kingdom": "英國", Netherlands: "荷蘭", Ireland: "愛爾蘭", Australia: "澳洲", "United States": "美國" };
const countryOf = (r: SubmissionRow) => COUNTRY_ZH[r.country] ?? (r.country || "未註明");
const atsOf = (r: SubmissionRow) => (r.ats === "" || r.ats == null || Number.isNaN(Number(r.ats)) ? null : Number(r.ats));

type SortKey = "new" | "ats" | "company";
const SORTS: Record<SortKey, { label: string; cmp: (a: SubmissionRow, b: SubmissionRow) => number }> = {
  new: { label: "最新優先", cmp: (a, b) => b.date.localeCompare(a.date) || Number(b.row) - Number(a.row) },
  ats: { label: "ATS 高到低", cmp: (a, b) => (atsOf(b) ?? -1) - (atsOf(a) ?? -1) },
  company: { label: "公司名稱", cmp: (a, b) => a.company.localeCompare(b.company, "zh-Hant") },
};

interface SubFilter {
  stage: Stage | "all";
  q: string;
  country: string;
  sort: SortKey;
}
const FILTER_KEY = "cvd-sub-filter";
const PAGE = 40;

/** The filter survives a visit to a CV page and back (this browser tab only). */
function savedFilter(): SubFilter {
  const d: SubFilter = { stage: "prep", q: "", country: "", sort: "new" };
  try {
    const f = { ...d, ...(JSON.parse(sessionStorage.getItem(FILTER_KEY) ?? "{}") as Partial<SubFilter>) };
    return { ...f, sort: f.sort in SORTS ? f.sort : "new" };
  } catch {
    return d;
  }
}

function SubmissionItem({ r, onSent, onOpenRun }: { r: SubmissionRow; onSent: () => void; onOpenRun?: (jd: string, runId: string) => void }) {
  const [open, setOpen] = useState(false);
  const ats = atsOf(r);
  const where = [(COUNTRY_ZH[r.city] ?? r.city) === countryOf(r) ? "" : r.city, countryOf(r), r.mode === "未註明" ? "" : r.mode].filter(Boolean).join(" · ");
  const refs = r.referrals?.length ?? 0;
  const jd = r.jd;
  return (
    <article className={`sub-item stage-${stageOf(r.status)}${open ? " open" : ""}`}>
      <div className="sub-row">
        <button className="sub-toggle" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          <span className="sub-ats" title="ATS 分數">
            <b style={{ color: scoreColor(ats) }}>{ats == null ? "—" : Math.round(ats)}</b>
            <small>ATS</small>
          </span>
          <span className="sub-text">
            <span className="sub-company">{r.company || "(未填公司)"}</span>
            <span className="sub-title">{r.title || r.url}</span>
            <span className="sub-meta">{[where, r.date].filter(Boolean).join(" · ")}</span>
          </span>
          <span className="sub-state">
            <Badge tone={statusTone(r.status)}>{r.status || "—"}</Badge>
            {r.referral_status ? (
              <Badge tone={referralTone(r.referral_status)}>內推 {r.referral_status}</Badge>
            ) : (
              refs > 0 && <span className="sub-refs">內推 {refs} 位</span>
            )}
          </span>
          <span className="sub-chevron" aria-hidden>
            ›
          </span>
        </button>
        <div className="sub-links">
          {r.url && (
            <a className="btn btn-sm" href={r.url} target="_blank" rel="noreferrer">
              職缺 ↗
            </a>
          )}
          {r.cv_url && (
            <a className="btn btn-sm" href={r.cv_url} target="_blank" rel="noreferrer">
              履歷 ↗
            </a>
          )}
          {r.cover_letter_url && (
            <a className="btn btn-sm" href={r.cover_letter_url} target="_blank" rel="noreferrer">
              求職信 ↗
            </a>
          )}
          {jd && !r.cover_letter_url && !r.cover_letter && stageOf(r.status) === "prep" && (
            <LetterButton jd={jd} company={r.company} onStarted={(runId) => onOpenRun?.(jd, runId)} />
          )}
          {r.jd && (
            <a className="btn btn-sm btn-primary" href={`#/app/${encodeURIComponent(r.jd)}`} title="看履歷細節、填表結果和送出">
              投遞頁
            </a>
          )}
        </div>
      </div>
      {open && (
        <div className="sub-detail">
          <div className="pipe-kvs">
            {r.type && <Badge tone={typeTone(r.type)}>{r.type}</Badge>}
            {r.source && <Badge tone={r.source === "興趣" ? "badge-warn" : "badge-neutral"}>{r.source}</Badge>}
            {r.notion_url && (
              <a className="notion-link" href={r.notion_url} target="_blank" rel="noreferrer">
                Notion ↗
              </a>
            )}
            {!r.cv_url && <LinkOrText label="CV" text={r.cv} />}
            {!r.cover_letter_url && <LinkOrText label="求職信" text={r.cover_letter} />}
            <LinkOrText label="履歷版本" text={r.resume_version ?? ""} url={r.resume_version_url} />
          </div>
          {r.process && (
            <div className="pipe-process">
              <span className="muted">求職過程</span>
              <div>{r.process}</div>
            </div>
          )}
          <ReferralList r={r} onSent={onSent} />
          {r.app_dir && (
            <div className="pipe-dir">
              <span className="muted">檔案位置</span> <span className="mono faint">{r.app_dir}</span>
            </div>
          )}
          {r.jd && (
            <div className="pipe-actions">
              <SubmissionApply jd={r.jd} company={r.company} onOpenRun={onOpenRun} />
            </div>
          )}
        </div>
      )}
    </article>
  );
}

function SubmissionsTab({ reloadKey, onSheet, onOpenRun }: { reloadKey: number; onSheet: (u: string | null) => void; onOpenRun?: (jd: string, runId: string) => void }) {
  const [localKey, setLocalKey] = useState(0);
  const { data, error, loading } = useList(api.pipelineSubmissions, reloadKey + localKey);
  const [f, setF] = useState<SubFilter>(savedFilter);
  const [limit, setLimit] = useState(PAGE);
  const set = (p: Partial<SubFilter>) => {
    setF((x) => ({ ...x, ...p }));
    setLimit(PAGE);
  };
  useEffect(() => onSheet(data?.sheetUrl ?? null), [data, onSheet]);
  useEffect(() => {
    try {
      sessionStorage.setItem(FILTER_KEY, JSON.stringify(f));
    } catch {
      /* storage unavailable */
    }
  }, [f]);

  const all = useMemo(() => data?.rows ?? [], [data]);
  const countries = useMemo(() => {
    const n = new Map<string, number>();
    for (const r of all) n.set(countryOf(r), (n.get(countryOf(r)) ?? 0) + 1);
    return [...n].sort((a, b) => b[1] - a[1]);
  }, [all]);
  /** Search + country; the stage tiles count these rows. */
  const matched = useMemo(() => {
    const words = f.q.toLowerCase().split(/\s+/).filter(Boolean);
    return all.filter((r) => {
      if (f.country && countryOf(r) !== f.country) return false;
      const text = `${r.company} ${r.title} ${r.city} ${countryOf(r)} ${r.type}`.toLowerCase();
      return words.every((w) => text.includes(w));
    });
  }, [all, f.q, f.country]);
  const shown = useMemo(
    () => matched.filter((r) => f.stage === "all" || stageOf(r.status) === f.stage).sort(SORTS[f.sort].cmp),
    [matched, f.stage, f.sort],
  );

  if (loading && !data) return <div className="loading">載入中…</div>;
  if (error && !data) return <div className="error">無法載入投遞表單:{error}</div>;
  const filtered = f.q !== "" || f.country !== "";
  return (
    <>
      {loading && data && <Updating />}
      {error && <div className="error">重新整理失敗:{error}</div>}
      <div className="stage-tiles" role="group" aria-label="依階段篩選">
        {STAGES.map((s) => (
          <button key={s.id} className={`stage-tile stage-${s.id}`} aria-pressed={f.stage === s.id} onClick={() => set({ stage: f.stage === s.id ? "all" : s.id })} title={s.hint}>
            <span className="n">{matched.filter((r) => stageOf(r.status) === s.id).length}</span>
            <span className="l">{s.label}</span>
            <span className="h">{s.hint}</span>
          </button>
        ))}
      </div>
      <div className="sub-tools">
        <input type="search" value={f.q} onChange={(e) => set({ q: e.target.value })} placeholder="搜尋公司、職稱或城市" aria-label="搜尋公司、職稱或城市" />
        <select value={f.country} onChange={(e) => set({ country: e.target.value })} aria-label="國家">
          <option value="">所有國家</option>
          {countries.map(([c, n]) => (
            <option key={c} value={c}>
              {c}({n})
            </option>
          ))}
        </select>
        <select value={f.sort} onChange={(e) => set({ sort: e.target.value as SortKey })} aria-label="排序">
          {(Object.keys(SORTS) as SortKey[]).map((k) => (
            <option key={k} value={k}>
              {SORTS[k].label}
            </option>
          ))}
        </select>
        <span className="muted sub-count">
          {f.stage === "all" ? "全部" : STAGES.find((s) => s.id === f.stage)?.label} {shown.length} 筆
        </span>
        {(filtered || f.stage !== "all") && (
          <button className="btn-sm btn-ghost" onClick={() => set({ stage: "all", q: "", country: "" })}>
            顯示全部
          </button>
        )}
      </div>
      {shown.length === 0 ? (
        <div className="empty panel">{all.length ? "沒有符合條件的投遞" : "投遞表單目前是空的"}</div>
      ) : (
        <div className="sub-list panel">
          {shown.slice(0, limit).map((r) => (
            <SubmissionItem key={`${r.row}-${r.url}`} r={r} onSent={() => setLocalKey((k) => k + 1)} onOpenRun={onOpenRun} />
          ))}
        </div>
      )}
      {shown.length > limit && (
        <button className="sub-more" onClick={() => setLimit((n) => n + PAGE)}>
          再顯示 {Math.min(PAGE, shown.length - limit)} 筆(還有 {shown.length - limit} 筆)
        </button>
      )}
    </>
  );
}

// ---------- page ----------

export function PipelineView({ tab, onOpenRun }: { tab: PipelineTab; onOpenRun?: (jd: string, runId: string) => void }) {
  const [reloadKey, setReloadKey] = useState(0);
  const [sheetUrl, setSheetUrl] = useState<string | null>(null);
  const refresh = useCallback(() => setReloadKey((k) => k + 1), []);
  const page = TABS[tab];
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{page.title}</h1>
          <div className="muted">{page.hint}</div>
        </div>
        <div className="row-actions">
          {sheetUrl && (
            <a className="btn btn-sm" href={sheetUrl} target="_blank" rel="noreferrer" title={`在 Google Sheet 開啟(「${page.label}」分頁)`}>
              Google Sheet ↗
            </a>
          )}
          <button className="btn-sm" onClick={refresh}>
            重新整理
          </button>
        </div>
      </div>
      <div>
        {tab === "daily" && <DailyTab reloadKey={reloadKey} onSheet={setSheetUrl} onMade={refresh} />}
        {tab === "interest" && <InterestTab reloadKey={reloadKey} onSheet={setSheetUrl} onAdded={refresh} />}
        {tab === "submissions" && <SubmissionsTab reloadKey={reloadKey} onSheet={setSheetUrl} onOpenRun={onOpenRun} />}
      </div>
    </>
  );
}
