"""form_mail.py: which mails ask for another form, the link that is shown, and the kept list. No network."""
import base64
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / ".claude/skills/morning-run/scripts"))
import form_mail as F  # noqa: E402

DOMS = ["breezy.hr", "breezy-mail.com", "greenhouse.io"]
ASK = ("We appreciate your interest in Acme. We want to ask you a few more questions. When you have a couple of minutes, "
       "please click the following link and complete the form. https://acme.breezy.hr/q/abc123 Thank you")


def payload(text, mime="text/plain"):
    return {"parts": [{"mimeType": mime, "body": {"data": base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")}}]}


class Forms(unittest.TestCase):
    def test_asks(self):
        for t in (ASK, "Please answer a few short screening questions.", "Please fill out the following questionnaire.",
                  "Bitte den Fragebogen bis Freitag ausfüllen."):
            self.assertTrue(F.asks_for_form(t), t)

    def test_does_not_ask(self):
        for t in ("Thank you for applying. If you have any further questions, contact us.", "Thank you for completing the form.",
                  "Unfortunately we have decided not to proceed. Please complete the short form about your visit.",
                  "Please complete our candidate experience survey.", "We will review your application and answer your questions."):
            self.assertFalse(F.asks_for_form(t), t)

    def test_link_only_on_known_services(self):
        self.assertEqual(F.form_link('<a href="https://acme.breezy.hr/q/abc?x=1&amp;y=2">form</a>', DOMS), "https://acme.breezy.hr/q/abc?x=1&y=2")
        self.assertEqual(F.form_link("https://forms.gle/xyz.", DOMS), "https://forms.gle/xyz")
        for bad in ("https://breezy.hr.evil.com/q/a", "http://acme.breezy.hr/q/a", "https://acme.breezy.hr@evil.com/q/a",
                    "https://evilbreezy.hr/q/a", "https://acme.breezy.hr/unsubscribe/q/a", "https://acme.breezy.hr/p/job"):
            self.assertEqual(F.form_link(bad, DOMS), "", bad)

    def test_find(self):
        rows = [{"company": "Acme", "title": "AI Engineer", "status": "履歷送出"}, {"company": "Acme", "title": "Data Engineer", "status": ""}]
        apps = [{"jd": "acme-ai", "company": "Acme", "title": "AI Engineer"}, {"jd": "acme-data", "company": "Acme", "title": "Data Engineer"}]
        mail = {"id": "1", "from": "Jo <x@acme.breezy-mail.com>", "subject": "Acme | AI Engineer", "snippet": ASK[:80], "date": "2027-01-01T13:40:00"}
        other = {"id": "2", "from": "Jo <jo@shop.example>", "subject": "Hello", "snippet": "Please complete the form", "body": "Please complete the form"}
        out = F.find([mail, other], rows, apps, DOMS, lambda i: payload(ASK))
        self.assertEqual([(x["id"], x["company"], x["jd"], x["link"]) for x in out], [("1", "Acme", "acme-ai", "https://acme.breezy.hr/q/abc123")])

    def test_merge_keeps_done_and_drops_old(self):
        now = dt.datetime(2027, 1, 10, tzinfo=F.M.TZ)
        old = {"items": [{"id": "1", "date": "2027-01-01T10:00", "done": "x"}, {"id": "0", "date": "2026-01-01T10:00", "done": None}]}
        out = F.merge(old, [{"id": "1", "kind": "form", "date": "2027-01-01T10:00"}, {"id": "2", "kind": "form", "date": "2027-01-09T10:00"}], now)
        self.assertEqual([(x["id"], x["done"]) for x in out["items"]], [("2", None), ("1", "x")])


    def test_company_mails(self):
        rows = [{"tab": "投遞表單", "row": 3, "url": "https://a.example/1"}]
        m = lambda kind, status, subject="Hello", company="Acme": {"id": "1", "kind": kind, "status": status, "subject": subject, "company": company,
                                                                  "title": "AI Engineer", "jd": None, "tab": "投遞表單", "row": 3}
        what = lambda *a, **k: [(x["kind"], x["what"]) for x in F.company_mails([m(*a, **k)], rows)]
        self.assertEqual(what("other", "第一關面試", "面試結果通知"), [("mail", "reply")])
        self.assertEqual(what("rejection", "履歷送出"), [("mail", "rejection")])
        self.assertEqual(what("ack", "準備中"), [("ack", "ack")])
        for none in (("ack", "履歷送出"), ("other", "履歷送出"), ("interview", "第一關面試", "Please rate your interview experience"),
                     ("offer", "被拒絕"), ("message", ""), ("interview", "", "Hi", None)):
            self.assertEqual(what(*none), [], none)
        self.assertEqual(F.company_mails([m("offer", "第一關面試")], rows)[0]["url"], "https://a.example/1")

    def test_moved_interview_goes(self):
        now = dt.datetime(2027, 1, 10, tzinfo=F.M.TZ)
        old = {"items": [{"id": "cal1", "kind": "interview", "date": "2027-01-11T10:00", "done": "x"}, {"id": "cal2", "kind": "interview", "date": "2027-01-12T10:00", "done": None}]}
        out = F.merge(old, [{"id": "cal1", "kind": "interview", "date": "2027-01-11T10:00"}], now)
        self.assertEqual([(x["id"], x["done"]) for x in out["items"]], [("cal1", "x")])


if __name__ == "__main__":
    unittest.main()
