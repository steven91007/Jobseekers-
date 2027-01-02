"""The Excel file and the Markdown summary."""
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .social import LINKS

COLS = [("評分", 7), ("AI/CS 相關", 11), ("國家", 7), ("來源類別", 13), ("大學/機構", 30), ("職缺", 70), ("刊登日", 12), ("截止日", 12), ("德語", 20), ("德語程度", 12), ("德語原文", 60), ("德語說明", 40), ("評分原因", 60), ("類型", 20), ("相關關鍵字", 38), ("日期來源", 11), ("連結", 60)]
FILL = {"高": "C6E7CE", "中": "FFF0C2"}


def sheet(wb, name, posts):
    ws = wb.create_sheet(name)
    ws.append([c for c, _ in COLS])
    for p in posts:
        ws.append([p["score"], p["fit"], p["country"], p["group"], p["university"], p["title"], p["posted"] or "未標示", p["deadline"] or "未標示", p["german"], safe(p["level"]), safe(p["quote"]), safe(p["why"]), safe(p["reasons"]), p["kind"],
                   ", ".join(p["words"][:7]), p["posted_src"], p["url"]])
        n = ws.max_row
        for col in (6, len(COLS)):
            ws.cell(n, col).hyperlink = p["url"]
            ws.cell(n, col).font = Font(color="0563C1", underline="single")
        ws.cell(n, 6).alignment = Alignment(wrap_text=True, vertical="top")
        if p["fit"] in FILL:
            ws.cell(n, 2).fill = PatternFill("solid", fgColor=FILL[p["fit"]])
    style(ws, [w for _, w in COLS])


def style(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        c = ws.cell(1, i)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def lead_sheets(wb, leads):
    ws = wb.create_sheet("社群貼文線索")
    ws.append(["AI/CS 相關", "國家", "日期", "平台", "發文者", "內容", "截止日", "貼文", "文中連結"])
    for p in leads:
        ws.append([p["fit"], p["country"], p["date"], p["platform"], safe(p["who"]), safe(p["text"][:600]), p["deadline"] or "未標示", p["url"], (p["links"] or [""])[0]])
        n = ws.max_row
        ws.cell(n, 6).alignment = Alignment(wrap_text=True, vertical="top")
        for col in (8, 9):
            if ws.cell(n, col).value:
                ws.cell(n, col).hyperlink = ws.cell(n, col).value
                ws.cell(n, col).font = Font(color="0563C1", underline="single")
        if p["fit"] in FILL:
            ws.cell(n, 1).fill = PatternFill("solid", fgColor=FILL[p["fit"]])
    style(ws, [11, 7, 12, 11, 24, 90, 12, 40, 50])
    ws = wb.create_sheet("自己點開搜尋")
    ws.append(["平台", "範圍", "連結"])
    for name, what, url in LINKS:
        ws.append([name, what, "開啟搜尋"])
        ws.cell(ws.max_row, 3).hyperlink = url
        ws.cell(ws.max_row, 3).font = Font(color="0563C1", underline="single")
    style(ws, [32, 20, 14])


def safe(s):
    """Text written by strangers: no control characters, never a formula."""
    s = ILLEGAL_CHARACTERS_RE.sub("", s)
    return "'" + s if s[:1] in tuple("=+-@") else s


def write(res, posts, today, days, out, leads=(), talk_status=None):
    out.mkdir(parents=True, exist_ok=True)
    new, ai = [p for p in posts if p["recent"]], [p for p in posts if p["fit"] != "低"]
    wb = Workbook()
    wb.remove(wb.active)
    sheet(wb, f"近{days}天刊登", new)
    sheet(wb, "AI與資工相關", ai)
    sheet(wb, "全部開放中", posts)
    leads = [{**p, "country": {"NL": "荷蘭", "DE": "德國"}[p["country"]]} for p in leads]
    lead_sheets(wb, leads)
    ws = wb.create_sheet("來源狀態")
    ws.append(["國家", "來源類別", "大學/機構", "博士職缺", "狀態", "未列入的原因", "職缺頁"])
    for r in res:
        u = r["u"]
        link = u["urls"][0] if u["urls"][0].startswith("http") else ""
        ws.append(["荷蘭" if u["country"] == "NL" else "德國", u["group"], u["name"], len(r["posts"]), r["status"], ", ".join(f"{k} {v}" for k, v in r["dropped"].items()), link])
    for name, st in (talk_status or {}).items():
        ws.append(["", "社群貼文", name, sum(p["platform"] == name for p in leads), st, "", ""])
    style(ws, [7, 13, 34, 10, 50, 60, 70])
    x = out / f"phd_{today}.xlsx"
    wb.save(x)
    md = [f"# 德國、荷蘭博士職缺 {today}", "", f"{len(res)} 個來源;開放中 {len(posts)} 筆;近 {days} 天刊登 {len(new)} 筆。", ""]
    for name, rows in ((f"近 {days} 天刊登,AI/資工相關", [p for p in new if p["fit"] != "低"]), (f"近 {days} 天刊登,其他領域", [p for p in new if p["fit"] == "低"])):
        md += [f"## {name}({len(rows)})", ""] + [f"- {str(p['score']) + '/10 · ' if p['score'] else ''}{p['fit']} · {p['country']} {p['university']} · [{p['title'].replace('[', '(').replace(']', ')')}]({p['url']}) · 刊登 {p['posted'] or '首次出現'} · 截止 {p['deadline'] or '未標示'} · {p['german']}{'(' + p['level'] + ')' if p['level'] else ''}{':「' + p['quote'] + '」' if p['quote'] else ''}" for p in rows] + [""]
    md += [f"## 社群貼文線索,近 30 天,AI/資工相關({sum(p['fit'] != '低' for p in leads)})", "", "未核對的貼文,請點開原文確認。", ""]
    md += [f"- {p['fit']} · {p['country']} · {p['date']} · {p['platform']} {p['who']} · {p['text'][:200].replace('[', '(').replace(']', ')')} · [貼文]({p['url']})" + (f" · [連結]({p['links'][0]})" if p["links"] else "") for p in leads if p["fit"] != "低"]
    md += ["", "## 自己點開搜尋(需要登入或手動)", ""] + [f"- [{name}:{what}]({url})" for name, what, url in LINKS] + [""]
    m = out / f"phd_{today}.md"
    m.write_text("\n".join(md), encoding="utf-8")
    return [x, m]
