#!/usr/bin/env python3
"""Is a job posting still there? One plain GET, no model: prints {"state": "open" | "closed" | "unknown", "why": …}.

    python3 posting_check.py URL

closed   HTTP 404 twice, 410, a redirect to the job list, "no longer available" on the page, or a deadline that passed.
unknown  the page cannot be read this way (login, bot check, time-out, JavaScript, LinkedIn, Indeed): never called closed."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_jobs  # noqa: E402


def check(url, wait=4):
    for attempt in range(2):
        page = score_jobs.fetch_jd(url, timeout=15, retry_wait=3)
        if page is None:
            return {"state": "unknown", "why": "LinkedIn 不開放程式讀取"}
        if page.status == "expired":
            return {"state": "closed", "why": page.why}
        if page.why != "HTTP 404":
            return {"state": "open" if page.status == "ok" else "unknown", "why": page.why}
        if not attempt:
            time.sleep(wait)  # a 404 can be a short fault of the site: asked once more
    return {"state": "closed", "why": "網頁不存在(404)"}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(json.dumps(check(sys.argv[1]), ensure_ascii=False))
