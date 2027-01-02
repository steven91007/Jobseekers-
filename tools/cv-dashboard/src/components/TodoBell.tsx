// The bell at the top right of every page: how many things wait for the candidate, and what to do about each.
import { useCallback, useEffect, useRef, useState } from "react";
import type { Todo, TodoList } from "../../shared/todo";
import { api } from "../api";
import { canNotify, jobHref } from "./Toasts";
import { errText } from "./pipelineBits";

/** Sent on window after an edit, so that the bell and the page agree. */
export const TODO_CHANGED = "cvd-todo";
export const STATUS_CHANGED = "cvd-status";
export const changed = (name: string) => void window.dispatchEvent(new Event(name));

const when = (iso: string) => `${Number(iso.slice(5, 7))}/${Number(iso.slice(8, 10))}${iso.length > 10 ? ` ${iso.slice(11, 16)}` : ""}`;

export function TodoBell() {
  const [list, setList] = useState<TodoList | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [ask, setAsk] = useState(() => canNotify() && Notification.permission === "default");
  const [undo, setUndo] = useState<Todo | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const asked = useRef(0);
  const load = useCallback(async () => {
    const n = ++asked.current; // an older answer must not bring back what was just done
    try {
      const l = await api.todo();
      if (n === asked.current) {
        setList(l);
        setErr(null);
      }
    } catch (e) {
      if (n === asked.current) setErr(errText(e));
    }
  }, []);
  useEffect(() => {
    const again = () => void load();
    const seen = () => document.visibilityState === "visible" && again();
    again();
    const t = setInterval(seen, 5 * 60_000);
    window.addEventListener(TODO_CHANGED, again);
    document.addEventListener("visibilitychange", seen);
    return () => {
      clearInterval(t);
      window.removeEventListener(TODO_CHANGED, again);
      document.removeEventListener("visibilitychange", seen);
    };
  }, [load]);
  useEffect(() => {
    if (!open) return;
    const out = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("mousedown", out);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", out);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  const act = async (name: string, f: () => Promise<unknown>, event = TODO_CHANGED) => {
    setBusy(name);
    setErr(null);
    try {
      await f();
      await load();
      changed(event);
      return true;
    } catch (e) {
      setErr(errText(e));
      return false;
    } finally {
      setBusy("");
    }
  };
  const done = async (t: Todo) => {
    if (await act(t.key, () => api.formMailDone(t.id!))) setUndo(t);
  };
  const setStatus = (t: Todo) =>
    act(
      t.key,
      () => api.pipelineStatus({ url: t.sub!.url, row: t.sub!.row, company: t.company, title: t.title, city: "", country: "", type: "", status: t.sub!.to, from: t.sub!.status }),
      STATUS_CHANGED,
    );
  const items = list?.items ?? [];
  const n = items.length;
  return (
    <div className="bell" ref={box}>
      <button ref={button} className="btn-ghost bell-btn" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label={list ? `待處理 ${n} 件` : "待處理"} title="要你處理的事">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M6 9a6 6 0 0 1 12 0c0 6 2.5 7 2.5 7h-17S6 15 6 9M10 20a2.2 2.2 0 0 0 4 0" />
        </svg>
        {list && <span className={`bell-n${n ? "" : " zero"}`}>{n > 99 ? "99+" : n}</span>}
      </button>
      {open && (
        <section className="bell-menu panel" aria-label="待處理">
          <div className="bell-head">
            <b>待處理{n ? ` ${n} 件` : ""}</b>
            {list?.checked && <span className="muted">上次檢查 {when(list.checked)}</span>}
            <button className="btn-sm" disabled={busy !== ""} onClick={() => void act("scan", api.formMailScan)} title="讀最近 3 天的 Gmail 和未來 7 天的行事曆">
              {busy === "scan" ? "檢查中…" : "檢查信箱"}
            </button>
          </div>
          {err && <div className="error">{err}</div>}
          {!list && !err && <p className="muted bell-empty">載入中…</p>}
          {list && !n && <p className="muted bell-empty">目前沒有要處理的事。</p>}
          {items.map((t) => (
            <div key={t.key} className="bell-item">
              <b>{t.text}</b>
              <span>{[t.company, t.title].filter((x, i, a) => x && a.indexOf(x) === i).join(" · ")}</span>
              <span className="muted">{t.date && when(t.date)}{t.type === "interview" ? "" : t.type === "fill" || t.type === "stuck" ? " 填表" : " 來信"}</span>
              <span className="bell-actions">
                {t.link && (
                  <a className="btn btn-sm btn-primary" href={t.link} target="_blank" rel="noreferrer">
                    開啟表單 ↗
                  </a>
                )}
                {t.sub && (
                  <button className="btn-sm btn-primary" disabled={busy !== ""} onClick={() => void setStatus(t)} title="直接寫進 Google Sheet">
                    {busy === t.key ? "儲存中…" : t.sub.to === "被拒絕" ? "改成被拒絕" : "改成已送出"}
                  </button>
                )}
                {t.mail && (
                  <a className="btn btn-sm" href={t.mail} target="_blank" rel="noreferrer">
                    看信 ↗
                  </a>
                )}
                {t.jd && (t.type === "fill" || t.type === "stuck") && (
                  <a className="btn btn-sm btn-primary" href={jobHref(t.jd)} aria-label={`${t.type === "stuck" ? "去處理" : t.blank ? "補答案" : "檢查並送出"} ${t.company}`} onClick={() => setOpen(false)}>
                    {t.type === "stuck" ? "去處理" : t.blank ? "補答案" : "檢查並送出"}
                  </a>
                )}
                {t.type === "stuck" && (
                  <button className="btn-sm" disabled={busy !== ""} onClick={() => void act(t.key, () => api.dismissFill(t.jd!))}>
                    知道了
                  </button>
                )}
                {t.jd && t.type !== "fill" && t.type !== "stuck" && (
                  <a className="btn btn-sm" href={`#/app/${encodeURIComponent(t.jd)}`} onClick={() => setOpen(false)}>
                    {t.type === "form" ? "履歷和表單問答" : "履歷"}
                  </a>
                )}
                {t.id && (
                  <button className="btn-sm" disabled={busy !== ""} onClick={() => void done(t)}>
                    {busy === t.key ? "儲存中…" : "處理好了"}
                  </button>
                )}
              </span>
            </div>
          ))}
          {ask && (
            <div className="bell-item bell-undo">
              <span className="muted">填表完成時,在這台電腦跳出通知?</span>
              <button className="btn-sm" onClick={() => void Notification.requestPermission().then((p) => setAsk(p === "default"))}>
                開啟通知
              </button>
            </div>
          )}
          {undo && (
            <div className="bell-item bell-undo">
              <span className="muted">{undo.company} 已標記處理好</span>
              <button className="btn-sm" disabled={busy !== ""} onClick={() => void act("undo", () => api.formMailDone(undo.id!, true)).then((ok) => ok && setUndo(null))}>
                復原
              </button>
            </div>
          )}
          {list !== null && list.followups > 0 && <p className="muted bell-foot">不急:{list.followups} 家投遞超過 10 天沒有回覆,有空可以寫信追蹤。</p>}
        </section>
      )}
    </div>
  );
}
