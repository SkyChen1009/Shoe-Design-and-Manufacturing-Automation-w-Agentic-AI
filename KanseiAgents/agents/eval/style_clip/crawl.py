"""Test-size training set for a shoe-specific style CLIP (Shoe-CLIP method, side views only).

Runs in KanseiAgents/.venv (openai, imagehash, the Trend/Translator modules).

    python crawl.py search [--round N]   Serper image search + download into raw/
    python crawl.py cache                reuse earlier paid Serper results that name one root (free)
    python crawl.py vet                  VLM vetting + caption, until TARGET per root or BUDGET

Between the two, `sideview.py` (in .venv-eval, local CLIP, free) writes
raw/sideview.json so only likely side views are sent to the paid vetting call.

Everything lands in results/style_clip/train_data/. Nothing is written to the
shared image table or assets.
"""
import argparse, base64, glob, hashlib, io, json, os, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
KA = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
for p in ("runtime", "agents/trend", "agents/translator"):
    sys.path.insert(0, os.path.join(KA, p))
import paths as P  # noqa: E402
import acquire  # noqa: E402
import image_vetting as V  # noqa: E402
from prune import prune  # noqa: E402
import imagehash  # noqa: E402
from PIL import Image  # noqa: E402

OUT = os.path.join(P.REPO, "results", "style_clip", "train_data")
RAW = os.path.join(OUT, "raw")
IMG = os.path.join(OUT, "images")
VET_CACHE = os.path.join(OUT, "vet_cache")
for d in (RAW, IMG, VET_CACHE):
    os.makedirs(d, exist_ok=True)
CANDS = os.path.join(OUT, "candidates.jsonl")
ACCEPTED = os.path.join(OUT, "dataset.jsonl")
LEDGER = os.path.join(OUT, "cost.json")
LOG = os.path.join(OUT, "vet_log.jsonl")

ROOTS = ("classic", "fashionable", "minimal", "sporty", "retro")
TARGET = 60            # per root: 50 train + 10 held out (user decision 2026-12-09)
BUDGET_USD = 10.0      # hard stop (user decision 2026-12-09)
CAPTION_MODEL = "gpt-4.1-mini"
# USD per 1M tokens (input, output); third-party listings checked 2026-12-09
PRICES = {"gpt-4o-mini": (0.15, 0.60), "gpt-4.1-mini": (0.40, 1.60)}
SERPER_USD_PER_QUERY = 0.003   # upper end: up to 3 credits per image query at $1 / 1k credits

ROUND_TEMPLATES = ("{l2} {root} sneaker side view",
                   "{root} {l2} sneaker side profile product photo",
                   # rounds 3-6 added 2026-12-09 to fill 60 per root
                   "{l2} {root} shoe lateral view white background",
                   "{root} {l2} low top sneaker side",
                   "{l2} {root} trainers side view",
                   "{root} {l2} sneakers profile view",
                   "{root} {l2} leather sneaker side view",
                   "{l2} {root} canvas sneaker side")

# Pilot round 9 (user request 2026-12-09): fashionable searched with the word "fashion".
# Label stays "fashionable" and GPT's five-way pick must still say fashionable.
# Rounds 10-14 added the same day to fill fashionable to 60 (user approved after the pilot).
# round: (template with each pinned L2, queries without an L2)
FASHION_ROUNDS = {
    9: ("{l2} fashion sneaker side view",
        ("fashion sneaker side view", "designer fashion sneaker side view")),
    10: ("{l2} fashion sneaker side profile product photo",
         ("fashion trainers side view", "luxury fashion sneaker side view")),
    11: ("{l2} fashion trainers side view",
         ("runway fashion sneaker side profile", "high fashion sneaker side view white background")),
    12: ("{l2} fashion shoe lateral view white background",
         ("streetwear fashion sneaker side view", "fashion week sneaker side view")),
    13: ("{l2} fashion low top sneaker side",
         ("designer fashion trainers side profile", "luxury fashion trainers lateral view")),
    14: ("{l2} fashion sneakers profile view",
         ("fashion sneakers profile view", "high fashion trainers side view")),
    # rounds 15-22: rounds 10-14 reached only 27/60
    15: ("{l2} fashion sneaker product photo side",
         ("designer sneakers side view white background", "luxury sneakers side profile")),
    16: ("{l2} fashion trainers lateral view",
         ("fashion brand sneaker side profile", "runway sneakers side view")),
    17: ("{l2} fashion sneaker side view isolated",
         ("fashion sneaker side view isolated", "designer trainers side view isolated")),
    18: ("{l2} fashion shoes sneaker side view",
         ("fashion shoes sneaker side view", "luxury designer trainers side view")),
    19: ("{l2} fashion sneaker side angle",
         ("fashion sneaker side angle", "designer sneaker side angle")),
    20: ("{l2} fashion trainers side profile",
         ("high fashion sneakers profile", "fashion house sneaker side view")),
    21: ("{l2} fashion sneaker lateral side",
         ("fashion label sneaker lateral side", "designer low top sneaker side view")),
    22: ("{l2} fashion sneakers side view white background",
         ("fashion sneakers side view white background", "luxury sneaker lateral view white background")),
}


# ── cost ledger ───────────────────────────────────────────────────────────
class Ledger:
    def __init__(self):
        self.lock = threading.Lock()
        self.d = json.load(open(LEDGER, encoding="utf-8")) if os.path.exists(LEDGER) else {
            "serper_live_queries": 0, "tokens": {}, "calls": {}}

    def usd(self):
        t = self.d["serper_live_queries"] * SERPER_USD_PER_QUERY
        for m, (i, o) in self.d["tokens"].items():
            pi, po = PRICES[m]
            t += i / 1e6 * pi + o / 1e6 * po
        return t

    def add_tokens(self, model, usage):
        base = next(k for k in PRICES if model.startswith(k))
        with self.lock:
            i, o = self.d["tokens"].get(base, (0, 0))
            self.d["tokens"][base] = (i + usage.prompt_tokens, o + usage.completion_tokens)
            self.d["calls"][base] = self.d["calls"].get(base, 0) + 1
            self.save()

    def add_query(self):
        with self.lock:
            self.d["serper_live_queries"] += 1
            self.save()

    def save(self):
        self.d["usd_estimate"] = round(self.usd(), 4)
        json.dump(self.d, open(LEDGER, "w", encoding="utf-8"), indent=1)


class Metered:
    """OpenAI client stand-in that records token usage of every chat call."""
    def __init__(self, client, ledger):
        def create(**kw):
            r = client.chat.completions.create(**kw)
            ledger.add_tokens(kw["model"], r.usage)
            return r
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def append_jsonl(path, obj, lock=threading.Lock()):
    with lock:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def pinned_l2():
    o = json.load(open(os.path.join(KA, "data", "ontology", "overrides.json"), encoding="utf-8"))
    return o["pinned"]


# ── stage A: search + download ───────────────────────────────────────────
def search(round_n, roots=ROOTS):
    l2s = pinned_l2()
    if round_n in FASHION_ROUNDS:
        tpl, plain = FASHION_ROUNDS[round_n]
        jobs = ([("fashionable", l2, tpl.format(l2=l2)) for l2 in l2s["fashionable"]]
                + [("fashionable", "-", q) for q in plain])
    else:
        tpl = ROUND_TEMPLATES[round_n - 1]
        jobs = [(root, l2, tpl.format(l2=l2, root=root)) for root in roots for l2 in l2s[root]]
    run_queries(jobs, round_n)


def run_queries(jobs, round_n):
    ledger = Ledger()
    ring = acquire.keyring()
    seen = {c["url"] for c in read_jsonl(CANDS)}
    for root, l2, q in jobs:
        images, cached = acquire.serper_search(q, ring.current, acquire.session(), ring)
        if not cached:
            ledger.add_query()
            time.sleep(acquire.REQUEST_DELAY)
        metas = [{"url": i["imageUrl"], "title": i.get("title", ""), "source": i.get("source", ""),
                  "query": q, "root": root, "l2": l2, "round": round_n}
                 for i in images if i.get("imageUrl") and i["imageUrl"] not in seen]
        got = acquire.fetch_batch(metas, exclude=seen)
        n = 0
        for c in got:
            seen.add(c["url"])
            rec = {k: c[k] for k in ("url", "title", "source", "query", "root", "l2", "round")}
            if c.get("reachable") and c.get("mime") in V.VLM_SUPPORTED_MIME:
                ext = c["mime"].split("/")[1].replace("jpeg", "jpg")
                rec["file"] = hashlib.sha1(c["url"].encode()).hexdigest() + "." + ext
                rec["mime"] = c["mime"]
                open(os.path.join(RAW, rec["file"]), "wb").write(c["bytes"])
                n += 1
            else:
                rec["skip"] = c.get("reason") or f"mime:{c.get('mime')}"
            append_jsonl(CANDS, rec)
        print(f"{root:12s} {q!r}: {len(images)} results, {n} downloaded ({'cache' if cached else 'live'})", flush=True)
    print(f"spent so far ~${ledger.usd():.3f}")


def from_cache(per_root=300):
    """Reuse earlier, already-paid Serper results whose query names exactly one root (free).

    Added 2026-12-09 when the Serper key ran out of credits after round 1.
    The root word in the query is the label, as for the new searches.
    """
    seen = {c["url"] for c in read_jsonl(CANDS)}
    pools = {r: [] for r in ROOTS}
    for f in sorted(os.listdir(P.CACHE_SERPER)):
        try:
            d = json.load(open(os.path.join(P.CACHE_SERPER, f), encoding="utf-8"))
        except Exception:
            continue
        q = (d.get("searchParameters") or {}).get("q", "")
        rs = [r for r in ROOTS if re.search(r"\b%s\b" % r, q.lower())]
        if len(rs) != 1:
            continue
        for i in d.get("images", []):
            u = i.get("imageUrl")
            if u and u not in seen:
                seen.add(u)
                pools[rs[0]].append({"url": u, "title": i.get("title", ""), "source": i.get("source", ""),
                                     "query": q, "root": rs[0], "l2": "cache:" + q, "round": 0})
    for root in ROOTS:
        metas = pools[root][:per_root]
        got = acquire.fetch_batch(metas)
        n = 0
        for c in got:
            rec = {k: c[k] for k in ("url", "title", "source", "query", "root", "l2", "round")}
            if c.get("reachable") and c.get("mime") in V.VLM_SUPPORTED_MIME:
                ext = c["mime"].split("/")[1].replace("jpeg", "jpg")
                rec["file"] = hashlib.sha1(c["url"].encode()).hexdigest() + "." + ext
                rec["mime"] = c["mime"]
                open(os.path.join(RAW, rec["file"]), "wb").write(c["bytes"])
                n += 1
            else:
                rec["skip"] = c.get("reason") or f"mime:{c.get('mime')}"
            append_jsonl(CANDS, rec)
        print(f"{root:12s} cache pool {len(pools[root])}, tried {len(metas)}, downloaded {n}", flush=True)


# ── stage C: vet + caption ───────────────────────────────────────────────
CAPTION_PROMPT = """You are writing a training caption for a sneaker-design model.
Look at the single shoe in the side-view photo and fill this template exactly,
describing only what is visible. Use plain everyday words.

A side view photo of one shoe. The type is [shoe type]. The upper is made of [material], [colours], featuring [details such as panels, stitching, overlays, logos, texture]. The vamp is [shape, material, colour]. The toe box is [shape, material, colour]. The heel counter is [shape, material, colour]. The eyelets and laces are [description, or "absent" if the shoe has none]. The sole is [sole type, thickness], [colour and pattern], designed for [function].

Then say which ONE of these five styles an ordinary shopper would most likely use
for this shoe: classic, fashionable, minimal, sporty, retro.

Respond with ONLY a JSON object:
{"caption": "<the filled template>", "style": "<one of the five>"}"""


def caption(png_bytes, client):
    b64 = base64.b64encode(png_bytes).decode()
    r = client.chat.completions.create(
        model=CAPTION_MODEL, temperature=0, max_tokens=450,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": CAPTION_PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}]}])
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", r.choices[0].message.content.strip())
    return json.loads(t)


def excluded():
    """Poll images (the users' Your-take picks, incl. the test shoes' references) never go into training.

    Matched by URL, and by IDENTICAL perceptual hash for a re-hosted copy. A phash
    distance > 0 is not used: on matted side views it calls different shoes the
    same (2026-12-09 pilot: 25 of 28 such matches were different shoes).
    """
    urls, hs = set(), []
    for m in glob.glob(os.path.join(KA, "data", "poll", "*", "manifest.json")):
        for st in json.load(open(m, encoding="utf-8"))["sets"]:
            for im in st["images"]:
                urls.add(im["url"])
    for f in glob.glob(os.path.join(KA, "data", "poll", "*", "set*", "*.png")):
        try:
            hs.append(imagehash.phash(Image.open(f)))
        except Exception:
            pass
    return urls, hs


def vet(roots=ROOTS, target=TARGET, only_round=None):
    from openai import OpenAI
    ledger = Ledger()
    client = Metered(OpenAI(api_key=acquire.load_key("OPENAI_API_KEY")), ledger)
    side = json.load(open(os.path.join(RAW, "sideview.json"), encoding="utf-8"))
    done = {r["url"] for r in read_jsonl(LOG)}
    have = read_jsonl(ACCEPTED)
    count = {r: sum(1 for x in have if x["root"] == r) for r in ROOTS}
    poll_urls, blocked = excluded()
    used = [imagehash.hex_to_hash(x["phash"]) for x in have]
    lock = threading.Lock()

    # the new side-view searches first, then the reused cache; inside each, interleave
    # the queries so one word does not fill the quota
    cands = [c for c in read_jsonl(CANDS) if c.get("file") and side.get(c["file"]) == "side" and c["url"] not in done]
    if only_round is not None:   # e.g. vet only the fashion pilot's candidates
        cands = [c for c in cands if c["round"] == only_round]
    by_root = {r: [] for r in ROOTS}
    for c in cands:
        by_root[c["root"]].append(c)

    def interleave(cs):
        groups, order = {}, []
        for c in cs:
            groups.setdefault(c["l2"], []).append(c)
        while any(groups.values()):
            for k in sorted(groups):
                if groups[k]:
                    order.append(groups[k].pop(0))
        return order

    for r in ROOTS:
        by_root[r] = (interleave([c for c in by_root[r] if c["round"] > 0])
                      + interleave([c for c in by_root[r] if c["round"] == 0]))

    def one(c):
        if ledger.usd() >= BUDGET_USD or count[c["root"]] >= target:
            return None
        if c["url"] in poll_urls:
            return {"url": c["url"], "root": c["root"], "result": "poll_image"}
        data = open(os.path.join(RAW, c["file"]), "rb").read()
        key = hashlib.sha1((c["url"] + "::v").encode()).hexdigest()
        cp = os.path.join(VET_CACHE, key + ".json")
        if os.path.exists(cp):
            raw = json.load(open(cp, encoding="utf-8"))
        else:
            try:
                raw = V.classify_image(data, c["mime"], client)
            except Exception as e:
                return {"url": c["url"], "root": c["root"], "result": f"vlm_failed:{e}"[:200]}
            json.dump(raw, open(cp, "w", encoding="utf-8"))
        v = V.v_verdict(raw)
        rec = {"url": c["url"], "root": c["root"], "query": c["query"], "view": v["view_quality"],
               "shoe_count": v["shoe_count"], "reject": v["reject_reason"]}
        if v["reject_reason"] or v["view_quality"] != "lateral" or v["shoe_count"] != 1:
            rec["result"] = "rejected"
            return rec
        png, info = prune(data, background_uniform=v["background_uniform"], expect_shoes=1)
        if png is None:
            rec["result"] = "prune:" + str(info.get("reason"))
            return rec
        ph = imagehash.phash(Image.open(io.BytesIO(png)))
        with lock:
            if any(ph - b == 0 for b in blocked):
                rec["result"] = "poll_image"
                return rec
            if any(ph - u == 0 for u in used):
                rec["result"] = "duplicate"
                return rec
            if count[c["root"]] >= target or ledger.usd() >= BUDGET_USD:
                return None
        try:
            cap = caption(png, client)
        except Exception as e:
            rec["result"] = f"caption_failed:{e}"[:200]
            return rec
        rec["style_llm"] = cap.get("style", "").strip().lower()
        if rec["style_llm"] != c["root"]:
            rec["result"] = "style_disagrees"
            return rec
        with lock:
            if count[c["root"]] >= target or any(ph - u == 0 for u in used):
                return None
            name = hashlib.sha1(c["url"].encode()).hexdigest() + ".png"
            os.makedirs(os.path.join(IMG, c["root"]), exist_ok=True)
            open(os.path.join(IMG, c["root"], name), "wb").write(png)
            used.append(ph)
            count[c["root"]] += 1
            append_jsonl(ACCEPTED, {"root": c["root"], "l2": c["l2"], "query": c["query"], "url": c["url"],
                                    "title": c["title"], "image": f"images/{c['root']}/{name}",
                                    "phash": str(ph), "caption": cap["caption"], "style_llm": rec["style_llm"]})
        rec["result"] = "accepted"
        return rec

    with ThreadPoolExecutor(max_workers=V.VET_WORKERS) as pool:
        for r in roots:
            todo = by_root[r]
            i = 0
            while i < len(todo) and count[r] < target and ledger.usd() < BUDGET_USD:
                batch = todo[i:i + V.VET_WORKERS * 2]
                i += len(batch)
                for rec in pool.map(one, batch):
                    if rec:
                        append_jsonl(LOG, rec)
            print(f"{r:12s} {count[r]}/{target}  (looked at {i} of {len(todo)} side-view candidates)  ~${ledger.usd():.3f}", flush=True)
    if ledger.usd() >= BUDGET_USD:
        print(f"BUDGET reached: ~${ledger.usd():.2f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=("search", "cache", "vet"))
    ap.add_argument("--round", type=int, default=1)
    ap.add_argument("--roots", default=",".join(ROOTS))
    ap.add_argument("--target", type=int, default=TARGET)
    ap.add_argument("--only-round", type=int, default=None)
    a = ap.parse_args()
    {"search": lambda: search(a.round, tuple(a.roots.split(","))), "cache": from_cache, "vet": lambda: vet(tuple(a.roots.split(",")), a.target, a.only_round)}[a.stage]()
