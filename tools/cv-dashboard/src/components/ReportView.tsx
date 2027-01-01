// 統計 (#/report): how far the applications got, from the history database. Numbers are computed in shared/report.ts.
import { useCallback, useEffect, useMemo, useState } from "react";
import type { Region } from "../../shared/jobs";
import { progress, regionOf, report, type Group, type TrackerDump } from "../../shared/report";
import { api } from "../api";
import { EventDate, HistoryPanel } from "./HistoryPanel";
import { Updating, errText } from "./pipelineBits";

const REGIONS: { id: Region | "all"; label: string }[] = [
  { id: "all", label: "全部" },
  { id: "overseas", label: "海外" },
  { id: "taiwan", label: "台灣" },
  { id: "phd", label: "博士" },
];
const pct = (x: number | null) => (x === null ? "—" : `${Math.round(x * 100)}%`);
const short = (s: string) => (s === "履歷送出" ? "已送出" : s === "收到Offer" ? "Offer" : s.replace(/^(第.+)面試$/, "$1"));

function GroupTable({ title, head, rows }: { title: string; head: string; rows: Group[] }) {
  return (
    <section className="panel rep-box">
      <h2>{title}</h2>
      <div className="rep-scroll">
        <table className="rep-table">
          <thead>
            <tr>
              <th>{head}</th>
              <th>送出</th>
              <th>有面試</th>
              <th>面試率</th>
              <th>被拒絕</th>
              <th>等回覆</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((g) => (
              <tr key={g.name}>
                <th>{g.name}</th>
                <td>{g.sent}</td>
                <td>{g.interviews}</td>
                <td>{pct(g.interviews / g.sent)}</td>
                <td>{g.rejected}</td>
                <td>{g.waiting}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function ReportView() {
  const [data, setData] = useState<TrackerDump | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [region, setRegion] = useState<Region | "all">("all");
  const reload = useCallback(() => void api.history().then(setData, (e) => setError(errText(e))), []);
  const fresh = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      setData(await api.history(true));
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }, []);
  useEffect(() => {
    reload(); // what the database has, at once; then with the Sheet of this moment
    void fresh();
  }, [reload, fresh]);

  const apps = useMemo(() => (data?.applications ?? []).filter((a) => region === "all" || regionOf(a) === region), [data, region]);
  const r = useMemo(() => report(apps, new Date().toLocaleDateString("sv-SE")), [apps]);
  const talks = useMemo(
    () => apps.filter((a) => progress(a).round || a.interviews.length).sort((a, b) => (progress(b).firstOn ?? "").localeCompare(progress(a).firstOn ?? "")),
    [apps],
  );
  const undated = useMemo(
    () => apps.flatMap((a) => a.events.filter((e) => e.status === "履歷送出" && !e.date && !a.events.some((x) => x.status === "履歷送出" && x.date)).map((e) => ({ a, e }))),
    [apps],
  );
  const top = r.funnel[0]?.reached || 1;
  const tiles = [
    { n: r.sent, l: "已送出", h: `另有 ${r.preparing} 筆還沒送` },
    { n: r.interviews, l: "有面試", h: `送出的 ${pct(r.sent ? r.interviews / r.sent : null)}` },
    { n: r.offers, l: "Offer", h: `送出的 ${pct(r.sent ? r.offers / r.sent : null)}` },
    { n: r.rejected, l: "被拒絕", h: `送出的 ${pct(r.sent ? r.rejected / r.sent : null)}` },
    { n: r.waiting, l: "等回覆", h: `${r.quiet} 筆超過 30 天沒消息` },
  ];
  return (
    <>
      <div className="page-head">
        <div>
          <h1>統計</h1>
          <div className="muted">每個階段走到多少、花了幾天。</div>
        </div>
        <button className="btn-sm" onClick={fresh} disabled={busy}>
          重新整理
        </button>
      </div>
      {busy && data && <Updating />}
      {error && <div className="error">{error}</div>}
      {!data ? (
        !error && <div className="loading">載入中…</div>
      ) : (
        <>
          <div className="region-tabs" role="group" aria-label="地區">
            {REGIONS.map((x) => (
              <button key={x.id} aria-pressed={region === x.id} onClick={() => setRegion(x.id)}>
                {x.label}
              </button>
            ))}
          </div>
          <div className="rep-tiles">
            {tiles.map((t) => (
              <div key={t.l} className="panel rep-tile">
                <span className="n">{t.n}</span>
                <span className="l">{t.l}</span>
                <span className="h">{t.h}</span>
              </div>
            ))}
          </div>
          <section className="panel rep-box">
            <h2>每個階段的轉換率</h2>
            <p className="muted">「全部」把還在等的也算在分母,「有結果的」只看已經有答案的。真正的比率會在兩者之間。</p>
            <div className="rep-scroll">
              <table className="rep-table funnel">
                <thead>
                  <tr>
                    <th>階段</th>
                    <th className="bar-col">走到這裡</th>
                    <th>進下一關</th>
                    <th>停在這裡</th>
                    <th>等待中</th>
                    <th>全部</th>
                    <th>有結果的</th>
                  </tr>
                </thead>
                <tbody>
                  {r.funnel.map((s) => (
                    <tr key={s.from}>
                      <th>
                        {short(s.from)} → {short(s.to)}
                      </th>
                      <td className="bar-col">
                        <span className="bar" style={{ width: `${Math.max(2, (s.reached / top) * 70)}%` }} aria-hidden /> {s.reached}
                      </td>
                      <td>{s.advanced}</td>
                      <td>{s.stopped}</td>
                      <td>{s.waiting}</td>
                      <td>
                        <b>{pct(s.rate)}</b>
                      </td>
                      <td>{pct(s.answered)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="panel rep-box">
            <h2>要等多久</h2>
            <div className="rep-days">
              {[
                { l: "送出 → 第一關面試", d: r.toInterview },
                { l: "送出 → 被拒絕(沒有面試)", d: r.toRejection },
              ].map(({ l, d }) => (
                <div key={l}>
                  <b>{d.median === null ? "—" : `${d.median} 天`}</b>
                  <span>{l}</span>
                  <span className="muted">{d.n ? `中位數,共 ${d.n} 筆有日期;四分之三在 ${d.p75} 天內` : "還沒有兩個日期都齊的紀錄"}</span>
                </div>
              ))}
            </div>
          </section>
          <div className="rep-two">
            <GroupTable title="依送出月份" head="月份" rows={r.months} />
            <GroupTable title="依國家" head="國家" rows={r.countries} />
          </div>
          <section className="panel rep-box">
            <h2>面試紀錄與回饋({talks.length})</h2>
            {talks.length === 0 && <p className="muted">還沒有面試紀錄。</p>}
            {talks.map((a) => (
              <details key={a.id} className="rep-talk">
                <summary>
                  <b>{a.company}</b> {a.title} <span className="muted">{a.status}</span>
                </summary>
                <HistoryPanel a={a} onChanged={reload} />
              </details>
            ))}
          </section>
          {undated.length > 0 && (
            <section className="panel rep-box">
              <details>
                <summary>
                  <b>{undated.length} 筆沒有送出日期</b> <span className="muted">不影響轉換率,但不會算進天數和月份。想補的話在這裡填。</span>
                </summary>
                <ul className="rep-undated">
                  {undated.map(({ a, e }) => (
                    <li key={e.id}>
                      <EventDate e={e} onSaved={reload} />
                      <span>
                        <b>{a.company}</b> {a.title}
                      </span>
                    </li>
                  ))}
                </ul>
              </details>
            </section>
          )}
        </>
      )}
    </>
  );
}
