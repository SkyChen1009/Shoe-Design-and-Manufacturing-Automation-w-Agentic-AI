"""Full ablation report after the benchmark round: REPORT.md (Chinese).

    python bench.py report        (or python bench_report.py)

Reads bench/{cells,delta,heads,summary,delta_sensitivity,mask_iou}.csv and
bench.json (bench.py analyse), masks_polygon/masks.json, masks_persam/masks.json,
side/align.json; the hand-written reading of the results is bench/discussion.md
(kept apart so this file can be re-run without losing it). Also writes the
leave-one-out sheets <design>/scores_polygon/loo_sheet_<image>.png and
bench/fill_examples.png.
"""
import csv
import json
import os

import numpy as np
from PIL import Image, ImageDraw

import bench as BN
import config as C

SCALE = 1000
SHORT = {d: d.split("_2026")[0].replace("design_", "") for d in C.DESIGNS}
J = ("承載", "抵消", "不影響", "無法判定")
VIEW = {"i2d": "2D 設計圖（側）", "r_side": "3D 側視", "r_34": "3D 3/4 視",
        "r_side_wb": "3D 側視（Workbench）", "r_34_wb": "3D 3/4 視（Workbench）"}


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


def f(x, lo=None, hi=None):
    if not isinstance(x, float) or not np.isfinite(x):
        return "—"
    s = f"{x * SCALE:+.1f}"
    if lo is not None:
        s += f" [{lo * SCALE:+.1f}, {hi * SCALE:+.1f}]"
    return s


def pct(x):
    return f"{x:.0%}" if isinstance(x, float) and np.isfinite(x) else "—"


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


def loo_sheets():
    out = []
    for d in C.DESIGNS:
        for n in ("i2d", "r_side", "r_34"):
            src = os.path.join(C.RESULTS, d, "scores_polygon", n)
            if not os.path.isdir(src):
                continue
            ip = BN.IMG_FILES[n][0]
            tiles = [label(Image.open(os.path.join(C.RESULTS, d, ip)), "original"),
                     label(Image.open(os.path.join(src, "all_parts_filled.png")), "all 6 parts filled")]
            tiles += [label(Image.open(os.path.join(src, f"loo_{p}.png")), f"- {p}")
                      for p in C.PARTS if os.path.exists(os.path.join(src, f"loo_{p}.png"))]
            sheet = Image.new("RGB", (340 * 4, 340 * 2), "white")
            for i, t in enumerate(tiles[:8]):
                sheet.paste(t, (340 * (i % 4), 340 * (i // 4)))
            p = os.path.join(C.RESULTS, d, "scores_polygon", f"loo_sheet_{n}.png")
            sheet.save(p)
            out.append(p)
    return out


def mask_sheets():
    """3 × 3 overlay sheet per mask method: rows = designs, columns = images."""
    out = {}
    for v, folder in (("polygon", "masks_polygon"), ("point", "masks"), ("persam", "masks_persam")):
        rows = []
        for d in C.DESIGNS:
            ps = [os.path.join(C.RESULTS, d, folder, f"overlay_{n}.png") for n in ("i2d", "r_side", "r_34")]
            if not all(os.path.exists(p) for p in ps):
                break
            rows.append(np.hstack([np.asarray(Image.open(p).convert("RGB").resize((512, 512)))
                                   for p in ps]))
        else:
            p = os.path.join(BN.BENCH, f"masks_{v}_sheet.png")
            Image.fromarray(np.vstack(rows)).save(p)
            out[v] = p
    return out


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
    cells = rd("cells.csv")
    deltas = rd("delta.csv")
    heads = rd("heads.csv")
    summ = rd("summary.csv")
    sens = rd("delta_sensitivity.csv")
    miou = rd("mask_iou.csv")
    with open(os.path.join(BN.BENCH, "bench.json"), encoding="utf-8") as fh:
        meta = json.load(fh)["variants"]
    by = {(r["variant"], r["design"], r["image"], r["part"]): r for r in cells}
    dl = {(r["variant"], r["design"], r["part"]): r for r in deltas}
    P = BN.PRIMARY
    delta = meta[P]["delta"]
    loo_sheets()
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
    w("# 部件級 Ablation 完整報告（遮罩修正 + 四組 benchmark，2026-12-08）\n")
    w("規格：`doc/eval/part_ablation_spec.md`；執行紀錄：`results/part_ablation/RUN_LOG.md`；"
      "第一輪（點提示遮罩）的報告移到 `results/part_ablation/round1_point/REPORT.md`。")
    w(f"數值單位：R̃_p、Δ_p、φ_p 皆為 CLIP 餘弦相似度差 **×10⁻³**；CI 為 BCa 95%（B = 2000，seed {C.SEED}）。\n")

    w("## 0. 結論摘要與解讀\n")
    w(discussion + "\n")

    w("## 1. 這一輪做了什麼\n")
    w("- **遮罩修正**：第一輪的自動點提示遮罩在單色鞋（minimal、sporty）上切錯（未指派 22–35%，多個部件只切到碎片）。"
      "這一輪改由 Claude 依每張圖自己的縫線畫 polygon（`polygons.json`，可重現；標註者記為 Claude），"
      "九張圖（3 雙 × i2d / r_side / r_34）各自標，不互相轉移。sporty 是一體針織鞋面、沒有裁片縫線，"
      "邊界依解剖位置（後跟杯到領口最低點 = counter；最後一個鞋眼之前 = vamp；鞋頭前 ~16% = toe_box）。"
      "鞋帶標成 laces（不填補，規格的 unassigned）。疊圖總表：`bench/masks_polygon_sheet.png`"
      "（第一輪點提示：`bench/masks_point_sheet.png`；規格 PerSAM：`bench/masks_persam_sheet.png`）。")
    w("- **主結果** = polygon 遮罩 + LaMa + EEVEE（其餘設定與規格相同：64 個 Shapley 子集、K = 20 個同面積隨機連通遮罩、5 個 root 模板、OpenCLIP ViT-L-14 LAION-2B）。")
    w("- **四組 benchmark**（每組只改一個設定，其餘同主結果）：")
    w("  1. 遮罩方法：polygon（主）vs 第一輪點提示（point，沿用第一輪分數）vs 規格原文的 PerSAM → Grounded SAM + DINOv2（persam）。")
    w("  2. 填補方法：LaMa（主）vs 周圍 15 px 平均色（mean）vs 高斯模糊 σ = 46 px（blur，等於 CLIP 224 px 輸入上的 σ = 10，Fong & Vedaldi 2017）vs 純白（white）。隨機對照用同一種填補。")
    w("  3. 渲染引擎：EEVEE（主）vs Workbench（wb），三雙鞋 × 側視與 3/4 視，相機與 EEVEE 相同（輪廓 IoU ≥ 0.9998），遮罩直接沿用。")
    w("  4. 判定門檻 δ：1× / 2×（規格）/ 3× pooled SD，加上「每張圖用自己的隨機遮罩 SD」的 δ。\n")

    w("## 2. 固定設定\n")
    w(f"- δ（規格 CP5 規則：pilot 三張圖 × 6 部件同面積隨機遮罩 R 的 pooled SD × 2，三雙共用）："
      f"主結果 SD = {meta[P]['pooled_sd'] * SCALE:.2f}×10⁻³ → **δ = {delta * SCALE:.2f}×10⁻³**。"
      "各 benchmark 變體用同一條規則以自己的分數重算 δ（填補方法改變了分數尺度，用同一個 δ 不公平），數值見 §8。")
    w("- 對齊 IoU（CP3，門檻 0.85）：" + "、".join(f"{SHORT[d]} {al[d]['iou_full']:.3f}" for d in C.DESIGNS) + "。")
    w("- 判定規則（§5，實驗前固定，未因結果更動）：CI 完全 > +δ 承載；完全 < −δ 抵消；完全落在 [−δ, +δ] 不影響（該視角下）；其餘無法判定。"
      "「轉 3D 後 root 感消失」= 2D 承載且 Δ_p 的 CI 完全 > 0。a_p < 2% 標低可見。\n")

    # Table A
    w("## 3. 表 A：側視圖（主結果：polygon + LaMa + EEVEE）\n")
    rows = []
    for d in C.DESIGNS:
        for p in C.PARTS:
            a, b = by.get((P, d, "i2d", p)), by.get((P, d, "r_side", p))
            if not a or not b:
                continue
            dd = dl.get((P, d, p), {})
            flag = "低可見" if min(a["area"], b["area"]) < 0.02 else "—"
            rows.append([SHORT[d], C.DESIGNS[d][0], p, f"{a['area']:.1%} / {b['area']:.1%}",
                         f(a["Rt"], a["lo"], a["hi"]), f(b["Rt"], b["lo"], b["hi"]),
                         f(dd.get("Delta"), dd.get("lo"), dd.get("hi")), f(a["phi"]), f(b["phi"]),
                         f"2D {a['judge']} / 3D {b['judge']}", flag])
    w(table(["設計", "root", "部件", "a_p 2D / 3D", "R̃_p 2D [CI]", "R̃_p 3D [CI]", "Δ_p [CI]",
             "φ_p 2D", "φ_p 3D", "判定", "標記"], rows) + "\n")

    w("## 4. 表 B：3/4 視圖（只有 3D）\n")
    rows = []
    for d in C.DESIGNS:
        for p in C.PARTS:
            a = by.get((P, d, "r_34", p))
            if a:
                rows.append([SHORT[d], C.DESIGNS[d][0], p, f"{a['area']:.1%}", f(a["Rt"], a["lo"], a["hi"]),
                             f(a["phi"]), a["judge"], "低可見" if a["area"] < 0.02 else "—"])
    w(table(["設計", "root", "部件", "a_p", "R̃_p 3D [CI]", "φ_p 3D", "判定", "標記"], rows) + "\n")

    w("## 5. 規則摘出（主結果）\n")
    for d in C.DESIGNS:
        g = lambda n, j: [p for p in C.PARTS if by.get((P, d, n, p), {}).get("judge") == j]  # noqa: E731
        gone = [p for p in g("i2d", "承載") if dl.get((P, d, p), {}).get("lo", -1) > 0]
        w(f"**{SHORT[d]}**（root = {C.DESIGNS[d][0]}）")
        w(f"- 側視 2D 承載：{'、'.join(g('i2d', '承載')) or '無'}；側視 3D 承載：{'、'.join(g('r_side', '承載')) or '無'}；3/4 視承載：{'、'.join(g('r_34', '承載')) or '無'}")
        w(f"- 轉 3D 後 root 感消失：{'、'.join(gone) or '無'}")
        w(f"- 抵消：2D {'、'.join(g('i2d', '抵消')) or '無'} / 3D {'、'.join(g('r_side', '抵消')) or '無'} / 3/4 {'、'.join(g('r_34', '抵消')) or '無'}")
        w(f"- 無法判定：2D {'、'.join(g('i2d', '無法判定')) or '無'} / 3D {'、'.join(g('r_side', '無法判定')) or '無'} / 3/4 {'、'.join(g('r_34', '無法判定')) or '無'}\n")

    # benchmark summary
    w("## 6. Benchmark 總表（每個變體 vs 主結果，同一批 design × image × part）\n")
    w("一致率 = 四類判定完全相同的比例；κ = Cohen's kappa；ρ = R̃ 的 Spearman 相關；τ = 每張圖 6 個部件排序的 Kendall τ 平均；"
      "尺度比 = |R̃| 中位數（變體 / 主結果）；承載數 = 判為承載的格數（主結果 / 變體）。\n")
    rows = []
    for s in summ:
        rows.append([s["variant"], s["what"], int(s["cells"]), f"{s['delta'] * SCALE:.1f}",
                     pct(s["judge_agree"]), f"{s['kappa']:.2f}", f"{s['spearman']:.2f}",
                     f"{s['kendall_tau_mean']:.2f}", pct(s["sign_agree"]), f"{s['scale_ratio']:.2f}",
                     f"{int(s['carry_base'])} / {int(s['carry_other'])}", int(s["undecided_other"])])
    w(table(["變體", "改了什麼", "格數", "δ ×10⁻³", "判定一致", "κ", "ρ", "τ", "正負號一致",
             "尺度比", "承載數 主/變體", "變體無法判定"], rows) + "\n")

    w("### 6.1 跨變體穩健度（每個 design × 影像 × 部件）\n")
    w("比較的變體：polygon、point、mean、blur、white，3D 影像再加 wb（persam 遮罩大多失敗，不列入）。"
      "列出 R̃ 在所有變體正負號都相同、且至少一個變體判為承載或抵消的格。\n")
    w(robust_table(cells) + "\n")

    # 1 masks
    w("## 7. Benchmark 1：遮罩方法\n")
    w("### 7.1 遮罩與 polygon 的 IoU（polygon 當參考）\n")
    rows = []
    for d in C.DESIGNS:
        for v in ("point", "persam"):
            vals = [r for r in miou if r["design"] == d and r["variant"] == v]
            if not vals:
                continue
            per = {p: np.nanmean([r["iou"] for r in vals if r["part"] == p]) for p in C.PARTS}
            rows.append([SHORT[d], v] + [f"{per[p]:.2f}" for p in C.PARTS]
                        + [f"{np.nanmean(list(per.values())):.2f}"])
    w(table(["設計", "方法"] + list(C.PARTS) + ["平均"], rows) + "\n")
    w("### 7.2 規格 PerSAM 遮罩的方法與面積\n")
    rows = []
    for d in C.DESIGNS:
        mp = os.path.join(C.RESULTS, d, "masks_persam", "masks.json")
        if not os.path.exists(mp):
            continue
        mj = json.load(open(mp, encoding="utf-8"))
        for n, im in mj["images"].items():
            rows.append([SHORT[d], n] + [f"{im['parts'][p]['method'].replace('Grounded SAM', 'GSAM')} {im['parts'][p]['area']:.0%}"
                                         for p in C.PARTS] + [f"{im['unassigned']:.0%}"])
    w(table(["設計", "影像"] + list(C.PARTS) + ["未指派"], rows) + "\n")
    w("### 7.3 R̃_p 與判定：polygon / point / persam\n")
    w(cross_table(by, ("polygon", "point", "persam"), ("i2d", "r_side", "r_34"), area=True) + "\n")

    w("## 8. Benchmark 2：填補方法\n")
    if fx:
        w(f"範例（每雙鞋 i2d 去掉 upper）：`bench/fill_examples.png`\n")
    rows = [[v, BN.VARIANTS[v][1], f"{meta[v]['pooled_sd'] * SCALE:.2f}", f"{meta[v]['delta'] * SCALE:.2f}"]
            for v in ("polygon", "mean", "blur", "white") if v in meta]
    w(table(["變體", "填補", "pooled SD ×10⁻³", "δ ×10⁻³"], rows) + "\n")
    w(cross_table(by, ("polygon", "mean", "blur", "white"), ("i2d", "r_side", "r_34")) + "\n")

    w("## 9. Benchmark 3：渲染引擎（EEVEE vs Workbench）\n")
    rows = []
    for d in C.DESIGNS:
        for ee, wbn in (("r_side", "r_side_wb"), ("r_34", "r_34_wb")):
            for p in C.PARTS:
                a, b = by.get((P, d, ee, p)), by.get(("wb", d, wbn, p))
                if a and b:
                    rows.append([SHORT[d], VIEW[ee], p, f"{a['area']:.1%}", f(a["Rt"], a["lo"], a["hi"]), a["judge"],
                                 f(b["Rt"], b["lo"], b["hi"]), b["judge"]])
    w(table(["設計", "視角", "部件", "a_p", "EEVEE R̃ [CI]", "EEVEE 判定", "Workbench R̃ [CI]",
             "Workbench 判定"], rows) + "\n")
    tau = engine_tau(by)
    if tau:
        w("每張圖 6 個部件 R̃ 排序的 Kendall τ（EEVEE vs Workbench；規格 CP4 門檻 0.8）：" +
          "；".join(f"{SHORT[d]} {VIEW[n]} τ = {t:+.2f}" for (d, n), t in tau.items()) + "\n")

    w("## 10. Benchmark 4：判定門檻 δ 的敏感度（主結果）\n")
    rows = [[s["rule"]] + [int(s[j]) for j in J] + [pct(s["agree_with_2sd"])] for s in sens]
    w(table(["規則", "承載", "抵消", "不影響", "無法判定", "與 2×SD 一致"], rows) + "\n")
    rows = []
    for d in C.DESIGNS:
        for n in ("i2d", "r_side", "r_34"):
            cs = [by[(P, d, n, p)] for p in C.PARTS if (P, d, n, p) in by]
            if cs:
                rows.append([SHORT[d], VIEW[n], f"{cs[0]['sd_image'] * SCALE:.2f}",
                             f"{2 * cs[0]['sd_image'] * SCALE:.2f}",
                             "、".join(f"{c['part']}:{c.get('judge_img', '—')}" for c in cs
                                      if c.get("judge_img") != c.get("judge_2sd"))])
    w(table(["設計", "影像", "該圖 SD ×10⁻³", "該圖 δ", "判定與共用 δ 不同的部件"], rows) + "\n")
    rows = []
    for c in cells:
        if c["variant"] != P or not isinstance(c.get("Rt"), float) or not np.isfinite(c["Rt"]):
            continue
        js = [c.get(f"judge_{m}sd") for m in BN.DELTA_MULT] + [c.get("judge_img")]
        if len(set(js)) > 1:
            rows.append([SHORT[c["design"]], c["image"], c["part"], f(c["Rt"], c["lo"], c["hi"])] + js)
    w("判定會隨 δ 改變的格：\n")
    w(table(["設計", "影像", "部件", "R̃ [CI]", "1×SD", "2×SD", "3×SD", "每圖 δ"], rows) + "\n")

    w("## 11. 附屬：attention head（主結果，不放主表）\n")
    rows = []
    hd = {(r["design"], r["image"], r["part"], r["role"]): r for r in heads}
    for d in C.DESIGNS:
        for n in ("i2d", "r_side", "r_34"):
            for p in C.PARTS:
                hs = [hd.get((d, n, p, role)) for role in ("shape", "color", "texture")]
                if all(hs):
                    rows.append([SHORT[d], n, p] + [f(h["Rt"], h["lo"], h["hi"]) for h in hs])
    w(table(["設計", "影像", "部件", "shape L22.H1", "color L22.H11", "texture L23.H12"], rows) + "\n")

    w("## 12. 遮罩面積（polygon）\n")
    rows = []
    for d in C.DESIGNS:
        for n, im in pm[d]["images"].items():
            rows.append([SHORT[d], n] + [f"{im['parts'][p]['area']:.1%}" for p in C.PARTS]
                        + [f"{im['laces']:.1%}", f"{im['unassigned']:.1%}"])
    w(table(["設計", "影像"] + list(C.PARTS) + ["laces", "未指派"], rows))
    w("\n未指派幾乎全是 2D 設計圖上的地面陰影（渲染圖沒有陰影，未指派 ≈ 0）。\n")

    w("## 13. 檔案\n")
    w("- 每格數值：`bench/cells.csv`（所有變體）、`bench/delta.csv`（Δ_p）、`bench/heads.csv`、`bench/summary.csv`、"
      "`bench/delta_sensitivity.csv`、`bench/mask_iou.csv`、`bench/bench.json`")
    w("- 遮罩：`<design>/masks_polygon/`（主）、`<design>/masks/`（第一輪點提示）、`<design>/masks_persam/`（規格 PerSAM）；各有 overlay_<image>.png")
    w("- 分數與 leave-one-out 圖：`<design>/scores_<variant>/<image>.npz` 與 `<image>/loo_*.png`；主結果的總圖 `<design>/scores_polygon/loo_sheet_<image>.png`")
    w("- 程式：`KanseiAgents/agents/eval/part_ablation/`：annotate.py（polygon）、bench.py（benchmark）、bench_report.py（本報告）、bench_all.ps1（一次跑完所有 benchmark 分數）")
    with open(os.path.join(C.RESULTS, "REPORT.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    print(os.path.join(C.RESULTS, "REPORT.md"))


def cross_table(by, variants, images, area=False):
    """One row per design × image × part, one column per variant: R̃ and the
    judgement (and the mask's a_p when the variants differ in masks)."""
    rows = []
    for d in C.DESIGNS:
        for n in images:
            for p in C.PARTS:
                cs = [by.get((v, d, n, p)) for v in variants]
                if not cs[0]:
                    continue
                row = [SHORT[d], n, p]
                for c in cs:
                    cell = "—" if not c else f"{f(c['Rt'])} {c['judge']}"
                    if c and area:
                        cell += f"（{c['area']:.0%}）"
                    row.append(cell)
                rows.append(row)
    return table(["設計", "影像", "部件"] + [f"{v} R̃ 判定" for v in variants], rows)


ROBUST_VARIANTS = ("polygon", "point", "mean", "blur", "white", "wb")


def robust_table(cells):
    g = {}
    for c in cells:
        if c["variant"] not in ROBUST_VARIANTS or not isinstance(c.get("Rt"), float) \
                or not np.isfinite(c["Rt"]):
            continue
        k = (c["design"], BN.WB_OF.get(c["image"], c["image"]), c["part"])
        g.setdefault(k, {})[c["variant"]] = c
    rows = []
    for (d, n, p), v in g.items():
        rs = [c["Rt"] for c in v.values()]
        js = [c["judge"] for c in v.values()]
        same = all(r > 0 for r in rs) or all(r < 0 for r in rs)
        hit = sum(j in ("承載", "抵消") for j in js)
        if same and hit:
            rows.append([SHORT[d], n, p, "+" if rs[0] > 0 else "−", f"{hit} / {len(js)}",
                         f"{min(rs) * SCALE:+.1f} ~ {max(rs) * SCALE:+.1f}",
                         "、".join(f"{vv}:{c['judge']}" for vv, c in v.items())])
    return table(["設計", "影像", "部件", "方向", "承載/抵消的變體數", "R̃ 範圍", "各變體判定"], rows)


def engine_tau(by):
    from scipy import stats
    out = {}
    for d in C.DESIGNS:
        for ee, wbn in (("r_side", "r_side_wb"), ("r_34", "r_34_wb")):
            a = [by.get((BN.PRIMARY, d, ee, p), {}).get("Rt") for p in C.PARTS]
            b = [by.get(("wb", d, wbn, p), {}).get("Rt") for p in C.PARTS]
            if all(isinstance(x, float) and np.isfinite(x) for x in a + b):
                out[d, ee] = float(stats.kendalltau(a, b)[0])
    return out


if __name__ == "__main__":
    run()
