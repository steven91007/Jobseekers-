// 興趣職缺 (#/pipeline/interest): paste links of jobs you want; the next daily run scores them and makes their CV.
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import type { InterestAppendResult } from "../../shared/pipeline";
import { api } from "../api";
import { MakeCvButton, useMakeJobs } from "./MakeButtons";
import { JobLink, Place, RowLinks, Score, Updating, byDateThenScore, errText, stateTone, typeTone, useList } from "./pipelineBits";
import { Badge } from "./ui";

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

export function PipelineView() {
  const [reloadKey, setReloadKey] = useState(0);
  const [sheetUrl, setSheetUrl] = useState<string | null>(null);
  const refresh = useCallback(() => setReloadKey((k) => k + 1), []);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>興趣職缺</h1>
          <div className="muted">你自己貼的職缺連結,下一次每日流程會評分並產履歷。投遞進度在「職缺」頁。</div>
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
      <InterestTab reloadKey={reloadKey} onSheet={setSheetUrl} onAdded={refresh} />
    </>
  );
}
