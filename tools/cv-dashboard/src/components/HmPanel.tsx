// 用人主管: the people who may be the hiring manager of this job, best first with the reasons, and one mail with the CV.
import { useCallback, useEffect, useState } from "react";
import { openAddresses, type HmView, type MailPreview, type Person, type SentMail } from "../../shared/hm";
import { api } from "../api";
import { Badge, Modal, scoreColor } from "./ui";

const errText = (e: unknown) => String((e as Error)?.message ?? e);
const sure = (p: Person) =>
  p.kind === "recruiter" ? { tone: "badge-info", text: "招募窗口" } : p.kind === "hm" && p.score >= 70 ? { tone: "badge-ok", text: "很可能是用人主管" } : p.kind === "hm" && p.score >= 50 ? { tone: "badge-warn", text: "可能是用人主管" } : { tone: "badge-neutral", text: "不確定" };
const came = (m: SentMail) =>
  m.bounce === "none" ? { tone: "badge-bad", text: "退信:沒有這個地址" }
  : m.bounce ? { tone: "badge-bad", text: "退信:被對方擋下" }
  : m.state === "unknown" ? { tone: "badge-warn", text: "不確定有沒有寄出" }
  : Date.now() - Date.parse(m.at) < 3_600_000 || !m.checked ? { tone: "badge-neutral", text: "已寄出,等看有沒有退信" }
  : { tone: "badge-ok", text: "沒有退信,可能有送到" };
const STEP = { find: "正在找人,約 2–5 分鐘…", email: "正在查 Email…", free: "正在用免費網站找 Email,約 1–2 分鐘…", draft: "正在寫信…", send: "正在寄信…" };
const SOURCE = { you: () => "你輸入的", web: () => "網頁上公開的", rocketreach: (p: Person) => `RocketReach · 可信度 ${p.email!.grade}` };

export function HmPanel({ jd, company }: { jd: string; company: string }) {
  const [view, setView] = useState<HmView | null>(null);
  const [err, setErr] = useState("");
  const [ask, setAsk] = useState<null | { step: "find" } | { step: "email"; p: Person }>(null);
  const [mail, setMail] = useState<Person | null>(null);

  const load = useCallback(() => void api.hm(jd).then(setView, (e) => setErr(errText(e))), [jd]);
  useEffect(load, [load]);
  const busy = view?.busy ?? null;
  const waiting = !!view?.people.some((p) => p.queue.length);
  useEffect(() => {
    if (!busy && !waiting) return;
    const t = setInterval(load, busy ? 3000 : 60_000);
    return () => clearInterval(t);
  }, [busy, waiting, load]);
  const act = async (action: Parameters<typeof api.hmDo>[1], body: Record<string, unknown> = {}) => {
    setErr("");
    try {
      setView(await api.hmDo(jd, action, body));
      return true;
    } catch (e) {
      setErr(errText(e));
      load();
      return false;
    }
  };
  if (!view) return err ? <div className="error">{err}</div> : null;
  const top = view.people[0];
  return (
    <section className="panel hm" aria-label="用人主管">
      <div className="panel-head">
        <h2>用人主管</h2>
        <div className="row-actions">
          {busy && <span className="muted" role="status">{STEP[busy.step]}</span>}
          <button className={view.people.length ? "btn-sm" : "btn-sm btn-primary"} disabled={!!busy} onClick={() => setAsk({ step: "find" })}>
            {view.foundAt ? "重新找" : "找用人主管"}
          </button>
        </div>
      </div>
      <div className="panel-body">
        {(err || view.error) && <div className="error">{err || view.error}</div>}
        {view.note && <p className="badge-warn hm-note">職缺上寫:{view.note}</p>}
        {!view.people.length && !busy && <p className="muted">{view.foundAt ? "沒有找到有公開證據的人。" : "找出可能的用人主管並評分,再由你決定要不要寄履歷給對方。"}</p>}
        {view.people.map((p) => (
          <article key={p.id} className="hm-person">
            <div className="hm-score" style={{ color: scoreColor(p.score) }} aria-label={`${p.score} 分`}>{p.score}</div>
            <div className="hm-main">
              <div>
                <strong>{p.name}</strong> <Badge tone={sure(p).tone}>{sure(p).text}</Badge> {p === top && p.kind !== "recruiter" && <Badge tone="badge-info">最高分</Badge>}
              </div>
              <div className="muted">{[p.title, p.location].filter(Boolean).join(" · ")}</div>
              <div className="hm-mail">
                {p.email ? <span className="mono">{p.email.address}</span> : p.guesses.length ? <span className="muted">沒有公開的地址{openAddresses(p).length && !p.queue.length ? `,推測 ${openAddresses(p).length} 個還沒寄:` : ",用推測的地址寄"}</span> : <span className="muted">{p.emailNote || "還沒有 Email"}</span>}
                {p.email && <span className="muted"> {SOURCE[p.email.source](p)}</span>}
                {!p.email && !p.queue.length && !!openAddresses(p).length && (
                  <ul className="hm-guesses">
                    {p.guesses.filter((g) => openAddresses(p).includes(g.address)).map((g) => <li key={g.address}><span className="mono">{g.address}</span> <span className="muted">{g.why}</span></li>)}
                  </ul>
                )}
                {!p.email && !!p.guesses.length && p.emailNote && <div className="badge-warn hm-note">{p.emailNote}</div>}
                {p.sent && (
                  <div className="hm-sent">
                    {p.sent.mails.map((m) => <div key={m.to}><span className="mono">{m.to}</span> <Badge tone={came(m).tone}>{came(m).text}</Badge></div>)}
                    {!!p.queue.length && <div className="muted">如果上一個退信,會自動寄下一個:{p.queue.join("、")}(只等 24 小時)</div>}
                  </div>
                )}
                {p.email?.warning && <div className="badge-warn hm-note">{p.email.warning}</div>}
              </div>
              <details>
                <summary>評分理由</summary>
                <ul>
                  {p.reasons.map((r, i) => (
                    <li key={i}>
                      <b>{r.points}/{r.max}</b> {r.text} {r.url && <a href={r.url} target="_blank" rel="noreferrer">來源 ↗</a>}
                    </li>
                  ))}
                </ul>
              </details>
            </div>
            <div className="hm-actions">
              {p.sent && <Badge tone="badge-ok">{new Date(p.sent.at).toLocaleDateString("zh-TW")} 已寄出 {p.sent.mails.filter((m) => m.state === "sent").length} 封</Badge>}
              {p.sent?.mails.some((m) => m.state === "sent" && !m.bounce) && <button className="btn-sm" disabled={!!busy} onClick={() => void act("check", { person: p.id })}>查退信</button>}
              {!!p.queue.length && <button className="btn-sm" disabled={!!busy} onClick={() => void act("stop", { person: p.id })}>不要再寄</button>}
              {p.sent?.state === "unknown" ? (
                <button className="btn-sm" onClick={() => void act("look", { person: p.id })}>不確定有沒有寄出,查一下</button>
              ) : (
                <>
                  <button className="btn-sm btn-primary" disabled={!openAddresses(p).length || !!p.queue.length || !!busy} title={openAddresses(p).length ? undefined : p.sent ? "這些地址都寄過了" : "要先有 Email"} onClick={() => setMail(p)}>{p.sent ? "寄到其他地址" : "寄履歷給這個人"}</button>
                  <button className="btn-sm" disabled={!!busy} onClick={() => setAsk({ step: "email", p })}>{p.email ? "改 Email" : "找 Email"}</button>
                  {!p.sent && <button className="btn-sm btn-ghost" disabled={!!busy} onClick={() => void act("remove", { person: p.id })}>移除</button>}
                </>
              )}
              {p.linkedin && <a className="btn btn-sm" href={p.linkedin} target="_blank" rel="noreferrer">LinkedIn ↗</a>}
            </div>
          </article>
        ))}
        {!!view.people.length && <p className="faint">分數是依公開資料排的順序,不是機率。沒有原文佐證的說法不給分。</p>}
      </div>
      {ask?.step === "find" && (
        <Modal title={`找用人主管 · ${company}`} onClose={() => setAsk(null)} closeLabel="取消" actions={<button className="btn-sm btn-primary" onClick={() => (setAsk(null), void act("find"))}>開始找</button>}>
          <p>會查公開網頁和 RocketReach 的人名搜尋(不會扣 Email 額度),約 2–5 分鐘,會用到 Claude 額度。不會聯絡任何人。</p>
        </Modal>
      )}
      {ask?.step === "email" && <EmailModal person={ask.p} onClose={() => setAsk(null)} act={act} />}
      {mail && <MailModal jd={jd} company={company} view={view} person={view.people.find((p) => p.id === mail.id) ?? mail} act={act} onClose={() => (setMail(null), load())} />}
    </section>
  );
}

type Act = (action: Parameters<typeof api.hmDo>[1], body?: Record<string, unknown>) => Promise<boolean>;

function EmailModal({ person, onClose, act }: { person: Person; onClose: () => void; act: Act }) {
  const [address, setAddress] = useState(person.email?.address ?? "");
  return (
    <Modal title={`${person.name} 的 Email`} onClose={onClose} closeLabel="取消">
      <p>免費:查公開網頁(約 1–2 分鐘,會用到 Claude 額度)。沒有公開的地址時,會列出最多 5 個可能的地址,寄信時一次寄一個,退信才寄下一個。</p>
      <button className="btn-primary btn-sm" onClick={() => (onClose(), void act("free", { person: person.id }))}>用免費網站找</button>
      <p>用 RocketReach 查:找到才扣 1 點。你的方案每個月只能查 5 個人。</p>
      <button className="btn-sm" onClick={() => (onClose(), void act("email", { person: person.id }))}>用 RocketReach 查</button>
      <form className="hm-form" onSubmit={(e) => (e.preventDefault(), onClose(), void act("email", { person: person.id, address }))}>
        <label htmlFor="hm-address">或自己輸入</label>
        <input id="hm-address" type="email" required value={address} onChange={(e) => setAddress(e.target.value)} placeholder="name@company.com" />
        <button className="btn-sm">存起來</button>
      </form>
    </Modal>
  );
}

function MailModal({ jd, company, view, person, act, onClose }: { jd: string; company: string; view: HmView; person: Person; act: Act; onClose: () => void }) {
  const d = person.draft;
  const [subject, setSubject] = useState(d?.subject ?? "");
  const [body, setBody] = useState(d?.body ?? "");
  const [letter, setLetter] = useState(false);
  const open = openAddresses(person);
  const [skip, setSkip] = useState<string[]>([]);
  const to = open.filter((a) => !skip.includes(a));
  const [check, setCheck] = useState<MailPreview | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const writing = view.busy?.step === "draft";
  useEffect(() => {
    if (d) {
      setSubject(d.subject);
      setBody(d.body);
    }
  }, [d?.subject, d?.body]);

  const look = async () => {
    setErr("");
    setBusy(true);
    try {
      setCheck(await api.hmPrepare(jd, { person: person.id, subject, body, letter, to }));
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  const send = async () => {
    setBusy(true);
    setErr("");
    await act("send", { token: check!.token }); // an error is shown in the panel; the token is used up either way
    setBusy(false);
    onClose();
  };
  if (check)
    return (
      <Modal
        title="確認寄出"
        onClose={() => !busy && setCheck(null)}
        closeLabel="回去改"
        actions={<button className="btn-sm btn-primary" disabled={busy || !view.canSend} onClick={() => void send()}>{busy ? "寄送中…" : check.to.length > 1 ? "確認,先寄第 1 個" : `確認寄給 ${check.to[0]}`}</button>}
      >
        {check.warnings.map((w) => <p key={w} className="badge-warn hm-note">{w}</p>)}
        {!view.canSend && <p className="error">這個網頁沒有寄信的權限(Google 登入要重新授權)。</p>}
        <dl className="hm-check">
          <dt>收件人</dt><dd>{check.name}{check.to.length > 1 && "(一次只寄一個:退信說沒有這個地址,才自動寄下一個)"}{check.to.map((a) => <div key={a} className="mono">{a}</div>)}</dd>
          <dt>主旨</dt><dd>{check.subject}</dd>
          <dt>附件</dt><dd>{check.files.map((f) => `${f.name}(${Math.ceil(f.size / 1024)} KB)`).join("、")}</dd>
        </dl>
        <pre className="hm-body">{check.body}</pre>
        <p className="muted">會從你的 Gmail 寄出,寄出後不能收回。</p>
      </Modal>
    );
  return (
    <Modal
      title={`寄履歷給 ${person.name} · ${company}`}
      onClose={onClose}
      closeLabel="關閉"
      actions={<button className="btn-sm btn-primary" disabled={busy || writing || !to.length || !subject.trim() || !body.trim()} onClick={() => void look()}>下一步:確認內容</button>}
    >
      {err && <div className="error">{err}</div>}
      <div className="row-actions">
        <button className={d ? "btn-sm" : "btn-sm btn-primary"} disabled={writing} onClick={() => void act("draft", { person: person.id })}>{writing ? "正在寫信…" : d ? "重新寫一封" : "依履歷寫草稿"}</button>
        {view.error && !writing && <span className="error">{view.error}</span>}
      </div>
      {d?.issues.map((w) => <p key={w} className="badge-warn hm-note">{w}</p>)}
      <div className="hm-form">
        {open.length > 1 && (
          <fieldset className="hm-to">
            <legend>照順序一次寄一個,退信才寄下一個(最多 {to.length} 封)</legend>
            {open.map((a) => <label key={a}><input type="checkbox" checked={!skip.includes(a)} onChange={(e) => setSkip(e.target.checked ? skip.filter((x) => x !== a) : [...skip, a])} /> <span className="mono">{a}</span></label>)}
          </fieldset>
        )}
        <label htmlFor="hm-subject">主旨</label>
        <input id="hm-subject" value={subject} maxLength={200} disabled={writing} onChange={(e) => setSubject(e.target.value)} />
        <label htmlFor="hm-text">內文</label>
        <textarea id="hm-text" rows={14} value={body} maxLength={6000} disabled={writing} onChange={(e) => setBody(e.target.value)} />
        <div>附件:{view.files.cv ?? "沒有履歷 PDF"}</div>
        {view.files.letter && <label><input type="checkbox" checked={letter} onChange={(e) => setLetter(e.target.checked)} /> 也附上求職信 {view.files.letter}</label>}
      </div>
    </Modal>
  );
}
