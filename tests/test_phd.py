"""PhD search rules and page reading, offline: python -m pytest tests/test_phd.py"""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from phd import rules, search  # noqa: E402

TODAY = dt.date(2026, 12, 27)


@pytest.mark.parametrize("title,kind", [
    ("PhD position in WebAssembly Verification", "phd"), ("Doktorand*in im Bereich Quantenchips", "phd"), ("PhD/Postdoc in NLP", "phd"),
    ("Wissenschaftliche/r Mitarbeiter/in (m/w/d) Professur Messtechnik", "staff"), ("Research Assistant (f/m/d)", "staff"),
    ("Postdoctoral Researcher in Logic", None), ("Professur (W2) für Informatik", None), ("Studentische Hilfskraft", None),
    ("Wiss. Mitarbeiter*in (Postdoktorand*in)", None), ("Associate Professor Criminal Law Closes on 24-01-2027 PhD Minimum 7.6 hours", None),
    ("Postdoctoral and PhD Positions in Physics", "phd"), ("Assistant, Associate and Full Professors in AI PhD", None), ("EngD in Avatars PhD", None), ("PhD", None), ("PhD (4)", None), ("Sekretär/-in (m/w/d)", None)])
def test_title(title, kind):
    assert rules.title_kind(title) == kind


@pytest.mark.parametrize("text,ok", [
    ("Die Möglichkeit zur Promotion ist gegeben.", True), ("zur wissenschaftlichen Weiterqualifikation (z. B. Promotion oder Habilitation)", True),
    ("Eine Promotionsmöglichkeit ist gegeben.", True), ("The possibility of a doctorate is given.", True),
    ("erfolgreich abgeschlossene, einschlägige Promotion", False), ("Promotion erwünscht", False), ("health promotion offers", False), ("nichts", False)])
def test_leads_to_phd(text, ok):
    assert rules.leads_to_phd(text) is ok


def test_dates():
    assert rules.when("Published 23 December 2026. Application deadline: January 13, 2027", TODAY) == (dt.date(2026, 12, 23), dt.date(2027, 1, 13))
    assert rules.when("Bewerbungsfrist: 04.01.2027 Beginn 01.03.2027", TODAY) == (None, dt.date(2027, 1, 4))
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
