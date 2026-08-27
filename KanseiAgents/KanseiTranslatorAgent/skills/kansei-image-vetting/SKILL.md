---
name: kansei-image-vetting
description: Adjudicate candidate shoe images per ontology path and fill kansei_target_images.tsv. Drives the per-path search round by round (the searching itself belongs to the Trend agent's market-intel-target-search) and applies 5-rule vetting: URL dedup, reachability, VLM view+product check, perceptual-hash dedup, path scoring. Use this for all image coverage across the ontology.
---

# Kansei Image Vetting (per-path image adjudication)

**Agent:** [Kansei Translator](../../kansei_translator_agent.md)
**Bundled script:** `scripts/image_vetting.py`, with its own working caches
`cache_vlm/` (vetting verdicts), `cache_sd/` (path scores) and `assets/`
(pruned PNGs). Run `python scripts/image_vetting.py [N] [--start=K]` from here.
**Renamed 2026-08-18** from `kansei-target-image-search` / `target_search.py`:
the name advertised a search this skill does not perform. The search lives in
`TrendMarketIntelligenceAgent/skills/market-intel-target-search/`.
**Acquisition:** `TrendMarketIntelligenceAgent/skills/market-intel-target-search/scripts/acquire.py` — this skill never fetches; it asks for a round and judges what comes back.

## What it does

The opportunistic counterpart (harvesting whatever images happened to sit near a kansei word in the review corpus) was removed on 2026-08-18 — it fed a table nothing read. What remains is the DELIBERATE route: a targeted image search per ontology path, so every one of the 1,004 (L1,L2,L3) paths gets its own candidate images, even ones the review corpus never illustrated. Built directly in response to user-found quality problems in an earlier version — the method below is the corrected one; each "Problem found → Rule" pair is kept because it explains WHY the rule exists, which matters if this skill is ever re-implemented.

**Query template:** `"{L3} {L2} {L1} sneaker"` — most specific word first, root kansei axis last, via [Serper.dev](https://serper.dev) image search (`google.serper.dev/images`).

## Four rules, each enforced because a real failure was found without it

| # | Rule | Problem found | Enforcement |
|---|---|---|---|
| 1 | Global URL uniqueness | The same image (identical URL) was attached to multiple different ontology nodes | `used_images` set, seeded from any existing output on resume, checked before any candidate is even downloaded |
| 2 | Reachability | Candidate images returned 403/404 or weren't images at all, but were being persisted anyway | Every candidate is actually downloaded with browser-like headers (`DOWNLOAD_HEADERS`) before being trusted; non-200, non-`image/*`, or `< 2000` bytes are dropped |
| 3 | View + authenticity (VLM) | Candidates included diagrams, screenshots, multi-shoe collages, and non-3/4-view shots | One vision-model call per candidate (gpt-4o-mini) answers on the actual pixels: a real physical shoe as the main subject, **how many shoes**, **any human body part**, **any text/graphic overlay**, and the camera angle graded `full`/`near`/`lateral`/`other`. Only `full` is accepted (v2.1 — see below). |
| 4 | Perceptual (visual) uniqueness | The SAME photo re-hosted at a DIFFERENT url (resized/re-cropped/different CDN) passed rule 1's exact-URL check and was accepted twice | `imagehash.phash` (64-bit) computed for every accepted image; a candidate within `PHASH_THRESHOLD=6` Hamming distance of any previously accepted image is rejected regardless of URL. Catches re-hosted copies of the same photo — does NOT catch a genuinely different photo (different angle) of the same physical shoe model, which would need product-identity matching (out of scope). |
| 5 | Single-subject pruning (for 3D) | Accepted images still included pairs, lineups, and shoes occupying a fraction of a wider scene. Image-to-3D reads proportions off the framing, so a badly framed input yields a mesh with **wrong measurements** — worse than no mesh, because the 6-feature extraction treats those numbers as real | Same VLM call now also returns `single_shoe`, `shoe_dominates`, `background_uniform`, `has_logo`. Reject unless exactly one shoe dominates the frame; then `prune.py` crops to the subject bounding box + 6% margin, mattes a uniform background to white, pads to square and resizes to 1024×1024. The Meshy-ready PNG is written to `assets/<sha1(url)>.png`. A prune failure (`no_subject_found`, `subject_too_small`) rejects the candidate. |

## Method

1. For each ontology row not yet at `TARGET_PER_PATH` validated images, ask `acquire.search_round()` for `FETCH_N` (**20** since v2) candidates. That module caches each query under `TrendMarketIntelligenceAgent/skills/market-intel-target-search/cache_serper/` — the search cache belongs to the agent that pays for the search.
2. Pre-filter by rule 1 and the **domain blocklist** (cheap, no network call) before spending anything on the survivors.
3. Vet survivors in parallel (`ThreadPoolExecutor`, 8 workers — download + VLM call is I/O-bound, this is a ~3-4x wall-clock win over serial) via rules 2 and 3. Each candidate's full vet result (reachable, is_product_photo, view_quality, single/dominant/background/logo, confidence, phash) caches to `cache_vlm/<sha1(url)>.json`, so re-running costs nothing for already-vetted candidates.
4. Walk the vetted survivors in score order, applying rule 4 sequentially (order-dependent — can't be cached per-URL like rules 2/3, since whether an image is "new" depends on everything already accepted this run), until `TARGET_PER_PATH` is reached or candidates are exhausted.
5. If the path is still empty, **vary the query and go again** — up to `MAX_ATTACH_ROUNDS` (5) rounds, see below.
6. Append accepted rows to `kansei_target_images.tsv`, flush immediately (crash-safe/resumable). Schema changes trigger a one-time `ensure_schema()` rewrite (with a timestamped `.bak`) rather than appending wide rows under a narrow header.

## The re-search ladder (v2)

The measured failure of v1 was **candidate volume, not rule strictness**: 5 paths,
33 vision calls, 0 filled. One query per path gave the rules nothing to work with.

| round | query | gives up |
|---|---|---|
| 1 | `{L3} {L2} {L1} sneaker` | — |
| 2 | `{L3} {L2} {L1} shoe` | — |
| 3 | `{L3} {L1} sneaker` | the middle term |
| 4 | `{L2} {L1} sneaker product photo` | the leaf; asks for studio framing |
| 5 | `{L1} sneaker three quarter view` | everything but the root |

Rounds 4–5 drop specificity deliberately, so an image attached there confirms
fewer words **by construction**. `Attach_Round` is therefore recorded on the row
and must feed exemplar ranking — a round-1 image outranks a round-5 image for the
same node. Rounds only run while the path is still empty, so a path that fills on
round 1 costs exactly one query.

## v2.1 — what the first v2 trace's *images* showed

v2 lifted the fill rate 0/5 → 4/5, but **only 1 of the 4 attached images was
usable**. Inspecting the actual assets is what found it; the counters said 80%.
The three bad ones were a marketing banner with a headline across it, a pair
worn on someone's feet (the matte then ate holes out of both shoes), and a shoe
on its box in front of palm-tree wallpaper. All three had `is_product_photo=true`
and `single_shoe=true` from Agent V.

The cause was the *shape of the questions*. V asked six leading yes/no questions
and the model agreed with all of them. v2.1 asks things that are awkward to
agree with by reflex:

| was | now |
|---|---|
| "is there exactly ONE shoe?" (bool) | **"how many shoes?" (integer)** — counting resists reflex agreement |
| — | **"is any part of a person visible?"** — kills worn shots |
| — | **"is there text/graphics on top of the photo?"** — kills banners |
| accept `full` + `near` | **accept `full` only** — `near` was 65 of 101 answers, i.e. the default *(superseded in v2.2, below)* |

Plus a geometric guard that needs no model at all: if the subject mask covers
more than `SCENE_FRAC` (0.60) of the frame, nothing was isolated — the border
colour was not a background. The shoe-on-a-box asset measured **0.788** and is
now rejected on the pixels alone.

**Order matters:** `has_human` is checked *before* the shoe count. A worn pair
fails for OCCLUSION, not for being two shoes — no crop recovers geometry hidden
behind a sock.

## v2.3 — the shoe count stops gating

`SINGLE_SHOE_REQUIRED = False`. The count is still asked for, still recorded on
every row, and still drives trimming — it just cannot reject a candidate.

Two measurements drove it:

- **It was rejecting the best imagery in the corpus.** 7 of 8 retail pair photos
  are a single fused silhouette under Layer A, so `multiple_shoes` plus
  `shoes_not_separable` between them discarded the largest pool of clean studio
  shots available.
- **The count is the least reliable answer V gives.** It is the one field
  observed to be factually wrong in a trace — a pair staged one-behind-the-other
  came back as `1`. Gating on the weakest signal costs more than it protects.

**Two enforcement points had to change, not one.** Relaxing only the V gate would
have left every fused pair dying in `prune` under `shoes_not_separable`, which is
why that rejection became the `Fused` flag instead.

**The honest consequence:** an asset holding two fused shoes reconstructs as a
two-shoe object, so its *proportions* describe that object rather than a shoe.
Nothing is silently lost — `Shoe_Count` and `Fused` sit on every row, so a strict
single-shoe set is one filter away without re-running anything.

### The one exception: a lineup is not a pair

`shoe_count > MAX_SHOE_COUNT` (4) **still rejects**, independently of the
relaxation. Found in review: `hydrophobic/clean` attached a rank of **five**
shoes receding into the distance, each at a different scale and angle. The flags
recorded it correctly (`Shoe_Count=5`, `Fused=1`) but nothing acted on them,
because the cap had been gated behind `SINGLE_SHOE_REQUIRED`.

The relaxation was asked for so that retail **pairs** would stop being discarded.
A pair, or a pair plus a spare, has one dominant subject. A product range does
not — there is nothing to trim to, and the proportions such an asset yields
describe a row of shoes rather than a shoe. The two cases were conflated by one
flag; they are now separate.

### Refetching a path

Deleting a row does **not** free the path for a genuine refetch: rule 1 seeds
`used_images` from the committed TSV, so removing the row also frees the bad URL,
and the rejected image is usually still the top search hit. `kansei_image_exclusions.txt`
(project root) is the permanent ban list — one URL per line, `#` for comments —
loaded into `used_images` before any search runs.

### Trimming, and its measured limit

Rule 5a is now repair-then-reject: a multi-shoe frame is trimmed to its dominant
connected component rather than discarded. **Under Layer A this recovers almost
nothing** — measured on 8 real pair photos from the reject log, 7 of 8 form a
single connected component at every opening kernel from 3×3 to 13×13, because
retail pairs touch and the contact shadow bridges them. `expect_shoes >= 2`
therefore usually ends at `shoes_not_separable`. The code is kept because it is
correct and activates the moment Layer B (`pip install rembg onnxruntime`,
`PRUNE_ALPHA=1`) supplies an alpha mask in which the shadow is not subject.

## v2.2 — the view rule is dropped, on downstream evidence

Every version up to here required a three-quarter view, on a single argument:
a side view carries too little depth, so the mesh would come out with wrong
proportions, and the 6-feature extraction would read those wrong numbers as real.

**That argument is now superseded.** The user has reconstructed exactly these
cases in Meshy successfully — it denoises and infers the missing depth. A rule
whose entire justification is a downstream failure has to yield once the
downstream stops failing, and the cost of keeping it was severe: view was the
largest single filter in the whole pipeline.

The gate moves off the camera angle and onto what governs the reconstruction:

| gate | why |
|---|---|
| `structure_clear` | whole shoe in frame, in focus, evenly lit, outline/sole/upper each legible |
| `background_clean` | plain backdrop — previously recorded but never enforced |
| `has_human` false | occlusion, the one thing no crop and no denoiser recovers |
| `has_overlay` false | headlines and watermarks are baked into the surface detail |
| view in `full`/`near`/`lateral` | only `other` (top-down, outsole, head-on, heel-on) is rejected — it shows no side profile at all |
| ~~`shoe_count == 1`~~ | **relaxed in v2.3 — see below** |

`view_rank` (`full` < `near` < `lateral`) is still recorded, so exemplar ranking
prefers a three-quarter shot where one exists. Preference, not requirement.

**The V gate is now `v_verdict()`, a pure function** with no network, no API key
and no image — the whole accept/reject chain over the model's raw answer.
`scripts/selftest.py` drives it through every failure mode including the three
images v2 wrongly attached. This logic had failed silently twice; it is now
checkable for free.

## Cache hygiene — the trap that cost a whole trace

`cache_vlm` is keyed by URL alone. **Changing `VLM_PROMPT` does not invalidate it**;
stale entries are served as if current. Archive the folder whenever the prompt
gains or loses a field — `cache_vlm_v1_2field/` and `cache_vlm_v2_boolview/` are
the two archives so far. `cache_sd` no longer has this problem: `GATE_VERSION` is
part of its key, so bumping that constant retires the cache automatically.
The acquirer's `cache_serper` records the `num` it was fetched with, so raising `FETCH_N` re-fetches
under-sized entries instead of silently capping the pool at the old value.

## Run

`python scripts/image_vetting.py [N] [--start=K]` from this skill's directory. Needs `SERPER_API_KEY` and `OPENAI_API_KEY` (reads the shared `crawler/.env` if not in the environment). A legacy-row migration runs automatically on first use after a schema change (e.g. adding the `Phash` column) — re-downloads only the rows missing the new field, once.

## Rule 5 in detail — preparing assets for Meshy image-to-3D

**Why it is a rejection rule, not a best-effort cleanup.** The 6 design features are
read as *proportions* off the reconstructed mesh. If the input framing is wrong the mesh
is wrong to scale, and a confidently wrong number is more damaging than a missing one —
the mesh agent has no way to know it was handed a bad reconstruction.

**Two layers.**

- **Layer A (default, no extra dependencies).** Pillow + numpy. Estimates the subject
  mask by difference from the modal border colour, crops to its bounding box, mattes to
  white, pads to square. Works well on studio product shots — which rules 3 and 4 already
  select for.
- **Layer B (optional).** `pip install rembg onnxruntime` (~180 MB U2-Net download), then
  set `PRUNE_ALPHA=1`. True segmentation; strictly better on textured or cluttered
  backgrounds.

**When the background is not uniform, the image is cropped but NOT matted.** A threshold
matte on a textured background eats parts of the shoe, and a shoe with a bite taken out
of it reconstructs as a shoe with a bite taken out of it. The VLM's `background_uniform`
answer decides this — we never claim to remove a background we cannot actually separate.

**Brand logos are detected, not removed.** `has_logo` is recorded so those assets can be
filtered or hand-cleaned. Removal needs inpainting, and a clumsy inpaint leaves artefacts
that a mesh faithfully reproduces as surface detail. The project brief asks for logo
removal; this is the honest partial state — flagged, not done.

Verified on a real candidate: `subject_frac 0.74` → 1024×1024 PNG.

**Downstream:** `assets/*.png` are the inputs for Meshy image-to-3D. That step is not yet
wired — the API key comes later.

## Known limitation

Catches re-hosted duplicates of the same photo, not genuinely different photos of the same physical shoe (different angle/lighting) — that would require product-identity matching, which was explicitly out of scope when this skill was built.
