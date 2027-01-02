// 自動填表 on the 職缺 page: every fill with its state, what waits for the candidate first.
import { useCallback, useEffect, useState } from "react";
import { BULK_SKIP, FILL_TONE, bulkState, fillGroup, fillText, type BulkItem, type Fill, type FillList } from "../../shared/fills";
import { api } from "../api";
import { TODO_CHANGED, changed } from "./TodoBell";
import { errText } from "./pipelineBits";
import { Badge } from "./ui";

/** Read again when a fill run starts or ends (runsKey), when something is done on this page, and once a minute. */
export function useFills(runsKey: string) {
  const [list, setList] = useState<FillList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => void api.fills().then((l) => (setList(l), setError(null)), (e) => setError(errText(e))), []);
  useEffect(load, [load, runsKey]);
  useEffect(() => {
    const t = setInterval(() => document.visibilityState === "visible" && load(), 60_000);
    window.addEventListener(TODO_CHANGED, load);
    return () => {
      clearInterval(t);
      window.removeEventListener(TODO_CHANGED, load);
    };
  }, [load]);
  return { list, error, load };
}

/** The button of a filled form. */
export const confirmText = (f: Fill) => (f.blank ? "補答案" : "檢查並送出");
export const FillBadge = ({ f }: { f: Fill }) => <Badge tone={f.state === "job_closed" ? "badge-neutral" : FILL_TONE[fillGroup(f.state)]}>{fillText(f)}</Badge>;

const DAY = 86_400_000;
const ORDER = { confirm: 0, stuck: 1, working: 2, done: 3 };
const ACTION = { stuck: "處理", working: "看進度", done: "查看" };
const when = (iso: string) => (iso ? new Date(iso).toLocaleString("zh-TW", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }) : "");

/** `over`: applications whose Sheet row says they were sent or ended by hand; nothing to confirm there. */
export function FillPanel({ fills, error, max, full, over, onOpen, onChanged }: { fills: Fill[]; error: string | null; max: number; /** So many filled forms are open that the waiting ones hold. */ full: boolean; over: Set<string>; onOpen: (jd: string) => void; onChanged: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const shown = fills
    .filter((f) => {
      const g = fillGroup(f.state);
      if (g === "working") return true;
      if (f.dismissed) return false;
      return g === "done" ? Date.now() - Date.parse(f.at) < DAY : !over.has(f.jd);
    })
    .sort((a, b) => ORDER[fillGroup(a.state)] - ORDER[fillGroup(b.state)] || b.at.localeCompare(a.at));
  if (!shown.length && !error) return null;
  const n = (g: keyof typeof ORDER) => shown.filter((f) => fillGroup(f.state) === g).length;
  const act = (p: Promise<unknown>) => {
    setErr(null);
    void p.then(onChanged, (e) => setErr(errText(e)));
  };
  const some = all ? shown : shown.slice(0, window.innerWidth < 760 ? 3 : 8);
  const waiting = shown.filter((f) => f.state === "queued").length;
  return (
    <section className="panel fills" aria-label="自動填表">
      <div className="panel-head">
        <h2>自動填表</h2>
        <span className="muted" role="status">
          {[n("confirm") && `${n("confirm")} 份等你確認`, n("stuck") && `${n("stuck")} 份要處理`, n("working") - waiting > 0 && `${n("working") - waiting} 份填表中`, waiting && (full ? `${waiting} 份排隊,等你處理掉幾份填好的就會繼續` : `${waiting} 份排隊(一次最多 ${max} 份)`), n("done") && `今天完成 ${n("done")} 份`].filter(Boolean).join(" · ")}
        </span>
        {waiting > 1 && <button className="btn-sm" onClick={() => act(api.stopBulk())} title="排隊中的不填了;正在填的會填完">停止排隊</button>}
      </div>
      {(err || error) && <div className="error">{err ?? `讀不到填表狀態:${error}`}</div>}
      <ul>
        {some.map((f) => {
          const g = fillGroup(f.state);
          const action = g === "confirm" ? confirmText(f) : ACTION[g];
          return (
            <li key={f.jd} className={`fill-${g}`}>
              <FillBadge f={f} />
              <div className="fill-text">
                <b>{f.company}</b> <span className="muted">{f.title}</span>
                <div className="muted fill-more">
                  {[f.why, when(f.at)].filter(Boolean).join(" · ")}
                </div>
              </div>
              <div className="row-actions">
                {g === "working" && f.runId && (
                  <button className="btn-sm btn-ghost" onClick={() => act(api.cancelRun(f.runId!))} aria-label={`取消填表 ${f.company}`}>取消</button>
                )}
                {(g === "stuck" || g === "done") && (
                  <button className="btn-sm btn-ghost" onClick={() => act(api.dismissFill(f.jd).then(() => changed(TODO_CHANGED)))} title="從這個清單和右上角的待處理拿掉" aria-label={`不再提醒 ${f.company}`}>不再提醒</button>
                )}
                <button className={g === "confirm" ? "btn-sm btn-primary" : "btn-sm"} onClick={() => onOpen(f.jd)} aria-label={`${action} ${f.company}`}>{action}</button>
              </div>
            </li>
          );
        })}
      </ul>
      {shown.length > some.length && <button className="btn-sm btn-ghost fill-all" onClick={() => setAll(true)}>全部顯示({shown.length})</button>}
    </section>
  );
}

/** 一次填多份: the picked applications, at most `max`, started together. */
export function FillBar({ picked, max, onDone, onCancel }: { picked: { jd: string; company: string }[]; max: number; onDone: (failed: string[]) => void; onCancel: () => void }) {
  const [busy, setBusy] = useState(false);
  const start = async () => {
    setBusy(true);
    // no address = the one of the application; closed or already sent postings are refused by the server
    const r = await Promise.allSettled(picked.map((p) => api.startApply(p.jd, "")));
    setBusy(false);
    onDone(r.flatMap((x, i) => (x.status === "rejected" ? [`${picked[i].company}:${errText(x.reason)}`] : [])));
  };
  return (
    <div className="fill-bar panel" role="region" aria-label="一次填多份">
      <span><b>已選 {picked.length} / {max}</b> <span className="muted">只會填表,不會送出</span></span>
      <span className="spacer" />
      <button className="btn-sm" onClick={onCancel} disabled={busy}>取消</button>
      <button className="btn-sm btn-primary" onClick={() => void start()} disabled={busy || !picked.length}>{busy ? "檢查職缺中…" : `開始填 ${picked.length} 份`}</button>
    </div>
  );
}

export interface BulkJob {
  jd: string;
  company: string;
  score: number;
}
const MINUTES = 3; // one AI fill, rather too long than too short

/** 全部自動填: what will be filled and what not, then all of them are queued; the server fills a few at a time. */
export function BulkBar({ jobs, fills, max, maxOpen, onDone, onCancel }: { jobs: BulkJob[]; fills: Map<string, Fill>; max: number; maxOpen: number; onDone: (failed: string[]) => void; onCancel: () => void }) {
  const [items, setItems] = useState<Map<string, BulkItem> | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [asked, setAsked] = useState<number | null>(null);
  const [done, setDone] = useState<{ n: number; of: number } | null>(null); // `of` is kept: the list gets shorter while they start
  useEffect(() => void api.bulk().then((l) => setItems(new Map(l.map((x) => [x.jd, x]))), (e) => setErr(errText(e))), []);
  const ready: (BulkJob & { item: BulkItem })[] = [];
  const skipped = new Map<string, string[]>();
  for (const j of jobs) {
    const item = items?.get(j.jd), state = bulkState(fills.get(j.jd));
    if (!item || state === "no") continue;
    if (state === "ready" && (item.kind === "program" || item.kind === "ai")) ready.push({ ...j, item });
    else {
      const why = BULK_SKIP[state === "stuck" ? "stuck" : (item.kind as keyof typeof BULK_SKIP)];
      skipped.set(why, [...(skipped.get(why) ?? []), j.company]);
    }
  }
  ready.sort((a, b) => b.score - a.score);
  const some = ready.slice(0, asked ?? ready.length);
  const ai = some.filter((j) => j.item.kind === "ai").length, letters = some.filter((j) => !j.item.letter).length;
  const start = async () => {
    const todo = [...some], failed: string[] = [];
    setDone({ n: 0, of: some.length });
    // each is checked first (closed, already sent): a few at a time, the best ones first
    await Promise.all(
      Array.from({ length: 4 }, async () => {
        for (let j = todo.shift(); j; j = todo.shift()) {
          const { jd, company } = j;
          await api.startApply(jd, "", false, true).catch((e) => failed.push(`${company}:${errText(e)}`));
          setDone((d) => d && { ...d, n: d.n + 1 });
        }
      }),
    );
    onDone(failed);
  };
  const busy = done !== null;
  return (
    <div className="bulk-bar panel" role="region" aria-label="全部自動填">
      {err ? <div className="error">{err}</div> : !items ? <div className="muted">看哪些可以填…</div> : (
        <>
          <b>{ready.length ? `這個清單有 ${ready.length} 份可以自動填` : "這個清單沒有可以自動填的"}</b>
          {ready.length > 0 && (
            <ul>
              <li>只會填表,不會送出。每一份都要你看過再送。</li>
              <li>分數高的先填,一次 {max} 份{ai > 0 && `,大約 ${Math.max(MINUTES, Math.ceil((ai / max) * MINUTES))} 分鐘`}。</li>
              {some.length > maxOpen && <li>填好 {maxOpen} 份會先停。你處理掉幾份,就自動再往下填幾份。</li>}
              {ai > 0 && <li>{ai} 份會用到 AI 額度{letters > 0 && `,其中 ${letters} 份還沒有求職信,會先寫信`}。</li>}
            </ul>
          )}
          {skipped.size > 0 && (
            <details>
              <summary>{[...skipped.values()].flat().length} 份不會填</summary>
              <ul>{[...skipped].map(([why, l]) => <li key={why}><b>{why}</b>({l.length}):<span className="muted">{l.join("、")}</span></li>)}</ul>
            </details>
          )}
        </>
      )}
      <div className="row-actions">
        {ready.length > 10 && (
          <select value={asked ?? ""} onChange={(e) => setAsked(Number(e.target.value) || null)} disabled={busy} aria-label="要填幾份">
            <option value="">全部 {ready.length} 份</option>
            {[10, 20, 50].filter((n) => n < ready.length).map((n) => <option key={n} value={n}>先填 {n} 份</option>)}
          </select>
        )}
        <button className="btn-sm" onClick={onCancel} disabled={busy}>取消</button>
        {(busy || some.length > 0) && <button className="btn-sm btn-primary" onClick={() => void start()} disabled={busy}>{busy ? `檢查職缺中 ${done.n} / ${done.of}` : `全部開始填(${some.length} 份)`}</button>}
      </div>
    </div>
  );
}
