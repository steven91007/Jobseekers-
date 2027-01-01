// 待補填表單, on top of the 職缺 page: a company asked for more answers by mail. Open its form, paste the questions into
// 表單問答, mark it when done. Nothing is filled or sent from here.
import { useEffect, useState } from "react";
import type { Job } from "../../shared/jobs";
import type { FormMail, FormMailList } from "../../shared/pipeline";
import { api } from "../api";
import { TODO_CHANGED, changed } from "./TodoBell";
import { SubmissionApply, errText } from "./pipelineBits";

const when = (iso: string) => `${Number(iso.slice(5, 7))}/${Number(iso.slice(8, 10))} ${iso.slice(11, 16)}`;

export function FormMailPanel({ jobs, onOpenRun }: { jobs: Job[]; onOpenRun?: (jd: string, runId: string) => void }) {
  const [list, setList] = useState<FormMailList | null>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [marked, setMarked] = useState<FormMail | null>(null);
  useEffect(() => {
    const load = () => void api.formMail().then(setList, (e) => setErr(errText(e)));
    load();
    window.addEventListener(TODO_CHANGED, load);
    return () => window.removeEventListener(TODO_CHANGED, load);
  }, []);
  const act = async (name: string, f: () => Promise<FormMailList>, after?: () => void) => {
    setBusy(name);
    setErr(null);
    try {
      setList(await f());
      after?.();
      changed(TODO_CHANGED);
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy("");
    }
  };
  const ended = (m: FormMail) => m.jd !== null && jobs.some((j) => j.sub?.jd === m.jd && j.stage === "closed");
  const open = (list?.items ?? []).filter((m) => (m.kind ?? "form") === "form" && !m.done && !ended(m));
  return (
    <section className={`form-mail panel${open.length ? " waiting" : ""}`} aria-label="待補填表單">
      <div className="form-mail-bar">
        <b>待補填表單{open.length ? ` ${open.length}` : ""}</b>
        <span className="muted">
          {open.length ? "公司來信請你再回答幾個問題" : "目前沒有"}
          {list?.checked ? ` · 上次檢查 ${when(list.checked)}` : ""}
        </span>
        <button className="btn-sm" disabled={busy !== ""} onClick={() => void act("scan", api.formMailScan)} title="讀最近 3 天的 Gmail;每天 00:30 也會自動檢查">
          {busy === "scan" ? "檢查中,約半分鐘…" : "檢查信箱"}
        </button>
      </div>
      {err && <div className="error">{err}</div>}
      {open.map((m) => (
        <div key={m.id} className="form-mail-item">
          <span className="form-mail-text">
            <b>{m.company}</b>
            <span>{m.title || m.subject}</span>
            <span className="muted">{when(m.date)} 收到</span>
          </span>
          <span className="row-actions">
            {m.link && (
              <a className="btn btn-sm btn-primary" href={m.link} target="_blank" rel="noreferrer">
                開啟表單 ↗
              </a>
            )}
            <a className="btn btn-sm" href={`https://mail.google.com/mail/#all/${m.id}`} target="_blank" rel="noreferrer">
              看信 ↗
            </a>
            {m.jd && <SubmissionApply jd={m.jd} company={m.company} onOpenRun={onOpenRun} />}
            <button className="btn-sm" disabled={busy !== ""} onClick={() => void act(m.id, () => api.formMailDone(m.id), () => setMarked(m))}>
              {busy === m.id ? "儲存中…" : "標記已完成"}
            </button>
          </span>
        </div>
      ))}
      {marked && (
        <div className="form-mail-item">
          <span className="form-mail-text muted">{marked.company} 已標記完成</span>
          <button className="btn-sm" disabled={busy !== ""} onClick={() => void act("undo", () => api.formMailDone(marked.id, true), () => setMarked(null))}>
            復原
          </button>
        </div>
      )}
    </section>
  );
}
