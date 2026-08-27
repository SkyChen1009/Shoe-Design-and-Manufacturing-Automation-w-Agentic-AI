"""
Run Agent S (the anchored SD persona) over every committed image on a branch.

This is the SEMANTIC DIFFERENTIAL pass proper, separated from attachment. At
attach time S is a gate — it only has to catch a wrong-pole image. Here it is a
MEASUREMENT: every image on the branch is rated against the same axis anchors,
so the scores are comparable to each other, which is the whole point of a
semantic differential.

Scores the PRUNED ASSET, not the original download — the rating must describe
the image the study actually uses.

Run:  python scripts/sd_evaluate.py light [--commit]

Without --commit it reports and writes nothing, so the distribution can be
inspected before any row is touched.
"""
import os
import sys
import csv
import json
import statistics as stats

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

# Shared data root: walk up to the `.kansei_root` marker.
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


def main():
    branch = sys.argv[1] if len(sys.argv) > 1 else "light"
    commit = "--commit" in sys.argv

    from openai import OpenAI
    client = OpenAI(api_key=acquire.load_key("OPENAI_API_KEY"))

    with open(T.OUT_TSV, encoding="utf-8-sig") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fields, rows = rd.fieldnames, list(rd)

    targets = [r for r in rows if r["L1"] == branch and r.get("Asset")]
    if not targets:
        raise SystemExit(f"no committed images on branch {branch!r}")

    axis = S.l1_axis(branch)
    if axis is None:
        raise SystemExit(f"{branch!r} has no opposite pole — bipolar SD does not apply")
    neg, pos = axis

    print(f"branch {branch!r}   axis  {neg} <--> {pos}   images {len(targets)}")
    print(f"persona v{S.SD_PROMPT_VERSION}, {S.N_AGENTS_S} instances, "
          f"temperature {S.TEMPERATURE}\n")

    a = S.axis_anchors(neg, pos, client)
    cw = a.get("channel_weights") or {}
    print(f"ANCHORS (cached per axis)")
    print(f"  -3  {neg:<10} {a.get('neg_signature','')}")
    print(f"  +3  {pos:<10} {a.get('pos_signature','')}")
    print(f"  cue          {a.get('discriminating_cue','')}")
    print(f"  primary channel: {a.get('primary_channel','?')}   "
          f"weights form={cw.get('form','?')} texture={cw.get('texture','?')} "
          f"construction={cw.get('construction','?')}\n")

    print(f"{'path':34} {'raw':>12} {'med':>5} {'spr':>4} {'conf':>5}  evidence")
    print("-" * 108)

    results = []
    for r in sorted(targets, key=lambda x: (x["L2"], x["L3"])):
        apath = os.path.join(T.ASSETS, r["Asset"])
        if not os.path.exists(apath):
            print(f"{r['L2']+'/'+r['L3']:34} {'ASSET MISSING':>12}")
            continue
        with open(apath, "rb") as af:
            data = af.read()
        sd = S.rate_axis(data, "image/png", neg, pos, client)
        if sd is None:
            print(f"{r['L2']+'/'+r['L3']:34} {'RATER FAILED':>12}")
            continue
        results.append((r, sd))
        print(f"{r['L2']+'/'+r['L3']:34} {str(sd['sd_raw']):>12} "
              f"{sd['sd_score']:>5} {sd['sd_spread']:>4} {sd['sd_confidence']:>5.2f}  "
              f"{sd.get('sd_evidence','')[:44]}")

    if not results:
        raise SystemExit("nothing rated")

    vals = [x[1]["sd_score"] for x in results]
    spreads = [x[1]["sd_spread"] for x in results]
    print("\n" + "=" * 108)
    print(f"n = {len(vals)}   median {stats.median(vals)}   "
          f"mean {stats.mean(vals):+.2f}   sd {stats.pstdev(vals):.2f}   "
          f"range {min(vals):+g}..{max(vals):+g}")
    print("distribution:")
    for v in range(S.SD_MIN, S.SD_MAX + 1):
        n = sum(1 for x in vals if round(x) == v)
        print(f"  {v:+d}  {'#' * n}{'' if n else '.'}  {n}")
    print(f"\nmean inter-instance spread {stats.mean(spreads):.2f} "
          f"(MODEL noise — not perceptual variance across people)")
    used = len(set(round(v) for v in vals))
    print(f"scale points used: {used} of {S.SD_MAX - S.SD_MIN + 1}")

    # CHANNEL AUDIT. v2 of this instrument silently became a stack-height meter:
    # every rating opened "Thick stack height, minimal midsole taper". If the
    # counts below are all `form` on an axis whose primary channel is not form,
    # the instrument has collapsed the same way again.
    from collections import Counter
    ch = Counter(c for _, sd in results for c in sd.get("sd_channels", []))
    if ch:
        print("\nevidence channels cited (per rating):")
        for c, n_ in ch.most_common():
            print(f"   {c:14} {'#' * n_} {n_}")
        if len(ch) == 1:
            print(f"   !! only ONE channel ever cited — the instrument has "
                  f"collapsed onto {list(ch)[0]}")
    else:
        print("\n(no channel data — ratings predate the channel audit)")

    # Is the score just reading one number? If every rating cites form only and
    # the anchor said texture dominates, that is the failure, stated.
    prim = (a.get("primary_channel") or "").lower()
    if prim and prim != "form" and ch and ch.most_common(1)[0][0] == "form":
        print(f"   !! anchor says `{prim}` dominates this axis, but `form` is "
              f"the most-cited channel")

    # Every image here was RETRIEVED for `branch`, and Agent W confirmed the
    # root word on it at attach time. So the negative half SHOULD be rare here.
    # (Until 2026-08-19 the attach path also vetoed on this very rating, which
    # made the check circular -- it could not fail. It no longer gates, so what
    # follows is now an honest test rather than a tautology.)
    #
    # It is not. Observing negatives at all is therefore not a fact about the
    # scale — it is evidence that the attach-time rater did not discriminate,
    # and that those images entered the branch unchallenged. Report it as the
    # contamination measure it is.
    wrong = [x for x in results if x[1]["sd_score"] <= S.WRONG_POLE_MARGIN]
    if wrong:
        print(f"\nWRONG POLE: {len(wrong)} of {len(vals)} images "
              f"({len(wrong)/len(vals):.0%}) score on the `{neg}` side of an "
              f"axis they\nwere retrieved for as `{pos}`. These should have "
              f"been rejected at attach time.\nThat they were not is a "
              f"measurement of the OLD rater, not of the shoes:")
        for r, sd in sorted(wrong, key=lambda x: x[1]["sd_score"]):
            was = r.get("SD_Score", "?")
            print(f"   {r['L2']+'/'+r['L3']:32} now {sd['sd_score']:+g}   "
                  f"was {was:>3}   {sd.get('sd_evidence','')[:40]}")
    else:
        print(f"\nNo wrong-pole images: consistent with the attach-time gate "
              f"having held.")

    if commit:
        # bring the file up to the current schema first — SD_Evidence and
        # SD_Spread are newer than some rows, and the mesh step reads them
        T.ensure_schema(rows, fields)
        by_key = {(r["L1"], r["L2"], r["L3"]): sd for r, sd in results}
        for r in rows:
            sd = by_key.get((r["L1"], r["L2"], r["L3"]))
            if sd:
                r["SD_Score"] = sd["sd_score"]
                r["SD_Confidence"] = f"{sd['sd_confidence']:.2f}"
                r["SD_Evidence"] = sd.get("sd_evidence", "")
                r["SD_Spread"] = sd.get("sd_spread", "")
        with open(T.OUT_TSV, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=T.OUT_FIELDS, delimiter="\t",
                               extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in T.OUT_FIELDS})
        print(f"\ncommitted {len(by_key)} SD scores to {os.path.basename(T.OUT_TSV)}")
    else:
        print("\n(dry run — nothing written. add --commit to persist)")


if __name__ == "__main__":
    main()
