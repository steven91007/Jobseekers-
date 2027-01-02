"""careers.py: company careers pages as the first source of the daily search. No network."""
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fakesheet import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
import careers as C  # noqa: E402
import daily_pipeline as dp  # noqa: E402

TODAY = C.score_jobs.today_iso()
JD = "<p>You build Python services and LLM agents with the team and ship them to our customers.</p>" * 8
GERMAN = "<p>Wir suchen dich für die Entwicklung und den Betrieb von Python Diensten mit der ganzen Abteilung.</p>" * 12
QUIET = {"log": lambda m: None}


def ashby_job(n, title="AI Engineer", location="Berlin", land="Germany", posted=TODAY, body=JD, **extra):
    return {"title": title, "jobUrl": f"https://jobs.ashbyhq.com/acme/{n}", "location": location, "publishedAt": posted + "T08:00:00Z",
            "address": {"postalAddress": {"addressCountry": land}}, "workplaceType": "Hybrid", "descriptionHtml": body, **extra}


def board(name="acme", ats="ashby", **extra):
    return {"name": name, "ats": ats, "slug": name, **extra}


def run(jobs, **kw):
    return C.search(48, companies=[board()], get=lambda url, body=None: json.dumps({"jobs": jobs}), **{**QUIET, **kw})


class Places(unittest.TestCase):
    def test_country_of(self):
        for text, code, want in [("Munich, Bavaria, Germany", "", "德國"), ("Köln", "", "德國"), ("Remote - Ireland", "", "愛爾蘭"),
                                 ("Belfast, Northern Ireland", "", "英國"), ("London", "", "英國"), ("", "NL", "荷蘭"), ("Abstatt", "de", "德國"),
                                 ("Dublin, OH", "", None), ("Cambridge, MA", "", None), ("London, Ontario", "", None), ("Paris", "fr", None),
                                 ("Berlin", "us", None), ("Sydney, New South Wales", "", "澳洲"), ("Melbourne VIC, Australia", "", "澳洲"),
                                 ("Perth", "AU", "澳洲"), ("Perth, Scotland", "", "英國"), ("Melbourne, FL", "", None), ("Europe", "", None), ("Essential Remote", "", None)]:
            with self.subTest(text=text, code=code):
                self.assertEqual(C.country_of(text, code), want)

    def test_germany_wins_among_several_locations(self):
        self.assertEqual(C.place([("London, UK", ""), ("Berlin, Germany", ""), ("New York, USA", "")]), ("德國", "Berlin"))


class Titles(unittest.TestCase):
    def test_title_ok(self):
        for title, want in [("Senior AI Engineer (m/f/d)", "core"), ("Python Backend Developer", "core"), ("KI-Ingenieur (m/w/d)", "core"),
                            ("Software Engineer", "generic"), ("Forward Deployed Engineer", "generic"), ("iOS Software Engineer", None),
                            ("Staff ML Engineer", None), ("Founding AI Engineer", None), ("Working Student AI Engineer", None),
                            ("Product Engineer @Krause Automation", None), ("AI Product Marketing", None), ("Maintenance Engineer Furnace", None)]:
            with self.subTest(title=title):
                self.assertEqual(C.title_ok(title), want)


class Search(unittest.TestCase):
    def test_a_job_keeps_the_full_jd_and_needs_no_second_fetch(self):
        r = run([ashby_job(1)])
        j = r["jobs"][0]
        self.assertEqual((j["country"], j["city"], j["mode"], j["source"], j["jd_source"], j["jd"].posted),
                         ("德國", "Berlin", "Hybrid", "careers", "original", TODAY))
        self.assertEqual(dp.source_of(j), "公司官網")

    def test_exclusions_are_counted(self):
        r = run([ashby_job(1, title="Lead AI Engineer"), ashby_job(2, posted="2020-01-01"), ashby_job(3, location="Paris", land="France"),
                 ashby_job(4, body=GERMAN), ashby_job(5, title="Software Engineer", body=JD.replace("Python", "Go")), ashby_job(6)],
                known={"jobs.ashbyhq.com/acme/6"})
        self.assertEqual(r["jobs"], [])
        self.assertEqual(r["reasons"], {"職稱": 2, "太舊": 1, "地點": 1, "德文 JD": 1, "已追蹤": 1})

    def test_cap_country_order_per_company_limit_and_cities(self):
        jobs = [ashby_job(1, title="AI Engineer", location="London", land="United Kingdom")]
        jobs += [ashby_job(10 + i, title=f"ML Engineer {w}") for i, w in enumerate(("Search", "Ads", "Voice", "Risk"))]
        jobs += [ashby_job(20, title="ML Engineer Search", location="Munich")]
        r = run(jobs)
        self.assertEqual([j["title"] for j in r["jobs"]], ["ML Engineer Search", "ML Engineer Ads", "ML Engineer Voice"])
        self.assertEqual(r["jobs"][0]["_cities"], ["Berlin", "Munich"])
        self.assertEqual(r["dropped"], 2)
        # one shared place; the UK has places of its own (2027-01-01)
        self.assertEqual([j["country"] for j in run(jobs, cap=1)["jobs"]], ["德國", "英國"])

    def test_a_broken_board_is_reported_and_the_others_still_count(self):
        def get(url, body=None):
            if "broken" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
            return json.dumps({"jobs": [ashby_job(1)]})
        r = C.search(48, companies=[board("broken"), board(), board("off", enabled=False), board("odd", ats="unknown")], get=get, **QUIET)
        self.assertEqual((len(r["jobs"]), r["boards"], len(r["errors"])), (1, 3, 2))
        self.assertIn("broken(ashby): HTTPError", r["errors"][0])

    def test_workday_stops_after_the_first_refusal(self):
        calls = []

        def get(url, body=None):
            calls.append(url)
            raise C.RateLimited("HTTP 429")
        with mock.patch.object(C, "WORKERS", 1):
            r = C.search(48, companies=[board(n, ats="workday", slug=f"{n}.wd3/Site") for n in "abc"], get=get, **QUIET)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(r["errors"]), 1)
        self.assertIn("略過 3 家", r["errors"][0])


class Platforms(unittest.TestCase):
    def one(self, ats, slug, answers):
        def get(url, body=None):
            return next(v if isinstance(v, str) else json.dumps(v) for k, v in answers if k in url)
        r = C.search(48, companies=[board("acme", ats=ats, slug=slug)], get=get, **QUIET)
        self.assertEqual(r["errors"], [])
        self.assertEqual(len(r["jobs"]), 1, r["reasons"])
        return r["jobs"][0]

    def test_greenhouse_job_on_a_company_page_gets_a_link_of_its_own(self):
        j = self.one("greenhouse", "acme", [("/jobs", {"jobs": [
            {"id": 7, "title": "AI Engineer", "absolute_url": "https://careers.acme.com/job?gh_jid=7", "location": {"name": "Berlin, Germany"},
             "first_published": TODAY + "T01:00:00-04:00", "company_name": "Acme SE", "content": JD.replace("<", "&lt;").replace(">", "&gt;")}]})])
        self.assertEqual((j["url"], j["company"]), ("https://job-boards.greenhouse.io/acme/jobs/7", "Acme SE"))
        self.assertNotIn("<p>", j["jd"])

    def test_lever(self):
        import time
        j = self.one("lever", "acme", [("lever.co", [{"text": "AI Engineer", "hostedUrl": "https://jobs.lever.co/acme/1", "country": "DE",
                     "createdAt": int(time.time() * 1000), "categories": {"location": "Remote"}, "workplaceType": "remote", "description": JD,
                     "lists": [{"text": "You bring", "content": "<li>English</li>"}]}])])
        self.assertEqual((j["country"], j["mode"]), ("德國", "Remote"))
        self.assertIn("You bring", j["jd"])

    def test_smartrecruiters_reads_the_detail(self):
        row = {"id": "5", "name": "AI Engineer", "releasedDate": TODAY, "location": {"city": "Abstatt", "country": "de", "hybrid": True}}
        j = self.one("smartrecruiters", "Acme", [
            ("/postings/5", {"postingUrl": "https://jobs.smartrecruiters.com/Acme/5-ai-engineer?x=1", "jobAd": {"sections": {"a": {"title": "Job", "text": JD}}}}),
            ("country=de", {"content": [row], "totalFound": 1}), ("country=", {"content": [], "totalFound": 0})])
        self.assertEqual((j["url"], j["city"], j["mode"]), ("https://jobs.smartrecruiters.com/Acme/5-ai-engineer", "Abstatt", "Hybrid"))

    def test_personio_reads_the_job_page(self):
        page = '<script type="application/ld+json">' + json.dumps({"@type": "JobPosting", "description": JD, "datePosted": TODAY}) + "</script>"
        j = self.one("personio", "acme.jobs.personio.com", [("search.json", [{"id": 9, "name": "AI Engineer", "offices": ["Berlin"]}]), ("/job/9", page)])
        self.assertEqual((j["url"], j["posted"]), ("https://acme.jobs.personio.com/job/9", TODAY))

    def test_workday_takes_the_country_from_the_detail(self):
        j = self.one("workday", "acme.wd3/Site", [
            ("/jobs", {"jobPostings": [{"title": "AI Engineer", "externalPath": "/job/x/AI_1", "locationsText": "2 Locations", "postedOn": "Posted Today"}]}),
            ("/job/x/AI_1", {"jobPostingInfo": {"jobDescription": JD, "location": "Abstatt", "country": {"descriptor": "Germany"}}})])
        self.assertEqual((j["url"], j["country"], j["posted"]), ("https://acme.wd3.myworkdayjobs.com/Site/job/x/AI_1", "德國", TODAY))
        self.assertEqual([C.workday_age(x) for x in ("Posted Yesterday", "Posted 6 Days Ago", "Posted 30+ Days Ago", "")], [1, 6, 30, None])

    def test_recruitee_and_workable(self):
        j = self.one("recruitee", "acme", [("offers", {"offers": [{"title": "AI Engineer", "careers_url": "https://acme.recruitee.com/o/ai", "city": "Amsterdam",
                     "country_code": "NL", "published_at": TODAY, "hybrid": True, "description": JD, "requirements": "", "company_name": "Acme"}]})])
        self.assertEqual((j["country"], j["mode"]), ("荷蘭", "Hybrid"))
        j = self.one("workable", "acme", [("widget", {"name": "Acme", "jobs": [{"title": "AI Engineer", "url": "https://apply.workable.com/j/A1",
                     "published_on": TODAY, "locations": [{"city": "Dublin", "countryCode": "IE"}], "description": JD}]})])
        self.assertEqual((j["country"], j["company"]), ("愛爾蘭", "Acme"))


class Discover(unittest.TestCase):
    def test_new_boards_are_added_once_and_edits_are_kept(self):
        with tempfile.TemporaryDirectory() as t:
            data, path = Path(t), Path(t) / "careers.json"
            (data / "jd").mkdir()
            (data / "jd" / "a.json").write_text(json.dumps({"url": "https://jobs.ashbyhq.com/parloa/1", "text":
                "https://zalando.wd3.myworkdayjobs.com/en-US/ZalandoSiteWD/job/1 https://zalando.wd3.myworkdayjobs.com/zh-tw "
                "https://jobs.lever.co/jobgether/2 https://noxtua.jobs.personio.com/job/3"}))
            new = {(c["ats"], c["slug"], c["enabled"]) for c in C.discover(path, data)}
            self.assertEqual(new, {("ashby", "parloa", True), ("workday", "zalando.wd3/ZalandoSiteWD", True), ("lever", "jobgether", False),
                                   ("personio", "noxtua.jobs.personio.com", True)})
            edited = json.loads(path.read_text(encoding="utf-8"))
            edited["companies"][0]["enabled"] = False
            path.write_text(json.dumps(edited), encoding="utf-8")
            self.assertEqual(C.discover(path, data), [])
            self.assertEqual(C.load_companies(path), edited["companies"])


class Freehire(unittest.TestCase):
    """2026-11-27: the API began to leave `url` empty and every job was dropped."""
    def job(self, source, external_id, **extra):
        return {"title": "AI Engineer", "company": "Acme", "source": source, "external_id": external_id, "url": "", "countries": ["de"],
                "public_slug": "ai-engineer-acme", "description": JD, "posted_at": TODAY, **extra}

    def test_the_link_is_built_from_the_id(self):
        for source, ident, want in [
                ("ashby", "acme:1-2", "https://jobs.ashbyhq.com/acme/1-2"), ("greenhouse", "acme:7", "https://job-boards.greenhouse.io/acme/jobs/7"),
                ("personio", "acme:9", "https://acme.jobs.personio.com/job/9"), ("linkedin", "450", "https://www.linkedin.com/jobs/view/450"),
                ("workday", "a.wd3.myworkdayjobs.com/Site:/job/x/AI_1", "https://a.wd3.myworkdayjobs.com/Site/job/x/AI_1"),
                ("indeed", "abc", "https://freehire.me/jobs/ai-engineer-acme"), ("recruitee", "acme:3", "https://freehire.me/jobs/ai-engineer-acme")]:
            with self.subTest(source=source):
                self.assertEqual(C.freehire.to_job(self.job(source, ident))["url"], want)
        self.assertIsNone(C.freehire.to_job(self.job("whatjobs-uk", "1")))
        for title in ("Finance Operations (Receivables Agent)", "Voice Artist - AI Trainer", "Working Student – Industrial AI", "Backend Java Developer"):
            self.assertIsNone(C.freehire.to_job(self.job("ashby", "acme:1", title=title)), title)
        self.assertIsNone(C.freehire.to_job({**self.job("", ""), "public_slug": ""}))

    def test_boards_extend_the_company_list(self):
        rows = [self.job("ashby", "voize:1", company="voize"), self.job("personio", "hades:2"), self.job("linkedin", "3"),
                self.job("workday", "z.wd3.myworkdayjobs.com/Ext:/job/1"), self.job("ashby", "chef:1", title="Chef")]
        got = C.freehire.boards(getter=lambda p: {"data": rows})
        self.assertEqual(set(got), {("ashby", "voize"), ("personio", "hades.jobs.personio.com"), ("workday", "z.wd3/Ext")})
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(len(C.discover(Path(t) / "careers.json", Path(t), got)), 3)
            self.assertEqual(C.discover(Path(t) / "careers.json", Path(t), got), [])


class PipelineOrder(unittest.TestCase):
    def search_step(self, env):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fixture = Path(tmp.name) / "jobs.json"
        fixture.write_text(json.dumps({"jobs": [
            {"company": "Acme", "title": "AI Engineer", "url": "https://www.arbeitnow.com/jobs/acme", "city": "Berlin", "country": "德國"},
            {"company": "Zed", "title": "ML Engineer", "url": "https://zed.io/1", "indeed_url": "https://de.indeed.com/viewjob?jk=1", "city": "Bonn", "country": "德國"}]}))
        step, sent = {}, []  # sent: what reached the Sheet
        sheet = SimpleNamespace(known_keys=lambda: set(),
                                update=lambda a, rows: (sent.extend(rows), {"added": [{"url": r["url"]} for r in rows]})[1])
        ledger = SimpleNamespace(step=lambda name: step, save=lambda: None)
        ctx = SimpleNamespace(day="2026-12-25", force=False, dry_run=True, live_fetch=True, fixture_jobs=str(fixture), log=lambda m: None,
                              ledger=ledger, sheet=sheet, failures=[], cost=0.0)
        found = {"jobs": run([ashby_job(1)])["jobs"], "errors": ["x: HTTP 404"], "boards": 1, "listed": 1}
        found["jobs"][0]["company"] = "Acme"
        with mock.patch.dict(os.environ, {"PIPELINE_INDEED": "0", "PIPELINE_BIGCO": "0", **env}), mock.patch.object(dp, "DATA", Path(tmp.name)), mock.patch.object(dp, "step_notion"), \
                mock.patch.object(dp, "all_ledgers", return_value=[]), mock.patch.object(dp.german_gate, "excluded_keys", return_value=set()), \
                mock.patch.object(dp.freehire, "search", return_value={"jobs": [], "errors": []}), \
                mock.patch.object(dp.careers, "search", return_value=found) as search:
            dp.step_search(ctx)
            known = (Path(tmp.name) / "runs" / "2026-12-25.known_urls.txt").read_text(encoding="utf-8")
        return search, [r["url"] for r in sent], step, ctx, known

    def test_big_companies_reach_the_sheet_once_and_are_remembered(self):
        big = {"company": "SAP", "title": "AI Engineer Cloud", "url": "https://sap.io/1", "city": "Dublin", "country": "愛爾蘭", "jd": JD,
               "source": "freehire", "_big": "sap|ai engineer cloud"}
        with mock.patch.object(dp.bigco, "search", return_value={"jobs": [big], "errors": ["A: HTTP 429"], "raw": 9}) as search, \
                mock.patch.object(dp.bigco, "remember") as remember, mock.patch.object(dp.indeed, "tracked", return_value={"x"}):
            _, urls, step, ctx, _ = self.search_step({"PIPELINE_CAREERS": "0", "PIPELINE_BIGCO": ""})
        self.assertIn("https://sap.io/1", urls)
        self.assertEqual(search.call_args.args[1], {"x"})
        self.assertIn("zed.io/1", search.call_args.args[0])  # what today's other sources brought is known too
        self.assertIn(big, remember.call_args.args[0])
        self.assertEqual((step["bigco"]["raw"], ctx.failures[-1]["step"]), (9, "大公司來源"))

    def test_the_careers_page_wins_over_a_board_copy(self):
        _, urls, step, ctx, known = self.search_step({"PIPELINE_CAREERS": ""})  # on unless switched off
        self.assertEqual(urls, ["https://jobs.ashbyhq.com/acme/1", "https://zed.io/1"])
        self.assertEqual(step["by_source"], {"公司官網": 1, "Arbeitnow": 1, "Indeed": 1})
        self.assertEqual(ctx.failures[0]["step"], "公司官網來源")
        self.assertIn("jobs.ashbyhq.com/acme/1", known)

    def test_the_switch_turns_it_off(self):
        search, urls, _, _, _ = self.search_step({"PIPELINE_CAREERS": "0"})
        search.assert_not_called()
        self.assertEqual(urls, ["https://www.arbeitnow.com/jobs/acme", "https://zed.io/1"])

    def test_the_agent_is_told_the_order(self):
        p = dp.search_prompt(48, "known.txt")
        self.assertLess(p.index("1) company careers pages"), p.index("2) every other source"))


if __name__ == "__main__":
    unittest.main()
