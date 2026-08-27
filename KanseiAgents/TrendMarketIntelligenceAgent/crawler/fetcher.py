"""
Fetch layer: source registry + polite HTTP + disk cache.
Each fetched page is cached under crawler/cache/ so re-runs are free and resumable.
Blocked sources (403/503) are recorded but never fabricated.
"""
import os
import re
import time
import json
import hashlib
import requests
from urllib.parse import urljoin

CACHE_DIR = os.path.join(os.path.dirname(__file__), "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

# Source registry. 'seeds' are listing pages; 'link_pat' selects review/product URLs
# to follow one hop. Verified reachable 2026-07-06 unless marked blocked.
SOURCES = {
    "runrepeat": {
        "seeds": [
            "https://runrepeat.com/catalog/sneakers",
            "https://runrepeat.com/catalog/running-shoes",
            "https://runrepeat.com/catalog/walking-shoes",
            "https://runrepeat.com/catalog/training-shoes",
            "https://runrepeat.com/catalog/basketball-shoes",
            "https://runrepeat.com/catalog/tennis-shoes",
            "https://runrepeat.com/guides/best-sneakers",
            "https://runrepeat.com/guides/best-running-shoes",
            "https://runrepeat.com/guides/best-retro-sneakers",
            "https://runrepeat.com/guides/best-mens-sneakers",
        ],
        "link_pat": r"^https://runrepeat\.com/[a-z0-9\-]+$",
        "kind": "expert_review",
    },
    "weartesters": {
        "seeds": [
            "https://weartesters.com/reviews/",
            "https://weartesters.com/category/casual/",
        ],
        "link_pat": r"^https://weartesters\.com/[a-z0-9\-]+-review/?$",
        "kind": "expert_review",
    },
    "zappos": {
        "seeds": [
            "https://www.zappos.com/sneakers",
            "https://www.zappos.com/running-shoes",
            "https://www.zappos.com/walking-shoes",
            "https://www.zappos.com/basketball-shoes",
            "https://www.zappos.com/tennis-shoes",
            "https://www.zappos.com/mens-sneakers-athletic-sneakers",
            "https://www.zappos.com/womens-sneakers-athletic-sneakers",
        ],
        "link_pat": r"^https://www\.zappos\.com/p/[^ ]+/product/\d+",
        "kind": "retailer_reviews",
    },
    "nicekicks": {
        "seeds": [
            "https://www.nicekicks.com/",
            "https://www.nicekicks.com/category/kicks/",
        ],
        "link_pat": r"^https://www\.nicekicks\.com/[a-z0-9\-]+/$",
        "kind": "editorial",
    },
    "solereview": {
        "seeds": [
            "https://www.solereview.com/",
            "https://www.solereview.com/best-running-shoes/",
        ],
        "link_pat": r"^https://www\.solereview\.com/[a-z0-9\-]+-review/?$",
        "kind": "expert_review",
    },
    "gearjunkie": {
        "seeds": [
            "https://gearjunkie.com/footwear",
            "https://gearjunkie.com/footwear/shoes",
        ],
        "link_pat": r"^https://gearjunkie\.com/footwear/[a-z0-9\-]+$",
        "kind": "editorial",
    },
    "doctorsofrunning": {
        "seeds": [
            "https://www.doctorsofrunning.com/",
        ],
        "link_pat": r"^https://www\.doctorsofrunning\.com/\d{4}/\d{2}/[a-z0-9\-]+\.html$",
        "kind": "expert_review",
    },
    "believeintherun": {
        "seeds": [
            "https://believeintherun.com/shoe-reviews/",
        ],
        "link_pat": r"^https://believeintherun\.com/shoe-reviews/[a-z0-9\-]+/$",
        "kind": "expert_review",
    },
    # ---- aesthetic-axis sources (style/design vocabulary) ----
    "runrepeat_guides": {
        "seeds": [
            "https://runrepeat.com/guides",
        ],
        "link_pat": r"^https://runrepeat\.com/guides/[a-z0-9\-]+$",
        "kind": "aesthetic_guide",
    },
    "esquire": {
        "seeds": [
            "https://www.esquire.com/style/mens-fashion/",
            "https://www.esquire.com/style/mens-fashion/g3357/best-sneaker-brands/",
        ],
        "link_pat": r"^https://www\.esquire\.com/style/mens-fashion/g\d+/[a-z0-9\-]+/$",
        "kind": "aesthetic_guide",
    },
    # ---- known blocked as of 2026-07-06 (kept for transparency / future creds) ----
    "footlocker":  {"seeds": ["https://www.footlocker.com/category/mens/shoes.html"], "link_pat": r"x^", "kind": "retailer", "blocked": True},
    "sneakernews": {"seeds": ["https://sneakernews.com/"], "link_pat": r"x^", "kind": "editorial", "blocked": True},
    "amazon":      {"seeds": ["https://www.amazon.com/s?k=running+sneakers"], "link_pat": r"x^", "kind": "retailer_reviews", "blocked": True},
    "shoemall":    {"seeds": ["https://www.shoemall.com/womens/sneakers/"], "link_pat": r"x^", "kind": "retailer", "blocked": True},
}


def _cache_path(url):
    h = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    return os.path.join(CACHE_DIR, h + ".html")


# axis mapping: which source-kinds belong to which kansei axis
KIND_TO_AXIS = {
    "expert_review": "performance",
    "retailer_reviews": "performance",
    "editorial": "performance",
    "aesthetic_guide": "aesthetic",
}


def build_cache_axis_index():
    """
    Reconstruct {cache_path -> (source, kind, axis)} for every cached page,
    without re-fetching. For each active source we expand its seeds using the
    already-cached seed HTML, then map each URL's cache file to that source.
    A file that maps to multiple sources keeps its first assignment.
    """
    index = {}
    for name, cfg in SOURCES.items():
        if cfg.get("blocked"):
            continue
        kind = cfg["kind"]
        axis = KIND_TO_AXIS.get(kind, "performance")
        urls = list(cfg["seeds"])
        for seed in cfg["seeds"]:
            cp = _cache_path(seed)
            if os.path.exists(cp):
                html = open(cp, "r", encoding="utf-8", errors="ignore").read()
                for u in discover_links(html, seed, cfg["link_pat"]):
                    urls.append(u)
        for u in urls:
            cp = _cache_path(u)
            if os.path.exists(cp) and cp not in index:
                index[cp] = (name, kind, axis)
    return index


def fetch(url, min_delay=1.5, timeout=25, force=False):
    """Return (status, text). Uses cache unless force. Returns ('cache',text) on hit."""
    cp = _cache_path(url)
    if os.path.exists(cp) and not force:
        with open(cp, "r", encoding="utf-8", errors="ignore") as f:
            return ("cache", f.read())
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout)
        time.sleep(min_delay)
        if r.status_code == 200 and len(r.text) > 500:
            with open(cp, "w", encoding="utf-8", errors="ignore") as f:
                f.write(r.text)
            return (r.status_code, r.text)
        return (r.status_code, r.text)
    except Exception as e:
        return (f"ERR:{type(e).__name__}", "")


def discover_links(html, base_url, link_pat):
    """Extract same-site links matching link_pat (one-hop crawl)."""
    pat = re.compile(link_pat)
    urls = set()
    for m in re.finditer(r'href=["\']([^"\']+)["\']', html):
        u = urljoin(base_url, m.group(1)).split("#")[0].split("?")[0]
        if pat.match(u):
            urls.add(u)
    return sorted(urls)


if __name__ == "__main__":
    # smoke test: fetch each active seed, report status + discovered links
    report = {}
    for name, cfg in SOURCES.items():
        if cfg.get("blocked"):
            report[name] = "SKIP (blocked)"
            continue
        seed = cfg["seeds"][0]
        status, html = fetch(seed)
        links = discover_links(html, seed, cfg["link_pat"]) if html else []
        report[name] = f"{status} links_found={len(links)}"
    print(json.dumps(report, indent=2, ensure_ascii=False))
