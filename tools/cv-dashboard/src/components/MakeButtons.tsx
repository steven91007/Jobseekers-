// 產生履歷 (a job that has no application yet) and 產生求職信 (an application without its own letter).
import { useEffect, useState } from "react";
import type { MakeJob } from "../../shared/pipeline";
import { api } from "../api";
import { Modal } from "./ui";

const errText = (e: unknown) => String((e as Error)?.message ?? e);

/** The requests of this page's server; polled while one is waiting or running. */
export function useMakeJobs(onDone: () => void) {
  const [jobs, setJobs] = useState<MakeJob[]>([]);
  const [tick, setTick] = useState(0);
  const live = jobs.some((j) => j.state === "queued" || j.state === "running");
  useEffect(() => {
    let alive = true;
    api
      .makeJobs()
      .then((next) => {
        if (!alive) return;
        setJobs((old) => {
          if (next.some((n) => n.state === "done" && old.some((o) => o.url === n.url && o.state !== "done"))) setTimeout(onDone, 0);
          return next;
        });
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [tick, onDone]);
  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => setTick((k) => k + 1), 10_000);
    return () => clearInterval(t);
  }, [live]);
  return { jobs, refresh: () => setTick((k) => k + 1) };
}

export function MakeCvButton({ url, tab, company, state, make }: { url: string; tab: MakeJob["tab"]; company: string; state: string; make: ReturnType<typeof useMakeJobs> }) {
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (/已產 CV|已投遞/.test(state)) return null;
  const job = [...make.jobs].reverse().find((j) => j.url === url);
  const live = job?.state === "queued" || job?.state === "running";
  const start = async () => {
    setBusy(true);
    setErr(null);
    try {
      await api.makeCv(url, tab);
      setAsk(false);
      make.refresh();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button className="btn-sm btn-primary" disabled={live} onClick={() => (setErr(null), setAsk(true))}>
        {job?.state === "running" ? "產生中…" : job?.state === "queued" ? "排隊中…" : "產生履歷和求職信"}
      </button>
      {job?.state === "failed" && <span className="error make-err">沒有產生:{job.message}</span>}
      {ask && (
        <Modal
          title={`產生履歷和求職信 · ${company}`}
          onClose={() => setAsk(false)}
          closeLabel="取消"
          actions={
            <button className="btn-primary btn-sm" onClick={start} disabled={busy}>
              {busy ? "啟動中…" : "開始產生"}
            </button>
          }
        >
          <p>會照每日流程的做法產生,完成後出現在「投遞」頁。一份通常約 10 分鐘,最久約 25 分鐘,會用到 Claude 額度。</p>
          {/略過/.test(state) && <p className="badge-warn make-note">這個職缺先前標成「略過」,可能已經關閉。開始前會再檢查一次,關閉的不會產生。</p>}
          {err && <div className="error">{err}</div>}
        </Modal>
      )}
    </>
  );
}

export function LetterButton({ jd, company, running, quiet, onStarted }: { jd: string; company: string; running?: boolean; quiet?: boolean; onStarted: (runId: string) => void }) {
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const start = async () => {
    setBusy(true);
    setErr(null);
    try {
      const r = await api.startLetter(jd);
      setAsk(false);
      onStarted(r.runId);
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button className={quiet ? "btn-sm" : "btn-primary"} disabled={running} onClick={() => (setErr(null), setAsk(true))}>
        {running ? "求職信產生中…" : "產生求職信"}
      </button>
      {ask && (
        <Modal
          title={`產生求職信 · ${company}`}
          onClose={() => setAsk(false)}
          closeLabel="取消"
          actions={
            <button className="btn-primary btn-sm" onClick={start} disabled={busy}>
              {busy ? "啟動中…" : "開始產生"}
            </button>
          }
        >
          <p>依這份履歷和職缺寫一封求職信,完成後連結會寫進 Google Sheet。會用到 Claude 額度。</p>
          {err && <div className="error">{err}</div>}
        </Modal>
      )}
    </>
  );
}
