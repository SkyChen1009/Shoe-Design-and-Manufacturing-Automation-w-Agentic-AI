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
import sys
import re
import json
import time
import hashlib
import requests
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor

# Every location comes from runtime/paths.py; importing it also puts every
# agent folder on sys.path.
_r = os.path.dirname(os.path.abspath(__file__))
while not os.path.exists(os.path.join(_r, ".kansei_root")):
    _r = os.path.dirname(_r)
sys.path.insert(0, os.path.join(_r, "runtime"))
import paths as P  # noqa: E402

ROOT_DIR = P.ROOT
AGENT_DIR = P.TREND
ENV_DIR = P.ENV_DIR                                         # .env is shared: SERPER + MESHY
CACHE_SERPER = P.CACHE_SERPER
os.makedirs(CACHE_SERPER, exist_ok=True)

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
    # Paths are (root, L2) since 2026-10-22, and the vetting rule requires the
    # L2 word to be visible, so every round keeps BOTH words: a round that
    # dropped the L2 would return images that cannot pass.
    "{L2} {L1} sneaker",                     # the path as written
    "{L2} {L1} shoe",                        # 'shoe' reaches retail catalogues
    "{L2} {L1} sneaker product photo",       # ask for studio framing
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

    Templates are collapsed on whitespace and duplicates are dropped, so a
    query is never searched twice.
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


# ── model lines ────────────────────────────────────────────────────────
# ONE SHOE MODEL PER ROOT (admin, 2026-10-28). `retro sneaker` returns a page of
# Air Jordans -- in sneaker retail "Retro" means a re-release -- and the retro
# paths had ended up with Air Jordan 5 Retro (chic) and Jordan 7 Retro
# (colorful). A model line is read from the result's TITLE, so a second shoe of
# a line already on the root is skipped before it is downloaded or judged:
# it costs nothing. Family level on purpose: every Jordan is one line.
MODEL_LINES = (
    ("jordan", r"\b(air )?jordan\b|\baj ?\d{1,2}\b"),
    ("air max", r"\bair ?max\b"),
    ("air force 1", r"\b(air )?force ?1\b|\baf ?1\b"),
    ("dunk", r"\bdunk\b"),
    ("cortez", r"\bcortez\b"),
    ("blazer", r"\bblazer\b"),
    ("huarache", r"\bhuarache\b"),
    ("samba", r"\bsamba\b"),
    ("gazelle", r"\bgazelle\b"),
    ("stan smith", r"\bstan smith\b"),
    ("superstar", r"\bsuperstar\b"),
    ("campus", r"\badidas\b.*\bcampus\b|\bcampus 00s\b"),
    ("forum", r"\badidas\b.*\bforum\b"),
    ("ultraboost", r"\bultra ?boost\b"),
    ("chuck taylor", r"\bchuck taylor\b|\bchuck 70\b|\ball[ -]?star\b"),
    ("old skool", r"\bold skool\b"),
    ("sk8-hi", r"\bsk8[ -]?hi\b"),
    ("club c", r"\bclub c\b"),
    ("classic leather", r"\bclassic leather\b"),
    ("new balance", r"\bnew balance\b|\bnb ?\d{3,4}\b|\b574\b"),   # "574 Junior" (2026-12-18)
    ("gel-lyte", r"\bgel[ -]?lyte\b"),
    ("mexico 66", r"\bmexico 66\b"),
    ("puma suede", r"\bpuma\b.*\bsuede\b|\bsuede classic\b.*\bpuma\b"),
    ("speedcat", r"\bspeedcat\b"),
    ("palermo", r"\bpalermo\b"),
    ("yeezy", r"\byeezy\b"),
    # 2026-12-18: each of these filled a retro reference-set group (L4: add a
    # model when one floods a root)
    ("terminator", r"\bterminator\b"),
    ("b.elite", r"\bb ?elite\b"),
    ("top ten", r"\btop ten\b"),
    ("rag & bone retro runner", r"\brag (and )?bone\b.*\bretro runner\b"),
)
# Words a model NAME carries without describing the look ("Air Jordan 4 Retro",
# "Reebok Classic Leather"): in a title with a model line they are not evidence
# that the shoe shows the style.
RELEASE_WORDS = ("retro", "classic", "og", "original", "vintage")


def model_line(title):
    """The known model line a result's title names, or ''."""
    t = " " + re.sub(r"[^a-z0-9]+", " ", (title or "").lower()) + " "
    for name, pat in MODEL_LINES:
        if re.search(pat, t):
            return name
    return ""


# ── sneakers only ──────────────────────────────────────────────────────
# The project designs SNEAKERS. On 2026-10-28 retro's poll set 2 searched
# "retro ... shoe" and took platform loafers with a block heel and a Mary Jane
# heel. A title that names another kind of shoe is skipped before download,
# like a repeated model line: it costs nothing.
NOT_SNEAKER = re.compile(
    r"\b(high[ -]?heels?|block heels?|kitten heels?|heels|heeled|pumps?|stilettos?|mary ?janes?|loafers?|"
    r"oxfords?|derby|brogues?|mules?|clogs?|wedges?|slingbacks?|sandals?|"
    r"flip[ -]?flops?|slides?|ballet flats?|boots?|booties)\b")


def not_sneaker(title):
    """The other kind of shoe a result's title names, or ''."""
    m = NOT_SNEAKER.search((title or "").lower())
    return m.group(0) if m else ""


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


def search_round(row, round_n, ring=None, api_key=None, want=None, queries=None):
    """ONE round of the ladder. Returns (query, [candidate_meta]) -- NO download.

    Separated from fetch_batch so the caller can decide, after vetting, whether
    the next round is worth paying for. That laziness is the contract.

    `queries` replaces the template ladder, for an agent that has written its
    own (the Lead agent writes them from a user's poll answers).
    """
    queries = list(queries) if queries else build_queries(row)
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
