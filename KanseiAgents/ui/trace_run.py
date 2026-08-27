"""Verbose N-path trace: shows every agent dispatch and every decision.

This is the instrument the v2 changes were designed against (the v1 trace read
`5 paths . 33 vision calls . 0 paths filled`), so it mirrors the production
walk exactly -- including the 5-round re-search ladder, the domain blocklist and
the graded view. The GATE is not re-implemented here: it calls
`sd_score.gate_decision`, because a trace that measures a slightly different
rule than the pipeline measures nothing.

Run:  python trace_run.py [N]        (default 5 paths)
"""
import os, sys, csv, json, io
D = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 'KanseiTranslatorAgent', 'skills', 'kansei-image-vetting',
                 'scripts')
sys.path.insert(0, D)
os.chdir(D)
import image_vetting as T
import sd_score as S
from prune import prune
import acquire                      # the Trend agent's acquisition service
from openai import OpenAI

N_PATHS = int(sys.argv[1]) if len(sys.argv) > 1 else 5

ROOT = T.ROOT_DIR
rows = list(csv.DictReader(open(os.path.join(ROOT, "kansei_final_ontology.csv"),
                                encoding="utf-8-sig")))[:N_PATHS]

ring = acquire.keyring()
oa = acquire.load_key("OPENAI_API_KEY")
client = OpenAI(api_key=oa)

used_urls, used_ph = set(), []
tsv = os.path.join(ROOT, "kansei_target_images.tsv")
if os.path.exists(tsv):
    for r in csv.DictReader(open(tsv, encoding="utf-8-sig"), delimiter="\t"):
        used_urls.add(r["Image_URL"])
        if r.get("Phash"):
            used_ph.append((r["Phash"], r["Image_URL"]))

print(f"seeded: {len(used_urls)} used URLs, {len(used_ph)} phashes")
print(f"config: FETCH_N={T.FETCH_N}  rounds<={S.MAX_ATTACH_ROUNDS}  "
      f"gate>={S.MIN_CONFIRMED} of determinable  view accepts {T.VIEW_ACCEPT}")
print("        V requires: 1 shoe, no human, no overlay, structure clear, "
      "background clean\n")

calls = {"V": 0, "W": 0, "S": 0}
n_filled = 0
fill_round = {}          # which round each filled path landed on
reject_tally = {}        # what is actually costing candidates

def tally(reason):
    key = str(reason).split(":")[0]
    reject_tally[key] = reject_tally.get(key, 0) + 1

for n, row in enumerate(rows, 1):
    l1, l2, l3 = row["L1"], row["L2"], row["L3"]
    print("=" * 74)
    print(f"PATH {n}/{len(rows)}   {l1} -> {l2} -> {l3}")

    attached = False
    for rnd in range(1, S.MAX_ATTACH_ROUNDS + 1):
        if attached:
            break
        # ONE round from the Trend agent. Nothing in this file fetches.
        try:
            q, metas = acquire.search_round(row, rnd, ring=ring)
        except RuntimeError as e:
            print(f"  SEARCH_FAIL {e}")
            break
        if q is None:
            break
        print(f"  ROUND {rnd}  QUERY {q!r}")
        print(f"  SERPER  {len(metas)} candidates")

        def _skip(u, reason):
            print(f"        {reason:16} SKIP  {u[:48]}")
            tally(reason)

        cands = acquire.fetch_batch(metas, exclude=used_urls, on_skip=_skip)
        for ci, img in enumerate(cands, 1):
            url = img["url"]
            print(f"   [{ci}] {url[:62]}")
            v = T.vet_candidate(img, client)
            calls["V"] += 1
            if not v.get("reachable", True):
                print(f"        R2 unreachable    {v.get('reason')}")
                tally("unreachable")
                continue
            print(f"        V: product={v.get('is_product_photo')} view={v.get('view_quality')}"
                  f" shoes={v.get('shoe_count')} human={v.get('has_human')}"
                  f" overlay={v.get('has_overlay')} structure={v.get('structure_clear')}"
                  f" bg_clean={v.get('background_clean')} dom={v.get('shoe_dominates')}"
                  f" logo={v.get('has_logo')} conf={v.get('confidence')}")
            if not v.get("accept"):
                why = v.get("reject_reason") or v.get("reason") or "V gate"
                print(f"        -> REJECT ({why})")
                tally(why)
                continue
            ph = v.get("phash")
            if ph and T.phash_is_duplicate(ph, used_ph):
                print("        R4 visual dup     REJECT")
                tally("visual_duplicate")
                continue
            pr = v.get("prune") or {}
            print(f"        R5 prune: subject={pr.get('subject_frac')} alpha={pr.get('alpha')}"
                  f" blobs={pr.get('n_components')}"
                  f"{' TRIMMED' if pr.get('trimmed') else ''}"
                  f" asset={(v.get('asset') or '')[:12]}")

            apath = os.path.join(T.ASSETS, v["asset"])
            data = open(apath, "rb").read()

            words = [w for w in (l1, l2, l3) if w]
            wres, wruns = S.inspect_words(data, "image/png", words, client)
            calls["W"] += S.N_AGENTS_W
            print(f"        W x{S.N_AGENTS_W} ({wruns} ok):")
            for w in words:
                e = wres[w]
                print(f"           {w:<16} {e['verdict']:<4} agree={e['agreement']}"
                      f" intensity={e['intensity']} (spread {e['intensity_spread']})")

            # the production gate, not a copy of it
            g = S.gate_decision(words, wres, l1=l1)
            print(f"        GATE  {g['n_confirmed']}/{g['n_determinable']} determinable"
                  f" (need {g['need_confirmed']})  denied={g['words_denied']}"
                  f"  margin={g['gate_margin']}  -> {'PASS' if g['gate'] else 'FAIL'}")
            if not g["gate"]:
                print(f"        -> {g['reject_reason']}, next candidate")
                tally("sd_" + str(g["reject_reason"]))
                continue
            if g["words_unconfirmed"]:
                print(f"        NOTE  attached with unconfirmed {g['words_unconfirmed']}"
                      f" -- excluded from the scored set for those words")

            ax = S.l1_axis(l1)
            if ax:
                sd = S.rate_axis(data, "image/png", ax[0], ax[1], client)
                calls["S"] += S.N_AGENTS_S
                if sd:
                    print(f"        S x{S.N_AGENTS_S} blinded on {ax[0]}<->{ax[1]}:"
                          f" raw={sd['sd_raw']} median={sd['sd_score']}"
                          f" spread={sd['sd_spread']} conf={sd['sd_confidence']}")
                    print(f"           note: {sd['note']}")
                    if sd["sd_score"] <= S.WRONG_POLE_MARGIN:
                        # RECORDED, not enforced (v3, 2026-08-19). S no longer
                        # vetoes anything -- selecting on the blinded rating is
                        # what truncated the dependent variable to a constant.
                        # The trace still calls it out, because a wrong-pole
                        # image getting attached is worth seeing.
                        print("        -> WRONG POLE (recorded, no longer a veto)")
                        tally("wrong_pole_recorded")
            print(f"        ==> ATTACH  {l1}|{l2}|{l3}   "
                  f"[round {rnd}, view={v.get('view_quality')}]")
            used_urls.add(url)
            if ph:
                used_ph.append((ph, url))
            attached = True
            n_filled += 1
            fill_round[rnd] = fill_round.get(rnd, 0) + 1
            break

    if not attached:
        print(f"  RESULT  EMPTY (no candidate satisfied the path in "
              f"{min(S.MAX_ATTACH_ROUNDS, len(T.build_queries(row)))} rounds)")

print("=" * 74)
print(f"vision calls: V={calls['V']}  W={calls['W']}  S={calls['S']}"
      f"  total={sum(calls.values())}")
print(f"FILL RATE   : {n_filled}/{len(rows)} = {n_filled / len(rows):.0%}"
      + (f"   by round: {dict(sorted(fill_round.items()))}" if fill_round else ""))
if n_filled:
    print(f"cost        : {sum(calls.values()) / n_filled:.1f} vision calls per attached image")
print("rejects     : " + (", ".join(f"{k}={v}" for k, v in
                                     sorted(reject_tally.items(), key=lambda x: -x[1]))
                          or "none"))
