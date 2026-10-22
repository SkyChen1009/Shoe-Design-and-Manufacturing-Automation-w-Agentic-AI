"""
Kansei Studio backend: serves the page and runs the click-driven steps.

The ontology is fixed at five roots with five L2 words each (2026-10-22), so
this server no longer places new words. It loads the tree, and on a click
fetches/replaces a path's image or turns the user's choice into a design.

Endpoints
  GET  /                  the page (ui/kansei_studio.html)
  GET  /api/health        ontology status
  POST /api/images        acquire + vet one image per path
  POST /api/refetch       ban an image and find a replacement
  POST /api/mesh          Meshy reconstruction of one exemplar (30 credits)
  POST /api/design        chosen words + foot size -> design image -> mesh

Run:  python server.py          then open http://127.0.0.1:5000
"""
import os
import re
import sys
import csv
import json
import time
from collections import defaultdict

from flask import Flask, request, jsonify, send_from_directory

UI_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(UI_DIR)          # KanseiAgents/, the shared data root

# Agent folders. The engine imports from four of them and owns none: it is the
# runtime that wires the agents together, not a fifth agent.
TRANSLATOR = os.path.join(ROOT, "KanseiTranslatorAgent")
TREND = os.path.join(ROOT, "TrendMarketIntelligenceAgent")
VISUAL = os.path.join(ROOT, "VisualDesignAgent")
MESHGEN = os.path.join(ROOT, "3DMeshGenerationAgent")

ONTOLOGY_DIR = os.path.join(TRANSLATOR, "ontology")   # R7/R8 gates, lexicon
CRAWLER = os.path.join(TREND, "crawler")              # acquired page corpus
CACHE_DIR = os.path.join(CRAWLER, "cache")
sys.path.insert(0, ONTOLOGY_DIR)

# The Trend agent's acquisition service. Every network call this server makes ??# tier-0 page search and per-path image search alike ??goes through it, so the
# engine holds no HTTP code of its own.
TREND_SCRIPTS = os.path.join(TREND, "skills", "market-intel-target-search",
                             "scripts")
if TREND_SCRIPTS not in sys.path:
    sys.path.insert(0, TREND_SCRIPTS)
TIS_SCRIPTS = os.path.join(TRANSLATOR, "skills", "kansei-image-vetting",
                           "scripts")
if TIS_SCRIPTS not in sys.path:
    sys.path.insert(0, TIS_SCRIPTS)



app = Flask(__name__, static_folder=None)


class Ontology:
    def __init__(self):
        self.tree = {}
        self.l1_words = []
        self.opposite = {}
        self.l2_cutoff = {}   # l1 -> 5th place L1_L2_score
        self.l3_cutoff = {}   # (l1,l2) -> 5th place L2_L3_score
        self.all_words = set()

    def load(self):
        with open(os.path.join(ROOT, "kansei_L1_final.csv"), encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                p, n = r["Positive"].lower(), (r.get("Opposite") or "").lower()
                self.l1_words.append(p)
                if n:                    # single roots since 2026-10-22
                    self.l1_words.append(n)
                    self.opposite[p] = n
                    self.opposite[n] = p

        rows = list(csv.DictReader(
            open(os.path.join(ROOT, "kansei_final_ontology.csv"), encoding="utf-8-sig")))
        l2s, l3s = defaultdict(dict), defaultdict(dict)
        for r in rows:
            l1, l2, l3 = r["L1"], r["L2"], r["L3"]
            if not l1 or not l2:
                continue
            self.tree.setdefault(l1, {}).setdefault(l2, [])
            if l3 and l3 not in self.tree[l1][l2]:
                self.tree[l1][l2].append(l3)
            try:
                l2s[l1][l2] = float(r["L1_L2_score"])
                if l3:
                    l3s[(l1, l2)][l3] = float(r["L2_L3_score"])
            except (ValueError, KeyError):
                pass
        for l1, d in l2s.items():
            v = sorted(d.values(), reverse=True)
            self.l2_cutoff[l1] = v[4] if len(v) >= 5 else (v[-1] if v else 0.0)
        for k, d in l3s.items():
            v = sorted(d.values(), reverse=True)
            self.l3_cutoff[k] = v[4] if len(v) >= 5 else (v[-1] if v else 0.0)

        for l1, br in self.tree.items():
            self.all_words.add(l1)
            for l2, kids in br.items():
                self.all_words.add(l2)
                self.all_words.update(kids)
        print(f"ontology loaded: {len(self.tree)} branches, {len(self.all_words)} words")

    def branch_words(self, l1):
        s = {l1}
        for l2, kids in self.tree.get(l1, {}).items():
            s.add(l2)
            s.update(kids)
        return s


ONTO = Ontology()


def _load_image_vetting():
    """The vetting module lives with its skill: see
    KanseiTranslatorAgent/skills/kansei-image-vetting/. Loaded lazily so a
    missing API key cannot stop the server from starting."""
    import importlib.util
    p = os.path.join(TIS_SCRIPTS, "image_vetting.py")
    if not os.path.exists(p):
        return None
    spec = importlib.util.spec_from_file_location("image_vetting", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def acquire_images(l1, l2, l3, want=1, extra_exclude=()):
    """Per-path image acquisition + vetting for the paths a placement just
    created. Separate from /api/place so the path renders immediately and
    images arrive after -- each one costs a search plus a vision call."""
    ts = _load_image_vetting()
    if ts is None:
        return [], "image_vetting.py not found"
    try:
        import acquire                    # the Trend agent's acquisition service
        from sd_score import score_path, MAX_ATTACH_ROUNDS
        from openai import OpenAI
        oa = acquire.load_key("OPENAI_API_KEY")
        ring = acquire.keyring()
        if not ring.current or not oa:
            return [], "SERPER_API_KEY / OPENAI_API_KEY not configured"
        client = OpenAI(api_key=oa)
        row = {"L1": l1, "L2": l2, "L3": l3}

        # every image already committed anywhere in the ontology, plus the
        # permanent ban list and anything the caller is explicitly rejecting
        used_urls, used_hashes = set(ts.load_exclusions()), []
        used_urls.update(extra_exclude)
        tsv = os.path.join(ROOT, "kansei_target_images.tsv")
        if os.path.exists(tsv):
            with open(tsv, encoding="utf-8-sig") as f:
                for r0 in csv.DictReader(f, delimiter="\t"):
                    used_urls.add(r0["Image_URL"])
                    if r0.get("Phash"):
                        used_hashes.append((r0["Phash"], r0["Image_URL"]))

        # Walks the SAME ladder and applies the SAME gates as the batch crawler.
        # It previously ran one query and skipped Agents W and S entirely, so an
        # image added through the interface reached the TSV under a weaker
        # standard than one added by target_search.py -- two doors into the same
        # dataset with different locks, and nothing on the row to say which.
        out, query = [], None
        for rnd in range(1, MAX_ATTACH_ROUNDS + 1):
            if len(out) >= want:
                break
            query, metas = acquire.search_round(row, rnd, ring=ring)
            if query is None:
                break
            pos = 0
            while len(out) < want and pos < len(metas):
                batch = acquire.fetch_batch(metas[pos:pos + 8], exclude=used_urls)
                pos += 8
                for cand in batch:
                    if len(out) >= want:
                        break
                    url = cand["url"]
                    r = ts.vet_candidate(cand, client)
                    if not r.get("accept"):
                        continue
                    ph = r.get("phash")
                    if ph and ts.phash_is_duplicate(ph, used_hashes):
                        continue
                    asset, sd = r.get("asset"), None
                    if asset:                       # path scoring, as in batch
                        try:
                            with open(os.path.join(ts.ASSETS, asset), "rb") as af:
                                sd = score_path(af.read(), "image/png",
                                                l1, l2, l3, client)
                            if not sd.get("accept"):
                                continue
                        except Exception:
                            sd = None               # scoring failure never blocks
                    out.append({"url": url, "title": cand.get("title", "")[:90],
                                "source": cand.get("source", ""),
                                "confidence": r.get("confidence"), "phash": ph,
                                "asset": asset, "round": rnd, "query": query,
                                # full vetting result, so a caller that commits
                                # this row writes the same columns the batch
                                # crawler does rather than a thinner variant
                                "view_quality": r.get("view_quality", ""),
                                "shoe_count": r.get("shoe_count", ""),
                                "trimmed": 1 if r.get("trimmed") else 0,
                                "fused": 1 if r.get("fused") else 0,
                                "sd": sd if asset else None})
                    used_urls.add(url)
                    if ph:
                        used_hashes.append((ph, url))
        return out, None
    except Exception as e:
        return [], f"{type(e).__name__}: {str(e)[:120]}"


@app.route("/")
def index():
    return send_from_directory(UI_DIR, "kansei_studio.html")


@app.route("/api/health")
def health():
    return jsonify({"ready": bool(ONTO.tree), "branches": len(ONTO.tree)})


@app.route("/api/images", methods=["POST"])
def api_images():
    """Acquire and vet images for ONE new path.

    The cached corpus has no images near a word it does not contain, so a new
    path always lands on the coverage-gap route: a targeted per-path search,
    vetted by the same rules the batch pass uses (URL uniqueness,
    reachability, VLM real-product + view check, perceptual-hash
    uniqueness). Images are never borrowed from a neighbouring path."""
    paths = (request.get_json(silent=True) or {}).get("paths") or []
    out, errs = [], []
    for p in paths[:6]:
        l1, l2, l3 = (list(p) + [None, None, None])[:3]
        l3 = l3 or ""                    # two-level tree: the L2 is the path
        imgs, err = acquire_images(l1, l2, l3, want=1)
        if err:
            errs.append(err)
        for im in imgs:
            im.update(l1=l1, l2=l2, l3=l3)
            out.append(im)
    return jsonify({"ok": True, "images": out,
                    "error": errs[0] if errs and not out else None})


@app.route("/api/refetch", methods=["POST"])
def api_refetch():
    """Replace the image on ONE path, because a human looked at it and said no.

    Three things have to happen together or the refetch is theatre:

      1. BAN the rejected URL. Rule 1 seeds `used_images` from the committed
         TSV, so merely deleting the row frees the URL again ??and the rejected
         image is usually still the top search hit, so it comes straight back.
         The ban goes in `kansei_image_exclusions.txt` with the reason and date.
      2. DROP the row, so the path is no longer 'done'.
      3. SEARCH AGAIN and commit the replacement with the same columns the
         batch crawler writes ??not a thinner variant, or the two entry points
         drift apart again.

    Costs a search plus vision calls, so it is strictly user-initiated.
    """
    d = request.get_json(silent=True) or {}
    # l3 may be empty: in the two-level tree (2026-10-22) a path is (L1, L2)
    l1, l2, l3 = d.get("l1"), d.get("l2"), d.get("l3") or ""
    reject = (d.get("url") or "").strip()
    if not (l1 and l2):
        return jsonify({"ok": False, "reason": "missing path"}), 400

    ts = _load_image_vetting()
    if ts is None:
        return jsonify({"ok": False, "reason": "image_vetting unavailable"}), 500

    # 1. SEARCH FIRST, destroy nothing yet.
    #
    # The first version banned the URL and dropped the row up front, then
    # searched. When the search found nothing the path was left EMPTY with its
    # only image banned ??strictly worse than before the user clicked, and not
    # recoverable from the interface. Observed live on light/airy/effortless.
    #
    # So: nothing is committed until a replacement actually exists. A failed
    # refetch is a no-op the user can simply try again.
    imgs, err = acquire_images(l1, l2, l3, want=1,
                               extra_exclude={reject} if reject else ())
    if err or not imgs:
        return jsonify({"ok": False, "kept": True,
                        "reason": err or "no replacement found ??keeping the "
                                         "current image"})
    im = imgs[0]

    # 2. a replacement exists: NOW ban the rejected URL
    if reject:
        try:
            with open(ts.EXCLUSIONS, "a", encoding="utf-8") as f:
                f.write(f"\n# rejected in the UI {time.strftime('%Y-%m-%d')} "
                        f"on {l1}/{l2}/{l3}\n{reject}\n")
        except Exception as e:
            return jsonify({"ok": False, "kept": True,
                            "reason": f"could not ban: {e}"}), 500

    # 3. swap the row
    try:
        with open(ts.OUT_TSV, encoding="utf-8-sig") as f:
            rd = csv.DictReader(f, delimiter="\t")
            fields, rows = rd.fieldnames, list(rd)
        kept = [r for r in rows
                if not (r["L1"] == l1 and r["L2"] == l2 and r["L3"] == l3)]
        if len(kept) != len(rows):
            with open(ts.OUT_TSV, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=fields, delimiter="\t",
                                   extrasaction="ignore")
                w.writeheader()
                w.writerows(kept)
    except Exception as e:
        return jsonify({"ok": False, "reason": f"could not drop row: {e}"}), 500
    sd = im.get("sd") or {}
    try:
        with open(ts.OUT_TSV, "a", newline="", encoding="utf-8-sig") as f:
            csv.writer(f, delimiter="\t").writerow([
                l1, l2, l3, im.get("query", ""), im["url"], im.get("title", ""),
                im.get("source", ""), f"{im.get('confidence') or 0:.2f}",
                im.get("phash") or "", im.get("asset") or "",
                sd.get("sd_score", ""), f"{sd.get('sd_confidence', 0):.2f}",
                ",".join(sd.get("words_confirmed", [])),
                ",".join(sd.get("words_not_determinable", [])),
                json.dumps(sd.get("intensities", {})),
                ",".join(sd.get("words_unconfirmed", [])),
                sd.get("gate_margin", ""), im.get("view_quality", ""),
                im.get("round", ""), im.get("shoe_count", ""),
                im.get("trimmed", 0), im.get("fused", 0)])
    except Exception as e:
        return jsonify({"ok": False, "reason": f"could not commit: {e}"}), 500

    # hand back the PRUNED asset ??what the pipeline actually committed
    uri = None
    try:
        from PIL import Image as _Im
        from io import BytesIO as _B
        import base64 as _b64
        with open(os.path.join(ts.ASSETS, im["asset"]), "rb") as af:
            pic = _Im.open(_B(af.read())).convert("RGB")
        if pic.width > 340:
            pic = pic.resize((340, round(pic.height * 340 / pic.width)))
        buf = _B()
        pic.save(buf, "JPEG", quality=72, optimize=True)
        uri = "data:image/jpeg;base64," + _b64.b64encode(buf.getvalue()).decode()
    except Exception:
        pass

    return jsonify({"ok": True, "u": uri, "source": im.get("source", ""),
                    "view": im.get("view_quality", ""), "round": im.get("round"),
                    "shoe_count": im.get("shoe_count"), "url": im["url"]})


MESH_DIR = os.path.join(VISUAL, "skills", "mesh-parameter-extraction", "meshes")
MESH_SCRIPTS = os.path.join(MESHGEN, "skills", "mesh-design-spec", "scripts")
if MESH_SCRIPTS not in sys.path:
    sys.path.insert(0, MESH_SCRIPTS)
MESHY_SCRIPTS = os.path.join(VISUAL, "skills", "mesh-parameter-extraction",
                             "scripts")
if MESHY_SCRIPTS not in sys.path:
    sys.path.insert(0, MESHY_SCRIPTS)


@app.route("/vendor/<path:fn>")
def vendor(fn):
    return send_from_directory(os.path.join(UI_DIR, "vendor"), fn)


@app.route("/mesh/<path:fn>")
def mesh_file(fn):
    return send_from_directory(MESH_DIR, fn)


@app.route("/api/mesh", methods=["POST"])
def api_mesh():
    """Generate (or reuse) a mesh for one committed path, scaled to the user's foot.

    COSTS 30 MESHY CREDITS on a cache miss, so it is strictly click-driven and
    reuses any mesh already generated for the same asset. The asset sha1 is the
    cache key: the same picture always yields the same reconstruction, and the
    path it is attached to does not change the geometry.
    """
    d = request.get_json(silent=True) or {}
    # l3 may be empty: in the two-level tree (2026-10-22) a path is (L1, L2)
    l1, l2, l3 = d.get("l1"), d.get("l2"), d.get("l3") or ""
    if not (l1 and l2):
        return jsonify({"ok": False, "reason": "missing path"}), 400
    try:
        foot_len = float(d.get("foot_length_mm") or 0)
        foot_wid = float(d.get("foot_width_mm") or 0)
    except (TypeError, ValueError):
        foot_len = foot_wid = 0
    # A foot is 150-400 mm. Anything near 15-40 is CENTIMETRES sent as
    # millimetres -- the exact bug that scaled every mesh to a 41 mm shoe and
    # spent real credits doing it. Refuse loudly rather than convert silently:
    # a wrong unit that gets quietly fixed here would hide the caller's fault.
    if 0 < foot_len < 60:
        return jsonify({"ok": False,
                        "reason": f"foot length {foot_len} looks like CENTIMETRES. "
                                  f"This API works in millimetres — send "
                                  f"{foot_len * 10:.0f}."}), 400
    if foot_len and not (150 <= foot_len <= 400):
        return jsonify({"ok": False,
                        "reason": f"foot length {foot_len} mm is outside the "
                                  f"human range (150-400 mm)"}), 400
    if foot_len <= 0 or foot_wid <= 0:
        return jsonify({"ok": False,
                        "reason": "enter foot length and width first ??the mesh "
                                  "has no scale without them"}), 400
    collar = _norm_collar(d.get("collar"))
    use = d.get("use") or "athletic"

    # the committed row for this path
    row = None
    tsv = os.path.join(ROOT, "kansei_target_images.tsv")
    if os.path.exists(tsv):
        with open(tsv, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if (r["L1"], r["L2"], r["L3"]) == (l1, l2, l3) and r.get("Asset"):
                    row = r
                    break
    if row is None:
        return jsonify({"ok": False, "reason": "no vetted image on this path"}), 404

    stem = os.path.splitext(row["Asset"])[0]
    glb = os.path.join(MESH_DIR, stem + ".glb")
    stl = os.path.join(MESH_DIR, stem + ".stl")
    cached = os.path.exists(glb) and os.path.exists(stl)

    try:
        import meshy_client
        from resolve_size import resolve
        from scale_mesh import scale_to_last

        if not cached:
            asset_path = os.path.join(
                TIS_SCRIPTS, "..", "assets", row["Asset"])
            if not os.path.exists(asset_path):
                return jsonify({"ok": False, "reason": "asset file missing"}), 404
            meshy_client.generate(asset_path, stem=stem,
                                  formats=("glb", "stl"), verbose=False)

        last = resolve(foot_len, foot_wid, collar, use)
        rep = scale_to_last(stl, last)
    except Exception as e:
        return jsonify({"ok": False,
                        "reason": f"{type(e).__name__}: {str(e)[:200]}"}), 500

    phys = rep["physical_mm"]
    # conformance: uniform scaling can satisfy ONE dimension. Length is set
    # exactly; girth is whatever the photograph implied. Reporting the gap is
    # the point ??a shoe that fits long and loose is a fitting failure, and it
    # is invisible unless the number is shown.
    implied_girth = round(phys["width"] * 2.42, 1)
    return jsonify({
        "ok": True, "cached": cached,
        "glb_url": f"/mesh/{stem}.glb",
        "physical_mm": phys,
        "scale_factor": rep["scale_factor"],
        "facets": rep["facets"],
        "last": last,
        "conformance": {
            "length_target_mm": last["last_length_mm"],
            "length_actual_mm": phys["length"],
            "girth_target_mm": last["ball_girth_mm"],
            "girth_implied_mm": implied_girth,
            "girth_delta_mm": round(implied_girth - last["ball_girth_mm"], 1),
        },
        "provenance": {
            "path": f"{l1} / {l2} / {l3}",
            "asset": row["Asset"], "source": row.get("Source", ""),
            "sd_score": row.get("SD_Score", ""),
            "sd_evidence": row.get("SD_Evidence", ""),
            "view_quality": row.get("View_Quality", ""),
            "shoe_count": row.get("Shoe_Count", ""),
            "fused": row.get("Fused", ""),
            "gate_margin": row.get("Gate_Margin", ""),
            "words_unconfirmed": row.get("Words_Unconfirmed", ""),
        },
    })


def _norm_collar(v):
    """Accept whatever the interface sends and return low|mid|high.

    The select carries human labels ("Low-top  繚  collar below the malleolus"),
    not the enum the resolver expects, so passing its value straight through
    raised `collar must be one of ['high','low','mid']` the moment anyone
    pressed Generate. Normalised here rather than at the call site because
    three endpoints read this field and each would otherwise need the fix.
    """
    s = str(v or "").strip().lower()
    for k in ("high", "mid", "low"):
        if s.startswith(k) or f"{k}-top" in s:
            return k
    return "low"


@app.route("/generated/<path:fn>")
def generated_file(fn):
    # send_from_directory keeps `fn` inside the root
    return send_from_directory(
        os.path.join(MESH_SCRIPTS, "..", "generated"), fn)


@app.route("/api/design", methods=["POST"])
def api_design():
    """THE LAST STEP: selected kansei words + the user's size -> a new design.

        words + parameters -> design brief -> generated image -> V gate
                           -> prune -> Meshy -> scaled to the user's last

    The parameters come from the exemplars already attached to the chosen
    paths, so the kansei selection genuinely shapes the output rather than
    merely picking a photograph. The generated image faces the SAME Agent V
    gate as a crawled one -- a synthetic image is cheap to make and easy to
    over-trust, so it gets no free pass.

    Costs one image generation plus 30 Meshy credits, so it only ever runs on
    an explicit click.
    """
    d = request.get_json(silent=True) or {}
    words = [w for w in (d.get("words") or []) if w]
    if not words:
        return jsonify({"ok": False, "reason": "choose at least one word"}), 400
    try:
        foot_len = float(d.get("foot_length_mm") or 0)
        foot_wid = float(d.get("foot_width_mm") or 0)
    except (TypeError, ValueError):
        foot_len = foot_wid = 0
    # A foot is 150-400 mm. Anything near 15-40 is CENTIMETRES sent as
    # millimetres -- the exact bug that scaled every mesh to a 41 mm shoe and
    # spent real credits doing it. Refuse loudly rather than convert silently:
    # a wrong unit that gets quietly fixed here would hide the caller's fault.
    if 0 < foot_len < 60:
        return jsonify({"ok": False,
                        "reason": f"foot length {foot_len} looks like CENTIMETRES. "
                                  f"This API works in millimetres — send "
                                  f"{foot_len * 10:.0f}."}), 400
    if foot_len and not (150 <= foot_len <= 400):
        return jsonify({"ok": False,
                        "reason": f"foot length {foot_len} mm is outside the "
                                  f"human range (150-400 mm)"}), 400
    if foot_len <= 0 or foot_wid <= 0:
        return jsonify({"ok": False,
                        "reason": "enter foot length and width ??the design has "
                                  "no scale without them"}), 400
    collar = _norm_collar(d.get("collar"))
    want_mesh = bool(d.get("mesh", True))

    try:
        sys.path.insert(0, os.path.join(MESHGEN, "skills", "mesh-design-spec",
                                        "scripts"))
        import synthesize_image as SY
        import extract_2d as EX
        from resolve_size import resolve
        import acquire
        from openai import OpenAI
        client = OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))

        # EXEMPLARS FOR THE PATHS THE USER ACTUALLY CHOSE.
        #
        # The previous match was `L3 in words or L2 in words or L1 in words`.
        # The L1 root is in `words` for every design and every row shares it, so
        # that matched ALL rows and took the first three in file order -- every
        # design was built from the same three images regardless of selection.
        # That is why the results all looked alike.
        #
        # Now: a row counts only if it lies on a selected path, and leaf matches
        # outrank branch matches, because the leaf is what the user picked to
        # differentiate with.
        sel_l1 = d.get("l1") or (words[0] if words else None)
        sel_l2 = set(d.get("l2") or [])
        sel_l3 = set(d.get("l3") or [])
        if not sel_l2 and not sel_l3:          # flat `words` fallback
            sel_l2 = set(words[1:]) if len(words) > 1 else set()

        params, sources, weights = {}, [], []
        tsv = os.path.join(ROOT, "kansei_target_images.tsv")
        cand = []
        if os.path.exists(tsv):
            with open(tsv, encoding="utf-8-sig") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    if not r.get("Asset") or (sel_l1 and r["L1"] != sel_l1):
                        continue
                    if r["L3"] in sel_l3:
                        rank = 0                       # exact leaf the user chose
                    elif r["L2"] in sel_l2 and not sel_l3:
                        rank = 1                       # branch chosen, no leaf
                    elif r["L2"] in sel_l2:
                        rank = 2                       # sibling of a chosen leaf
                    else:
                        continue                       # not on a selected path
                    try:
                        sd = float(r.get("SD_Score") or 0)
                    except ValueError:
                        sd = 0.0
                    try:
                        gm = float(r.get("Gate_Margin") or 0)
                    except ValueError:
                        gm = 0.0
                    cand.append((rank, -(sd * max(gm, 0.1)), r))
        cand.sort(key=lambda x: (x[0], x[1]))
        # Every selected leaf contributes, weighted -- not first-wins. Merging
        # with setdefault let one exemplar decide every contested parameter, so
        # picking three leaves produced the same design as picking one.
        entries = []
        for rank, _score, r in cand[:6]:
            ap = os.path.join(TRANSLATOR, "skills", "kansei-image-vetting",
                              "assets", r["Asset"])
            if not os.path.exists(ap):
                continue
            try:
                ex = EX.extract(ap, client)
            except Exception:
                continue
            label = f'{r["L2"]}/{r["L3"]}'
            weight = {0: 1.0, 1: 0.6, 2: 0.25}.get(rank, 0.15)
            try:
                weight *= max(float(r.get("SD_Score") or 1), 0.5)
            except ValueError:
                pass
            entries.append((label, weight, ex.get("parameters") or {}))
            sources.append(label)
            weights.append(round(weight, 3))

        import aggregate as AG
        params, agg_report = AG.aggregate(entries, corpus=AG.corpus_stats())
        diff = AG.differentiation(entries)

        last = resolve(foot_len, foot_wid, collar, "athletic")
        stem = "design_" + "_".join(words)[:48].replace(" ", "-")
        # One generated image per design (synthesize_image). The component
        # route (six studies + one compound = seven generations) was dropped
        # on 2026-10-22 to keep image spend down.
        res = SY.pipeline(words, params, last, client, stem=stem,
                          do_mesh=want_mesh, verbose=False)
    except Exception as e:
        return jsonify({"ok": False,
                        "reason": f"{type(e).__name__}: {str(e)[:200]}"}), 500


    if not res.get("ok"):
        img = res.get("image")
        return jsonify({"ok": False, "stage": res.get("stage"),
                        "reason": res.get("reason"),
                        "image": ("/generated/" + os.path.basename(img)) if img else None,
                        "repairs": res.get("repairs") or [],
                        "prompt": res.get("prompt")})

    out = {
        "ok": True,
        "image": "/generated/" + os.path.basename(res["image"]),
        "prompt": res["prompt"],
        "words": words,
        "parameter_sources": sources,
        "parameters_used": res.get("parameters") or {
            k: v for k, v in params.items() if isinstance(v, (int, float))},
        "repairs": res.get("repairs") or [],
        "aggregation": {
            "sources": sources, "weights": weights,
            "conflicts": (agg_report or {}).get("conflicts", []),
            "provenance": (agg_report or {}).get("provenance", {}),
            "differentiation": diff,
        },
        "last": last,
    }
    # Does this design differ from the ones made for OTHER words? Reported, not
    # yet enforced -- the Mesh Generation agent loop will use it as a gate.
    try:
        import diversity as DV
        built = res.get("parameters") or params
        out["diversity"] = DV.check(words, built)
        DV.record(words, built, stem=stem)
    except Exception as e:
        out["diversity_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    m = res.get("mesh") or {}
    if m.get("files", {}).get("glb"):
        stem_g = os.path.splitext(os.path.basename(m["files"]["glb"]))[0]
        # The path is stable across regenerations, so the browser would serve the
        # PREVIOUS glb from cache and the viewer would show a mesh that is not
        # the one just made. Tie the URL to the task, so a new mesh is a new URL.
        out["glb_url"] = f"/mesh/{stem_g}.glb?v={m.get('task_id','')}"
        out["credits"] = m.get("credits")
        out["mesh_task"] = m.get("task_id")
        # A resumed task honestly reports 0 credits, which read as "free" rather
        # than "you are looking at an older mesh". Say which it is.
        out["mesh_resumed"] = bool(m.get("resumed"))
    if res.get("scaled"):
        out["physical_mm"] = res["scaled"]["physical_mm"]
        out["facets"] = res["scaled"]["facets"]
        # Measure the finished mesh against the spec rather than assuming it.
        # scale_to_last forces the LENGTH, so reporting that alone proves
        # nothing; the ball-width check is the one that can actually fail.
        try:
            from verify_mesh import verify
            stl = (res.get("mesh") or {}).get("files", {}).get("stl")
            if stl:
                scaled_stl = stl.replace(".stl", ".scaled.stl")
                # GRADE AGAINST THE SPEC THE SHOE WAS ACTUALLY BUILT FROM.
                # `params` is the raw aggregate; the pipeline runs repair()
                # over it and builds every component study from the REPAIRED
                # values. Passing the raw aggregate graded the mesh against
                # numbers no part of the design ever saw — counter 91.1 mm when
                # the image was drawn to 77.0 mm — so both the passes and the
                # failures were measured against fiction.
                out["verification"] = verify(
                    scaled_stl if os.path.exists(scaled_stl) else stl, last,
                    spec=(res.get("parameters") or params))
        except Exception as e:
            out["verification_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    return jsonify(out)


if __name__ == "__main__":
    ONTO.load()
    # Loopback stays the DEFAULT: this server has no authentication and its
    # endpoints write to the image table and spend API credit, so it must not become
    # reachable from the network by accident. A container is the one case where
    # loopback is wrong -- 127.0.0.1 inside the namespace is unreachable from
    # the host -- so the Docker image sets KANSEI_HOST=0.0.0.0 explicitly and
    # publishes the port only to the host's loopback. Nothing else should.
    host = os.environ.get("KANSEI_HOST", "127.0.0.1")
    port = int(os.environ.get("KANSEI_PORT", "5000"))
    print(f"\n  Kansei Studio -> http://{'localhost' if host == '0.0.0.0' else host}:{port}\n")
    # threaded=False: the image table is rewritten in place by refetch and
    # vetting, and one writer at a time is the simplest correct policy.
    app.run(host=host, port=port, debug=False, threaded=False)

