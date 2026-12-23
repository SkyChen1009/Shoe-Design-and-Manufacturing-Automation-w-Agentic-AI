"""Round 5 workbook (2026-12-23): numbers and pictures side by side.

    python round5_summary.py     (first: writes round5/summary_rows.json, stats.json)
    python round5_xlsx.py        -> results/part_ablation/round5/round5_ablation.xlsx

Needs openpyxl and pillow only (pip install openpyxl; no CLIP, no GPU). Reads:
  round5/summary_rows.json, stats.json, shoes.json, representatives.json
  data/poll/<root>/<set>/p*.png                          the Your take group (reference)
  results/part_ablation/<design>/side/{i2d,r_side}.png    the shoe being evaluated
  results/part_ablation/<design>/style_polygon/<img>/loo_<part>.png, all_parts_filled.png
A missing picture leaves a note in its cell instead of failing.

Colours follow ablation_report.xlsx (round 3/4): blue = data copied from the JSON,
black = formula, green = formula that reads another sheet; R colour scale orange
(negative) -> white -> green (positive); rank 1 green fill; CLIP does not recognise
the root -> orange fill. Bold = interval entirely > 0.
"""
import io
import json
import os

import numpy as np
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.formatting.rule import ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from PIL import Image

import config as C

R5 = os.path.join(C.RESULTS, "round5")
POLL = os.path.join(C.REPO, "KanseiAgents", "data", "poll")
OUT = os.path.join(R5, "round5_ablation.xlsx")
ORDER = ['design_retro_slim_20261222-213802', 'design_retro_slim_20261223-001750',
         'design_classic_basic_20261223-003458', 'design_classic_elegant_20261223-005024',
         'design_fashionable_narrow_20261223-010500', 'design_fashionable_cool_20261223-011836',
         'design_minimal_sleek_20261223-012934', 'design_minimal_smooth_20261223-014127',
         'design_sporty_springy_20261223-015154', 'design_sporty_grippy_20261223-020456']
NO = {d: i for i, d in enumerate(ORDER, 1)}
PARTS = C.PARTS
ZH = {"upper": "鞋面", "vamp": "前幫", "toe_box": "鞋頭", "counter": "後跟", "eyelet": "鞋帶孔片", "sole": "鞋底"}
IMGS = (("r_side", "3D 側視"), ("i2d", "2D 設計圖"))
SIDE = {"i2d": "side/i2d.png", "r_side": "side/r_side.png"}
THUMB = 150                                     # picture size in px

F = "Arial"
base = Font(name=F, size=10)
small = Font(name=F, size=9)
grey = Font(name=F, size=8, color="808080")
bold = Font(name=F, size=10, bold=True)
title = Font(name=F, size=14, bold=True)
blue = Font(name=F, size=10, color="0000FF")
green = Font(name=F, size=10, color="008000")
hdr_fill = PatternFill("solid", fgColor="D9E1F2")
rank1_fill = PatternFill("solid", fgColor="C6EFCE")
orange_fill = PatternFill("solid", fgColor="FCE4D6")
pick_fill = PatternFill("solid", fgColor="FFF2CC")
thin = Side(style="thin", color="BFBFBF")
box = Border(left=thin, right=thin, top=thin, bottom=thin)
center = Alignment(horizontal="center", vertical="center", wrap_text=True)
wrap = Alignment(vertical="top", wrap_text=True)
SCALE = dict(start_type="min", start_color="F8CBAD", mid_type="num", mid_value=0,
             mid_color="FFFFFF", end_type="max", end_color="A9D08E")


def short(d):
    return d[7:].rsplit("_", 1)[0]


def header(ws, r, c, text, width=None):
    cell = ws.cell(r, c, text)
    cell.font, cell.fill, cell.border, cell.alignment = bold, hdr_fill, box, center
    if width:
        ws.column_dimensions[L(c)].width = width
    return cell


def put(ws, r, c, v, font=base, nf=None, align=center, border=True):
    cell = ws.cell(r, c, v)
    cell.font, cell.alignment = font, align
    if border:
        cell.border = box
    if nf:
        cell.number_format = nf
    return cell


# ── pictures ────────────────────────────────────────────────────────────
def on_white(path):
    im = Image.open(path).convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    bg.alpha_composite(im)
    return np.asarray(bg.convert("RGB"))


def fg_box(a):
    ys, xs = np.nonzero((a < C.BG_WHITE).any(-1))
    if not len(xs):
        return 0, 0, a.shape[1], a.shape[0]
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def square(a, bx, margin=0.05):
    """Same framing as yourtake.square: crop to box, pad to a white square."""
    x0, y0, x1, y1 = bx
    c = a[y0:y1, x0:x1]
    s = int(max(c.shape[:2]) * (1 + 2 * margin))
    out = np.full((s, s, 3), 255, np.uint8)
    oy, ox = (s - c.shape[0]) // 2, (s - c.shape[1]) // 2
    out[oy:oy + c.shape[0], ox:ox + c.shape[1]] = c
    return Image.fromarray(out)


def picture(ws, cell, path, bx=None, size=THUMB):
    """Put a square thumbnail at cell; bx = crop box to share across versions of one image.
    Returns the box used, or None when the file is missing."""
    if not os.path.exists(path):
        c = ws[cell]
        c.value = "（找不到圖）\n" + os.path.relpath(path, C.REPO).replace("\\", "/")
        c.font, c.alignment = grey, center
        return None
    a = on_white(path)
    bx = bx or fg_box(a)
    im = square(a, bx).resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    buf.seek(0)
    xl = XLImage(buf)
    xl.width = xl.height = size
    ws.add_image(xl, cell)
    return bx


def fix_heights(ws, header_rows=(), header_h=32, default_h=16):
    """Give every row an explicit height: rows left to auto-fit grow when rendered and
    push the anchored pictures off their cells (LibreOffice)."""
    for r in range(1, ws.max_row + 1):
        if ws.row_dimensions[r].height is None:
            ws.row_dimensions[r].height = header_h if r in header_rows else default_h
    ws.row_dimensions[1].height = 24


def picture_cells(ws, cols, row, width_px=THUMB):
    for c in cols:
        ws.column_dimensions[L(c)].width = width_px / 7 + 2
    ws.row_dimensions[row].height = width_px * 0.75 + 6


# ── data ────────────────────────────────────────────────────────────────
def load():
    def j(name):
        with open(os.path.join(R5, name), encoding="utf-8") as f:
            return json.load(f)
    return j("summary_rows.json"), j("stats.json"), j("shoes.json"), j("representatives.json")


def build():
    rows, st, shoes, reps = load()
    wb = Workbook()

    # ── 全部數據 ─────────────────────────────────────────────────────────
    D = "全部數據"
    wd = wb.active
    wd.title = D
    rows.sort(key=lambda r: (r["img"] != "i2d", NO[r["design"]], PARTS.index(r["part"])))
    cols = [("no", "#", 5, "0"), ("short", "鞋", 20, None), ("root", "root", 11, None),
            ("img", "圖", 8, None), ("part", "部件", 10, None), ("n_parts", "部件數", 7, "0"),
            ("area", "面積佔比", 9, "0.0%"),
            ("R", "機制1 R", 10, "0.00000"), ("R_lo", "R 下界", 10, "0.00000"),
            ("R_hi", "R 上界", 10, "0.00000"), ("R_rank", "R 排名", 7, "0"),
            ("LOO", "text LOO", 10, "0.00000"), ("LOO_lo", "LOO 下界", 10, "0.00000"),
            ("LOO_hi", "LOO 上界", 10, "0.00000"), ("LOO_rank", "LOO 排名", 7, "0"),
            ("phi", "text Shapley φ", 10, "0.00000"), ("phi_lo", "φ 下界", 10, "0.00000"),
            ("phi_hi", "φ 上界", 10, "0.00000"),
            ("rank1", "#1 次數", 7, "0"), ("n", "設定數", 7, "0"),
            ("p_own", "CLIP 自己 root 機率", 10, "0.00"), ("top", "CLIP 判成", 11, None),
            ("text_reference_only", "text 只當參考", 9, None), ("design", "設計資料夾", 40, None)]
    same = '=COUNTIFS($D$3:$D$999,D{r},${c}$3:${c}$999,">"&{c}{r})+(COUNTIFS($D$3:$D$999,D{r},${c}$3:${c}$999,{c}{r})+1)/2'
    form = [("R ×10⁻³", "=H{r}*1000", "0.0"), ("LOO ×10⁻³", "=L{r}*1000", "0.0"),
            ("R ÷ 面積", "=H{r}/G{r}", "0.000"), ("R 顯著>0", "=I{r}>0", None),
            ("LOO 顯著>0", "=M{r}>0", None),
            ("面積排名（同圖）", same.replace("{c}", "G"), "0.0"),
            ("R 排名（同圖）", same.replace("{c}", "H"), "0.0"),
            ("LOO 排名（同圖）", same.replace("{c}", "L"), "0.0"),
            ("鍵（設計|圖）", '=X{r}&"|"&D{r}', None),
            ("鍵（設計|圖|R排名）", '=X{r}&"|"&D{r}&"|"&K{r}', None)]
    wd["A1"] = ("每雙鞋 × 每張圖 × 每個部件一列。A–X 欄抄自 round5/summary_rows.json（round5_summary.py 由各 "
                "round5/<design>/ablation.json 算出），藍字；Y 欄以後是公式。主設定：polygon 填補；機制 1 = base CLIP、"
                "對代表圖、64 增強平均，區間為 2.5–97.5%；text = 5 模板平均，區間為 BCa 95%。第 8 雙 minimal_smooth 為 5 部件"
                "（沒有 eyelet 列）。")
    wd["A1"].alignment = wrap
    wd.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(cols) + len(form))
    wd.row_dimensions[1].height = 42
    for j, (_k, h, w, _f) in enumerate(cols, 1):
        header(wd, 2, j, h, w)
    for j, (h, _f, _n) in enumerate(form, len(cols) + 1):
        header(wd, 2, j, h, 11)
    for i, r in enumerate(rows, 3):
        r = dict(r, no=NO[r["design"]], short=short(r["design"]))
        for j, (k, _h, _w, nf) in enumerate(cols, 1):
            c = wd.cell(i, j, r[k])
            c.font = blue
            if nf:
                c.number_format = nf
        for j, (_h, f, nf) in enumerate(form, len(cols) + 1):
            c = wd.cell(i, j, f.format(r=i))
            c.font = base
            if nf:
                c.number_format = nf
    N = len(rows) + 2
    wd.freeze_panes = "F3"
    wd.auto_filter.ref = f"A2:{L(len(cols) + len(form))}{N}"
    col = {k: L(j) for j, (k, *_x) in enumerate(cols, 1)}
    col.update({h: L(j) for j, (h, *_x) in enumerate(form, len(cols) + 1)})

    def rng(k):
        return f"{D}!${col[k]}$3:${col[k]}${N}"

    def crit(design_ref, img, part_ref):
        return f'{rng("design")},{design_ref},{rng("img")},"{img}",{rng("part")},{part_ref}'

    def lookup(key, design_ref, img, part_ref, blank="—"):
        cr = crit(design_ref, img, part_ref)
        return f'=IF(COUNTIFS({cr})=0,"{blank}",SUMIFS({rng(key)},{cr}))'

    def top_root(design_ref, img):
        return f'=INDEX({rng("top")},MATCH({design_ref}&"|{img}",{rng("鍵（設計|圖）")},0))'

    i2d_n = sum(r["img"] == "i2d" for r in rows)

    # ── matrix sheets ────────────────────────────────────────────────────
    def matrix(name, img, img_zh, key, label, sigkey, with_rank1):
        ws = wb.create_sheet(name)
        ws["A1"] = f"{label}，{img_zh}（{img}），×10⁻³"
        ws["A1"].font = title
        ws["A2"] = ("色階：橙（負）→ 白 → 綠（正）；粗體 = 區間整個 > 0；排名 1 綠底；— = 這雙鞋沒有這個部件"
                    "（第 8 雙為 5 部件）。綠字 = 從「全部數據」帶入的公式。")
        ws["A2"].alignment = wrap
        ws.merge_cells("A2:P2")
        ws.row_dimensions[2].height = 30
        header(ws, 4, 1, "#", 5)
        header(ws, 4, 2, "鞋", 20)
        header(ws, 4, 3, "設計資料夾", 14)
        for j, p in enumerate(PARTS):
            header(ws, 4, 4 + j, f"{p}\n{ZH[p]}", 11)
            header(ws, 4, 11 + j, f"{p}\n排名", 8)
            if with_rank1:
                header(ws, 4, 18 + j, f"{p}\n#1 次數", 8)
        ws.column_dimensions["J"].width = 2
        ws.column_dimensions["Q"].width = 2
        ws.row_dimensions[4].height = 30
        ws.cell(3, 4, "數值").font = bold
        ws.cell(3, 11, "排名（1 = 最大）").font = bold
        if with_rank1:
            ws.cell(3, 18, "16 種設定中排第 1 的次數").font = bold
        for i, d in enumerate(ORDER, 5):
            put(ws, i, 1, NO[d], border=False)
            put(ws, i, 2, short(d), align=Alignment(vertical="center"), border=False)
            put(ws, i, 3, d, font=grey, align=Alignment(vertical="center"), border=False)
            for j, p in enumerate(PARTS):
                v = put(ws, i, 4 + j, lookup(key, f"$C{i}", img, f'"{p}"'), font=green, nf="+0.0;-0.0;0.0")
                put(ws, i, 11 + j, f'=IF(ISNUMBER({v.coordinate}),RANK({v.coordinate},$D{i}:$I{i}),"—")')
                if with_rank1:
                    put(ws, i, 18 + j, lookup("rank1", f"$C{i}", img, f'"{p}"'), font=green)
                ws.conditional_formatting.add(v.coordinate, FormulaRule(
                    formula=[f'COUNTIFS({crit(f"$C{i}", img, chr(34) + p + chr(34))},{rng(sigkey)},TRUE)>0'],
                    font=Font(name=F, bold=True)))
        ws.conditional_formatting.add("D5:I14", ColorScaleRule(**SCALE))
        ws.conditional_formatting.add("K5:P14", FormulaRule(formula=["K5=1"], fill=rank1_fill))
        if with_rank1:
            ws.conditional_formatting.add("R5:W14", FormulaRule(
                formula=["AND(ISNUMBER(R5),R5=MAX($R5:$W5),R5>0)"], fill=rank1_fill))
        ws.freeze_panes = "D5"
        return ws

    for img, zh in IMGS:
        matrix(f"機制1_{'側視' if img == 'r_side' else '2D'}", img, zh, "R ×10⁻³",
               "機制 1（拿掉部件後和代表圖的相似度下降）", "R 顯著>0", True)
    for img, zh in IMGS:
        ws = matrix(f"textLOO_{'側視' if img == 'r_side' else '2D'}", img, zh, "LOO ×10⁻³",
                    "text-CLIP LOO（拿掉部件後 root 分數下降）", "LOO 顯著>0", False)
        for j, h in ((18, "CLIP 判成"), (19, "自己 root 機率"), (20, "text 結果")):
            header(ws, 4, j, h, 12)
        for i, d in enumerate(ORDER, 5):
            cr = crit(f"$C{i}", img, '"upper"')
            put(ws, i, 18, top_root(f"$C{i}", img), font=green)
            put(ws, i, 19, f"=AVERAGEIFS({rng('p_own')},{cr})", font=green, nf="0.00")
            put(ws, i, 20, f'=IF(COUNTIFS({cr},{rng("text_reference_only")},TRUE)>0,"只當參考","可用")', font=green)
        ws.conditional_formatting.add("R5:T14", FormulaRule(formula=['$T5="只當參考"'], fill=orange_fill))

    # ── 統計 ─────────────────────────────────────────────────────────────
    ws = wb.create_sheet("統計")
    ws["A1"] = "跨鞋統計（十雙鞋；第 8 雙 eyelet 不計，所以 eyelet 是 9 雙）"
    ws["A1"].font = title
    heads = ["圖", "部件", "鞋數", "平均面積佔比", "機制1 平均 R ×10⁻³", "R ÷ 面積 平均", "R 顯著>0 鞋數",
             "#1 次數合計", "LOO 平均 ×10⁻³", "LOO 顯著>0 鞋數", "LOO 顯著>0（只算 CLIP 認得的鞋）"]
    for j, h in enumerate(heads, 1):
        header(ws, 3, j, h, 13 if j > 2 else 10)
    ws.row_dimensions[3].height = 45
    r = 4
    for img, zh in IMGS:
        for p in PARTS:
            c = f'{rng("img")},"{img}",{rng("part")},"{p}"'
            vals = [zh, p, f"=COUNTIFS({c})", f"=AVERAGEIFS({rng('area')},{c})",
                    f"=AVERAGEIFS({rng('R ×10⁻³')},{c})", f"=AVERAGEIFS({rng('R ÷ 面積')},{c})",
                    f"=COUNTIFS({c},{rng('R 顯著>0')},TRUE)", f"=SUMIFS({rng('rank1')},{c})",
                    f"=AVERAGEIFS({rng('LOO ×10⁻³')},{c})", f"=COUNTIFS({c},{rng('LOO 顯著>0')},TRUE)",
                    f"=COUNTIFS({c},{rng('LOO 顯著>0')},TRUE,{rng('text_reference_only')},FALSE)"]
            fmts = [None, None, "0", "0.0%", "+0.0;-0.0", "0.000", "0", "0", "+0.0;-0.0", "0", "0"]
            for j, (v, nf) in enumerate(zip(vals, fmts), 1):
                put(ws, r, j, v, font=green if j > 2 else base, nf=nf)
            r += 1
    ws.conditional_formatting.add("E4:E15", ColorScaleRule(**SCALE))
    ws.conditional_formatting.add("I4:I15", ColorScaleRule(**SCALE))
    r += 1
    ws.cell(r, 1, "面積效應：Spearman ρ（部件面積佔比 vs 效果；同一張圖內所有鞋 × 部件）").font = bold
    r += 1
    for j, h in enumerate(["圖", "效果", "列數", "ρ（公式：排名的相關）", "p 值（Python scipy）"], 1):
        header(ws, r, j, h)
    r += 1
    spans = {"i2d": (3, 2 + i2d_n), "r_side": (3 + i2d_n, N)}
    for img, zh in IMGS:
        a, b = spans[img]
        for eff, rk, key in (("機制 1", "R 排名（同圖）", "spearman_area_R"),
                             ("text LOO", "LOO 排名（同圖）", "spearman_area_LOO")):
            ar = f"{D}!${col['面積排名（同圖）']}${a}:${col['面積排名（同圖）']}${b}"
            rr = f"{D}!${col[rk]}${a}:${col[rk]}${b}"
            put(ws, r, 1, zh)
            put(ws, r, 2, eff)
            put(ws, r, 3, f'=COUNTIFS({rng("img")},"{img}")', font=green)
            put(ws, r, 4, f"=CORREL({ar},{rr})", font=green, nf="0.00")
            put(ws, r, 5, st[img][key]["p"], font=blue, nf="0.0E+00")
            r += 1
    ws.cell(r, 1, "p 值是 scipy.stats.spearmanr 的結果（round5/stats.json），Excel 沒有對應函數，所以是固定值（藍字）。"
                  "ρ 用公式重算，和 stats.json 一致。").font = Font(name=F, size=9, italic=True)
    r += 2
    ws.cell(r, 1, "鞋面 vs 鞋底：面積小的那個反而 R 比較大（機制 1）").font = bold
    r += 1
    for j, h in enumerate(["#", "鞋", "圖", "鞋面面積", "鞋底面積", "鞋面 R ×10⁻³", "鞋底 R ×10⁻³", "小的贏？"], 1):
        header(ws, r, j, h)
    r += 1
    first = r
    for img, zh in IMGS:
        for d in ORDER:
            def g(key, p):
                return f'=SUMIFS({rng(key)},{rng("design")},"{d}",{rng("img")},"{img}",{rng("part")},"{p}")'
            put(ws, r, 1, NO[d])
            put(ws, r, 2, short(d))
            put(ws, r, 3, zh)
            for j, (k, p, nf) in enumerate((("area", "upper", "0.0%"), ("area", "sole", "0.0%"),
                                            ("R ×10⁻³", "upper", "+0.0;-0.0"), ("R ×10⁻³", "sole", "+0.0;-0.0")), 4):
                put(ws, r, j, g(k, p), font=green, nf=nf)
            put(ws, r, 8, f'=IF(OR(AND(D{r}<E{r},F{r}>G{r}),AND(E{r}<D{r},G{r}>F{r})),"是","")')
            r += 1
    ws.cell(r, 7, "合計").font = bold
    ws.cell(r, 8, f'=COUNTIF(H{first}:H{r - 1},"是")').font = bold
    for c_, w in zip("ABCDEFGHIJK", (10, 20, 10, 13, 13, 13, 13, 13, 13, 13, 16)):
        ws.column_dimensions[c_].width = w

    # ── 圖片：每雙鞋一張 ──────────────────────────────────────────────────
    def group_photos(s):
        rep = reps["roots"][s["root"]]["groups"][s["group"]]["rep"]
        gd = os.path.join(POLL, s["root"], s["group"])
        keys = sorted(f[:-4] for f in os.listdir(gd) if f.endswith(".png")) if os.path.isdir(gd) else []
        return rep, [(k, os.path.join(gd, k + ".png")) for k in keys]

    pic_sheets = []
    for d in ORDER:
        s = shoes[d]
        name = f"圖{NO[d]:02d}_{short(d)}"[:31]
        pic_sheets.append(name)
        ws = wb.create_sheet(name)
        ws.sheet_view.zoomScale = 85
        ws["A1"] = f"#{NO[d]} {short(d)}（{s['root']} / {s['feature']}）：參考圖與待評估的鞋，含各部件的消融"
        ws["A1"].font = title
        ws["A2"] = d
        ws["A2"].font = grey
        ws.column_dimensions["A"].width = 14
        # reference row
        rep, photos = group_photos(s)
        put(ws, 4, 1, "參考圖（" + s["group"] + "）", font=bold, border=False)
        ws.cell(4, 1).fill = hdr_fill
        picture_cells(ws, range(2, 10), 5)
        for j, (k, path) in enumerate(photos, 2):
            tag = ("代表圖・選圖" if k == rep and k in s["picks"] else "代表圖" if k == rep
                   else "選圖" if k in s["picks"] else "未選")
            c = put(ws, 4, j, f"{k}　{tag}", font=bold if tag != "未選" else small)
            if tag != "未選":
                c.fill = pick_fill
            picture(ws, f"{L(j)}5", path)
        ws.cell(6, 2, "代表圖 = 該組 5 張展示圖的 medoid（機制 1 的比較對象）；選圖 = 生成這雙鞋時在 UI 選的圖。").font = small
        # each view: full + 6 parts removed + all removed
        r = 8
        for img, zh in IMGS:
            cr_img = img
            put(ws, r, 1, f"{zh}\n（{img}）", font=bold, border=False)
            ws.cell(r, 1).fill = hdr_fill
            labels = ["原圖"] + [f"拿掉 {p}\n{ZH[p]}" for p in PARTS] + ["六部件全拿掉"]
            for j, lab in enumerate(labels, 2):
                header(ws, r, j, lab)
            picture_cells(ws, range(2, 10), r + 1)
            sd = os.path.join(C.RESULTS, d, "style_polygon", img)
            bx = picture(ws, f"B{r + 1}", os.path.join(C.RESULTS, d, SIDE[img]))
            for j, p in enumerate(PARTS, 3):
                picture(ws, f"{L(j)}{r + 1}", os.path.join(sd, f"loo_{p}.png"), bx)
            picture(ws, f"I{r + 1}", os.path.join(sd, "all_parts_filled.png"), bx)
            dref = f'"{d}"'
            for k, (lab, key, nf) in enumerate((("機制1 R ×10⁻³", "R ×10⁻³", "+0.0;-0.0;0.0"),
                                                 ("機制1 排名", "R_rank", "0"),
                                                 ("#1 次數 /16", "rank1", "0"),
                                                 ("text LOO ×10⁻³", "LOO ×10⁻³", "+0.0;-0.0;0.0"),
                                                 ("面積佔比", "area", "0.0%")), r + 2):
                put(ws, k, 1, lab, font=small, align=Alignment(vertical="center", wrap_text=True))
                put(ws, k, 2, "", border=True)
                for j, p in enumerate(PARTS, 3):
                    put(ws, k, j, lookup(key, dref, cr_img, f'"{p}"', blank="不分析"), font=green, nf=nf)
                put(ws, k, 9, "", border=True)
            rr = r + 2
            ws.conditional_formatting.add(f"C{rr}:H{rr}", ColorScaleRule(**SCALE))
            ws.conditional_formatting.add(f"C{rr + 1}:H{rr + 1}", FormulaRule(formula=[f"C{rr + 1}=1"], fill=rank1_fill))
            ws.conditional_formatting.add(f"C{rr + 3}:H{rr + 3}", ColorScaleRule(**SCALE))
            r += 9
        ws.cell(r - 1, 1, "R > 0 = 拿掉這個部件後，鞋和代表圖變得比較不像（這個部件讓鞋像參考圖）。"
                          "排名 1 綠底。第 8 雙的鞋帶孔片只有鬆緊帶，不分析（圖仍列出）。").font = small
        fix_heights(ws, header_rows=(4, 8, 17))
        ws.row_dimensions[4].height = 20

    # ── 圖片總覽 ────────────────────────────────────────────────────────
    ws = wb.create_sheet("圖片總覽")
    ws.sheet_view.zoomScale = 75
    ws["A1"] = "十雙鞋總覽：參考圖（代表圖與選圖）和待評估的鞋並排"
    ws["A1"].font = title
    ws["A2"] = ("每列一雙鞋。參考圖只放代表圖與選圖（最多 4 張）；完整 5 張與各部件的消融圖見各「圖NN_」工作表。"
                "最重要部件 = 機制 1、3D 側視、主設定的第 1 名。")
    ws["A2"].font = small
    hs = ["#", "鞋", "代表圖", "選圖", "選圖", "選圖", "2D 設計圖", "3D 側視", "最重要部件（3D 側視）", "CLIP 判成（3D 側視）"]
    for j, h in enumerate(hs, 1):
        header(ws, 4, j, h)
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["I"].width = 16
    ws.column_dimensions["J"].width = 14
    small_px = 120
    for i, d in enumerate(ORDER, 5):
        s = shoes[d]
        rep, photos = group_photos(s)
        pth = dict(photos)
        picture_cells(ws, range(3, 9), i, small_px)
        put(ws, i, 1, NO[d])
        put(ws, i, 2, f"{short(d)}\n{s['root']} / {s['group']}")
        picture(ws, f"C{i}", pth.get(rep, ""), size=small_px)
        others = [k for k in s["picks"] if k != rep][:3]
        for j, k in enumerate(others, 4):
            picture(ws, f"{L(j)}{i}", pth.get(k, ""), size=small_px)
        picture(ws, f"G{i}", os.path.join(C.RESULTS, d, SIDE["i2d"]), size=small_px)
        picture(ws, f"H{i}", os.path.join(C.RESULTS, d, SIDE["r_side"]), size=small_px)
        put(ws, i, 9, f'=INDEX({rng("part")},MATCH("{d}|r_side|1",{rng("鍵（設計|圖|R排名）")},0))', font=green)
        put(ws, i, 10, top_root(f'"{d}"', "r_side"), font=green)
        for j in range(3, 9):
            ws.cell(i, j).border = box
    header(ws, 4, 11, "root", 11)
    for i, d in enumerate(ORDER, 5):
        put(ws, i, 11, shoes[d]["root"], font=blue)
    ws.conditional_formatting.add("J5:J14", FormulaRule(formula=["$J5<>$K5"], fill=orange_fill))
    fix_heights(ws, header_rows=(4,))
    ws.freeze_panes = "C5"

    # ── 鞋款 ─────────────────────────────────────────────────────────────
    ws = wb.create_sheet("鞋款", 0)
    ws["A1"] = "十雙鞋（每個 root 兩雙，各由同一組 Your take 選圖生成）"
    ws["A1"].font = title
    hs = ["#", "鞋", "root", "feature", "Your take 組", "選圖", "代表圖", "CLIP 判成（3D 側視）",
          "自己 root 機率（3D 側視）", "text 結果", "部件數", "設計資料夾"]
    for j, h in enumerate(hs, 1):
        header(ws, 3, j, h, (5, 20, 11, 11, 10, 14, 10, 14, 12, 10, 7, 40)[j - 1])
    ws.row_dimensions[3].height = 32
    for i, d in enumerate(ORDER, 4):
        s = shoes[d]
        rep = reps["roots"][s["root"]]["groups"][s["group"]]["rep"]
        cr = crit(f"$L{i}", "r_side", '"upper"')
        for j, v in enumerate([NO[d], short(d), s["root"], s["feature"], s["group"], " ".join(s["picks"]), rep], 1):
            put(ws, i, j, v, font=blue if j > 2 else base)
        put(ws, i, 8, top_root(f"$L{i}", "r_side"), font=green)
        put(ws, i, 9, f"=AVERAGEIFS({rng('p_own')},{cr})", font=green, nf="0.00")
        put(ws, i, 10, f'=IF(COUNTIFS({cr},{rng("text_reference_only")},TRUE)>0,"只當參考","可用")', font=green)
        put(ws, i, 11, f'=COUNTIFS({rng("design")},$L{i},{rng("img")},"r_side")', font=green)
        put(ws, i, 12, d, font=blue, align=Alignment(vertical="center"))
    ws.conditional_formatting.add("H4:J13", FormulaRule(formula=['$J4="只當參考"'], fill=orange_fill))
    ws.cell(15, 1, "來源：round5/shoes.json（root、feature、組、選圖）、representatives.json（代表圖 = 該組 5 張展示圖的 "
                   "medoid）。橙底 = CLIP 沒把這雙鞋判成自己的 root，text 結果只當參考。").font = Font(name=F, size=9, italic=True)

    # ── 說明 ─────────────────────────────────────────────────────────────
    ws = wb.create_sheet("說明", 0)
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 110
    ws["A1"] = "部件級 Ablation 第五輪（2026-12-23）"
    ws["A1"].font = title
    lines = [
        ("報告", "results/part_ablation/REPORT.md（完整解讀與表格）"),
        ("產生方式", "python round5_summary.py，再 python round5_xlsx.py（KanseiAgents/agents/eval/part_ablation/）。"),
        ("鞋", "五個 root 各兩雙，共十雙；每雙由同一組 Your take 的 1–4 張選圖在 UI 生成。見「鞋款」。"),
        ("視角", "只看側視：i2d（2D 設計圖）與 r_side（3D 模型側視渲染）。"),
        ("主要指標：機制 1", "R = cos(E(原圖), E(代表圖)) − cos(E(拿掉部件), E(代表圖))。代表圖 = 該組 5 張展示圖的 medoid。"
                          "base OpenCLIP ViT-L-14、polygon（LaMa）填補、64 個增強平均；區間是 64 個增強的 2.5–97.5%"
                          "（量測範圍，不是抽樣區間）。"),
        ("#1 次數", "16 種設定（base / LoRA × polygon / mean / blur / white 填補 × 代表圖 / 選圖平均）中，"
                  "這個部件排第 1 的次數，當成穩健度。"),
        ("次要指標：text LOO", "v = 5 組模板的「root 句 − 一般句」相似度；LOO = v(全部) − v(拿掉部件)。區間是 5 個模板的 "
                            "BCa 95%。CLIP 沒把原圖判成自己 root 的鞋（10 雙中 5 雙），text 結果只當參考。"),
        ("單位", "R 與 LOO 在各表中 ×10⁻³。面積佔比 = 這個部件佔該圖所有分析部件像素的比例。"),
        ("第 8 雙 minimal_smooth", "白帆布懶人鞋，沒有鞋帶；eyelet 遮罩裡只有兩側鬆緊帶（約 1.5%）。用 5 部件分析：鬆緊帶"
                                 "在每張圖都保留不填補，排名、#1 次數、面積佔比只在 5 個部件之間算，text Shapley 重算成"
                                 "五人賽局。其他 5 部件的 LOO 不變。"),
        ("不設門檻", "只列大小、方向、區間與排名，不貼判定標籤。"),
        ("主要結論", "① 鞋面和鞋底幾乎總是前兩名：3D 側視鞋底 7/10 雙第 1、鞋面 3/10 雙第 1。② 鞋底最穩定："
                  "9/10 雙區間 > 0（鞋面 6/10）。③ 小部件（鞋頭、鞋帶孔片、後跟）在主設定下從沒排第 1。"
                  "④ 面積和效果中度相關（Spearman 2D 0.50、3D 0.60），但鞋面 vs 鞋底有 4/20 次是小的贏。"
                  "⑤ text LOO 方向一致，但只有 5 雙 CLIP 認得。"),
        ("工作表", "鞋款｜圖片總覽｜圖01–圖10（每雙鞋的參考圖與消融圖）｜機制1_側視｜機制1_2D｜textLOO_側視｜"
                "textLOO_2D｜統計｜全部數據"),
        ("顏色", "藍字 = 從 JSON 帶入的原始數據；黑字 = 公式；綠字 = 從其他工作表帶入的公式。R 色階：橙（負）→ 白 → 綠（正）；"
               "粗體 = 區間整個 > 0；排名 1 綠底；CLIP 認不出 root 橙底；參考圖中黃底 = 代表圖或選圖。"),
    ]
    for i, (k, v) in enumerate(lines, 3):
        ws.cell(i, 1, k).font = bold
        ws.cell(i, 1).alignment = wrap
        c = ws.cell(i, 2, v)
        c.font, c.alignment = base, wrap
        ws.row_dimensions[i].height = max(18, 15 * (len(v) // 70 + 1))

    # order: 說明, 鞋款, 圖片總覽, 圖01..10, matrices, 統計, 全部數據
    want = ["說明", "鞋款", "圖片總覽"] + pic_sheets + ["機制1_側視", "機制1_2D", "textLOO_側視", "textLOO_2D",
                                                     "統計", D]
    wb._sheets = [wb[n] for n in want]
    for s_ in wb.worksheets:
        s_.sheet_view.showGridLines = s_.title == D
        s_.page_setup.orientation = "landscape"
        s_.page_setup.fitToWidth = 1
        s_.page_setup.fitToHeight = 0
        s_.sheet_properties.pageSetUpPr.fitToPage = True
    wb.active = 0
    wb.save(OUT)
    print("wrote", OUT)


if __name__ == "__main__":
    build()
