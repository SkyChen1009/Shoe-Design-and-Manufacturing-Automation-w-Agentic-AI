"""
Kansei Studio backend ??actually EXECUTES the placement pipeline.

The static page can show the agent flow, but it cannot run it: Tier A has to
rescan 1,081 cached HTML pages, and the market-intelligence tiers make live
HTTP calls. This server does both, reusing the real rule modules rather than
reimplementing them, so a word placed here obeys exactly the same R4-R9 gates
as one placed by `rebuild_final.py`.

Endpoints
  GET  /                     serves ui/kansei_studio.html
  POST /api/place {word}     runs the full pipeline, returns the complete path
  GET  /api/health           index status

Pipeline (mirrors kansei-score-placement -> market-intel-* -> validate):
  1. Tier A  cached-corpus rescan via an inverted sentence index
  2. if < MIN_SENTENCES, dispatch market-intel Tier 0 (real HTTP to the 10
     whitelisted sources), fold new sentences into the same index
  3. score the word against all 40 L1 roots with the balanced formula
  4. decide L2 vs L3 by comparing against that branch's real 5th-place cutoff
  5. gate every candidate through R4/R5/R6/R7/R8/R9
  6. derive the word's own 5 children so the caller gets a COMPLETE path

Every number returned is measured, never estimated. If a step cannot run the
response says so rather than inventing a plausible value.

Run:  python server.py          then open http://127.0.0.1:5000
"""
import os
import re
import sys
import csv
import json
import time
import glob
import math
import pickle
import warnings
from collections import defaultdict, Counter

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
INDEX_PKL = os.path.join(UI_DIR, "corpus_index.pkl")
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

from groundability import is_groundable              # R7
from semantic_compat import is_compatible            # R8
from kansei_dimension import is_kansei_dimension     # R9

TOKEN_RE = re.compile(r"[a-z][a-z\-]+")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")
MIN_SENTENCES = 20        # Tier A threshold from kansei-score-placement
CHILDREN_PER_NODE = 5
MIN_CHILD_COOC = 2

app = Flask(__name__, static_folder=None)


# ?? corpus index ???????????????????????????????????????????????????????????
class Corpus:
    """Inverted index: token -> set of sentence ids.

    Indexes EVERY token (so a word filtered out of the adjective vocabulary can
    still be measured), but counts a sentence only when it contains at least one
    vocabulary word ??exactly the rule `rebuild_final.scan()` uses. That keeps
    n_sents identical to the build, which matters because PMI is computed
    against it: index every sentence instead and the same word scores
    differently here than it did in the ontology, making a live score
    incomparable to the stored 5th-place cutoffs it gets tested against."""

    def __init__(self):
        self.postings = defaultdict(set)
        self.n_sents = 0
        self.ready = False

    def _vocab(self):
        vocab = set(ONTO.l1_words)
        p = os.path.join(ROOT, "kansei_adjectives_discovered.csv")
        if os.path.exists(p):
            with open(p, encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    vocab.add(r["Adjective"])
        return vocab

    def build(self):
        if os.path.exists(INDEX_PKL):
            with open(INDEX_PKL, "rb") as f:
                d = pickle.load(f)
            self.postings = defaultdict(set, d["postings"])
            self.n_sents = d["n_sents"]
            self.ready = True
            print(f"corpus index loaded: {self.n_sents:,} sentences, "
                  f"{len(self.postings):,} tokens")
            return

        warnings.filterwarnings("ignore")
        from bs4 import BeautifulSoup
        vocab = self._vocab()
        files = glob.glob(os.path.join(CACHE_DIR, "*.html"))
        print(f"building corpus index from {len(files)} cached pages "
              f"(one-time, ~2 min)...")
        sid = 0
        for i, fp in enumerate(files, 1):
            try:
                html = open(fp, "r", encoding="utf-8", errors="ignore").read()
                soup = BeautifulSoup(html, "lxml")
                for t in soup(["script", "style", "nav", "header", "footer",
                               "noscript", "svg"]):
                    t.decompose()
                text = re.sub(r"\s+", " ", soup.get_text(" ").lower())
            except Exception:
                continue
            for s in SENT_SPLIT.split(text):
                toks = set(TOKEN_RE.findall(s))
                if not toks or not (toks & vocab):
                    continue          # same gate as rebuild_final.scan()
                for t in toks:
                    self.postings[t].add(sid)
                sid += 1
            if i % 200 == 0:
                print(f"  {i}/{len(files)} pages, {sid:,} sentences")
        self.n_sents = sid
        with open(INDEX_PKL, "wb") as f:
            pickle.dump({"postings": dict(self.postings), "n_sents": sid}, f,
                        protocol=pickle.HIGHEST_PROTOCOL)
        self.ready = True
        print(f"corpus index built: {sid:,} sentences, {len(self.postings):,} tokens")

    def freq(self, w):
        return len(self.postings.get(w, ()))

    def cooc(self, a, b):
        pa, pb = self.postings.get(a), self.postings.get(b)
        if not pa or not pb:
            return 0
        return len(pa & pb) if len(pa) < len(pb) else len(pb & pa)

    def add_sentences(self, sentences):
        """Fold market-intelligence results into the index for the CURRENT
        request only. Returns a handle to undo them.

        These must be rolled back afterwards: they are evidence about one word,
        but they inflate n_sents for every PMI computed after them, so leaving
        them in makes the same query return different answers depending on what
        was searched before it. Never written back to the pickle either."""
        start, added, touched = self.n_sents, 0, []
        for s in sentences:
            toks = set(TOKEN_RE.findall(s.lower()))
            if not toks:
                continue
            for t in toks:
                self.postings[t].add(self.n_sents)
            touched.append((self.n_sents, toks))
            self.n_sents += 1
            added += 1
        return added, (start, touched)

    def undo_sentences(self, handle):
        start, touched = handle
        for sid, toks in touched:
            for t in toks:
                self.postings[t].discard(sid)
        self.n_sents = start


CORPUS = Corpus()


# ?? ontology ???????????????????????????????????????????????????????????????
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


def balanced_score(cooc, f_anchor, f_word, n_sents):
    """PMI ? log2(freq) ??identical to rebuild_final.balanced_score."""
    if cooc == 0 or f_anchor == 0 or f_word == 0 or n_sents == 0:
        return 0.0
    p_ab, p_a, p_b = cooc / n_sents, f_anchor / n_sents, f_word / n_sents
    pmi = math.log2(p_ab / (p_a * p_b)) if p_ab > (p_a * p_b) else 0.0
    return pmi * math.log2(max(f_word, 2))


# ?? market intelligence: Tier 0 ????????????????????????????????????????????
def market_intel_tier0(word, budget=6):
    """Delegates to the Trend agent. This file used to carry its own copy of the
    tier-0 crawl ??a second implementation of "search each source and harvest
    sentences" that could drift from the reviewed one. It is now a thin call."""
    try:
        import acquire
    except ImportError:
        return [], [{"source": "acquire", "status": "unavailable", "sentences": 0}]
    return acquire.tier0_sentences(word, budget=budget)


# ?? placement ??????????????????????????????????????????????????????????????
def rank_children(anchor, exclude, l1_for_r8, min_cooc=MIN_CHILD_COOC, want=CHILDREN_PER_NODE):
    """Score candidates against `anchor`, gated by R6/R7/R8/R9 ??the same order
    rebuild_final.rank_children uses."""
    f_anchor = CORPUS.freq(anchor)
    scored = []
    for cand in ONTO.all_words:
        if cand in exclude:
            continue
        c = CORPUS.cooc(anchor, cand)
        if c < min_cooc:
            continue
        if not is_groundable(cand):                    # R7
            continue
        s = balanced_score(c, f_anchor, CORPUS.freq(cand), CORPUS.n_sents)
        if s <= 0:
            continue
        scored.append((cand, c, s))
    scored.sort(key=lambda x: -x[2])

    out = []
    for cand, c, s in scored[:40]:
        if not is_kansei_dimension(cand):              # R9
            continue
        if not is_compatible(anchor, cand):            # R8 (parent)
            continue
        if l1_for_r8 and l1_for_r8 != anchor and not is_compatible(l1_for_r8, cand):
            continue                                   # R8 (grandparent)
        out.append({"word": cand, "cooccur": c, "score": round(s, 2)})
        if len(out) == want:
            break
    return out


ADJ_SUFFIXES = ["able", "ible", "y", "ed", "ic", "ous", "ful", "ish", "al", "ive", "ing"]


def _openai():
    from openai import OpenAI
    k = os.environ.get("OPENAI_API_KEY")
    if not k:
        p = os.path.join(CRAWLER, ".env")
        if os.path.exists(p):
            for line in open(p, encoding="utf-8"):
                m = re.match(r"^\s*OPENAI_API_KEY\s*=\s*(.+?)\s*$", line)
                if m:
                    k = m.group(1).strip('"').strip("'")
    if not k:
        raise RuntimeError("OPENAI_API_KEY not configured")
    return OpenAI(api_key=k)


def _llm_json(prompt, max_tokens=400, model="gpt-4o-mini"):
    r = _openai().chat.completions.create(
        model=model, max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}])
    t = r.choices[0].message.content.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    return json.loads(t)


def normalize_input(word):
    """Interpret whatever the user typed into a usable kansei adjective.

    R7/R9 still decide what may ENTER the ontology as a node -- that is what
    keeps the tree clean. They must not be a wall in front of the user's query.
    Someone typing "tech" means a real design direction; bouncing it back and
    demanding a different word is the tool failing, not the user. So the input
    is interpreted, never rejected: worst case we fall back to the raw word and
    let the scoring stage decide.

    Returns (normalized_word, note_or_None).
    """
    if is_groundable(word) and is_kansei_dimension(word):
        return word, None

    # cheap morphological repair first -- no API call if a real adjective is
    # one suffix away and the corpus already uses it
    for f in derive_adjective_forms(word):
        if is_groundable(f) and is_kansei_dimension(f) and CORPUS.freq(f) > 0:
            return f, f"read \"{word}\" as \"{f}\""

    try:
        got = _llm_json(
            "A shopper typed a word to describe how they want a sneaker to look or feel.\n"
            f'They typed: "{word}"\n\n'
            "Give the single best English ADJECTIVE that captures what they mean as a "
            "design quality -- something a shoe can BE, that a material, shape or "
            "construction choice could make more or less true.\n\n"
            "Stay as close to their meaning as possible. Prefer the adjectival form of "
            "their own word when one exists (\"tech\" -> \"technical\", \"sport\" -> "
            "\"sporty\", \"luxury\" -> \"luxurious\") over a looser synonym that drops "
            "what makes their word specific. Everyday vocabulary beats lab jargon, but "
            "faithfulness beats both. If the word is already a fine adjective, return it "
            "unchanged.\n\n"
            'Respond with only JSON: {"word": "<adjective>"}',
            max_tokens=60)
        cand = str(got.get("word", "")).strip().lower()
        if cand and re.fullmatch(r"[a-z][a-z\-]{1,30}", cand) and cand != word:
            return cand, f"interpreted \"{word}\" as \"{cand}\""
        return cand or word, None
    except Exception:
        return word, None      # never block on an API failure


def llm_propose_children(root, parent, existing, n, level):
    """Ask for domain-plausible children when the corpus cannot supply enough.

    Everything returned is still gated by R7/R8/R9 downstream -- the LLM widens
    the candidate pool, it does not get to bypass the rules that decide what the
    ontology accepts.
    """
    if n <= 0:
        return []
    ctx = (f'under the root kansei quality "{root}"' if parent == root
           else f'under "{parent}", which sits under the root quality "{root}"')
    try:
        got = _llm_json(
            f"You are extending a footwear kansei (design-feel) ontology.\n\n"
            f"Propose {max(n * 3, n + 8)} English adjectives that are more SPECIFIC ways a sneaker can be "
            f"{ctx}.\n\n"
            "Rules:\n"
            "- each must be a design quality a shoe can BE (shape, material, texture, "
            "silhouette, fit, finish, style era, weight, price feel)\n"
            f"- must be compatible with \"{parent}\" and \"{root}\" -- never an opposite of either\n"
            "- everyday shopper vocabulary, not lab jargon\n"
            "- no pure praise words (amazing, great, perfect) -- they describe nothing\n"
            f"- must NOT be any of: {', '.join(sorted(existing)[:60])}\n\n"
            'Respond with only JSON: {"words": ["...", "..."]}',
            max_tokens=420)
        out = []
        for w in got.get("words", []):
            w = str(w).strip().lower()
            if not re.fullmatch(r"[a-z][a-z\-]{2,30}", w) or w in existing or w in out:
                continue
            out.append(w)
        return out
    except Exception:
        return []


def derive_adjective_forms(word):
    """A noun like "fashion" can't be a kansei descriptor, but its adjectival
    form usually can. Generate plausible derivations and keep the ones WordNet
    recognises as adjectives ??so the agent can repair the input instead of
    dead-ending on it."""
    from nltk.corpus import wordnet as wn
    stems = {word}
    if word.endswith("e"):
        stems.add(word[:-1])
    if word.endswith("y"):
        stems.add(word[:-1] + "i")
    if len(word) > 3 and word[-1] not in "aeiou" and word[-2] in "aeiou":
        stems.add(word + word[-1])          # grip -> gripp(y)

    out = []
    for stem in stems:
        for suf in ADJ_SUFFIXES:
            cand = stem + suf
            if cand == word or cand in out:
                continue
            if wn.synsets(cand, pos=wn.ADJ) or wn.synsets(cand, pos=wn.ADJ_SAT) \
               or cand in ONTO.all_words:
                out.append(cand)
    # prefer forms the corpus actually uses
    out.sort(key=lambda w: -CORPUS.freq(w))
    return out


def locate_in_ontology(word):
    """Where does `word` already sit? Returns list of paths."""
    hits = []
    for l1, br in ONTO.tree.items():
        if l1 == word:
            hits.append([l1])
        for l2, kids in br.items():
            if l2 == word:
                hits.append([l1, l2])
            if word in kids:
                hits.append([l1, l2, word])
    return hits


def mine_antonym(word):
    """kansei-mine-antonym, executed rather than described: domain map first,
    then WordNet, then corpus negation patterns. Returns (antonym, source)."""
    try:
        from derive_l1 import DOMAIN_ANTONYMS
    except Exception:
        DOMAIN_ANTONYMS = {}
    if word in DOMAIN_ANTONYMS:
        return DOMAIN_ANTONYMS[word], "domain antonym map"

    from nltk.corpus import wordnet as wn
    cands = set()
    for syn in wn.synsets(word, pos=wn.ADJ) + wn.synsets(word, pos=wn.ADJ_SAT):
        for lem in syn.lemmas():
            for ant in lem.antonyms():
                cands.add(ant.name().replace("_", "-").lower())
    scored = [(c, CORPUS.freq(c)) for c in cands if CORPUS.freq(c) > 0]
    if scored:
        scored.sort(key=lambda x: -x[1])
        return scored[0][0], "WordNet antonym, ranked by corpus frequency"

    # negation scan: "not X" / "un-X" style pairings already in the vocabulary
    for pre in ("un", "non-", "in"):
        if word.startswith(pre):
            base = word[len(pre):]
            if CORPUS.freq(base) > 0:
                return base, f"negation prefix \"{pre}\""
        elif CORPUS.freq(pre + word) > 0:
            return pre + word, f"negation prefix \"{pre}\""
    return None, None


def gated_children(anchor, root, exclude, want=CHILDREN_PER_NODE):
    """Corpus-ranked children first, LLM top-up for whatever the corpus cannot
    supply. Both routes pass the same R7/R8/R9 gates; each child records where
    it came from so a later audit can tell evidence from inference."""
    out = rank_children(anchor, exclude, root if root != anchor else None, want=want)
    for c in out:
        c["src"] = "corpus"
    if len(out) >= want:
        return out

    taken = set(exclude) | {c["word"] for c in out}
    # Most proposals get filtered by R7/R9 (sentiment, non-descriptors) or R8
    # (contradicts parent or root), so a single round usually under-delivers.
    # Retry with the rejects excluded until the group is full or attempts run out.
    for _ in range(4):
        if len(out) >= want:
            break
        for w in llm_propose_children(root, anchor, taken, want - len(out), "L2"):
            taken.add(w)                       # never re-propose, pass or fail
            if len(out) >= want:
                break
            if not is_groundable(w) or not is_kansei_dimension(w):   # R7 / R9
                continue
            if not is_compatible(anchor, w):                         # R8 parent
                continue
            if root != anchor and not is_compatible(root, w):        # R8 root
                continue
            out.append({"word": w, "cooccur": CORPUS.cooc(anchor, w),
                        "score": 0.0, "src": "llm"})
    return out


def build_new_root(word, trace):
    """Develop a brand-new L1 root into a full 31-node branch: 5 L2, 5 L3 each.

    Only the entered word's branch is built. Its opposite pole is recorded for
    reference but deliberately not developed -- a full second branch is a large
    crawl, and the user asked for the entered root to be usable now.
    NOTE: R5 (opposite poles share no node) therefore cannot be enforced for
    this root until its antonym branch exists; committing one records that.
    """
    branch_used = {word} | set(ONTO.l1_words)
    l2s = gated_children(word, word, branch_used)
    for c in l2s:
        branch_used.add(c["word"])

    n_llm_l2 = sum(1 for c in l2s if c["src"] == "llm")
    trace.append({
        "skill": "kansei-score-placement", "phase": "develop new root ??L2",
        "status": "ok" if len(l2s) == CHILDREN_PER_NODE else "warn",
        "detail": f"Built {len(l2s)} feature group(s) under \"{word}\": "
                  f"{len(l2s) - n_llm_l2} from corpus co-occurrence"
                  + (f", {n_llm_l2} proposed by the model where the corpus ran dry"
                     if n_llm_l2 else "")
                  + ". Every one passed R7/R8/R9.",
    })

    groups, n_llm_l3, total_l3 = [], 0, 0
    for c in l2s:
        kids = gated_children(c["word"], word, branch_used)
        for k in kids:
            branch_used.add(k["word"])
            total_l3 += 1
            if k["src"] == "llm":
                n_llm_l3 += 1
        groups.append({"l2": c["word"], "src": c["src"], "score": c["score"],
                       "cooccur": c["cooccur"], "children": kids})

    trace.append({
        "skill": "kansei-score-placement", "phase": "develop new root ??L3",
        "status": "ok" if total_l3 == CHILDREN_PER_NODE ** 2 else "warn",
        "detail": f"Derived {total_l3} leaf feature(s) across the 5 groups "
                  f"({total_l3 - n_llm_l3} corpus, {n_llm_l3} model-proposed). "
                  f"Branch now holds {1 + len(l2s) + total_l3} of 31 nodes.",
    })
    return groups, {"l2_llm": n_llm_l2, "l3_llm": n_llm_l3, "l3_total": total_l3}


def place(word):
    """Wrapper that guarantees any harvested sentences are rolled back, so one
    request can never shift another request's scores."""
    undo = []
    try:
        return _place(word, undo)
    finally:
        for h in undo:
            CORPUS.undo_sentences(h)


def _place(word, undo):
    trace = []

    # ?? interpret the input ??never reject it ????????????????????????????
    # R7/R9 still govern what may ENTER the ontology as a node (see
    # gated_children). They are deliberately NOT used as a gate on what the
    # user is allowed to type: someone entering "tech" means a real design
    # direction, and answering "that word has no place here" is the tool
    # failing them. Interpret, then proceed.
    original = word
    word, note = normalize_input(word)
    if note:
        trace.append({
            "skill": "kansei-lookup-word", "phase": "input interpreted",
            "status": "ok",
            "detail": f"{note[0].upper()}{note[1:]} ??\"{original}\" is not itself something "
                      f"a shoe can be, so it was read as the nearest design quality. "
                      f"Continuing with \"{word}\".",
        })

    hits = locate_in_ontology(word)
    if hits:
        trace.append({
            "skill": "kansei-lookup-word", "phase": "already in ontology",
            "status": "ok",
            "detail": f"\"{word}\" is already in the ontology at {' ??'.join(hits[0])}"
                      + (f" (+{len(hits)-1} other path(s))" if len(hits) > 1 else "")
                      + ". No placement needed.",
        })
        return {"ok": True, "resolved": True, "word": original,
                "repaired_to": word if word != original else None,
                "existing_paths": hits, "trace": trace}

    t0 = CORPUS.freq(word)

    # ?? step 1: Tier A cached rescan ??????????????????????????????????????
    trace.append({
        "skill": "kansei-score-placement", "phase": "Tier A ??cached corpus rescan",
        "status": "ok" if t0 >= MIN_SENTENCES else "warn",
        "detail": f"Found {t0} sentence(s) containing \"{word}\" across "
                  f"{CORPUS.n_sents:,} indexed sentences "
                  f"(threshold {MIN_SENTENCES}).",
        "metrics": {"sentences": t0, "threshold": MIN_SENTENCES},
    })

    # ?? step 2: market intelligence if the corpus is thin ????????????????
    if t0 < MIN_SENTENCES:
        sents, src_trace = market_intel_tier0(word)
        added, _undo = CORPUS.add_sentences(sents)
        undo.append(_undo)
        trace.append({
            "skill": "market-intel-tier0-native-search",
            "phase": "cold_start dispatch",
            "status": "ok" if added else "warn",
            "detail": (f"Queried {len(src_trace)} whitelisted sources; harvested "
                       f"{added} new sentence(s) mentioning \"{word}\"."
                       if added else
                       f"Queried {len(src_trace)} whitelisted sources; none returned "
                       f"usable sentences for \"{word}\"."),
            "sources": src_trace,
            "metrics": {"harvested": added},
        })

    freq = CORPUS.freq(word)
    if freq == 0:
        # No evidence to score against existing roots -- but that is a reason to
        # build the word its own branch from reasoning, not to refuse the user.
        trace.append({
            "skill": "kansei-score-placement", "phase": "no corpus evidence",
            "status": "warn",
            "detail": f"\"{word}\" appears in neither the cached corpus nor any live "
                      f"source, so it cannot be scored against the existing roots. "
                      f"Developing it as a new root instead.",
        })
        return new_root_result(word, original, trace)

    # ?? step 3: score against all 40 L1 roots ????????????????????????????
    ranked = []
    for l1 in ONTO.l1_words:
        c = CORPUS.cooc(l1, word)
        s = balanced_score(c, CORPUS.freq(l1), freq, CORPUS.n_sents)
        if s > 0:
            ranked.append({"l1": l1, "cooccur": c, "score": round(s, 2),
                           "cutoff": round(ONTO.l2_cutoff.get(l1, 0), 2)})
    ranked.sort(key=lambda x: -x["score"])
    trace.append({
        "skill": "kansei-score-placement", "phase": "score against 40 branches",
        "status": "ok" if ranked else "warn",
        "detail": (f"balanced_score = PMI ? log??freq). \"{word}\" scores above zero "
                   f"on {len(ranked)} of 40 roots; strongest is "
                   f"{ranked[0]['l1']} at {ranked[0]['score']}."
                   if ranked else "Scored zero against every root."),
        "ranked": ranked[:6],
    })
    if not ranked:
        # Corpus knows the word but it never co-occurs with a root often enough
        # to score. Same conclusion as no evidence at all: build it its own
        # branch rather than refusing the user.
        trace.append({
            "skill": "kansei-score-placement", "phase": "no measurable signal",
            "status": "warn",
            "detail": f"\"{word}\" never co-occurs with any of the 40 roots often enough "
                      f"to score above zero, so it cannot be attached to an existing "
                      f"branch on evidence. Developing it as a new root instead.",
        })
        return new_root_result(word, original, trace)

    # ?? step 4+5: walk candidates, gate through R4-R9 ????????????????????
    rejects = []
    for cand in ranked[:8]:
        l1 = cand["l1"]
        if word in ONTO.l1_words:                                   # R4
            rejects.append(f"{l1}: R4 ??word is itself an L1 root")
            continue
        opp = ONTO.opposite.get(l1)
        if opp and word in ONTO.branch_words(opp):                  # R5
            rejects.append(f"{l1}: R5 ??already used in opposite branch {opp}")
            continue
        if word in ONTO.branch_words(l1):                           # R6
            rejects.append(f"{l1}: R6 ??already present in this branch")
            continue
        if not is_compatible(l1, word):                             # R8
            rejects.append(f"{l1}: R8 ??contradicts root \"{l1}\"")
            continue

        level = "L2" if cand["score"] >= cand["cutoff"] else "L3"
        parent_l2 = None
        if level == "L3":
            best = None
            for l2 in ONTO.tree[l1]:
                if l2 == word or word in ONTO.tree[l1][l2]:
                    continue
                if not is_compatible(l2, word):                     # R8 vs parent
                    continue
                c = CORPUS.cooc(l2, word)
                s = balanced_score(c, CORPUS.freq(l2), freq, CORPUS.n_sents)
                if best is None or s > best[1]:
                    best = (l2, s, c)
            if best is None or best[1] <= 0:
                rejects.append(f"{l1}: no compatible L2 parent for an L3 insert")
                continue
            parent_l2 = {"word": best[0], "score": round(best[1], 2),
                         "cooccur": best[2],
                         "cutoff": round(ONTO.l3_cutoff.get((l1, best[0]), 0), 2)}

        trace.append({
            "skill": "kansei-validate-structure", "phase": "R4?9 gate",
            "status": "ok",
            "detail": (f"\"{word}\" clears every rule on the {l1} branch and scores "
                       f"{cand['score']} against a 5th-place L2 cutoff of "
                       f"{cand['cutoff']} ??inserts as {level}."
                       + (f" Best compatible L2 parent is \"{parent_l2['word']}\"."
                          if parent_l2 else "")),
            "rejected": rejects or None,
        })

        # ?? step 6: derive the word's own children ??COMPLETE path ??????
        exclude = ONTO.branch_words(l1) | {word}
        children = (rank_children(word, exclude, l1) if level == "L2" else [])
        if level == "L2":
            trace.append({
                "skill": "kansei-score-placement", "phase": "derive children",
                "status": "ok" if len(children) == CHILDREN_PER_NODE else "warn",
                "detail": (f"Ranked {len(children)} L3 leaves under \"{word}\" from live "
                           f"co-occurrence, each gated by R6/R7/R8/R9 ??completing the "
                           f"{l1} ??{word} ????path."),
            })

        path = ([l1, word] if level == "L2" else [l1, parent_l2["word"], word])
        return {
            "ok": True, "word": word, "level": level, "l1": l1,
            "parent_l2": parent_l2, "path": path, "children": children,
            "score": cand["score"], "cutoff": cand["cutoff"],
            "cooccur": cand["cooccur"], "base_freq": freq,
            "trace": trace, "runners_up": ranked[1:5],
        }

    # ?? no branch accepted it ??RUN mine-antonym, don't just name it ?????
    tested = min(8, len(ranked))
    trace.append({
        "skill": "kansei-score-placement", "phase": "no branch accepted",
        "status": "warn",
        "detail": f"Tested \"{word}\" against the top {tested} scoring root(s); each was "
                  f"rejected by a structural rule. Escalating to antonym mining to "
                  f"propose a new bipolar pair.",
        "rejected": rejects,
    })

    return new_root_result(word, original, trace, rejects)


def new_root_result(word, original, trace, rejects=None):
    """Develop the entered word into a usable root branch."""
    groups, stats = build_new_root(word, trace)

    antonym, src = mine_antonym(word)
    if antonym:
        trace.append({
            "skill": "kansei-mine-antonym", "phase": "opposite pole recorded",
            "status": "ok",
            "detail": f"\"{word}\" pairs with \"{antonym}\" ({src}), noted so the axis is "
                      f"defined. Its branch is NOT being built ??only the root you entered "
                      f"is developed. R5 (opposite poles share no node) can only be "
                      f"enforced once that second branch exists.",
        })

    n_nodes = 1 + len(groups) + stats["l3_total"]
    return {"ok": True, "new_root": True, "word": word,
            "original": original if original != word else None,
            "antonym": antonym, "antonym_source": src,
            "groups": groups, "nodes": n_nodes,
            "llm_l2": stats["l2_llm"], "llm_l3": stats["l3_llm"],
            "trace": trace, "rejected": rejects}


# ?? routes ?????????????????????????????????????????????????????????????????
@app.route("/")
def index():
    return send_from_directory(UI_DIR, "kansei_studio.html")


@app.route("/api/health")
def health():
    return jsonify({"ready": CORPUS.ready, "sentences": CORPUS.n_sents,
                    "tokens": len(CORPUS.postings), "branches": len(ONTO.tree)})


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
    # `fn` may be "studies/x.png"; send_from_directory keeps it inside the root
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
        if d.get("components", True):
            import compose_design as CD
            res = CD.pipeline(words, params, last, client, collar=collar,
                              stem=stem, do_mesh=want_mesh, verbose=False)
        else:
            res = SY.pipeline(words, params, last, client, stem=stem,
                              do_mesh=want_mesh, verbose=False)
    except Exception as e:
        return jsonify({"ok": False,
                        "reason": f"{type(e).__name__}: {str(e)[:200]}"}), 500

    def _studies(r):
        return {k: "/generated/studies/" + os.path.basename(v)
                for k, v in (r.get("studies") or {}).items()}

    if not res.get("ok"):
        img = res.get("image")
        return jsonify({"ok": False, "stage": res.get("stage"),
                        "reason": res.get("reason"),
                        "image": ("/generated/" + os.path.basename(img)) if img else None,
                        "studies": _studies(res),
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
        "studies": _studies(res),
        "study_briefs": res.get("study_briefs") or {},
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
                # `params` is the raw aggregate; compose_design runs repair()
                # over it and builds every component study from the REPAIRED
                # values. Passing the raw aggregate graded the mesh against
                # numbers no part of the design ever saw — counter 91.1 mm when
                # the studies were drawn to 77.0 mm — so both the passes and the
                # failures were measured against fiction.
                out["verification"] = verify(
                    scaled_stl if os.path.exists(scaled_stl) else stl, last,
                    spec=(res.get("parameters") or params))
        except Exception as e:
            out["verification_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    return jsonify(out)


def revalidate():
    """kansei-commit step 5: re-run R4/R5/R6/R7/R8/R9 across the WHOLE modified
    ontology, not just the inserted row ??an insert can only be trusted if the
    file it landed in still holds."""
    rows = list(csv.DictReader(
        open(os.path.join(ROOT, "kansei_final_ontology.csv"), encoding="utf-8-sig")))
    tree, l1set = {}, set(ONTO.l1_words)
    for r in rows:
        if r["L1"] and r["L2"]:
            tree.setdefault(r["L1"], {}).setdefault(r["L2"], [])
            if r["L3"] and r["L3"] not in tree[r["L1"]][r["L2"]]:
                tree[r["L1"]][r["L2"]].append(r["L3"])
    v = []
    for l1, br in tree.items():
        nodes = set()
        for l2, kids in br.items():
            nodes.add(l2)
            nodes.update(kids)
            if l2 in l1set:
                v.append(f"R4: L1 word '{l2}' used as L2 under {l1}")
            for k in kids:
                if k in l1set:
                    v.append(f"R4: L1 word '{k}' used as L3 under {l1}/{l2}")
                if not is_groundable(k):
                    v.append(f"R7: '{k}' not groundable ({l1}/{l2})")
                elif not is_kansei_dimension(k):
                    v.append(f"R9: '{k}' not a design dimension ({l1}/{l2})")
                elif not is_compatible(l2, k):
                    v.append(f"R8: '{k}' contradicts parent '{l2}'")
                elif not is_compatible(l1, k):
                    v.append(f"R8: '{k}' contradicts root '{l1}'")
        opp = ONTO.opposite.get(l1)
        if opp and opp in tree:
            onodes = set()
            for l2, kids in tree[opp].items():
                onodes.add(l2)
                onodes.update(kids)
            shared = nodes & onodes
            if shared:
                v.append(f"R5: {l1}/{opp} share {sorted(shared)[:3]}")
    return v


@app.route("/api/commit", methods=["POST"])
def api_commit():
    """kansei-commit -- the only endpoint that mutates project data. Explicit by
    design: a stray search must never append rows to the real ontology."""
    out = commit_placement(request.get_json(silent=True) or {})
    return jsonify(out), out.pop("_status", 200)


def commit_placement(d):
    """The commit itself, callable without an HTTP request.

    Extracted 2026-08-26 so the LangGraph orchestrator can commit a new branch
    directly instead of having to POST to a running server. The route above is
    now a thin wrapper, so there is one implementation rather than two that
    drift -- the same reason acquisition was reduced to one `acquire` module.

    HAZARD, left as it was found: the `images` branch below still writes a
    9-column header, while `kansei_target_images.tsv` is now 28 columns. Passing
    images here would corrupt the table. The orchestrator therefore commits
    ONTOLOGY ROWS ONLY and lets `image_vetting` fill images through its own
    writer -- one writer per table is the rule that keeps the schema honest.
    """
    word, level, l1 = d.get("word"), d.get("level"), d.get("l1")
    if not (word and level and l1):
        return {"ok": False, "reason": "missing_fields", "_status": 400}

    onto_csv = os.path.join(ROOT, "kansei_final_ontology.csv")
    img_tsv = os.path.join(ROOT, "kansei_target_images.tsv")
    import shutil, time
    stamp = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(onto_csv, onto_csv + f".{stamp}.bak")

    new_rows = []
    if level == "L1":
        groups = d.get("groups") or []
        if not groups:
            return {"ok": False, "reason": "L1 insert needs groups", "_status": 400}
        for g in groups:
            for c in g.get("children", []):
                new_rows.append([l1, g["l2"], c["word"], g.get("cooccur", 0),
                                 f"{g.get('score', 0):.2f}", c.get("cooccur", 0),
                                 f"{c.get('score', 0):.2f}"])
        # a root also has to exist on the L1 axis list, or nothing downstream
        # (rebuild, opposite-pair checks, the UI's root picker) knows about it
        l1_csv = os.path.join(ROOT, "kansei_L1_final.csv")
        shutil.copy2(l1_csv, l1_csv + f".{stamp}.bak")
        with open(l1_csv, encoding="utf-8-sig") as f:
            existing = list(csv.DictReader(f))
        if not any(r["Positive"].lower() == l1 or r["Opposite"].lower() == l1
                   for r in existing):
            ant = d.get("antonym") or ""
            with open(l1_csv, "a", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow([
                    len(existing) + 1, l1, ant, d.get("axis", "aesthetic"),
                    CORPUS.freq(l1), CORPUS.freq(ant) if ant else 0,
                    CORPUS.freq(l1) + (CORPUS.freq(ant) if ant else 0)])
    elif level == "L2":
        kids = d.get("children") or []
        if not kids:
            return {"ok": False, "reason": "L2 insert needs children", "_status": 400}
        for c in kids:
            new_rows.append([l1, word, c["word"], d.get("cooccur", 0),
                             f"{d.get('score', 0):.2f}", c.get("cooccur", 0),
                             f"{c.get('score', 0):.2f}"])
    else:
        p = d.get("parent_l2") or {}
        if not p.get("word"):
            return {"ok": False, "reason": "L3 insert needs parent_l2", "_status": 400}
        new_rows.append([l1, p["word"], word, d.get("cooccur", 0),
                         f"{d.get('score', 0):.2f}", p.get("cooccur", 0),
                         f"{p.get('score', 0):.2f}"])

    with open(onto_csv, "a", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows(new_rows)

    imgs = d.get("images") or []
    if imgs:
        exists = os.path.exists(img_tsv)
        with open(img_tsv, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter="\t")
            if not exists:
                w.writerow(["L1", "L2", "L3", "Query", "Image_URL", "Title",
                            "Source", "Confidence", "Phash"])
            for im in imgs:
                w.writerow([im["l1"], im["l2"], im["l3"], im.get("query", ""),
                            im["url"], im.get("title", ""), im.get("source", ""),
                            f"{im.get('confidence', 0):.2f}", im.get("phash", "")])

    violations = revalidate()
    if violations:
        shutil.copy2(onto_csv + f".{stamp}.bak", onto_csv)   # roll back
        return {"ok": False, "reason": "validation_failed",
                "violations": violations[:10], "rolled_back": True}

    ONTO.__init__()
    ONTO.load()
    return {"ok": True, "rows_added": len(new_rows),
            "images_added": len(imgs),
            "backup": os.path.basename(onto_csv + f".{stamp}.bak"),
            "violations": []}


@app.route("/api/place", methods=["POST"])
def api_place():
    w = (request.get_json(silent=True) or {}).get("word", "").strip().lower()
    if not w or not re.fullmatch(r"[a-z][a-z\-]{1,30}", w):
        return jsonify({"ok": False, "reason": "invalid_word"}), 400
    try:
        return jsonify(place(w))
    except Exception as e:
        app.logger.exception("placement failed")
        return jsonify({"ok": False, "reason": "error", "detail": str(e)[:200]}), 500


if __name__ == "__main__":
    ONTO.load()
    CORPUS.build()
    # Loopback stays the DEFAULT: this server has no authentication and the
    # placement endpoints write to the ontology, so it must not become
    # reachable from the network by accident. A container is the one case where
    # loopback is wrong -- 127.0.0.1 inside the namespace is unreachable from
    # the host -- so the Docker image sets KANSEI_HOST=0.0.0.0 explicitly and
    # publishes the port only to the host's loopback. Nothing else should.
    host = os.environ.get("KANSEI_HOST", "127.0.0.1")
    port = int(os.environ.get("KANSEI_PORT", "5000"))
    print(f"\n  Kansei Studio -> http://{'localhost' if host == '0.0.0.0' else host}:{port}\n")
    # threaded=False on purpose: the corpus index is shared mutable state and a
    # request temporarily adds harvested sentences to it. Concurrent requests
    # would compute PMI against each other's temporary evidence.
    app.run(host=host, port=port, debug=False, threaded=False)

