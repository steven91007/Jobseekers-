// Auto apply in the CV view: "Auto apply" queues a job-apply fill run that stops at the review page;
// the "Apply status" panel shows its screenshots, field table and blockers (works from a phone over
// Tailscale); "Confirm & submit" (two confirmations) is the only way the application gets submitted.
import { useCallback, useEffect, useRef, useState } from "react";
import { portalOf } from "../../shared/portal";
import { FILL_LABEL, fillText } from "../../shared/fills";
import type { ApplyField, ApplyInfo, RunStatus } from "../../shared/types";
import { ApiError, api } from "../api";
import { FormPanel, blankRequired as formBlanks, useForm } from "./FormPanel";
import { TODO_CHANGED, changed } from "./TodoBell";
import { LiveBrowser } from "./LiveBrowser";
import { Badge, Modal } from "./ui";

type Info = ApplyInfo & { runId: string | null; runStatus: RunStatus | null };

const base = (p: string | null) => (p ? p.split("/").pop() : null);

export function useApplyInfo(jd: string, reloadKey: number | string) {
  const [info, setInfo] = useState<Info | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    api
      .applyInfo(jd)
      .then((d) => {
        setInfo(d);
        setError(null);
      })
      .catch((e) => setError(String(e.message ?? e)));
  }, [jd]);
  useEffect(load, [load, reloadKey]);
  // poll while a fill run is queued/running or a submit is in progress
  const live = info?.runStatus === "running" || info?.runStatus === "queued" || info?.submitting;
  useEffect(() => {
    if (!live) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [live, load]);
  return { info, error, reload: load };
}

/** `lazy`: a row of the list; what the form needs is read when the button is pressed. */
export function ApplyButton({ jd, company, info: given, lazy, onStarted, onRefused }: { jd: string; company: string; info?: Info | null; lazy?: boolean; onStarted: (runId: string) => void; onRefused?: () => void }) {
  const [read, setRead] = useState<Info | null>(null);
  const info = lazy ? read : (given ?? null);
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  /** Why the server did not start: "closed" and "uncertain" can be overruled after a look, "applied" not. */
  const [stop, setStop] = useState<string | null>(null);
  const live = info?.runStatus === "running" || info?.runStatus === "queued";
  const submitted = info?.status?.state === "submitted";
  /** LinkedIn / Indeed: where the job has to be opened by the candidate. */
  const gate = info && (portalOf(info.url) ? info.url : info.status?.state === "blocked_login" && portalOf(info.status.url) ? info.url : null);
  const site = gate && (portalOf(gate) ?? portalOf(info!.status?.url));

  const start = async (force = false) => {
    setBusy(true);
    setErr(null);
    setStop(null);
    try {
      const r = await api.startApply(jd, url.trim(), force);
      setOpen(false);
      onStarted(r.runId);
    } catch (e) {
      setErr(String((e as Error).message ?? e));
      const code = e instanceof ApiError ? String(e.body.code ?? "") : "";
      setStop(code || null);
      if (code) onRefused?.();
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button
        onClick={async () => {
          setErr(null);
          setStop(null);
          const now = lazy ? await api.applyInfo(jd).catch((e) => (setErr(String((e as Error).message ?? e)), null)) : info;
          setRead(now);
          setUrl(now && (portalOf(now.url) || (now.status?.state === "blocked_login" && portalOf(now.status.url))) ? "" : now?.url ?? "");
          if (now) setOpen(true);
        }}
        className={lazy ? "btn-sm btn-primary" : info?.status ? "btn-sm" : "btn-sm btn-primary"}
        aria-label={`${live ? "填表中" : submitted ? "已投遞" : info?.status ? "重新自動填表" : "自動填表"} ${company}`}
        disabled={!lazy && (!info || live || info.submitting || !info.cvPdf || submitted)}
        title={submitted ? "已經送出,不會再投一次" : info && !info.cvPdf ? "這份申請沒有履歷 PDF" : "打開應徵表單並填好;絕不送出"}
      >
        {live ? "填表中…" : submitted ? "已投遞" : info?.status ? "重新自動填表" : "自動填表"}
      </button>
      {!open && err && <span className="error">{err}</span>}
      {open && info && (
        <Modal
          title={`自動填表 · ${company}`}
          onClose={() => setOpen(false)}
          closeLabel="關閉"
          actions={
            <button className="btn-primary" onClick={() => start(stop === "closed" || stop === "uncertain")} disabled={busy || !url.trim() || !!portalOf(url.trim()) || !info.cvPdf || stop === "applied"}>
              {busy ? "檢查職缺中…" : stop === "closed" ? "職缺還在,還是要填" : stop === "uncertain" ? "確定沒送出,重新填" : "填寫表單(不送出)"}
            </button>
          }
        >
          {gate && (
            <div className="apply-gate">
              <b>這個職缺在 {site},要從你自己的 Chrome 進去:</b>
              <ol>
                <li><a className="btn btn-sm btn-primary" href={gate} target="_blank" rel="noreferrer">在 Chrome 打開職缺 ↗</a></li>
                <li>按「Apply / 應徵」。跳到<b>公司網站</b>的話,把那個網址貼到下面,就能自動填。</li>
                <li>如果是在 {site} 站內申請:請直接在那裡投,投完把這一列的狀態改成「已送出」。</li>
              </ol>
            </div>
          )}
          <p>
            Claude 會在你電腦上的投遞瀏覽器打開這個職缺,用你的履歷和以前的回答填表,約 2 分鐘。它<b>絕不送出</b>。
            沒看過的題目會留給你,你在這個網頁直接選,再自己按<b>確認並送出</b>。
          </p>
          <label className="muted" style={{ display: "block", marginTop: 10 }}>
            {gate ? "公司申請頁的網址" : "職缺/申請表連結"}{info.urlSource && !gate ? <span className="faint">(來自 {info.urlSource})</span> : null}
          </label>
          <input
            type="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            style={{ width: "100%", marginTop: 4 }}
            placeholder="https://…(最好是公司自己的申請表)"
            aria-label="申請頁的網址"
          />
          {portalOf(url.trim()) && <p className="badge-warn" style={{ padding: 6 }}>這還是 {portalOf(url.trim())} 的網址,請貼公司網站的。</p>}
          <ul className="muted" style={{ marginTop: 10, paddingLeft: 18 }}>
            <li>履歷:{base(info.cvPdf) ?? <b>缺少</b>}</li>
            <li>
              求職信:{" "}
              {info.coverLetter?.available ? (
                <a href={api.applyCoverLetterUrl(jd)} target="_blank" rel="noreferrer">
                  {info.coverLetter.pdf}
                </a>
              ) : (
                "還沒有,表單上的求職信欄位會留白。要附的話,先關掉這裡按「產生求職信」"
              )}
              {info.coverLetter?.available && info.coverLetter.own === false && <b> 注意:這是同公司另一個職缺的信</b>}
            </li>
            <li>開始前會先看職缺還在不在、有沒有投過。已關閉就不填,並把狀態改成「職缺已關閉」。</li>
            <li>遇到登入、CAPTCHA 或 MFA 會停下;這些要你在電腦前完成。</li>
          </ul>
          {err && <p className="badge-bad" style={{ padding: 6 }}>{err}</p>}
        </Modal>
      )}
    </>
  );
}

const STATE_TONE: Record<string, string> = {
  filled_awaiting_confirm: "badge-warn",
  submitting: "badge-info",
  submitted: "badge-ok",
  blocked_login: "badge-warn",
  blocked_captcha: "badge-warn",
  blocked_mfa: "badge-warn",
  job_closed: "badge-neutral",
  submit_uncertain: "badge-warn",
  failed: "badge-bad",
  submit_failed: "badge-bad",
};
const SHOT: Record<string, string> = { "review.png": "填好的表單", "pre-submit.png": "送出前", "confirmation.png": "送出後" };
const SOURCE_LABEL: Record<string, string> = { profile: "個人資料", answers: "既有回答", generated: "Claude 撰寫", inferred: "推斷", blank: "空白", you: "你的答案", ai: "AI 判斷" };
const RUN_LABEL: Record<string, string> = { queued: "排隊中", running: "執行中" };
const SOURCE_TONE: Record<ApplyField["source"], string> = {
  profile: "badge-neutral",
  answers: "badge-neutral",
  generated: "badge-warn",
  inferred: "badge-warn",
  blank: "badge-bad",
  you: "badge-ok",
  ai: "badge-warn",
};

export function ApplyStatusPanel({ jd, name, info, error, onChanged }: { jd: string; /** Company and job, for the confirmation. */ name?: string; info: Info | null; error: string | null; onChanged: () => void }) {
  const [modal, setModal] = useState<null | "summary" | { shot: string } | "confirm1" | "confirm2">(null);
  const [liveOpen, setLiveOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  /** The candidate has looked at the answers of the AI. */
  const [seen, setSeen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  /** label → edited value (only rows the candidate changed). */
  const [edits, setEdits] = useState<Record<string, string>>({});
  const st = info?.status;
  const running = info?.runStatus === "running" || info?.runStatus === "queued";
  const form = useForm(jd, Boolean(st) && !running && !info?.submitting && st?.state !== "submitted" && st?.state !== "submitting");
  // an answer was given here: the row, the list above and the bell count the open questions too
  const left = form.view?.open ? formBlanks(form.view) : null;
  const leftWas = useRef<number | null>(null);
  useEffect(() => {
    if (left !== null && leftWas.current !== null && left !== leftWas.current) changed(TODO_CHANGED);
    leftWas.current = left;
  }, [left]);
  if (error) return <div className="error">讀不到填表狀態:{error}</div>;
  if (!info) return null;
  const s = info.status;
  const live = info.runStatus === "running" || info.runStatus === "queued";
  const liveButton = (
    <button className="btn-sm" onClick={() => setLiveOpen(true)} title="查看並操作你電腦上的投遞瀏覽器(手機也能用)">
      即時瀏覽器
    </button>
  );
  const liveView = liveOpen && <LiveBrowser jd={jd} preferTab={info.status?.targetId ?? null} onClose={() => setLiveOpen(false)} onChanged={onChanged} />;
  if (!s && !live && !info.screenshots.length)
    return (
      <div className="apply-panel" style={{ marginTop: 10, display: "flex", gap: 8, alignItems: "center" }}>
        <span className="label muted">投遞瀏覽器</span>
        {liveButton}
        {liveView}
      </div>
    );
  const shotUrl = (name: string, mtime: number) => api.applyScreenshotUrl(jd, name, mtime);
  const fields = info.fields ?? [];
  const open = form.view?.open ? form.view : null; // the real form, when its tab is open
  const blankRequired = open ? formBlanks(open) : fields.filter((f) => f.source === "blank" && f.required).length;
  const editable = s?.state === "filled_awaiting_confirm";
  const nEdited = fields.filter((f) => f.label in edits && edits[f.label] !== f.value).length;

  const submit = async () => {
    if (!s) return;
    setBusy(true);
    setErr(null);
    try {
      const changed = fields.filter((f) => f.label in edits && edits[f.label] !== f.value).map((f) => ({ label: f.label, value: edits[f.label] }));
      const r = await api.submitApply(jd, s.url, changed);
      if (r.error) setErr(r.error);
      setModal(null);
    } catch (e) {
      setErr(String((e as Error).message ?? e));
    } finally {
      setBusy(false);
      onChanged();
    }
  };

  const submitButton = s && (s.state === "filled_awaiting_confirm" || s.state === "submitting") && (
    <button
      className={blankRequired ? "btn-sm" : "btn-primary btn-sm"}
      disabled={!info.canSubmit || busy || live}
      onClick={() => (setSeen(false), setModal("confirm1"))}
      title={blankRequired ? "還有必填的題目沒有答案" : "在你電腦上的投遞瀏覽器送出已填好的表單"}
    >
      {info.submitting || busy ? "送出中…" : "確認並送出"}
    </button>
  );
  const checks = open ? open.fields.filter((f) => f.value.length && (f.source === "generated" || f.source === "inferred" || f.source === "ai")).map((f) => ({ label: f.label, value: f.value.join("、") }))
    : fields.filter((f) => f.value && (f.source === "generated" || f.source === "inferred" || f.source === "ai")).map((f) => ({ label: f.label, value: edits[f.label] ?? f.value }));

  return (
    <div className="apply-panel" style={{ marginTop: 10, borderTop: "1px solid var(--border)", paddingTop: 8 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span className="label muted">投遞狀態</span>
        {live && <Badge tone="badge-info">填表執行 {RUN_LABEL[info.runStatus ?? ""] ?? info.runStatus}</Badge>}
        {s && !live && <Badge tone={STATE_TONE[s.state] ?? "badge-neutral"}>{s.state === "filled_awaiting_confirm" ? fillText({ state: s.state, position: null, blank: blankRequired }) : FILL_LABEL[s.state]}</Badge>}
        {s && !live && (
          <span className="muted" style={{ fontSize: 12 }}>
            {s.formType ? `${s.formType} · ` : ""}
            {s.finishedAt ? `${new Date(s.submittedAt ?? s.finishedAt).toLocaleString()}` : ""}
          </span>
        )}
        <span style={{ flex: 1 }} />
        {liveButton}
        {info.summary && (
          <button className="btn-sm" onClick={() => setModal("summary")}>
            摘要
          </button>
        )}
        {!open && submitButton}
      </div>

      {(s?.blocker || info.help || s?.submitError || s?.notes) && (
        <div style={{ marginTop: 6, fontSize: 13 }}>
          {s?.blocker && <div className="badge-warn" style={{ padding: "4px 6px" }}>{s.state === "job_closed" ? "看到的原因" : "卡住原因"}:{s.blocker}</div>}
          {s?.submitError && <div className="badge-bad" style={{ padding: "4px 6px", marginTop: 4 }}>{s.submitError}</div>}
          {info.help && <div className="muted" style={{ marginTop: 4 }}>在電腦前:{info.help}</div>}
          {s?.notes && <div className="faint" style={{ marginTop: 4 }}>備註:{s.notes}</div>}
          {s?.confirmationText && <div className="muted" style={{ marginTop: 4 }}>看到的確認訊息:「{s.confirmationText}」</div>}
        </div>
      )}
      {err && <div className="badge-bad" style={{ padding: "4px 6px", marginTop: 4 }}>{err}</div>}
      {(info.coverLetter || s?.coverLetter) && (
        <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
          求職信:{" "}
          {info.coverLetter?.source === "generated" || s?.coverLetter?.source === "generated" ? <b>這次新產生</b> : info.coverLetter ? "既有" : "無"}
          {info.coverLetter && info.coverLetter.scored === false ? <Badge tone="badge-warn">未評分</Badge> : null}
          {s?.coverLetter?.verdict ? ` · Codex ${s.coverLetter.verdict}` : ""}
          {s?.coverLetter ? ` · ${s.coverLetter.uploaded ? "已上傳" : s.coverLetter.pasted ? "已貼上" : "表單沒用到"}` : ""}
          {s?.coverLetter?.error ? ` · ${s.coverLetter.error}` : ""}
          {info.coverLetter?.available && (
            <>
              {" · "}
              <a href={api.applyCoverLetterUrl(jd)} target="_blank" rel="noreferrer">
                看 PDF ↗
              </a>
            </>
          )}
        </div>
      )}
      {info.sheet && (
        <div className="faint" style={{ fontSize: 12, marginTop: 4 }} title={info.sheet.output}>
          Google Sheet:{info.sheet.ok ? (info.sheet.updated ? "該列已設為 履歷送出" : "已新增一列,狀態 履歷送出") : "沒有更新到。申請已經送出,請在上面把狀態改成「已送出」,不要再送一次"}
        </div>
      )}

      {info.screenshots.length > 0 && (
        <div style={{ display: "flex", gap: 6, overflowX: "auto", marginTop: 8, paddingBottom: 4 }}>
          {info.screenshots.map((sh) => (
            <button key={sh.name} className="btn-ghost" style={{ padding: 0, flex: "0 0 auto", textAlign: "center" }} onClick={() => setModal({ shot: sh.name })}>
              <img
                src={shotUrl(sh.name, sh.mtime)}
                alt={sh.name}
                style={{ height: 72, width: 96, objectFit: "cover", objectPosition: "top", borderRadius: 4, border: "1px solid var(--border)", display: "block" }}
              />
              <span className="faint" style={{ fontSize: 11 }}>{SHOT[sh.name] ?? "過程"}</span>
            </button>
          ))}
        </div>
      )}

      {s && !live && s.state !== "submitted" && s.state !== "submitting" && <FormPanel jd={jd} form={form} />}
      {open && submitButton && <div className="apply-end">{blankRequired > 0 && <span className="muted">還有 {blankRequired} 題必填沒有答案</span>}{submitButton}</div>}

      {fields.length > 0 && !open && (
        <div style={{ overflowX: "auto", marginTop: 6 }}>
          <table className="apply-fields" style={{ width: "100%", fontSize: 12, borderCollapse: "collapse" }}>
            <thead>
              <tr className="muted" style={{ textAlign: "left" }}>
                <th style={{ padding: "2px 6px" }}>欄位</th>
                <th style={{ padding: "2px 6px" }}>值</th>
                <th style={{ padding: "2px 6px" }}>來源</th>
              </tr>
            </thead>
            <tbody>
              {fields.map((f, i) => (
                <tr
                  key={i}
                  style={{
                    background: f.source === "blank" && f.required ? "var(--bad-soft)" : f.source === "inferred" || f.source === "generated" ? "var(--warn-soft)" : undefined,
                    borderTop: "1px solid var(--border)",
                  }}
                >
                  <td style={{ padding: "3px 6px", verticalAlign: "top" }}>
                    {f.label}
                    {f.required ? <b title="必填"> *</b> : null}
                  </td>
                  <td style={{ padding: "3px 6px", verticalAlign: "top", overflowWrap: "anywhere" }}>
                    {editable && (f.source === "generated" || f.source === "inferred") ? (
                      <>
                        <div className="faint" style={{ fontWeight: 600 }}>請確認{f.edited ? "(已修改)" : ""}</div>
                        <textarea
                          value={edits[f.label] ?? f.value}
                          onChange={(e) => setEdits((m) => ({ ...m, [f.label]: e.target.value }))}
                          rows={f.value.length > 80 ? 5 : 1}
                          style={{ width: "100%", fontSize: 12 }}
                          aria-label={`修改 ${f.label}`}
                        />
                        {f.source === "generated" && (
                          <div className="faint">{(edits[f.label] ?? f.value).trim().split(/\s+/).filter(Boolean).length} 字(英文最多 120 字)</div>
                        )}
                      </>
                    ) : (
                      f.value || <span className="faint">—</span>
                    )}
                    {f.note ? <div className="faint">{f.note}</div> : null}
                  </td>
                  <td style={{ padding: "3px 6px", verticalAlign: "top" }}>
                    <Badge tone={f.source === "blank" && !f.required ? "badge-neutral" : SOURCE_TONE[f.source]}>{f.source === "blank" && !f.required ? "沒填(選填)" : SOURCE_LABEL[f.source] ?? f.source}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {liveView}
      {modal === "summary" && info.summary && (
        <Modal title="投遞摘要" onClose={() => setModal(null)} closeLabel="關閉">
          <pre style={{ whiteSpace: "pre-wrap", fontSize: 12 }}>{info.summary}</pre>
        </Modal>
      )}
      {modal && typeof modal === "object" && (
        <Modal
          title={modal.shot.replace(".png", "")}
          onClose={() => setModal(null)}
          closeLabel="關閉"
          actions={
            <a className="btn btn-sm" href={shotUrl(modal.shot, Date.now())} target="_blank" rel="noreferrer">
              原尺寸 ↗
            </a>
          }
        >
          <img src={shotUrl(modal.shot, info.screenshots.find((x) => x.name === modal.shot)?.mtime ?? 0)} alt={modal.shot} style={{ width: "100%" }} />
        </Modal>
      )}
      {modal === "confirm1" && s && (
        <Modal
          title="要送出這份申請嗎?"
          onClose={() => setModal(null)}
          closeLabel={blankRequired ? "回去補答案" : "關閉"}
          actions={
            <button className={blankRequired ? "btn-sm" : "btn-sm btn-primary"} disabled={checks.length > 0 && !seen} onClick={() => setModal("confirm2")}>
              {blankRequired ? "還是要繼續…" : "繼續…"}
            </button>
          }
        >
          {name && <p className="apply-name">{name}</p>}
          {blankRequired > 0 && (
            <p className="badge-bad" style={{ padding: 6 }}>
              還有 {blankRequired} 題必填沒有答案,網站很可能會拒收。
            </p>
          )}
          {checks.length > 0 && (
            <div className="badge-warn apply-checks">
              <b>這 {checks.length} 個答案是 AI 判斷的:</b>
              <ul>{checks.map((c) => <li key={c.label}>{c.label} <b>{c.value.length > 200 ? `${c.value.slice(0, 200)}…` : c.value}</b></li>)}</ul>
              <label><input type="checkbox" checked={seen} onChange={(e) => setSeen(e.target.checked)} /> 我看過了,答案沒有錯</label>
              {nEdited > 0 && <div>你修改的 {nEdited} 個值會在送出前寫進表單。</div>}
            </div>
          )}
          <p className="muted">
            會在投遞瀏覽器按下「{s.submitControl?.text ?? "Submit"}」,送出後不能收回。
            <span className="faint" style={{ overflowWrap: "anywhere" }}> {s.url}</span>
          </p>
        </Modal>
      )}
      {modal === "confirm2" && s && (
        <Modal
          title="最後確認"
          onClose={() => setModal(null)}
          closeLabel="關閉"
          actions={
            <button className="btn-primary" onClick={submit} disabled={busy}>
              {busy ? "送出中…" : `是,送出到 ${name?.split(" · ")[0] ?? "公司"}`}
            </button>
          }
        >
          {name && <p className="apply-name">{name}</p>}
          <p>
            <b>最後機會。</b>按下後申請會寄給公司,Google Sheet 的狀態會改成「履歷送出」。
          </p>
        </Modal>
      )}
    </div>
  );
}
