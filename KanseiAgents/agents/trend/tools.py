"""
The Trend agent's tools, served to its live loop (runtime/agent.py).

Trend finds candidate photos for one path and downloads them into a pool
(runtime/pools.py) that Translator then judges. It decides the queries and
when it has enough; it never judges a photo's look itself.
"""
import csv
import os
import sys
from collections import Counter

_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
import agent as A  # noqa: E402
import pools  # noqa: E402
from mcp_server import tool  # noqa: E402
import acquire  # noqa: E402
import image_vetting as T  # noqa: E402

POOL_MAX = 40          # candidates one pool may hold
SID = os.environ.get("KANSEI_SESSION", "")


def taken(root, reading):
    """URLs already used or banned anywhere, and the model lines already on
    this root (generic, or this reading's five): one shoe model per root."""
    urls, rows = set(T.load_exclusions()), []
    if os.path.exists(P.IMAGES_TSV):
        with open(P.IMAGES_TSV, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        urls |= {r["Image_URL"] for r in rows}
    # the replacement exemplars already handed to Visual in this session (in
    # no table): the next round must find another shoe, not the same one
    urls |= {e.get("url") for e in (A.state(SID).get("exemplar_extras") or {}).values()
             if e.get("url")} if SID else set()
    return urls, T.root_lines(rows, root, reading or "")


@tool("""Run one image search into a pool. Write the query yourself: 3-7 words,
the feature word plus "sneaker" or "shoe", no brand names. Results that are
not sneakers by their title, already used, or a shoe model already on this
root are dropped before anything is downloaded. Searches are cached.""",
      {"pool": "the pool id you were given", "query": "the search query"})
def search(pool, query):
    pl = pools.load(pool)
    if len(pl["cands"]) >= POOL_MAX:
        raise ValueError(f"the pool holds {POOL_MAX} candidates already: download and finish")
    row = {"L1": pl["root"], "L2": pl["feature"], "L3": ""}
    q, metas = acquire.search_round(row, 1, ring=acquire.keyring(), queries=[query])
    urls, lines = taken(pl["root"], pl["reading"])
    seen = {c["url"] for c in pl["cands"]}
    dropped, kept = Counter(), []
    for m in metas:
        kind, line = acquire.not_sneaker(m.get("title")), acquire.model_line(m.get("title"))
        why = ("not a sneaker" if kind else "already used" if m["url"] in urls or m["url"] in seen
               else "blocked site" if acquire.is_blocked(m["url"])
               else "shoe model already on this root" if line and line in lines else "")
        if why:
            dropped[why] += 1
            continue
        if len(pl["cands"]) + len(kept) >= POOL_MAX:
            break
        kept.append({"cid": f"c{len(pl['cands']) + len(kept) + 1}", "url": m["url"],
                     "title": m.get("title", "")[:120], "source": m.get("source", ""),
                     "query": q, "round": 1, "fetched": False})
        seen.add(m["url"])
    pl["cands"] += kept
    pools.save(pool, pl)
    return {"query": q, "results": len(metas), "kept": len(kept), "dropped": dict(dropped),
            "kept_titles": [c["title"] for c in kept[:12]]}


@tool("""Download up to `n` (max 12) not-yet-downloaded candidates of a pool.
Returns how many could be downloaded.""",
      {"pool": "the pool id", "n?": ("integer", "how many, default 8")})
def download(pool, n=8):
    pl = pools.load(pool)
    todo = [c for c in pl["cands"] if not c["fetched"]][:min(int(n or 8), 12)]
    got = acquire.fetch_batch(todo)            # in order: nothing is excluded here
    ok = 0
    for g, c in zip(got, todo):
        c.update(fetched=True, reachable=bool(g.get("reachable")), mime=g.get("mime"),
                 reason=g.get("reason", ""))
        if g.get("bytes"):
            with open(pools.image_path(pool, c["cid"]), "wb") as f:
                f.write(g["bytes"])
            ok += 1
    pools.save(pool, pl)
    return {"downloaded": ok, "unreachable": len(todo) - ok,
            "pool_total_downloaded": sum(1 for c in pl["cands"] if c.get("reachable"))}


@tool("What a pool holds: candidates, how many downloaded, the queries used.",
      {"pool": "the pool id"})
def pool_summary(pool):
    pl = pools.load(pool)
    return {"root": pl["root"], "feature": pl["feature"], "reading": pl["reading"],
            "candidates": len(pl["cands"]),
            "downloaded": sum(1 for c in pl["cands"] if c.get("reachable")),
            "queries": sorted({c["query"] for c in pl["cands"]})}
