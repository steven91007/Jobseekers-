"""score_jobs: action is decided apart from the score; evidence and legitimacy are deterministic checks."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".claude/skills/daily-job-tracker/scripts"))
import score_jobs as sj  # noqa: E402

JOB = {"url": "https://x.example/job/1", "company": "A", "title": "AI Engineer", "jd": "Build agents in Python.",
       "jd_source": "original", "_posted": None, "_guard": None}
MH = lambda imp, ev, card="DT1": {"need": "n", "importance": imp, "evidence": ev, "card": card}  # noqa: E731


def run(res, job=None, gate=None):
    return sj.finish({**JOB, **(job or {})}, {"company": "A", "title": "T", "type": "AI agent", "location": {},
                                              "min_years": 3, "level_excluded": False, "reasons": ["r"], **res},
                     "codex", gate or {"verdict": "ok", "source": "original"})


def test_clean_high_fit_is_apply():
    r = run({"score": 9, "must_haves": [MH("critical", "proven")]})
    assert (r["score"], r["action"], r["blockers"], r["confidence"]) == (9, "apply", [], "high")


def test_missing_critical_caps_fit_at_7():
    r = run({"score": 9, "must_haves": [MH("critical", "missing", "")]})
    assert r["score"] == r["fit_score"] == 7 and r["action"] == "consider"


def test_proven_without_card_is_partly():
    assert sj.clean_must_haves([MH("high", "proven", "")])[0]["evidence"] == "partly"


def test_german_blocker_skips_but_keeps_fit():
    r = run({"score": 9, "must_haves": [MH("critical", "proven")]}, gate={"verdict": "required", "quote": "Deutsch C1"})
    assert (r["score"], r["fit_score"], r["action"], r["blockers"]) == (3, 9, "skip", ["german"])


def test_unclear_german_is_research_first():
    r = run({"score": 8, "must_haves": [MH("critical", "proven")]}, gate={"verdict": "unclear", "source": "original"})
    assert r["action"] == "research_first"


def test_old_posting_suspicious_and_summary_low_confidence():
    r = run({"score": 8, "must_haves": [MH("critical", "proven")]}, job={"_posted": "2020-01-01"})
    assert r["legitimacy"]["tier"] == "suspicious" and r["action"] == "research_first"
    r = run({"score": 8, "must_haves": [MH("critical", "proven")]}, job={"jd_source": "summary"})
    assert r["confidence"] == "low" and r["legitimacy"]["tier"] == "caution"


def test_unknown_musts_lower_confidence():
    r = run({"score": 6, "must_haves": [MH("high", "unknown", "")] * 3})
    assert r["confidence"] == "low" and r["action"] == "consider"


def test_tagged_reasons_and_old_cache_shape():
    r = run({"score": 8, "must_haves": [MH("high", "unknown", "")] * 3})
    assert sj.tagged_reasons(r)[0].startswith("[投遞·信心低] ")
    assert sj.tagged_reasons({"reasons": ["x"]}) == ["x"]  # an old-shape result is shown unchanged
