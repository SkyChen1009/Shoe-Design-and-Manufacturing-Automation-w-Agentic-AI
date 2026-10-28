"""Comparative SD: rank the committed images of one branch against each other.

Run:  python agents/translator/sd_rank.py retro [--commit]

Never while filling (decision, 2026-10-27): SD does not decide which image a
path gets. `score_scope` runs AFTER a fill (admin, 2026-10-28) and writes each
image's link to its own path as a reference for the Mesh agent:

    python agents/translator/sd_rank.py retro --scope              # generic five
    python agents/translator/sd_rank.py retro --scope <reading id> # one take

Shown several shoes side by side, the model orders them from "not <root>" to
"<root>"; blocks are stitched onto one scale through shared anchor images
(sd_score.rank_branch). The result is ORDINAL and WITHIN-BRANCH:

  SD_Rank        1..N within the branch, 1 = least <root>
  SD_Percentile  0..1, the position between the branch's extremes
"""
import os
import sys
import csv

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Every location comes from runtime/paths.py; importing it also puts every
# agent folder on sys.path.
_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402
ROOT_DIR = P.ROOT

import sd_score as S
import image_vetting as T
import acquire


def rank(branch="light", commit=False, client=None):
    """Rank one branch. Importable so an orchestrator can call it directly.

    Returns {"branch", "n", "distinct", "ranked", "meta"} -- `distinct` is the
    count of distinct percentiles, which is the number that says whether the
    instrument resolved anything at all.
    """
    if client is None:
        from openai import OpenAI
        client = OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))

    with open(T.OUT_TSV, encoding="utf-8-sig") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fields, rows = rd.fieldnames, list(rd)

    targets = [r for r in rows if r["L1"] == branch and r.get("Asset")]
    if not targets:
        return {"branch": branch, "n": 0, "distinct": 0, "ranked": {}, "meta": {"error": "no committed images"}}

    axis = S.l1_axis(branch)
    if axis is None:
        # RuntimeError, not SystemExit. SystemExit inherits from BaseException,
        # so an orchestrator's `except Exception` does not catch it: on
        # 2026-08-27 that took a 41-branch sweep down at branch 8 instead of
        # skipping one branch. A failure here is a bad branch, not a bad
        # program, and only the caller can decide which.
        raise RuntimeError(f"{branch!r} is not a root in the ontology")
    neg, pos = axis

    items = []
    for r in targets:
        p = os.path.join(T.ASSETS, r["Asset"])
        if not os.path.exists(p):
            print(f"  ASSET MISSING  {r['L2']}/{r['L3']}")
            continue
        with open(p, "rb") as f:
            items.append((r["Asset"], f.read(), "image/png"))

    print(f"branch {branch!r}   axis  {neg} <--> {pos}   images {len(items)}")
    print(f"comparative rater v{S.SD_PROMPT_VERSION}, blocks of "
          f"{S.SET_MAX}+{S.N_ANCHOR}, {S.N_AGENTS_S} instances per block\n")

    ranked, meta = S.rank_branch(items, neg, pos, client)
    if not ranked:
        raise RuntimeError(f"ranking failed: {meta}")   # see the note above

    print(f"blocks: {meta['blocks']}   instances ok per block: {meta['runs_ok']}")
    print(f"anchors: {[a[:10] for a in meta['anchors']]}")
    if meta.get("blocks_dropped"):
        # Those images end up with no percentile. A branch that ranks 14 of 24
        # images used to look the same as one that ranked all 24.
        print(f"!! {meta['blocks_dropped']} block(s) produced nothing -- their "
              f"images have no percentile")
    if meta.get("errors"):
        # Per-call failures are survivable and were therefore invisible. Three
        # of three instances failing on one block is not survivable, and looked
        # identical from out here.
        print(f"!! {len(meta['errors'])} failed rater call(s); first few:")
        for e in meta["errors"][:3]:
            print(f"     {e}")
    if meta["degenerate"]:
        # Not fatal, but it means those blocks contributed an unscaled reading:
        # say so rather than let it vanish into an average.
        print(f"!! degenerate blocks (anchors tied or missing): {meta['degenerate']}")
    print()

    by_asset = {r["Asset"]: r for r in targets}
    print(f"{'rank':>4} {'pct':>6}  {'path':38} {'SD_Score(abs)':>13}")
    print("-" * 70)
    for asset, v in sorted(ranked.items(), key=lambda kv: kv[1]["rank"]):
        r = by_asset[asset]
        print(f"{v['rank']:>4} {v['percentile']:>6.3f}  "
              f"{r['L2'] + '/' + r['L3']:38} {r.get('SD_Score', ''):>13}")

    pcts = [v["percentile"] for v in ranked.values()]
    print(f"\ndistinct percentile values: {len(set(pcts))} of {len(pcts)} images")
    if meta.get("cues"):
        print("cues the rater said it ordered on:")
        for c in meta["cues"][:6]:
            print(f"   - {c}")

    if commit:
        # Whole-file REWRITE from rows read before the ranking started. If
        # anything appended in the meantime, those rows are erased -- so this
        # takes the same lock the appender does. Re-read inside the lock for the
        # same reason: the snapshot above is minutes old by now.
        with T.image_table_lock("sd_rank.commit"):
            with open(T.OUT_TSV, encoding="utf-8-sig") as f:
                rd = csv.DictReader(f, delimiter="\t")
                fields, rows = rd.fieldnames, list(rd)
            T.ensure_schema(rows, fields)
            for r in rows:
                v = ranked.get(r.get("Asset") or "")
                if v and r["L1"] == branch:
                    r["SD_Rank"] = v["rank"]
                    r["SD_Percentile"] = f"{v['percentile']:.3f}"
            with open(T.OUT_TSV, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=T.OUT_FIELDS, delimiter="\t",
                                   extrasaction="ignore")
                w.writeheader()
                for r in rows:
                    w.writerow({k: r.get(k, "") for k in T.OUT_FIELDS})
        print(f"\ncommitted {len(ranked)} ranks to {os.path.basename(T.OUT_TSV)}")
    else:
        print("\n(dry run -- nothing written. add --commit to persist)")

    return {"branch": branch, "n": len(ranked),
            "distinct": len(set(v["percentile"] for v in ranked.values())),
            "ranked": ranked, "meta": meta}


def score_scope(root, reading="", client=None):
    """SD for the images ONE design draws on -- a root's generic five, or one
    reading's five -- run after they are found (admin, 2026-10-28).

    Each image is ranked, among the scope's images, on its OWN path's axis
    ("not <L2>" <-> "<L2>"): the chunky path's image should come out the most
    chunky of the five. Its percentile is written as SD_Score (SD_Rank the
    place). It measures how strongly the image carries its path's word,
    relative to its siblings. REFERENCE ONLY: nothing is dropped, filtered or
    re-ordered by it -- the Mesh agent reads it beside each exemplar. The
    experts' SD ratings join later. One block per axis: 5 axes x 3 rating
    calls (+1 cached anchor call per new axis).
    Returns {asset: {"rank", "percentile"}}."""
    if client is None:
        from openai import OpenAI
        client = OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))
    with open(T.OUT_TSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    scope = [r for r in rows if r["L1"] == root and r.get("Asset")
             and (r.get("Reading") or "") == (reading or "")]
    items = []
    for r in scope:
        p = os.path.join(T.ASSETS, r["Asset"])
        if os.path.exists(p):
            with open(p, "rb") as f:
                items.append((r["Asset"], f.read(), "image/png"))
    if len(items) < 2:
        return {}
    out = {}
    for r in scope:
        if r["Asset"] in out:
            continue
        if len(items) > S.SET_MAX + S.N_ANCHOR:              # more than one block
            ranked, _meta = S.rank_branch(items, f"not {r['L2']}", r["L2"], client)
            if r["Asset"] in ranked:
                out[r["Asset"]] = ranked[r["Asset"]]
            continue
        res = S.rank_axis_set(items, f"not {r['L2']}", r["L2"], client)
        ranks = res.get("ranks") or {}
        if r["Asset"] not in ranks:
            continue
        order = sorted(ranks, key=lambda k: ranks[k])        # 0 = most "not"
        out[r["Asset"]] = {"rank": order.index(r["Asset"]) + 1,
                           "percentile": round(ranks[r["Asset"]] / (len(items) - 1), 3)}
    with T.image_table_lock("sd_rank.scope"):
        with open(T.OUT_TSV, encoding="utf-8-sig") as f:
            rd = csv.DictReader(f, delimiter="\t")
            fields, rows = rd.fieldnames, list(rd)
        T.ensure_schema(rows, fields)
        for r in rows:
            v = out.get(r.get("Asset") or "")
            if v and r["L1"] == root and (r.get("Reading") or "") == (reading or ""):
                r["SD_Score"] = f"{v['percentile']:.3f}"
                r["SD_Rank"] = v["rank"]
        with open(T.OUT_TSV, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=T.OUT_FIELDS, delimiter="\t",
                               extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in T.OUT_FIELDS})
    return out


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if "--scope" in sys.argv and a:
        # python sd_rank.py retro --scope [<reading id>]
        print(score_scope(a[0], a[1] if len(a) > 1 else ""))
        return
    branch = a[0] if a else "light"
    rank(branch, commit="--commit" in sys.argv)


if __name__ == "__main__":
    main()
