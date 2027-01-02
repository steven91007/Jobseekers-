"""score_jobs.py with a mock codex (no model calls)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakesheet import SCRIPTS

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import german_gate  # noqa: E402
import score_jobs as sj  # noqa: E402

JD = (HERE / "fixtures" / "jd_agent_engineer.txt").read_text(encoding="utf-8")


class ScoreJobs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / "scores.json"
        self.log = Path(self.tmp.name) / "codex.log"
        self.env = mock.patch.dict(os.environ, {"CODEX_BIN": str(HERE / "fake_codex.py"), "FAKE_CODEX_LOG": str(self.log)})
        self.env.start()
        self.profile = mock.patch.object(sj, "build_profile", return_value="DT1 deliverytrack LangGraph agent …")
        self.profile.start()

    def tearDown(self):
        self.env.stop()
        self.profile.stop()
        self.tmp.cleanup()

    def calls(self):
        return [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []

    def run_(self, rows, **kw):
        kw.setdefault("fetch", lambda u: None)
        return sj.score_jobs(rows, cache_path=self.cache, german_cache=Path(self.tmp.name) / "german.json",
                             log=lambda m: None, **kw)

    def test_original_jd_beats_a_distorted_summary(self):
        # BeNeering, 2026-11-05: the summary said "is a plus", the page says otherwise.
        original = "Who You Are\nExperience with transformers is a plus\nFluent in German and English\n" + JD
        row = {"company": "B", "title": "AI Solutions Architect", "url": "https://jobs.example.com/b",
               "jd": "Fluent in German is a plus"}
        r = self.run_([row], fetch=lambda u: original, exclude_german=True)[0]
        self.assertEqual((r["excluded"], r["german"]["verdict"], r["german"]["source"]), ("german", "required", "original"))
        self.assertEqual(r["german"]["quote"], "Fluent in German and English")
        self.assertEqual(self.calls(), [])  # excluded before scoring

    def test_picked_job_is_scored_and_capped(self):
        row = {"title": "AI Engineer", "url": "https://jobs.example.com/p", "jd": JD + "\nFluent in German and English"}
        r = self.run_([row])[0]
        self.assertEqual((r["score"], r["german_required"]), (3, True))

    def test_model_saying_plus_on_a_plain_demand_is_flagged(self):
        original = "Who You Are\nExperience with transformers is a plus\nFluent in German and English\n" + JD.replace("German", "Dutch")
        with mock.patch.dict(os.environ, {"FAKE_GATE_VERDICT": "preferred"}):
            r = self.run_([{"title": "AI Engineer", "url": "https://jobs.example.com/m"}], fetch=lambda u: original, exclude_german=True)[0]
        self.assertEqual((r["german"]["verdict"], r["score"]), ("unclear", 4))
        self.assertIn("德語要求待確認", r["reasons"][-1])

    def test_degrees_reach_the_scorer(self):
        f = Path(self.tmp.name) / "profile.md"
        f.write_text("- Seniority: x\n- Education: M.S., Example Subject. <!-- source -->\n", encoding="utf-8")
        self.assertEqual(sj.degrees(f), ["- Education: M.S., Example Subject."])
        self.assertEqual(sj.degrees(Path(self.tmp.name) / "none.md"), [])
        self.profile.stop()
        with mock.patch.object(sj, "libdb", return_value=""), mock.patch.object(sj, "degrees", return_value=["- Education: M.S."]):
            self.assertIn("\n- Education: M.S.\n", sj.build_profile() + "\n")
        self.profile.start()

    def test_the_other_model_steps_in_only_when_the_quota_is_used_up(self):
        def engine(name, err=None):
            def run(prompt, timeout=0, schema=None):
                asked.append(name)
                if err:
                    raise RuntimeError(err)
                return {"jobs": []}
            return run
        full = "claude -p failed (1): You've hit your session limit · resets 3pm"
        for env, opus, codex, want, who in (("opus", None, None, ["opus"], "opus"), ("codex", None, None, ["codex"], "codex"),
                                            ("opus", full, None, ["opus", "codex"], "codex"),
                                            ("codex", None, "You’ve hit your usage limit. Upgrade", ["codex", "opus"], "opus"),
                                            ("opus", "no JSON", None, ["opus"], None), ("opus", full, "hit your usage limit", ["opus", "codex"], None)):
            asked = []
            with mock.patch.dict(os.environ, {"SCORE_ENGINE": env}), mock.patch.object(sj, "run_opus", engine("opus", opus)), \
                    mock.patch.object(sj, "run_codex", engine("codex", codex)):
                if who:
                    self.assertEqual(sj.run_model("p")["by"], who)
                else:
                    self.assertRaises(RuntimeError, sj.run_model, "p")
            self.assertEqual(asked, want)

    def test_taiwan_is_an_accepted_location(self):
        self.assertIn("DE/NL/IE/UK/AU/Abu Dhabi/Dubai/Taiwan", sj.RUBRIC)
        self.assertIn("A job located in Taiwan is in scope", sj.CANDIDATE_FACTS)

    def test_summary_only_is_flagged(self):
        r = self.run_([{"title": "AI Engineer", "url": "https://jobs.example.com/s", "jd": JD}])[0]
        self.assertEqual(r["german"]["source"], "summary")
        self.assertIn("未核對 JD 原文", r["reasons"][-1])

    def test_failed_gate_falls_back_to_the_rules(self):
        original = "Requirements\nFluent in German and English\n" + JD
        with mock.patch.dict(os.environ, {"FAKE_CODEX_FAIL": "1"}):
            r = self.run_([{"title": "AI Engineer", "url": "https://jobs.example.com/x"}], fetch=lambda u: original, exclude_german=True)[0]
        self.assertEqual(r.get("excluded"), "german")

    def test_jsonld_posting_is_preferred_over_page_chrome(self):
        desc = "<p>Build agents.</p><ul><li>Fluent in German and English</li></ul>" + "<p>Long description.</p>" * 30
        raw = ('<html><head><script type="application/ld+json">' + json.dumps({"@type": "JobPosting", "description": desc})
               + "</script></head><body>Financial Analyst - German language skills essential</body></html>")
        text = sj.posting_text(raw)
        self.assertIn("Fluent in German and English", text)
        self.assertNotIn("Financial Analyst", text)

    def test_fixture_jd_scores_and_caches(self):
        rows = [{"company": "Fixture Labs", "title": "AI Agent Engineer", "url": "https://jobs.fixture.example/agent?utm=1", "jd": JD, "jd_source": "original"}]
        r = self.run_(rows)[0]
        self.assertEqual((r["type"], r["score"], r["band"], r["location"]["mode"], r["min_years"]), ("AI agent", 9, "apply", "Hybrid", 4))
        self.assertEqual(len(r["reasons"]), 2)
        self.assertEqual(self.calls(), [{"n_jobs": 1, "has_profile": True, "has_cards": True}])
        again = self.run_([{**rows[0], "url": "https://jobs.fixture.example/agent"}])[0]
        self.assertTrue(again["cached"])
        self.assertEqual(len(self.calls()), 1)
        changed = self.run_([{**rows[0], "jd": JD + "\nNew: Kubernetes required."}])[0]
        self.assertNotIn("cached", changed)
        self.assertEqual(len(self.calls()), 2)

    def test_batches_of_five_and_caps(self):
        titles = ["AI Engineer", "Staff AI Engineer", "KI Entwickler Deutsch", "Computer Vision Engineer", "Skip me",
                  "Agent Dev", "Backend"]
        rows = [{"company": f"C{i}", "title": t, "url": f"https://jobs.example.com/{i}", "jd_source": "original",
                 "jd": JD + ("\nVerhandlungssicheres Deutsch und fließendes Englisch" if "Deutsch" in t else "")}
                for i, t in enumerate(titles)]
        res = self.run_(rows)
        self.assertEqual([c["n_jobs"] for c in self.calls()], [5, 2])
        self.assertEqual(res[1]["score"], 4)
        self.assertIn("職級或年資超出條件", res[1]["reasons"][-1])
        self.assertEqual(res[2]["score"], 3)
        self.assertIn("Verhandlungssicheres Deutsch", res[2]["reasons"][-1])
        self.assertEqual((res[3]["type"], res[3]["band"], res[3]["location"]["country"]), ("ML learning", "maybe", "荷蘭"))
        self.assertIn("評分失敗", res[4]["error"])
        self.assertNotIn(sj.url_key(rows[4]["url"]), json.loads(self.cache.read_text()))

    def test_missing_jd_and_url(self):
        res = self.run_([{"title": "x", "url": "https://www.linkedin.com/jobs/view/123"}, {"title": "no url", "url": ""}])
        self.assertIn("JD 無法取得", res[0]["error"])
        self.assertEqual(res[1]["error"], "沒有職缺連結")
        self.assertEqual(self.calls(), [])
        self.assertIsNone(sj.fetch_jd("https://de.linkedin.com/jobs/view/123"))

    def test_failed_codex_batch_does_not_raise(self):
        with mock.patch.dict(os.environ, {"FAKE_CODEX_FAIL": "1"}):
            res = self.run_([{"title": "AI Engineer", "url": "https://jobs.example.com/f", "jd": JD}])
        self.assertIn("評分失敗", res[0]["error"])

    def test_dry_run_never_calls_codex_and_is_not_reused(self):
        rows = [{"title": "LLM Agent Engineer", "url": "https://jobs.example.com/d", "jd": JD}]
        r = self.run_(rows, dry_run=True)[0]
        self.assertEqual((r["source"], r["type"]), ("dry-run", "AI agent"))
        self.assertTrue(1 <= r["score"] <= 10)
        self.assertEqual(self.calls(), [])
        real = self.run_(rows)[0]  # a dry-run cache entry never stands in for a real score
        self.assertEqual(real["source"], "codex")

    def test_url_key_matches_apps_script(self):
        self.assertEqual(sj.url_key("https://de.linkedin.com/jobs/view/ai-engineer-at-x-4012345678/?trk=1"), "li:4012345678")
        self.assertEqual(sj.url_key("https://www.Example.com/jobs/1/?a=b#x"), "example.com/jobs/1")

    def test_html_to_text(self):
        t = sj.html_to_text("<html><head><title>t</title></head><body><script>x()</script><h1>AI Engineer</h1><p>Python &amp; LLM</p></body></html>")
        self.assertEqual(t, "AI Engineer\nPython & LLM")


if __name__ == "__main__":
    unittest.main()

    def test_truncated_jsonld_falls_back_to_the_page(self):
        raw = ('<html><head><script type="application/ld+json">' + json.dumps({"@type": "JobPosting", "description": "x" * 500})
               + "</script></head><body><p>" + "Full posting text. " * 60 + "</p></body></html>")
        self.assertIn("Full posting text", sj.posting_text(raw))

    def test_stub_page_does_not_replace_the_summary(self):
        r = self.run_([{"title": "AI Engineer", "url": "https://jobs.example.com/t", "jd": JD}], fetch=lambda u: "stub")[0]
        self.assertEqual(r["german"]["source"], "summary")


class GermanRules(unittest.TestCase):
    """german_gate rules on sentences from real postings seen in 每日職缺 (2026-11)."""
    REQUIRED = ["Fluent in German and English", "✔ Fluent German and English",
                "Verhandlungssicheres Deutsch und fließendes Englisch in Wort und Schrift",
                "Sehr gute Deutschkenntnisse", "Native-level German", "German C1 is required"]
    OPTIONAL = ["You speak fluent English; German is a plus.", "Fluency in English is required, fluency in German is a big plus",
                "Fluent English (written and spoken), as our team works internationally (German is a plus, but not required)",
                "Fluent English. German is a plus, as most of our customers are in the DACH region.",
                "You are fluent in English. German is a strong plus, as many of our customer conversations are in German.",
                "Invest in your growth with an annual learning & development budget, German language learning budget.",
                "As a German software company and certified SAP partner we have strong roots.",
                "Public transport ticket: Commute with ease using a fully financed Deutschlandticket",
                "Experience with transformers and finetuning of language models is a plus"]

    def test_hard_lines(self):
        for s in self.REQUIRED:
            self.assertTrue(german_gate.hard_lines(s), s)
        for s in self.OPTIONAL:
            self.assertFalse([h for h in german_gate.hard_lines(s) if "German" in h and "plus" not in h], s)

    def test_nice_heading_makes_a_demand_optional_only_under_that_heading(self):
        nice = "Requirements\nPython\nNice to have\nFluent German\n"
        res = {"verdict": "preferred", "quote": "Fluent German", "why": "x"}
        self.assertEqual(german_gate.judge(nice, res, "original")["verdict"], "preferred")
        plain = "Who You Are\nFinetuning is a plus\nFluent German\n"
        self.assertEqual(german_gate.judge(plain, res, "original")["verdict"], "unclear")

    def test_german_posting_is_required_unless_english_is_enough(self):
        posting = "Du baust die Plattform und du arbeitest mit dem Team an einer neuen Lösung für die Kunden. " * 8
        none = {"verdict": "none", "quote": "", "why": "x"}
        self.assertEqual(german_gate.judge(posting, none, "original")["verdict"], "required")
        ok = posting + "\nUnsere Arbeitssprache ist Englisch"
        self.assertEqual(german_gate.judge(ok, {**none, "quote": "Unsere Arbeitssprache ist Englisch"}, "original")["verdict"], "none")

    def test_required_quote_must_exist_in_the_jd(self):
        res = {"verdict": "required", "quote": "German required", "why": "x"}
        self.assertEqual(german_gate.judge("Python and Docker.", res, "original")["verdict"], "unclear")
