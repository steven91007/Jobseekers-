"""macOS port: Pages export, Safari runner, launchd plists. Starts no app (the runners are injected)."""
import os
import plistlib
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fakesheet import SCRIPTS

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(SCRIPTS), str(REPO / ".claude/skills/tailor-cv/scripts"), str(REPO / "tools/pipeline/macos")]
import browser_jd as bj  # noqa: E402
import pages_pdf as pp  # noqa: E402
import schedule  # noqa: E402

try:
    import lxml  # noqa: F401
except ImportError:
    lxml = None
NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
XML = (f'<w:document {NS}><w:body><w:p><w:r><w:rPr><w:rFonts w:ascii="Bahnschrift" w:hAnsi="Carlito"/></w:rPr>'
       '<w:t>Bahnschrift</w:t></w:r></w:p></w:body></w:document>')


@unittest.skipUnless(lxml, "lxml is only in the project venv")
class Tidy(unittest.TestCase):
    def tidy(self, body):
        return pp.tidy(f"<w:document {NS}><w:body>{body}</w:body></w:document>".encode()).decode()

    def test_no_space_above_the_second_column(self):
        para = '<w:p><w:pPr><w:spacing w:before="120"/></w:pPr><w:r><w:t>x</w:t></w:r></w:p>'
        out = self.tidy(para * 2 + '<w:sectPr><w:cols w:num="2"/></w:sectPr>')
        first, second = out.split('w:type="column"')
        self.assertIn('w:before="120"', first)
        self.assertNotIn('w:before="120"', second)

    def test_boxed_line_with_a_right_tab_fills_the_width(self):
        tabs = '<w:tabs><w:tab w:val="right" w:pos="10425"/></w:tabs><w:ind w:left="120" w:right="120"/></w:pPr></w:p>'
        out = self.tidy("<w:p><w:pPr><w:pBdr/>" + tabs)
        self.assertIn('<w:ind w:left="0" w:right="0" w:firstLine="120"/>', out)
        self.assertIn('w:pos="10425"', out)
        self.assertIn('<w:ind w:left="120" w:right="120"/>', self.tidy("<w:p><w:pPr>" + tabs))

    def test_two_columns_are_split_in_the_middle(self):
        lines = "".join(f"<w:p><w:r><w:t>L{i}</w:t></w:r></w:p>" for i in range(5))
        out = self.tidy(lines + '<w:sectPr><w:cols w:num="2"/></w:sectPr>')
        self.assertEqual(out.count('w:type="column"'), 1)
        self.assertTrue(out.index("L2") < out.index('w:type="column"') < out.index("L3"))
        self.assertNotIn('w:type="column"', self.tidy(lines + '<w:sectPr><w:cols w:num="1"/></w:sectPr>'))

    def test_a_break_leaves_the_heading(self):
        out = self.tidy('<w:p><w:r><w:t>A</w:t></w:r></w:p><w:p><w:r><w:br w:type="column"/><w:t>B</w:t></w:r></w:p>'
                        '<w:sectPr><w:cols w:num="2"/></w:sectPr>')
        self.assertEqual(out.count('w:type="column"'), 1)
        self.assertIn('w:type="column"/></w:r></w:p><w:p><w:r><w:t>B', out)

    def test_only_trailing_line_breaks_go(self):
        out = self.tidy("<w:p><w:r><w:t>Sincerely</w:t><w:br/><w:t>N</w:t><w:br/><w:t> </w:t></w:r></w:p>")
        self.assertEqual(out.count("<w:br/>"), 1)
        self.assertLess(out.index("<w:br/>"), out.index("<w:t>N"))


@unittest.skipUnless(lxml, "lxml is only in the project venv")
class Pages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.docx, self.pdf = self.dir / "a.docx", self.dir / "a.pdf"
        with zipfile.ZipFile(self.docx, "w") as z:
            z.writestr("word/document.xml", XML)
            z.writestr("word/media/x.bin", b'"Bahnschrift"')
        for name, value in (("SOFFICE", str(self.dir / "soffice")), ("PAGES_BROKEN", self.dir / "broken")):
            patch = mock.patch.object(pp, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("PDF_ENGINE", None)

    def convert(self, runner):
        with mock.patch.object(pp, "app", return_value="/Applications/Pages.app"), \
                mock.patch.object(pp, "missing_fonts", return_value={"Bahnschrift": "DIN Alternate"}):
            return pp.convert(self.docx, self.pdf, runner=runner)

    def test_fonts_change_only_in_the_temporary_copy(self):
        def runner(cmd, **kw):
            with zipfile.ZipFile(cmd[3]) as z:
                self.seen = z.read("word/document.xml").decode(), z.read("word/media/x.bin")
            Path(cmd[4]).write_bytes(b"%PDF")
            return SimpleNamespace(returncode=0, stderr="")
        self.convert(runner)
        self.assertIn(self.seen[0].split("?>\n")[-1], XML.replace('"Bahnschrift"', '"DIN Alternate"'))
        self.assertEqual(self.seen[1], b'"Bahnschrift"')
        with zipfile.ZipFile(self.docx) as z:
            self.assertEqual(z.read("word/document.xml").decode(), XML)

    def test_an_old_pdf_does_not_pass_as_the_new_one(self):
        self.pdf.write_bytes(b"%PDF old")
        os.utime(self.pdf, (1, 1))
        with self.assertRaises(RuntimeError):
            self.convert(lambda cmd, **kw: SimpleNamespace(returncode=0, stderr=""))

    def test_errors_are_raised(self):
        with self.assertRaisesRegex(RuntimeError, "not allowed"):
            self.convert(lambda cmd, **kw: SimpleNamespace(returncode=1, stderr="not allowed"))
        with mock.patch.object(pp, "app", return_value=None), self.assertRaisesRegex(RuntimeError, "App Store"):
            pp.convert(self.docx, self.pdf)

    def test_libreoffice_steps_in_and_pages_is_left_alone_for_a_while(self):
        (self.dir / "soffice").write_bytes(b"")
        calls = []

        def runner(cmd, **kw):
            calls.append(cmd[0])
            if cmd[0] == "osascript":
                return SimpleNamespace(returncode=1, stderr="(-609)", stdout="")
            Path(cmd[-1]).with_suffix(".pdf").write_bytes(b"%PDF lo")
            return SimpleNamespace(returncode=0, stderr="", stdout="")
        self.assertEqual(self.convert(runner), "LibreOffice")
        self.assertEqual(self.pdf.read_bytes(), b"%PDF lo")
        self.assertEqual(self.convert(runner), "LibreOffice")
        self.assertEqual(calls, ["osascript", pp.SOFFICE, pp.SOFFICE])
        os.utime(pp.PAGES_BROKEN, (1, 1))  # long ago: Pages gets another try
        self.convert(runner)
        self.assertEqual(calls[3:], ["osascript", pp.SOFFICE])

    def test_a_failed_libreoffice_is_an_error(self):
        (self.dir / "soffice").write_bytes(b"")
        pp.PAGES_BROKEN.touch()
        self.pdf.write_bytes(b"%PDF old")
        with self.assertRaisesRegex(RuntimeError, "LibreOffice"):
            self.convert(lambda cmd, **kw: SimpleNamespace(returncode=0, stderr="", stdout="no"))

    def test_columns_get_a_little_wider_for_libreoffice(self):
        out = pp.widen(f'<w:document {NS}><w:cols w:num="2" w:space="400"/><w:cols w:space="708"/></w:document>'.encode()).decode()
        self.assertIn('w:space="280"', out)
        self.assertIn('w:space="708"', out)
        head = '<w:p><w:pPr><w:spacing w:before="200"/></w:pPr><w:r>%s<w:t>A</w:t></w:r></w:p>'
        body = head % "" + head % '<w:br w:type="column"/>'
        out = pp.widen(f"<w:document {NS}>{body}</w:document>".encode()).decode()
        self.assertEqual((out.count('w:before="200"'), out.count('w:before="0"')), (1, 1))

    def test_an_installed_font_is_kept(self):
        (self.dir / "bahnschrift.ttf").write_bytes(b"")
        self.assertNotIn("Bahnschrift", pp.missing_fonts([self.dir]))
        self.assertIn("Constantia", pp.missing_fonts([self.dir]))


class Safari(unittest.TestCase):
    def run_with(self, **result):
        with mock.patch.object(bj.subprocess, "run", return_value=SimpleNamespace(**result)):
            return bj.parse_output(bj.run_safari("https://x.com/1", 5), "https://x.com/1")

    def test_output_is_read_like_the_chrome_one(self):
        body = "Python RAG\n" * 60
        text, why = self.run_with(returncode=0, stdout=f"AI Engineer\x1fhttps://x.com/1\x1f{body}".encode(), stderr=b"")
        self.assertIsNone(why)
        self.assertTrue(text.startswith("AI Engineer\n\nPython RAG"))

    def test_a_refused_permission_is_reported(self):
        text, why = self.run_with(returncode=1, stdout=b"", stderr=b"Not authorized to send Apple events")
        self.assertIsNone(text)
        self.assertIn("Not authorized", why)


class Schedule(unittest.TestCase):
    def test_plists(self):
        for name in schedule.JOBS:
            p = plistlib.loads(plistlib.dumps(schedule.plist(name, Path("/r"), Path("/h"))))
            self.assertEqual(p["WorkingDirectory"], "/r")
            self.assertTrue(p["EnvironmentVariables"]["PATH"].startswith("/h/.npm-global/bin:/h/.local/bin:"))
        self.assertEqual(schedule.plist("daily")["StartCalendarInterval"], [{"Hour": 0, "Minute": 0}])
        self.assertEqual([d["Weekday"] for d in schedule.plist("morning")["StartCalendarInterval"]], [1, 2, 3, 4, 5])
        self.assertEqual(len(schedule.plist("watchdog")["StartCalendarInterval"]), 4)

    def test_the_dashboard_is_always_on(self):
        p = schedule.plist("dashboard")
        self.assertNotIn("StartCalendarInterval", p)
        self.assertTrue(p["RunAtLoad"] and p["KeepAlive"])
        self.assertIn("start:live", p["ProgramArguments"])

    def test_an_unknown_job_name_stops(self):
        with self.assertRaises(SystemExit):
            schedule.main(["uninstall", "dashbord"])


if __name__ == "__main__":
    unittest.main()
