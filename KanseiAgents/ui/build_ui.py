"""
Build the Kansei Studio interface from the CURRENT ontology data.

Reads the live CSV/TSV assets and injects them into template.html, so the
page never drifts from the ontology -- re-run this after any
`rebuild_final.py` and the UI updates with it.

Outputs two files:
  kansei_studio.html           full standalone document (open locally)
  kansei_studio.fragment.html  body-only fragment (for Artifact publishing)

Images: only paths that still exist in the CURRENT ontology are embedded.
`kansei_target_images.tsv` accumulates rows across rebuilds, so rows whose
(L1,L2,L3) path no longer exists are dropped rather than shown against a
path they were never vetted for -- the same path-based rule the crawler
enforces (see KanseiTranslatorAgent/skills/kansei-image-vetting/SKILL.md).

By default images are downloaded, resized, and inlined as data URIs so the
page renders with no network access at all. Pass --no-embed to keep the
original remote URLs instead (smaller file, needs internet).
"""
import os
import csv
import json
import base64
import argparse
from io import BytesIO
from datetime import date
from collections import defaultdict, OrderedDict

UI_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(UI_DIR)
TEMPLATE = os.path.join(UI_DIR, "template.html")
OUT_FULL = os.path.join(UI_DIR, "kansei_studio.html")
OUT_FRAG = os.path.join(UI_DIR, "kansei_studio.fragment.html")

THUMB_W = 340
JPEG_Q = 72


def load_l1():
    rows = list(csv.DictReader(open(os.path.join(ROOT, "kansei_L1_final.csv"), encoding="utf-8-sig")))
    return [{
        "rank": int(r["Rank"]),
        "pos": r["Positive"].lower(),
        "neg": (r.get("Opposite") or "").lower(),   # empty: single roots
        "axis": r["Axis"],
        "total": int(r["Freq_Total"]),
    } for r in rows]


def load_tree():
    rows = list(csv.DictReader(open(os.path.join(ROOT, "kansei_final_ontology.csv"), encoding="utf-8-sig")))
    tree = OrderedDict()
    for r in rows:
        l1, l2, l3 = r["L1"], r["L2"], r["L3"]
        if not l1 or not l2:
            continue
        tree.setdefault(l1, OrderedDict()).setdefault(l2, [])
        if l3 and l3 not in tree[l1][l2]:
            tree[l1][l2].append(l3)
    return tree, rows


def load_images(tree, embed):
    path_tsv = os.path.join(ROOT, "kansei_target_images.tsv")
    if not os.path.exists(path_tsv):
        return {}, 0, 0
    rows = list(csv.DictReader(open(path_tsv, encoding="utf-8-sig"), delimiter="\t"))
    live = {}
    dropped = 0
    for r in rows:
        l1, l2, l3 = r["L1"], r["L2"], r["L3"]
        kids = tree.get(l1, {}).get(l2)
        # two-level tree: an L2 with no leaves is itself a path, keyed L3=""
        valid = (l3 in kids) if kids else (kids is not None and not l3)
        if not valid:
            dropped += 1          # stale row: path no longer in the ontology
            continue
        live.setdefault(f"{l1}|{l2}|{l3}", []).append(r)

    out = {}
    embedded = 0
    if embed:
        from PIL import Image
        # PREFER THE LOCAL PRUNED ASSET over re-downloading the original.
        # The asset is what the pipeline actually committed — cropped, matted,
        # squared — so it is what the page should show. Re-fetching the original
        # web image displays something the vetting never approved, and breaks
        # whenever a retailer rotates a URL. Falls back to the network only for
        # legacy rows with no Asset.
        assets_dir = os.path.join(ROOT, "KanseiTranslatorAgent", "skills",
                                  "kansei-image-vetting", "assets")
        sess = None
        total = len(live)
        for i, (k, rs) in enumerate(live.items(), 1):
            r = rs[0]
            src = None
            asset = (r.get("Asset") or "").strip()
            apath = os.path.join(assets_dir, asset) if asset else ""
            try:
                if asset and os.path.exists(apath):
                    with open(apath, "rb") as af:
                        src, origin = af.read(), "asset"
                else:
                    if sess is None:
                        import requests
                        sess = requests.Session()
                    hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                         "AppleWebKit/537.36 (KHTML, like Gecko) "
                                         "Chrome/120.0 Safari/537.36"}
                    resp = sess.get(r["Image_URL"], headers=hdr, timeout=15)
                    resp.raise_for_status()
                    src, origin = resp.content, "remote"
                im = Image.open(BytesIO(src)).convert("RGB")
                if im.width > THUMB_W:
                    im = im.resize((THUMB_W, round(im.height * THUMB_W / im.width)), Image.LANCZOS)
                buf = BytesIO()
                im.save(buf, "JPEG", quality=JPEG_Q, optimize=True)
                uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
                out[k] = [{"u": uri, "t": r["Title"][:90], "s": r["Source"],
                           # the ORIGINAL url, not the data URI: the refetch
                           # control sends it back so the server can ban it
                           "url": r["Image_URL"],
                           "view": r.get("View_Quality", ""),
                           "round": r.get("Attach_Round", ""),
                           "unconf": r.get("Words_Unconfirmed", "")}]
                embedded += 1
                print(f"  [{i}/{total}] embedded {k}  ({origin})")
            except Exception as e:
                print(f"  [{i}/{total}] SKIP {k} -> {type(e).__name__}: {str(e)[:70]}")
    else:
        for k, rs in live.items():
            r = rs[0]
            out[k] = [{"u": r["Image_URL"], "t": r["Title"][:90], "s": r["Source"]}]
        embedded = len(out)

    return out, dropped, embedded


def size_options():
    """Mondopoint cm with US/EU grading. US ≈ cm-18; EU ≈ 1.5·cm+2.5."""
    lengths = []
    cm = 22.0
    while cm <= 32.0 + 1e-9:
        us = cm - 18
        eu = round((1.5 * cm + 2.5) * 2) / 2
        us_s = f"{us:.0f}" if abs(us - round(us)) < 1e-9 else f"{us:.1f}"
        eu_s = f"{eu:.0f}" if abs(eu - round(eu)) < 1e-9 else f"{eu:.1f}"
        lengths.append(f"{cm:.1f} cm  ·  US {us_s}  ·  EU {eu_s}")
        cm += 0.5

    widths = []
    w = 8.0
    while w <= 12.5 + 1e-9:
        if w <= 8.75:    g = "B — Narrow"
        elif w <= 9.75:  g = "D — Standard"
        elif w <= 10.75: g = "2E — Wide"
        elif w <= 11.75: g = "4E — Extra wide"
        else:            g = "6E — Double extra wide"
        widths.append(f"{w:.2f} cm  ·  {g}")
        w += 0.25

    heights = [
        "Low-top  ·  collar below the malleolus",
        "Mid-top  ·  collar at the malleolus",
        "High-top  ·  collar above the malleolus",
    ]
    return lengths, widths, heights


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-embed", action="store_true",
                    help="keep remote image URLs instead of inlining data URIs")
    args = ap.parse_args()

    l1 = load_l1()
    tree, onto_rows = load_tree()
    print(f"ontology: {len(onto_rows)} rows, {len(tree)} L1 branches")

    images, dropped, embedded = load_images(tree, embed=not args.no_embed)
    print(f"images: {embedded} embedded, {dropped} stale rows dropped (path gone from ontology)")

    words = set()
    for l1w, br in tree.items():
        words.add(l1w)
        for l2, kids in br.items():
            words.add(l2)
            words.update(kids)
    # an L2 with no leaves is a path of its own (two-level tree, 2026-10-22)
    paths = sum(len(k) or 1 for br in tree.values() for k in br.values())
    # "full" = every L2 slot filled; 5 in the two-level tree, 31 nodes before
    branches_full = sum(
        1 for br in tree.values()
        if (len(br) >= 5 if all(not k for k in br.values())
            else len({*br.keys(), *(x for k in br.values() for x in k)}) + 1 >= 31)
    )

    lengths, widths, heights = size_options()
    stats = {
        "paths": paths, "words": len(words), "branches": branches_full,
        "imgPaths": len(images), "pages": 1081, "sents": 71017,
        "built": date.today().isoformat(),
    }

    data = (
        "const L1_PAIRS = " + json.dumps(l1, ensure_ascii=False) + ";\n"
        "const TREE = " + json.dumps(tree, ensure_ascii=False) + ";\n"
        "const IMAGES = " + json.dumps(images, ensure_ascii=False) + ";\n"
        "const LENGTHS = " + json.dumps(lengths, ensure_ascii=False) + ";\n"
        "const WIDTHS = " + json.dumps(widths, ensure_ascii=False) + ";\n"
        "const HEIGHTS = " + json.dumps(heights, ensure_ascii=False) + ";\n"
        "const STATS = " + json.dumps(stats, ensure_ascii=False) + ";"
    )

    frag = open(TEMPLATE, encoding="utf-8").read().replace("/*__KANSEI_DATA__*/", data)

    with open(OUT_FRAG, "w", encoding="utf-8") as f:
        f.write(frag)

    full = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            '</head>\n<body>\n' + frag + '\n</body>\n</html>\n')
    with open(OUT_FULL, "w", encoding="utf-8") as f:
        f.write(full)

    kb = len(full.encode()) / 1024
    print(f"\nwrote {OUT_FULL}  ({kb:,.0f} KB)")
    print(f"wrote {OUT_FRAG}")
    print(f"stats: {stats}")


if __name__ == "__main__":
    main()
