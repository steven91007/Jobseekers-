"""The history database, 狀態 from the web page, the closed-posting check and the nightly PhD step: fake Sheet, fake web."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fakesheet import FakeSheet, SCRIPTS

sys.path.insert(0, str(SCRIPTS))
import daily_pipeline as dp  # noqa: E402
import posting_check  # noqa: E402
import score_jobs  # noqa: E402
import sheets_api as S  # noqa: E402
import tracker_db as T  # noqa: E402

DAY = "2027-01-10"


def row(n=2, status="準備中", process="", **kw):
    return {"tab": "投遞表單", "row": n, "company": f"Co {n}", "title": "AI Engineer", "url": f"https://jobs.example.com/{n}", "status": status, "process": process, **kw}


class Process(unittest.TestCase):
    def stages(self, text):
        return [(s, d) for s, d, *_ in T.parse_process(text, DAY)]

    def test_lines_as_people_write_them(self):
        self.assertEqual(self.stages("9/7 apply\n-10/14 first round\n10/20被拒絕"),
                         [("履歷送出", "2026-09-07"), ("第一關面試", "2026-10-14"), ("被拒絕", "2026-10-20")])
        self.assertEqual(self.stages("8/5 投遞 8/15被拒絕"), [("履歷送出", "2026-08-05"), ("被拒絕", "2026-08-15")])
        self.assertEqual(self.stages("7//9 被拒絕\n01/09 第二關面試 (網頁)"), [("被拒絕", "2026-07-09"), ("第二關面試", "2027-01-09")])
        self.assertEqual(self.stages("2026-11-02 官網送出(CV dashboard Auto apply)"), [("履歷送出", "2026-11-02")])

    def test_what_is_not_a_stage(self):
        for t in ("11/02 Sent referral request to Ann", "9/8 follow-up 第一次", "11/03 人資回信", "9月進行內轉", "人資有說要phone call 但時間不知道啥時",
                  "11/02 CV 措辭改用 JD 寫法 (ATS 99.9 → 99.9)", "13/45 apply"):
            self.assertEqual(self.stages(t), [], t)


class Sync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.con = T.connect(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def events(self, n=0):
        return [(e["status"], e["date"]) for e in T.dump(self.con)["applications"][n]["events"]]

    def test_import_keeps_unknown_days_unknown(self):
        T.sync(self.con, [row(2, "被拒絕", "9/7 apply"), row(3, "履歷送出")], DAY)
        self.assertEqual(self.events(0), [("履歷送出", "2026-09-07"), ("被拒絕", None)])
        self.assertEqual(self.events(1), [("履歷送出", None)])

    def test_changes_get_their_day_once(self):
        T.sync(self.con, [row(2)], DAY)
        sent = row(2, "履歷送出", "- 01/11 履歷送出 (網頁)")
        for _ in range(3):
            T.sync(self.con, [sent], "2027-01-12")
        self.assertEqual(self.events(), [("履歷送出", "2027-01-11"), ("準備中", None)])
        T.sync(self.con, [{**sent, "status": "第一關面試"}], "2027-01-20")  # by hand in the Sheet, no line
        e = T.dump(self.con)["applications"][0]["events"][1]
        self.assertEqual((e["status"], e["date"], e["seen"]), ("第一關面試", "2027-01-20", True))

    def test_going_back_is_a_correction(self):
        T.sync(self.con, [row(2, "履歷送出", "1/5 apply")], DAY)
        wrong = "1/5 apply\n- 01/10 被拒絕 (網頁)"
        T.sync(self.con, [row(2, "被拒絕", wrong)], DAY)
        back = wrong + "\n- 01/10 履歷送出 (網頁)"
        for _ in range(2):
            T.sync(self.con, [row(2, "履歷送出", back)], DAY)
        self.assertNotIn("被拒絕", [s for s, _ in self.events()])
        T.sync(self.con, [row(2, "被拒絕", back)], DAY)  # and then it was true after all, the same day
        self.assertIn(("被拒絕", DAY), self.events())

    def test_two_changes_between_two_syncs(self):
        T.sync(self.con, [row(2, "履歷送出", "1/5 apply")], DAY)
        T.sync(self.con, [row(2, "履歷送出", "1/5 apply\n- 01/10 被拒絕 (網頁)\n- 01/10 履歷送出 (網頁)")], DAY)
        self.assertEqual({s for s, _ in self.events()}, {"履歷送出"})

    def test_a_day_without_a_year_stays_one_event(self):
        for today in (DAY, "2027-09-08", "2028-09-08"):
            T.sync(self.con, [row(2, "履歷送出", "9/7 apply")], today)
        self.assertEqual(self.events(), [("履歷送出", "2026-09-07")])

    def test_notes_of_an_old_offer_go_to_the_round_on_record(self):
        T.sync(self.con, [row(2, "收到Offer", "1/5 apply\n1/8 第一關面試", interview_feedback="ok")], DAY)
        self.assertEqual([i["round"] for i in T.dump(self.con)["applications"][0]["interviews"]], [1])

    def test_rejection_after_an_interview_keeps_the_interview(self):
        T.sync(self.con, [row(2, "第一關面試", "1/5 apply\n1/8 第一關面試")], DAY)
        T.sync(self.con, [row(2, "被拒絕", "1/5 apply\n1/8 第一關面試\n- 01/10 被拒絕")], DAY)
        self.assertEqual([s for s, _ in self.events()], ["履歷送出", "第一關面試", "被拒絕"])

    def test_same_job_in_two_tabs_is_one_application(self):
        T.sync(self.con, [row(5, "準備中", tab="求職追蹤表_AI 投遞", url="https://www.jobs.example.com/2?utm_source=x"), row(2, "履歷送出", "1/5 apply")], DAY)
        apps = T.dump(self.con)["applications"]
        self.assertEqual([(a["status"], a["tab"]) for a in apps], [("履歷送出", "投遞表單")])

    def test_a_half_read_sheet_changes_nothing(self):
        T.sync(self.con, [row(n) for n in range(2, 12)], DAY)
        with self.assertRaises(RuntimeError):
            T.sync(self.con, [row(2)], DAY)
        self.assertEqual(len(T.dump(self.con)["applications"]), 10)

    def test_interview_notes_and_dates(self):
        T.sync(self.con, [row(2, "第一關面試", interview_feedback="friendly")], DAY)
        a = T.dump(self.con)["applications"][0]
        self.assertEqual(a["interviews"][0]["feedback"], "friendly")
        T.save_interview(self.con, {"app": a["id"], "round": 1, "held_on": "2027-01-08", "feedback": "good", "rating": 4})
        T.set_event_date(self.con, {"id": a["events"][0]["id"], "on_date": "2027-01-07"})
        T.sync(self.con, [row(2, "第一關面試", interview_feedback="friendly")], DAY)
        a = T.dump(self.con)["applications"][0]
        self.assertEqual((a["interviews"][0]["feedback"], a["interviews"][0]["rating"], a["events"][0]["date"], len(a["events"])), ("good", 4, "2027-01-07", 1))
        for bad in ({"app": 99, "round": 1}, {"app": a["id"], "round": 6}, {"app": a["id"], "round": 1, "rating": 9}, {"app": a["id"], "round": 1, "held_on": "soon"}):
            with self.assertRaises(SystemExit):
                T.save_interview(self.con, bad)

    def test_tests_cannot_write_the_real_database(self):
        with mock.patch.dict(os.environ, {"AI_JOB_TRACKER_SHEET_CONFIG": "x"}):
            os.environ.pop("TRACKER_DB", None), os.environ.pop("PIPELINE_DATA", None)
            with self.assertRaises(SystemExit):
                T.db_path()


class ChangeStatus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = FakeSheet()

    @classmethod
    def tearDownClass(cls):
        cls.fake.close()

    def setUp(self):
        self.fake.reset()
        self.fake.call("setup_pipeline")
        self.url = "https://jobs.example.com/a"
        self.n = self.fake.call("submissions_append", rows=[{"company": "Sub Co", "title": "AI Engineer", "url": self.url, "date": "2026-11-02",
                                                             "app_dir": "cv/applications/Germany/20261102_SubCo_AI"}])["added"][0]["row"]

    def change(self, **j):
        return self.fake.call("change_status", rows=[{"url": self.url, **j}])

    def sub(self):
        return next(r for r in self.fake.table("投遞表單") if r["公司"] == "Sub Co")

    def test_any_status_forward_and_back(self):
        self.assertEqual(self.change(status="主動拒絕", **{"from": "準備中"})["updated"][0]["row"], self.n)
        self.assertEqual(self.sub()["狀態"], "主動拒絕")
        self.assertTrue(self.sub()["結束追蹤日期"])
        self.assertRegex(self.sub()["求職過程"].splitlines()[-1], r"^- \d\d/\d\d 主動拒絕 \(網頁\)$")
        self.change(status="履歷送出")
        self.assertEqual((self.sub()["狀態"], self.sub()["結束追蹤日期"]), ("履歷送出", ""))

    def test_a_stale_page_writes_nothing(self):
        self.change(status="第一關面試")
        out = self.change(status="履歷送出", **{"from": "準備中"})
        self.assertEqual((out["updated"], out["skipped"][0]["why"], out["skipped"][0]["current"]), ([], "changed", "第一關面試"))
        self.assertEqual(self.sub()["狀態"], "第一關面試")
        self.assertEqual(self.change(status="nonsense")["skipped"][0]["why"], "unknown status")

    def test_closed_posting_only_ends_an_application_not_sent(self):
        auto = {"status": S.JOB_CLOSED, "auto": True, "line": "職缺已關閉(404)"}
        self.fake.reset()
        self.fake.call("setup_pipeline")
        self.fake.call("pipeline_append", rows=[{"company": "Sub Co", "title": "AI Engineer", "url": self.url, "date": "2026-11-01"}])
        self.fake.call("submissions_append", rows=[{"company": "Sub Co", "title": "AI Engineer", "url": self.url, "date": "2026-11-02",
                                                    "app_dir": "cv/applications/Germany/20261102_SubCo_AI"}])
        out = self.fake.call("change_status", rows=[{"url": "https://other.example/x", "app_dir": "cv/applications/Germany/20261102_SubCo_AI/v3_cards", **auto}])
        self.assertEqual(len(out["updated"]), 1)
        self.assertEqual(self.sub()["狀態"], S.JOB_CLOSED)
        self.assertEqual(next(r for r in self.fake.table("每日職缺") if r["公司"] == "Sub Co")["處理狀態"], "略過")
        self.change(status="履歷送出")
        self.assertEqual(self.change(**auto)["updated"], [])
        self.assertEqual(self.sub()["狀態"], "履歷送出")

    def test_a_posting_without_application_gets_one_row(self):
        new = {"url": "https://jobs.example.com/self", "status": "履歷送出"}
        self.assertEqual(self.fake.call("change_status", rows=[new])["skipped"][0]["why"], "not found")
        self.fake.call("pipeline_append", rows=[{"company": "Self Co", "title": "ML", "url": new["url"], "date": "2026-11-01"}])
        for _ in range(2):
            self.fake.call("change_status", rows=[{**new, "add": {"company": "Self Co", "title": "ML", "country": "德國"}}])
        rows = [r for r in self.fake.table("投遞表單") if r["公司"] == "Self Co"]
        self.assertEqual([r["狀態"] for r in rows], ["履歷送出"])
        self.assertNotIn("CV", rows[0]["求職過程"])
        self.assertEqual(next(r for r in self.fake.table("每日職缺") if r["公司"] == "Self Co")["處理狀態"], "已投遞")  # the daily run makes no CV for it

    def test_interview_note_replaces_only_its_own_block(self):
        note = {"tab": "投遞表單", "row": self.n, "company": "Sub Co", "round": 1, "held_on": "2026-11-09", "notes": "", "reflection": "", "url": self.url}
        self.fake.call("interview_note", **{**note, "feedback": "A"})
        self.fake.call("interview_note", **{**note, "round": 2, "feedback": "B"})
        before = {"feedback": "A", "held_on": "2026-11-09"}
        self.fake.call("interview_note", **{**note, "feedback": "A2\nmore", "before": before, "row": 2})  # sorted meanwhile: found by its link
        self.assertEqual(self.sub()["面試回饋"], "【第一關 2026-11-09】\nA2\nmore\n【第二關 2026-11-09】\nB")
        self.fake.call("interview_note", **{**note, "feedback": "A3", "before": {"feedback": "what the cell no longer says", "held_on": None}})
        self.assertIn("A2\nmore", self.sub()["面試回饋"])  # changed by hand since: nothing is taken away
        self.assertFalse(self.fake.call("interview_note", **{**note, "url": "https://jobs.example.com/other", "feedback": "x"})["updated"])

    def test_two_jobs_that_differ_only_in_the_query(self):
        self.fake.call("submissions_append", rows=[{"company": "Q", "title": "One", "url": "https://q.example/jobs?id=101"}])
        out = self.fake.call("change_status", rows=[{"url": "https://q.example/jobs?id=102", "status": "履歷送出"}])
        self.assertEqual(out["skipped"][0]["why"], "not found")

    def test_every_tab_reaches_the_database(self):
        rows = self.fake.call("tracker_rows")["rows"]
        self.assertEqual({r["tab"] for r in rows}, {"求職追蹤表", "求職追蹤表_AI 投遞", "投遞表單"})


class Posting(unittest.TestCase):
    def check(self, *pages):
        with mock.patch.object(score_jobs, "fetch_jd", side_effect=list(pages)):
            return posting_check.check("https://jobs.example.com/1", wait=0)["state"]

    def test_closed_only_when_sure(self):
        gone = score_jobs.jd_text("", status="unreachable", why="HTTP 404")
        ok = score_jobs.jd_text("x" * 500)
        self.assertEqual(self.check(gone, gone), "closed")
        self.assertEqual(self.check(gone, ok), "open")
        self.assertEqual(self.check(score_jobs.jd_text("", status="expired", why="HTTP 410 Gone")), "closed")
        for why in ("HTTP 403", "HTTP 503", "TimeoutError", "URLError", "頁面太短(需登入或由 JavaScript 產生)"):
            self.assertEqual(self.check(score_jobs.jd_text("", status="unreachable", why=why)), "unknown", why)
        self.assertEqual(self.check(None), "unknown")  # LinkedIn


class PhdStep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / "runs").mkdir()
        self.reports = t / "reports"
        self.ctx = SimpleNamespace(day=DAY, dry_run=False, force=False, live_fetch=True, log=lambda m: None)
        for p in (mock.patch.object(dp, "DATA", t), mock.patch.dict(os.environ, {"PHD_REPORTS": str(self.reports)})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def run_(self, n, code=0, day=DAY):
        def fake(cmd, *a, **kw):
            Path(cmd[cmd.index("--out") + 1], f"phd_{day}.xlsx").write_text("x")
            return SimpleNamespace(returncode=code, stdout=f"119 個來源,{n} 筆開放中,36 筆近 7 天;3 秒\n", stderr="")
        self.ctx.ledger = dp.Ledger(day)
        with mock.patch.object(dp.proc, "run", side_effect=fake) as r:
            dp.step_phd(self.ctx)
        return r.call_count

    def test_once_a_day_and_a_bad_night_keeps_the_last_list(self):
        self.assertEqual((self.run_(980), self.run_(980)), (1, 0))
        self.assertEqual(json.loads((dp.DATA / "runs" / f"{DAY}.json").read_text())["steps"]["phd"]["open"], 980)
        with self.assertRaises(RuntimeError):
            self.run_(12, day="2027-01-11")
        with self.assertRaises(RuntimeError):
            self.run_(980, code=1, day="2027-01-11")
        self.assertEqual([f.name for f in self.reports.iterdir()], [f"phd_{DAY}.xlsx"])
        with mock.patch.dict(os.environ, {"PIPELINE_PHD": "0"}):
            self.assertEqual(self.run_(980, day="2027-01-12"), 0)


if __name__ == "__main__":
    unittest.main()
