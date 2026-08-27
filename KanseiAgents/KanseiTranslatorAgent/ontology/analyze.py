"""
Analysis layer: extract clean text, count exact L1 frequencies, and build
sentence-window co-occurrence for L1->L2->L3 expansion.
All numbers come from real crawled text. No fabricated counts.
"""
import re
import warnings
from collections import Counter, defaultdict
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
from lexicon import all_surface_forms, VARIANTS, PAIRS

SURFACE = all_surface_forms()            # {surface_form: canonical}
# multi-word forms need phrase matching; single words use token matching
MULTIWORD = {f: c for f, c in SURFACE.items() if " " in f or "-" in f}
SINGLEWORD = {f: c for f, c in SURFACE.items() if f not in MULTIWORD}

TOKEN_RE = re.compile(r"[a-z][a-z\-]+")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def html_to_text(html):
    """Strip nav/script/style, return readable body text."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript", "svg"]):
        tag.decompose()
    text = soup.get_text(" ")
    text = re.sub(r"\s+", " ", text)
    return text.lower()


def count_l1(text):
    """Exact occurrence count per canonical L1 word in one document."""
    counts = Counter()
    # multiword phrases first
    for phrase, canon in MULTIWORD.items():
        n = text.count(phrase)
        if n:
            counts[canon] += n
    # single tokens
    toks = TOKEN_RE.findall(text)
    for t in toks:
        c = SINGLEWORD.get(t)
        if c:
            counts[c] += 1
    return counts


def cooccurrence(text, window="sentence"):
    """
    Return dict[canon_word] -> Counter of co-occurring canon words within the
    same sentence. Used to derive L2/L3 children by frequency (closed 40-word set).
    """
    co = defaultdict(Counter)
    sents = SENT_SPLIT.split(text)
    for s in sents:
        present = set()
        for phrase, canon in MULTIWORD.items():
            if phrase in s:
                present.add(canon)
        for t in TOKEN_RE.findall(s):
            c = SINGLEWORD.get(t)
            if c:
                present.add(c)
        for a in present:
            for b in present:
                if a != b:
                    co[a][b] += 1
    return co


def cooccurrence_open(text, adj_vocab):
    """
    Co-occurrence where the ANCHOR is a kansei L1 word but the CO-TERMS can be
    any discovered adjective in adj_vocab. This lets L2/L3 expand into distinct
    real consumer words instead of recycling the 40 seeds.
    Returns dict[l1_canon] -> Counter(adjective -> n) and also adjective->adjective.
    """
    co = defaultdict(Counter)
    sents = SENT_SPLIT.split(text)
    for s in sents:
        # kansei anchors present (canonical)
        anchors = set()
        for phrase, canon in MULTIWORD.items():
            if phrase in s:
                anchors.add(canon)
        toks = TOKEN_RE.findall(s)
        for t in toks:
            c = SINGLEWORD.get(t)
            if c:
                anchors.add(c)
        # adjectives present in this sentence (open vocab, includes anchors' forms)
        adjs = set(t for t in toks if t in adj_vocab)
        # anchor -> adjective
        for a in anchors:
            for b in adjs:
                if a != b:
                    co[a][b] += 1
        # adjective -> adjective (for L2->L3 where L2 may be a discovered word)
        adj_list = list(adjs)
        for i in range(len(adj_list)):
            for j in range(len(adj_list)):
                if i != j:
                    co[adj_list[i]][adj_list[j]] += 1
    return co


def merge_cooccurrence(target, src):
    for a, ctr in src.items():
        target[a].update(ctr)


def corpus_units(text):
    """
    Count text units in one document toward the 12,400 'descriptions' target.
    Returns (n_sentences, n_kansei_sentences). A kansei sentence is a discrete
    'description' that carries at least one kansei word - the unit that feeds
    the statistics.
    """
    n_sent = 0
    n_kansei = 0
    for s in SENT_SPLIT.split(text):
        if len(s.split()) < 4:
            continue
        n_sent += 1
        toks = set(TOKEN_RE.findall(s))
        if (toks & set(SINGLEWORD)) or any(m in s for m in MULTIWORD):
            n_kansei += 1
    return n_sent, n_kansei


if __name__ == "__main__":
    sample = ("This sneaker is very comfortable and lightweight. "
              "The clean, minimalist design looks premium and sleek. "
              "It feels comfortable yet the sole is a bit stiff.")
    c = count_l1(sample)
    print("counts:", dict(c))
    co = cooccurrence(sample)
    print("comfortable co-occurs with:", dict(co["comfortable"]))
