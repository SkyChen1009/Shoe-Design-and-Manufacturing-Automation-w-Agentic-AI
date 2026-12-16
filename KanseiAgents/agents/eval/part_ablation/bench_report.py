"""Part-ablation report, round 4 (shoes CLIP recognises, three-shoe comparison): REPORT.md (Chinese).

    python bench.py report        (or python bench_report.py)

Reads bench/{cells,images,delta,heads,summary,mask_iou}.csv (bench.py analyse),
masks_polygon/masks.json, masks_persam/masks.json, side/align.json and
round3_style/bench/images.csv (why round 4 changed shoes); the hand-written
reading is bench/discussion.md (kept apart so this file can be re-run). Also
writes <design>/style_polygon/loo_sheet_<image>.png and bench/*_sheet.png.
"""
import csv
import json
import os

import numpy as np
from PIL import Image, ImageDraw
from scipy import stats

import bench as BN
import config as C
import score as S

SCALE = 1000
SHORT = {d: d.split("_2026")[0].replace("design_", "") for d in C.DESIGNS}
VIEW = {"i2d": "2D 設計圖", "r_side": "3D 側視", "r_34": "3D 3/4 視",
        "r_side_wb": "3D 側視（Workbench）", "r_34_wb": "3D 3/4 視（Workbench）"}
SIGN_VARIANTS = ("polygon", "point", "mean", "blur", "white", "wb")   # persam masks mostly failed


def rd(name):
    p = os.path.join(BN.BENCH, name)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k, v in r.items():
            try:
                r[k] = float(v)
            except (TypeError, ValueError):
                pass
    return rows


def ok(x):
    return isinstance(x, float) and np.isfinite(x)


def f(x, lo=None, hi=None):
    if not ok(x):
        return "—"
    s = f"{x * SCALE:+.1f}"
    if lo is not None:
        s += f" [{lo * SCALE:+.1f}, {hi * SCALE:+.1f}]"
    return s


def rk(c):
    return f"#{int(c['rank'])}" if c and ok(c.get("rank")) else "—"


def pct(x):
    return f"{x:.0%}" if ok(x) else "—"


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


# ── pictures ───────────────────────────────────────────────────────────
def label(im, text):
    im = im.convert("RGB").resize((340, 340))
    ImageDraw.Draw(im).rectangle([0, 0, 340, 22], fill=(255, 255, 255))
    ImageDraw.Draw(im).text((4, 4), text, fill=(0, 0, 0))
    return im


def loo_sheets(by):
    sdir = BN.VARIANTS[BN.PRIMARY][3]
    for d in C.DESIGNS:
        for n in ("i2d", "r_side", "r_34"):
            src = os.path.join(C.RESULTS, d, sdir, n)
            if not os.path.isdir(src):
                continue
            tiles = [label(Image.open(os.path.join(C.RESULTS, d, BN.IMG_FILES[n][0])), "original"),
                     label(Image.open(os.path.join(src, "all_parts_filled.png")), "all 6 parts filled")]
            for p in C.PARTS:
                fp = os.path.join(src, f"loo_{p}.png")
                if os.path.exists(fp):
                    c = by.get((BN.PRIMARY, d, n, p), {})
                    tiles.append(label(Image.open(fp), f"- {p}  R {f(c.get('R'))}"))
            sheet = Image.new("RGB", (340 * 4, 340 * 2), "white")
            for i, t in enumerate(tiles[:8]):
                sheet.paste(t, (340 * (i % 4), 340 * (i // 4)))
            sheet.save(os.path.join(C.RESULTS, d, sdir, f"loo_sheet_{n}.png"))


def mask_sheets():
    for v, folder in (("polygon", "masks_polygon"), ("point", "masks"), ("persam", "masks_persam")):
        rows = []
        for d in C.DESIGNS:
            ps = [os.path.join(C.RESULTS, d, folder, f"overlay_{n}.png") for n in ("i2d", "r_side", "r_34")]
            if not all(os.path.exists(p) for p in ps):
                break
            rows.append(np.hstack([np.asarray(Image.open(p).convert("RGB").resize((512, 512)))
                                   for p in ps]))
        else:
            Image.fromarray(np.vstack(rows)).save(os.path.join(BN.BENCH, f"masks_{v}_sheet.png"))


def fill_examples():
    tiles = []
    for d in C.DESIGNS:
        for v in ("polygon", "mean", "blur", "white"):
            p = os.path.join(C.RESULTS, d, BN.VARIANTS[v][3], "i2d", "loo_upper.png")
            if os.path.exists(p):
                tiles.append(label(Image.open(p), f"{SHORT[d]} - upper, {BN.VARIANTS[v][1]}"))
    if not tiles:
        return None
    sheet = Image.new("RGB", (340 * 4, 340 * ((len(tiles) + 3) // 4)), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, (340 * (i % 4), 340 * (i // 4)))
    p = os.path.join(BN.BENCH, "fill_examples.png")
    sheet.save(p)
    return p


# ── report ─────────────────────────────────────────────────────────────
def run():
    cells, imgs, deltas, heads = rd("cells.csv"), rd("images.csv"), rd("delta.csv"), rd("heads.csv")
    summ, miou = rd("summary.csv"), rd("mask_iou.csv")
    acr, acs, acp = rd("across.csv"), rd("across_shoes.csv"), rd("across_pairs.csv")
    by = {(r["variant"], r["design"], r["image"], r["part"]): r for r in cells}
    im = {(r["variant"], r["design"], r["image"]): r for r in imgs}
    dl = {(r["variant"], r["design"], r["part"]): r for r in deltas}
    P = BN.PRIMARY
    loo_sheets(by)
    mask_sheets()
    fx = fill_examples()
    disc = os.path.join(BN.BENCH, "discussion.md")
    discussion = open(disc, encoding="utf-8").read().strip() if os.path.exists(disc) else "（尚未撰寫）"
    al = {d: json.load(open(os.path.join(C.RESULTS, d, "side", "align.json"), encoding="utf-8"))
          for d in C.DESIGNS}
    pm = {d: json.load(open(os.path.join(C.RESULTS, d, "masks_polygon", "masks.json"),
                            encoding="utf-8")) for d in C.DESIGNS}
    L = []
    w = L.append
    w("# 部件級 Ablation 報告（第四輪：換成 CLIP 認得出的鞋、三雙鞋比較，2026-12-08）\n")
    w("規格：`doc/eval/part_ablation_spec.md`；執行紀錄：`results/part_ablation/RUN_LOG.md`。"
      "前幾輪保留在 `round1_point/`（點提示遮罩）、`round2_rtilde/`（分數有誤）、`round3_style/`（同一套分數、舊的 retro / minimal 鞋，CLIP 認不出，見 §1）。\n")
    w(f"數值單位：R_p、Δ_p、φ_p 都是風格分數的差 **×10⁻³**。R_p > 0 = 拿掉這個部件後 root 風格下降（這個部件帶 root 感）。"
      f"區間是 5 個模板的 BCa 95% bootstrap（B = {S.B}，seed {C.SEED}），只描述模板間的差異。**本輪不設任何門檻、不貼判定標籤**，"
      "每張圖內另列部件排名（#1 = 拿掉後風格降最多）。\n")

    w("## 0. 解讀\n")
    w(discussion + "\n")

    w("## 1. 為什麼換鞋（第四輪）\n")
    w("第三輪（`round3_style/`）已把分數改成「root 句 − 去掉 root 字的句子」並拿掉門檻與隨機對照（第二輪的錯誤見 `round2_rtilde/` 與 "
      "`round3_style/REPORT.md` §1）。但第三輪的原圖檢查顯示 CLIP 認不出其中兩雙鞋的 root：\n")
    old = os.path.join(C.RESULTS, "round3_style", "bench", "images.csv")
    if os.path.exists(old):
        with open(old, encoding="utf-8-sig") as fh:
            o3 = [r for r in csv.DictReader(fh) if r["variant"] == "polygon"]
        w(table(["第三輪的設計", "root", "影像", "自己 root 的機率（5 選 1）", "CLIP 判成"],
                [[r["design"].replace("design_", ""), r["root"], VIEW[r["image"]],
                  f"{float(r['p_own']):.2f}", r["top_root"]] for r in o3]) + "\n")
    w("Sky 的決定（2026-12-08）：認錯的鞋不留著讓 CLIP 繼續錯下去，改用 CLIP 認得出的鞋。")
    w("- **retro**：換成既有的 `design_retro_colorful_20261105-233348`（三張圖在各種構圖下都被判成 retro，有 3D 模型與部件圖）。")
    w("- **minimal**：既有 26 雙 minimal 沒有一雙三張圖都被認出，所以在 UI 重新生成一雙 `design_minimal_streamlined_20261208-181344`"
      "（Your take 選 CLIP 判 minimal 機率 ≥ 0.6 的參考鞋、排除兩雙針織鞋；feature 選 CLIP 最像 minimal 的 streamlined）。"
      "這雙是無鞋帶的 slip-on，**沒有 eyelet**，所以 minimal 只有 5 個部件。")
    w("- **sporty**：不變（`design_sporty_modern_20261106-145218`）。")
    w("- 構圖不變（鞋佔畫面 90–99%）：測試顯示留白越多 CLIP 越偏 minimal、越不偏 sporty，改構圖等於替 CLIP 調答案。\n")

    w("## 2. 設定\n")
    w(table(["#", "帶 root 字", "去掉 root 字"], [[i + 1, a, b] for i, (a, b) in enumerate(S.PAIRS)]) + "\n")
    w("- 主結果 = polygon 遮罩（Claude 依縫線畫，`polygons.json`）+ LaMa 填補（遮罩外擴 15 px）+ EEVEE 渲染；鞋帶與未指派像素不填補。")
    w("- 64 個部件子集全部量（精確 Shapley）；OpenCLIP ViT-L-14 LAION-2B。")
    w("- 對齊 IoU（CP3）：" + "、".join(f"{SHORT[d]} {al[d]['iou_full']:.3f}" for d in C.DESIGNS) + "。")
    w("- Benchmark（每組只改一個設定）：遮罩 point / persam；填補 mean / blur / white；渲染 Workbench。\n")

    w("## 3. 分數檢查：CLIP 認不認得原鞋、拿掉整雙鞋時風格是否下降\n")
    rows = []
    for d in C.DESIGNS:
        for n in ("i2d", "r_side", "r_34"):
            x = im.get((P, d, n))
            if not x:
                continue
            root = C.DESIGNS[d][0]
            seen = "是" if x["top_root"] == root else f"否（判成 {x['top_root']}）"
            rows.append([SHORT[d], root, VIEW[n], f(x["s_full"]), f"{x['p_own']:.2f}", seen,
                         f(x["all_removed"], x["all_lo"], x["all_hi"])])
    w(table(["設計", "root", "影像", "原圖風格分數", "自己 root 的機率（5 選 1）", "CLIP 認得出", "六部件全拿掉的下降 [CI]"], rows) + "\n")
    w("機率隨機猜是 0.20。CLIP 認不出 root 的圖，部件結果只當參考。\n")

    w("## 4. 三雙鞋比較：哪些部件對自己的風格影響多大（主要答案）\n")
    w(across_section(acr, acs, acp))

    w("## 5. 表 A：側視（主結果）\n")
    rows = []
    for d in C.DESIGNS:
        for p in C.PARTS:
            a, b = by.get((P, d, "i2d", p)), by.get((P, d, "r_side", p))
            if not a or not b:
                continue
            dd = dl.get((P, d, p), {})
            rows.append([SHORT[d], C.DESIGNS[d][0], p, f"{a['area']:.1%} / {b['area']:.1%}",
                         f"{f(a['R'], a['lo'], a['hi'])} {rk(a)}", f"{f(b['R'], b['lo'], b['hi'])} {rk(b)}",
                         f(dd.get("Delta"), dd.get("lo"), dd.get("hi")), f(a["phi"]), f(b["phi"])])
    w(table(["設計", "root", "部件", "面積 2D / 3D", "R_p 2D [CI] 排名", "R_p 3D 側視 [CI] 排名",
             "Δ_p = 2D − 3D [CI]", "φ_p 2D", "φ_p 3D"], rows) + "\n")
    w("Δ_p > 0：這個部件在 2D 比在 3D 更帶 root 感（轉 3D 後減弱）；< 0：3D 更強。\n")

    w("## 6. 表 B：3/4 視（只有 3D）\n")
    rows = []
    for d in C.DESIGNS:
        for p in C.PARTS:
            a = by.get((P, d, "r_34", p))
            if a:
                rows.append([SHORT[d], C.DESIGNS[d][0], p, f"{a['area']:.1%}",
                             f"{f(a['R'], a['lo'], a['hi'])} {rk(a)}", f(a["phi"])])
    w(table(["設計", "root", "部件", "面積", "R_p [CI] 排名", "φ_p"], rows) + "\n")

    w("## 7. 每張圖的部件排序（主結果）\n")
    rows = []
    for d in C.DESIGNS:
        for n in ("i2d", "r_side", "r_34"):
            cs = sorted([by[(P, d, n, p)] for p in C.PARTS if (P, d, n, p) in by and ok(by[(P, d, n, p)]["R"])],
                        key=lambda c: -c["R"])
            rows.append([SHORT[d], VIEW[n], " > ".join(f"{c['part']} {f(c['R'])}" for c in cs)])
    w(table(["設計", "影像", "拿掉後風格下降，由大到小"], rows) + "\n")
    w("leave-one-out 總圖：`<design>/style_polygon/loo_sheet_<image>.png`。\n")

    w("## 8. Benchmark 總表（每個變體 vs 主結果）\n")
    w("ρ / r = 同一格 R_p 的 Spearman / Pearson 相關；正負號一致 = 兩者 R_p 同號的比例；τ = 每張圖 6 個部件排序的 Kendall τ 平均；"
      "第一名一致 = 每張圖拿掉後下降最多的部件相同的比例；尺度比 = |R_p| 中位數（變體 / 主結果）。\n")
    rows = [[s["variant"], s["what"], int(s["cells"]), f"{s['spearman']:.2f}", f"{s['pearson']:.2f}",
             pct(s["sign_agree"]), f"{s['kendall_tau_mean']:.2f}", pct(s["top_part_agree"]),
             f"{s['scale_ratio']:.2f}"] for s in summ]
    w(table(["變體", "改了什麼", "格數", "ρ", "r", "正負號一致", "τ", "第一名一致", "尺度比"], rows) + "\n")

    w("## 9. 各變體的方向（每格 R_p 的正負）\n")
    w("比較 polygon、point、mean、blur、white，3D 影像再加 wb（persam 遮罩大多失敗，不列）。\n")
    rows = []
    for d in C.DESIGNS:
        for n in ("i2d", "r_side", "r_34"):
            for p in C.PARTS:
                vals = {}
                for v in SIGN_VARIANTS:
                    c = by.get((v, d, n if v != "wb" else n + "_wb", p))
                    if c and ok(c["R"]):
                        vals[v] = c["R"]
                if not vals:
                    continue
                pos = sum(x > 0 for x in vals.values())
                rows.append([SHORT[d], n, p, f"{pos} / {len(vals)}",
                             f"{min(vals.values()) * SCALE:+.1f} ~ {max(vals.values()) * SCALE:+.1f}",
                             "、".join(f"{v} {x * SCALE:+.1f}" for v, x in vals.items())])
    w(table(["設計", "影像", "部件", "R_p > 0 的變體數", "R_p 範圍", "各變體 R_p"], rows) + "\n")

    w("## 10. Benchmark 1：遮罩方法\n")
    w("疊圖：`bench/masks_polygon_sheet.png`（主）、`bench/masks_point_sheet.png`、`bench/masks_persam_sheet.png`。\n")
    rows = []
    for d in C.DESIGNS:
        for v in ("point", "persam"):
            vals = [r for r in miou if r["design"] == d and r["variant"] == v]
            if vals:
                per = {p: np.nanmean([r["iou"] for r in vals if r["part"] == p]) for p in C.PARTS}
                rows.append([SHORT[d], v] + [f"{per[p]:.2f}" for p in C.PARTS]
                            + [f"{np.nanmean(list(per.values())):.2f}"])
    w("與 polygon 的 IoU（每部件三張圖平均）：\n")
    w(table(["設計", "方法"] + list(C.PARTS) + ["平均"], rows) + "\n")
    rows = []
    for d in C.DESIGNS:
        mp = os.path.join(C.RESULTS, d, "masks_persam", "masks.json")
        if os.path.exists(mp):
            mj = json.load(open(mp, encoding="utf-8"))
            for n, x in mj["images"].items():
                rows.append([SHORT[d], n] + [f"{x['parts'][p]['method'].replace('Grounded SAM', 'GSAM')} {x['parts'][p]['area']:.0%}"
                                             for p in C.PARTS] + [f"{x['unassigned']:.0%}"])
    w("規格 PerSAM 遮罩的方法與面積：\n")
    w(table(["設計", "影像"] + list(C.PARTS) + ["未指派"], rows) + "\n")
    w(cross_table(by, ("polygon", "point", "persam"), area=True) + "\n")

    w("## 11. Benchmark 2：填補方法\n")
    if fx:
        w("範例（每雙鞋 2D 拿掉 upper）：`bench/fill_examples.png`\n")
    w(cross_table(by, ("polygon", "mean", "blur", "white")) + "\n")

    w("## 12. Benchmark 3：渲染引擎（EEVEE vs Workbench）\n")
    rows, taus = [], []
    for d in C.DESIGNS:
        for ee in ("r_side", "r_34"):
            a = [by.get((P, d, ee, p)) for p in C.PARTS]
            b = [by.get(("wb", d, ee + "_wb", p)) for p in C.PARTS]
            for p, x, y in zip(C.PARTS, a, b):
                if x and y:
                    rows.append([SHORT[d], VIEW[ee], p, f"{f(x['R'], x['lo'], x['hi'])} {rk(x)}",
                                 f"{f(y['R'], y['lo'], y['hi'])} {rk(y)}"])
            if all(x and y for x, y in zip(a, b)):
                taus.append(f"{SHORT[d]} {VIEW[ee]} τ = {stats.kendalltau([x['R'] for x in a], [y['R'] for y in b])[0]:+.2f}")
    w(table(["設計", "視角", "部件", "EEVEE R_p [CI] 排名", "Workbench R_p [CI] 排名"], rows) + "\n")
    if taus:
        w("每張圖 6 個部件排序的 Kendall τ：" + "；".join(taus) + "\n")

    w("## 13. 附屬：attention head（主結果）\n")
    rows = []
    hd = {(r["design"], r["image"], r["part"], r["role"]): r for r in heads}
    for d in C.DESIGNS:
        for n in ("i2d", "r_side", "r_34"):
            for p in C.PARTS:
                hs = [hd.get((d, n, p, role)) for role in ("shape", "color", "texture")]
                if all(hs):
                    rows.append([SHORT[d], n, p] + [f(h["R"], h["lo"], h["hi"]) for h in hs])
    w(table(["設計", "影像", "部件", "shape L22.H1", "color L22.H11", "texture L23.H12"], rows) + "\n")

    w("## 14. 遮罩面積（polygon）\n")
    rows = []
    for d in C.DESIGNS:
        for n, x in pm[d]["images"].items():
            rows.append([SHORT[d], n] + [f"{x['parts'][p]['area']:.1%}" for p in C.PARTS]
                        + [f"{x['laces']:.1%}", f"{x['unassigned']:.1%}"])
    w(table(["設計", "影像"] + list(C.PARTS) + ["laces", "未指派"], rows))
    w("\n未指派幾乎全是 2D 設計圖上的地面陰影。\n")

    w("## 15. 檔案\n")
    w("- 數值：`bench/cells.csv`（所有變體每格）、`bench/images.csv`（每張圖的分數檢查與 root 機率）、`bench/delta.csv`、"
      "`bench/heads.csv`、`bench/summary.csv`、`bench/mask_iou.csv`、`bench/across*.csv`（三雙鞋比較）")
    w("- 分數與 leave-one-out 圖：`<design>/style_<variant>/<image>.npz`、`<image>/loo_*.png`、`all_parts_filled.png`")
    w("- Excel 摘要：`ablation_report.xlsx`")
    w("- 程式：`KanseiAgents/agents/eval/part_ablation/`：score.py（分數）、bench.py（變體與分析）、bench_report.py（本報告）、bench_all.ps1（一次量完所有變體）")
    with open(os.path.join(C.RESULTS, "REPORT.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    print(os.path.join(C.RESULTS, "REPORT.md"))


ACROSS_VARIANTS = ("polygon", "point", "persam", "mean", "blur", "white")


def across_section(acr, acs, acp):
    """§4: the shoes side by side (bench.across)."""
    P = BN.PRIMARY
    shoes = [d for d in C.DESIGNS if any(r["design"] == d and r["variant"] == P for r in acs)]
    if not shoes:
        return "（尚未量完）\n"
    by = {(r["variant"], r["design"], r["part"]): r for r in acr}
    sh = {(r["variant"], r["design"]): r for r in acs}
    out = []
    o = out.append
    o("每雙鞋用自己的 root 句量（retro 鞋量 retro 感、minimal 鞋量 minimal 感……），三張圖（2D、3D 側視、3D 3/4 視）平均；"
      "φ_p = Shapley 值（六個部件一起帶來的風格，公平分給每個部件），R_p = 只拿掉這個部件時的下降；"
      "佔比 = φ_p ÷ 這雙鞋六個部件全部拿掉的下降（六個部件的佔比加起來 = 100%）。單位 ×10⁻³，括號是模板 BCa 95% 區間。\n")
    o("**整雙鞋**：\n")
    rows = []
    for d in shoes:
        x = sh[P, d]
        rows.append([SHORT[d], x["root"], f(x["s_full"], x["s_lo"], x["s_hi"]),
                     f(x["all_removed"], x["all_lo"], x["all_hi"]),
                     f"{x['all_over_full']:.0%} [{x['aof_lo']:.0%}, {x['aof_hi']:.0%}]"])
    o(table(["設計", "root", "原圖風格分數（三張平均）", "六部件全拿掉的下降", "下降 ÷ 原圖分數"], rows) + "\n")
    o("「下降 ÷ 原圖分數」接近或超過 100%：這雙鞋的 root 感幾乎全由六個部件帶來（拿掉後連鞋子的外形都不剩 root 感）。\n")

    o("**部件 × 鞋（φ_p，主結果）**：每格 = φ_p [CI]；佔比；在這雙鞋內的排名；部件面積佔鞋（三張圖平均，供對照：面積大不等於影響大）。\n")
    rows = []
    for p in C.PARTS:
        row = [p]
        for d in shoes:
            c = by.get((P, d, p))
            if not c or not ok(c["phi"]):
                row.append("—（沒有這個部件）")
                continue
            row.append(f"{f(c['phi'], c['phi_lo'], c['phi_hi'])}；{c['share']:.0%}；#{int(c['rank_in_shoe'])}；面積 {c['area']:.0%}")
        rows.append(row)
    o(table(["部件"] + [f"{SHORT[d]}（{C.DESIGNS[d][0]}）" for d in shoes], rows) + "\n")

    o("**同一個部件，哪雙鞋最依賴它**（φ_p 由大到小；括號是佔比）：\n")
    rows = []
    for p in C.PARTS:
        cs = sorted([by[P, d, p] for d in shoes if (P, d, p) in by and ok(by[P, d, p]["phi"])],
                    key=lambda c: -c["phi"])
        rows.append([p, " > ".join(f"{SHORT[c['design']]} {f(c['phi'])}（{c['share']:.0%}）" for c in cs)])
    o(table(["部件", "φ_p 由大到小"], rows) + "\n")

    o("**兩雙鞋相減**（同一個部件，φ_p(A) − φ_p(B)，模板配對）：\n")
    rows = []
    for r in acp:
        if r["variant"] == P:
            rows.append([r["part"], f"{SHORT[r['A']]} − {SHORT[r['B']]}", f(r["phi_A_minus_B"], r["lo"], r["hi"])])
    o(table(["部件", "A − B", "差 [CI]"], rows) + "\n")

    o("**換方法還是同一雙鞋最依賴嗎**（每個變體下，各部件 φ_p 最大的鞋）：\n")
    vs = [v for v in ACROSS_VARIANTS if any(r["variant"] == v for r in acr)]
    rows = []
    for p in C.PARTS:
        row = [p]
        for v in vs:
            cs = [by[v, d, p] for d in shoes if (v, d, p) in by and ok(by[v, d, p]["phi"])]
            row.append(SHORT[max(cs, key=lambda c: c["phi"])["design"]] if cs else "—")
        rows.append(row)
    o(table(["部件"] + vs, rows) + "\n")
    o("各變體的完整數值在 `bench/across.csv`；兩兩相減在 `bench/across_pairs.csv`。\n")
    return "\n".join(out)


def cross_table(by, variants, area=False):
    """One row per design × image × part, one column per variant: R_p and rank
    (and the mask's area when the variants differ in masks)."""
    rows = []
    for d in C.DESIGNS:
        for n in ("i2d", "r_side", "r_34"):
            for p in C.PARTS:
                cs = [by.get((v, d, n, p)) for v in variants]
                if not cs[0]:
                    continue
                row = [SHORT[d], n, p]
                for c in cs:
                    cell = "—" if not c or not ok(c["R"]) else f"{f(c['R'])} {rk(c)}"
                    if c and area:
                        cell += f"（{c['area']:.0%}）"
                    row.append(cell)
                rows.append(row)
    return table(["設計", "影像", "部件"] + [f"{v} R_p 排名" for v in variants], rows)


if __name__ == "__main__":
    run()
