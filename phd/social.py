"""PhD openings that people post on Bluesky and Mastodon (both have a public search without a login), as leads: not checked ads.

LinkedIn and X show posts only to logged-in users, so they are not read: LINKS holds ready-made searches to open by hand.
"""
import datetime as dt
import re
from urllib.parse import quote, quote_plus

from . import rules

BSKY = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts?sort=latest&limit=100&q="
QUERIES = ["PhD position Germany", "PhD position Netherlands", "PhD positions Germany", "PhD position AI", "PhD position machine learning", "PhD position NLP", "PhD position computer vision",
           "PhD position robotics", "PhD student hiring LLM", "hiring PhD students machine learning", "fully funded PhD computer science", "PhD Stelle Informatik", "Doktorand KI", "PhD vacancy AI"]
MASTODON = "https://mastodon.social/api/v1/timelines/tag/{}?limit=40"
TAGS = ["phdposition", "phdpositions", "phdjobs", "phdjob", "phdstudent", "academicjobs", "promotionsstelle"]

_G = '("PhD position" OR "PhD student" OR "doctoral researcher") ("machine learning" OR "artificial intelligence")'
LINKS = [
    ("LinkedIn 貼文", "德國,近一週", "https://www.linkedin.com/search/results/content/?datePosted=%22past-week%22&sortBy=%22date_posted%22&keywords=" + quote('"PhD position" machine learning Germany')),
    ("LinkedIn 貼文", "荷蘭,近一週", "https://www.linkedin.com/search/results/content/?datePosted=%22past-week%22&sortBy=%22date_posted%22&keywords=" + quote('"PhD position" machine learning Netherlands')),
    ("LinkedIn 貼文", "教授自己招人", "https://www.linkedin.com/search/results/content/?datePosted=%22past-month%22&sortBy=%22date_posted%22&keywords=" + quote('"I am hiring" PhD students AI Germany')),
    ("X", "德國或荷蘭", "https://x.com/search?f=live&q=" + quote('("PhD position" OR "PhD students") (hiring OR "open position") (Germany OR Netherlands) (AI OR ML OR NLP)')),
    ("Google:德國大學內的個人頁面", "近一個月", "https://www.google.com/search?tbs=qdr:m&q=" + quote_plus('("open positions" OR "join my group" OR "looking for PhD students") "machine learning" (site:uni-*.de OR site:tu-*.de)')),
    ("Google:教授個人網站", "近一個月", "https://www.google.com/search?tbs=qdr:m&q=" + quote_plus(_G + ' (Germany OR Netherlands) (site:github.io OR "my group" OR "our lab")')),
    ("Google:荷蘭網站", "近一個月", "https://www.google.com/search?tbs=qdr:m&q=" + quote_plus(_G + " site:nl")),
]
OTHER = re.compile(r"\bUSA?\b|United States|\bUK\b|United Kingdom|China|Korea|Canada|Australia|Sweden|Denmark|Norway|Finland|Austria|Switzerland|France|Spain|Italy|Belgium|Poland|Ireland", re.I)


def bsky(d):
    for p in d.get("posts") or []:
        r, links = p["record"], []
        for f in r.get("facets") or []:
            links += [x["uri"] for x in f.get("features") or [] if x.get("uri")]
        e = (r.get("embed") or {}).get("external") or {}
        links += [e["uri"]] if e.get("uri") else []
        text = " ".join(filter(None, (r.get("text"), e.get("title"), e.get("description"))))
        yield {"platform": "Bluesky", "date": r["createdAt"][:10], "who": p["author"].get("displayName") or p["author"]["handle"], "text": re.sub(r"\s+", " ", text),
               "links": links, "url": f"https://bsky.app/profile/{p['author']['handle']}/post/{p['uri'].rsplit('/', 1)[-1]}"}


def mastodon(d, clean):
    for t in d:
        card = t.get("card") or {}
        links = [u for u in re.findall(r'<a href="([^"]+)"(?![^>]*(?:mention|hashtag))', t["content"]) if "/tags/" not in u]
        body = re.sub(r'<span class="invisible">.*?</span>', "", t["content"])
        yield {"platform": "Mastodon", "date": t["created_at"][:10], "who": t["account"].get("display_name") or t["account"]["acct"], "links": links, "url": t["url"],
               "text": re.sub(r"# (?=\w)", "#", clean(re.sub(r"</?(?:span|a)\b[^>]*>", "", body) + " " + " ".join(filter(None, (card.get("title"), card.get("description"))))))}


def keep(p, today, days):
    """The post with country and fit, or None."""
    t = p["text"]
    if p["date"] < (today - dt.timedelta(days=days)).isoformat() or not rules.PHD.search(t):
        return None
    if not re.search(r"position|hiring|recruit|vacanc|stelle|opening|looking for|apply|join|opportunit|deadline|fully funded|vacature|gesucht", t, re.I):
        return None
    if re.search(r"^\W*(?:\w+\W+){0,3}(?:post-?doc|(?:assistant|associate|full) prof|tenure)", t, re.I):
        return None
    country = rules.place(t)
    if not country or OTHER.search(t) and not re.search(r"German|Deutschland|Netherlands|Dutch|Nederland", t):
        return None
    _, deadline = rules.when(t, today)
    if deadline and deadline < today:
        return None
    level, words = rules.fit(t[:300], t)
    return {**p, "country": country, "fit": level, "words": words, "deadline": deadline and deadline.isoformat()}


def leads(web, today, clean, key, days=30):
    out, status, seen = [], {"Bluesky": "ok", "Mastodon": "ok"}, set()
    for name, urls, read in (("Bluesky", [BSKY + quote(q) for q in QUERIES], bsky), ("Mastodon", [MASTODON.format(t) for t in TAGS], lambda d: mastodon(d, clean))):
        bad = 0
        for u in urls:
            try:
                got = list(read(web.get(u).json()))
            except Exception as e:
                bad, status[name] = bad + 1, f"讀取失敗:{type(e).__name__}"
                continue
            for p in got:
                p = keep(p, today, days)
                if not p:
                    continue
                ids = {key(x) for x in p["links"]} | {p["url"], re.sub(r"\W+|https?\S+", "", p["text"].lower())[:90]}
                if not ids & seen:
                    out.append(p)
                seen |= ids
        if bad and bad < len(urls):
            status[name] = f"部分查詢失敗 {bad}/{len(urls)}"
    return sorted(sorted(out, key=lambda p: p["date"], reverse=True), key=lambda p: "高中低".index(p["fit"])), status
