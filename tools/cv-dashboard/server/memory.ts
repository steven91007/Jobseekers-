// 我的回答: every answer the candidate gives to a form question on the web page, kept for the next forms.
// cv/profile/form_memory.json — private (cv/ is gitignored), 0600. The AI steps read it and judge by meaning.
import { randomUUID } from "node:crypto";
import { chmodSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import path from "node:path";
import type { FormFieldType, FormMemory } from "../shared/form.js";
import { REPO_ROOT } from "./config.js";

export const MEMORY_FILE = path.resolve(process.env.FORM_MEMORY_FILE ?? path.join(REPO_ROOT, "cv", "profile", "form_memory.json"));

export const normQuestion = (s: string) => s.replace(/[*✱＊]/g, " ").replace(/\s+/g, " ").trim().toLowerCase().replace(/[\s?:.!？：。]+$/, "");

export function listMemory(): FormMemory[] {
  if (!existsSync(MEMORY_FILE)) return [];
  // a damaged file must stop here: saving over it would lose every answer
  const d = JSON.parse(readFileSync(MEMORY_FILE, "utf-8")) as { answers?: FormMemory[] };
  return Array.isArray(d.answers) ? d.answers : [];
}

function save(answers: FormMemory[]): void {
  mkdirSync(path.dirname(MEMORY_FILE), { recursive: true });
  const tmp = `${MEMORY_FILE}.tmp`;
  writeFileSync(tmp, JSON.stringify({ answers }, null, 2), { mode: 0o600 });
  chmodSync(tmp, 0o600);
  renameSync(tmp, MEMORY_FILE);
}

/** Same question in the same country = one record, the newest answer wins. */
export function remember(q: { question: string; type: FormFieldType; options: string[]; answer: string[]; company: string; country: string }): FormMemory {
  const all = listMemory();
  const old = all.find((m) => normQuestion(m.question) === normQuestion(q.question) && m.country === q.country);
  const rec: FormMemory = { ...q, options: q.options.slice(0, 60), id: old?.id ?? randomUUID(), at: new Date().toISOString() };
  save([rec, ...all.filter((m) => m !== old)]);
  return rec;
}

/** The saved answer to exactly this question: same country first. */
export function recall(question: string, country: string, all = listMemory()): FormMemory | null {
  const hit = all.filter((m) => normQuestion(m.question) === normQuestion(question));
  return hit.find((m) => m.country === country) ?? hit[0] ?? null;
}

export function editMemory(id: string, answer: string[]): boolean {
  const all = listMemory();
  const rec = all.find((m) => m.id === id);
  if (!rec) return false;
  Object.assign(rec, { answer, at: new Date().toISOString() });
  save(all);
  return true;
}

export function forget(id: string): boolean {
  const all = listMemory();
  if (!all.some((m) => m.id === id)) return false;
  save(all.filter((m) => m.id !== id));
  return true;
}

/** How saved answers may be used: shared by the fill run (apply.ts) and the button. */
export const MEMORY_RULES = `- Match by MEANING, not by wording: "When can you start?" and "Earliest possible start date" are the same question; the saved answer may be in another language or option wording. For a choice, pick the option that says the same thing.
- A newer saved answer wins over an older one and over the standing answers.
- Work permit, visa, sponsorship, relocation and on-site answers depend on the country: use one only if it is true for THIS job's country.
- An answer about one company (worked there before, knows someone there, why this company) says nothing about another company: leave it blank, unless the saved answer is plainly general.
- Legal declarations, non-compete, criminal record, health, ethnicity, religion and similar: only from a saved or standing answer to the same question, never by inference.
- Not covered, or in doubt → blank. A wrong answer on an application is worse than a blank one. Never invent a fact or a salary figure.`;
