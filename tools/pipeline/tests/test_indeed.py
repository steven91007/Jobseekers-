"""indeed.py: Indeed's official connector as the second source of the daily search. No network, no model."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fakesheet import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
import daily_pipeline as dp  # noqa: E402
import indeed as I  # noqa: E402

DAY = I.dt.date.fromisoformat(I.score_jobs.today_iso())
JD = "You build Python services and LLM agents with the team and ship them to our customers.\n" * 8
GERMAN = "Wir suchen dich für die Entwicklung und den Betrieb von Python Diensten mit der ganzen Abteilung.\n" * 12
DUTCH = "Wij zoeken een engineer voor het team en onze klanten van de afdeling, jij bouwt ook het platform naar wens.\n" * 8


def long_date(d):
    return f"{d:%B} {d.day}, {d.year}"


def listing(n, title="AI Engineer", company=None, place="Berlin", posted=DAY):
    return (f"**Job Title:** {title}\n        **Job Id:** JOBSEARCH_{n}\n        **Company:** {company or f'Acme {n}'}\n"
            f"        **Location:** {place}\n        **Posted on:** {long_date(posted)}\n        **Job Type:** Full-time\n"
            f"        **Compensation:** N/A\n        **View Job URL:** https://to.indeed.com/link{n}\n\n")


def detail(n, body=JD):
    return f"### X\n        **View Job URL:** https://to.indeed.com/d{n}\n        **Job Id:** JOBSEARCH_{n}\n        **Compensation:** None\n\n        {body}"


def stream(listings, bodies, country="DE", cost=0.1, error=None):
    """What `claude -p --output-format stream-json` prints: one search, then the details of `bodies` = {n: JD}."""
    calls = [("s", I.SEARCH, {"search": "AI Engineer", "location": "Germany", "country_code": country}, error or "".join(listings))]
    calls += [(f"d{n}", I.DETAILS, {"job_id": f"JOBSEARCH_{n}"}, detail(n, body)) for n, body in bodies.items()]
    lines = ["not json", json.dumps({"type": "system", "subtype": "init"})]
    for i, name, args, text in calls:
        lines.append(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": args}]}}))
        lines.append(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": i, "is_error": bool(error), "content": text if error else json.dumps({"result": text})}]}}))
    return "\n".join(lines + [json.dumps({"type": "result", "result": "DONE, I found Invented GmbH", "total_cost_usd": cost})])


LIMITED = json.dumps({"type": "user", "message": {"content": [{"type": "text", "text": "claude.ai Indeed (-32429)"}]}})
EMPTY = stream([listing(99, "Baker")], {})


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        patch = mock.patch.object(I.score_jobs, "DATA", self.data)
        patch.start()
        self.addCleanup(patch.stop)

    def search(self, *streams, **kw):
        """search() with the given sessions in order; the remaining sessions find nothing of interest."""
        left, self.slept, self.ran = list(streams), [], []

        def runner(name, queries, since):
            self.ran.append(name)
            s = left.pop(0) if left else EMPTY
            if isinstance(s, Exception):
                raise s
            return s
        return I.search(48, runner=runner, log=lambda m: None, sleep=self.slept.append, **kw)


class Search(Base):
    def test_a_job_comes_from_the_raw_answers(self):
        r = self.search(stream([listing(1, place="DUBLIN 2, County Dublin")], {1: JD}, "IE"))
        j, = r["jobs"]
        self.assertEqual((j["company"], j["title"], j["city"], j["country"], j["mode"], j["posted"], j["source"], j["jd_source"]),
                         ("Acme 1", "AI Engineer", "Dublin", "愛爾蘭", "未註明", DAY.isoformat(), "indeed", "original"))
        self.assertEqual((j["url"], j["indeed_url"], j["jd"].posted), ("https://to.indeed.com/link1",) * 2 + (DAY.isoformat(),))
        self.assertTrue(j["jd"].startswith("You build Python"))
        self.assertNotIn("Job Id", j["jd"])
        self.assertAlmostEqual(r["cost"], 0.5)
        self.assertEqual((r["errors"], self.ran), ([], ["de1", "de2", "other", "au", "ae"]))

    def test_home_office_is_remote(self):
        j, = self.search(stream([listing(1, place="Home Office")], {1: JD}))["jobs"]
        self.assertEqual((j["mode"], j["city"]), ("Remote", ""))

    def test_what_is_dropped_and_why(self):
        old = DAY - I.dt.timedelta(days=9)
        r = self.search(stream([listing(1, "Lead AI Engineer"), listing(2, posted=old), listing(3), listing(4), listing(5), listing(6),
                                listing(7, "Software Engineer")],
                               {4: GERMAN, 5: DUTCH, 6: JD + "Je spreekt vloeiend Nederlands en Engels\n", 7: JD.replace("Python", "Java")}))
        self.assertEqual(r["jobs"], [])
        self.assertEqual(r["reasons"], {"職稱": 3, "太舊": 1, "沒有讀到 JD": 1, "德文 JD": 1, "需要荷蘭語": 2})  # 職稱: + the Baker

    def test_dutch_as_a_plus_stays(self):
        self.assertFalse(I.needs_dutch(JD + "Fluent Dutch is a plus.\nExcellent English."))
        self.assertTrue(I.needs_dutch(JD + "Fluent in Dutch and English."))

    def test_the_same_job_from_two_searches_keeps_the_one_with_its_jd(self):
        r = self.search(stream([listing(1, company="Acme")], {}), stream([listing(2, "AI Engineer (m/w/d)", company="ACME")], {2: JD}))
        self.assertEqual([j["url"] for j in r["jobs"]], ["https://to.indeed.com/link2"])

    def test_tracked_and_already_scored_jobs_are_dropped(self):
        I.remember([{"company": "Acme 1", "title": "AI Engineer"}])  # its link is another one today
        r = self.search(stream([listing(1), listing(2), listing(3)], {1: JD, 2: JD, 3: JD}),
                        known={I.key({"company": "Acme 2", "title": "AI Engineer"})})
        self.assertEqual([j["company"] for j in r["jobs"]], ["Acme 3"])
        self.assertEqual(r["reasons"]["已追蹤"], 2)

    def test_the_memory_forgets_old_jobs(self):
        I.save("indeed_seen.json", {"ct:old|x": "2020-01-01"})
        I.remember([{"company": "New", "title": "AI Engineer"}])
        self.assertEqual(list(I.load_seen()), ["ct:new|aiengineer"])


class Limits(Base):
    def test_sessions_run_one_after_another_with_a_pause(self):
        self.search()
        self.assertEqual(len(self.slept), 4)
        self.assertEqual((I.next_minute(120), I.next_minute(179)), (61, 2))

    def test_a_refused_session_is_tried_again_the_next_minute(self):
        r = self.search(LIMITED, LIMITED, stream([listing(1)], {1: JD}))
        self.assertEqual((len(r["jobs"]), r["errors"]), (1, []))
        self.assertEqual((self.ran, len(self.slept)), (["de1"] * 3 + ["de2", "other", "au", "ae"], 6))
        self.assertTrue(all(1 <= s <= 61 for s in self.slept))

    def test_a_session_that_is_always_refused_ends_the_search(self):
        r = self.search(stream([listing(1)], {1: JD}), *[LIMITED] * 9)
        self.assertEqual(self.ran, ["de1"] + ["de2"] * I.TRIES)
        self.assertEqual(len(r["jobs"]), 1)  # what was found before stays
        self.assertEqual(r["errors"], ["Indeed 的呼叫額度一直是滿的,這次沒有搜尋:de2、other、au、ae"])

    def test_a_job_text_cannot_fake_a_refusal(self):
        r = self.search(stream([listing(1)], {1: JD + "Handle errors such as rate limit exceeded.\n"}))
        self.assertEqual((len(r["jobs"]), len(self.ran)), (1, 5))
        self.assertFalse(I.parse(stream([listing(1)], {1: JD + "rate limit exceeded"}))["refused"])

    def test_failures_are_lines_and_the_other_sessions_count(self):
        r = self.search(subprocess.TimeoutExpired("claude", 1), json.dumps({"type": "result", "total_cost_usd": 0.1}),
                        stream([listing(1)], {1: JD}))
        self.assertEqual(len(r["jobs"]), 1)
        self.assertIn("超過", r["errors"][0])
        self.assertIn("連接器沒有被呼叫", r["errors"][1])

    def test_a_changed_answer_format_is_reported(self):
        self.assertIn("讀不到任何職缺", self.search(stream(["{}"], {}))["errors"][0])

    def test_the_headless_call_has_only_the_two_read_tools(self):
        with mock.patch.object(I.proc, "run", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")) as run, \
                mock.patch.dict(os.environ, {"CLAUDECODE": "1"}):
            I.run_session("de1", I.GROUPS["de1"], "2026-12-23")
        cmd = run.call_args[0][0]
        self.assertIn(f"--allowedTools=ToolSearch,{I.SEARCH},{I.DETAILS}", cmd)
        self.assertTrue(any("get_resume" in c for c in cmd if c.startswith("--disallowedTools")))
        self.assertNotIn("CLAUDECODE", run.call_args[1]["env"])
        self.assertEqual({len(q) for g in I.GROUPS.values() for q in g}, {3})


class Daily(Base):
    FOUND = {"errors": ["de2: 超過 300 秒"], "listed": 3, "dropped": 0, "reasons": {}, "cost": 0.5}

    def step(self, env, agent_jobs=(), fail=False):
        fixture = self.data / "jobs.json"
        fixture.write_text(json.dumps({"jobs": list(agent_jobs)}))
        step, self.sent = {}, []

        def update(action, rows):
            if fail:
                raise RuntimeError("Sheet down")
            self.sent += rows
            return {"added": [{"url": r["url"]} for r in rows]}
        sheet = SimpleNamespace(known_keys=lambda: set(), read=lambda a, **k: {"rows": [{"company": "Old", "title": "ML Engineer"}]}, update=update)
        self.ctx = SimpleNamespace(day=DAY.isoformat(), force=False, dry_run=True, live_fetch=True, fixture_jobs=str(fixture), log=lambda m: None,
                                   ledger=SimpleNamespace(step=lambda n: step, save=lambda: None), sheet=sheet, failures=[], cost=0.0)
        jobs = self.search(stream([listing(1, company="Zed GmbH")], {1: JD}))["jobs"]
        with mock.patch.dict(os.environ, {"PIPELINE_CAREERS": "0", "PIPELINE_FREEHIRE": "0", "PIPELINE_BIGCO": "0", **env}), mock.patch.object(dp, "DATA", self.data), \
                mock.patch.object(dp, "step_notion"), mock.patch.object(dp, "all_ledgers", return_value=[]), \
                mock.patch.object(dp.german_gate, "excluded_keys", return_value=set()), \
                mock.patch.object(dp.indeed, "search", return_value={"jobs": jobs, **self.FOUND}) as search:
            try:
                dp.step_search(self.ctx)
            finally:
                self.called = search
        return step

    def test_the_daily_search_includes_indeed(self):
        step = self.step({"PIPELINE_INDEED": ""})  # on unless switched off
        self.assertEqual([r["url"] for r in self.sent], ["https://to.indeed.com/link1"])
        self.assertEqual((step["by_source"], step["indeed"]["listed"], self.ctx.cost), ({"Indeed": 1}, 3, 0.5))
        self.assertEqual(self.ctx.failures[0]["step"], "Indeed 來源")
        self.assertEqual(self.called.call_args[0][1], {"ct:old|mlengineer"})  # the Sheet's jobs are known by name
        self.assertEqual(list(I.load_seen()), ["ct:zedgmbh|aiengineer"])

    def test_once_a_week(self):
        day = lambda n: f"2026-12-{n:02d}"  # noqa: E731
        self.assertTrue(I.due(day(1)))
        I.ran(day(1), 144)
        self.assertEqual([n for n in range(1, 10) if I.due(day(n))], [8, 9])

    def test_a_refused_search_is_tried_again_for_three_days(self):
        day = lambda n: f"2026-12-{n:02d}"  # noqa: E731
        for n in (1, 2, 3):
            self.assertTrue(I.due(day(n)))
            I.ran(day(n), 0)
        self.assertEqual([n for n in range(3, 10) if I.due(day(n))], [8, 9])
        I.ran(day(8), 0)
        I.ran(day(8), 5)
        I.ran(day(8), 0)  # a second run on one day does not undo the first
        self.assertFalse(I.due(day(9)))

    def test_the_daily_run_searches_only_when_due(self):
        I.ran(DAY.isoformat(), 9)
        self.assertNotIn("listed", self.step({"PIPELINE_INDEED": ""})["indeed"])
        self.assertIn("listed", self.step({"PIPELINE_INDEED": "daily"})["indeed"])

    def test_the_switch_turns_it_off(self):
        self.step({"PIPELINE_INDEED": "0"})
        self.called.assert_not_called()
        self.assertEqual(self.sent, [])

    def test_a_page_that_opens_replaces_the_indeed_link(self):
        job = {"company": "Zed", "title": "AI Engineer", "city": "Berlin", "country": "德國"}
        self.step({"PIPELINE_INDEED": ""}, [{**job, "url": "https://www.linkedin.com/jobs/view/1"}, {**job, "url": "https://zed.io/jobs/1"}])
        self.assertEqual([r["url"] for r in self.sent], ["https://zed.io/jobs/1"])

    def test_a_failed_sheet_write_brings_the_job_again(self):
        with self.assertRaises(RuntimeError):
            self.step({"PIPELINE_INDEED": ""}, fail=True)
        self.assertEqual(I.load_seen(), {})

    def test_the_agent_leaves_indeed_alone(self):
        self.assertIn("Do not search Indeed", dp.search_prompt(48, "known.txt"))


class NeverOpened(Base):
    URL = "https://to.indeed.com/link1"

    def test_the_jd_is_read_from_the_archive(self):
        with mock.patch.object(I.score_jobs.urllib.request, "urlopen", side_effect=AssertionError("fetched")):
            page = I.score_jobs.fetch_jd(self.URL)
            self.assertEqual((page, page.status), ("", "unreachable"))
            I.score_jobs.save_jd(self.URL, JD, "original", posted="2026-12-24")
            page = I.score_jobs.fetch_jd(self.URL)
            self.assertEqual((page, page.status, page.posted), (JD, "ok", "2026-12-24"))
            self.assertIsNone(dp.closed_reason({"url": self.URL}))

    def test_only_indeed_hosts(self):
        self.assertTrue(all(map(I.score_jobs.is_indeed, ["https://de.indeed.com/viewjob?jk=1", "https://indeed.com", self.URL])))
        self.assertFalse(any(map(I.score_jobs.is_indeed, ["https://acme.com/?from=indeed.com", "https://notindeed.com/x", "", None])))

    def test_the_cv_run_gets_the_archived_jd(self):
        job = {"url": self.URL, "company": "Acme", "title": "AI Engineer"}
        self.assertNotIn("archived in", dp.cv_prompt(job, "r1"))
        I.score_jobs.save_jd(self.URL, JD, "original")
        self.assertIn(str(I.score_jobs.jd_path(self.URL)), dp.cv_prompt(job, "r1"))


class Command(Base):
    """查 Indeed: the list, then --write."""

    def write(self, numbers, live=True, results=None):
        jobs = self.search(stream([listing(1), listing(2)], {1: JD, 2: JD}))["jobs"]
        I.save("indeed_last.json", {"jobs": jobs})
        results = results or [{"score": 8, "reasons": ["fit"], "type": "AI Engineer"}] * 2
        sheet = mock.Mock()
        sheet.update.side_effect = lambda a, rows: {"added": [{"url": r["url"]} for r in rows]}
        out = io.StringIO()
        with mock.patch.object(I.score_jobs, "score_jobs", side_effect=lambda jobs, **k: results[:len(jobs)]) as score, \
                mock.patch.object(dp, "Sheet", return_value=sheet), contextlib.redirect_stdout(out):
            code = I.main(["--write", numbers] + (["--live"] if live else []))
        return code, sheet, score, out.getvalue()

    def test_only_the_chosen_job_is_written(self):
        code, sheet, score, out = self.write("2")
        self.assertEqual(code, 0)
        self.assertEqual([r["company"] for r in sheet.update.call_args[1]["rows"]], ["Acme 2"])
        self.assertEqual(score.call_args[0][0][0]["jd"].posted, DAY.isoformat())
        self.assertTrue(score.call_args[1]["exclude_german"])
        self.assertIn("已寫入:8 分 · Acme 2", out)

    def test_without_live_nothing_is_written_or_scored(self):
        code, sheet, score, _ = self.write("all", live=False)
        self.assertEqual(code, 0)
        sheet.update.assert_not_called()
        score.assert_not_called()

    def test_a_number_that_is_not_in_the_list(self):
        for bad in ("3", "0", "x"):
            code, sheet, _, _ = self.write(bad)
            self.assertEqual(code, 2)
            sheet.update.assert_not_called()

    def test_german_and_unscored_jobs_are_not_written(self):
        code, sheet, _, out = self.write("all", results=[{"excluded": "german", "german": {"quote": "Fließend Deutsch"}}, {"error": "timeout"}])
        sheet.update.assert_not_called()
        self.assertIn("Fließend Deutsch", out)
        self.assertEqual(list(I.load_seen()), ["ct:acme1|aiengineer"])  # the unscored one may come again


if __name__ == "__main__":
    unittest.main()
