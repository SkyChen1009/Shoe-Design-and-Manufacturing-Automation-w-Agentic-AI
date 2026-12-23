"""Round 5 Excel report: the Your take picks, the evaluated shoes and every part-ablation image side by side.

    python round5_report.py        -> results/part_ablation/round5/ablation_report_round5.xlsx

Side views only (2D design + 3D side render), main setting = polygon fill, base CLIP, compared
with the representative pick (mechanism 1); text-CLIP LOO is the supplement.
"""
import json
import os
import tempfile

import numpy as np
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.formatting.rule import ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image
from scipy.stats import spearmanr

import config as C

R5 = os.path.join(C.RESULTS, "round5")
POLL = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "data", "poll"))
OUT = os.path.join(R5, "ablation_report_round5.xlsx")
THUMBS = os.path.join(tempfile.gettempdir(), "round5_report_thumbs")   # only needed until the save

SKIP = {"design_retro_slim_20261222-212810"}          # first pilot attempt, replaced by 213802
PARTS = ["upper", "vamp", "toe_box", "counter", "eyelet", "sole"]
PART_ZH = {"upper": "鞋身側片（quarter）", "vamp": "前幫（含鞋舌）", "toe_box": "鞋頭",
           "counter": "後跟片（含領口 collar）", "eyelet": "鞋眼片", "sole": "鞋底（中底＋大底）"}
IMG_ZH = {"i2d": "2D 設計圖", "r_side": "3D 側視"}
NOTES = {
    "design_retro_slim_20261222-213802": "鞋底 13/16。CLIP 認不出 retro（2D 判 classic），文字 LOO 只當參考。",
    "design_retro_slim_20261223-001750": "鞋底 13/16。素色鞋身＋膠底，辨識度在鞋底；CLIP 判 sporty（認不出）。",
    "design_classic_basic_20261223-003458": "鞋底 10、鞋身 5。2D 鞋身與鞋底接近，3D 鞋底較強；CLIP 認出 classic。",
    "design_classic_elegant_20261223-005024": "鞋身 7、鞋底 7（單張選圖）。CLIP 判 minimal。",
    "design_fashionable_narrow_20261223-010500": "鞋身 7、後跟 4。2D 鞋身強、3D 鞋底強；CLIP 判 minimal。",
    "design_fashionable_cool_20261223-011836": "鞋身 16/16：Z 形飾條在鞋身側片。CLIP 判 sporty / retro。",
    "design_minimal_sleek_20261223-012934": "鞋身 13、鞋底 3。CLIP 認出 minimal。",
    "design_minimal_smooth_20261223-014127": "鞋身 10、鞋底 5（單張選圖）。懶人鞋：eyelet 一欄其實是鬆緊帶（約 1.3%），不和其他鞋比。",
    "design_sporty_springy_20261223-015154": "鞋底 12、鞋身 4：厚白中底最有辨識度。CLIP 認出 sporty（0.85）。",
    "design_sporty_grippy_20261223-020456": "鞋身 16/16：W 形 TPU 片在鞋身側片。CLIP 認出 sporty。",
}

# ---------- style (copied from the round 4 report) ----------
ARIAL = "Arial"
F_TITLE = Font(name=ARIAL, size=14, bold=True)
F_B = Font(name=ARIAL, size=10, bold=True)
F_N = Font(name=ARIAL, size=10)
F_S = Font(name=ARIAL, size=9, color="595959")
F_HEAD = Font(name=ARIAL, size=10, bold=True, color="FFFFFF")
FILL_SEC = PatternFill("solid", fgColor="D9E1F2")
FILL_HEAD = PatternFill("solid", fgColor="1F3864")
FILL_SHOE = PatternFill("solid", fgColor="FCE4D6")
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
THIN = Side(style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def put(ws, ref, v, font=F_N, fill=None, align=None, fmt=None, border=None):
    c = ws[ref]
    c.value = v
    c.font = font
    if fill: c.fill = fill
    if align: c.alignment = align
    if fmt: c.number_format = fmt
    if border: c.border = border
    return c


def head_row(ws, row, labels, col0=1):
    for i, t in enumerate(labels):
        put(ws, f"{get_column_letter(col0 + i)}{row}", t, F_HEAD, FILL_HEAD, CENTER, border=BOX)


# ---------- data ----------
def load():
    shoes = json.load(open(os.path.join(R5, "shoes.json"), encoding="utf-8"))
    out = []
    for n, (D, s) in enumerate([(k, v) for k, v in shoes.items() if k not in SKIP], 1):
        ab = json.load(open(os.path.join(R5, D, "ablation.json"), encoding="utf-8"))
        al = json.load(open(os.path.join(C.RESULTS, D, "side", "align.json"), encoding="utf-8"))
        first, nset = {p: 0 for p in PARTS}, 0
        for img in ab["images"]:
            for model in ("base", "lora"):
                for fill in ab["fills"]:
                    for r in ab["mech1"]:
                        if (r["model"], r["fill"], r["image"], r["reference"]) == (model, fill, img, "representative") \
                                and r["part"] != "all" and r.get("R_rank") == 1:
                            first[r["part"]] += 1
                    nset += 1
        rows = []
        for img in ab["images"]:
            m = {r["part"]: r for r in ab["mech1"] if (r["model"], r["fill"], r["reference"], r["image"])
                 == ("base", "polygon", "representative", img)}
            t = {r["part"]: r for r in ab["text"] if r["fill"] == "polygon" and r["image"] == img}
            for part in PARTS + ["all"]:
                a, b = m[part], t[part]
                rows.append(dict(img=img, part=part, area=b.get("area_frac"),
                                 R=a["R_mean"] * 1e3, R_lo=a["R_lo"] * 1e3, R_hi=a["R_hi"] * 1e3, R_rank=a.get("R_rank"),
                                 LOO=b["LOO"] * 1e3, LOO_lo=(b.get("LOO_lo") or 0) * 1e3, LOO_hi=(b.get("LOO_hi") or 0) * 1e3,
                                 LOO_rank=b.get("LOO_rank"), shap=None if b.get("shapley") is None else b["shapley"] * 1e3,
                                 rank1=first.get(part, ""), p_own=b["p_own_root"]))
        ck2d, ckside = s["checks"][0], s["checks"][-1]
        out.append(dict(n=n, design=D, root=s["root"], feature=s["feature"], group=s["group"], picks=s["picks"],
                        rep=ab["representative"], label=f"{n}. {s['root']} · {s['feature']} · {s['group']}",
                        ck2d=ck2d, ckside=ckside, iou=al["iou_full"], first=first, nset=nset, rows=rows,
                        context={c["image"]: c for c in ab["context"] if c["model"] == "base"}))
    return out


# ---------- thumbnails ----------
def fg_box(D, img):
    fg = np.asarray(Image.open(os.path.join(C.RESULTS, D, "side", f"{img}_fg.png")).convert("L")) > 127
    ys, xs = np.nonzero(fg)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    s = int(max(x1 - x0, y1 - y0) * 1.06)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    return cx - s // 2, cy - s // 2, cx - s // 2 + s, cy - s // 2 + s


def thumb(src, name, px, box=None):
    os.makedirs(THUMBS, exist_ok=True)
    dst = os.path.join(THUMBS, name + ".png")
    im = Image.open(src)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, "white")
        bg.alpha_composite(im)
        im = bg
    im = im.convert("RGB")
    if box:
        canvas = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), "white")
        canvas.paste(im.crop((max(box[0], 0), max(box[1], 0), min(box[2], im.width), min(box[3], im.height))),
                     (max(-box[0], 0), max(-box[1], 0)))
        im = canvas
    else:
        w, h = im.size
        s = max(w, h)
        canvas = Image.new("RGB", (s, s), "white")
        canvas.paste(im, ((s - w) // 2, (s - h) // 2))
        im = canvas
    im.resize((px * 2, px * 2), Image.LANCZOS).save(dst, optimize=True)
    return dst


def add_img(ws, path, anchor, px):
    x = XLImage(path)
    x.width = x.height = px
    ws.add_image(x, anchor)


def pick_path(root, ref):
    st, p = ref.split("/")
    return os.path.join(POLL, root, st, p + ".png")


def picks_montage(sh, px):
    ims = [Image.open(pick_path(sh["root"], f"{sh['group']}/{p}")).convert("RGBA") for p in sh["picks"]]
    k = len(ims)
    cols = 1 if k == 1 else 2
    rws = (k + cols - 1) // cols
    cell = 300
    canvas = Image.new("RGBA", (cols * cell, rws * cell), "white")
    for i, im in enumerate(ims):
        im.thumbnail((cell - 10, cell - 10))
        bg = Image.new("RGBA", im.size, "white"); bg.alpha_composite(im)
        canvas.paste(bg, ((i % cols) * cell + (cell - im.width) // 2, (i // cols) * cell + (cell - im.height) // 2))
    os.makedirs(THUMBS, exist_ok=True)
    p = os.path.join(THUMBS, f"{sh['n']:02d}_picks_src.png")
    canvas.convert("RGB").save(p)
    return thumb(p, f"{sh['n']:02d}_picks", px)


# ---------- sheets ----------
def detail_sheet(wb, shoes):
    ws = wb.create_sheet("明細")
    put(ws, "A1", "明細：每雙鞋 × 影像 × 部件（polygon 填補；機制 1 = base CLIP、對代表圖；數值 ×10⁻³）", F_TITLE)
    put(ws, "A2", "R = 拿掉部件後與代表圖相似度的下降；LOO = 拿掉部件後文字 CLIP 風格分數的下降；"
                  "第 1 名次數 = 該部件在 16 種設定（2 模型 × 4 填補 × 2 影像）裡排第 1 的次數。", F_S)
    cols = ["key", "鞋編號", "鞋", "root", "影像", "部件", "面積占鞋", "R", "R CI 下限", "R CI 上限", "R 排名",
            "LOO", "LOO CI 下限", "LOO CI 上限", "LOO 排名", "Shapley", "第 1 名次數（/16）", "CLIP 判自己 root 機率"]
    head_row(ws, 4, cols)
    r = 5
    for sh in shoes:
        for x in sh["rows"]:
            vals = [f"{sh['n']}|{x['img']}|{x['part']}", sh["n"], sh["label"], sh["root"], x["img"], x["part"],
                    x["area"], x["R"], x["R_lo"], x["R_hi"], x["R_rank"], x["LOO"], x["LOO_lo"], x["LOO_hi"],
                    x["LOO_rank"], x["shap"], x["rank1"] if x["part"] != "all" else None, x["p_own"]]
            for j, v in enumerate(vals, 1):
                c = ws.cell(r, j, v)
                c.font = Font(name=ARIAL, size=10, color="0000FF") if j >= 7 else F_N
                if j == 7 or j == 18: c.number_format = "0.0%"
                elif j in (8, 9, 10, 12, 13, 14, 16): c.number_format = "0.0;-0.0;0.0"
            r += 1
    for j, w in enumerate([22, 7, 30, 10, 8, 9, 9, 8, 9, 9, 7, 8, 9, 9, 7, 8, 12, 12], 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "G5"
    return r - 1


def lk(col, key, last):
    """INDEX/MATCH into 明細 by key."""
    return f'INDEX(明細!${col}$5:${col}${last},MATCH("{key}",明細!$A$5:$A${last},0))'


def ablation_sheet(wb, shoes, last):
    ws = wb.create_sheet("部件消融圖")
    PX = 150
    widths = {"A": 13, "B": 22, "C": 22}
    for i in range(4, 11):
        widths[get_column_letter(i)] = 22
    for k, v in widths.items():
        ws.column_dimensions[k].width = v
    put(ws, "A1", "部件消融圖：每雙鞋拿掉一個部件後長什麼樣子，以及分數掉多少", F_TITLE)
    put(ws, "A2", "B 欄 = 選圖（上：代表圖；下：全部選圖）。C 欄 = 原圖。D–I 欄 = 拿掉該部件（polygon 遮罩＋LaMa 補圖）。"
                  "J 欄 = 部件遮罩。R 越大 = 這個部件越讓鞋子像代表圖；綠色越深越大、紅色是負值；粗框 = 這雙鞋這張圖排第 1 的部件。", F_S,
        align=WRAP)
    ws.merge_cells("A2:J2")
    ws.row_dimensions[2].height = 30
    r = 4
    for sh in shoes:
        put(ws, f"A{r}", f"{sh['label']}　｜　選圖 {','.join(sh['picks'])}（代表 {sh['rep'].split('/')[1]}）　｜　"
                         f"像選圖 {sh['ck2d']['cos_picks']:.2f} vs 未選 {sh['ck2d']['cos_unpicked_same_root']:.2f}　｜　"
                         f"CLIP 判 {sh['root']} 的機率 2D {sh['ck2d']['p_root'][sh['root']]:.2f} / 3D {sh['ckside']['p_root'][sh['root']]:.2f}",
            F_B, FILL_SHOE)
        for col in range(2, 11):
            ws.cell(r, col).fill = FILL_SHOE
        r += 1
        head_row(ws, r, ["", "選圖", "原圖", *[f"拿掉 {p}" for p in PARTS], "部件遮罩"])
        r += 1
        for img in ("i2d", "r_side"):
            box = fg_box(sh["design"], img)
            ws.row_dimensions[r].height = PX * 0.75 + 4
            put(ws, f"A{r}", IMG_ZH[img], F_B, align=CENTER)
            tag = f"{sh['n']:02d}_{img}"
            if img == "i2d":
                add_img(ws, thumb(pick_path(sh["root"], sh["rep"]), f"{sh['n']:02d}_rep", PX), f"B{r}", PX)
            else:
                add_img(ws, picks_montage(sh, PX), f"B{r}", PX)
            add_img(ws, thumb(os.path.join(C.RESULTS, sh["design"], "side", f"{img}.png"), tag + "_orig", PX, box), f"C{r}", PX)
            for j, p in enumerate(PARTS):
                src = os.path.join(C.RESULTS, sh["design"], "style_polygon", img, f"loo_{p}.png")
                add_img(ws, thumb(src, f"{tag}_{p}", PX, box), f"{get_column_letter(4 + j)}{r}", PX)
            add_img(ws, thumb(os.path.join(C.RESULTS, sh["design"], "masks_polygon", f"overlay_{img}.png"),
                              tag + "_mask", PX, box), f"J{r}", PX)
            r += 1
            labels = [("R（×10⁻³）", "H", "0.0;-0.0;0.0"), ("95% 區間", None, None), ("R 排名", "K", "0"),
                      ("文字 LOO", "L", "0.0;-0.0;0.0"), ("面積占鞋", "G", "0.0%")]
            r_row, rank_row = r, r + 2
            for lab, col, fmt in labels:
                put(ws, f"A{r}", lab, F_B if lab.startswith("R（") else F_N, align=CENTER)
                put(ws, f"B{r}", "整雙＝六部件全拿掉" if lab.startswith("R（") else None, F_S, align=CENTER)
                for j, p in enumerate(["all"] + PARTS):
                    key = f"{sh['n']}|{img}|{p}"
                    ref = f"{get_column_letter(3 + j)}{r}"
                    if col is None:
                        f = f'=TEXT({lk("I", key, last)},"0.0")&" ~ "&TEXT({lk("J", key, last)},"0.0")'
                        put(ws, ref, f, F_S, align=CENTER)
                    elif p == "all" and col in ("K", "G"):
                        put(ws, ref, "—", F_S, align=CENTER)
                    else:
                        put(ws, ref, f"=IFERROR({lk(col, key, last)},\"\")", F_B if col == "H" else F_N, align=CENTER, fmt=fmt)
                r += 1
            rng = f"D{r_row}:I{r_row}"
            ws.conditional_formatting.add(rng, ColorScaleRule(start_type="num", start_value=-60, start_color="F8696B",
                                                              mid_type="num", mid_value=0, mid_color="FFFFFF",
                                                              end_type="num", end_value=120, end_color="63BE7B"))
            thick = Side(style="medium", color="000000")
            ws.conditional_formatting.add(rng, FormulaRule(formula=[f"D{rank_row}=1"],
                                                           border=Border(left=thick, right=thick, top=thick, bottom=thick)))
        firsts = "、".join(f"{p} {v}" for p, v in sorted(sh["first"].items(), key=lambda x: -x[1]) if v)
        put(ws, f"A{r}", f"16 種設定裡排第 1：{firsts}。{NOTES.get(sh['design'], '')}", F_N, align=WRAP)
        ws.merge_cells(f"A{r}:J{r}")
        ws.row_dimensions[r].height = 28
        r += 2
    ws.freeze_panes = "B4"


def overview_sheet(wb, shoes, last):
    ws = wb.create_sheet("十雙鞋總覽")
    PX = 110
    put(ws, "A1", "十雙鞋總覽：選圖、生成的鞋、是否像選圖、哪個部件最重要", F_TITLE)
    put(ws, "A2", "像選圖＝生成鞋與選圖的 CLIP 圖像相似度（收不收的標準：要比同 root 沒被選的圖更像）。"
                  "第 1 名部件＝16 種設定（2 模型 × 4 填補 × 2 影像）裡排第 1 次數最多的部件。", F_S, align=WRAP)
    ws.merge_cells("A2:R2")
    ws.row_dimensions[2].height = 28
    head = ["#", "鞋", "選圖（群組 / 代表）", "選圖", "代表圖", "2D 設計圖", "3D 側視", "像選圖", "像未選",
            "差", "像代表圖", "CLIP 判自己 root（2D）", "CLIP 判自己 root（3D）", "3D 對齊 IoU",
            "第 1 名部件", "次數（/16）", "第 2 名", "重點"]
    head_row(ws, 4, head)
    for j, w in enumerate([4, 24, 16, 16, 16, 16, 16, 8, 8, 8, 9, 11, 11, 9, 11, 9, 14, 48], 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    for i, sh in enumerate(shoes):
        r = 5 + i
        ws.row_dimensions[r].height = PX * 0.75 + 6
        put(ws, f"A{r}", sh["n"], F_B, align=CENTER)
        put(ws, f"B{r}", sh["label"].split(". ", 1)[1], F_B, align=CENTER)
        put(ws, f"C{r}", f"{sh['group']}：{', '.join(sh['picks'])}\n代表 {sh['rep'].split('/')[1]}", F_N, align=CENTER)
        add_img(ws, picks_montage(sh, PX), f"D{r}", PX)
        add_img(ws, thumb(pick_path(sh["root"], sh["rep"]), f"{sh['n']:02d}_rep_s", PX), f"E{r}", PX)
        add_img(ws, thumb(os.path.join(C.RESULTS, sh["design"], "side", "i2d.png"), f"{sh['n']:02d}_i2d_s", PX,
                          fg_box(sh["design"], "i2d")), f"F{r}", PX)
        add_img(ws, thumb(os.path.join(C.RESULTS, sh["design"], "side", "r_side.png"), f"{sh['n']:02d}_rside_s", PX,
                          fg_box(sh["design"], "r_side")), f"G{r}", PX)
        blue = Font(name=ARIAL, size=10, color="0000FF")
        put(ws, f"H{r}", sh["ck2d"]["cos_picks"], blue, align=CENTER, fmt="0.00")
        put(ws, f"I{r}", sh["ck2d"]["cos_unpicked_same_root"], blue, align=CENTER, fmt="0.00")
        put(ws, f"J{r}", f"=H{r}-I{r}", F_B, align=CENTER, fmt="+0.00;-0.00")
        put(ws, f"K{r}", sh["ck2d"]["cos_representative"], blue, align=CENTER, fmt="0.00")
        put(ws, f"L{r}", sh["ck2d"]["p_root"][sh["root"]], blue, align=CENTER, fmt="0%")
        put(ws, f"M{r}", sh["ckside"]["p_root"][sh["root"]], blue, align=CENTER, fmt="0%")
        put(ws, f"N{r}", sh["iou"], blue, align=CENTER, fmt="0.000")
        order = sorted(sh["first"].items(), key=lambda x: -x[1])
        put(ws, f"O{r}", order[0][0], F_B, align=CENTER)
        put(ws, f"P{r}", order[0][1], blue, align=CENTER)
        put(ws, f"Q{r}", f"{order[1][0]} {order[1][1]}" if order[1][1] else "—", F_N, align=CENTER)
        put(ws, f"R{r}", NOTES.get(sh["design"], ""), F_N, align=WRAP)
    end = 4 + len(shoes)
    ws.conditional_formatting.add(f"L5:M{end}", FormulaRule(formula=["L5<0.5"], font=Font(color="C00000")))
    put(ws, f"A{end + 2}", "紅字 = CLIP 判給自己 root 的機率 < 50%（認不出），這雙鞋的文字 LOO 只當參考；機制 1 不受影響（它比的是代表圖，不是 root 字）。", F_S)
    ws.freeze_panes = "C5"


def parts_sheet(wb, shoes, last):
    ws = wb.create_sheet("部件總覽")
    put(ws, "A1", "部件總覽：每雙鞋 × 六個部件（機制 1 R 與文字 LOO，×10⁻³）", F_TITLE)
    put(ws, "A2", "與「部件消融圖」同一組數字的表格版，方便排序與比較。區間 = 95% BCa bootstrap。", F_S)
    put(ws, "E4", "2D 設計圖", F_B, FILL_SEC, CENTER); ws.merge_cells("E4:J4")
    put(ws, "K4", "3D 側視", F_B, FILL_SEC, CENTER); ws.merge_cells("K4:P4")
    head_row(ws, 5, ["鞋", "root", "部件", "部件說明"] + ["面積", "R", "CI 下限", "CI 上限", "排名", "LOO"] * 2 + ["第 1 名次數（/16）"])
    cols = [("G", "0.0%"), ("H", "0.0;-0.0;0.0"), ("I", "0.0;-0.0;0.0"), ("J", "0.0;-0.0;0.0"), ("K", "0"), ("L", "0.0;-0.0;0.0")]
    r = 6
    for sh in shoes:
        for p in PARTS:
            put(ws, f"A{r}", sh["label"], F_N); put(ws, f"B{r}", sh["root"], F_N)
            put(ws, f"C{r}", p, F_B); put(ws, f"D{r}", PART_ZH[p], F_N)
            for k, img in enumerate(("i2d", "r_side")):
                for j, (col, fmt) in enumerate(cols):
                    ref = f"{get_column_letter(5 + 6 * k + j)}{r}"
                    put(ws, ref, f'=IFERROR({lk(col, f"{sh["n"]}|{img}|{p}", last)},"")', F_N, align=CENTER, fmt=fmt)
            put(ws, f"Q{r}", f'=IFERROR({lk("Q", f"{sh["n"]}|i2d|{p}", last)},"")', F_N, align=CENTER, fmt="0")
            r += 1
    for rng in (f"F6:F{r - 1}", f"L6:L{r - 1}"):
        ws.conditional_formatting.add(rng, ColorScaleRule(start_type="num", start_value=-60, start_color="F8696B",
                                                          mid_type="num", mid_value=0, mid_color="FFFFFF",
                                                          end_type="num", end_value=120, end_color="63BE7B"))
    for j, w in enumerate([28, 9, 9, 20] + [8, 8, 8, 8, 6, 8] * 2 + [12], 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "E6"


def area_sheet(wb, shoes, last):
    ws = wb.create_sheet("面積效應")
    put(ws, "A1", "面積效應：大部件是不是只因為面積大才重要？", F_TITLE)
    put(ws, "A3", "1. 每個部件平均（10 雙鞋）", F_B, FILL_SEC)
    put(ws, "C4", "2D 設計圖", F_B, FILL_SEC, CENTER); ws.merge_cells("C4:H4")
    put(ws, "I4", "3D 側視", F_B, FILL_SEC, CENTER); ws.merge_cells("I4:N4")
    head_row(ws, 5, ["部件", "部件說明"] + ["平均面積", "平均 R", "每 1% 面積的 R", "R 顯著 > 0 的鞋數", "平均 LOO", "LOO 顯著 > 0 的鞋數"] * 2)
    A = f"明細!$E$5:$E${last}"; P = f"明細!$F$5:$F${last}"
    for i, p in enumerate(PARTS):
        r = 6 + i
        put(ws, f"A{r}", p, F_B); put(ws, f"B{r}", PART_ZH[p], F_N)
        for k, img in enumerate(("i2d", "r_side")):
            c = [get_column_letter(3 + 6 * k + j) for j in range(6)]
            crit = f'{A},"{img}",{P},"{p}"'
            put(ws, f"{c[0]}{r}", f"=AVERAGEIFS(明細!$G$5:$G${last},{crit})", F_N, align=CENTER, fmt="0.0%")
            put(ws, f"{c[1]}{r}", f"=AVERAGEIFS(明細!$H$5:$H${last},{crit})", F_B, align=CENTER, fmt="0.0;-0.0;0.0")
            put(ws, f"{c[2]}{r}", f"=IF({c[0]}{r}=0,\"\",{c[1]}{r}/({c[0]}{r}*100))", F_N, align=CENTER, fmt="0.00;-0.00")
            put(ws, f"{c[3]}{r}", f'=COUNTIFS({crit},明細!$I$5:$I${last},">0")&" / "&COUNTIFS({crit})', F_N, align=CENTER)
            put(ws, f"{c[4]}{r}", f"=AVERAGEIFS(明細!$L$5:$L${last},{crit})", F_N, align=CENTER, fmt="0.0;-0.0;0.0")
            put(ws, f"{c[5]}{r}", f'=COUNTIFS({crit},明細!$M$5:$M${last},">0")&" / "&COUNTIFS({crit})', F_N, align=CENTER)
    for rng in ("E6:E11", "K6:K11"):
        ws.conditional_formatting.add(rng, ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="63BE7B"))

    # Spearman (computed here in Python: Excel has no rank correlation)
    put(ws, "A13", "2. 面積與分數的 Spearman 相關（10 雙 × 6 部件 = 60 對）", F_B, FILL_SEC)
    head_row(ws, 14, ["影像", "面積 vs R", "p 值", "面積 vs LOO", "p 值"])
    for i, img in enumerate(("i2d", "r_side")):
        rs = [x for sh in shoes for x in sh["rows"] if x["img"] == img and x["part"] != "all"]
        a = [x["area"] for x in rs]
        s1, s2 = spearmanr(a, [x["R"] for x in rs]), spearmanr(a, [x["LOO"] for x in rs])
        r = 15 + i
        put(ws, f"A{r}", IMG_ZH[img], F_B)
        for col, v, fmt in (("B", s1.statistic, "0.00"), ("C", s1.pvalue, "0.0E+00"), ("D", s2.statistic, "0.00"), ("E", s2.pvalue, "0.0E+00")):
            put(ws, f"{col}{r}", float(v), Font(name=ARIAL, size=10, color="0000FF"), align=CENTER, fmt=fmt)
    put(ws, "A17", "來源：scipy.stats.spearmanr，由 round5_report.py 從「明細」同一組數字計算（Excel 沒有 Spearman 函數）。", F_S)

    # upper vs sole: does the bigger one win?
    put(ws, "A19", "3. 鞋身側片 vs 鞋底：面積大的那個是不是 R 也大？", F_B, FILL_SEC)
    head_row(ws, 20, ["鞋", "影像", "鞋身面積", "鞋底面積", "鞋身 R", "鞋底 R", "面積較大", "R 較大", "一致"])
    r = 21
    for sh in shoes:
        for img in ("i2d", "r_side"):
            put(ws, f"A{r}", sh["label"], F_N); put(ws, f"B{r}", IMG_ZH[img], F_N)
            for col, src, p, fmt in (("C", "G", "upper", "0.0%"), ("D", "G", "sole", "0.0%"),
                                     ("E", "H", "upper", "0.0;-0.0"), ("F", "H", "sole", "0.0;-0.0")):
                put(ws, f"{col}{r}", f"={lk(src, f'{sh['n']}|{img}|{p}', last)}", F_N, align=CENTER, fmt=fmt)
            put(ws, f"G{r}", f'=IF(C{r}>D{r},"鞋身","鞋底")', F_N, align=CENTER)
            put(ws, f"H{r}", f'=IF(E{r}>F{r},"鞋身","鞋底")', F_N, align=CENTER)
            put(ws, f"I{r}", f'=IF(G{r}=H{r},"是","否")', F_B, align=CENTER)
            r += 1
    put(ws, f"A{r}", "一致的次數", F_B)
    put(ws, f"I{r}", f'=COUNTIF(I21:I{r - 1},"是")&" / "&COUNTA(I21:I{r - 1})', F_B, align=CENTER)
    ws.conditional_formatting.add(f"I21:I{r - 1}", FormulaRule(formula=['I21="否"'], font=Font(color="C00000", bold=True)))
    for j, w in enumerate([28, 22, 11, 11, 11, 11, 11, 11, 11, 11, 11, 11, 11, 11], 1):
        ws.column_dimensions[get_column_letter(j)].width = w


def summary_sheet(wb, shoes):
    ws = wb.active
    ws.title = "結論與說明"
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 110
    put(ws, "A1", "Part ablation 測試結果（第五輪，2026-12-23）：10 雙鞋，只看側視", F_TITLE)
    put(ws, "A2", "每個 root 2 雙，用新版 Your take（v2）選圖生成；第四輪 3 雙的結果見 results/part_ablation/ablation_report.xlsx。", F_S)
    rows = [
        ("重點結論", None),
        ("1. 鞋身與鞋底永遠是前兩名", "10 雙鞋裡，排第 1 的部件不是鞋身側片（upper）就是鞋底（sole）。鞋頭、鞋眼片、後跟片很少排第 1。"),
        ("2. 誰贏看鞋身有沒有圖案", "鞋身有明顯圖案（fashionable_cool 的 Z 形飾條、sporty_grippy 的 W 形 TPU 片、minimal_sleek 的色塊）時鞋身幾乎全勝（13–16/16）；"
                               "鞋身素色時鞋底勝（retro 兩雙 13/16、sporty_springy 厚中底 12/16、classic_basic 10/16）。"),
        ("3. 面積有影響，但不是全部", "面積和 R 的 Spearman：2D 0.50、3D 0.61（p < 0.001）。鞋身 vs 鞋底比大小時，20 次有 16 次是面積大的贏；"
                               "另外 4 次是面積小的贏，例如 fashionable_cool 的鞋身面積較小但靠飾條勝出（見「面積效應」）。"),
        ("4. 3D 最保留鞋底", "3D 側視裡鞋底每單位面積的貢獻最高，10 雙裡 9 雙的鞋底 R 區間在 0 以上；3D 模型最穩定保留的是鞋底的辨識度。"),
        ("5. 文字 CLIP 方向一致、但很小", "文字 LOO 每個部件約 +1 到 +11（×10⁻³），3D 鞋身 8/10、鞋底 7/10 雙顯著 > 0。方向與機制 1 一致，只當輔助。"),
        ("6. 要小心的鞋", "retro 兩雙、classic_elegant、fashionable 兩雙的 CLIP 判不出自己的 root，這幾雙的文字 LOO 只當參考；"
                       "minimal_smooth 是懶人鞋，eyelet 一欄其實是鬆緊帶，不和其他鞋比。"),
        (None, None),
        ("怎麼看這份檔案", None),
        ("十雙鞋總覽", "先看這張：每雙鞋的選圖、代表圖、2D／3D 圖、像不像選圖、CLIP 認不認得、哪個部件排第 1。"),
        ("部件消融圖", "每雙鞋兩排圖（2D、3D 側視）：選圖、原圖、拿掉每個部件後的圖、部件遮罩，圖下方是分數。綠色越深＝這個部件越重要。"),
        ("部件總覽", "同樣的數字整理成表格，方便排序。"),
        ("面積效應", "每個部件的平均面積與分數、每 1% 面積的分數、Spearman 相關、鞋身 vs 鞋底誰贏。"),
        ("明細", "所有數字的來源（藍字＝量測值）；其他工作表都用公式從這裡取值。"),
        (None, None),
        ("名詞", None),
        ("代表圖", "每組 5 張展示圖裡，被選的圖之中最接近其他選圖的那一張（medoid）。"),
        ("R（機制 1，主結果）", "cos(原圖, 代表圖) − cos(拿掉部件的圖, 代表圖)，base CLIP、polygon 遮罩＋LaMa 補圖。正＝這個部件讓鞋子像代表圖；×10⁻³。"),
        ("文字 LOO（輔助）", "拿掉部件後，CLIP 對「這是一雙 <root> 鞋」的風格分數下降多少；×10⁻³。"),
        ("16 種設定", "2 個模型（base、LoRA CLIP）× 4 種填補（polygon、mean、blur、white）× 2 張圖（2D、3D 側視）。第 1 名次數＝穩定度。"),
        ("區間", "95% BCa bootstrap，只反映模板／填補間的差異，不是判定門檻。"),
        ("收不收的標準", "生成鞋與選圖的相似度要高於同 root 沒被選的圖（像選圖 > 像未選）。10 雙全部通過。"),
    ]
    r = 4
    for a, b in rows:
        if a and b is None:
            put(ws, f"A{r}", a, F_B, FILL_SEC); ws.cell(r, 2).fill = FILL_SEC
        elif a:
            put(ws, f"A{r}", a, F_B, align=WRAP); put(ws, f"B{r}", b, F_N, align=WRAP)
            ws.row_dimensions[r].height = 15 * max(1, -(-len(b) // 70))
        r += 1


def run():
    shoes = load()
    wb = Workbook()
    summary_sheet(wb, shoes)
    last = detail_sheet(wb, shoes)
    overview_sheet(wb, shoes, last)
    ablation_sheet(wb, shoes, last)
    parts_sheet(wb, shoes, last)
    area_sheet(wb, shoes, last)
    wb.move_sheet("明細", offset=len(wb.sheetnames))
    for ws in wb.worksheets:                       # print / PDF: landscape, one page wide
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    wb.calculation.fullCalcOnLoad = True
    wb.save(OUT)
    print(OUT, os.path.getsize(OUT) // 1024, "KB")


if __name__ == "__main__":
    run()
