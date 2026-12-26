"""render_pack.py - draw the 面試預判包 PPTX (16:9, 14 slides) and the A4 one-pager PDF from render.json.

Runs under the project's Windows venv (python-pptx, playwright, pymupdf). From WSL call it through build_pack.sh:
    build_pack.sh render <render.json> <out_dir>      -> <pptx> + <pdf> named in render.json
    build_pack.sh preview <deck.pptx> <out_dir>       -> slides.pdf + slide-NN.png (LibreOffice + PyMuPDF)
Text boxes shrink their font (estimate from layout.width) until the text fits; a box that still overflows at its
minimum size is reported as OVERFLOW (exit 0; `pack.py check` budgets normally prevent it). The PDF is re-rendered
with a smaller scale until it is exactly one A4 page.
"""
import html, json, math, os, subprocess, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import layout  # noqa: E402

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "references" / "onepager.html"
BG, CARD, SHADE, DARK, ACCENT, WHITE, GREY = "F3DCD1", "FFF5F0", "E8D5CC", "1D1D1D", "C86B54", "FFFFFF", "7A6A64"
SANS, SERIF, EA = "Calibri", "Cambria", "Microsoft JhengHei"
SOFFICE = r"C:\Program Files\LibreOffice\program\soffice.exe"
REPORT = {"shrunk": [], "overflow": []}
CAT = {"A": "Business Impact 業務影響", "B": "Adoption & Usage 採用率", "C": "Quality & Reliability 品質可靠性",
       "D": "Cost Efficiency 成本效率", "E": "Enablement & Scale 賦能規模化"}


# ---------------------------------------------------------------- pptx primitives
def _p():
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
    from pptx.oxml.ns import qn
    return locals()


P = None


def rgb(h):
    return P["RGBColor"].from_string(h)


def shape(slide, x, y, w, h, fill=CARD, line=DARK, radius=0.06, lw=1.5):
    s = slide.shapes.add_shape(P["MSO_SHAPE"].ROUNDED_RECTANGLE, P["Inches"](x), P["Inches"](y), P["Inches"](w), P["Inches"](h))
    s.adjustments[0] = radius
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = P["Pt"](lw)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    s.text_frame.text = ""
    return s


def need_height(paras, w_in, size, spacing):
    """Estimated text height in inches for paragraphs (list of runs) at font `size` in a box w_in wide."""
    usable = (w_in - 0.1) * 72
    lines = 0
    for runs in paras:
        txt = "".join(r[0] for r in runs)
        for seg in txt.split("\n"):
            wu = layout.width(seg) * size
            lines += max(1, math.ceil(wu / usable * 1.04))
    return (lines * size * 1.2 * spacing + len(paras) * size * 0.25) / 72


def text(slide, x, y, w, h, paras, size=11, min_size=8, color=DARK, font=SANS, bold=False, italic=False,
         anchor="top", align="l", spacing=1.0, name=""):
    """paras: str | list of paragraphs; a paragraph is str or list of (text, {color,bold,italic,font,size_rel})."""
    if isinstance(paras, str):
        paras = [paras]
    paras = [[(p, {})] if isinstance(p, str) else p for p in paras]
    s0 = size
    while size > min_size and need_height(paras, w, size, spacing) > h:
        size -= 0.5
    if size < s0:
        REPORT["shrunk"].append(f"{name or paras[0][0][0][:24]}: {s0}->{size}pt")
    if need_height(paras, w, size, spacing) > h * 1.02:
        REPORT["overflow"].append(f"{name or paras[0][0][0][:24]} (needs {need_height(paras, w, size, spacing):.2f}in, box {h:.2f}in)")
    tb = slide.shapes.add_textbox(P["Inches"](x), P["Inches"](y), P["Inches"](w), P["Inches"](h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = P["MSO_AUTO_SIZE"].NONE
    for side in ("margin_left", "margin_right"):
        setattr(tf, side, P["Inches"](0.05))
    tf.margin_top = tf.margin_bottom = P["Inches"](0.03)
    tf.vertical_anchor = {"top": P["MSO_ANCHOR"].TOP, "mid": P["MSO_ANCHOR"].MIDDLE, "bottom": P["MSO_ANCHOR"].BOTTOM}[anchor]
    for i, runs in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = {"l": P["PP_ALIGN"].LEFT, "c": P["PP_ALIGN"].CENTER}[align]
        para.line_spacing = spacing
        para.space_after = P["Pt"](size * 0.25)
        for t, st in runs:
            r = para.add_run()
            r.text = t
            f = r.font
            f.size = P["Pt"](size * st.get("size_rel", 1))
            f.bold = st.get("bold", bold)
            f.italic = st.get("italic", italic)
            f.color.rgb = rgb(st.get("color", color))
            f.name = st.get("font", font)
            rpr = r._r.get_or_add_rPr()
            for tag in ("a:ea", "a:cs"):
                el = rpr.find(P["qn"](tag))
                if el is None:
                    el = rpr.makeelement(P["qn"](tag), {})
                    rpr.append(el)
                el.set("typeface", EA)
    return tb


def pill(slide, x, y, w, h, label, size=11):
    shape(slide, x, y, w, h, fill=DARK, line=DARK, radius=0.3, lw=1)
    text(slide, x, y, w, h, label, size=size, color=WHITE, bold=True, anchor="mid", align="c", name="pill")


def new_slide(prs, n, total):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb(BG)
    text(s, 8.9, 5.3, 0.9, 0.25, f"{n} / {total}", size=8, color=GREY, align="l", name="pageno")
    return s


def header(s, label, black, accent=""):
    text(s, 0.5, 0.18, 9.0, 0.3, label, size=12, color=ACCENT, bold=True, name="label")
    text(s, 0.5, 0.47, 9.0, 0.66, [[(black, {}), (accent, {"color": ACCENT, "italic": True})]], size=26, min_size=18,
         font=SERIF, bold=True, anchor="mid", name="title")


def takeaway(s, t):
    if t:
        text(s, 0.5, 5.0, 8.3, 0.36, [[("✦  ", {"color": ACCENT}), (t, {})]], size=12.5, min_size=9, bold=True, anchor="mid", name="takeaway")


def lab(t):
    return (t, {"color": ACCENT, "bold": True})


def q(t):
    return (t, {"italic": True, "font": SERIF})


# ---------------------------------------------------------------- slides
def build_pptx(m, out):
    global P
    P = _p()
    prs = P["Presentation"]()
    prs.slide_width, prs.slide_height = P["Emu"](9144000), P["Emu"](5143500)
    pk, t = m["pack"], m["times"]
    qs, fe = pk["questions"], pk["fears"]
    co_short = m["company"].split()[0]
    TOTAL = 14
    COL = [0.5 + i * 3.05 for i in range(3)]
    CW, Y0, CH = 2.9, 1.3, 3.6
    n = 0

    def slide():
        nonlocal n
        n += 1
        return new_slide(prs, n, TOTAL)

    # 1 cover
    s = slide()
    text(s, 0.5, 0.35, 9, 0.32, "面試預判包 · INTERVIEW PACK" + ("  ·  TEST INVITE" if m["test"] else ""), size=12, color=ACCENT, bold=True)
    text(s, 0.5, 0.75, 9, 0.88, m["company"], size=40, min_size=26, font=SERIF, bold=True, anchor="mid", name="company")
    text(s, 0.5, 1.58, 9, 0.62, m["title"], size=28, min_size=18, font=SERIF, bold=True, italic=True, color=ACCENT, anchor="mid", name="role")
    text(s, 0.5, 2.22, 9, 0.38, pk["cover"]["team_city"], size=16, min_size=11, name="team_city")
    shape(s, 0.5, 2.75, 9, 1.75)
    text(s, 0.72, 2.88, 8.6, 1.5, [[lab("面試時間　"), (t["line"], {})], [lab("這一關　　"), (pk["cover"]["round_line"], {})],
                                    [lab("後續關卡　"), (pk["cover"]["process_line"], {})]], size=14, min_size=10, spacing=1.15,
         anchor="mid", name="cover card")
    text(s, 0.5, 4.68, 9, 0.45, [[("✦  ", {"color": ACCENT}), (pk["cover"]["quote"], {})]], size=13, min_size=9, bold=True, anchor="mid", name="quote")

    # 2 game plan
    s = slide()
    header(s, "戰略 · GAME PLAN", "開場前必讀：", "三個作戰判斷")
    for i, g in enumerate(pk["game_plan"]):
        x = COL[i]
        shape(s, x, Y0, CW, CH)
        pill(s, x + 0.22, Y0 + 0.2, 0.62, 0.3, f"0{i + 1}")
        text(s, x + 0.2, Y0 + 0.6, CW - 0.4, 0.85, g["head"], size=14, min_size=10.5, bold=True, anchor="mid", name=f"gp{i} head")
        text(s, x + 0.2, Y0 + 1.5, CW - 0.4, CH - 1.65, g["why"], size=11, min_size=8.5, spacing=1.1, name=f"gp{i} why")
    takeaway(s, pk["game_plan_takeaway"])

    # 3-4 metrics
    def metric_card(s, x, k):
        mm = pk["metrics"][k]
        shape(s, x, Y0, CW, CH)
        text(s, x + 0.2, Y0 + 0.15, CW - 0.4, 0.5, f"{k} · {CAT[k]}", size=12.5, min_size=10, color=ACCENT, bold=True, anchor="mid", name=f"m{k} cat")
        text(s, x + 0.2, Y0 + 0.7, CW - 0.4, 1.3, ["· " + x_ for x_ in mm["kpis"]], size=11, min_size=8.5, bold=True, name=f"m{k} kpis")
        text(s, x + 0.2, Y0 + 2.05, CW - 0.4, CH - 2.15, mm["how"], size=10.5, min_size=8.5, spacing=1.1, name=f"m{k} how")
    s = slide()
    header(s, "模組一 · METRICS 預測（上）", "上任後，你會被", "什麼數字衡量")
    for i, k in enumerate("ABC"):
        metric_card(s, COL[i], k)
    takeaway(s, pk["metrics"]["takeaway"])
    s = slide()
    header(s, "模組一 · METRICS 預測（下）", "JD 沒寫，", "但一定會被考")
    for i, k in enumerate("DE"):
        metric_card(s, COL[i], k)
    shape(s, COL[2], Y0, CW, CH, fill=SHADE)
    hid = pk["metrics"]["hidden"]
    text(s, COL[2] + 0.2, Y0 + 0.15, CW - 0.4, CH - 0.3,
         [[("💡 兩個隱形考核", {"bold": True, "color": ACCENT})]] + [[(h["head"] + "：", {"bold": True}), (h["text"], {})] for h in hid],
         size=11, min_size=8.5, spacing=1.1, name="hidden")

    # 5 deliverables
    s = slide()
    header(s, "模組二 · 交付物預測", "入職後 30 / 90 / 180 天 ", "要交出什麼")
    for i, k in enumerate(("30", "90", "180")):
        x, dd = COL[i], pk["deliverables"][k]
        shape(s, x, Y0, CW, CH)
        pill(s, x + 0.22, Y0 + 0.2, 0.8, 0.32, f"{k} 天")
        text(s, x + 0.2, Y0 + 0.65, CW - 0.4, 1.6, ["· " + it for it in dd["items"]], size=11, min_size=8.5, spacing=1.1, name=f"d{k} items")
        text(s, x + 0.2, Y0 + 2.3, CW - 0.4, CH - 2.4, [[("掛鉤：", {"bold": True}), (dd["hook"], {})]], size=10.5, min_size=8.5,
             color=ACCENT, spacing=1.1, name=f"d{k} hook")
    takeaway(s, pk["deliverables"]["takeaway"])

    # 6 behavioural
    s = slide()
    header(s, "模組三 · 猜題與追問樹（1/3）", "行為題：", "兩個主打故事")
    for i, b in enumerate(qs["behavioural"]):
        x, w = 0.5 + i * 4.6, 4.4
        shape(s, x, Y0, w, CH)
        text(s, x + 0.2, Y0 + 0.12, w - 0.4, 0.6, f"Q{i + 1} · {b['q']}" + (f"（{b['tag']}）" if b.get("tag") else ""), size=12.5,
             min_size=9.5, bold=True, anchor="mid", name=f"b{i} q")
        text(s, x + 0.2, Y0 + 0.78, w - 0.4, 1.2, b["flow"], size=10.5, min_size=8.5, spacing=1.1, name=f"b{i} flow")
        paras = [[lab("關鍵詞  "), (" · ".join(b["keywords"]), {})]]
        paras += [[lab(f"追問 {j + 1}  "), (f"「{f_['q']}」→ {f_['a']}", {})] for j, f_ in enumerate(b["followups"])]
        text(s, x + 0.2, Y0 + 2.02, w - 0.4, CH - 2.12, paras, size=10, min_size=8, spacing=1.05, name=f"b{i} tree")
    takeaway(s, qs["behavioural_takeaway"])

    # 7 situational
    s = slide()
    header(s, "模組三 · 猜題與追問樹（2/3）", "情境題：", "判斷力考場")
    for i, sq in enumerate(qs["situational"]):
        x = COL[i]
        shape(s, x, Y0, CW, CH)
        text(s, x + 0.2, Y0 + 0.12, CW - 0.4, 0.72, f"Q{i + 3} · {sq['q']}", size=12, min_size=9.5, bold=True, anchor="mid", name=f"s{i} q")
        text(s, x + 0.2, Y0 + 0.88, CW - 0.4, 1.25, sq["framework"], size=10.5, min_size=8.5, spacing=1.1, name=f"s{i} fw")
        text(s, x + 0.2, Y0 + 2.15, CW - 0.4, CH - 2.25,
             [[(" · ".join(sq["keywords"]), {"color": ACCENT, "bold": True})],
              [lab("追問 "), (f"「{sq['followup']['q']}」→ {sq['followup']['a']}", {})]], size=10, min_size=8, spacing=1.05, name=f"s{i} tree")
    takeaway(s, qs["situational_takeaway"])

    # 8 motivation
    s = slide()
    header(s, "模組三 · 猜題與追問樹（3/3）", "動機題：", "上場前必須換掉的答案" if qs["motivation"]["original"]["conflict"] else "把檔案上的答案講得更準")
    mo, w = qs["motivation"], 4.4
    o = mo["original"]
    shape(s, 0.5, Y0, w, CH)
    if o["from"] == "none":
        head, body, tail = "○  檔案上沒有動機題答案", "10_interview.json 與 cover letter 都沒有可用的 why-us 答案；直接用右邊版本。", ""
    else:
        head = ("✗  你檔案裡的原版" if o["conflict"] else "✓  你檔案裡的原版") + f"（{o['from']}）"
        body, tail = o["text"], (("→ " + o["why"]) if o.get("why") else "")
    text(s, 0.7, Y0 + 0.12, w - 0.4, 0.5, head, size=13, min_size=10, bold=True, color=ACCENT if o["conflict"] else DARK, anchor="mid", name="mo head")
    text(s, 0.7, Y0 + 0.68, w - 0.4, 1.75, [[q(body)]], size=11, min_size=8.5, spacing=1.1, name="mo text")
    if tail:
        text(s, 0.7, Y0 + 2.5, w - 0.4, CH - 2.6, tail, size=11, min_size=8.5, bold=True, spacing=1.1, name="mo why")
    shape(s, 5.1, Y0, w, CH)
    text(s, 5.3, Y0 + 0.12, w - 0.4, 0.5, f"✓  修正版 Why {co_short}" if o["conflict"] else f"✓  上場版 Why {co_short}", size=13, min_size=10,
         bold=True, color=ACCENT, anchor="mid", name="mo2 head")
    text(s, 5.3, Y0 + 0.68, w - 0.4, CH - 0.8, [f"{i + 1}. {c}" for i, c in enumerate(mo["corrected"])] + [[(mo["logistics"], {"bold": True})]],
         size=11, min_size=8.5, spacing=1.1, name="mo corrected")
    takeaway(s, "反問三題：" + " · ".join(qs["asks"]))

    # 9 english
    s = slide()
    header(s, "恐懼專區（1/3）· 你最怕的題目", "「英文是罩門」：", "句型庫拆彈")
    e, w = fe["english"], 4.4
    shape(s, 0.5, Y0, w, CH + 0.35)
    text(s, 0.7, Y0 + 0.12, w - 0.4, 1.55, [[lab("心態層")], e["mindset"]], size=11, min_size=8.5, spacing=1.1, name="en mindset")
    text(s, 0.7, Y0 + 1.72, w - 0.4, CH - 1.5, [[lab("60 秒自介（練 10 次）")], [q(f"\"{e['intro_60s']}\"")]], size=10.5, min_size=8,
         spacing=1.05, name="en intro")
    shape(s, 5.1, Y0, w, CH + 0.35)
    paras = [[lab("戰術層：救場句型（背到反射）")]]
    for r in e["rescue"]:
        paras.append([(r["when"], {"bold": True})])
        paras += [[q(f"\"{p_}\"")] for p_ in r["phrases"]]
    text(s, 5.3, Y0 + 0.12, w - 0.4, CH + 0.1, paras, size=11, min_size=8.5, spacing=1.05, name="en rescue")

    # 10 conflict + abroad
    s = slide()
    header(s, "恐懼專區（2/3）", "衝突題 與 ", "「憑什麼去國外」")
    c, ab = fe["conflict"], fe["abroad"]
    shape(s, 0.5, Y0, w, CH + 0.35)
    paras = [[("Q · 你有跟同事起過衝突嗎？", {"bold": True, "size_rel": 1.12})], [(c["advice"], {"bold": True})], [lab("候選素材（上場前確認事實）")]]
    paras += [f"{chr(65 + i)}. {x}" for i, x in enumerate(c["candidates"])]
    paras += [[lab("骨架："), (c["skeleton"], {})], [lab("收尾："), q(c["closer"])]]
    text(s, 0.7, Y0 + 0.12, w - 0.4, CH + 0.1, paras, size=11, min_size=8.5, spacing=1.05, name="conflict")
    shape(s, 5.1, Y0, w, CH + 0.35)
    paras = [[("Q · 沒有海外工作經驗，憑什麼來國外？", {"bold": True, "size_rel": 1.12})], [(ab["reframe"], {"bold": True})],
             [q(f"\"{ab['quote']}\"")], [lab("主動補刀（簽證／到職）：")], [(ab["visa"], {})]]
    text(s, 5.3, Y0 + 0.12, w - 0.4, CH + 0.1, paras, size=11, min_size=8.5, spacing=1.05, name="abroad")

    # 11 senior
    s = slide()
    header(s, "恐懼專區（3/3）", "「Senior 該有什麼能力」：", "30 秒答案")
    sn = fe["senior"]
    shape(s, 0.5, Y0, 9, 1.55)
    text(s, 0.7, Y0 + 0.1, 8.6, 1.35, [[q(f"\"{sn['answer']}\"")]], size=12, min_size=9, spacing=1.1, anchor="mid", name="senior answer")
    for i, pl in enumerate(sn["pillars"]):
        x = COL[i]
        shape(s, x, Y0 + 1.72, CW, CH - 1.72)
        text(s, x + 0.2, Y0 + 1.82, CW - 0.4, 0.42, pl["name"], size=13, min_size=10, color=ACCENT, bold=True, anchor="mid", name=f"pillar{i}")
        text(s, x + 0.2, Y0 + 2.28, CW - 0.4, CH - 2.4, [[("證據：", {"bold": True}), (pl["evidence"], {})]], size=10.5, min_size=8.5,
             spacing=1.1, name=f"pillar{i} ev")
    takeaway(s, sn["takeaway"])

    # 12 interviewer
    s = slide()
    iv = pk["interviewer"]
    header(s, "情報 · INTERVIEWER", "面試官情報：", iv["name"] or "面試官未知")
    shape(s, 0.5, Y0, w, CH + 0.35)
    if iv["facts"]:
        paras = [[lab("公開可查證的背景" + (f"（{iv['title']}）" if iv.get("title") else ""))]]
        for f_ in iv["facts"]:
            paras.append([("· " + f_["text"], {})])
            paras.append([(f_["url"], {"color": GREY, "size_rel": 0.8})])
    else:
        paras = [[lab("面試官未知：依角色推估" + (f"（{iv['title']}）" if iv.get("title") else ""))],
                 "邀請沒有給姓名，所以這裡不寫任何個人背景。拿到姓名後，用公開的專業來源（LinkedIn 標題、公司部落格、GitHub、演講）補上並附網址。"]
    paras.append([("⚠ " + iv["note"], {"bold": True})])
    text(s, 0.7, Y0 + 0.12, w - 0.4, CH + 0.1, paras, size=11, min_size=8, spacing=1.05, name="iv facts")
    shape(s, 5.1, Y0, w, CH + 0.35)
    text(s, 5.3, Y0 + 0.12, w - 0.4, CH + 0.1, [[lab("對面試的三個意義")]] + [f"{i + 1}. {x}" for i, x in enumerate(iv["meaning"])],
         size=11, min_size=8.5, spacing=1.1, name="iv meaning")

    # 13 company
    s = slide()
    header(s, f"情報 · COMPANY（查核日 {m['researched']}）", "公司情報速覽", "（附來源）")
    for i, (ci, sl) in enumerate(zip(pk["company_intel"], m["src_labels"])):
        x = COL[i]
        shape(s, x, Y0, CW, CH)
        pill(s, x + 0.22, Y0 + 0.2, 1.0, 0.32, ci["label"], size=10.5)
        text(s, x + 0.2, Y0 + 0.65, CW - 0.4, 2.0, ci["text"], size=11, min_size=8.5, spacing=1.1, name=f"co{i}")
        text(s, x + 0.2, Y0 + 2.7, CW - 0.4, CH - 2.8, "來源：" + sl, size=9, min_size=7, color=ACCENT, italic=True, name=f"co{i} src")
    takeaway(s, pk["company_takeaway"])

    # 14 one-pager
    s = slide()
    op = pk["onepager"]
    header(s, "模組四 · ONE-PAGER", "上場前 10 分鐘 ", "速讀版")
    shape(s, 0.5, 1.2, 9, 0.82)
    text(s, 0.7, 1.24, 8.6, 0.74, [[lab("Positioning  "), q(f"\"{op['positioning']}\"")]], size=11, min_size=8.5, anchor="mid", name="op pos")
    for i, (h, items, kw) in enumerate((("3 個必提 Metrics", op["metrics"], False), ("3 個故事掛鉤", op["hooks"], False),
                                        ("5 個高頻關鍵詞", op["keywords"], True))):
        x = COL[i]
        shape(s, x, 2.12, CW, 1.72)
        text(s, x + 0.2, 2.18, CW - 0.4, 0.35, h, size=11.5, min_size=9, color=ACCENT, bold=True, anchor="mid", name=f"op{i} h")
        text(s, x + 0.2, 2.55, CW - 0.4, 1.22, [[q("· " + it)] if kw else "· " + it for it in items], size=10.5, min_size=8, spacing=1.0, name=f"op{i}")
    shape(s, 0.5, 3.94, 9, 1.0)
    text(s, 0.7, 3.98, 8.6, 0.92, [[lab("必背三句  "), (" ｜ ".join(op["must_say"]), {})],
                                    [lab("行前檢查  "), (t["short"] + " ✓　" + "　".join(op["checklist"]), {})]],
         size=10.5, min_size=8, spacing=1.05, anchor="mid", name="op bottom")
    text(s, 0.5, 5.02, 8.3, 0.3, disclaimer(m), size=8.5, min_size=7, color=ACCENT, italic=True, name="disclaimer")
    prs.save(out)


def disclaimer(m):
    return (f"本準備包的經歷素材均來自你的經歷庫、已送出的履歷與確認紀錄，未虛構任何經歷。外部資訊均可查證，查核日 {m['researched']}。"
            + ("（測試邀請）" if m["test"] else ""))


# ---------------------------------------------------------------- one-pager PDF
def e(t):
    return html.escape(str(t or ""))


def onepager_html(m, scale):
    pk, t = m["pack"], m["times"]
    qs, fe, op, iv = pk["questions"], pk["fears"], pk["onepager"], pk["interviewer"]
    li = lambda xs, cls="": "".join(f"<li class='{cls}'>{e(x)}</li>" for x in xs)  # noqa: E731
    qrows = "".join(f"<div class='qrow'><span class='qpill'>Q{i}</span><b>{e(x['q'])}</b><span>{e(x['a'])}</span></div>"
                    for i, x in enumerate(op["quick_questions"], 1))
    en, cf, ab, sn = fe["english"], fe["conflict"], fe["abroad"], fe["senior"]
    rescue = en["rescue"][0]["phrases"][0] if en["rescue"] else ""
    fear12 = (f"<p><b>英文罩門</b>：{e(en['mindset'])} 救場句：<i class='en'>\"{e(rescue)}\"</i></p>"
              f"<div class='shade'><b>衝突題</b>：{e(cf['advice'])} {e(cf['candidates'][0])}。收尾：<i class='en'>\"{e(cf['closer'])}\"</i></div>")
    fear34 = (f"<p><b>憑什麼去國外</b>：<i class='en'>\"{e(ab['quote'])}\"</i> 補刀：{e(ab['visa'])}</p>"
              f"<div class='shade'><b>Senior 定義</b>：" + "；".join(f"<i class='en'>{e(p['name'])}</i>（{e(p['evidence'])}）"
                                                               for p in sn["pillars"]) + "</div>")
    if iv["facts"]:
        ivh = f"面試官 · {e(iv['name'])}（公開可查證）"
        ivb = "<br>".join(e(f["text"]) for f in iv["facts"]) + "<br>" + "<br>".join(f"{i}. {e(x)}" for i, x in enumerate(iv["meaning"], 1))
    else:
        ivh = "面試官 · 未知（依角色推估）"
        ivb = "<br>".join(f"{i}. {e(x)}" for i, x in enumerate(iv["meaning"], 1))
    co = "；".join(f"{e(c['text'])}（{e(sl)}）" for c, sl in zip(pk["company_intel"], m["src_labels"]))
    body = f"""
<div class="kicker">面試預判包 · ONE-PAGER · 上場前 10 分鐘速讀{' · TEST INVITE' if m['test'] else ''}</div>
<h1><span class="co">{e(m['company'])}</span> <span class="role">{e(m['title'])}</span></h1>
<div class="meta">{e(t['line'])} · {e(pk['cover']['round_line'])} · {e(pk['cover']['process_line'])}<br>✦ {e(pk['cover']['quote'])}</div>
<div class="card"><h3>POSITIONING（開場 60 秒的骨幹，練 10 次）</h3><p class="en big">"{e(op['positioning'])}"</p></div>
<div class="grid3">
 <div class="card"><h3>3 個必提 METRICS</h3><ul>{li(op['metrics'])}</ul></div>
 <div class="card"><h3>3 個故事掛鉤</h3><ul>{li(op['hooks'])}</ul></div>
 <div class="card"><h3>5 個高頻關鍵詞</h3><ul class="kw">{li(op['keywords'], 'en')}</ul></div>
</div>
<div class="card"><h3>猜題速覽（追問永遠指向：數字怎麼來 · 你個人貢獻 · 如果失敗了呢）</h3>{qrows}</div>
<div class="grid2">
 <div class="card"><h3>恐懼拆彈 ①②</h3>{fear12}</div>
 <div class="card"><h3>恐懼拆彈 ③④</h3>{fear34}</div>
</div>
<div class="grid3">
 <div class="card"><h3>{ivh}</h3><p>{ivb}</p><p class="warn">⚠ {e(iv['note'])}</p></div>
 <div class="card"><h3>公司情報（查核日 {e(m['researched'])}）</h3><p>{co}</p><p><b>{e(pk['company_takeaway'])}</b></p></div>
 <div class="card"><h3>反問三題＋行前檢查</h3><ul>{li(qs['asks'])}</ul>
   <div class="shade">{e(t['short'])} ✓　{'　'.join(e(x) for x in op['checklist'])}</div></div>
</div>
<div class="foot">{e(disclaimer(m))}</div>"""
    tpl = TEMPLATE.read_text(encoding="utf-8")
    return tpl.replace("{{SCALE}}", f"{scale:.2f}").replace("{{TITLE}}", e(f"面試預判包 {m['company']}")).replace("{{BODY}}", body)


def build_pdf(m, out):
    import pymupdf
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_page()
        scale, pages = 1.0, 0
        while scale >= 0.66:
            page.set_content(onepager_html(m, scale), wait_until="load")
            page.pdf(path=str(out), format="A4", print_background=True, margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})
            pages = pymupdf.open(str(out)).page_count
            if pages == 1:
                break
            scale = round(scale - 0.04, 2)
        b.close()
    if pages != 1:
        sys.exit(f"ERROR one-pager is {pages} pages even at scale {scale}: shorten the onepager / fears texts")
    print(f"pdf    -> {out} (1 page, scale {scale:.2f})")


# ---------------------------------------------------------------- preview
def preview(pptx, outdir):
    import pymupdf
    outdir.mkdir(parents=True, exist_ok=True)
    if not Path(SOFFICE).exists():
        sys.exit(f"LibreOffice not found at {SOFFICE}")
    subprocess.run([SOFFICE, "--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(pptx)], check=True,
                   capture_output=True, timeout=240)
    pdf = outdir / (pptx.stem + ".pdf")
    doc = pymupdf.open(str(pdf))
    for i, pg in enumerate(doc, 1):
        pg.get_pixmap(dpi=110).save(str(outdir / f"slide-{i:02d}.png"))
    print(f"preview -> {outdir} ({doc.page_count} slides as PNG)")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "render" and len(sys.argv) == 4:
        m = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        out = Path(sys.argv[3])
        build_pptx(m, out / m["pptx"])
        print(f"pptx   -> {out / m['pptx']} (14 slides)")
        if REPORT["shrunk"]:
            print(f"fit: {len(REPORT['shrunk'])} box(es) shrunk: " + "; ".join(REPORT["shrunk"][:12]))
        for o in REPORT["overflow"]:
            print("OVERFLOW", o)
        build_pdf(m, out / m["pdf"])
        return
    if cmd == "preview" and len(sys.argv) == 4:
        preview(Path(sys.argv[2]), Path(sys.argv[3]))
        return
    sys.exit(__doc__)


if __name__ == "__main__":
    main()
