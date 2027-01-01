"""Abu Dhabi and Dubai in the daily search (candidate, 2027-01-01): those cities only, each its own places, visa and language rules. No network."""
import sys
import unittest

from fakesheet import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
import careers as C  # noqa: E402
import daily_pipeline as dp  # noqa: E402
import eligibility_gate as eg  # noqa: E402
import freehire as F  # noqa: E402
import indeed as I  # noqa: E402

TODAY = C.score_jobs.today_iso()
JD = "You build Python services and LLM agents with the team and ship them to our customers. " * 8
RAW = {"title": "AI Engineer", "company": "Acme", "url": "https://a.io/1", "description": JD, "countries": ["ae"], "posted_at": TODAY}


class Places(unittest.TestCase):
    def test_only_the_two_cities_count(self):
        for text, code, want in [("Abu Dhabi, United Arab Emirates", "", "阿聯酋"), ("Abu Dhabi", "ae", "阿聯酋"), ("Yas Island", "AE", "阿聯酋"),
                                 ("Dubai or Abu Dhabi", "ae", "阿聯酋"), ("Dubai, United Arab Emirates", "", "阿聯酋"), ("Dubai", "ae", "阿聯酋"), ("Sharjah", "ae", None),
                                 ("United Arab Emirates", "ae", None), ("London / Abu Dhabi", "", "英國"), ("Abu Dhabi", "in", None)]:
            with self.subTest(text=text, code=code):
                self.assertEqual(C.country_of(text, code), want)

    def test_freehire_jobs(self):
        for extra, want in [({"cities": ["Abu Dhabi"]}, ("阿聯酋", "Abu Dhabi")), ({"cities": ["Dubai", "Abu Dhabi"]}, ("阿聯酋", "Abu Dhabi")),
                            ({"location": "Abu Dhabi Emirate, United Arab Emirates"}, ("阿聯酋", "Abu Dhabi")),
                            ({"cities": ["Dubai"]}, ("阿聯酋", "Dubai")), ({"cities": ["Business Bay"]}, ("阿聯酋", "Dubai")),
                            ({"cities": ["Abu Dhabi", "Berlin"], "countries": ["ae", "de"]}, ("德國", "Berlin")),
                            ({"cities": ["Sharjah", "London"], "countries": ["ae", "gb"]}, ("英國", "London"))]:
            with self.subTest(extra=extra):
                j = F.to_job({**RAW, **extra})
                self.assertEqual((j["country"], j["city"]), want)
        for extra in ({"cities": ["Sharjah"]}, {"location": "United Arab Emirates"}):
            self.assertIsNone(F.to_job({**RAW, **extra}))

    def test_freehire_asks_by_city_and_keeps_five_places_each(self):
        asked = []

        def get(params):
            asked.append(params)
            c = params.get("countries") or params["cities"]
            c = c[0]
            n = {"de": 30, "Abu Dhabi": 9, "Dubai": 20}.get(c, 0) if params["q"] == F.QUERIES[0] else 0
            return {"data": [{**RAW, "url": f"https://a.io/{c}/{i}", "countries": [c if len(c) == 2 else "ae"],
                              "cities": ["Berlin" if len(c) == 2 else c]}
                             for i in range(n)]}
        r = F.search(48, getter=get, log=lambda m: None, cap=25)
        self.assertEqual([sum(j["city"] == c for j in r["jobs"]) for c in ("Berlin", "Abu Dhabi", "Dubai")], [25, 5, 5])
        self.assertFalse([p for p in asked if "cities" in p and "countries" in p])  # the API joins the two with OR

    def test_indeed_drops_the_other_towns(self):
        for place, want in [("Abu Dhabi", "阿聯酋"), ("Dubai", "阿聯酋"), ("Sharjah", None), ("Remote", None)]:
            self.assertEqual(I.country_of({"location": place, "cc": "ae"}), want)
        self.assertEqual(I.country_of({"location": "Kleinkleckersdorf", "cc": "de"}), "德國")

    def test_the_agent_the_scorer_and_the_letter_know_it(self):
        sys.path.insert(0, str(SCRIPTS.parents[1] / "cover-letter" / "scripts"))
        import build_letter
        self.assertIn("|阿聯酋", dp.search_prompt(48, "known.txt"))
        self.assertIn("Abu Dhabi and Dubai (United Arab Emirates) are in scope", C.score_jobs.CANDIDATE_FACTS)
        self.assertEqual(build_letter.VISA["the United Arab Emirates"], "")  # nothing the candidate has not confirmed
        self.assertIn("the United Arab Emirates", build_letter.NO_DATE)


class Rules(unittest.TestCase):
    def test_verdicts(self):
        for text, want in [
                ("We build agents.", "unverified"),
                ("This role is open to UAE Nationals only.", "fail"),
                ("Only Emirati nationals will be considered.", "fail"),
                ("Priority is given to UAE nationals.", "unverified"),
                ("The role is open to UAE nationals and expats.", "unverified"),
                ("Fluency in English and Arabic is required.", "fail"),
                ("Arabic speaker required.", "fail"),
                ("Fluent in Arabic and English.", "fail"),
                ("Fluent English is required; Arabic is a plus.", "unverified"),
                ("Strong English; Arabic preferred.", "unverified"),
                ("Our product is the best Arabic language model.", "unverified"),
                ("You build strong Arabic language models.", "unverified"),
                ("You must be a US citizen.", "fail"),
                ("Employment visa is provided by the company.", "pass"),
                ("Visa sponsorship is available for this role.", "pass"),
                ("Candidates must be currently based in the UAE.", "unverified")]:
            with self.subTest(text=text):
                self.assertEqual(eg.check(text, "阿聯酋")["verdict"], want)
        self.assertEqual(eg.check("Arabic speaker required.", "德國")["verdict"], "none")

    def test_the_reasons(self):
        self.assertIn("阿聯酋職缺未提工作簽證", eg.reason(eg.check("We build agents.", "阿聯酋")))
        self.assertIn("based in the UAE", eg.reason(eg.check("Candidates must be currently based in the UAE.", "阿聯酋")))


if __name__ == "__main__":
    unittest.main()
