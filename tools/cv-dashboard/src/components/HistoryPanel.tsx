// 進度紀錄 of one application: the day of every stage change (editable) and the notes of each interview round.
import { useState } from "react";
import { ROUNDS, progress, type Interview, type StageEvent, type TrackedApp } from "../../shared/report";
import { api } from "../api";
import { errText, statusTone } from "./pipelineBits";
import { Badge } from "./ui";

const SOURCE: Record<StageEvent["source"], string> = { web: "網頁", mail: "信件判讀", sheet: "Sheet", import: "舊紀錄" };
const ROUND_NAME = ["第一關", "第二關", "第三關", "第四關", "第五關"];

export function EventDate({ e, onSaved }: { e: StageEvent; onSaved: () => void }) {
  const [edit, setEdit] = useState(false);
  const [value, setValue] = useState(e.date ?? "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await api.setEventDate(e.id, value);
      setEdit(false);
      onSaved();
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy(false);
    }
  };
  if (!edit)
    return (
      <button className="btn-ghost hist-date" onClick={() => (setValue(e.date ?? ""), setEdit(true))} title="點一下改日期">
        {e.date ?? "補日期"}
      </button>
    );
  return (
    <span className="hist-edit">
      <input type="date" value={value} max={new Date().toLocaleDateString("sv-SE")} onChange={(x) => setValue(x.target.value)} aria-label={`${e.status}的日期`} />
      <button className="btn-sm btn-primary" onClick={save} disabled={busy || !value}>
        {busy ? "儲存中…" : "儲存"}
      </button>
      <button className="btn-sm" onClick={() => setEdit(false)} disabled={busy}>
        取消
      </button>
      {err && <span className="error">{err}</span>}
    </span>
  );
}

const EMPTY: Omit<Interview, "round"> = { held_on: null, format: "", interviewer: "", notes: "", feedback: "", reflection: "", rating: null };

function InterviewForm({ app, round, value, day, onSaved }: { app: number; round: number; value?: Interview; day: string | null; onSaved: () => void }) {
  const [open, setOpen] = useState(false);
  const [v, setV] = useState<Interview>({ ...EMPTY, held_on: day, ...value, round });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ bad: boolean; text: string } | null>(null);
  const set = (p: Partial<Interview>) => setV((x) => ({ ...x, ...p }));
  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.saveInterview({ ...v, app });
      setMsg(r.sheet ? { bad: false, text: "已儲存,Sheet 也更新了" } : { bad: true, text: "已存在資料庫,但 Sheet 沒有更新" });
      setOpen(false);
      onSaved();
    } catch (e) {
      setMsg({ bad: true, text: `沒有存到:${errText(e)}` });
    } finally {
      setBusy(false);
    }
  };
  const area = (key: "feedback" | "reflection" | "notes", label: string, hint: string) => (
    <label>
      {label}
      <textarea rows={3} value={v[key]} placeholder={hint} onChange={(e) => set({ [key]: e.target.value })} />
    </label>
  );
  const name = ROUND_NAME[round - 1];
  return (
    <div className="iv">
      <div className="iv-head">
        <b>{name}面試</b>
        {value?.held_on && <span className="muted">{value.held_on}</span>}
        {value?.rating && <Badge>自評 {value.rating}/5</Badge>}
        <button className="btn-sm" onClick={() => (setV({ ...EMPTY, held_on: day, ...value, round }), setOpen((o) => !o))} aria-expanded={open}>
          {open ? "收起" : value ? "修改" : "記錄這一關"}
        </button>
      </div>
      {!open && value && (
        <dl className="iv-text">
          {([["公司的回饋", value.feedback], ["自己的反思", value.reflection], ["問了什麼", value.notes], ["面試官", value.interviewer], ["形式", value.format]] as const).map(
            ([k, t]) => t && (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{t}</dd>
              </div>
            ),
          )}
        </dl>
      )}
      {open && (
        <div className="iv-form">
          <div className="iv-row">
            <label>
              面試日期
              <input type="date" value={v.held_on ?? ""} onChange={(e) => set({ held_on: e.target.value || null })} />
            </label>
            <label>
              形式
              <select value={v.format} onChange={(e) => set({ format: e.target.value })}>
                {[...new Set(["", "人資電話", "技術面試", "主管面試", "作業或實作", "小組面試", v.format])].map((x) => (
                  <option key={x} value={x}>
                    {x || "未選"}
                  </option>
                ))}
              </select>
            </label>
            <label>
              自評
              <select value={v.rating ?? ""} onChange={(e) => set({ rating: e.target.value ? Number(e.target.value) : null })}>
                <option value="">未選</option>
                {[5, 4, 3, 2, 1].map((n) => (
                  <option key={n} value={n}>
                    {n} 分
                  </option>
                ))}
              </select>
            </label>
            <label>
              面試官
              <input value={v.interviewer} onChange={(e) => set({ interviewer: e.target.value })} />
            </label>
          </div>
          {area("feedback", "公司的回饋", "對方說了什麼")}
          {area("reflection", "自己的反思", "哪裡答得好、下次要改什麼")}
          {area("notes", "問了什麼", "題目和重點")}
          <button className="btn-primary btn-sm" onClick={save} disabled={busy}>
            {busy ? "儲存中…" : "儲存"}
          </button>
        </div>
      )}
      {msg && <div className={msg.bad ? "error" : "muted"}>{msg.text}</div>}
    </div>
  );
}

export function HistoryPanel({ a, onChanged }: { a: TrackedApp; onChanged: () => void }) {
  const p = progress(a);
  const rounds = Math.max(p.round, ...a.interviews.map((i) => i.round), 0);
  return (
    <div className="hist">
      <ol className="hist-list" aria-label="進度紀錄">
        {a.events.map((e) => (
          <li key={e.id}>
            <EventDate e={e} onSaved={onChanged} />
            <Badge tone={statusTone(e.status)}>{e.status}</Badge>
            <span className="faint">{e.seen ? "發現變更的日期" : SOURCE[e.source]}</span>
          </li>
        ))}
      </ol>
      {Array.from({ length: rounds }, (_, i) => i + 1).map((n) => (
        <InterviewForm key={n} app={a.id} round={n} value={a.interviews.find((i) => i.round === n)} day={a.events.find((e) => e.status === ROUNDS[n - 1])?.date ?? null} onSaved={onChanged} />
      ))}
    </div>
  );
}
