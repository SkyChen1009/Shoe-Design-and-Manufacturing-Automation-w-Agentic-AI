"""
The Lead agent's poll: learn what a kansei root means to THIS user, then find
images for the root's five paths that match that reading.

    python agents/lead/poll.py build retro          # make the shared poll set
    python agents/lead/poll.py show retro           # print it
    python agents/lead/poll.py refresh retro        # new set (user picked none)
    python agents/lead/poll.py read retro p1 p3     # user picked p1, p3
    python agents/lead/poll.py fill retro <reading> # find images for the 5 paths

DECISIONS (user, 2026-10-27)
  * Every new user sees the SAME five images per root. The set is refreshed --
    in the same folder, the old set kept under history/ -- only when a user
    picks none of them.
  * A user's picks are positives, the rest negatives. Claude turns the
    difference into a short reading (what the user means / does not mean) and
    writes the search queries for the root's five paths. The reading is
    internal; the user never sees it.
  * Images found under a reading go to the SHARED image table, tagged with the
    reading id (column `Reading`). Same picks -> same reading id, so two users
    who answer alike share one search.
  * No CLIP pre-filter.

DATA  data/poll/<root>/
  manifest.json      the current set: [{id, file, url, style}], plus history
  p1.png .. p5.png   the five images shown
  history/<n>/       earlier sets, kept when refreshed
  readings/<id>.json one file per distinct answer
"""
import csv
import glob
import hashlib
import json
import os
import shutil
import sys
import time

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
import llm  # noqa: E402
import acquire  # noqa: E402
import image_vetting as T  # noqa: E402

POLL_SIZE = 5
POOL_TARGET = 20        # vetted candidates to choose the five from
POLL_QUERIES = ("{root} sneaker", "{root} shoe", "{root} sneaker product photo")


# ── storage ────────────────────────────────────────────────────────────
def root_dir(root):
    return os.path.join(P.POLL, root)


def load_manifest(root):
    p = os.path.join(root_dir(root), "manifest.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save_manifest(root, m):
    os.makedirs(root_dir(root), exist_ok=True)
    with open(os.path.join(root_dir(root), "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2)


def _openai():
    from openai import OpenAI
    key = acquire.load_key("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY not found in the environment or .env")
    return OpenAI(api_key=key)


# ── 1. the shared poll set ─────────────────────────────────────────────
SELECT_PROMPT = """You are choosing images for a short poll that asks shoppers
what "{root}" means to them. Below are style descriptions of candidate shoes,
all of which read as "{root}".

Choose exactly {k} that are each clearly "{root}" but as DIFFERENT from each
other as possible -- different eras, silhouettes, materials or moods -- so a
shopper's choice reveals which kind of "{root}" they mean. Similar is fine;
the same style twice is not.

Hard rules:
- Never two of the same model line, even in different colours (two
  "Air Jordan 4", two "OS Retro Sneaker").
- At most one shoe of any single silhouette family (e.g. one basketball
  high-top, one running shoe, one court/tennis shoe).
- Judge by how the shoe LOOKS. Product names can mislead: in sneaker retail
  "Retro" often just means a re-release (Air Jordan "Retro").

Candidates:
{block}

Respond with ONLY JSON, no markdown: {{"chosen": [<numbers>]}}"""


def build(root, client=None, exclude_urls=()):
    """Search, vet (photo checks + the root word + a style line), then let
    Claude pick five mutually different images. Returns the manifest."""
    client = client or _openai()
    ring = acquire.keyring()
    used = set(T.load_exclusions()) | set(exclude_urls)
    hashes = []
    row = {"L1": root, "L2": "", "L3": ""}
    queries = [q.format(root=root) for q in POLL_QUERIES]
    pool = T.fill_path(row, client, used, hashes, ring=ring, want=POOL_TARGET,
                       queries=queries, style=True)
    # every user sees these five: apply the Lead's measured checks (lessons.md)
    # before choosing, so a close-up never reaches the poll
    import review
    kept = [c for c in pool
            if not any(chk(c.get("prune") or {}) for chk in review.CHECKS)]
    if len(kept) < len(pool):
        print(f"  review dropped {len(pool) - len(kept)} candidate(s) before the poll")
    pool = kept
    if len(pool) < POLL_SIZE:
        raise RuntimeError(f"only {len(pool)} usable images for {root!r}; "
                           f"need {POLL_SIZE}")

    block = "\n".join(f"{i}. {c.get('style') or '(no description)'}"
                      f"   [title: {(c.get('title') or '')[:70]}]"
                      for i, c in enumerate(pool, 1))
    out = llm.ask_json(SELECT_PROMPT.format(root=root, k=POLL_SIZE, block=block))
    picked = [int(i) for i in (out.get("chosen") or []) if str(i).isdigit()
              and 1 <= int(i) <= len(pool)]
    picked = list(dict.fromkeys(picked))[:POLL_SIZE]
    for i in range(1, len(pool) + 1):            # top up if the answer was short
        if len(picked) >= POLL_SIZE:
            break
        if i not in picked:
            picked.append(i)

    d = root_dir(root)
    os.makedirs(d, exist_ok=True)
    images = []
    for n, i in enumerate(picked, 1):
        c = pool[i - 1]
        fn = f"p{n}.png"
        shutil.copy2(os.path.join(T.ASSETS, c["asset"]), os.path.join(d, fn))
        images.append({"id": f"p{n}", "file": fn, "url": c["url"],
                       "style": c.get("style", ""), "title": c.get("title", ""),
                       "phash": c.get("phash", "")})
    m = load_manifest(root) or {"root": root, "history": []}
    m.update(root=root, version=len(m["history"]) + 1,
             created=time.strftime("%Y-%m-%d %H:%M"), images=images)
    save_manifest(root, m)
    return m


def get(root):
    """The current set; built on first use. Every user gets this same set."""
    return load_manifest(root) or build(root)


def refresh(root):
    """A user picked none: archive the current set (same folder, history/<n>/)
    and build a new one that reuses none of the images shown before."""
    m = load_manifest(root)
    if not m:
        return build(root)
    n = len(m["history"]) + 1
    hist = os.path.join(root_dir(root), "history", str(n))
    os.makedirs(hist, exist_ok=True)
    for im in m["images"]:
        src = os.path.join(root_dir(root), im["file"])
        if os.path.exists(src):
            shutil.move(src, os.path.join(hist, im["file"]))
    m["history"].append({"version": m.get("version", n), "images": m["images"]})
    save_manifest(root, m)
    seen = {im["url"] for h in m["history"] for im in h["images"]}
    return build(root, exclude_urls=seen)


# ── 2. a user's reading ────────────────────────────────────────────────
READ_PROMPT = """A shopper was shown {n} shoes, all described as "{root}", and
asked which match what "{root}" means to them.

CHOSEN:
{pos}

NOT CHOSEN:
{neg}

1. In a few short phrases, what does "{root}" mean to this shopper, and what
   does it not mean? Judge only from the difference between the two groups.
2. For each feature word below, write 3 short image-search queries (3-7 words
   each) that would find shoes that are "{root}" in THIS shopper's sense AND
   clearly show the feature word. Always include the feature word and the
   word "sneaker" or "shoe". No brand names.

Feature words: {features}

Respond with ONLY JSON, no markdown:
{{"means": ["..."], "not_means": ["..."],
  "queries": {{"<feature word>": ["q1", "q2", "q3"], ...}}}}"""


def features_of(root):
    with open(P.ONTOLOGY_CSV, encoding="utf-8-sig") as f:
        return [r["L2"] for r in csv.DictReader(f) if r["L1"] == root]


def reading_id(root, version, picked):
    raw = f"{root}|v{version}|{','.join(sorted(picked))}"
    return hashlib.sha1(raw.encode()).hexdigest()[:10]


def read(root, picked):
    """Turn a user's picks into a reading. Cached: the same picks on the same
    set always give the same reading, so users who answer alike share it."""
    m = get(root)
    ids = {im["id"] for im in m["images"]}
    picked = sorted(set(picked) & ids)
    if not picked:
        raise ValueError("no images picked -- refresh the set instead")
    rid = reading_id(root, m.get("version", 1), picked)
    p = os.path.join(root_dir(root), "readings", rid + ".json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    pos = [im for im in m["images"] if im["id"] in picked]
    neg = [im for im in m["images"] if im["id"] not in picked]
    feats = features_of(root)
    out = llm.ask_json(READ_PROMPT.format(
        n=len(m["images"]), root=root, features=", ".join(feats),
        pos="\n".join(f"- {im['style']}" for im in pos),
        neg="\n".join(f"- {im['style']}" for im in neg) or "- (none)"))
    queries = {f: [q for q in (out.get("queries") or {}).get(f, []) if q][:3]
               for f in feats}
    r = {"id": rid, "root": root, "poll_version": m.get("version", 1),
         "positives": picked, "negatives": [im["id"] for im in neg],
         "means": out.get("means") or [], "not_means": out.get("not_means") or [],
         "queries": queries, "created": time.strftime("%Y-%m-%d %H:%M")}
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(r, f, indent=2)
    return r


def _images(root, ids, version_dir=None):
    d = version_dir or root_dir(root)
    out = []
    for i in ids:
        fn = os.path.join(d, f"{i}.png")
        if os.path.exists(fn):
            with open(fn, "rb") as f:
                out.append((f.read(), "image/png"))
    return out


# ── 3. find images for the five paths under a reading ──────────────────
def fill(root, rid, client=None):
    """For each of the root's paths with no image under this reading yet:
    search with the reading's queries, judge with the user's picks as
    references, and append the winner to the shared table tagged `rid`."""
    p = os.path.join(root_dir(root), "readings", rid + ".json")
    with open(p, encoding="utf-8") as f:
        r = json.load(f)
    ref = {"id": rid, "root": root,
           "positives": _images(root, r["positives"]),
           "negatives": _images(root, r["negatives"])}
    client = client or _openai()
    ring = acquire.keyring()

    done, used, hashes = set(), set(T.load_exclusions()), []
    with T.image_table_lock("poll.fill"):
        exists = os.path.exists(P.IMAGES_TSV)
        if exists:
            with open(P.IMAGES_TSV, encoding="utf-8-sig") as f:
                rd = csv.DictReader(f, delimiter="\t")
                fields, rows = rd.fieldnames, list(rd)
            T.ensure_schema(rows, fields)
            for row in rows:
                used.add(row["Image_URL"])
                if row.get("Phash"):
                    hashes.append((row["Phash"], row["Image_URL"]))
                if row.get("Reading") == rid:
                    done.add(row["L2"])
        results = {}
        with open(P.IMAGES_TSV, "a" if exists else "w", newline="",
                  encoding="utf-8-sig") as out_f:
            w = csv.writer(out_f, delimiter="\t")
            if not exists:
                w.writerow(T.OUT_FIELDS)
            for feat in features_of(root):
                if feat in done:
                    results[feat] = "already"
                    continue
                row = {"L1": root, "L2": feat, "L3": ""}
                got = T.fill_path(row, client, used, hashes, ring=ring, reading=ref,
                                  queries=r["queries"].get(feat) or None)
                for acc in got:
                    w.writerow(T.table_row(row, acc))
                out_f.flush()
                results[feat] = "filled" if got else "empty"
                print(f"  {root}/{feat:10} {results[feat]}")
    return results


def fill_and_review(root, rid, client=None, rounds=3):
    """fill, then the Lead's review (lessons.md); anything it rejects is banned
    and dropped, and the emptied paths are filled again -- up to `rounds`."""
    import review
    res = {}
    for _ in range(rounds):
        res = fill(root, rid, client)
        if not review.review(root, fix=True):
            break
    return res


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] in ("build", "show", "refresh"):
        m = {"build": build, "show": get, "refresh": refresh}[a[0]](a[1])
        for im in m["images"]:
            print(f"  {im['id']}  {im['style']}")
    elif len(a) >= 3 and a[0] == "read":
        r = read(a[1], a[2:])
        print(json.dumps(r, indent=2))
    elif len(a) == 3 and a[0] == "fill":
        print(fill_and_review(a[1], a[2]))
    else:
        print(__doc__)
