"""PhD search rules and page reading, offline: python -m pytest tests/test_phd.py"""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from phd import german, report, rules, score, search, social  # noqa: E402

TODAY = dt.date(2026, 12, 27)


@pytest.mark.parametrize("title,kind", [
    ("PhD position in WebAssembly Verification", "phd"), ("Doktorand*in im Bereich Quantenchips", "phd"), ("PhD/Postdoc in NLP", "phd"),
    ("Wissenschaftliche/r Mitarbeiter/in (m/w/d) Professur Messtechnik", "staff"), ("Research Assistant (f/m/d)", "staff"),
    ("Postdoctoral Researcher in Logic", None), ("WOW - Professur für Finanzierung Wissenschaftliche Mitarbeiterin (m/w/d)", "staff"), ("Universität X - Professur für Recht", None), ("Professur (W2) für Informatik", None), ("Studentische Hilfskraft", None),
    ("Wiss. Mitarbeiter*in (Postdoktorand*in)", None), ("Associate Professor Criminal Law Closes on 24-01-2027 PhD Minimum 7.6 hours", None),
    ("Postdoctoral and PhD Positions in Physics", "phd"), ("Assistant, Associate and Full Professors in AI PhD", None), ("EngD in Avatars PhD", None), ("PhD", None), ("PhD (4)", None), ("Sekretär/-in (m/w/d)", None)])
def test_title(title, kind):
    assert rules.title_kind(title) == kind


@pytest.mark.parametrize("text,ok", [
    ("Die Möglichkeit zur Promotion ist gegeben.", True), ("zur wissenschaftlichen Weiterqualifikation (z. B. Promotion oder Habilitation)", True),
    ("Eine Promotionsmöglichkeit ist gegeben.", True), ("The possibility of a doctorate is given.", True),
    ("erfolgreich abgeschlossene, einschlägige Promotion", False), ("Promotion erwünscht", False), ("A university degree in a relevant field, plus doctorate.", False), ("A doctoral degree is desirable, but not required.", False),
    ("You have either obtained your doctorate or submitted your PhD thesis by then.", False), ("They may also pursue doctoral studies outside of working duties.", True), ("health promotion offers", False), ("nichts", False)])
def test_leads_to_phd(text, ok):
    assert rules.leads_to_phd(text) is ok


def test_dates():
    assert rules.when("Published 23 December 2026. Application deadline: January 13, 2027", TODAY) == (dt.date(2026, 12, 23), dt.date(2027, 1, 13))
    assert rules.when("Bewerbungsfrist: 04.01.2027 Beginn 01.03.2027", TODAY) == (None, dt.date(2027, 1, 4))
    assert rules.when("ab 1. Januar 2027 befristet bis zum 31. Dezember 2027 gesucht. Bewerbung per E-Mail bis zum 09.01.2027", TODAY) == (None, dt.date(2027, 1, 9))
    assert rules.when("Die Stelle ist befristet. Bewerbungen bis zum 09.01.2027", TODAY) == (None, dt.date(2027, 1, 9))
    assert rules.listing_date("22.12.2026 Doktorand*in", TODAY) == dt.date(2026, 12, 22)
    assert rules.listing_date("Closes on 22-12-2026", TODAY) is None


def test_fit():
    assert rules.fit("PhD in Machine Learning", "")[0] == "高"
    assert rules.fit("PhD in Marine Biology", "field work at sea")[0] == "低"


def test_links():
    page = """<nav><a href="/phd-programme">PhD programme office</a></nav><main>
      <article><h3>PhD position in Robotics (4 years)</h3><a href="/jobs/1">Read more</a></article>
      <article><a href="/jobs/2" aria-label="mehr erfahren zu Doktorand*in Informatik"><header>x</header></a></article>
      <a href="/jobs?page=2">2</a></main>"""
    rows, more = search.read_links(page, "https://uni.example/jobs")
    assert {r["title"] for r in rows} == {"PhD position in Robotics (4 years)", "Doktorand*in Informatik"}
    assert more == ["https://uni.example/jobs?page=2"]


def test_first_read_of_a_university_is_not_new(tmp_path):
    f = tmp_path / "seen.json"
    post = lambda uni, n: {"university": uni, "url": f"https://{uni}/{n}", "posted": None}
    search.remember([post("a", 1)], TODAY, f)
    later = [post("a", 1), post("a", 2), post("b", 1)]
    search.remember(later, TODAY, f)
    assert [search.recent(p, TODAY, 7) for p in later] == [False, True, False]
    assert set(json.loads(f.read_text())) == {"a", "b"}


def test_every_university_line_parses():
    unis = search.load()
    assert len({u["id"] for u in unis}) == len(unis) > 90
    assert all(u["reader"] in search.READERS or u["reader"] in search.MANUAL for u in unis)


def test_card_title_is_its_heading_and_first_date_wins():
    page = '<a href="/v/1"><h3>PhD in Logic and Language</h3><p>Closes on 31-01-2027</p></a><a href="/v/2"><h3>Associate Professor of Law</h3><p>PhD</p></a>'
    rows, _ = search.read_links(page, "https://uni.example/v")
    assert [r["title"] for r in rows] == ["PhD in Logic and Language", "Associate Professor of Law"]
    x = search.row("PhD in Law", "https://uni.example/1", ctx="Publishing date 25-11-2026", posted="2026-12-26")
    assert search.judge(x, TODAY)["posted"] == "2026-11-25"


def test_robots_wildcards():
    r = search.Robots("User-agent: *\nDisallow: /*?\nDisallow: /a/\nAllow: /a/b\nDisallow: /*.pdf$\nCrawl-delay: 30\n\nUser-agent: ClaudeBot\nDisallow: /")
    assert r.delay == 30
    assert r.ok("https://x.de/jobs") and r.ok("https://x.de/a/b/c")
    assert not r.ok("https://x.de/jobs?q=1") and not r.ok("https://x.de/a/x") and not r.ok("https://x.de/f.pdf")
    assert not search.Robots("User-agent: a\nUser-agent: *\nDisallow: /").ok("https://x.de/")
    assert search.Robots("").ok("https://x.de/?q=1")


def test_next_page_inside_nav():
    _, more = search.read_links('<nav><a href="?page=2">2</a><a href="/other?page=3">x</a></nav>', "https://x.de/jobs")
    assert more == ["https://x.de/jobs?page=2"]
    _, more = search.read_links('<li><a href="?o=10#list">2</a></li><li><a href="/jobs/seite/2/#c1">2</a></li><li><a href="/jobs/page/2">2</a></li>', "https://x.de/jobs")
    assert more == ["https://x.de/jobs?o=10", "https://x.de/jobs/seite/2/", "https://x.de/jobs/page/2"]


def test_removed_ad_is_not_open():
    class Gone:
        def get(self, url, **k):
            if url.endswith("/list"):
                return type("R", (), {"text": '<li><a href="/job/1">PhD position in machine learning</a></li>', "url": url})()
            raise requests.HTTPError(response=type("R", (), {"status_code": 410})())
    u = {"id": "x", "country": "DE", "name": "X", "reader": "html", "urls": ["https://gone.invalid/list"], "group": "g"}
    st = search.university(Gone(), u, dt.date(2026, 12, 27))
    assert st["posts"] == [] and st["dropped"] == {"廣告已下架": 1}


@pytest.mark.parametrize("text,country", [("Apply by 31/12/26 • Leipzig", "DE"), ("Delft, with a partner in Berlin", "NL"), ("Aarhus", None), ("Milan", None)])
def test_place(text, country):
    assert rules.place(text) == country


def test_same_ad_from_two_sources_is_kept_once():
    p = {"title": "PhD position in structure-aware machine learning for medical images", "url": "https://a.de/1", "kind": "明確博士職缺"}
    source = lambda i, group, post: {"u": {"id": i, "group": group}, "posts": [post], "dropped": {}}
    res = [source("a", "大學", p), source("c", "大學", {**p, "url": "https://c.de/3"}), source("b", "學術社群", {**p, "url": "https://b.de/2"})]
    search.merge(res)
    assert [len(r["posts"]) for r in res] == [1, 1, 0]


def test_social_post():
    day = dt.date(2026, 12, 27)
    post = lambda text, date="2026-12-20": {"text": text, "date": date, "links": [], "url": "u"}
    p = social.keep(post("We are hiring a PhD student in Berlin on LLMs and machine learning"), day, 30)
    assert p["country"] == "DE" and p["fit"] != "低"
    assert not social.keep(post("PhD position in Berlin", "2026-10-01"), day, 30)
    assert not social.keep(post("PhD position in Ohio, USA"), day, 30)
    assert not social.keep(post("PhD position in Berlin, deadline 1 December 2026"), day, 30)
    assert not social.keep(post("Postdoc in Berlin, PhD required, apply now"), day, 30)


def test_a_strangers_text_is_never_a_formula():
    assert report.safe("=HYPERLINK(1)").startswith("'") and report.safe("") == ""


def test_juelich_reads_both_lists_from_the_json():
    class Api:
        urls = []

        def get(self, url, headers=None):
            self.urls.append(url)
            items = [{"@type": "Joboffer", "@id": "https://fz.example/1", "title": "PhD Position - Bayesian Deep Learning", "description": "https://jobs.example/a"},
                     {"@type": "Joboffer", "@id": "https://fz.example/2", "title": "Doktorand:in - Wasserstoff", "description": None}, {"@type": "Document", "@id": "x", "title": "Info"}]
            return type("R", (), {"json": lambda self: {"items": items}})()
    web = Api()
    rows = search.from_fzj(web, {"urls": ["https://fz.example/en/jobs", "https://fz.example/de/stellen"]})
    assert web.urls == ["https://fz.example/++api++/en/jobs?b_size=500", "https://fz.example/++api++/de/stellen?b_size=500"]
    assert [r["url"] for r in rows[:2]] == ["https://jobs.example/a", "https://fz.example/2"] and len(rows) == 2  # same job numbers in both lists


def test_open_until_filled_is_not_a_deadline():
    x = search.row("PhD position in neutron research", "https://uni.example/1", posted="2026-05-19", deadline="2050-01-01")
    assert search.judge(x, TODAY)["deadline"] is None
    assert search.judge({**x, "deadline": None}, TODAY) == "刊登超過半年且無截止日"


def test_hamburg_reads_the_lists_in_the_script():
    job = lambda n, unit, **c: {"title": "Wissenschaftliche:r Mitarbeiter:in § 28 Abs. 3 HmbHG", "url": f"https://hh.example/{n}", "custom": {"unterbereich": unit, **c}}
    lists = {"DE": [job(1, "Angewandte Mathematik"), job(2, "Reine Mathematik"), job(3, "Intern", intern="ja")], "EN": [job(4, None)]}
    js = "".join(f"var JOBS_{k} = {json.dumps({'jobPostings': v})};console.log(1);\n" for k, v in lists.items()) + 'var JOBS_DE1 = {"fields":{}};'
    web = type("W", (), {"get": lambda self, url: type("R", (), {"text": js})()})()
    rows = search.from_hamburg(web, {"urls": ["page", "script"]})
    assert [r["url"][-1] for r in rows] == ["1", "2", "4"]
    assert rows[0]["title"] != rows[1]["title"] and rows[2]["title"].endswith("HmbHG")
    web = type("W", (), {"get": lambda self, url: type("R", (), {"text": "changed"})()})()
    with pytest.raises(ValueError):  # a changed script is reported, not read as "no jobs"
        search.from_hamburg(web, {"urls": ["page", "script"]})


AD_DE = "Wir suchen für die Arbeitsgruppe eine Person, die mit uns an der Entwicklung von Modellen für die Medizin arbeitet und die Daten auswertet. " * 4
AD_EN = "We are looking for a person who works with us on models for medicine and who evaluates the data of our group. " * 4


@pytest.mark.parametrize("ad,verdict,quote,label", [
    (AD_DE + "Sie sprechen fließend Deutsch.", "required", "Sie sprechen fließend Deutsch.", german.YES),
    (AD_EN, "required", "Fluent German is a must", german.CHECK),  # the quote is not in the ad
    (AD_EN + "Good command of German or English.", "not_needed", "Good command of German or English.", german.NO),
    (AD_EN + "Very good German skills are required.", "not_needed", "", german.CHECK),  # a demand the answer passed over
    (AD_EN + "Very good degree (German grade 1.5), paid by the German Research Foundation.", "not_needed", "", german.NO),
    (AD_EN + "German is a plus.", "preferred", "German is a plus.", german.PLUS),
    (AD_DE, "not_stated", "", german.SILENT), (AD_DE, "not_needed", "", german.SILENT), (AD_EN, "not_needed", "", german.NO)])
def test_german_answer_is_checked_against_the_ad(ad, verdict, quote, label):
    assert german.settle(ad, {"verdict": verdict, "level": "", "quote": quote, "why": ""})["german"] == label


@pytest.mark.parametrize("said,zh", [("mindestens C1", "C1"), ("mindestens C-Niveau", "C"), ("Sehr gute", "很好"), ("Fließende", "流利"), ("grundlegende", "基礎"), ("gutes Deutsch", "良好"), ("", "")])
def test_level(said, zh):
    assert german.level_of(said) == zh


def test_german_is_read_once_and_only_where_it_matters(tmp_path):
    post = lambda n, **k: {"country": "德國", "fit": "高", "url": f"https://u.de/{n}", "university": "U", "title": "PhD", "german": "德文公告,需確認", "body": AD_DE + "Arbeitssprache ist Englisch.", **k}
    asked = []

    def run(prompt, schema, timeout):
        asked.append(prompt)
        return {"jobs": [{"id": "0", "verdict": "not_needed", "level": "", "quote": "Arbeitssprache ist Englisch.", "why": "w"}]}
    posts, f = [post(1), post(2, country="荷蘭"), post(3, fit="低")], tmp_path / "g.json"
    assert german.check(posts, run, f) == (1, 0)
    assert [p["german"] for p in posts] == [german.NO, "德文公告,需確認", "德文公告,需確認"]
    again = [post(1, body=AD_DE + "Stand 03.01.2027. Arbeitssprache ist Englisch.")]  # another date on the page: same answer
    assert german.check(again, run, f) == (0, 0) and again[0]["german"] == german.NO and len(asked) == 1
    changed = [post(1, body=AD_DE + "Sie sprechen Deutsch auf Niveau C1.")]
    assert german.check(changed, lambda *a, **k: 1 / 0, f, log=lambda m: None) == (0, 1) and changed[0]["german"] == "德文公告,需確認"


def test_score_adds_up_and_is_capped():
    got = {"topic": 4, "methods": 3, "entry": 2, "match": "m", "gap": ""}
    assert score.total(got, german.NO) == (9, "主題 4/4、方法 3/4、報名條件 2/2 · m")
    assert score.total(got, german.SILENT)[0] == 9 and score.total(got, german.YES)[0] == 3
    assert score.total({**got, "entry": 0}, german.NO)[0] == 4
    assert score.total({"topic": 0, "methods": 0, "entry": 0}, german.NO)[0] == 1


def test_score_is_asked_once(tmp_path):
    asked, f = [], tmp_path / "s.json"
    post = lambda n, **k: {"fit": "高", "url": f"https://u.de/{n}", "university": "U", "title": "PhD", "german": german.NO, "body": AD_EN, **k}

    def run(prompt, schema, timeout):
        asked.append(prompt)
        return {"jobs": [{"id": "0", "topic": 3, "methods": 2, "entry": 2, "match": "m", "gap": "g"}]}
    posts = [post(1), post(2, fit="低"), post(3, body="")]
    assert score.check(posts, run, f, about=lambda: "WHO") == (1, 0) and [p["score"] for p in posts] == [7, None, None] and "WHO" in asked[0]
    again = [post(1, german=german.YES)]  # the same ad, now known to need German: no new question, but the cap
    assert score.check(again, run, f, about=lambda: 1 / 0) == (0, 0) and again[0]["score"] == 3


def test_a_used_up_quota_stops_the_questions():
    asked, said = [], []

    def run(prompt, schema, timeout):
        asked.append(1)
        raise RuntimeError("codex exec failed (1): You’ve hit your usage limit.")
    todo = [{"n": i} for i in range(200)]
    assert list(german.ask(todo, lambda c: "", {}, run, 60, said.append, "x")) == []
    assert len(asked) <= german.WORKERS and len(said) <= german.WORKERS
