// "自動填表好了" on whatever page is open, and as a message of the browser when the page is in the background.
import { useEffect } from "react";
import type { BoardEvent } from "../../shared/types";

export type FillDone = Extract<BoardEvent, { type: "fill-done" }>;
export const jobHref = (jd: string) => `#/job/${encodeURIComponent(jd)}`;

export const canNotify = () => typeof Notification !== "undefined" && window.isSecureContext;

export function browserNote(d: FillDone): void {
  if (!canNotify() || Notification.permission !== "granted" || document.visibilityState === "visible") return;
  try {
    const n = new Notification(d.company, { body: d.text, tag: `fill-${d.jd}` });
    n.onclick = () => {
      window.focus();
      window.location.hash = jobHref(d.jd);
      n.close();
    };
  } catch {
    /* phones only allow this from a service worker: the bell and the list still show it */
  }
}

export function Toasts({ list, onClose }: { list: FillDone[]; onClose: (jds: string[]) => void }) {
  // the bell and the list keep them: the message itself goes after a while, and when the job is opened
  useEffect(() => {
    if (!list.length) return;
    const t = setTimeout(() => onClose(list.map((d) => d.jd)), 20_000);
    return () => clearTimeout(t);
  }, [list, onClose]);
  useEffect(() => {
    const opened = () => onClose(list.filter((d) => window.location.hash === jobHref(d.jd)).map((d) => d.jd));
    window.addEventListener("hashchange", opened);
    return () => window.removeEventListener("hashchange", opened);
  }, [list, onClose]);
  const one = list.length === 1 ? list[0] : null;
  const all = () => onClose(list.map((d) => d.jd));
  return (
    <div className="toasts" role="status" aria-live="polite">
      {list.length > 0 && (
        <div className="toast panel">
          {one ? (
            <div><b>{one.company}</b><div>{one.text}</div></div>
          ) : (
            <div><b>{list.length} 份自動填表跑完了,請看一下</b><div className="muted">{list.map((d) => d.company).join("、")}</div></div>
          )}
          <a
            className="btn btn-sm btn-primary"
            href={one ? jobHref(one.jd) : "#/"}
            aria-label={one ? `查看 ${one.company}` : "查看全部"}
            onClick={() => (all(), !one && setTimeout(() => window.scrollTo({ top: 0 }), 50))}
          >
            {one?.state === "filled_awaiting_confirm" ? "去確認" : "查看"}
          </a>
          <button className="btn-sm btn-ghost" onClick={all} aria-label="關閉通知">✕</button>
        </div>
      )}
    </div>
  );
}
