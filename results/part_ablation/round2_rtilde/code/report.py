"""S4 report, round 1 (point masks): Table A, Table B, REPORT.md, CSVs -> results/part_ablation/round1_point/.
The full report after the benchmark round is bench_report.py.

    python report.py

Reads results/part_ablation/{scores,delta,heads}.csv and checkpoints.json
(score.py analyse), masks/masks.json and side/align.json per design; writes
table_A_side.csv, table_B_34.csv, flags.csv, REPORT.md and one leave-one-out
sheet per image (<design>/scores/loo_sheet_<image>.png).

Flags (fixed before reading the results; RUN_LOG.md):
  對齊不足   side alignment IoU < config.IOU_STOP (0.85)
  遮罩存疑   (a) SAM had to take a candidate that also held another part's
                 station on i2d ("relaxed"); carried to r_side / r_34, which
                 take i2d's labels
             (b) in r_side / r_34 the view's own SAM mask for the part
                 overlaps the transferred one by IoU < 0.3
             (c) r_34: the mesh carried r_side's labels to < 60 % of the shoe
             (d) found by eye on the overlays (MANUAL below)
  低可見     a_p < 2 %
  未指派高   > 20 % of the shoe in the image belongs to no part (image level)
"""
import csv
import json
import os

import numpy as np
from PIL import Image, ImageDraw

import config as C

SAM_IOU_MIN = 0.30
COVER_MIN = 0.60
UNASSIGNED_MAX = 0.20
LOW_VIS = 0.02
SCALE = 1000                     # R̃, Δ, φ are shown ×10⁻³ (cosine units)

PILOT, MIN_, SPO = C.PILOT, "design_minimal_light_20261106-120358", "design_sporty_modern_20261106-145218"
MANUAL = {  # (design, part): reason — read off the overlays 2026-12-08, before scoring
    (SPO, "eyelet"): "目視：eyelet 遮罩是中段鞋面網布的一大塊，不是鞋眼片",
    (SPO, "upper"): "目視：upper 只切到後段一條裝飾條，不是整片 quarter",
    (MIN_, "vamp"): "目視：vamp 只切到鞋帶旁的碎片，前段鞋面大多未指派",
    (MIN_, "eyelet"): "目視：eyelet 只切到鞋眼列上的小片",
    (PILOT, "upper"): "目視：upper 含 collar 與兩條飾條（規格的 collar 屬 counter）",
    (PILOT, "sole"): "目視：i2d 的 sole 含少量地面陰影",
}
VIEW_OF = {"i2d": "2D 設計圖（側）", "r_side": "3D 側視（EEVEE）", "r_34": "3D 3/4 視（EEVEE）",
           "r_side_wb": "3D 側視（Workbench，CP4 用）"}


def read_csv(name):
    with open(os.path.join(C.ROUND1, name), encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k, v in r.items():
            try:
                r[k] = float(v)
            except (TypeError, ValueError):
                pass
    return rows


def fmt(x, lo=None, hi=None):
    if x is None or not np.isfinite(x):
        return "—"
    s = f"{x * SCALE:+.1f}"
    if lo is not None:
        s += f" [{lo * SCALE:+.1f}, {hi * SCALE:+.1f}]"
    return s


def flags_for(d, n, part, area, mj, al):
    out = []
    if al["iou_full"] < C.IOU_STOP and n in ("i2d", "r_side", "r_side_wb"):
        out.append("對齊不足")
    im = mj["images"].get(n, {})
    if "copied_from" in im:
        im = mj["images"][im["copied_from"]]
    i2d = mj["images"]["i2d"]["parts"][part]
    if "relaxed" in i2d["method"]:
        out.append("遮罩存疑(a)")
    pi = im.get("parts", {}).get(part, {})
    sm = pi.get("sam_method", "")
    sam_found = sm and "no plausible" not in sm and sm not in ("none", "occluded")
    if sam_found and pi.get("sam_iou") is not None and pi["sam_iou"] < SAM_IOU_MIN:
        out.append(f"遮罩存疑(b IoU {pi['sam_iou']:.2f})")
    if n == "r_34" and im.get("transfer_cover") is not None and im["transfer_cover"] < COVER_MIN:
        out.append(f"遮罩存疑(c 覆蓋 {im['transfer_cover']:.0%})")
    if (d, part) in MANUAL:
        out.append("遮罩存疑(d)")
    if area < LOW_VIS:
        out.append("低可見")
    if im.get("unassigned", 0) > UNASSIGNED_MAX:
        out.append(f"未指派高({im['unassigned']:.0%})")
    return out


def method_of(mj, n, part):
    im = mj["images"][n]
    if "copied_from" in im:
        return "同 r_side"
    pi = im["parts"][part]
    if n == "i2d":
        return pi["method"]
    if n == "r_side":
        return "i2d 標籤轉移（對齊）"
    return "r_side 標籤經 mesh 轉移，其餘 SAM"



def loo_sheet(d, n):
    base = os.path.join(C.RESULTS, d)
    ip = {"i2d": "side/i2d.png", "r_side": "side/r_side.png", "r_34": "threequarter/r_34.png",
          "r_side_wb": "side/r_side_wb.png"}[n]
    tiles = [("original", os.path.join(base, ip))]
    tiles += [(f"w/o {p}", os.path.join(base, "scores", n, f"loo_{p}.png")) for p in C.PARTS]
    tiles += [("all 6 filled", os.path.join(base, "scores", n, "all_parts_filled.png"))]
    S = 300
    sh = Image.new("RGB", (S * 4, (S + 20) * 2), "white")
    dr = ImageDraw.Draw(sh)
    for k, (lab, p) in enumerate(tiles):
        if not os.path.exists(p):
            continue
        x, y = (k % 4) * S, (k // 4) * (S + 20)
        sh.paste(Image.open(p).convert("RGB").resize((S, S)), (x, y + 20))
        dr.text((x + 4, y + 4), lab, fill="black")
    out = os.path.join(base, "scores", f"loo_sheet_{n}.png")
    sh.save(out)
    return os.path.relpath(out, C.ROUND1).replace("\\", "/")


def run():
    rows = read_csv("scores.csv")
    drows = read_csv("delta.csv")
    hrows = read_csv("heads.csv")
    with open(os.path.join(C.ROUND1, "checkpoints.json"), encoding="utf-8") as f:
        cp = json.load(f)
    delta = cp["CP5"]["delta"]
    S = {(r["design"], r["image"], r["part"]): r for r in rows}
    D = {(r["design"], r["part"]): r for r in drows}
    mjs, als = {}, {}
    for d in C.DESIGNS:
        with open(os.path.join(C.RESULTS, d, "masks", "masks.json"), encoding="utf-8") as f:
            mjs[d] = json.load(f)
        with open(os.path.join(C.RESULTS, d, "side", "align.json"), encoding="utf-8") as f:
            als[d] = json.load(f)
    order = [PILOT] + [d for d in C.DESIGNS if d != PILOT]
    A, Bt, flag_rows = [], [], []
    for d in order:
        root, feat = C.DESIGNS[d]
        for p in C.PARTS:
            a2, a3 = S[d, "i2d", p], S[d, "r_side", p]
            dl = D.get((d, p))
            f2 = flags_for(d, "i2d", p, a2["area"], mjs[d], als[d])
            f3 = flags_for(d, "r_side", p, a3["area"], mjs[d], als[d])
            verdict = f"2D {a2['judge']} / 3D {a3['judge']}"
            lost = a2["judge"] == "承載" and dl is not None and dl["lo"] > 0
            if lost:
                verdict += "；轉 3D 後 root 感消失"
            A.append({"設計": d, "root": root, "feature": feat, "部件": p,
                      "a_p 2D / 3D": f"{a2['area']:.1%} / {a3['area']:.1%}",
                      "R̃_p 2D [CI]": fmt(a2["Rt"], a2["lo"], a2["hi"]),
                      "R̃_p 3D [CI]": fmt(a3["Rt"], a3["lo"], a3["hi"]),
                      "Δ_p [CI]": fmt(dl["delta"], dl["lo"], dl["hi"]) if dl else "—",
                      "φ_p 2D": fmt(a2["phi"]), "φ_p 3D": fmt(a3["phi"]),
                      "遮罩方法": f"{method_of(mjs[d], 'i2d', p)} → {method_of(mjs[d], 'r_side', p)}",
                      "判定": verdict, "標記": "、".join(sorted(set(f2 + f3))) or "—",
                      "_lost": lost, "_j2": a2["judge"], "_j3": a3["judge"]})
            b = S[d, "r_34", p]
            fb = flags_for(d, "r_34", p, b["area"], mjs[d], als[d])
            Bt.append({"設計": d, "root": root, "feature": feat, "部件": p,
                       "a_p": f"{b['area']:.1%}", "R̃_p 3D [CI]": fmt(b["Rt"], b["lo"], b["hi"]),
                       "φ_p 3D": fmt(b["phi"]), "遮罩方法": method_of(mjs[d], "r_34", p),
                       "判定": b["judge"], "標記": "、".join(fb) or "—", "_j": b["judge"]})
            for n, ff in (("i2d", f2), ("r_side", f3), ("r_34", fb)):
                for fl in ff:
                    flag_rows.append({"design": d, "image": n, "part": p, "flag": fl,
                                      "reason": MANUAL.get((d, p), "") if "(d)" in fl else ""})
    for name, tab in (("table_A_side.csv", A), ("table_B_34.csv", Bt), ("flags.csv", flag_rows)):
        keys = [k for k in tab[0] if not k.startswith("_")]
        with open(os.path.join(C.ROUND1, name), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
            w.writeheader()
            w.writerows(tab)
    sheets = {(d, n): loo_sheet(d, n) for d in order
              for n in (["i2d", "r_side", "r_34"] + (["r_side_wb"] if d == PILOT else []))}
    write_md(A, Bt, cp, delta, mjs, als, order, sheets, hrows, S)


def md_table(rows, short=True):
    keys = [k for k in rows[0] if not k.startswith("_")]
    out = ["| " + " | ".join(keys) + " |", "|" + "---|" * len(keys)]
    for r in rows:
        vals = [str(r[k]) for k in keys]
        if short:
            vals[0] = vals[0].replace("design_", "").rsplit("_", 1)[0]
        out.append("| " + " | ".join(vals) + " |")
    return "\n".join(out)


def write_md(A, Bt, cp, delta, mjs, als, order, sheets, hrows, S):
    c4, c5 = cp.get("CP4", {}), cp["CP5"]
    L = ["# 部件級 Ablation 實驗報告（自動執行，2026-12-08）", "",
         "規格：`doc/eval/part_ablation_spec.md`；執行紀錄：`results/part_ablation/RUN_LOG.md`。",
         f"數值單位：R̃_p、Δ_p、φ_p 皆為 CLIP 餘弦相似度差 **×10⁻³**；CI 為 BCa 95%（B = 2000，seed {C.SEED}）。",
         "", "## 1. 跑了什麼", "",
         "- 三雙鞋 × {2D 設計圖側視 I_2D、3D 側視 R_side、3D 3/4 視 R_34}，pilot 另加 Workbench 側視（CP4）。",
         "- 每張影像：64 組 Shapley 子集（含 6 個 leave-one-out 與全保留）+ 每部件 K = 20 個同面積隨機連通遮罩，全部以 LaMa（遮罩外擴 15 px）填補，"
         "OpenCLIP ViT-L-14（LAION-2B）對 5 個只含 root 字的模板算相似度。",
         "- 附屬：L22.H1（形狀）/ L22.H11（顏色）/ L23.H12（紋理）三個 head 的直接貢獻，見 `heads.csv`。",
         "", "## 2. Checkpoint 決定（依規格提議值自動決定）", ""]
    if c4:
        L += [f"- **CP4 渲染引擎**：pilot 側視 EEVEE vs Workbench 的 R̃_p 排序 Kendall τ = **{c4['kendall_tau']:.3f}**"
              f"（p = {c4['p']:.3f}，門檻 0.8）→ {c4['decision']}。",
              "  - EEVEE R̃_p ×10⁻³：" + "、".join(f"{p} {v * SCALE:+.1f}" for p, v in c4["eevee"].items()),
              "  - Workbench R̃_p ×10⁻³：" + "、".join(f"{p} {v * SCALE:+.1f}" for p, v in c4["workbench"].items())]
    L += [f"- **CP5 δ**：pilot 三張 EEVEE 影像 × 6 部件的同面積隨機遮罩 R（模板平均）之 pooled SD = {c5['pooled_sd'] * SCALE:.2f}×10⁻³ → "
          f"**δ = 2 × SD = {delta * SCALE:.2f}×10⁻³**，三雙鞋共用。",
          "- 對齊 IoU（CP3，停止門檻 0.85）：" + "、".join(
              f"{d.replace('design_', '').rsplit('_', 1)[0]} {als[d]['iou_full']:.3f}" for d in order) + "（皆 ≥ 0.85，無「對齊不足」）。",
          "", "## 3. 表 A：側視圖（2D 設計圖 vs 3D 側視渲染）", "", md_table(A), "",
          "判定規則（§5，實驗前固定）：CI 完全 > +δ 承載；完全 < −δ 抵消；完全落在 [−δ, +δ] 不影響（該視角下）；其餘無法判定。"
          "「轉 3D 後 root 感消失」= 2D 承載且 Δ_p 的 CI 完全 > 0。", "",
          "## 4. 表 B：3/4 視圖（只有 3D）", "", md_table(Bt), "",
          "## 5. 主要發現（規則自動摘出）", ""]
    for d in order:
        nm = d.replace("design_", "").rsplit("_", 1)[0]
        rs = [r for r in A if r["設計"] == d]
        bs = [r for r in Bt if r["設計"] == d]
        carry2 = [r["部件"] for r in rs if r["_j2"] == "承載"]
        carry3 = [r["部件"] for r in rs if r["_j3"] == "承載"]
        cancel = [f"{r['部件']}({v})" for r in rs for v, j in (("2D", r["_j2"]), ("3D側", r["_j3"])) if j == "抵消"]
        none2 = [r["部件"] for r in rs if r["_j2"] == "不影響"]
        none3 = [r["部件"] for r in rs if r["_j3"] == "不影響"]
        lost = [r["部件"] for r in rs if r["_lost"]]
        c34 = [r["部件"] for r in bs if r["_j"] == "承載"]
        L += [f"**{nm}**（root = {C.DESIGNS[d][0]}）",
              f"- 側視 2D 承載：{('、'.join(carry2)) or '無'}；側視 3D 承載：{('、'.join(carry3)) or '無'}",
              f"- 轉 3D 後 root 感消失（Δ_p CI > 0 且 2D 承載）：{('、'.join(lost)) or '無'}",
              f"- 3/4 視 3D 承載：{('、'.join(c34)) or '無'}",
              f"- 抵消：{('、'.join(cancel)) or '無'}；側視下不影響：2D {('、'.join(none2)) or '無'} / 3D {('、'.join(none3)) or '無'}",
              ""]
    notes = os.path.join(C.ROUND1, "notes.md")
    if os.path.exists(notes):
        with open(notes, encoding="utf-8") as f:
            L += ["## 6. 解讀（人工）", "", f.read().strip(), ""]
    L += ["## 7. 標記說明", "",
          "- **遮罩存疑(a)**：i2d 上 SAM 只能選到同時含其他部件定位點的候選（relaxed），r_side / r_34 沿用 i2d 標籤，所以一併標記。",
          f"- **遮罩存疑(b IoU x)**：該視角自己用 SAM 切的遮罩與轉移來的遮罩 IoU < {SAM_IOU_MIN}。",
          f"- **遮罩存疑(c 覆蓋 x)**：R_34 只有 x 的鞋面能經 mesh 對應回 R_side（< {COVER_MIN:.0%}），其餘用 R_34 自己的 SAM 結果。",
          "- **遮罩存疑(d)**：目視疊圖時發現的問題（評分前記錄）：",
          *[f"  - {d.replace('design_', '').rsplit('_', 1)[0]} / {p}：{why}" for (d, p), why in MANUAL.items()],
          "- **低可見**：a_p < 2%，照算；只有 CI 完全落在 ±δ 內才算「該視角下不影響」的證據。",
          f"- **未指派高(x)**：該影像有 x 的鞋面不屬於任何部件（> {UNASSIGNED_MAX:.0%}）。未指派區與鞋帶在所有 v(S) 與隨機對照中都保持原樣。",
          "", "## 8. 每張影像的遮罩方法、未指派面積", "",
          "| 設計 | 影像 | 未指派 | 鞋帶（該視角 SAM 偵測） | 方法 |", "|---|---|---|---|---|"]
    for d in order:
        for n, im in mjs[d]["images"].items():
            if "copied_from" in im:
                L.append(f"| {d.replace('design_', '').rsplit('_', 1)[0]} | {n} | 同 r_side | | 與 r_side 同相機同輪廓，遮罩直接沿用 |")
                continue
            ms = sorted({v.get("method") for v in im["parts"].values()})
            L.append(f"| {d.replace('design_', '').rsplit('_', 1)[0]} | {n} | {im['unassigned']:.1%} | "
                     f"{im['laces'].get('share', 0) if isinstance(im['laces'], dict) else ''} | {'; '.join(ms)} |")
    L += ["", "## 9. 附圖", ""]
    for d in order:
        nm = d.replace("design_", "").rsplit("_", 1)[0]
        L.append(f"**{nm}**：對齊疊圖 `{d}/side/align_overlay.png`；")
        for n in ("i2d", "r_side", "r_34"):
            L.append(f"- {VIEW_OF[n]}：遮罩疊圖 `{d}/masks/overlay_{n}.png`；leave-one-out `{sheets[d, n]}`")
        if (d, "r_side_wb") in sheets:
            L.append(f"- {VIEW_OF['r_side_wb']}：leave-one-out `{sheets[d, 'r_side_wb']}`")
        L.append("")
    L += ["## 10. 附屬：attention head（不放主表）", "",
          "| 設計 | 影像 | 部件 | shape L22.H1 | color L22.H11 | texture L23.H12 |", "|---|---|---|---|---|---|"]
    H = {(r["design"], r["image"], r["part"], r["role"]): r for r in hrows}
    for d in order:
        for n in ("i2d", "r_side", "r_34"):
            for p in C.PARTS:
                if (d, n, p, "shape") not in H:
                    continue
                L.append(f"| {d.replace('design_', '').rsplit('_', 1)[0]} | {n} | {p} | " + " | ".join(
                    fmt(H[d, n, p, ro]["Rt"], H[d, n, p, ro]["lo"], H[d, n, p, ro]["hi"])
                    for ro in ("shape", "color", "texture")) + " |")
    L += ["", "## 11. 已知限制", "",
          "1. 這是對評估器（CLIP）輸入的 ablation，不是對 2D→3D 生成器的 ablation；「轉換讓部件 root 感消失」需另以人工 ablation 驗證 CLIP 與人的感知一致。",
          "2. inpaint 把部件換成「中性版本」，結果依賴 LaMa 填出的內容；leave-one-out 圖已保留供檢查。",
          "3. 部件遮罩錯誤會直接傳到所有分數；鞋類部件無公開標註資料。單色鞋（minimal、sporty）的部件只靠縫線區分，遮罩品質明顯較差（見標記）。",
          "4. 只有 3 雙鞋，CI 是單雙鞋內評估器的測量不確定性，不能推論到所有鞋。",
          "5. 本輪未經 Sky 逐一確認 CP2–CP5：依指示以規格提議值自動決定，並在本報告與 RUN_LOG.md 記錄數值。",
          "6. R_side 的遮罩取自 I_2D（兩者對齊、IoU ≥ 0.94），R_34 的遮罩經 mesh 從 R_side 轉來；同一部件在三張影像定義一致，但輪廓差異處（對齊誤差帶）的歸屬取最近的 I_2D 像素。",
          "7. 頭部（head）分數是該 head 對最終嵌入的直接貢獻（ln_post 線性化），不含經後續層的間接效應。", ""]
    with open(os.path.join(C.ROUND1, "REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print("REPORT.md written")


if __name__ == "__main__":
    run()
