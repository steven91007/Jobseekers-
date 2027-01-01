// The questions of the form that is open in the apply browser, answered here: tap an option or type, and it goes
// straight into the real form and is remembered for the next one. Nothing on this panel submits the application.
import { useCallback, useEffect, useState } from "react";
import type { FormField, FormMemory, FormSuggestResult, FormView } from "../../shared/form";
import { api } from "../api";
import { Badge, Modal } from "./ui";

const errText = (e: unknown) => String((e as Error)?.message ?? e);

export function useForm(jd: string, enabled: boolean) {
  const [view, setView] = useState<FormView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    api
      .form(jd)
      .then(setView)
      .catch((e) => setError(errText(e)))
      .finally(() => setLoading(false));
  }, [jd]);
  useEffect(() => {
    if (enabled) load();
    else setView(null);
  }, [enabled, load]);
  return { view, setView, loading, error, reload: load };
}

const isBlank = (f: FormField) => !f.value.length && f.type !== "file";
const toCheck = (f: FormField) => f.value.length > 0 && (f.source === "generated" || f.source === "inferred" || f.source === "ai");
export const blankRequired = (v: FormView) => v.fields.filter((f) => !f.value.length && f.required).length;
export const unchecked = (v: FormView) => v.fields.filter(toCheck).length;

const SOURCE: Partial<Record<NonNullable<FormField["source"]>, { label: string; tone: string }>> = {
  ai: { label: "AI 判斷 · 請確認", tone: "badge-warn" },
  generated: { label: "Claude 撰寫 · 請確認", tone: "badge-warn" },
  inferred: { label: "推斷 · 請確認", tone: "badge-warn" },
  answers: { label: "既有回答", tone: "badge-neutral" },
  profile: { label: "個人資料", tone: "badge-neutral" },
  you: { label: "你的答案", tone: "badge-ok" },
};
/** Up to this many short options show as buttons, more as a drop-down. */
const CHIPS = 6;

function Question({ f, onAnswer }: { f: FormField; onAnswer: (f: FormField, answer: string[]) => Promise<void> }) {
  const [draft, setDraft] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const cur = draft ?? f.value;
  const send = async (answer: string[]) => {
    setDraft(answer);
    setBusy(true);
    setErr(null);
    try {
      await onAnswer(f, answer);
      setDraft(null);
    } catch (e) {
      setErr(errText(e));
      if (f.type !== "text" && f.type !== "textarea") setDraft(null); // show what the form really holds
    } finally {
      setBusy(false);
    }
  };
  const src = f.source ? SOURCE[f.source] : undefined;
  const choice = f.type === "radio" || f.type === "select" || f.type === "combobox";
  const chips = f.options.length > 0 && f.options.length <= CHIPS && f.options.every((o) => o.length <= 60);
  const changed = draft !== null && draft.join("\n") !== f.value.join("\n");

  return (
    <div className={`form-q${isBlank(f) ? " blank" : toCheck(f) ? " check" : ""}`}>
      <div className="form-q-head">
        <span className="form-q-label">{f.label}</span>
        {f.required && isBlank(f) && <Badge tone="badge-bad">必填</Badge>}
        {isBlank(f) && !f.memory && <Badge tone="badge-info">新題目</Badge>}
        {!isBlank(f) && src && <Badge tone={src.tone}>{src.label}</Badge>}
      </div>
      {choice && f.options.length > 0 ? (
        chips ? (
          <div className="chips" role="radiogroup" aria-label={f.label}>
            {f.options.map((o) => (
              <button key={o} className="chip" role="radio" aria-checked={cur[0] === o} disabled={busy} onClick={() => cur[0] !== o && send([o])}>
                {o}
              </button>
            ))}
          </div>
        ) : (
          <select value={cur[0] ?? ""} disabled={busy} onChange={(e) => e.target.value && send([e.target.value])} aria-label={f.label}>
            <option value="">請選擇…</option>
            {cur[0] && !f.options.includes(cur[0]) && <option value={cur[0]}>{cur[0]}</option>}
            {f.options.map((o) => (
              <option key={o}>{o}</option>
            ))}
          </select>
        )
      ) : f.type === "checkboxes" ? (
        <div className="chips">
          {f.options.map((o) => (
            <button
              key={o}
              className="chip"
              role="checkbox"
              aria-checked={cur.includes(o)}
              disabled={busy}
              onClick={() => send(cur.includes(o) ? cur.filter((x) => x !== o) : [...cur, o])}
            >
              {o}
            </button>
          ))}
        </div>
      ) : f.type === "checkbox" ? (
        <div className="chips">
          <button className="chip" role="checkbox" aria-checked={cur.length > 0} disabled={busy} onClick={() => send(cur.length ? [] : ["yes"])}>
            {cur.length ? "已勾選" : "勾選"}
          </button>
        </div>
      ) : f.type === "file" ? (
        <div className="muted">{f.value.join("、") || "沒有檔案(要上傳請用即時瀏覽器)"}</div>
      ) : (
        <div className="form-q-text">
          {f.type === "textarea" ? (
            <textarea rows={cur[0] && cur[0].length > 160 ? 7 : 3} value={cur[0] ?? ""} onChange={(e) => setDraft([e.target.value])} aria-label={f.label} />
          ) : (
            <input
              type={f.type === "date" || f.type === "number" ? f.type : "text"}
              value={cur[0] ?? ""}
              onChange={(e) => setDraft([e.target.value])}
              onKeyDown={(e) => e.key === "Enter" && changed && send(draft!.filter(Boolean))}
              placeholder={f.type === "combobox" ? "輸入後從清單挑選" : undefined}
              aria-label={f.label}
            />
          )}
          <button className={changed ? "btn-primary btn-sm" : "btn-sm"} disabled={busy || !changed} onClick={() => send(draft!.filter(Boolean))}>
            {busy ? "填入中…" : "填入"}
          </button>
        </div>
      )}
      {isBlank(f) && f.memory && (
        <button className="btn-sm" disabled={busy} onClick={() => send(f.memory!)}>
          用上次的答案:{f.memory.join("、").slice(0, 80)}
        </button>
      )}
      {f.unsaved && (
        <button className="btn-sm" disabled={busy} onClick={() => send(f.value)}>
          記住這個答案
        </button>
      )}
      {f.note && !isBlank(f) && toCheck(f) && <div className="faint">{f.note}</div>}
      {busy && f.type !== "text" && f.type !== "textarea" && <div className="faint">填入中…</div>}
      {err && <div className="error">{err}</div>}
    </div>
  );
}

export function FormPanel({ jd, form }: { jd: string; form: ReturnType<typeof useForm> }) {
  const { view, setView, loading, error, reload } = form;
  const [remember, setRemember] = useState(true);
  const [ai, setAi] = useState(false);
  const [result, setResult] = useState<FormSuggestResult | null>(null);
  const [aiErr, setAiErr] = useState<string | null>(null);
  const [memOpen, setMemOpen] = useState(false);

  const answer = async (f: FormField, a: string[]) => setView(await api.answerForm(jd, f.key, a, remember));
  const askAi = async () => {
    setAi(true);
    setAiErr(null);
    setResult(null);
    try {
      const r = await api.suggestForm(jd);
      setResult(r);
      setView(r.view);
    } catch (e) {
      setAiErr(errText(e));
    } finally {
      setAi(false);
    }
  };

  const mem = (
    <>
      <button className="btn-sm" onClick={() => setMemOpen(true)}>
        我的回答{view ? ` (${view.memoryCount})` : ""}
      </button>
      {memOpen && <MemoryModal onClose={() => (setMemOpen(false), reload())} />}
    </>
  );
  if (!view)
    return (
      <div className="form-panel">
        {loading && <div className="muted">正在讀取表單題目…</div>}
        {error && <div className="error">讀不到表單題目:{error}</div>}
        <div className="row-actions">{error && <button className="btn-sm" onClick={reload}>再讀一次</button>}{mem}</div>
      </div>
    );
  if (!view.open)
    return (
      <div className="form-panel">
        <div className="muted">表單分頁沒有開著,所以現在不能選答案。請按上面的「自動填表」重新打開。</div>
        <div className="row-actions">{mem}</div>
      </div>
    );

  const blank = view.fields.filter(isBlank).sort((a, b) => Number(b.required) - Number(a.required));
  const check = view.fields.filter(toCheck);
  const done = view.fields.filter((f) => !isBlank(f) && !toCheck(f));
  const why = new Map(result?.left.map((l) => [l.key, l.why]));
  const list = (fs: FormField[]) => fs.map((f) => (
    <div key={f.key}>
      <Question f={f} onAnswer={answer} />
      {isBlank(f) && why.get(f.key) && <div className="faint form-why">AI 沒填:{why.get(f.key)}</div>}
    </div>
  ));
  return (
    <div className="form-panel">
      <div className="form-bar">
        <b>表單題目</b>
        <span className="muted">
          {blank.length ? `還有 ${blank.length} 題空白` : "沒有空白題"}
          {check.length ? ` · ${check.length} 題請確認` : ""}
        </span>
        <span className="spacer" />
        {blank.length > 0 && (
          <button className="btn-sm" onClick={askAi} disabled={ai} title="依你以前的回答、固定回答和履歷判斷;沒把握的留給你">
            {ai ? "AI 判斷中…" : "AI 填空白題"}
          </button>
        )}
        <button className="btn-sm" onClick={reload} disabled={loading}>
          {loading ? "讀取中…" : "重新讀取"}
        </button>
        {mem}
      </div>
      <label className="form-remember">
        <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> 記住我的答案,下次自動填
      </label>
      {error && <div className="error">{error}</div>}
      {aiErr && <div className="error">AI 沒有完成:{aiErr}</div>}
      {result && (
        <div className="muted" role="status">
          AI 填了 {result.filled.length} 題,留給你 {result.left.length} 題
          {result.failed.length ? `;${result.failed.length} 題填不進去:${result.failed.map((f) => f.label.slice(0, 40)).join("、")}` : ""}
        </div>
      )}
      {blank.length > 0 && <h3>要你回答({blank.length})</h3>}
      {list(blank)}
      {check.length > 0 && <h3>請確認({check.length})</h3>}
      {list(check)}
      {done.length > 0 && (
        <details>
          <summary>已填好({done.length})</summary>
          {list(done)}
        </details>
      )}
    </div>
  );
}

function MemoryRow({ m, onRows }: { m: FormMemory; onRows: (r: FormMemory[]) => void }) {
  const [text, setText] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = (p: Promise<FormMemory[]>) => p.then(onRows).then(() => setText(null)).catch((e) => setErr(errText(e)));
  const many = m.type === "checkboxes";
  return (
    <div className="form-q">
      <div className="form-q-label">{m.question}</div>
      {text === null ? (
        <div style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{m.type === "checkbox" ? "勾選" : m.answer.join("、")}</div>
      ) : (
        <textarea rows={text.length > 80 ? 5 : 2} value={text} onChange={(e) => setText(e.target.value)} aria-label={m.question} />
      )}
      <div className="row-actions">
        <span className="faint">
          {[m.company, m.country, m.at.slice(0, 10)].filter(Boolean).join(" · ")}
        </span>
        {m.type !== "checkbox" &&
          (text === null ? (
            <button className="btn-sm" onClick={() => setText(m.answer.join(many ? "\n" : ""))}>
              修改
            </button>
          ) : (
            <>
              <button className="btn-primary btn-sm" disabled={!text.trim()} onClick={() => run(api.editMemory(m.id, many ? text.split("\n").filter((x) => x.trim()) : [text]))}>
                儲存
              </button>
              <button className="btn-sm" onClick={() => setText(null)}>
                取消
              </button>
            </>
          ))}
        <button className="btn-sm btn-danger" onClick={() => window.confirm("刪除這個回答?之後的表單不會再用它。") && run(api.forgetMemory(m.id))}>
          刪除
        </button>
      </div>
      {err && <div className="error">{err}</div>}
    </div>
  );
}

function MemoryModal({ onClose }: { onClose: () => void }) {
  const [rows, setRows] = useState<FormMemory[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.formMemory().then(setRows).catch((e) => setErr(errText(e)));
  }, []);
  return (
    <Modal title="我的回答" onClose={onClose} closeLabel="關閉">
      <p className="muted">你在表單上回答過的題目。下次遇到意思相同的題目,AI 會判斷能不能用,再幫你填。</p>
      {err && <div className="error">{err}</div>}
      {rows?.length === 0 && <div className="empty">還沒有記住任何回答。</div>}
      {rows?.map((m) => <MemoryRow key={m.id} m={m} onRows={setRows} />)}
    </Modal>
  );
}
