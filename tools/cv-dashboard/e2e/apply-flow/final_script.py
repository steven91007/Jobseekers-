"""The applying flow of the 職缺 page, clicked through by a browser on a made-up stage (see plan.md, e2e/README.md)."""
import json
import time
import urllib.request
from pathlib import Path


def check_apply_flow(url: str, forms: str, mailbox: str, fills: int = 5, chromium: str = "") -> dict:
    """Click through the whole applying flow of the 職缺 page and check every critical point of plan.md.

    Args:
        url: the dashboard of a running stage, e.g. "http://127.0.0.1:51465". Never the real one.
        forms: the stage's server of application forms; GET /posts lists the companies that got an application.
        mailbox: the stage's fake Gmail; GET /sent lists the recipients of every mail.
        fills: how many forms are started together; 2-5. Default: 5.
        chromium: path of the Chromium to use; "" = the one of Playwright. Default: "".

    Returns:
        dict with keys ``passed`` (list of str) and ``failed`` (list of str), one entry per checked point.
    """
    from playwright.sync_api import sync_playwright

    here = Path(__file__).resolve().parent
    shots = here / "screenshots"
    shots.mkdir(exist_ok=True)
    log = here / "final_script_log.txt"
    log.write_text(f"step 0 params: url={url} forms={forms} mailbox={mailbox} fills={fills}\n")
    passed, failed, step = [], [], [0]

    def get(address):
        with urllib.request.urlopen(address, timeout=20) as r:
            return json.loads(r.read())

    def note(page, name, action):
        step[0] += 1
        with log.open("a") as f:
            f.write(f"step {step[0]} action: {action}\n")
        page.screenshot(path=str(shots / f"final_execution_{step[0]:02d}_{name}.png"))

    def check(cp, ok, what):
        (passed if ok else failed).append(f"{cp}: {what}")
        with log.open("a") as f:
            f.write(f"  {'ok  ' if ok else 'FAIL'} {cp} {what}\n")

    def until(f, seconds=30.0):
        end = time.time() + seconds
        while time.time() < end:
            if f():
                return True
            page.wait_for_timeout(150)
        return False

    def wide(p):
        return p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=chromium or None)
        context = browser.new_context(viewport={"width": 1280, "height": 1800}, locale="zh-TW")
        context.set_default_timeout(12_000)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        states = lambda: {f["jd"]: f["state"] for f in get(f"{url}/api/apply/fills")["fills"]}
        row = lambda jd: page.locator(f'[data-jd="{jd}"]')
        panel = page.get_by_role("region", name="自動填表", exact=True)

        # a second page in the background: it must make a notification of the browser itself
        behind = context.new_page()
        behind.add_init_script("""
          window.notes = [];
          window.Notification = class { constructor(t, o) { window.notes.push(t + ' | ' + o.body); } close() {} };
          Notification.permission = 'granted';
          Object.defineProperty(document, 'visibilityState', { get: () => 'hidden' });""")
        behind.goto(url, wait_until="domcontentloaded")
        page.bring_to_front()

        page.goto(url, wait_until="domcontentloaded")
        page.locator("[data-jd]").first.wait_for()
        panel.wait_for()
        text = panel.inner_text()
        check("CP1", "Fiktiv Logistics" in text and "需要登入" in text and "Attrappe Games" in text, "stuck fills of before are listed with the reason")
        check("CP1", "需要登入" in row("FiktivLogistics").inner_text(), "the row says it too")
        note(page, "list", "open the list")

        page.get_by_role("button", name="一次填多份").click()
        jds = [f["jd"] for f in page.evaluate("[...document.querySelectorAll('[data-jd]')].map((e) => ({jd: e.dataset.jd}))")]
        fresh = [j for j in jds if j not in ("FiktivLogistics", "AttrappeGames")]
        for jd in fresh[:fills]:
            row(jd).get_by_role("checkbox").check()
        if fills == 5:
            check("CP2", row(fresh[5]).get_by_role("checkbox").is_disabled(), "a sixth cannot be picked")
        note(page, "pick", f"pick {fills}")
        page.get_by_role("button", name=f"開始填 {fills} 份").click()
        together = until(lambda: sum(s == "running" for s in states().values()) == fills)
        check("CP3", together, f"{fills} fills run at the same moment")
        seen = until(lambda: page.locator("[data-jd]").get_by_text("填表中", exact=True).count() == fills, 5)
        check("CP3", seen, "every one of their rows says 填表中")
        note(page, "five-running", "start them together")
        if fills == 5:
            row(fresh[5]).get_by_role("button", name="自動填表").click()
            page.get_by_role("button", name="填寫表單(不送出)").click()
            check("CP4", until(lambda: row(fresh[5]).get_by_text("排隊填表 · 第 1 個").count() == 1, 6), "the sixth shows its place in the queue")
            note(page, "queued", "start a sixth")

        toast = page.locator(".toast").first
        toast.wait_for(timeout=60_000)
        check("CP5", "自動填表" in toast.inner_text() and toast.get_by_role("link").count() == 1, "a message says a fill is ready")
        done = until(lambda: sum(s == "filled_awaiting_confirm" for s in states().values()) == min(fills + 1, 6 if fills == 5 else fills), 90)
        check("CP5", done, "all of them end as waiting for the candidate")
        answers = [(f["jd"], f["blank"]) for f in get(f"{url}/api/apply/fills")["fills"] if f["state"] == "filled_awaiting_confirm"]
        check("CP13", all(n == 3 for _, n in answers), f"fills side by side never answer a question by accident {answers}")
        page.wait_for_timeout(800)
        check("CP5", page.locator(".toast").count() == 1, "one message for all of them")
        note(page, "toast", "wait for the message")
        notes = behind.evaluate("window.notes")
        check("CP6", any("自動填表好了" in n for n in notes), f"{len(notes)} notifications of the browser in the background page")
        bell = page.get_by_role("button", name="待處理")
        bell.click()
        page.get_by_role("region", name="待處理").get_by_role("link", name="補答案").first.wait_for()
        note(page, "bell", "open the bell")
        check("CP5", get(f"{forms}/posts") == [], "nothing was sent by filling")
        page.keyboard.press("Escape")

        one = fresh[0]
        panel.get_by_role("button", name="補答案").first.wait_for()
        name = row(one).locator(".sub-company").inner_text()
        panel.get_by_role("button", name=f"補答案 {name}").click()
        desk = row(one).locator(".desk")
        desk.get_by_text("要你回答").first.wait_for(timeout=20_000)
        page.wait_for_timeout(500)
        check("CP7", all(desk.get_by_role("region", name=n, exact=True).count() == 1 for n in ("文件", "填表並送出", "聯絡用人主管")), "documents, form and manager in one place")
        check("CP7", "#/app/" not in page.url, "still on the same page")
        note(page, "desk", "open the application from the panel")
        for question, option in (("I identify my ethnicity as", "A"), ("What gender do you identify as?", "Male"), ("Location (City)", "New Germany, Minnesota, United States")):
            desk.get_by_role("radiogroup", name=question).get_by_role("radio", name=option, exact=True).click()
            until(lambda: desk.get_by_role("radiogroup", name=question).locator("[aria-checked=true]").count() == 1 and desk.get_by_text("填入中…").count() == 0, 15)
        check("CP8", until(lambda: desk.get_by_text("必填", exact=True).count() == 0, 15), "no required question is left")
        check("CP8", until(lambda: row(one).locator(".sub-state").inner_text().strip() == "填好了,等你確認", 10), "the row knows it at once")
        note(page, "answered", "answer the open questions")
        desk.get_by_role("button", name="確認並送出").last.click()
        go = page.get_by_role("button", name="繼續…")
        check("CP9", go.is_disabled(), "the answers of the AI must be looked at first")
        page.get_by_label("我看過了").check()
        check("CP9", name in page.get_by_role("dialog").inner_text(), "the confirmation names the company")
        note(page, "confirm", "first confirmation")
        go.click()
        check("CP9", get(f"{forms}/posts") == [], "nothing is sent before the second confirmation")
        page.get_by_role("button", name="是,送出到").click()
        check("CP9", until(lambda: get(f"{forms}/posts") == [one.lower()], 40), "exactly this one form was sent")
        check("CP9", until(lambda: states()[one] == "submitted", 40), "the fill is marked as sent")
        check("CP9", until(lambda: row(one).locator("select").first.input_value() == "履歷送出", 40), "the row (and the Sheet) says it is sent")
        check("CP9", until(lambda: "沒有更新到" not in desk.inner_text() and "該列已設為" in desk.inner_text(), 20), "it says that the Sheet was updated")
        note(page, "sent", "send after two confirmations")

        hm = desk.get_by_role("region", name="用人主管", exact=True)
        hm.get_by_role("button", name="找用人主管").click()
        page.get_by_role("button", name="開始找").click()
        hm.get_by_text("Anna Muster", exact=True).wait_for(timeout=30_000)
        first = hm.locator(".hm-person").first
        check("CP10", "Anna Muster" in first.inner_text() and "最高分" in first.inner_text(), "the likely manager is first")
        first.get_by_role("button", name="找 Email").click()
        page.get_by_role("button", name="用免費網站找").click()
        until(lambda: first.get_by_role("button", name="寄履歷給這個人").is_enabled(), 30)
        hm.scroll_into_view_if_needed()
        note(page, "manager", "find the manager and an address")
        first.get_by_role("button", name="寄履歷給這個人").click()
        page.get_by_role("button", name="依履歷寫草稿").click()
        until(lambda: page.locator("#hm-text").input_value() != "", 30)
        page.get_by_role("button", name="下一步:確認內容").click()
        page.get_by_role("button", name="確認,先寄第 1 個").wait_for()
        check("CP10", get(f"{mailbox}/sent") == [], "no mail before the confirmation")
        note(page, "mail-check", "look at the mail before it goes")
        page.get_by_role("button", name="確認,先寄第 1 個").click()
        check("CP10", until(lambda: len(get(f"{mailbox}/sent")) == 1, 30), "one mail was sent")
        first.get_by_text("已寄出,等看有沒有退信").first.wait_for(timeout=15_000)
        note(page, "mail-sent", "send it")

        page.evaluate("window.scrollTo(0, 0)")
        panel.get_by_role("button", name="不再提醒 Fiktiv Logistics").click()
        check("CP11", until(lambda: "Fiktiv Logistics" not in panel.inner_text(), 10), "the stuck one is gone from the panel")
        note(page, "put-away", "put a stuck fill away")
        row("VitrineMedia").get_by_role("button", name="自動填表").click()
        box, start = page.get_by_role("dialog"), page.get_by_role("button", name="填寫表單(不送出)")
        check("CP14", "linkedin.com" in box.get_by_role("link", name="在 Chrome 打開職缺").get_attribute("href") and start.is_disabled(), "a LinkedIn job: open it in the own Chrome, no fill yet")
        field = box.get_by_label("申請頁的網址")
        field.fill("https://www.linkedin.com/jobs/view/1")
        check("CP14", start.is_disabled(), "a LinkedIn address is not taken")
        note(page, "portal", "a job on LinkedIn")
        field.fill(f"{forms}/vitrinemedia/jobs/1")
        start.click()
        check("CP14", until(lambda: states().get("VitrineMedia") == "filled_awaiting_confirm", 40), "filled from the company's address")

        page.evaluate("window.scrollTo(0, 0)")
        before = states()
        page.get_by_role("button", name="全部自動填").click()
        bulk = page.get_by_role("region", name="全部自動填")
        bulk.get_by_text("份可以自動填").wait_for()
        rest = [j for j in jds if before.get(j) in (None, "lost")]
        check("CP15", f"有 {len(rest)} 份可以自動填" in bulk.inner_text() and "不會送出" in bulk.inner_text(), f"it says how many it will fill {rest}")
        bulk.locator("summary").click()
        check("CP15", "Fiktiv Logistics" in bulk.inner_text() and "要先處理" in bulk.inner_text(), "the one that got stuck is left out, with the reason")
        check("CP15", states() == before, "nothing starts before the tap")
        note(page, "fill-all", "what 全部自動填 will do")
        sent = get(f"{forms}/posts")
        bulk.get_by_role("button", name="全部開始填").click()
        check("CP15", until(lambda: all(states().get(j) == "filled_awaiting_confirm" for j in rest), 60), "all of them are filled")
        check("CP15", get(f"{forms}/posts") == sent, "and none is sent")
        note(page, "fill-all-done", "after it")
        check("ALL", wide(page) <= 0, "desktop: nothing wider than the page")

        phone = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="zh-TW")
        small = phone.new_page()
        small.on("pageerror", lambda e: errors.append(str(e)))
        small.goto(url, wait_until="domcontentloaded")
        small.locator("[data-jd]").first.wait_for()
        small.get_by_role("region", name="自動填表", exact=True).wait_for()
        check("CP12", wide(small) <= 0, "phone list: nothing wider than the screen")
        note(small, "phone-list", "the list on a phone")
        small.get_by_role("region", name="自動填表", exact=True).get_by_role("button", name="補答案").first.tap()
        small.locator(".desk").get_by_text("要你回答").first.wait_for(timeout=20_000)
        small.wait_for_timeout(600)
        check("CP12", wide(small) <= 0, "phone desk: nothing wider than the screen")
        low = small.locator(".desk button:visible").evaluate_all("(l) => l.filter((b) => b.getBoundingClientRect().height < 36).map((b) => b.textContent.trim())")
        check("CP12", not low, f"phone desk: every button can be hit with a thumb {low}")
        note(small, "phone-desk", "an application on a phone")
        small.locator(".desk").get_by_role("region", name="聯絡用人主管").scroll_into_view_if_needed()
        note(small, "phone-desk-end", "the end of it")
        check("ALL", not errors, f"no script errors {errors[:2]}")
        browser.close()

    with log.open("a") as f:
        f.write(f"\nFINAL_RESPONSE: {len(passed)} passed, {len(failed)} failed\n")
    return {"passed": passed, "failed": failed}


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description=check_apply_flow.__doc__.splitlines()[0])
    ap.add_argument("--url", required=True, help="the dashboard of a running stage, never the real one")
    ap.add_argument("--forms", required=True, help="the stage's server of application forms")
    ap.add_argument("--mailbox", required=True, help="the stage's fake Gmail")
    ap.add_argument("--fills", type=int, default=5, help="how many forms are started together; 2-5")
    ap.add_argument("--chromium", default="", help="path of the Chromium to use; empty = the one of Playwright")
    result = check_apply_flow(**vars(ap.parse_args()))
    print("\n".join([f"ok   {p}" for p in result["passed"]] + [f"FAIL {p}" for p in result["failed"]]))
    sys.exit(1 if result["failed"] else 0)
