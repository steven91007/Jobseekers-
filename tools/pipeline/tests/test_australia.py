"""Australia in the daily search (candidate, 2026-12-25): its own places, and the need for sponsorship. No network."""
import json
import sys
import unittest

from fakesheet import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
import careers as C  # noqa: E402
import daily_pipeline as dp  # noqa: E402
import eligibility_gate as eg  # noqa: E402
import freehire as F  # noqa: E402

TODAY = C.score_jobs.today_iso()
JD = "You build Python services and LLM agents with the team and ship them to our customers. " * 8


def job(n, country, company=None):
    return {"company": company or f"Acme {n}", "title": "AI Engineer", "city": "X", "country": country, "posted": TODAY, "url": f"https://a.io/{n}"}


class Places(unittest.TestCase):
    def test_a_full_german_day_leaves_room_for_australia(self):
        jobs = [job(n, "德國") for n in range(30)] + [job(n, "澳洲") for n in range(30, 40)]
        kept, dropped = C.pick(jobs, 25)
        self.assertEqual([sum(j["country"] == c for j in kept) for c in ("德國", "澳洲")], [25, 5])
        self.assertEqual((dropped, kept[0]["country"]), (10, "德國"))

    def test_a_company_over_its_limit_uses_up_no_place(self):
        jobs = [{**job(n, "澳洲", "Big"), "title": f"AI Engineer {'abcdefgh'[n]}"} for n in range(8)] + [job(n, "澳洲") for n in (8, 9)]
        self.assertEqual([j["company"] for j in C.pick(jobs, 25)[0]].count("Big"), C.PER_COMPANY)
        self.assertEqual(len(C.pick(jobs, 25)[0]), 5)

    def test_freehire_asks_for_australia(self):
        def get(params):
            c, = params.get("countries", ["ae"])
            n = {"de": 30, "au": 9}.get(c, 0) if params["q"] == F.QUERIES[0] else 0
            return {"data": [{"title": "AI Engineer", "company": "Acme", "url": f"https://a.io/{c}/{i}", "countries": [c],
                              "description": JD, "posted_at": TODAY} for i in range(n)]}
        r = F.search(48, getter=get, log=lambda m: None, cap=25)
        self.assertEqual((r["by_country"]["澳洲"], len(r["jobs"]), r["dropped"]), (9, 30, 9))
        self.assertEqual(sum(j["country"] == "澳洲" for j in r["jobs"]), 5)

    def test_a_job_in_several_countries_names_the_city_of_ours(self):
        raw = {"title": "AI Engineer", "company": "Acme", "url": "https://a.io/1", "description": JD, "countries": ["us", "au"]}
        for cities, want in [(["San Francisco", "Sydney"], "Sydney"), (["San Francisco"], "")]:
            self.assertEqual((F.to_job({**raw, "cities": cities})["city"], F.to_job({**raw, "cities": cities})["country"]), (want, "澳洲"))
        self.assertEqual(F.to_job({**raw, "countries": ["au"], "cities": ["Macquarie Park"]})["city"], "Macquarie Park")

    def test_one_job_in_two_australian_cities_is_one_row(self):
        a, b = ({**job(n, "澳洲", "Acme"), "title": f"AI Engineer {c}", "city": c} for n, c in enumerate(("Sydney", "Melbourne")))
        self.assertEqual(len(dp.consolidate([a, b])[0]), 1)

    def test_the_agent_and_the_scorer_know_australia(self):
        self.assertIn("|澳洲", dp.search_prompt(48, "known.txt"))
        self.assertIn("Australia is in scope", C.score_jobs.CANDIDATE_FACTS)


class Visa(unittest.TestCase):
    def test_verdicts(self):
        for text, country, want in [
                ("We build agents.", "澳洲", "none"),
                ("You must have full working rights in Australia.", "澳洲", "unverified"),
                ("You must have full and unrestricted work rights.", "澳洲", "unverified"),
                ("You must have full working rights in Australia. Visa sponsorship is available for senior hires.", "澳洲", "unverified"),
                ("We are unable to offer visa sponsorship for this role.", "澳洲", "fail"),
                ("You must be an Australian citizen, permanent resident or hold a valid work visa.", "澳洲", "unverified"),
                ("You must be an Australian citizen or able to obtain a work visa.", "澳洲", "none"),
                ("We welcome Australian citizens, permanent residents or people on a work visa.", "澳洲", "none"),
                ("You must be an Australian citizen.", "Australia", "fail"),
                ("Applicants must hold an NV1 clearance.", "澳洲", "fail"),
                ("Visa sponsorship is available for this role.", "澳洲", "pass"),
                ("We are unable to offer visa sponsorship for this role.", "英國", "fail"),
                ("We are unable to offer visa sponsorship for this role.", "德國", "none")]:
            with self.subTest(text=text, country=country):
                self.assertEqual(eg.check(text, country)["verdict"], want)

    def test_the_reason_quotes_the_demand(self):
        line = eg.reason(eg.check("We build agents. You must have full working rights in Australia.", "澳洲"))
        self.assertTrue(line.startswith("⚠️"))
        self.assertIn("full working rights in Australia", line)
        self.assertIsNone(eg.reason(eg.check("We build agents.", "澳洲")))
        self.assertTrue(eg.reason(eg.check("We cannot sponsor visas.", "澳洲")).startswith("⛔"))

    def test_the_cover_letter_knows_australia(self):
        sys.path.insert(0, str(SCRIPTS.parents[1] / "cover-letter" / "scripts"))
        import build_letter
        self.assertEqual(build_letter.VISA["Australia"], "I will need visa sponsorship.")
        self.assertIn("Australia", build_letter.NO_DATE)
        line = "I am currently living in Taiwan, am relocating to Germany, and can start on March 1st, 2027. I do not"
        self.assertEqual(build_letter.MOVE_DATE_RE.sub("X", line), "I am currently living in TaiwanX. I do not")


if __name__ == "__main__":
    unittest.main()
