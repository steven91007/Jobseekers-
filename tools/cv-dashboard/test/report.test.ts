import { describe, expect, it } from "vitest";
import { funnel, progress, regionOf, report, spread, type TrackedApp } from "../shared/report";

let id = 0;
const app = (status: string, events: [string, string | null][], o: Partial<TrackedApp> = {}): TrackedApp => ({
  id: ++id, url: "", company: "C", title: "AI Engineer", city: "", country: "德國", type: "", source: "", app_dir: "", tab: "", status, interviews: [],
  events: events.map(([s, d], i) => ({ id: i, status: s, date: d, seen: false, source: "sheet", note: "" })), ...o,
});
const SENT: [string, string | null] = ["履歷送出", "2026-09-01"];

describe("統計", () => {
  const apps = [
    app("履歷送出", [SENT]),
    app("履歷送出", [["履歷送出", null]]),
    app("被拒絕", [SENT, ["被拒絕", "2026-09-11"]]),
    app("被拒絕", [SENT, ["第一關面試", "2026-09-08"], ["被拒絕", "2026-09-20"]]),
    app("第一關面試", [SENT, ["第一關面試", "2026-09-15"], ["結束追蹤", "2026-10-01"]]),
    app("收到Offer", [SENT, ["第一關面試", "2026-09-10"], ["第二關面試", null], ["收到Offer", "2026-10-02"]]),
    app("準備中", [["準備中", "2026-09-01"]]),
    app("職缺已關閉", [["準備中", "2026-09-01"], ["職缺已關閉", "2026-09-03"]]),
  ];

  it("counts the furthest stage; waiting is not failed; not sent is not in the rate", () => {
    const f = funnel(apps);
    expect(f.map((s) => [s.to, s.reached, s.advanced, s.stopped, s.waiting])).toEqual([
      ["第一關面試", 6, 3, 1, 2],
      ["第二關面試", 3, 1, 2, 0],
      ["收到Offer", 3, 1, 2, 0],
    ]);
    expect([f[0].rate, f[0].answered]).toEqual([0.5, 0.75]);
    for (const s of f) expect(s.advanced + s.stopped + s.waiting).toBe(s.reached);
  });

  it("totals, days and groups", () => {
    const r = report(apps, "2026-10-15");
    expect([r.sent, r.interviews, r.offers, r.rejected, r.waiting, r.preparing, r.missed, r.undated, r.quiet]).toEqual([6, 3, 1, 2, 2, 1, 1, 1, 1]);
    expect(r.toInterview).toEqual({ n: 3, median: 9, p75: 14 });
    expect(r.toRejection).toEqual({ n: 1, median: 10, p75: 10 });
    expect(r.months.map((m) => [m.name, m.sent])).toEqual([["2026-09", 5], ["日期未記錄", 1]]);
    expect(report([], "2026-10-15").funnel[0]).toMatchObject({ reached: 0, rate: null, answered: null });
    expect(spread([])).toEqual({ n: 0, median: null, p75: null });
  });

  it("an offer after one round is not counted as a second round", () => {
    const f = funnel([app("收到Offer", [SENT, ["第一關面試", "2026-09-08"]]), app("第三關面試", [SENT, ["第一關面試", "2026-09-08"]])]);
    expect(f.map((s) => [s.to, s.reached, s.advanced])).toEqual([["第一關面試", 2, 2], ["第二關面試", 1, 1], ["第三關面試", 1, 1], ["收到Offer", 2, 1]]);
  });

  it("an offer does not invent rounds; regions like the 職缺 page", () => {
    expect(progress(app("收到Offer", [SENT]))).toMatchObject({ round: 0, offer: true, sent: true });
    expect(regionOf(app("準備中", [], { title: "PhD position in NLP" }))).toBe("phd");
    expect(regionOf(app("準備中", [], { country: "", city: "台北" }))).toBe("taiwan");
  });
});
