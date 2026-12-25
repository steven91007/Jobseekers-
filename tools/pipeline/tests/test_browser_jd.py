"""browser_jd.py: the Chrome fallback's guards and the pipeline wiring. Never opens Chrome (the runner is injected)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fakesheet import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
import browser_jd as bj  # noqa: E402
import daily_pipeline as dp  # noqa: E402

URL = "https://www.104.com.tw/job/975zl?jobsource=x"
BODY = "工作內容 Python RAG agents. " * 40


def out(text=BODY, title="AI工程師 - 104", final="104.com.tw/job/975zl", **extra):
    return "noise\n" + json.dumps({"title": title, "final_url": final, "text": text, **extra}, ensure_ascii=False)


class Guards(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"PIPELINE_DATA": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self, url=URL, output=None):
        self.calls = []

        def runner(u, timeout):
            self.calls.append(u)
            return output if output is not None else out()
        return bj.read(url, log=lambda m: None, runner=runner)

    def test_reads_and_caches(self):
        text = self.read()
        self.assertIn("工作內容", text)
        self.assertEqual(bj.cache_path(URL).read_text(encoding="utf-8"), text)
        self.assertEqual(self.read(), text)
        self.assertEqual(self.calls, [], "a cached page must not reopen Chrome")

    def test_linkedin_is_never_opened(self):
        self.assertIsNone(self.read("https://de.linkedin.com/jobs/view/1"))
        self.assertEqual(self.calls, [])

    def test_another_site_in_the_address_bar_is_rejected(self):
        self.assertIsNone(self.read(output=out(final="mail.google.com/mail/u/0/")))
        self.assertFalse(bj.cache_path(URL).exists())

    def test_www_and_subdomains_count_as_the_same_site(self):
        self.assertTrue(bj.same_site("https://www.104.com.tw/job/1", "104.com.tw/job/1"))
        self.assertTrue(bj.same_site("https://careers.mediatek.com/a", "https://careers.mediatek.com/a"))
        self.assertFalse(bj.same_site("https://evil104.com.tw/a", "104.com.tw/a"))

    def test_error_login_and_short_pages_are_rejected(self):
        self.assertIsNone(self.read(output=out(title="錯誤頁 - 104人力銀行")))
        self.assertIsNone(self.read(output=out(title="Sign in to continue")))
        self.assertIsNone(self.read(output=out(text="short")))
        self.assertIsNone(self.read(output=json.dumps({"error": "no content"})))
        self.assertIsNone(self.read(output="not json"))

    def test_query_string_shares_one_cache_file(self):
        self.assertEqual(bj.cache_path(URL), bj.cache_path("https://www.104.com.tw/job/975zl"))

    def test_url_cannot_break_out_of_the_script(self):
        self.assertFalse(bj.allowed("https://x.example/a b"))
        self.assertFalse(bj.allowed("file:///etc/passwd"))
        self.assertFalse(bj.allowed("https://x.example/\n$(calc)"))

    def test_cv_prompt_hands_over_the_saved_page(self):
        job = {"url": URL, "company": "C", "title": "T"}
        self.assertNotIn("candidate's Chrome", dp.cv_prompt(job, "r1"))
        self.read()
        self.assertIn(str(bj.cache_path(URL)), dp.cv_prompt(job, "r1"))


class InterestStep(unittest.TestCase):
    def run_step(self, use_browser):
        row = {"url": URL, "company": "", "title": "", "note": ""}
        seen = {}

        def score(rows, **k):
            seen.update(rows[0])
            return [{"error": "stop here"}]
        ledger = mock.MagicMock()
        ledger.step.return_value = {}
        ledger.job.return_value = {}
        sheet = mock.MagicMock()
        sheet.read.return_value = {"rows": [row]}
        ctx = SimpleNamespace(sheet=sheet, ledger=ledger, dry_run=False, log=lambda m: None, failures=[], cost=0.0, day="2026-11-07",
                              use_browser=use_browser)
        with mock.patch.object(dp.score_jobs, "fetch_jd", return_value=None), \
                mock.patch.object(dp.browser_jd, "read", return_value=BODY) as read, \
                mock.patch.object(dp, "run_claude", return_value=({"found": False}, 0.0)) as claude, \
                mock.patch.object(dp.score_jobs, "score_jobs", side_effect=score), \
                mock.patch.object(dp, "job_history", return_value=(0, {})), \
                mock.patch.object(dp, "step_notion"):
            dp.step_interest(ctx)
        return seen, read, claude

    def test_blocked_fetch_falls_back_to_chrome_before_the_paid_search(self):
        seen, read, claude = self.run_step(True)
        read.assert_called_once()
        claude.assert_not_called()
        self.assertEqual((seen["jd"], seen["jd_source"]), (BODY, "original"))

    def test_fallback_is_off_for_test_and_dry_runs(self):
        _, read, claude = self.run_step(False)
        read.assert_not_called()
        claude.assert_called_once()


if __name__ == "__main__":
    unittest.main()
