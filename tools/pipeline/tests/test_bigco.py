"""bigco.py: large employers asked for by name; no network."""
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / ".claude/skills/daily-job-tracker/scripts"))
import bigco as B  # noqa: E402

TODAY = dt.date.today().isoformat()


def raw(n, land="de", city="Berlin", source="workday", title=None, board="acme.wd3.myworkdayjobs.com/Site"):
    return {"title": title or f"AI Engineer {'abcdefghijklmnop'[n]}", "company": "Acme AG", "source": source, "external_id": f"{board}:/job/{land}{n}{source}",
            "public_slug": f"p{land}{n}{source}", "countries": [land], "cities": [city], "description": "Python " * 100, "posted_at": TODAY}


class Search(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (mock.patch.object(B.score_jobs, "DATA", Path(tmp.name)), mock.patch.object(B, "GAP", 0)):
            p.start()
            self.addCleanup(p.stop)

    def run_(self, by_slug, companies, **kw):
        calls = []

        def get(params):
            calls.append(params)
            data = by_slug[params["company_slug"]]
            if isinstance(data, Exception):
                raise data
            return {"data": data[params["offset"]:params["offset"] + params["limit"]], "meta": {"total": len(data)}}
        return B.search(companies=companies, getter=get, log=lambda m: None, **kw), calls

    def test_each_company_is_asked_by_name_and_read_to_the_last_page(self):
        r, calls = self.run_({"acme": [raw(0, title="Recruiter")] * 50 + [raw(1)]}, {"Acme": "acme"})
        self.assertEqual([c["offset"] for c in calls], [0, 50])
        self.assertEqual([(j["company"], j["title"]) for j in r["jobs"]], [("Acme", "AI Engineer b")])

    def test_the_uk_and_ireland_have_places_germany_cannot_take(self):
        by = {f"d{i}": [raw(0)] for i in range(20)} | {f"u{i}": [raw(0, "gb", "London")] for i in range(9)} | {"i": [raw(0, "ie", "Dublin")]}
        r, _ = self.run_(by, {s.upper(): s for s in by})
        got = {c: sum(j["country"] == c for j in r["jobs"]) for c in B.PLACES}
        self.assertEqual(got, {"德國": 8, "英國": 8, "愛爾蘭": 1, "荷蘭": 0})
        self.assertEqual(r["dropped"], 13)

    def test_one_company_cannot_fill_the_day(self):
        r, _ = self.run_({"a": [raw(n) for n in range(9)], "b": [raw(0)]}, {"A": "a", "B": "b"})
        self.assertEqual([j["company"] for j in r["jobs"]].count("A"), B.PER_COMPANY)
        self.assertEqual({j["company"] for j in r["jobs"][:2]}, {"A", "B"})

    def test_siemens_and_sap_come_before_the_others(self):
        by = {f"d{i}": [raw(0)] for i in range(9)} | {"siemens": [{**raw(n), "posted_at": "2026-12-01"} for n in range(4)]}
        r, _ = self.run_(by, {**{f"D{i}": f"d{i}" for i in range(9)}, "Siemens": "siemens"})
        self.assertEqual([j["company"] for j in r["jobs"]].count("Siemens"), B.PER_COMPANY)
        self.assertEqual(len(r["jobs"]), B.PLACES["德國"])

    def test_one_job_on_two_boards_is_one_and_links_the_company(self):
        for order in ([raw(0, source="indeed"), raw(0)], [raw(0), raw(0, source="indeed")]):
            r, _ = self.run_({"a": order}, {"A": "a"})
            self.assertEqual([j["url"] for j in r["jobs"]], ["https://acme.wd3.myworkdayjobs.com/Site/job/de0workday"])

    def test_the_occupation_eures_adds_does_not_make_a_second_job(self):
        t = "Senior DevOps Engineer (f/m/d)"
        r, _ = self.run_({"a": [raw(0, title=t + " (Informatikkaufmann/-frau)", source="eures"), raw(1, title=t, source="arbeitsagentur")]}, {"A": "a"})
        self.assertEqual([j["title"] for j in r["jobs"]], [t])

    def test_known_tracked_and_scored_jobs_do_not_come_again(self):
        by, co = {"a": [raw(0), raw(1), raw(2)]}, {"A": "a"}
        jobs = self.run_(by, co)[0]["jobs"]
        B.remember(jobs[:1])
        r, _ = self.run_(by, co, known={B.score_jobs.url_key(jobs[1]["url"])}, tracked={B.indeed.key(jobs[2])})
        self.assertEqual(r["jobs"], [])

    def test_a_refusal_is_one_line_and_the_others_go_on(self):
        r, _ = self.run_({"a": OSError("HTTP 429"), "b": [raw(0)], "c": OSError("HTTP 429")}, {"A": "a", "B": "b", "C": "c"})
        self.assertEqual((len(r["jobs"]), len(r["errors"])), (1, 1))
        self.assertIn("A、C", r["errors"][0])

    def test_no_slug_is_listed_twice(self):
        slugs = " ".join(B.COMPANIES.values()).split()
        self.assertEqual(len(slugs), len(set(slugs)))
        self.assertTrue({"siemens", "sap"} <= set(slugs))


if __name__ == "__main__":
    unittest.main()
