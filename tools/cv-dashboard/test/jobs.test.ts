// One list of jobs: postings matched to their application, regions, stages; the PhD report reader.
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { countryOf as where, urlKey as key } from "../shared/jobs";
import { describe, expect, it } from "vitest";
import { countryOf, mergeJobs, urlKey } from "../shared/jobs";
import type { DailyRow, InterestRow, PhdRow, SubmissionRow } from "../shared/pipeline";

const sub = (p: Partial<SubmissionRow>) => ({ row: 2, date: "2027-01-01", company: "A", title: "AI Engineer", url: "https://a.example/1", city: "Berlin", country: "德國", status: "準備中", app_dir: "", jd: "A", ...p }) as SubmissionRow;
const lead = (p: object) => ({ row: 9, date: "2027-01-01", company: "B", title: "ML Engineer", url: "https://b.example/1", city: "", country: "德國", score: 8, state: "待決定", decision: "是", note: "", submission_row: "", reasons: "", ...p }) as unknown as DailyRow & InterestRow;
const phd = (p: Partial<PhdRow>) => ({ fit: "高", country: "荷蘭", university: "TU X", title: "PhD in ML", url: "https://u.example/1", posted: "2026-12-20", deadline: "", german: "未要求德語", kind: "", words: "", group: "大學", seen: "2026-12-28", ...p }) as PhdRow;

describe("mergeJobs", () => {
  it("shows a posting and its application once: by address, by the linked row, or by company and title", () => {
    const jobs = mergeJobs(
      [sub({}), sub({ row: 3, company: "C", url: "https://c.example/apply" }), sub({ row: 4, company: "D", title: "Data", url: "https://d.example/x" })],
      [
        lead({ url: "https://www.a.example/1/?utm_source=x", score: 9 }),
        lead({ url: "https://board.example/c", company: "c", submission_row_url: "#gid=1&range=A3" }),
        lead({ url: "https://board.example/d", company: "D", title: "data" }),
        lead({ url: "https://board.example/z", company: "Z", submission_row_url: "#gid=1&range=A3" }), // the row moved: another company
      ],
      [], [],
    );
    expect(jobs.map((j) => [j.company, Boolean(j.sub), Boolean(j.daily), j.score])).toEqual([["A", true, true, 9], ["C", true, true, 8], ["D", true, true, 8], ["Z", false, true, 8]]);
  });

  it("stages: what the application says wins; 否 and 略過 are closed", () => {
    const of = (s: SubmissionRow[], d: DailyRow[]) => mergeJobs(s, d, [], []).map((j) => [j.stage, j.status]);
    expect(of(["準備中", "履歷送出", "第一關面試", "被拒絕", "offer"].map((status, i) => sub({ row: i + 2, status, url: `https://a.example/${i}` })), [])).toEqual([
      ["prep", "待投遞"], ["sent", "已送出"], ["active", "第一關面試"], ["closed", "被拒絕"], ["active", "offer"]]);
    expect(of([], [lead({}), lead({ url: "https://b.example/2", state: "略過" }), lead({ url: "https://b.example/3", decision: "否" }), lead({ url: "https://b.example/4", state: "失敗" })])).toEqual([
      ["new", "排隊做履歷"], ["closed", "略過"], ["closed", "不投"], ["new", "履歷沒有做成"]]);
    const no = lead({ url: "https://a.example/1", decision: "否" });
    expect(of([sub({})], [no])).toEqual([["closed", "不投"]]);
    expect(of([sub({ status: "履歷送出" })], [no])).toEqual([["sent", "已送出"]]); // already sent: 否 comes too late
  });

  it("regions: Taiwan, overseas, PhD; low 興趣職缺 rows stay out unless their CV is still to be made", () => {
    const jobs = mergeJobs(
      [sub({ country: "Taiwan" }), sub({ row: 3, url: "https://a.example/3", title: "PhD Researcher in ML" }), sub({ row: 4, url: "https://a.example/4", title: "Postdoc / post-doctoral researcher" })],
      [],
      [lead({ url: "https://www.104.com.tw/job/x?jobsource=abc", country: "" }), lead({ url: "https://b.example/low", score: 5, state: "已產 CV" }), lead({ url: "https://b.example/low2", score: 5, state: "待產 CV" }),
        lead({ url: "https://u.example/2", score: 5, state: "略過", title: "Research associate" })],
      [phd({}), phd({ url: "https://u.example/2" })],
    );
    expect(jobs.map((j) => [j.region, j.country, j.stage])).toEqual([
      ["taiwan", "台灣", "prep"], ["phd", "德國", "prep"], ["overseas", "德國", "prep"], ["taiwan", "台灣", "new"], ["overseas", "德國", "new"], ["phd", "德國", "closed"], ["phd", "荷蘭", "new"]]);
  });

  it("does not guess: another city, two equal titles, or a job named after the # stay apart", () => {
    const s = [sub({ city: "Taipei", country: "台灣" })];
    const d = lead({ company: "A", title: "AI Engineer", url: "https://b.example/berlin", city: "Berlin", decision: "否" });
    expect(mergeJobs(s, [d], [], []).map((j) => [j.country, j.status])).toEqual([["台灣", "待投遞"], ["德國", "不投"]]);
    expect(mergeJobs([sub({}), sub({ row: 3, url: "https://a.example/2" })], [lead({ company: "A", title: "AI Engineer" })], [], [])).toHaveLength(3);
    for (const hash of ["#/jobs/", "#job="]) expect(mergeJobs([], ["123", "456"].map((n) => lead({ url: `https://c.example/${hash}${n}` })), [], [])).toHaveLength(2);
    expect(urlKey("https://c.example/1#apply")).toBe(urlKey("https://c.example/1"));
    const york = (city: string) => mergeJobs([sub({ city: "New York", country: "" })], [lead({ company: "A", title: "AI Engineer", country: "", city })], [], []).length;
    expect([york("York"), york("New York, USA"), york("未註明")]).toEqual([2, 1, 1]);
  });

  it("the same posting in both job tabs stands where it got furthest; a new PhD link keeps its name", () => {
    const at = (p: object, q: object) => mergeJobs([], [lead(p)], [lead(q)], []).map((j) => [j.stage, j.status]);
    expect(at({}, { state: "已投遞" })).toEqual([["sent", "已送出"]]);
    expect(at({ state: "已產 CV" }, { state: "" })).toEqual([["prep", "待投遞"]]);
    expect(at({ decision: "否" }, { state: "待產 CV" })).toEqual([["closed", "不投"]]);
    expect(at({ decision: "否" }, { state: "已投遞" })).toEqual([["sent", "已送出"]]);
    expect(at({ state: "略過" }, { state: "" })).toEqual([["closed", "略過"]]);
    expect(at({ state: "略過" }, { state: "待產 CV" })).toEqual([["new", "排隊做履歷"]]); // pasted by the candidate: it is being made
    const [j] = mergeJobs([], [], [lead({ url: "https://u.example/1", company: "", title: "", country: "", state: "", score: "", decision: undefined })], [phd({})]);
    expect(j).toMatchObject({ region: "phd", company: "TU X", title: "PhD in ML", country: "荷蘭", status: "還沒做履歷" });
  });

  it("countries and addresses", () => {
    expect(countryOf({ country: "Germany" })).toBe("德國");
    expect(countryOf({ country: "United Arab Emirates", city: "Abu Dhabi" })).toBe("阿聯酋");
    expect(countryOf({ country: "", city: "Dubai" })).toBe("阿聯酋");
    expect(countryOf({ country: "Remote", city: "台北市" })).toBe("台灣");
    expect(countryOf({ country: "未註明" })).toBe("");
    expect(urlKey("https://www.x.com/job/?id=5&utm_source=a&jobsource=b")).toBe("x.com/job?id=5");
  });
});

it("a PhD post shows its own score, also when 興趣職缺 scored it as a job", () => {
  const rows = mergeJobs([], [], [lead({ url: "https://u.example/1", score: 4 })], [phd({ score: "8" }), phd({ url: "https://u.example/2", score: "6" }), phd({ url: "https://u.example/3", score: "" })]);
  expect(rows.map((j) => j.score)).toEqual([8, 6, null]);
});

describe("phd_rows.py", () => {
  it("reads the newest report of each folder, the newer one wins", () => {
    const dir = mkdtempSync(path.join(tmpdir(), "phd-"));
    const make = (file: string, rows: string[][]) => {
      mkdirSync(path.dirname(file), { recursive: true });
      const col = (i: number) => String.fromCharCode(65 + i);
      const sheet = (rs: string[][]) => `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>${rs.map((r, n) => `<row r="${n + 1}">${r.map((v, i) => (v ? `<c r="${col(i)}${n + 1}" t="inlineStr"><is><t>${v}</t></is></c>` : "")).join("")}</row>`).join("")}</sheetData></worksheet>`;
      const parts = {
        "xl/workbook.xml": `<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="全部開放中" sheetId="1" r:id="rId1"/><sheet name="AI與資工相關" sheetId="2" r:id="rId2"/></sheets></workbook>`,
        "xl/_rels/workbook.xml.rels": `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="/xl/worksheets/sheet1.xml"/><Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>`,
        "xl/worksheets/sheet1.xml": sheet([["x"]]),
        "xl/worksheets/sheet2.xml": sheet([["AI/CS 相關", "國家", "職缺", "截止日", "連結"], ...rows]),
      };
      writeFileSync(path.join(dir, "parts.json"), JSON.stringify(parts));
      execFileSync("python3", ["-c", "import json,sys,zipfile\nz=zipfile.ZipFile(sys.argv[2],'w')\nfor k,v in json.load(open(sys.argv[1])).items(): z.writestr(k,v)", path.join(dir, "parts.json"), file]);
    };
    make(path.join(dir, "r/phd_2026-12-01.xlsx"), [["高", "德國", "gone", "", "https://u.example/old"]]);
    make(path.join(dir, "r/phd_2026-12-28.xlsx"), [["高", "德國", "one", "未標示", "https://u.example/1"], ["中", "荷蘭", "no link", "", ""]]);
    make(path.join(dir, "r/city/phd_2026-12-29.xlsx"), [["中", "德國", "one again", "2027-02-01", "https://u.example/1"]]);
    const out = JSON.parse(execFileSync("python3", ["-I", path.resolve(__dirname, "../scripts/phd_rows.py"), path.join(dir, "r")], { encoding: "utf-8" }));
    rmSync(dir, { recursive: true });
    expect(out).toEqual({ date: "2026-12-29", rows: [{ fit: "中", country: "德國", title: "one again", deadline: "2027-02-01", url: "https://u.example/1", seen: "2026-12-29" }] });
  });
});

describe("addresses and places as they are written", () => {
  it("one LinkedIn job under three addresses; other jobs stay apart", () => {
    const li = ["https://www.linkedin.com/jobs/view/123456", "https://de.linkedin.com/jobs/view/ai-engineer-at-x-123456?trk=a", "https://www.linkedin.com/jobs/search/?currentJobId=123456"];
    expect(new Set(li.map(key))).toEqual(new Set(["li:123456"]));
    expect(key("https://x.example/jobs?id=101")).not.toBe(key("https://x.example/jobs?id=102"));
  });
  it("cities and codes of the older rows", () => {
    for (const c of ["Berlin", "柏林 ·", "Germany (hybrid)", "德國remote", "明興"]) expect(where({ country: c })).toBe("德國");
    expect(["NL Utrecht", "Amsterdam", "都柏林", "in-office", "越南"].map((country) => where({ country }))).toEqual(["荷蘭", "荷蘭", "愛爾蘭", "", "越南"]);
  });
});
