"""Comparative SD: rank every committed image on a branch against the others.

Run:  python scripts/sd_rank.py light [--commit]

WHY THIS EXISTS ALONGSIDE sd_evaluate.py
`sd_evaluate.py` runs the ABSOLUTE rater: each image alone, placed on -3..+3.
That instrument has now collapsed twice. With its attach threshold removed --
so nothing was filtering the output -- five freshly rated images came back
`sd=2 spread=0 conf=0.80` five times over, and all 27 committed rows scored
exactly 2. A dependent variable that is a constant cannot carry a regression,
and the cause was not the gate: it was the rater.

This script asks a different question. Shown several shoes from one branch side
by side, order them. Comparison is a judgement the model can actually make, and
the variance comes out of the comparison rather than out of the model's ability
to calibrate itself against an absolute scale.

WHAT IT PRODUCES, AND WHAT IT DOES NOT
  SD_Rank        1..N within the branch, 1 = most `neg` pole
  SD_Percentile  0..1, the position between the branch's extremes

Both are ORDINAL and WITHIN-BRANCH. They say this shoe reads heavier than that
one; they do not say either is a +2, and they cannot be compared across two
branches. `SD_Score` is left untouched, so the collapsed absolute reading stays
on the row as evidence rather than being quietly overwritten.
"""
import os
import sys
import csv

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p
sys.path.insert(0, os.path.join(ROOT_DIR, "TrendMarketIntelligenceAgent",
                                "skills", "market-intel-target-search", "scripts"))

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
        raise RuntimeError(f"{branch!r} has no opposite pole -- a bipolar "
                           f"comparison does not apply")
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


def main():
    branch = sys.argv[1] if len(sys.argv) > 1 else "light"
    rank(branch, commit="--commit" in sys.argv)


if __name__ == "__main__":
    main()
