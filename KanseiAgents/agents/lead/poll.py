"""
The Lead agent's poll: learn what a kansei root means to THIS user, then find
images for the root's five paths that match that reading.

    python agents/lead/poll.py build retro          # build the next set
    python agents/lead/poll.py build retro 3        # build sets until there are 3
    python agents/lead/poll.py show retro           # print every set
    python agents/lead/poll.py read retro 1 p1 p3   # a user picked p1, p3 of set 1
    python agents/lead/poll.py fill retro <reading> # find images for the 5 paths

DECISIONS (admin)
  * 2026-10-28: a root has SEVERAL poll sets of five, in one fixed order that
    every user sees. A user who picks none of a set is shown the next one; the
    order never depends on who answered before. Sets must look clearly
    different from each other, or users keep paging through the same look.
    Later sets are built automatically (they may spend money) and served
    without waiting for approval; set 1 of retro was approved by the admin.
    After MAX_SETS the poll stops and the user gets the general images.
  * A user's picks are positives, the rest negatives. Claude turns the
    difference into a short reading (what the user means / does not mean) and
    writes the search queries for the root's five paths. The reading is
    internal; the user never sees it.
  * Images found under a reading go to the SHARED image table, tagged with the
    reading id (column `Reading`). Same set + same picks -> same reading id, so
    two users who answer alike share one search.
  * No CLIP pre-filter.

DATA  data/poll/<root>/
  manifest.json       {"root", "sets": [{n, dir, created, queries, approved,
                       images: [{id, file, url, style, title, phash}]}]}
  set<n>/p1..p5.png   the five images of set n
  readings/<id>.json  one file per distinct answer
"""
import csv
import glob
import hashlib
import json
import os
import shutil
from collections import Counter
import sys
import threading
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
MAX_SETS = 5            # sets per root a user can page through
POLL_QUERIES = ("{root} sneaker", "{root} shoe", "{root} sneaker product photo")
_BUILDING = {}          # root -> lock: one set is built at a time per root


# ── storage ────────────────────────────────────────────────────────────
def root_dir(root):
    return os.path.join(P.POLL, root)


def save_manifest(root, m):
    os.makedirs(root_dir(root), exist_ok=True)
    tmp = os.path.join(root_dir(root), "manifest.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2)
    os.replace(tmp, os.path.join(root_dir(root), "manifest.json"))


def _migrate(root, m):
    """The one-set layout (p*.png beside the manifest, earlier sets in
    history/<n>/) -> set<n>/ folders. Runs once; the order is kept."""
    old = {h["version"]: h["images"] for h in m.get("history", [])}
    if m.get("images"):
        old.setdefault(m.get("version", len(old) + 1), m["images"])
    d = root_dir(root)
    sets = []
    for n in sorted(old):
        sd = os.path.join(d, f"set{n}")
        os.makedirs(sd, exist_ok=True)
        for im in old[n]:
            for src in (os.path.join(d, "history", str(n), im["file"]),
                        os.path.join(d, im["file"])):
                if os.path.exists(src) and not os.path.exists(os.path.join(sd, im["file"])):
                    shutil.move(src, os.path.join(sd, im["file"]))
        appr = m.get("approved") if (m.get("approved") or {}).get("version") == n else None
        sets.append({"n": n, "dir": f"set{n}", "created": m.get("created", ""),
                     "queries": [q.format(root=root) for q in POLL_QUERIES],
                     "approved": appr, "images": old[n]})
    # a set whose files were lost (an interrupted refresh) is not served
    sets = [s for s in sets if all(os.path.exists(os.path.join(d, s["dir"], im["file"]))
                                   for im in s["images"])]
    for k, s in enumerate(sets, 1):
        s["n"] = k
    new = {"root": root, "sets": sets}
    save_manifest(root, new)
    shutil.rmtree(os.path.join(d, "history"), ignore_errors=True)
    return new


def load_manifest(root):
    p = os.path.join(root_dir(root), "manifest.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        m = json.load(f)
    if "sets" not in m:
        m = _migrate(root, m)
    return m


def get_set(root, n=1):
    """Set n of a root (1-based), or None if it has not been built."""
    m = load_manifest(root)
    if not m or not (1 <= n <= len(m["sets"])):
        return None
    return m["sets"][n - 1]


def set_dir(root, n):
    return os.path.join(root_dir(root), f"set{n}")


def _openai():
    from openai import OpenAI
    key = acquire.load_key("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY not found in the environment or .env")
    return OpenAI(api_key=key)


# ── 1. the shared poll sets ────────────────────────────────────────────
SELECT_PROMPT = """You are choosing images for a short poll that asks shoppers
what "{root}" means to them. Below are style descriptions of candidate shoes,
all of which read as "{root}".

Choose exactly {k} that are each clearly "{root}" but as DIFFERENT from each
other as possible -- different eras, silhouettes, materials or moods -- so a
shopper's choice reveals which kind of "{root}" they mean. Similar is fine;
the same style twice is not.
{earlier}
Hard rules:
- Every shoe must be a SNEAKER -- never a heel, loafer, Mary Jane, boot,
  sandal or dress shoe, however "{root}" it looks.
- Never two of the same model line, even in different colours (two
  "Air Jordan 4", two "OS Retro Sneaker").
- At most one shoe of any single silhouette family (e.g. one basketball
  high-top, one running shoe, one court/tennis shoe).
- Judge by how the shoe LOOKS. Product names can mislead: in sneaker retail
  "Retro" often just means a re-release (Air Jordan "Retro").

Candidates:
{block}

Respond with ONLY JSON, no markdown: {{"chosen": [<numbers>]}}"""

EARLIER_RULE = """
A shopper sees this set only after rejecting EVERY earlier set below, so this
set must look CLEARLY different from all of them: prefer kinds of "{root}"
they did not show (other eras, silhouettes, materials, colours, moods), and do
not offer a near-repeat of any shoe in them.

Earlier sets:
{sets}
"""

NEXT_QUERIES_PROMPT = """A poll asks shoppers what "{root}" means to them, five
shoes at a time. A shopper rejected every set below. Write 3 image-search
queries (3-7 words each) for kinds of "{root}" shoes these sets did NOT show --
other eras, silhouettes, materials, colours or moods -- so the next set looks
clearly different. Every query is for SNEAKERS (the project designs sneakers):
always include "{root}" and "sneaker", never heels, loafers, boots or other
kinds of shoe. No brand or model names.

Earlier sets:
{sets}

Respond with ONLY JSON, no markdown: {{"queries": ["q1", "q2", "q3"]}}"""


def duplicate_lines(images):
    """Model lines shown more than once in one set (should be none)."""
    n = Counter(acquire.model_line(im.get("title")) for im in images)
    return sorted(line for line, k in n.items() if line and k > 1)


def _describe(sets):
    return "\n".join(f"set {s['n']}: " + " | ".join(
        f"{im.get('style') or '?'} [{(im.get('title') or '')[:50]}]" for im in s["images"])
        for s in sets)


def build(root, client=None, want_n=None):
    """Build the root's NEXT set: search, vet (photo checks + the root word + a
    style line), run the Lead's checks, then let Claude pick five that differ
    from each other and from every earlier set. Written to a scratch folder
    and only then entered in the manifest, so a failure leaves nothing
    half-built. Returns the new set."""
    lock = _BUILDING.setdefault(root, threading.Lock())
    with lock:
        m = load_manifest(root) or {"root": root, "sets": []}
        if want_n and len(m["sets"]) >= want_n:
            return m["sets"][want_n - 1]       # built while this caller waited
        earlier = m["sets"]
        n = len(earlier) + 1
        client = client or _openai()
        ring = acquire.keyring()
        seen_urls = {im["url"] for s in earlier for im in s["images"]}
        used = set(T.load_exclusions()) | seen_urls
        hashes = [(im["phash"], im["url"]) for s in earlier for im in s["images"]
                  if im.get("phash")]
        # a model line an earlier set showed stays out of this one
        lines = {acquire.model_line(im.get("title")) for s in earlier
                 for im in s["images"]} - {""}
        if earlier:
            out = llm.ask_json(NEXT_QUERIES_PROMPT.format(root=root, sets=_describe(earlier)))
            queries = [q for q in (out.get("queries") or []) if q][:3] or \
                [q.format(root=root) for q in POLL_QUERIES]
        else:
            queries = [q.format(root=root) for q in POLL_QUERIES]
        row = {"L1": root, "L2": "", "L3": ""}
        pool = T.fill_path(row, client, used, hashes, ring=ring, want=POOL_TARGET,
                           queries=queries, style=True, used_lines=lines)
        # every user sees these five: apply the Lead's measured checks (lessons.md)
        # before choosing, so a close-up never reaches the poll
        import review
        kept = [c for c in pool
                if not any(chk(c.get("prune") or {}) for chk in review.CHECKS)]
        if len(kept) < len(pool):
            print(f"  review dropped {len(pool) - len(kept)} candidate(s) before the poll")
        pool = kept
        if len(pool) < POLL_SIZE:
            raise RuntimeError(f"only {len(pool)} usable images for {root!r} set {n}; "
                               f"need {POLL_SIZE}")

        block = "\n".join(f"{i}. {c.get('style') or '(no description)'}"
                          f"   [title: {(c.get('title') or '')[:70]}]"
                          for i, c in enumerate(pool, 1))
        rule = EARLIER_RULE.format(root=root, sets=_describe(earlier)) if earlier else ""
        out = llm.ask_json(SELECT_PROMPT.format(root=root, k=POLL_SIZE, block=block,
                                                earlier=rule))
        picked = [int(i) for i in (out.get("chosen") or []) if str(i).isdigit()
                  and 1 <= int(i) <= len(pool)]
        picked = list(dict.fromkeys(picked))[:POLL_SIZE]
        # ONE MODEL LINE PER SET, measured from the titles (admin, 2026-10-28;
        # lesson L4): Claude's picks first, then the pool tops up a short
        # answer -- either way a second shoe of a line already in the set is
        # passed over. The pool holds one shoe per known line already; this
        # also covers the top-up and any pool built another way.
        seen, chosen = set(), []
        for i in picked + [i for i in range(1, len(pool) + 1) if i not in picked]:
            if len(chosen) >= POLL_SIZE:
                break
            line = acquire.model_line(pool[i - 1].get("title"))
            if line and line in seen:
                continue
            seen.add(line)
            chosen.append(i)
        picked = chosen

        final = set_dir(root, n)
        tmp = final + ".tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        images = []
        for k, i in enumerate(picked, 1):
            c = pool[i - 1]
            fn = f"p{k}.png"
            shutil.copy2(os.path.join(T.ASSETS, c["asset"]), os.path.join(tmp, fn))
            images.append({"id": f"p{k}", "file": fn, "url": c["url"],
                           "style": c.get("style", ""), "title": c.get("title", ""),
                           "phash": c.get("phash", "")})
        shutil.rmtree(final, ignore_errors=True)
        os.replace(tmp, final)
        s = {"n": n, "dir": f"set{n}", "created": time.strftime("%Y-%m-%d %H:%M"),
             "queries": queries, "approved": None, "images": images}
        m["sets"].append(s)
        save_manifest(root, m)
        return s


def next_set(root, n):
    """The set a user sees after picking none of set n: built if needed.
    None once MAX_SETS have been shown -- the user then gets general images."""
    if n >= MAX_SETS:
        return None
    return get_set(root, n + 1) or build(root, want_n=n + 1)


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


def read(root, picked, n=1):
    """Turn a user's picks on set n into a reading. Cached: the same picks on
    the same set always give the same reading, so users who answer alike
    share it."""
    m = get_set(root, n)
    if not m:
        raise ValueError(f"{root!r} has no poll set {n}")
    ids = {im["id"] for im in m["images"]}
    picked = sorted(set(picked) & ids)
    if not picked:
        raise ValueError("no images picked -- show the next set instead")
    rid = reading_id(root, n, picked)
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
    r = {"id": rid, "root": root, "poll_version": n,
         "positives": picked, "negatives": [im["id"] for im in neg],
         "means": out.get("means") or [], "not_means": out.get("not_means") or [],
         "queries": queries, "created": time.strftime("%Y-%m-%d %H:%M")}
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(r, f, indent=2)
    return r


def _images(root, ids, n=1):
    d = set_dir(root, n)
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
           "positives": _images(root, r["positives"], r.get("poll_version", 1)),
           "negatives": _images(root, r["negatives"], r.get("poll_version", 1))}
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
        lines = T.root_lines(rows if exists else [], root, rid)   # one model per root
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
                                  queries=r["queries"].get(feat) or None,
                                  used_lines=lines)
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
    score_after_fill(root, rid)
    return res


def score_after_fill(root, reading=""):
    """SD for the five images a design will draw on (sd_rank.score_scope).
    Reference for the Mesh agent only, so a failure never fails the fill."""
    try:
        import sd_rank
        sd_rank.score_scope(root, reading)
    except Exception as e:
        print(f"  SD scoring skipped for {root} {reading or 'generic'}: "
              f"{type(e).__name__}: {str(e)[:120]}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "build":
        want = int(a[2]) if len(a) > 2 else len((load_manifest(a[1]) or {"sets": []})["sets"]) + 1
        while len((load_manifest(a[1]) or {"sets": []})["sets"]) < min(want, MAX_SETS):
            s = build(a[1])
            print(f"built set {s['n']}: queries {s['queries']}")
    if len(a) >= 2 and a[0] in ("build", "show"):
        for s in (load_manifest(a[1]) or {"sets": []})["sets"]:
            print(f"set {s['n']}  approved={bool(s.get('approved'))}")
            for im in s["images"]:
                print(f"  {im['id']}  {im['style']}   [{im.get('title', '')[:50]}]")
    elif len(a) >= 4 and a[0] == "read":
        r = read(a[1], a[3:], int(a[2]))
        print(json.dumps(r, indent=2))
    elif len(a) == 3 and a[0] == "fill":
        print(fill_and_review(a[1], a[2]))
    else:
        print(__doc__)
