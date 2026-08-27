"""
Trend & Market Intelligence — image acquisition. THE ONLY MODULE THAT FETCHES.

Everything in this file touches the network; nothing in it makes a judgement
about whether an image is any good. That is the whole point of the split:

    Trend Intelligence   ACQUIRES bytes           (this module)
    Kansei Translator    ADJUDICATES bytes        (vet, prune, score, attach)

Before this split, the Translator's vetting module did both, so the Translator owned a Serper
key, a download loop and a blocklist. The two agents could not be reasoned about
or run independently, and `ui/server.py` had grown its own second copy of the
crawl.

WHAT LIVES HERE AND WHY

  * the query ladder      -- constructing a search IS acquisition
  * the domain blocklist  -- it exists to avoid wasted REQUESTS, nothing more.
                             It is not a quality judgement: a TikTok URL is
                             skipped because it returns 403, not because the
                             picture would be bad
  * reachability          -- 403 / non-image / <2 KB are transport failures
  * the Serper cache      -- raw search responses

WHAT DELIBERATELY DOES NOT LIVE HERE

  * global URL uniqueness -- depends on the committed dataset, which this agent
                             does not own and must not read. The caller passes
                             `exclude` instead
  * the vision gate, perceptual hashing, prune, word/axis scoring -- all
    judgements, all Translator-side

LAZINESS IS PART OF THE CONTRACT. `search_round` and `fetch_batch` are separate
calls on purpose. A measured trace filled 3 of 5 paths on round 1, so an eager
"run all 5 rounds and download everything" service would multiply the search
spend roughly fivefold for no gain. The caller drives the rounds and asks for
candidates in batches; this module never decides how many rounds are worth it.
"""
import os
import re
import json
import time
import hashlib
import requests
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)


def kansei_root(start=SCRIPT_DIR):
    """The shared data root, found by walking up to the `.kansei_root` marker.

    Each agent owns a top-level folder under that root, so nothing here depends
    on how deeply a skill happens to sit -- moving a skill cannot break it.
    """
    d = start
    while not os.path.exists(os.path.join(d, ".kansei_root")):
        parent = os.path.dirname(d)
        if parent == d:
            raise RuntimeError(f"no .kansei_root marker above {start}")
        d = parent
    return d


ROOT_DIR = kansei_root()                                    # KanseiAgents/
AGENT_DIR = os.path.dirname(os.path.dirname(SKILL_DIR))     # TrendMarketIntelligenceAgent/
CRAWLER_DIR = os.path.join(AGENT_DIR, "crawler")            # this agent's fetcher + page cache
ENV_DIR = ROOT_DIR                                          # .env is shared: SERPER + MESHY
CACHE_SERPER = os.path.join(SKILL_DIR, "cache_serper")      # moved from the
os.makedirs(CACHE_SERPER, exist_ok=True)                    # Translator's skill

SERPER_URL = "https://google.serper.dev/images"
FETCH_N = 20          # Serper bills per QUERY, not per result, so a wide pool
                      # costs nothing at the search API. Only the survivors of
                      # reachability ever cost the caller a vision call.
REQUEST_DELAY = 0.3   # pacing between live (non-cached) Serper calls
MAX_RETRIES = 3
FETCH_WORKERS = 8     # parallel downloads; I/O-bound, ~3-4x wall-clock win

# Hosts that never yield a usable image -- hotlink-protected or HTML-only. Each
# costs one failed request to discover, so they are skipped before download.
# Measured: 35 of ~200 rejections in a 5-path trace.
DOMAIN_BLOCKLIST = (
    "tiktok.com",
    "instagram.com",              # covers lookaside.instagram.com
    "cdn.trendhunterstatic.com",
    "pinimg.com",                 # hotlink-protected
    "reddit.com",                 # blocks page requests; its IMAGES reach us via
    "redd.it",                    # scoped search and are photography-forum posts,
                                  # not product imagery -- see the SKILL doc
)

# The re-search ladder. Rounds 4-5 deliberately drop specificity, so an image
# found there confirms fewer words BY CONSTRUCTION -- which is why the caller
# records the round on the attached row and ranks round 1 above round 5.
QUERY_ROUNDS = (
    "{L3} {L2} {L1} sneaker",                # most specific chain
    "{L3} {L2} {L1} shoe",                   # 'shoe' reaches retail catalogues
    "{L3} {L1} sneaker",                     # drop the middle term
    "{L2} {L1} sneaker product photo",       # drop the leaf, ask for studio framing
    "{L1} sneaker three quarter view",       # root only, last resort
)
MAX_ROUNDS = len(QUERY_ROUNDS)

DOWNLOAD_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
    # deliberately does NOT request avif/apng: the caller's vision model cannot
    # read them, so asking for formats it cannot use just burns candidates on
    # "unsupported_format" rejects before they reach the real checks
    "Accept": "image/webp,image/png,image/jpeg,image/*;q=0.8,*/*;q=0.5",
}
MIN_IMAGE_BYTES = 2000  # drop tracking pixels / broken placeholder icons


# ── env / keys ─────────────────────────────────────────────────────────
# This module is the only one that reads the shared `.env` at the data root.
# The Translator asks it for the OpenAI key too rather than growing its own
# reader -- reading a file is not fetching, and one loader beats two that drift.
# The file sits at the root, not inside this agent, because the Visual Design
# agent needs MESHY_API_KEY from it and must not have to reach into a sibling.

def load_keys(name, env_fallback_file=".env"):
    """Every ACTIVE value for `name`, in file order.

    Serper keys run out. The intended workflow is: comment out the exhausted key
    with a leading `#` and paste the replacement below it, so the file keeps a
    visible history. Commented lines are ignored, so a crossed-out key is
    genuinely retired. Multiple active keys are tried top to bottom.
    """
    keys, seen = [], set()
    env_key = os.environ.get(name)
    if env_key:
        keys.append(env_key)
        seen.add(env_key)
    env_path = os.path.join(ENV_DIR, env_fallback_file)
    if os.path.exists(env_path):
        with open(env_path, encoding="utf-8") as f:
            for line in f:
                if line.lstrip().startswith("#"):
                    continue                      # retired key -- skip
                m = re.match(rf"^\s*{name}\s*=\s*(.+?)\s*$", line)
                if m:
                    v = m.group(1).strip('"').strip("'")
                    if v and v not in seen:
                        keys.append(v)
                        seen.add(v)
    return keys


def load_key(name, env_fallback_file=".env"):
    ks = load_keys(name, env_fallback_file)
    return ks[0] if ks else None


class KeyRing:
    """Holds the active Serper keys and advances past exhausted ones."""

    def __init__(self, keys):
        self.keys = list(keys)
        self.i = 0

    @property
    def current(self):
        return self.keys[self.i] if self.i < len(self.keys) else None

    def retire_current(self, why=""):
        if self.i < len(self.keys):
            tail = self.keys[self.i][-4:]
            self.i += 1
            nxt = (f"switching to key {self.i + 1}/{len(self.keys)}"
                   if self.current else "NO KEYS LEFT")
            print(f"  ! serper key ...{tail} exhausted ({why}); {nxt}")
        return self.current


# ── session ────────────────────────────────────────────────────────────
# Owned here so callers never need to import requests. That is what makes the
# "no network in skills/kansei-*" invariant checkable by grep.
_session = None


def session():
    global _session
    if _session is None:
        _session = requests.Session()
    return _session


def _hash(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


# ── query construction ─────────────────────────────────────────────────

def build_queries(row, max_rounds=MAX_ROUNDS):
    """The re-search ladder for one path, most specific first.

    Templates are collapsed on whitespace so a path with no L3 does not emit a
    double space, and duplicates are dropped: with an empty L3, rounds 1 and 3
    render identically and spending a round on a query already searched buys
    nothing.
    """
    seen, out = set(), []
    for tpl in QUERY_ROUNDS[:max_rounds]:
        q = " ".join(tpl.format(L1=row.get("L1", ""), L2=row.get("L2", ""),
                                L3=row.get("L3", "")).split())
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def build_query(row):
    """Round-1 query, for callers that want a single shot."""
    qs = build_queries(row)
    return qs[0] if qs else ""


def is_blocked(url):
    host = (urlparse(url).netloc or "").lower()
    return any(host == d or host.endswith("." + d) for d in DOMAIN_BLOCKLIST)


# ── tier 2 search ──────────────────────────────────────────────────────

def serper_search(query, api_key, sess=None, ring=None, num=None):
    """Cached image search. The cache records the `num` it was fetched WITH:
    entries predating FETCH_N=20 would otherwise silently cap the pool at the
    old value for every already-searched query. An under-sized entry is
    re-fetched live and overwritten."""
    sess = sess or session()
    num = num or FETCH_N
    path = os.path.join(CACHE_SERPER, f"{_hash(query)}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cached = json.load(f)
        if cached.get("_requested_num", 10) >= num:
            return cached.get("images", []), True

    payload = {"q": query, "num": num}
    headers = {"X-API-KEY": api_key, "Content-Type": "application/json"}
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = sess.post(SERPER_URL, headers=headers, json=payload, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                data["_requested_num"] = num
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f)
                return data.get("images", []), False
            if resp.status_code in (402, 429) and ring is not None:
                # quota, not rate-limit: burning retries on a dead key wastes
                # wall clock -- move to the next key and retry now
                body = resp.text[:120].lower()
                if resp.status_code == 402 or "quota" in body or "credit" in body:
                    nk = ring.retire_current(f"HTTP {resp.status_code}")
                    if nk is None:
                        raise RuntimeError("all_serper_keys_exhausted")
                    headers["X-API-KEY"] = nk
                    continue
            if resp.status_code == 429:
                time.sleep(2 * attempt)
                last_err = f"429 rate_limited (attempt {attempt})"
                continue
            last_err = f"http_{resp.status_code}: {resp.text[:200]}"
            break
        except requests.RequestException as e:
            last_err = f"request_error: {e}"
            time.sleep(1 * attempt)
    raise RuntimeError(last_err)


def search_round(row, round_n, ring=None, api_key=None, want=None):
    """ONE round of the ladder. Returns (query, [candidate_meta]) -- NO download.

    Separated from fetch_batch so the caller can decide, after vetting, whether
    the next round is worth paying for. That laziness is the contract.
    """
    queries = build_queries(row)
    if round_n < 1 or round_n > len(queries):
        return None, []
    query = queries[round_n - 1]
    key = api_key or (ring.current if ring else load_key("SERPER_API_KEY"))
    if not key:
        raise RuntimeError("SERPER_API_KEY not found in environment or crawler/.env")
    images, from_cache = serper_search(query, key, session(), ring, want)
    if not from_cache:
        time.sleep(REQUEST_DELAY)
    metas = []
    for img in images:
        url = img.get("imageUrl", "")
        if url:
            metas.append({"url": url, "title": img.get("title", ""),
                          "source": img.get("source", ""), "round": round_n,
                          "query": query})
    return query, metas


# ── reachability + download ────────────────────────────────────────────

def fetch(url, timeout=12):
    """Download one image. Raises on any transport failure."""
    r = session().get(url, headers=DOWNLOAD_HEADERS, timeout=timeout)
    r.raise_for_status()
    ctype = r.headers.get("content-type", "").split(";")[0].strip()
    if not ctype.startswith("image/"):
        raise ValueError(f"not_image_content_type:{ctype or 'missing'}")
    if len(r.content) < MIN_IMAGE_BYTES:
        raise ValueError(f"too_small:{len(r.content)}b")
    return r.content, ctype


def fetch_batch(metas, limit=None, exclude=(), on_skip=None):
    """Download up to `limit` candidates, in parallel, returning BYTES.

    Returning bytes rather than URLs is what makes the split real. If this
    returned URLs the caller would have to download in order to vet, and
    fetching would land right back on the adjudication side.

    `exclude` is supplied by the caller (global URL uniqueness lives with the
    dataset, not here). `on_skip(url, reason)` reports pre-download drops so the
    caller can log them without this module knowing what a reject log is.
    """
    queued = []
    for m in metas:
        if limit is not None and len(queued) >= limit:
            break
        url = m["url"]
        if url in exclude:
            if on_skip:
                on_skip(url, "duplicate_image")
            continue
        if is_blocked(url):
            if on_skip:
                on_skip(url, "blocked_domain")
            continue
        queued.append(m)

    def _one(m):
        try:
            data, mime = fetch(m["url"])
            return dict(m, bytes=data, mime=mime, reachable=True)
        except Exception as e:
            return dict(m, bytes=None, mime=None, reachable=False,
                        reason=f"unreachable: {e}")

    if not queued:
        return []
    with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
        return list(pool.map(_one, queued))


def keyring():
    """A KeyRing over every active Serper key, for a whole run."""
    return KeyRing(load_keys("SERPER_API_KEY"))


# ── tier 0: per-source native search (text) ────────────────────────────
# Moved here from ui/server.py, which had grown a second, private copy of the
# tier-0 crawl. Two implementations of "search each source and harvest
# sentences" drift, and only one of them was ever reviewed.

TIER0_SOURCES = [
    ("RunRepeat",        "https://runrepeat.com/search?query={word}"),
    ("RunRepeat /guides", "https://runrepeat.com/guides?q={word}"),
    ("Zappos",           "https://www.zappos.com/{word}"),
    ("GearJunkie",       "https://gearjunkie.com/?s={word}"),
    ("WearTesters",      "https://weartesters.com/?s={word}"),
    ("Solereview",       "https://www.solereview.com/?s={word}"),
    ("DoctorsOfRunning", "https://www.doctorsofrunning.com/search?q={word}"),
    ("BelieveInTheRun",  "https://believeintherun.com/?s={word}"),
    ("Esquire",          "https://www.esquire.com/search/?q={word}+sneaker"),
    ("NiceKicks",        "https://www.nicekicks.com/?s={word}"),
]

# A site's search page echoes the query back at you -- "no results for X",
# "search results for X", the search box value. Harvesting those counts the
# site's own chrome as evidence the word is used about shoes, which is how a
# nonsense string comes back with a handful of "sentences".
_CHROME = ("no results", "search results", "results for", "did you mean",
           "showing results", "0 results", "nothing found", "no posts",
           "try again", "search for", "sorry", "404", "page not found")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def cache_axis_index():
    """Re-export of `crawler.fetcher.build_cache_axis_index`.

    It reads the local page cache and explicitly does NOT re-fetch, so it is
    corpus I/O rather than acquisition. It is routed through here anyway: the
    boundary rule is "one sanctioned door", and a Translator-side skill importing
    `fetcher` directly would couple it to a module that can fetch, which is
    exactly the coupling this split removes.
    """
    import sys as _sys
    if CRAWLER_DIR not in _sys.path:
        _sys.path.insert(0, CRAWLER_DIR)
    from fetcher import build_cache_axis_index
    return build_cache_axis_index()


def tier0_sentences(word, budget=6, timeout=8):
    """Tier 0 native search + sentence extraction for ONE word.

    Returns `(sentences, trace)`. A source that 403s or times out is SKIPPED and
    never retried -- the agent moves forward through tiers, not backward.
    """
    from bs4 import BeautifulSoup
    hdr = dict(DOWNLOAD_HEADERS)
    hdr["Accept"] = "text/html,application/xhtml+xml"
    word_re = re.compile(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])")
    sess, sentences, trace = session(), [], []
    for name, tpl in TIER0_SOURCES[:budget]:
        url = tpl.format(word=word)
        try:
            r = sess.get(url, headers=hdr, timeout=timeout)
            if r.status_code != 200:
                trace.append({"source": name, "status": f"HTTP {r.status_code}",
                              "sentences": 0})
                continue
            soup = BeautifulSoup(r.text, "lxml")
            for t in soup(["script", "style", "nav", "header", "footer", "noscript",
                           "svg", "form", "input", "button", "aside"]):
                t.decompose()
            text = re.sub(r"\s+", " ", soup.get_text(" ").lower())
            hits = [s for s in _SENT_SPLIT.split(text)
                    if len(s) > 45 and word_re.search(s)
                    and not any(c in s for c in _CHROME)]
            sentences += hits
            trace.append({"source": name, "status": "200", "sentences": len(hits)})
        except Exception as e:
            trace.append({"source": name, "status": type(e).__name__, "sentences": 0})
    return sentences, trace
