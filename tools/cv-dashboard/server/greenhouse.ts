// Greenhouse forms without an AI driving the browser: this program fills the fixed fields (name, e-mail, phone, links,
// PDFs) and every question with a stored answer; the AI gets one call for the questions that are left (form.ts suggest).
// It opens its own tab with the submit guard in it, never touches the submit button, and leaves the same files as the
// AI fill run (fields.json, review.png, summary.md, status.json), so the web page and Confirm & submit work as before.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ApplyField, ApplyStatusFile } from "../shared/types.js";
import type { FormMemory } from "../shared/form.js";
import { type ApplyPlan, CDP_ENDPOINT, GUARD_JS, writeStatus } from "./apply.js";
import { readJson, writeJson } from "./artifacts.js";
import { REPO_ROOT } from "./config.js";
import type { AppRec } from "./db.js";
import { type FormTab, type RawField, suggest, withTab } from "./form.js";
import { Cdp } from "./live.js";
import { listMemory, normQuestion } from "./memory.js";

const STORE = process.env.JOB_APPLY_STORE ?? path.join(os.homedir(), ".job-apply");
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** The form does not look like the ones this program knows: the AI run takes over. */
export class NotThisForm extends Error {}

/** Address of a form on Greenhouse's own pages, else null (a company page that only embeds one is left to the AI run). */
export function greenhouseUrl(url: string): string | null {
  const extra = process.env.GREENHOUSE_TEST_ORIGIN;
  try {
    const u = new URL(url);
    const ours = /^(job-boards|boards)(\.[a-z]+)?\.greenhouse\.io$/.test(u.hostname) || (!!extra && u.origin === extra);
    return ours && /^\/[^/]+\/jobs\/\d+\/?$/.test(u.pathname) ? u.toString() : null;
  } catch {
    return null;
  }
}

export interface Facts {
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  linkedin: string;
  github: string;
  website: string;
  city: string;
  country: string;
  /** Stored answers: normalised question → answer. */
  stored: Map<string, { question: string; value: string }>;
}

export function loadFacts(store = STORE, standing = path.join(REPO_ROOT, "cv", "profile", "standing_answers.md")): Facts {
  const p = readJson<{ profile?: Record<string, any> }>(path.join(store, "profile.json"))?.profile ?? {};
  const raw = readJson<{ answers?: unknown }>(path.join(store, "answers.json"));
  const list = Object.values((raw?.answers ?? raw ?? {}) as Record<string, any>).filter((a) => a && typeof a === "object" && typeof a.question === "string");
  const stored: Facts["stored"] = new Map();
  for (const a of list) {
    if (!a.value || !["confirmed", "sensitive"].includes(a.state)) continue;
    for (const q of [a.question, ...(a.aliases ?? [])]) stored.set(plainQ(q), { question: a.question, value: String(a.value) });
  }
  const text = existsSync(standing) ? readFileSync(standing, "utf-8") : "";
  return {
    firstName: p.firstName ?? "", lastName: p.lastName ?? "", email: p.email ?? "", phone: p.phone ?? "",
    linkedin: p.linkedInUrl ?? "", github: p.githubUrl ?? "",
    website: p.portfolioUrl || (/(?:website|portfolio)[^|\n]*?(https?:\/\/[^\s|]+)/i.exec(text)?.[1] ?? ""),
    city: p.location?.city ?? "", country: p.location?.country ?? "", stored,
  };
}

/** answers.json stores its aliases without punctuation. */
const plainQ = (s: string) => normQuestion(s).replace(/[^\p{L}\p{N} ]/gu, " ").replace(/\s+/g, " ").trim();

/** The option that says `value`: the same text, or the only one that starts with it ("No, I do not …"). */
export function choose(options: string[], value: string): string | null {
  const want = normQuestion(value);
  const same = options.find((o) => normQuestion(o) === want);
  if (same) return same;
  const longer = options.filter((o) => new RegExp(`^${want.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*[,.:;(–-]`).test(normQuestion(o)));
  return longer.length === 1 ? longer[0] : null;
}

export interface Known {
  answer: string[];
  source: ApplyField["source"];
  note?: string;
}

const pick = (f: RawField, value: string, source: Known["source"], note?: string): Known | null => {
  if (!value) return null;
  if (f.type === "text" || f.type === "textarea") return { answer: [value], source, note };
  if (!f.options.length) return null;
  const o = choose(f.options, value);
  return o ? { answer: [o], source, note } : null;
};

/** What is known for sure about this question, else null (the AI step sees it). Visa, permit and the like never match here
 *  unless the candidate answered the same question for the same country. */
export function knownAnswer(f: RawField, facts: Facts, country: string, memory: FormMemory[]): Known | null {
  const q = normQuestion(f.label);
  const is = (re: RegExp) => re.test(q);
  const text = f.type === "text" || f.type === "textarea";
  if (f.type === "file") return null;
  if (text) {
    if (is(/^(legal )?first name$/)) return pick(f, facts.firstName, "profile");
    if (is(/^(legal )?last name$/)) return pick(f, facts.lastName, "profile");
    if (is(/^(full |legal )?name$/)) return pick(f, `${facts.firstName} ${facts.lastName}`.trim(), "profile");
    if (is(/^e-?mail( address)?$/)) return pick(f, facts.email, "profile");
    if (is(/^(mobile )?(phone|mobile)( number)?$/)) return pick(f, facts.phone, "profile");
    if (is(/^linkedin( profile)?( url| link)?$/)) return pick(f, facts.linkedin, "profile");
    if (is(/^git ?hub( profile)?( url| link)?$/)) return pick(f, facts.github, "profile");
    if (is(/^((personal )?website|portfolio|website ?[/&] ?portfolio)( url| link)?$/)) return pick(f, facts.website, "answers");
  }
  const mem = memory.find((m) => m.country === country && normQuestion(m.question) === q);
  if (mem) {
    const answer = f.options.length ? mem.answer.map((a) => choose(f.options, a)) : mem.answer;
    if (answer.length && answer.every(Boolean)) return { answer: answer as string[], source: "answers", note: `我的回答:${mem.question}`.slice(0, 200) };
    return null;
  }
  if (text && is(/^preferred (first )?name$/) && f.required) return pick(f, facts.firstName, "inferred", "必填,先填名字;你平常用別的稱呼請改");
  // the phone number's country: "Germany +49"
  if (f.type === "combobox" && q === "country" && f.options.filter((o) => /\+\d+$/.test(o)).length > 5) {
    const hits = f.options.filter((o) => facts.phone.startsWith(/\+\d+$/.exec(o)?.[0] ?? "?"));
    const o = hits.find((h) => normQuestion(h).startsWith(normQuestion(facts.country)) && facts.country) ?? (hits.length === 1 ? hits[0] : null);
    return o ? { answer: [o], source: "profile", note: "電話國碼" } : null;
  }
  if (is(/^(how|where) did you (first )?(hear|find out|learn) (about|of) [^.]{1,60}$/)) {
    const v = ["LinkedIn", "Job board", "Online"].map((x) => pick(f, x, "answers")).find(Boolean);
    return v ?? null;
  }
  // stored rule: a free field takes 0, a list of ranges its middle; never a figure
  if (is(/(salary|compensation|gehalt)/) && is(/(expect|desired|vorstellung|wunsch)/) && !is(/currency|währung/)) {
    if (text || f.type === "number") return { answer: ["0"], source: "answers", note: "固定規則:先填 0" };
    return f.options.length > 2 && f.options.every((o) => /\d/.test(o)) ? { answer: [f.options[Math.floor((f.options.length - 1) / 2)]], source: "answers", note: "固定規則:選中間" } : null;
  }
  const s = facts.stored.get(plainQ(f.label));
  if (s && s.value !== "checked") return pick(f, s.value, "answers", `固定回答:${s.question}`.slice(0, 200));
  if (s && f.type === "checkbox") return { answer: ["yes"], source: "answers", note: "固定回答:隱私同意" };
  return null;
}

const same = (a: string, b: string) => a.replace(/[^\p{L}\p{N}]/gu, "").toLowerCase() === b.replace(/[^\p{L}\p{N}]/gu, "").toLowerCase();
/** A phone field may drop the country code it shows beside the number. */
const kept = (now: string[], want: string[]) =>
  now.length === want.length && want.every((w) => now.some((n) => same(n, w) || (/^\+\d+$/.test(n) && w.endsWith(n)) || (/^\+\d/.test(w) && n.replace(/\D/g, "").length > 6 && w.replace(/\D/g, "").endsWith(n.replace(/\D/g, "").replace(/^0/, "")))));

async function newTab(url: string): Promise<{ id: string; cdp: Cdp }> {
  const r = await fetch(`${CDP_ENDPOINT}/json/new?about:blank`, { method: "PUT", signal: AbortSignal.timeout(10_000) });
  const t = (await r.json()) as { id: string; webSocketDebuggerUrl: string };
  const cdp = await Cdp.connect(t.webSocketDebuggerUrl);
  await cdp.send("Page.enable");
  await cdp.send("DOM.enable");
  await cdp.send("Page.addScriptToEvaluateOnNewDocument", { source: readFileSync(GUARD_JS, "utf-8") }); // before the page loads
  await cdp.send("Page.navigate", { url });
  return { id: t.id, cdp };
}

/** The city list answers while typing ("Berlin, Berlin, Germany"): only a line with this city and this country is taken. */
async function writeCity(tab: FormTab, f: RawField, facts: Facts): Promise<string[]> {
  const seen = await tab.look(f.key, facts.city);
  const line = seen.find((o) => normQuestion(o).startsWith(`${normQuestion(facts.city)},`) && !!facts.country && normQuestion(o).endsWith(normQuestion(facts.country)));
  return line ? tab.write(f, [line], facts.city) : [];
}

const evaluate = async <T>(cdp: Cdp, expression: string): Promise<T> =>
  (await cdp.send("Runtime.evaluate", { expression, returnByValue: true })).result?.value as T;

/** Runs IN THE PAGE. */
const LOOK = `(() => { const f = document.querySelector("#application-form, #application_form, form"); const n = document.getElementById("first_name");
  const b = f && [...f.querySelectorAll("button[type=submit], input[type=submit]")].map((x) => (x.innerText || x.value || "").trim()).find(Boolean);
  return { ready: document.readyState === "complete", url: location.href, form: !!(f && n && document.getElementById("resume")), live: !!n && Object.keys(n).some((k) => k.startsWith("__react")), guard: !!window.__applyGuard, submit: b || null,
    text: (document.body?.innerText || "").slice(0, 3000) }; })()`;
interface Look { ready: boolean; url: string; form: boolean; live: boolean; guard: boolean; submit: string | null; text: string }

/** Puts a PDF into the upload field; true when the page shows its name. */
async function upload(cdp: Cdp, id: string, file: string): Promise<boolean> {
  const { result } = await cdp.send("Runtime.evaluate", { expression: `document.getElementById(${JSON.stringify(id)})` });
  if (!result?.objectId) return false;
  await cdp.send("DOM.setFileInputFiles", { files: [file], objectId: result.objectId });
  const name = JSON.stringify(path.basename(file));
  for (let i = 0; i < 40; i++) {
    await sleep(250);
    if (await evaluate<boolean>(cdp, `document.body.innerText.includes(${name})`)) return true;
  }
  return false;
}

/** Fills the form and returns what it did. Throws NotThisForm before anything is entered when the page is not a known form. */
export async function fillGreenhouse(rec: AppRec, appDir: string, plan: ApplyPlan, facts: Facts, log: (s: string) => void = () => undefined): Promise<ApplyStatusFile> {
  if (!facts.firstName || !facts.lastName || !facts.email) throw new NotThisForm("個人資料不完整");
  const t0 = Date.now();
  const took = () => `${((Date.now() - t0) / 1000).toFixed(1)}s`;
  const url = greenhouseUrl(plan.url);
  if (!url) throw new NotThisForm("不是 Greenhouse 的表單頁");
  const statusFile = path.join(plan.outDir, "status.json");
  const { id, cdp } = await newTab(url);
  const drop = async () => void (await fetch(`${CDP_ENDPOINT}/json/close/${id}`).catch(() => undefined)); // our own, still empty tab
  try {
    let look: Look | null = null;
    for (let i = 0; i < 80; i++) {
      await sleep(250);
      look = await evaluate<Look>(cdp, LOOK).catch(() => null);
      if (look?.ready && look.form && (look.live || i > 24)) break;
      if (look?.ready && !look.form && (i > 32 || /[?&]error=true/.test(look.url))) break;
    }
    const base: ApplyStatusFile = { state: "failed", reachedReview: false, submitted: false, url, formType: "Greenhouse", pendingCount: null, blocker: null, startedAt: plan.startedAt, finishedAt: "", cdpEndpoint: CDP_ENDPOINT, targetId: id };
    if (look && !look.form && (/[?&]error=true/.test(look.url) || /job you are looking for is no longer open/i.test(look.text))) {
      const st: ApplyStatusFile = { ...base, state: "job_closed", blocker: "Greenhouse 頁面說這個職缺已經不在", finishedAt: new Date().toISOString(), targetId: null };
      writeStatus(statusFile, st);
      await drop();
      return st;
    }
    if (!look?.form || !look.submit || !look.guard) {
      await drop();
      throw new NotThisForm(!look?.form ? "找不到 Greenhouse 的欄位" : !look.submit ? "找不到送出按鈕" : "送出保護沒有載入");
    }
    const opened = Date.now();
    log(`表單已開啟(${took()})`);
    // "failed" until the end: the form can be worked on, but not be sent half filled
    writeStatus(statusFile, { ...base, blocker: "填表沒有跑完", finishedAt: new Date().toISOString() });

    const rows: ApplyField[] = [];
    const put = (f: { label: string; required: boolean }, value: string, source: ApplyField["source"], note = "") => rows.push({ label: f.label, value, source, required: f.required, step: 1, note });

    const memory = listMemory();
    const isPlace = (f: RawField) => f.type === "combobox" && /^(location|city)( \(city\))?$/i.test(f.label.trim());
    await withTab(rec.jd, async (tab) => {
      for (const f of await tab.scan()) {
        if (f.type === "file") continue;
        const known = isPlace(f) ? (facts.city ? { answer: [facts.city], source: "profile" as const } : null) : knownAnswer(f, facts, rec.country, memory);
        let note = known && "note" in known ? known.note : "";
        let now: string[] = f.value;
        if (known && !kept(now, known.answer)) {
          try {
            now = await (isPlace(f) ? writeCity(tab, f, facts) : tab.write(f, known.answer));
            if (!isPlace(f) && !kept(now, known.answer)) note = `表單沒有接受「${known.answer.join("、")}」`;
          } catch (e) {
            now = [];
            note = e instanceof Error ? e.message : String(e);
          }
        }
        if (isPlace(f) && !now.length) note = "請選你住的城市(個人資料裡沒有城市)";
        put(f, now.join(", "), now.length ? known?.source ?? "inferred" : "blank", note);
      }
    });
    // files last: the page loads its uploader late, and a file given too early leaves the field stuck in an error
    await sleep(Math.max(0, 4000 - (Date.now() - opened)));
    const cvOk = await upload(cdp, "resume", plan.cvLocal);
    put({ label: "Resume/CV", required: true }, cvOk ? path.basename(plan.cvLocal) : "", cvOk ? "profile" : "blank", cvOk ? "" : "沒有上傳成功,請在即時瀏覽器上傳");
    const wantsLetter = await evaluate<boolean>(cdp, `!!document.getElementById("cover_letter")`);
    const letterOk = wantsLetter && !!plan.coverLocal && (await upload(cdp, "cover_letter", plan.coverLocal));
    if (wantsLetter) put({ label: "Cover Letter", required: false }, letterOk ? path.basename(plan.coverLocal!) : "", letterOk ? "answers" : "blank", plan.coverLocal ? (letterOk ? "cover letter: existing" : "沒有上傳成功") : "沒有求職信");
    // any other upload (certificates …) is the candidate's
    const more = await evaluate<{ label: string; required: boolean }[]>(cdp, `[...document.querySelectorAll("[id^=upload-label-]")].filter((e) => !/-(resume|cover_letter)$/.test(e.id))
      .map((e) => ({ label: e.innerText.replace(/\\*/g, "").trim(), required: /\\*/.test(e.innerText) || e.parentElement.getAttribute("aria-required") === "true" }))`);
    for (const m of more ?? []) put(m, "", "blank", "其他檔案:需要的話請在即時瀏覽器上傳");
    log(`檔案:CV ${cvOk ? "已上傳" : "失敗"}${wantsLetter ? `、求職信 ${letterOk ? "已上傳" : "沒有"}` : ""}(${took()})`);

    writeJson(path.join(plan.outDir, "fields.json"), rows);
    const byProgram = rows.filter((r) => r.source !== "blank").length;
    log(`程式填好 ${byProgram} 欄(${took()})`);

    let aiNote = "";
    try {
      const s = await suggest(rec, appDir, (f) => isPlace(f));
      const why = new Map([...s.left.map((x) => [x.label, x.why] as const), ...s.failed.map((x) => [x.label, x.error] as const)]);
      const all = readJson<ApplyField[]>(path.join(plan.outDir, "fields.json")) ?? rows;
      for (const r of all) if (r.source === "blank" && !r.note && why.get(r.label)) r.note = why.get(r.label);
      writeJson(path.join(plan.outDir, "fields.json"), all);
      log(`AI 補了 ${s.filled.length} 題,留給你 ${s.left.length + s.failed.length} 題(${took()})`);
    } catch (e) {
      aiNote = `AI 沒有跑成功,空白題都留給你:${e instanceof Error ? e.message : String(e)}`.slice(0, 300);
      log(aiNote);
    }

    // the page has the last word: what it shows now is what would be sent
    const fields = readJson<ApplyField[]>(path.join(plan.outDir, "fields.json")) ?? rows;
    const open = new Set(fields);
    for (const f of (await withTab(rec.jd, (tab) => tab.scan())) ?? []) {
      if (f.type === "file") continue;
      const row = [...open].find((r) => normQuestion(r.label) === normQuestion(f.label));
      const now = f.value.join(", ");
      if (!row) {
        fields.push({ label: f.label, value: now, source: now ? "inferred" : "blank", required: f.required, step: 1, note: now ? "網頁自己填的,請檢查" : "填表時才出現的題目" });
        continue;
      }
      open.delete(row);
      if (!row.value && now) Object.assign(row, { value: now, source: "inferred", note: "這個值不是我要填的,請檢查" });
      else if (row.value && !now) Object.assign(row, { value: "", source: "blank", note: "填了之後網頁又清掉了" });
    }
    writeJson(path.join(plan.outDir, "fields.json"), fields);
    const blank = fields.filter((r) => !r.value);
    const after = await evaluate<Look>(cdp, LOOK);
    await evaluate(cdp, "window.scrollTo(0, 0)");
    const { cssContentSize: size } = await cdp.send("Page.getLayoutMetrics");
    const shot = await cdp.send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true, clip: { x: 0, y: 0, width: size.width, height: Math.min(size.height, 12_000), scale: 1 } });
    for (const n of ["step-01.png", "review.png"]) writeFileSync(path.join(plan.outDir, n), Buffer.from(shot.data, "base64"));
    const st: ApplyStatusFile = {
      ...base,
      state: cvOk && after.submit ? "filled_awaiting_confirm" : "failed",
      reachedReview: !!after.submit,
      submitControl: after.submit ? { text: after.submit } : null,
      filledCount: fields.length - blank.length,
      pendingCount: blank.length,
      requiredBlank: blank.filter((r) => r.required).length,
      blocker: cvOk ? null : "CV 沒有上傳成功",
      notes: aiNote || null,
      coverLetter: { source: plan.coverLocal ? "existing" : "none", uploaded: letterOk, pasted: false },
      finishedAt: new Date().toISOString(),
    };
    const cell = (s: string) => s.replace(/\|/g, "/").replace(/\s+/g, " ");
    writeFileSync(path.join(plan.outDir, "summary.md"), `# ${rec.company}: ${rec.title}

**NOT SUBMITTED - awaiting the candidate's Confirm & submit**

- ${url}
- Greenhouse,由程式填寫(${took()});程式 ${byProgram} 欄,空白 ${blank.length} 欄(必填 ${st.requiredBlank})
${aiNote ? `- ${aiNote}\n` : ""}
| Field | Required | Value | Source | Note |
|---|---|---|---|---|
${fields.map((r) => `| ${cell(r.label)} | ${r.required ? "yes" : "no"} | ${cell(r.value) || "**blank**"} | ${r.source} | ${cell(r.note ?? "")} |`).join("\n")}
`);
    writeStatus(statusFile, st);
    log(`完成,停在送出前(${took()})`);
    return st;
  } finally {
    cdp.close();
  }
}
