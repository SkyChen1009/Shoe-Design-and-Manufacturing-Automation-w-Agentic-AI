"""
Orchestrator: crawl active sources, count exact L1 frequencies, accumulate
co-occurrence, collect images, and emit all data artifacts.

Usage:
    python run_crawl.py --max-per-source 60      # pilot
    python run_crawl.py --max-per-source 300     # full

Outputs (in D:\\KE engine):
    kansei_pairs_ranked.csv      - 20 pairs ranked by real total frequency
    kansei_l1_frequency.csv      - per-word, per-source frequency breakdown
    kansei_ontology_l1_l2_l3.csv - 31-node tree per L1 word (1240 rows target)
    kansei_images.csv            - image URLs tagged by kansei word + source
    crawl_manifest.json          - run metadata: pages, sources, blocked, totals
"""
import os
import re
import sys
import csv
import json
import argparse
from collections import Counter, defaultdict

# The target vocabulary and the text analysis belong to the Kansei Translator:
# this agent acquires pages, it does not define what the words mean. They are
# imported across the boundary rather than copied.
_ONTOLOGY = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "KanseiTranslatorAgent", "ontology")
if _ONTOLOGY not in sys.path:
    sys.path.insert(0, _ONTOLOGY)

from fetcher import SOURCES, fetch, discover_links
from analyze import (html_to_text, count_l1, cooccurrence,
                     cooccurrence_open, merge_cooccurrence, corpus_units)
from lexicon import PAIRS, L1_WORDS

# Shared data root: walk up to the `.kansei_root` marker, so this file does not
# care how deeply its agent folder nests it.
OUT_DIR = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(OUT_DIR, ".kansei_root")):
    _p = os.path.dirname(OUT_DIR)
    if _p == OUT_DIR:
        raise RuntimeError("no .kansei_root marker above " + __file__)
    OUT_DIR = _p
IMG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.I)
IMG_ALT_RE = re.compile(r'<img[^>]*alt=["\']([^"\']*)["\'][^>]*src=["\']([^"\']+)["\']', re.I)


def collect_images(html, doc_counts):
    """
    Tag images on a page with the kansei words that appear on that page.
    Only keep plausible product images (jpg/png/webp), skip icons/sprites.
    Returns list of (img_url, alt, tags).
    """
    rows = []
    words_on_page = [w for w, n in doc_counts.items() if n > 0]
    if not words_on_page:
        return rows
    seen = set()
    for m in IMG_ALT_RE.finditer(html):
        alt, src = m.group(1), m.group(2)
        if not re.search(r"\.(jpg|jpeg|png|webp)", src, re.I):
            continue
        if re.search(r"(sprite|icon|logo|avatar|pixel|1x1)", src, re.I):
            continue
        if src in seen:
            continue
        seen.add(src)
        rows.append((src, alt.strip()[:120], ",".join(words_on_page)))
    return rows


def crawl(max_per_source, adj_vocab):
    total_freq = Counter()
    per_source_freq = defaultdict(Counter)      # source -> Counter(word->n)
    global_co = defaultdict(Counter)            # closed 40-word co-occurrence
    open_co = defaultdict(Counter)              # open-vocab co-occurrence for ontology
    image_rows = []
    corpus = {"sentences": 0, "kansei_sentences": 0}  # 12,400 target accounting
    per_source_units = defaultdict(lambda: {"sentences": 0, "kansei_sentences": 0})
    manifest = {"sources": {}, "blocked": [], "pages_ok": 0, "pages_fail": 0}

    for name, cfg in SOURCES.items():
        if cfg.get("blocked"):
            manifest["blocked"].append(name)
            continue
        pages_done = 0
        urls = list(cfg["seeds"])
        visited = set()

        # expand seeds -> review/product links
        for seed in cfg["seeds"]:
            status, html = fetch(seed)
            if isinstance(status, int) and status == 200 or status == "cache":
                for u in discover_links(html, seed, cfg["link_pat"]):
                    if u not in urls:
                        urls.append(u)

        for url in urls:
            if pages_done >= max_per_source:
                break
            if url in visited:
                continue
            visited.add(url)
            status, html = fetch(url)
            ok = (status == "cache") or (isinstance(status, int) and status == 200)
            if not ok or not html:
                manifest["pages_fail"] += 1
                continue
            text = html_to_text(html)
            n_sent, n_kansei = corpus_units(text)
            corpus["sentences"] += n_sent
            corpus["kansei_sentences"] += n_kansei
            per_source_units[name]["sentences"] += n_sent
            per_source_units[name]["kansei_sentences"] += n_kansei
            doc_counts = count_l1(text)
            if not doc_counts:
                # still counts as a fetched page, just no kansei hits
                manifest["pages_ok"] += 1
                pages_done += 1
                continue
            total_freq.update(doc_counts)
            per_source_freq[name].update(doc_counts)
            merge_cooccurrence(global_co, cooccurrence(text))
            merge_cooccurrence(open_co, cooccurrence_open(text, adj_vocab))
            image_rows.extend(collect_images(html, doc_counts))
            manifest["pages_ok"] += 1
            pages_done += 1

        manifest["sources"][name] = {
            "kind": cfg["kind"],
            "pages": pages_done,
            "hits": sum(per_source_freq[name].values()),
            "sentences": per_source_units[name]["sentences"],
            "kansei_sentences": per_source_units[name]["kansei_sentences"],
        }
        print(f"[{name}] pages={pages_done} hits={sum(per_source_freq[name].values())} "
              f"kansei_units={per_source_units[name]['kansei_sentences']}")

    manifest["corpus"] = corpus
    return total_freq, per_source_freq, global_co, open_co, image_rows, manifest


def write_ranked_pairs(total_freq):
    rows = []
    for pos, neg, cn in PAIRS:
        fp = total_freq.get(pos.lower(), 0)
        fn = total_freq.get(neg.lower(), 0)
        rows.append([pos, neg, cn, fp, fn, fp + fn])
    rows.sort(key=lambda r: r[5], reverse=True)
    path = os.path.join(OUT_DIR, "kansei_pairs_ranked.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Positive", "Opposite", "CN_Meaning",
                    "Freq_Positive", "Freq_Opposite", "Freq_Total"])
        for i, r in enumerate(rows, 1):
            w.writerow([i] + r)
    return path, rows


def write_l1_frequency(per_source_freq, total_freq):
    path = os.path.join(OUT_DIR, "kansei_l1_frequency.csv")
    sources = [s for s in per_source_freq.keys()]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["L1_Word"] + sources + ["Total"])
        for word in L1_WORDS:
            row = [word] + [per_source_freq[s].get(word, 0) for s in sources]
            row.append(total_freq.get(word, 0))
            w.writerow(row)
    return path


def build_ontology(open_co):
    """
    Open-vocabulary ontology. For each of the 40 L1 words:
      - L2 = top-5 co-occurring DISTINCT adjectives (not the L1 itself)
      - L3 = for each L2, top-5 co-occurring adjectives, excluding all
              ancestors AND all siblings/L3 already used in THIS branch,
              so the branch has 1 + 5 + 25 = 31 distinct nodes.
    Yields rows: [L1, L2, L3, L1_L2_cooc, L2_L3_cooc]
    """
    rows = []
    for l1 in L1_WORDS:
        used = {l1}
        l2_list = [w for w, _ in open_co[l1].most_common() if w not in used][:5]
        for w in l2_list:
            used.add(w)
        for l2 in l2_list:
            l1l2 = open_co[l1][l2]
            l3_list = []
            for w, _ in open_co[l2].most_common():
                if w in used:
                    continue
                l3_list.append(w)
                used.add(w)
                if len(l3_list) == 5:
                    break
            if not l3_list:
                rows.append([l1, l2, "", l1l2, 0])
            for l3 in l3_list:
                rows.append([l1, l2, l3, l1l2, open_co[l2][l3]])
    return rows


def write_ontology(rows):
    path = os.path.join(OUT_DIR, "kansei_ontology_l1_l2_l3.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["L1", "L2", "L3", "L1_L2_cooccur", "L2_L3_cooccur"])
        w.writerows(rows)
    return path


def write_relevance_stats(open_co, total_freq):
    """
    Relevance-ranked hierarchical words. For each L1->child edge, report both raw
    co-occurrence AND a relevance score = cooccur / sqrt(freq_child), which
    down-weights globally frequent words so 'most relevant' means 'distinctively
    associated', not just 'common'. This is the statistic the user asked for.
    """
    from lexicon import L1_WORDS
    # base frequency of any word across all anchors (proxy corpus frequency)
    base = Counter()
    for anchor, ctr in open_co.items():
        for w, n in ctr.items():
            base[w] += n
    path = os.path.join(OUT_DIR, "kansei_relevance_ranked.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["L1", "Level", "Word", "Cooccur", "Relevance_Score", "Rank_in_L1"])
        for l1 in L1_WORDS:
            ranked = []
            for word, n in open_co[l1].items():
                if word == l1:
                    continue
                rel = n / (base[word] ** 0.5) if base[word] else 0.0
                ranked.append((word, n, rel))
            ranked.sort(key=lambda x: x[2], reverse=True)
            for i, (word, n, rel) in enumerate(ranked[:10], 1):
                w.writerow([l1, "L2", word, n, f"{rel:.3f}", i])
    return path


def write_images(image_rows):
    path = os.path.join(OUT_DIR, "kansei_images.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Image_URL", "Alt_Text", "Kansei_Tags"])
        seen = set()
        for src, alt, tags in image_rows:
            if src in seen:
                continue
            seen.add(src)
            w.writerow([src, alt, tags])
    return path, len(seen if 'seen' in dir() else [])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-per-source", type=int, default=60)
    args = ap.parse_args()

    # discover open adjective vocabulary from whatever is already cached
    from adjectives import build as build_adjectives
    adj_map, adj_path, nfiles = build_adjectives()
    adj_vocab = set(adj_map.keys())
    print(f"adjective vocab: {len(adj_vocab)} words from {nfiles} cached pages")

    print(f"=== Crawl start (max {args.max_per_source}/source) ===")
    (total_freq, per_source_freq, global_co, open_co,
     image_rows, manifest) = crawl(args.max_per_source, adj_vocab)

    p1, ranked = write_ranked_pairs(total_freq)
    p2 = write_l1_frequency(per_source_freq, total_freq)
    onto_rows = build_ontology(open_co)
    p3 = write_ontology(onto_rows)
    p4 = os.path.join(OUT_DIR, "kansei_images.csv")
    write_images(image_rows)
    p5 = write_relevance_stats(open_co, total_freq)

    manifest["total_kansei_hits"] = sum(total_freq.values())
    manifest["ontology_rows"] = len(onto_rows)
    manifest["images"] = len(set(r[0] for r in image_rows))
    with open(os.path.join(OUT_DIR, "crawl_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    print("\n=== TOP 20 PAIRS BY REAL FREQUENCY ===")
    for i, r in enumerate(ranked, 1):
        print(f"{i:2}. {r[0]:12}/{r[1]:12} total={r[5]:5}  (+{r[3]} / -{r[4]})")
    print(f"\nfiles: {p1}\n       {p2}\n       {p3}\n       {p4}\n       {p5}")
    print(f"pages_ok={manifest['pages_ok']} hits={manifest['total_kansei_hits']} "
          f"images={manifest['images']} ontology_rows={manifest['ontology_rows']}")
    c = manifest["corpus"]
    target = 12400
    print(f"\n=== CORPUS / 12,400 TARGET ===")
    print(f"total sentences (>=4w) : {c['sentences']:,}")
    print(f"kansei descriptions    : {c['kansei_sentences']:,}  "
          f"({100*c['kansei_sentences']/target:.0f}% of 12,400)")
    print("TARGET MET" if c['kansei_sentences'] >= target
          else f"need {target - c['kansei_sentences']:,} more kansei descriptions")


if __name__ == "__main__":
    main()
