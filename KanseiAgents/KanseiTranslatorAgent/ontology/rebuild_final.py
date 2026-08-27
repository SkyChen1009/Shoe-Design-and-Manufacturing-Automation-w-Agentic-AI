"""
Rebuild ontology + rankings on the MERGED two-axis L1 set (kansei_L1_final.csv).

Ontology v3 — balanced score (PMI * log freq) + level-logic rules:
  R4. L1 words NEVER appear as L2 or L3
  R5. Opposite L1 pairs do NOT share L2 words
  R6. All 31 nodes within one L1 branch are distinct
  R7. L2/L3 words must be GROUNDABLE (visually/perceptually depictable) --
      no adverbs, abstract nouns/verbs, typos, or off-topic noise. See
      groundability.py. Enforced by excluding non-groundable words from the
      candidate pool entirely, at the same point as the R4 (L1) exclusion.
  R8. A child word must not be SEMANTICALLY CONTRADICTORY to its immediate
      parent (e.g. "rigid" parent with "bendy" child, "non-gusseted" parent
      with "semi-gusseted" child). Co-occurrence scoring can't catch this --
      both words can legitimately co-occur near the same anchor across many
      DIFFERENT reviews without ever describing the same shoe. Judged by an
      LLM (semantic_compat.py) rather than a hand-maintained antonym list,
      cached to disk so repeat builds cost no extra API calls.
  R9. A word must name an actual DESIGN DIMENSION (something a material/
      geometry/construction/pricing choice could make more or less true of
      a shoe: chunky, sleek, retro, premium, eco-friendly...) rather than
      pure SENTIMENT/VALENCE that rates the shoe without describing anything
      about it (awful, wonderful, promising, outstanding...). R7 only checks
      whether a word is a real usable descriptor at all -- R9 catches real,
      groundable, common words that still describe nothing specific. Judged
      by an LLM (kansei_dimension.py), cached to disk.
  Balanced score = PMI(L1,word) * log2(freq(word)) so children are both
  distinctive to their parent AND commonly used by regular consumers.
"""
import os
import re
import csv
import glob
import math
import warnings
from collections import Counter, defaultdict
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from groundability import is_groundable
from semantic_compat import filter_compatible
from kansei_dimension import filter_dimension

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Shared data root: walk up to the `.kansei_root` marker, so this file does not
# care how deeply its agent folder nests it.
ROOT_DIR = SCRIPT_DIR
while not os.path.exists(os.path.join(ROOT_DIR, ".kansei_root")):
    _p = os.path.dirname(ROOT_DIR)
    if _p == ROOT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    ROOT_DIR = _p
OUT_DIR = ROOT_DIR
CACHE_DIR = os.path.join(ROOT_DIR, "TrendMarketIntelligenceAgent",
                         "crawler", "cache")   # acquired by Trend, read-only here
TOKEN_RE = re.compile(r"[a-z][a-z\-]+")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def load_final_l1():
    path = os.path.join(OUT_DIR, "kansei_L1_final.csv")
    pairs, l1_words, opposite_map = [], [], {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            pos, neg = row["Positive"].lower(), row["Opposite"].lower()
            pairs.append((row["Positive"], row["Opposite"], row["Axis"]))
            l1_words += [pos, neg]
            opposite_map[pos] = neg
            opposite_map[neg] = pos
    return pairs, l1_words, opposite_map


def load_adjectives():
    path = os.path.join(OUT_DIR, "kansei_adjectives_discovered.csv")
    vocab = set()
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            vocab.add(row["Adjective"])
    return vocab


def scan(l1_words, adj_vocab):
    l1_set = set(l1_words)
    all_vocab = l1_set | adj_vocab
    total = Counter()           # per-word document frequency
    base_freq = Counter()       # per-word sentence frequency (for PMI)
    open_co = defaultdict(Counter)
    files = glob.glob(os.path.join(CACHE_DIR, "*.html"))
    n_sents = 0
    for fp in files:
        html = open(fp, "r", encoding="utf-8", errors="ignore").read()
        soup = BeautifulSoup(html, "lxml")
        for t in soup(["script", "style", "nav", "header", "footer", "noscript", "svg"]):
            t.decompose()
        text = re.sub(r"\s+", " ", soup.get_text(" ").lower())
        for tok in TOKEN_RE.findall(text):
            if tok in l1_set:
                total[tok] += 1
        for s in SENT_SPLIT.split(text):
            toks = set(TOKEN_RE.findall(s))
            present = toks & all_vocab
            if not present:
                continue
            n_sents += 1
            for w in present:
                base_freq[w] += 1
            for a in present:
                for b in present:
                    if a != b:
                        open_co[a][b] += 1
    return total, open_co, base_freq, n_sents, len(files)


def balanced_score(cooc, freq_anchor, freq_word, n_sents):
    """PMI * log2(freq) — distinctive AND user-friendly."""
    if cooc == 0 or freq_anchor == 0 or freq_word == 0 or n_sents == 0:
        return 0.0
    p_ab = cooc / n_sents
    p_a = freq_anchor / n_sents
    p_b = freq_word / n_sents
    pmi = math.log2(p_ab / (p_a * p_b)) if p_ab > (p_a * p_b) else 0.0
    return pmi * math.log2(max(freq_word, 2))


REUSE_PENALTY_K = 0.5


def apply_reuse_penalty(score, word, global_reuse):
    """
    Discourage a small set of globally-popular words (all-day, breathable,
    padded...) from winning almost every branch's L2/L3 slots regardless of
    vocabulary size. Score decays as a word accumulates uses across OTHER
    branches, pushing selection toward less globally-dominant but still
    valid candidates. Does not affect R4/R5/R6/R7 -- purely a ranking signal.
    """
    return score / (1 + REUSE_PENALTY_K * global_reuse[word])


def build_ontology(l1_words, l1_set, opposite_map, open_co, base_freq, n_sents):
    """
    Build L1->L2->L3 with:
      - balanced_score for ranking (distinctive + user-friendly)
      - R4: L1 words never as L2/L3
      - R5: opposite L1 pairs don't share L2
      - R6: all 31 nodes in a branch are unique
      - fallback: if strict rules can't fill 5, relax to raw co-occurrence
    """
    global_reuse = Counter()  # word -> number of branches that have used it

    # precompute scored candidates for every anchor word
    def rank_children(anchor, exclude, min_cooc=2, compat_parents=None):
        """`compat_parents` is the word (or tuple of words) R8 checks the
        candidate against -- normally just `anchor`, but L3 selection must
        check against BOTH its immediate L2 parent AND the L1 root (an L3
        can pass the L2 check yet still contradict the grandparent, e.g.
        narrow -> appealing -> wide: "appealing" bridges the chain without
        itself conflicting with either neighbor, but narrow/wide do
        conflict). Callers that widen the co-occurrence search to a
        DIFFERENT word than the true tree parent (the L3 fallback scores
        against L1 for co-occurrence purposes) must still pass the real
        parent(s) here so R8 checks the actual relationship being built."""
        scored = []
        for word, cooc in open_co[anchor].items():
            if word in exclude or cooc < min_cooc:
                continue
            if not is_groundable(word):  # R7: must be visually depictable
                continue
            s = balanced_score(cooc, base_freq[anchor], base_freq[word], n_sents)
            s = apply_reuse_penalty(s, word, global_reuse)
            scored.append((word, cooc, s))
        scored.sort(key=lambda x: -x[2])
        parents = compat_parents if compat_parents is not None else (anchor,)
        if isinstance(parents, str):
            parents = (parents,)
        for p in parents:
            scored = filter_compatible(p, scored)  # R8
        scored = filter_dimension(scored)  # R9: must name a design dimension, not sentiment
        return scored

    def global_fill(exclude, n_needed, parents):
        """Globally most-frequent groundable words not in `exclude`. Used as
        the last-resort widening step that still respects R4/R5 -- R5 must
        NEVER be silently violated, so this runs before any R5 relaxation.
        `parents` (word or tuple) are the true tree parent(s) the R8
        compatibility check runs against (this fallback has no co-occurrence
        anchor of its own)."""
        if isinstance(parents, str):
            parents = (parents,)
        # threshold lowered 3->1 after R9 (kansei_dimension.py) removed ~70
        # high-frequency pure-valence words from the eligible pool, leaving
        # the sparsest branches (wobbly, specialized) short of 31 nodes at
        # the old cutoff -- R4/R5/R7/R8/R9 still gate every candidate, this
        # only widens how RARE a still-valid word is allowed to be
        ranked = sorted(
            ((w, apply_reuse_penalty(base_freq[w], w, global_reuse))
             for w in base_freq
             if w not in exclude and base_freq[w] >= 1 and is_groundable(w)),
            key=lambda x: -x[1])
        for p in parents:
            ranked = filter_compatible(p, ranked)  # R8
        ranked = filter_dimension(ranked)  # R9
        return [(w, base_freq[w], 0.0) for w, _ in ranked[:n_needed]]

    # R5 tracking: which words (L2 OR L3, any level) are claimed by which L1
    # branch. Originally only tracked L2, which let opposite branches share
    # an L3 word (e.g. supportive->mighty->plush AND unstable->high-stacked
    # ->plush both existing) -- extended to the whole branch so opposite
    # pairs never share ANY node, matching R5's actual intent.
    branch_claimed_by = defaultdict(set)  # word -> set of L1 roots

    rows = []
    for l1 in l1_words:
        opp = opposite_map.get(l1, "")
        branch_used = {l1}  # R6

        # words already claimed anywhere in the opposite branch (R5, whole-branch)
        opp_claimed = {w for w, owners in branch_claimed_by.items() if opp in owners}

        # ── L2 selection ──
        exclude_l2 = set(l1_set) | opp_claimed  # R4 + R5

        l2_list = []
        exclude_full = exclude_l2 | branch_used  # respects R4 + R5

        # tier 1: strict co-occurrence (min_cooc=2), respects R4+R5
        for word, cooc, score in rank_children(l1, exclude_full):
            l2_list.append((word, cooc, score))
            branch_used.add(word)
            exclude_full.add(word)
            branch_claimed_by[word].add(l1)
            global_reuse[word] += 1
            if len(l2_list) == 5:
                break

        # tier 2: widen co-occurrence threshold (min_cooc=1), still R4+R5
        if len(l2_list) < 5:
            for word, cooc, score in rank_children(l1, exclude_full, min_cooc=1):
                l2_list.append((word, cooc, score))
                branch_used.add(word)
                exclude_full.add(word)
                branch_claimed_by[word].add(l1)
                global_reuse[word] += 1
                if len(l2_list) == 5:
                    break

        # tier 3: global frequency fill, STILL respects R4+R5 (R5 must never
        # be silently violated -- this is the last resort before it would be)
        if len(l2_list) < 5:
            for word, freq, _ in global_fill(exclude_full, 5 - len(l2_list), parents=l1):
                l2_list.append((word, freq, 0.0))
                branch_used.add(word)
                exclude_full.add(word)
                branch_claimed_by[word].add(l1)
                global_reuse[word] += 1

        # ── L3 selection for each L2 ──
        for l2_word, l1l2_cooc, l1l2_score in l2_list:
            exclude_l3 = set(l1_set) | branch_used | opp_claimed  # R4 + R6 + R5

            l3_list = []
            for word, cooc, score in rank_children(l2_word, exclude_l3,
                                                     compat_parents=(l2_word, l1)):
                l3_list.append((word, cooc, score))
                branch_used.add(word)
                branch_claimed_by[word].add(l1)
                global_reuse[word] += 1
                if len(l3_list) == 5:
                    break

            # fallback: if < 5, widen to L1->word co-occurrence, but R8 must
            # still check against l2_word (the real tree parent) AND l1 (the
            # grandparent) -- l1 here is only being used to widen the score
            # search, not as the sole compatibility target
            if len(l3_list) < 5:
                for word, cooc, score in rank_children(
                        l1, set(l1_set) | branch_used | opp_claimed,
                        compat_parents=(l2_word, l1)):
                    l3_list.append((word, cooc, score))
                    branch_used.add(word)
                    branch_claimed_by[word].add(l1)
                    global_reuse[word] += 1
                    if len(l3_list) == 5:
                        break

            if not l3_list:
                rows.append([l1, l2_word, "", l1l2_cooc, f"{l1l2_score:.2f}", 0, "0"])
            for l3_word, l2l3_cooc, l2l3_score in l3_list:
                rows.append([l1, l2_word, l3_word, l1l2_cooc,
                            f"{l1l2_score:.2f}", l2l3_cooc, f"{l2l3_score:.2f}"])

        # final fallback: fill remaining slots with any high-freq adj not yet
        # used, still R5/R7/R8-checked against the last L2 AND l1 (the true
        # parent chain these words are being attached under)
        if len(branch_used) < 31:
            last_l2 = l2_list[-1][0] if l2_list else l1
            n_needed = 31 - len(branch_used)
            for w, freq, _ in global_fill(l1_set | branch_used | opp_claimed,
                                            n_needed, parents=(last_l2, l1)):
                rows.append([l1, last_l2, w, 0, "0", 0, "0"])
                branch_used.add(w)
                branch_claimed_by[w].add(l1)
                global_reuse[w] += 1

        if len(branch_used) < 31:
            print(f"  WARNING: {l1} branch has {len(branch_used)}/31 nodes")

    return rows


def main():
    pairs, l1_words, opposite_map = load_final_l1()
    l1_set = set(l1_words)
    adj_vocab = load_adjectives() | l1_set
    print(f"final L1: {len(pairs)} pairs / {len(l1_words)} words; "
          f"adj vocab {len(adj_vocab)}")
    total, open_co, base_freq, n_sents, nfiles = scan(l1_words, adj_vocab)
    print(f"scanned {nfiles} cached pages, {n_sents} co-occurrence sentences")

    # frequency (ranked pairs)
    fp = os.path.join(OUT_DIR, "kansei_final_frequency.csv")
    with open(fp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Positive", "Opposite", "Axis",
                    "Freq_Positive", "Freq_Opposite", "Freq_Total"])
        ranked = sorted(pairs, key=lambda p: -(total.get(p[0].lower(), 0)
                                               + total.get(p[1].lower(), 0)))
        for i, (pos, neg, axis) in enumerate(ranked, 1):
            a, b = total.get(pos.lower(), 0), total.get(neg.lower(), 0)
            w.writerow([i, pos, neg, axis, a, b, a + b])

    # ontology v3
    onto = build_ontology(l1_words, l1_set, opposite_map, open_co, base_freq, n_sents)
    op = os.path.join(OUT_DIR, "kansei_final_ontology.csv")
    with open(op, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["L1", "L2", "L3", "L1_L2_cooccur", "L1_L2_score",
                    "L2_L3_cooccur", "L2_L3_score"])
        w.writerows(onto)

    # relevance (balanced score)
    rp = os.path.join(OUT_DIR, "kansei_final_relevance.csv")
    with open(rp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["L1", "Word", "Cooccur", "Balanced_Score", "Rank"])
        for l1 in l1_words:
            scored = []
            for wd, n in open_co[l1].items():
                if wd == l1 or wd in l1_set:
                    continue
                s = balanced_score(n, base_freq[l1], base_freq[wd], n_sents)
                scored.append((wd, n, s))
            scored.sort(key=lambda x: -x[2])
            for i, (wd, n, s) in enumerate(scored[:10], 1):
                w.writerow([l1, wd, n, f"{s:.3f}", i])

    # branch fill check
    branch = defaultdict(set)
    for r in onto:
        l1, l2, l3 = r[0], r[1], r[2]
        branch[l1].add(l1)
        if l2:
            branch[l1].add(l2)
        if l3:
            branch[l1].add(l3)
    full = sum(1 for v in branch.values() if len(v) >= 31)
    thin = [(k, len(v)) for k, v in branch.items() if len(v) < 31]

    # validation: R4 check
    all_l2l3 = set()
    for r in onto:
        if r[1]:
            all_l2l3.add(r[1])
        if r[2]:
            all_l2l3.add(r[2])
    r4_violations = all_l2l3 & l1_set
    # R5 check -- whole branch (L2 or L3), not just L2: opposite pairs must
    # never share ANY node
    r5_violations = []
    seen_pair = set()
    for l1w in l1_words:
        opp = opposite_map.get(l1w)
        if not opp:
            continue
        key = tuple(sorted((l1w, opp)))
        if key in seen_pair:
            continue
        seen_pair.add(key)
        shared = (branch.get(l1w, set()) - {l1w}) & (branch.get(opp, set()) - {opp})
        if shared:
            r5_violations.append(f"{l1w}/{opp}: {sorted(shared)}")

    # distinct words
    all_words = set()
    for r in onto:
        for w in r[:3]:
            if w:
                all_words.add(w)

    print(f"\n=== ONTOLOGY v3 REPORT ===")
    print(f"rows: {len(onto)}")
    print(f"branches at 31 nodes: {full}/{len(l1_words)}")
    if thin:
        for k, n in sorted(thin, key=lambda x: x[1]):
            print(f"  {k}: {n}/31")
    print(f"distinct words: {len(all_words)}")
    print(f"R4 violations (L1 in L2/L3): {sorted(r4_violations) if r4_violations else 'none'}")
    print(f"R5 violations (opp share L2): {r5_violations if r5_violations else 'none'}")
    print(f"files:\n  {fp}\n  {op}\n  {rp}")


if __name__ == "__main__":
    main()
