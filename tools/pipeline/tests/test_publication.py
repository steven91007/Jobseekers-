"""Two lines /tailor-cv fills in by the job: the contact line (country) and the paper (PhD and research posts only)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / ".claude/skills/tailor-cv/scripts"))
import assemble_cv as ac  # noqa: E402

TEMPLATE = "\r\n".join(["**NAME**", "**HEAD**", "contact", "**PROFESSIONAL PROFILE**", "summary", "**TECHNICAL SKILLS**", "**A:** x",
                        "Owns the team", "**AI Algorithm Engineer**", "**EDUCATION**", "M.S.", "B.S.", "**CERTIFICATIONS**", "cert"])


class Header(unittest.TestCase):
    def test_the_line_names_the_country_of_the_job(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "c.txt"
            f.write_text("Taiwan, relocating to Germany | +49 1 | a@b.c\n", encoding="utf-8")
            with mock.patch.object(ac, "CONTACT_FILE", f):
                for country, want in (("Germany", "relocating to Germany"), (None, "relocating to Germany"), ("United Kingdom", "relocating to the UK"),
                                      ("United-Kingdom", "relocating to the UK"), ("the Netherlands", "moving to the Netherlands"),
                                      ("Ireland", "relocating to Ireland"), ("Australia", "open to relocation")):
                    self.assertEqual(ac.contact_line(country), f"Taiwan, {want} | +49 1 | a@b.c", country)


class Publication(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name, text in (("TPL", TEMPLATE), ("CONTACT_FILE", "Germany"), ("PUBLICATION_FILE", "My paper, 2020\n")):
            f = self.dir / name
            f.write_bytes(text.encode())
            patch = mock.patch.object(ac, name, f)
            patch.start()
            self.addCleanup(patch.stop)

    def lines(self, title, headline="AI ENGINEER  |  X"):
        with mock.patch.object(ac, "render", return_value=(["**A:** y"], ["Owns the team"])):
            return ac.assemble(self.dir, headline, "Germany", "", None, title).read_text(encoding="utf-8").splitlines()

    def test_research_posts_show_it_under_education(self):
        for title in ("PhD position in NLP", "Research Associate", "Wissenschaftliche:r Mitarbeiter:in", "Doctoral Researcher"):
            got = self.lines(title)
            self.assertEqual(got[got.index("B.S.") + 1:][:2], ["My paper, 2020", "**CERTIFICATIONS**"], title)
        self.assertIn("My paper, 2020", self.lines(None, "SENIOR AI ENGINEER — PHD APPLICANT"))

    def test_other_jobs_do_not(self):
        for title in ("AI Engineer", "Senior Data Scientist", "Graph Developer", None):
            self.assertNotIn("My paper, 2020", self.lines(title), title)

    def test_no_file_no_line(self):
        ac.PUBLICATION_FILE.unlink()
        self.assertEqual(len(self.lines("PhD position")), len(TEMPLATE.split("\r\n")))


if __name__ == "__main__":
    unittest.main()
