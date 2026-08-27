# Image Pipeline v2 — changes after the 5-path trace

Specification for the next revision of `kansei-image-vetting`. Driven by a
measured trace of the first 5 paths of the `light` branch, not by estimate.

## What the trace showed

```
5 paths · 33 vision calls (V=21  W=12  S=0) · 0 paths filled
```

| Stage | Outcome |
|---|---|
| Rule 2 reachability | ~6 candidates lost to 403 / `text/html` (TikTok, Instagram, TrendHunter) |
| Rule 3 three-quarter view | **~14 of 21 rejected here** — the single largest filter |
| Rule 5a single/dominant | **never ran** — fields were being discarded (bug, now fixed) |
| Gate W | 3 of 3 images that reached it were rejected |
| Agent S | **0 calls** — nothing survived to be rated |

Agent W behaved well: 3/3 agreement on every verdict, sensible intensities, and
correct use of `n/a` for `responsive`. Its rejections were substantively right
(the Dolce Vita shoe genuinely is not `light`). The gate is not broken — it is
simply near-impossible to satisfy when a path carries 3 words.

## Two bugs already fixed

1. **`image_bytes` vs `img_bytes`** — a `NameError` meant Rule 5 (prune) had
   never executed at all. Prune now runs; observed `subject_frac` 0.18–0.79.
2. **Rule 5a fields silently dropped.** `result.update()` copied only three
   fields, so `single_shoe` / `shoe_dominates` / `background_uniform` /
   `has_logo` were requested from the model, returned, and thrown away. Every
   `None` in the trace. **Rule 5a has therefore never gated anything** — the
   single-shoe requirement remains untested.

**Operational note:** changing the VLM prompt does NOT invalidate `cache_vlm`.
Stale entries are served as if current. Archive the cache whenever the prompt
gains or loses a field.

---

## Change 1 — Word gate: ≥2 of 3 (approved)

`sd_score.py`

```
was:  every determinable word confirmed, none denied
now:  at least MIN_CONFIRMED (2) determinable words confirmed
      AND the L1 word must be among them
```

Rationale for the L1 clause: the root defines which branch the image is
illustrating. An image confirming `abundant` + `plush` but denying `light` does
not belong under `light` at all — it is a correct image of the wrong branch.
Without this clause the ≥2 rule would attach it anyway.

A 2-word (L2) path still needs both, since 2 of 2 = the same requirement.

Record on every attached row:
- `words_unconfirmed` — which word fell short, so the shortfall is visible
- `gate_margin` — `n_confirmed / n_determinable`

Rows attached with an unconfirmed word are **still excluded from the scored
set** for that word; they are usable as node imagery, not as evidence about the
unconfirmed word.

## Change 2 — Three-quarter view: graded, small relaxation only

Three-quarter remains **essential** — it is what gives Meshy depth. The boolean
is replaced by a graded answer so a near-miss is not thrown away:

```
view_quality:
  "full"    toe + side profile + top of upper all clearly visible   ACCEPT
  "near"    three-quarter but shallow — top of upper only partly     ACCEPT (flagged)
            visible, or angle close to lateral
  "lateral" pure side view, no depth                                 REJECT
  "other"   top / bottom / front / rear                              REJECT
```

Accept `full` and `near`; record which. `near` images carry
`view_quality="near"` so a later 3D pass can prefer `full` assets, and so the
relaxation's cost is measurable rather than hidden.

**This is the only relaxation permitted on view.** `lateral` stays rejected: a
pure side view cannot yield depth, and a mesh built from one has wrong
proportions — worse than no mesh, since the 6-feature extraction reads real
numbers off it.

## Change 3 — Upstream supply (approved)

The real problem is candidate volume, not rule strictness.

**3a. `FETCH_N` 10 → 20.** Serper bills per query, not per result, so this
doubles the candidate pool at zero extra search cost. Only the survivors of
rules 1–2 cost vision calls.

**3b. Domain blocklist.** Skip before download — these never return a usable
image and cost a request each:
```
tiktok.com  instagram.com  lookaside.instagram.com
cdn.trendhunterstatic.com  pinimg.com (hotlink-protected)
```

**3c. Cross-query re-search — finally consume `MAX_ATTACH_ROUNDS = 5`.**
When all candidates of one query fail, vary the query and retry:

```
round 1   "{L3} {L2} {L1} sneaker"          (current)
round 2   "{L3} {L2} {L1} shoe"
round 3   "{L3} {L1} sneaker"               drop the middle term
round 4   "{L2} {L1} sneaker product photo" drop the leaf, ask for studio framing
round 5   "{L1} sneaker three quarter view" root only, last resort
```

Rounds 4–5 deliberately drop specificity. An image attached on round 4 confirms
fewer words by construction, so `attach_round` is recorded on the row and feeds
the exemplar ranking — round-1 images outrank round-5 images for the same node.

## Expected effect

Fill rate is currently 0/5. Each change lifts the ceiling independently:

| Change | Mechanism |
|---|---|
| ≥2 of 3 gate | admits the 3 images the trace rejected at W |
| `near` view | recovers part of the ~14 rejected at V |
| `FETCH_N=20` | doubles candidates per query |
| blocklist | converts wasted requests into usable ones |
| 5-round re-search | 5 queries per path instead of 1 |

Re-run `ui/trace_run.py` after implementing to measure the new rate. **Do not
start the full sweep until a 20-path trial shows a fill rate worth the spend** —
at 0/5 the sweep would cost real money and produce nothing.

---

## Measured effect — implemented 2026-08-03, re-traced on the same 5 paths

```
5 paths · 12 Serper queries · 319 vision calls (V=148  W=159  S=12) · 4 paths filled
```

**Fill rate 0/5 → 4/5.** Rounds that produced the fills: `{r1: 2, r2: 1, r3: 1}` —
so the re-search ladder (3c) is directly responsible for **half** of them; paths 2
and 4 would still be empty under one query per path. Path 1 (`accommodating`)
exhausted all five rounds and stayed EMPTY.

| Filter | Rejections | Note |
|---|---|---|
| W gate `only_1_of_2_determinable` | 40 | **now the largest filter** — see below |
| Rule 5a `multiple_shoes` | 37 | first time this rule has ever run |
| View (`lateral` / `other`) | 33 | was ~14/21; no longer dominant |
| Blocklist | 26 | requests saved outright (3b) |
| `not_product_photo` | 16 | |
| W gate `root_denied` | 9 | the L1 clause doing its job |

### Three findings the trace contradicts the plan on

**1. `view_quality` collapsed onto `near`.** Of 101 vetted candidates:
`near` 65, `other` 20, `lateral` 15, **`full` 1**. gpt-4o-mini treats `near` as
the safe default, so view went from the largest filter to nearly a pass-through
(33% → 65% pass). All four attached images are `view_quality="near"`. The flag is
recorded as designed, so the cost is measurable — but "a later 3D pass can prefer
`full` assets" has **almost no `full` assets to prefer**. If `full` is meant to be
a real tier, the grade needs anchoring examples in the prompt, or a second
question ("is the top of the upper more than half visible?"), not a 4-way label.

**2. The ≥2 rule does not relax the common case.** `n/a` leaves the denominator,
so a 3-word path with one `n/a` word has 2 determinable and needs
`min(2, 2)` = **both** — no relaxation at all. That case fired 40 times, more than
any other filter. This is faithful to the spec as written (`>= MIN_CONFIRMED`
confirmed), and is left as specified. The knob, if it is ever wanted, is a
*ratio* rule (≥50% of determinable, root included) rather than an absolute count.

**3. Cost per attached image is ~8× the documented estimate.** 319 calls / 4
images = **79.8 vision calls per attached image**, against the ~9–10 in
`scoring_workflow.md`. The reason is structural: 53 candidates reached W (159
calls) and only 4 survived to S. W is no longer the cheap gate — it is the
budget. Scaling the doc's own $10–25 sweep estimate by 8 gives **≈$80–200** and,
at the observed ~2–3 min/path, **30–50 hours** of wall clock for 1,004 paths.

**Recommendation before the sweep:** the doc's 20-path gate should now measure
*cost*, not just fill rate. A cheap lever exists — dropping W and S from 3
instances to 1 cuts ~57 of the 80 calls per image, and `scoring_workflow.md`
already states the inference stays valid with wider intervals.

### The counters were not the finding — the images were

Opening the four attached assets changed the verdict entirely: **1 of 4 is
usable.** The other three are a marketing banner with a headline across it, a
pair worn on someone's feet (the matte then bit holes out of both shoes), and a
shoe on its box in front of palm-tree wallpaper. Agent V returned
`is_product_photo=true, single_shoe=true` for all three.

**A fill rate is not a quality measure.** Nothing in the trace output would ever
have revealed this; only looking at the pixels did.

---

## v2.1 — the fix, implemented 2026-08-03

Cause: V asked **six leading yes/no questions** and gpt-4o-mini agreed with all
of them. The repair is to ask questions that are awkward to answer by reflex.

| # | Change | Kills |
|---|---|---|
| 1 | `single_shoe` (bool) → **`shoe_count` (integer)** | reflex agreement; counting forces a look |
| 2 | new **`has_human`** | worn shots — checked *before* the count, since occlusion, not multiplicity, is the disqualifier |
| 3 | new **`has_overlay`** | marketing banners, watermarks, collage frames |
| 4 | **`SCENE_FRAC = 0.60`** guard in `prune.py` | mask covering the frame = nothing isolated. The box/wallpaper asset measures **0.788** and now dies on the pixels, no model involved |
| 5 | **`VIEW_ACCEPT = ("full",)`** | `near` was 65 of 101 answers — it was the default, not a near-miss tier. Supply is doubled now, so depth is affordable again |

Rule 5a additionally becomes **repair-then-reject**: a multi-shoe frame is
trimmed to its dominant connected component instead of being discarded.

**Measured limit of trimming.** On 8 real pair photos from the reject log,
**7 of 8 form ONE connected component** at every opening kernel from 3×3 to
13×13 — retail pairs touch, and the contact shadow bridges them. Under Layer A
trimming therefore recovers almost nothing; it becomes effective only with
Layer B (`rembg`), where the shadow is not part of the subject mask. The
machinery is kept and gated, not advertised as working.

Verified offline in `scripts/selftest.py` (deterministic, no API calls) and
against the four real trace images (downloads only).

---

## v2.2 — the three-quarter requirement is retired

**Evidence:** the user reports reconstructing the rejected cases in Meshy
successfully; it denoises and infers the missing depth.

Every version to this point required a three-quarter view on one argument —
"a pure side view cannot yield depth, and a mesh built from one has wrong
proportions, worse than no mesh, since the 6-feature extraction reads real
numbers off it". This document states it; v1 enforced it; v2 called it "the only
relaxation permitted"; v2.1 tightened it back to `full` only.

**The argument was entirely downstream-conditional, and the downstream no longer
fails.** It is retired. This was also the most expensive rule in the pipeline —
the largest single filter at every measurement.

| | v2.1 | v2.2 |
|---|---|---|
| gate | `view_quality == "full"` | `structure_clear` **and** `background_clean` |
| view | requirement | recorded + ranked (`full` < `near` < `lateral`) |
| rejected views | `near`, `lateral`, `other` | `other` only |

`other` (top-down, outsole, head-on, heel-on) stays rejected because it shows no
side profile, and the profile is the silhouette mirrored to make the opposite
shoe — the user's stated reason for wanting a single clear subject.

---

## v2.3 — the shoe count stops gating

**Decision:** the count no longer matters. `SINGLE_SHOE_REQUIRED = False`.

| | v2.2 | v2.3 |
|---|---|---|
| `shoe_count == 1` | hard requirement | **recorded only** |
| fused pair in `prune` | `shoes_not_separable` → reject | `Fused = 1` → kept |
| new columns | — | `Fused` |

Two enforcement points existed, and relaxing only the V gate would have left
every fused pair dying in `prune` under a different label. Both changed.

**Why the count was the right thing to drop first.** It was discarding the
largest pool of clean studio imagery in the corpus — 7 of 8 retail pair photos
fuse into one silhouette under Layer A — and it is the least reliable answer V
produces, the single field observed returning a factually wrong value in a trace
(a pair staged one-behind-the-other counted as `1`). Gating on the weakest
available signal costs more than it protects.

**Consequence, stated rather than hidden:** an asset holding two fused shoes
reconstructs as a two-shoe object, so its proportions describe that object and
not a shoe. `Shoe_Count` and `Fused` are on every row precisely so this is
recoverable — a strict single-shoe set is one filter, not another sweep.

### What still rejects

`has_human` (occlusion — no crop or denoiser recovers hidden geometry),
`has_overlay`, `structure_clear`, `background_clean`, `view == other`, and the
`SCENE_FRAC` guard. The framing rules are untouched: Meshy infers depth and can
denoise, but it cannot infer scale from a badly framed subject.

**Structural change:** the V gate is now `v_verdict()`, a pure function over the
model's raw answer — no network, no key, no image. `selftest.py` drives it
through every failure mode, including the three images v2 wrongly attached. Both
of this pipeline's silent failures (`img_bytes`, the dropped rule-5a fields) were
pure-logic faults that no run would report and no test could reach; that class is
now closed.

### Net effect on supply

Relative to v2.1, this **loosens** the pipeline substantially — view was
rejecting ~35% of vetted candidates outright and `near` alone accounted for 65 of
101 answers — while **tightening** it on the axes that produced the bad
attachments (human, overlay, structure, background). The v2 measurements cannot
be extrapolated across this change; the 5-path trace needs re-running before any
sweep decision.

## Not changed

- Rule 1 global URL uniqueness
- Rule 4 perceptual-hash uniqueness
- Rule 5a single dominant shoe (still untested — the fix above enables it)
- Agent S blinding, and the wrong-pole hard reject
- `n/a` words excluded from the gate denominator
- Display-time inheritance for nodes that still end up empty
