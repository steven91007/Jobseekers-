"""The Excel file and the Markdown summary."""
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

COLS = [("AI/CS 相關", 11), ("國家", 7), ("大學", 30), ("職缺", 70), ("刊登日", 12), ("截止日", 12), ("德語", 20), ("類型", 20), ("相關關鍵字", 38), ("日期來源", 11), ("連結", 60)]
FILL = {"高": "C6E7CE", "中": "FFF0C2"}


def sheet(wb, name, posts):
    ws = wb.create_sheet(name)
    ws.append([c for c, _ in COLS])
    for p in posts:
        ws.append([p["fit"], p["country"], p["university"], p["title"], p["posted"] or "未標示", p["deadline"] or "未標示", p["german"], p["kind"],
                   ", ".join(p["words"][:7]), p["posted_src"], p["url"]])
        n = ws.max_row
        for col in (4, 11):
            ws.cell(n, col).hyperlink = p["url"]
            ws.cell(n, col).font = Font(color="0563C1", underline="single")
        ws.cell(n, 4).alignment = Alignment(wrap_text=True, vertical="top")
        if p["fit"] in FILL:
            ws.cell(n, 1).fill = PatternFill("solid", fgColor=FILL[p["fit"]])
    style(ws, [w for _, w in COLS])


def style(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        c = ws.cell(1, i)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def write(res, posts, today, days, out):
    out.mkdir(parents=True, exist_ok=True)
    new, ai = [p for p in posts if p["recent"]], [p for p in posts if p["fit"] != "低"]
    wb = Workbook()
    wb.remove(wb.active)
    sheet(wb, f"近{days}天刊登", new)
    sheet(wb, "AI與資工相關", ai)
    sheet(wb, "全部開放中", posts)
    ws = wb.create_sheet("各校狀態")
    ws.append(["國家", "大學", "博士職缺", "狀態", "未列入的原因", "職缺頁"])
    for r in res:
        u = r["u"]
        link = u["urls"][0] if u["urls"][0].startswith("http") else ""
        ws.append(["荷蘭" if u["country"] == "NL" else "德國", u["name"], len(r["posts"]), r["status"], ", ".join(f"{k} {v}" for k, v in r["dropped"].items()), link])
    style(ws, [7, 34, 10, 50, 60, 70])
    x = out / f"phd_{today}.xlsx"
    wb.save(x)
    md = [f"# 德國、荷蘭博士職缺 {today}", "", f"{len(res)} 所大學;開放中 {len(posts)} 筆;近 {days} 天刊登 {len(new)} 筆。", ""]
    for name, rows in ((f"近 {days} 天刊登,AI/資工相關", [p for p in new if p["fit"] != "低"]), (f"近 {days} 天刊登,其他領域", [p for p in new if p["fit"] == "低"])):
        md += [f"## {name}({len(rows)})", ""] + [f"- {p['fit']} · {p['country']} {p['university']} · [{p['title'].replace('[', '(').replace(']', ')')}]({p['url']}) · 刊登 {p['posted'] or '首次出現'} · 截止 {p['deadline'] or '未標示'} · {p['german']}" for p in rows] + [""]
    m = out / f"phd_{today}.md"
    m.write_text("\n".join(md), encoding="utf-8")
    return [x, m]
