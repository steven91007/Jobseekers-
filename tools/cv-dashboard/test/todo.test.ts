// The bell: which kept mails and statuses are something to do.
import { expect, it } from "vitest";
import type { FormMail, SubmissionRow } from "../shared/pipeline";
import { todos } from "../shared/todo";

const NOW = "2027-01-02T09:00";
const item = (p: Partial<FormMail>): FormMail => ({ id: "m1", kind: "mail", date: "2027-01-01T10:00", subject: "", company: "Acme", title: "AI Engineer", jd: null, status: "第一關面試", link: "", url: "https://a.example/1", done: null, ...p });
const sub = (status: string) => ({ row: 7, company: "Acme", title: "AI Engineer", url: "https://a.example/1?utm_source=x", status }) as SubmissionRow;
const types = (items: FormMail[], subs: SubmissionRow[] = []) => todos({ checked: null, items }, subs, NOW).items.map((t) => t.type);

it("a form of an application still 待投遞 is two things, until each is done", () => {
  const form = item({ kind: "form", status: "準備中" });
  expect(types([form], [sub("準備中")])).toEqual(["form", "status"]);
  expect(types([{ ...form, done: "x" }], [sub("準備中")])).toEqual(["status"]);
  expect(types([form], [sub("履歷送出")])).toEqual(["form"]);
  expect(types([form], [sub("被拒絕")])).toEqual([]);
});

it("an old entry without a kind is a form", () => {
  expect(types([item({ kind: undefined })])).toEqual(["form"]);
});

it("a receipt only matters while the Sheet says 準備中", () => {
  expect(types([item({ kind: "ack", what: "ack" })], [sub("準備中")])).toEqual(["status"]);
  expect(types([item({ kind: "ack", what: "ack" })], [sub("履歷送出")])).toEqual([]);
});

it("one entry per company thread, the newest; done stays done", () => {
  const old = item({ id: "a", what: "reply" });
  const newer = item({ id: "b", what: "offer", date: "2027-01-02T08:00" });
  expect(types([old, newer])).toEqual(["offer"]);
  expect(types([old, { ...newer, done: "x" }])).toEqual([]);
});

it("a rejection offers the status change and goes once it is made", () => {
  const no = item({ what: "rejection", sure: true });
  const t = todos({ checked: null, items: [no] }, [sub("第一關面試")], NOW).items[0];
  expect([t.sub?.to, t.sub?.row, t.text]).toEqual(["被拒絕", 7, "公司拒絕了,把狀態改成「被拒絕」"]);
  expect(todos({ checked: null, items: [{ ...no, sure: false }] }, [sub("第一關面試")], NOW).items[0].text).toContain("可能是");
  expect(todos({ checked: null, items: [no] }, [], NOW).items[0].sub).toBeNull();
  expect(types([no], [sub("被拒絕")])).toEqual([]);
});

it("interviews first, soonest first, past days gone", () => {
  const iv = (id: string, date: string) => item({ id, kind: "interview", date, status: "" });
  const l = todos({ checked: null, items: [item({ id: "r", what: "rejection" }), iv("late", "2027-01-05T10:00"), iv("today", "2027-01-02T08:00"), iv("gone", "2027-01-01T10:00")] }, [], NOW);
  expect(l.items.map((t) => t.key)).toEqual(["today", "late", "r"]);
});
