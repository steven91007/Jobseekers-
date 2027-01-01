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

    def test_a_sure_judgment_is_marked(self):
        m = {"id": "1", "kind": "rejection", "status": "第一關面試", "subject": "Hello", "company": "Acme", "title": "", "jd": None, "tab": "t", "row": 3}
        for extra, want in (({"classifier": "jev", "prob": 0.98}, True), ({"classifier": "jev", "prob": 0.85}, False),
                            ({"classifier": "regex", "prob": None}, False), ({"classifier": "jev", "prob": 0.98, "company_unsure": "B"}, False)):
            self.assertEqual(F.company_mails([{**m, **extra}], [])[0]["sure"], want, extra)

    def test_rejections_the_regex_used_to_miss(self):
        for t in ("Unfortunately we have to inform you that we couldn't shortlist you as AI Engineer this time.",
                  "經過面談主管審慎考量之後，很可惜地我們未能在此時邀請您加入。"):
            self.assertEqual(F.M.classify(t)[0], "rejection", t)
        self.assertNotEqual(F.M.classify("Unfortunately we couldn't reach you by phone today.")[0], "rejection")

    def test_a_rejection_after_an_interview_is_written(self):
        M = F.M
        self.assertEqual(M.propose("rejection", "第一關面試")[0], "被拒絕")
        self.assertIsNone(M.propose("rejection", "收到Offer")[0])
        m = {"id": "1", "tab": "投遞表單", "row": 3, "company": "Acme", "kind": "rejection", "status": "第一關面試", "proposed_status": "被拒絕",
             "classifier": "jev", "prob": 0.98, "date": "2027-01-01", "sent": "2026-11-01"}
        invite = {**m, "id": "2", "kind": "interview", "proposed_status": None}
        plan = lambda *ms: [x["id"] for x in M.auto_plan([dict(x) for x in ms])[0]]
        self.assertEqual(plan(m, {**invite, "date": "2026-12-01"}), ["1"])  # the interview the rejection is about
        self.assertEqual(plan(m, {**invite, "date": "2027-01-02"}), [])
        self.assertEqual(plan({**m, "prob": 0.9}), [])
        self.assertEqual(plan({**m, "row_unsure": True}), [])
        self.assertEqual(plan({**m, "written": True}), [])

        sent, pages = [], []

        class Sheet:
            def call(self, action, body):
                sent.append((action, body["rows"]))
                return {"updated": [{"tab": r["tab"], "row": r["row"], "company": r["company"]} for r in body["rows"]], "skipped": []}
        M.auto_apply([{**m, "notion": "https://notion.example/x"}], backend=Sheet(), notion=pages.extend)
        row = sent[0][1][0]
        self.assertEqual((sent[0][0], row["status"], row["end"]), ("status_rows", "被拒絕", "2027-01-01"))
        self.assertTrue(row["line"].startswith(M.auto_line("2027-01-01", "被拒絕")))
        self.assertEqual(len(pages), 1)

    def test_which_application_is_rejected(self):
        a, b = ({"company": "Acme", "title": t, "status": "第一關面試"} for t in ("AI Engineer", "Data Engineer"))
        self.assertTrue(F.M.unsure_row(a, "We chose someone else", [a, b]))
        self.assertFalse(F.M.unsure_row(a, "The AI Engineer role went to someone else", [a, b]))
        self.assertFalse(F.M.unsure_row(a, "We chose someone else", [a, {**b, "status": "準備中"}]))

    def test_the_interview_still_counts(self):
        self.assertEqual(F.M.outcome_of("被拒絕", "- 12/01 第一關面試 (x)\n- 01/01 被拒絕 (x)"), "interview")
        self.assertEqual(F.M.outcome_of("被拒絕", "- 12/01 apply"), "rejected")

    def test_moved_interview_goes(self):
        now = dt.datetime(2027, 1, 10, tzinfo=F.M.TZ)
        old = {"items": [{"id": "cal1", "kind": "interview", "date": "2027-01-11T10:00", "done": "x"}, {"id": "cal2", "kind": "interview", "date": "2027-01-12T10:00", "done": None}]}
        out = F.merge(old, [{"id": "cal1", "kind": "interview", "date": "2027-01-11T10:00"}], now)
        self.assertEqual([(x["id"], x["done"]) for x in out["items"]], [("cal1", "x")])


if __name__ == "__main__":
    unittest.main()
