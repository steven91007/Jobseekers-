"""Large employers as a source of their own in the daily search (candidate, 2027-01-01: "more jobs of big companies such as
Siemens and SAP, also in the UK and Ireland").

Their careers sites mostly run on platforms without a public feed, or refuse programs (jobs.sap.com puts a bot check in
front of its search), and that is not worked around. freehire.me indexes their openings and answers per employer
(`company_slug`), so each name below is asked for on its own. Without this they only came by chance: the general freehire
search takes the newest 25 jobs of all companies.

Same rules as the other sources (freehire.to_job): titles, seniority, written in English. Countries DE / GB / IE / NL, the last
WINDOW days, because an index sees a big company's posting days late; what is tracked or was brought before (big_seen.json)
is left out first. PLACES per country and day, at most PER_COMPANY titles per employer; the rest comes on the next days.
The API refuses bursts (HTTP 429, 2027-01-01), so there is one request at a time, GAP seconds apart.

    python3 bigco.py [--days 21]      # print what a run would add (read-only)
PIPELINE_BIGCO=0 turns the source off in daily_pipeline.py.
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import careers  # noqa: E402
import freehire  # noqa: E402
import indeed  # noqa: E402
import score_jobs  # noqa: E402

WINDOW = 21  # days
GAP = 1.0
PAGE, PAGES = 50, 4
PER_COMPANY = 3
PLACES = {"德國": 8, "英國": 8, "愛爾蘭": 6, "荷蘭": 3}
SEEN_DAYS = 120
FIRST = {"Siemens", "SAP"}  # named by the candidate: their jobs take a place before the others'
# name in the Sheet → its slugs at freehire (one employer is often listed under several)
COMPANIES = {
    # Germany
    "Siemens": "siemens", "Siemens Healthineers": "siemens-healthineers", "Siemens Energy": "siemens-energy",
    "Siemens Mobility": "siemens-mobility", "SAP": "sap", "Bosch": "bosch-group bosch", "BMW Group": "bmw bmw-group",
    "Mercedes-Benz": "mercedes-benz mercedes-benz-group", "Volkswagen Group": "volkswagen-group", "Audi": "audi", "CARIAD": "cariad",
    "Continental": "continental", "Infineon": "infineon infineon-technologies", "Schaeffler": "schaeffler", "ZF": "zf-group",
    "thyssenkrupp": "thyssenkrupp", "BASF": "basf", "Bayer": "bayer", "Henkel": "henkel", "Merck": "merck", "Allianz": "allianz",
    "Munich Re": "munich-re", "Deutsche Bank": "deutsche-bank", "Commerzbank": "commerzbank", "Deutsche Telekom": "deutsche-telekom",
    "DHL": "dhl", "Airbus": "airbus", "adidas": "adidas", "PUMA": "puma", "Zalando": "zalando", "Delivery Hero": "delivery-hero",
    "TeamViewer": "teamviewer", "TRUMPF": "trumpf", "KUKA": "kuka", "Festo": "festo", "ZEISS": "zeiss",
    "Rohde & Schwarz": "rohde-schwarz", "ABB": "abb",
    # Netherlands
    "Philips": "philips", "ASML": "asml", "NXP": "nxp", "ING": "ing", "Booking.com": "booking booking-com", "Shell": "shell",
    # technology
    "Google": "google google-deepmind", "Microsoft": "microsoft", "Amazon": "amazon aws amazon-web-services", "Apple": "apple", "Meta": "meta",
    "IBM": "ibm", "Oracle": "oracle", "Salesforce": "salesforce", "NVIDIA": "nvidia", "Intel": "intel", "Qualcomm": "qualcomm",
    "Cisco": "cisco", "Dell": "dell dell-technologies", "HP": "hp", "HPE": "hpe hewlett-packard-enterprise", "Red Hat": "red-hat",
    "Workday": "workday", "Adobe": "adobe", "LinkedIn": "linkedin", "TikTok": "tiktok", "HubSpot": "hubspot", "Arm": "arm",
    "Analog Devices": "analog-devices", "Ericsson": "ericsson", "Nokia": "nokia", "Genesys": "genesys", "Uber": "uber",
    "Expedia Group": "expedia-group", "Samsung": "samsung", "Sony": "sony", "Sage": "sage",
    # consulting and IT services
    "Accenture": "accenture", "Deloitte": "deloitte", "PwC": "pwc", "EY": "ey", "KPMG": "kpmg", "Cognizant": "cognizant",
    "Infosys": "infosys", "TCS": "tcs tata-consultancy-services", "Atos": "atos", "CGI": "cgi", "NTT DATA": "ntt-data",
    # banks, payments, data
    "Mastercard": "mastercard", "Visa": "visa", "PayPal": "paypal", "Citi": "citi", "JPMorganChase": "jpmorganchase",
    "Goldman Sachs": "goldman-sachs", "Morgan Stanley": "morgan-stanley", "Bank of America": "bank-of-america",
    "BlackRock": "blackrock", "Fidelity Investments": "fidelity-investments", "HSBC": "hsbc", "Barclays": "barclays",
    "Lloyds Banking Group": "lloyds-banking-group", "NatWest Group": "natwest-group natwest", "Santander": "santander",
    "Revolut": "revolut", "Bank of Ireland": "bank-of-ireland", "LSEG": "lseg london-stock-exchange-group",
    "Bloomberg": "bloomberg", "Experian": "experian", "RELX": "relx",
    # health
    "Optum": "optum unitedhealth-group", "Medtronic": "medtronic", "Pfizer": "pfizer", "Johnson & Johnson": "johnson-johnson",
    "MSD": "msd", "AstraZeneca": "astrazeneca", "GSK": "gsk", "Novartis": "novartis", "Roche": "roche", "Sanofi": "sanofi",
    "AbbVie": "abbvie", "Boston Scientific": "boston-scientific", "Stryker": "stryker", "GE HealthCare": "ge-healthcare",
    # industry, telecoms, retail (UK / Ireland)
    "Vodafone": "vodafone", "BT Group": "bt-group bt", "Sky": "sky", "BBC": "bbc", "Rolls-Royce": "rolls-royce",
    "BAE Systems": "bae-systems", "Jaguar Land Rover": "jlr jaguar-land-rover", "Dyson": "dyson", "Tesco": "tesco",
    "Sainsbury's": "sainsburys", "Unilever": "unilever", "bp": "bp", "National Grid": "national-grid", "Thales": "thales",
    "Leonardo": "leonardo", "Kerry Group": "kerry-group", "Ryanair": "ryanair", "Honeywell": "honeywell",
    "Johnson Controls": "johnson-controls", "GE Vernova": "ge-vernova", "Hitachi": "hitachi hitachi-energy",
}
# the employer's own page before a job board's copy of it
COPIES = re.compile(r"linkedin|indeed|xing|eures|arbeitsagentur|englishjobs|jobgether|themuse|efinancialcareers|devitjobs|wttj", re.I)


def key(job):
    return f"{job['company'].lower()}|{careers.title_key(job)}"


def load_seen():
    try:
        return json.loads((score_jobs.DATA / "big_seen.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def remember(jobs):
    """These jobs were scored (or need German, or are closed): do not bring them again."""
    today = score_jobs.today_iso()
    oldest = (dt.date.fromisoformat(today) - dt.timedelta(days=SEEN_DAYS)).isoformat()
    data = {**{k: d for k, d in load_seen().items() if d >= oldest}, **{j["_big"]: today for j in jobs if j.get("_big")}}
    path = score_jobs.DATA / "big_seen.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def openings(slug, days, getter):
    """All recent openings of one employer, page by page."""
    for n in range(PAGES):
        time.sleep(GAP)
        r = getter({"company_slug": slug, "countries": ["de", "gb", "ie", "nl"], "posted_within_days": days, "limit": PAGE, "offset": n * PAGE,
                    "description_format": "text", "posting_language": "en"}) or {}
        data = r.get("data") or []
        yield from data
        if len(data) < PAGE or (r.get("meta") or {}).get("total", 0) <= (n + 1) * PAGE:
            return


def pick(jobs):
    """PLACES per country, PER_COMPANY per employer; FIRST ahead, then every employer's first job before
    anyone's second, newest first."""
    jobs = sorted(jobs, key=lambda j: j["posted"] or "", reverse=True)
    nth, ranked = {}, []
    for j in jobs:
        nth[j["company"]] = nth.get(j["company"], 0) + 1
        ranked.append((0 if j["company"] in FIRST else nth[j["company"]], j))
    ranked.sort(key=lambda x: x[0])
    out, left, per = [], dict(PLACES), {}
    for _, j in ranked:
        if left.get(j["country"], 0) and per.get(j["company"], 0) < PER_COMPANY:
            left[j["country"]] -= 1
            per[j["company"]] = per.get(j["company"], 0) + 1
            out.append(j)
    return out, len(jobs) - len(out)


def search(known=(), tracked=(), days=WINDOW, companies=None, getter=freehire.get, log=print):
    """{jobs, errors, raw, by_country, dropped}. known = url keys, tracked = indeed.key() of the Sheet's jobs. Never raises."""
    seen, found, raw, failed = load_seen(), {}, 0, []
    for name, slugs in (COMPANIES if companies is None else companies).items():
        for slug in slugs.split():
            try:
                for raw_job in openings(slug, days, getter):
                    raw += 1
                    job = freehire.to_job(raw_job)
                    if not job or job["country"] not in PLACES:
                        continue
                    job["company"] = name
                    if raw_job.get("source") == "eures":  # it adds the official occupation: "… (f/m/d) (Informatikkaufmann/-frau)"
                        job["title"] = re.sub(r"\s*\([^()]*\)\s*$", "", job["title"]) or job["title"]
                    k = key(job)
                    if k in seen or score_jobs.url_key(job["url"]) in known or indeed.key(job) in tracked:
                        continue
                    job["_big"], job["_copy"] = k, bool(COPIES.search(str(raw_job.get("source") or "")))
                    if k not in found or (found[k]["_copy"] and not job["_copy"]):
                        found[k] = job
            except Exception as e:  # outage / API change: report, never stop the run
                failed.append((name, str(e)[:80]))
    for j in found.values():
        del j["_copy"]
    jobs, dropped = pick(found.values())
    by_country = {c: sum(j["country"] == c for j in found.values()) for c in PLACES}
    errors = [f"{len(failed)} 個查詢失敗({failed[0][1]}):{'、'.join(dict.fromkeys(n for n, _ in failed))}"] if failed else []
    log(f"大公司: {len(COMPANIES if companies is None else companies)} 家共 {raw} 筆,{len(found)} 筆新的符合條件 {by_country},取 {len(jobs)} 筆評分"
        + (f",{len(failed)} 個查詢失敗" if failed else ""))
    return {"jobs": jobs, "errors": errors, "raw": raw, "by_country": by_country, "dropped": dropped}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=WINDOW)
    a = ap.parse_args(argv)
    lists = sorted((score_jobs.DATA / "runs").glob("*.known_urls.txt"))
    res = search(set(lists[-1].read_text(encoding="utf-8").split("\n")) if lists else set(), days=a.days)
    for j in res["jobs"]:
        print(f"{j['posted'] or '—'} · {j['company']} · {j['title']} · {j['city']} {j['country']} · {j['url']}")
    for e in res["errors"]:
        print("error:", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
