// Parts shared by the 職缺 page (JobsView) and 興趣職缺 (PipelineView).
import { useCallback, useEffect, useRef, useState } from "react";
import type { PipelineList, Referral, SubmissionRow } from "../../shared/pipeline";
import { api } from "../api";
import { FormAnswersButton } from "./FormAnswers";
import { Badge } from "./ui";

export const errText = (e: unknown) => String((e as Error)?.message ?? e);

/** The server's last list shows at once; the fresh one from the Sheet replaces it a few seconds later. */
export function useList<L extends PipelineList<unknown>>(load: (cached?: boolean) => Promise<L>, reloadKey: number) {
  const [data, setRaw] = useState<L | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  /** Edits made on this page: a list read before an edit must not undo it on the screen. */
  const edits = useRef(0);
  const first = useRef(true); // a tab just opened; later loads are a refresh the candidate asked for
  const setData = useCallback((f: (d: L | null) => L | null) => {
    edits.current++;
    setRaw(f);
  }, []);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    (async () => {
      const at = edits.current;
      const now = await load(first.current);
      if (!alive) return;
      first.current = false;
      if (at === edits.current) setRaw(now);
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

export const Updating = () => (
  <div className="updating" role="status">
    更新中…
  </div>
);

/** sheet_url + "#gid=…&range=A3" (the 投遞表單列 link points inside the spreadsheet). */
export function sheetLink(sheetUrl: string | null, href: string | undefined): string | null {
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

export function typeTone(type: string): string {
  if (type === "AI agent") return "badge-info";
  if (type === "ML learning") return "badge-ok";
  if (type === "automation") return "badge-warn";
  return "badge-neutral";
}

export function stateTone(state: string): string {
  if (state === "已投遞") return "badge-ok";
  if (state === "已產 CV" || state === "待產 CV") return "badge-info";
  if (state === "失敗") return "badge-bad";
  return "badge-neutral";
}

export function statusTone(status: string): string {
  if (/offer/i.test(status)) return "badge-ok";
  if (/拒絕/.test(status)) return "badge-bad";
  if (/不考慮|已關閉/.test(status)) return "badge-neutral";
  if (/準備中/.test(status)) return "badge-warn";
  return status ? "badge-info" : "badge-neutral";
}

export const byDateThenScore = (a: { date: string; score?: number | "" }, b: { date: string; score?: number | "" }) =>
  b.date.localeCompare(a.date) || (typeof b.score === "number" ? b.score : -1) - (typeof a.score === "number" ? a.score : -1);

export function Score({ score }: { score: number | "" }) {
  const band = scoreBand(score);
  return (
    <div className={`pipe-score ${band.cls}`} title={`評分 ${score === "" ? "—" : `${score}/10`}:${band.label}`}>
      <span className="n">{score === "" ? "—" : score}</span>
      <span className="l">{band.label}</span>
    </div>
  );
}

export function Place({ r }: { r: { date: string; city: string; country: string; mode: string } }) {
  const where = [r.city, r.country].filter(Boolean).join(", ");
  return <div className="pipe-meta muted">{[r.date, where, r.mode].filter(Boolean).join(" · ")}</div>;
}

export function JobLink({ url, company, title }: { url: string; company: string; title: string }) {
  const label = company || title ? [company, title].filter(Boolean).join(" · ") : url;
  return (
    <a className="pipe-job" href={url} target="_blank" rel="noreferrer">
      {label} ↗
    </a>
  );
}

export function RowLinks({ r, sheetUrl }: { r: { notion_url?: string; submission_row: string; submission_row_url?: string }; sheetUrl: string | null }) {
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

export function NoteEdit({ value, onSave }: { value: string; onSave: (note: string) => Promise<void> }) {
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

export function LinkOrText({ label, text, url }: { label: string; text: string; url?: string }) {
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

export function SubmissionApply({ jd, company, onOpenRun }: { jd: string; company: string; onOpenRun?: (jd: string, runId: string) => void }) {
  return <FormAnswersButton jd={jd} company={company} onStarted={(runId) => onOpenRun?.(jd, runId)} />;
}

const GROUP_LABEL: Record<string, string> = { team: "同團隊", manager: "主管", taiwanese: "台灣人" };

export function referralTone(status: string): string {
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

export function ReferralList({ r, onSent }: { r: SubmissionRow; onSent: () => void }) {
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
