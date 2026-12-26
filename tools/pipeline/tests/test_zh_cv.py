"""Chinese CV for Taiwan jobs: the translation check and the pipeline hand-over."""
import sys
import unittest
from pathlib import Path
from unittest import mock

from fakesheet import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(SCRIPTS).parents[1] / "tailor-cv" / "scripts"))
import daily_pipeline as dp  # noqa: E402
import drive_upload  # noqa: E402
import zh_cv_check as z  # noqa: E402

EN = "**A**\n**B**\nTaiwan | x\nCut review from 30 to 5 minutes; decide fast; €7.6B\nJan 2022 – Present\n[P](https://a.example/p)\n"
ZH = "**A**\n**乙**\nTaiwan | x\n審查由 30 分鐘縮短至 5 分鐘;€7.6B\n2022/01 – 至今\n[P](https://a.example/p)\n"


class Check(unittest.TestCase):
    def test_faithful_translation_passes(self):
        self.assertEqual(z.check(EN, ZH), [])

    def test_a_changed_number_fails(self):
        self.assertTrue(z.check(EN, ZH.replace("5 分鐘", "3 分鐘")))

    def test_a_wrong_currency_figure_fails(self):
        self.assertTrue(z.check(EN, ZH.replace("€7.6B", "7.6 億歐元")))   # 7.6 億 = 0.76B, not 7.6B
        self.assertTrue(z.check(EN, ZH.replace("€7.6B", "NT$275B")))      # converting is assemble_cv's job, not the translator's

    def test_yi_counts_as_a_tenth_of_a_billion(self):  # Taiwan job: NT$275B → 新台幣 2,750 億元 (rule 2026-11-08)
        self.assertEqual(z.check(EN.replace("€7.6B", "NT$275B"), ZH.replace("€7.6B", "新台幣 2,750 億元")), [])

    def test_a_dropped_line_fails(self):
        self.assertTrue(z.check(EN, ZH.replace("2022/01 – 至今\n", "")))

    def test_a_changed_link_or_contact_line_fails(self):
        self.assertTrue(z.check(EN, ZH.replace("a.example/p", "b.example/p")))
        self.assertTrue(z.check(EN, ZH.replace("Taiwan | x", "台灣 | x")))

    def test_the_header_must_carry_the_chinese_name(self):
        self.assertEqual(z.check(EN, ZH.replace("**A**", "**名字**", 1), "名字"), [])
        self.assertTrue(z.check(EN, ZH, "名字"))

    def test_an_untranslated_cv_fails(self):
        self.assertTrue(z.check(EN, EN))


class Pipeline(unittest.TestCase):
    def test_prompt_asks_taiwan_jobs_for_the_chinese_cv(self):
        self.assertIn("cv_zh_pdf", dp.cv_prompt({"url": "https://x.example/1", "company": "C", "title": "T"}, "r"))

    def test_notion_row_attaches_the_chinese_cv(self):
        job = {"url": "https://x.example/1", "company": "C", "title": "T", "country": "Taiwan"}
        cv = {"cv_pdf": "a/CV.pdf", "cv_zh_pdf": "a/CV_ZH.pdf"}
        p = dp.notion_row_prompt(job, cv, "2026-11-07", {"cv": "u1", "cv_zh": "u2"}, [])
        self.assertIn("a/CV_ZH.pdf", p)
        self.assertIn('"CV 中文 Drive": "u2"', p)

    def test_drive_upload_adds_the_chinese_cv_only_when_given(self):
        drive = mock.MagicMock()
        drive.upload.return_value = "link"
        readme = "README.md"
        self.assertNotIn("cv_zh", drive_upload.upload_application("C", readme, drive=drive))
        self.assertEqual(drive_upload.upload_application("C", readme, drive=drive, cv_zh_pdf=readme)["cv_zh"], "link")


if __name__ == "__main__":
    unittest.main()
