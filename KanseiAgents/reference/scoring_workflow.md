# Image Scoring Workflow — fetch → vet → inspect → rate → attach

The end-to-end path from "an ontology node has no image" to "this image is
attached to this node with a calibrated score and a valid confidence interval".

Ordering principle throughout: **cheap gates first, expensive judgement last.**
Every stage can reject, and a rejection at stage N saves every call at N+1.

---

## Agent roster

Four distinct agents. They are separated by JOB, not by seed — asking one call
to do two jobs lets the answers anchor each other.

| Agent | Job | Instances | Call cost | Cached by |
|---|---|---|---|---|
| **V — Vetter** | rules 1–5: product / 3-quarter / single shoe / dominant / background / logo | 1 | per *candidate* | URL |
| **W — Word inspector** | flat yes/no/na per path word | **3** | per *surviving candidate* | (image, path, agent) |
| **S — SD rater** | 7-point score on the L1 axis only | **3** | per *gated* candidate | (image, path, agent) |
| **E — Expert** | both, human | 1–2 per image on 20% | — | — |

### Why 3 for W and S

One call is noisy; the third call is where the return flattens. Going 1→3 kills
single-call variance (a stray parse, one bad sample); 3→7 buys very little
because the raters are **correlated** — same model, same prompt, so their errors
are not independent. Treat the ensemble as **one instrument with a noise
estimate**, never as three respondents.

The ensemble is an *efficiency* gain, not a correctness requirement: better
predictions → tighter PPI intervals for the same gold set. Drop to 1 to halve
cost; the inference stays valid, the intervals just widen.

### Why S never sees the L2/L3 words

Agent S is shown **only** the bipolar axis (`light ↔ heavy`) and the image. If it
also saw `bulky, exposed` it would rate the axis to match the words it was just
told, which is the thing the score is supposed to independently check. Blinding
S is what keeps the wrong-pole test meaningful.

---

## Phase 1 — Fetch and vet (Agent V)

1. `serper_search("{L3} {L2} {L1} sneaker")` → `FETCH_N=20` candidates, cached.
   Serper bills per *query*, not per result, so the pool doubled at zero search cost.
2. Rule 1: drop any URL already attached anywhere (no call). Rule 3b: drop
   blocklisted hosts (TikTok, Instagram, TrendHunter, pinimg) — they return 403
   or `text/html`, never a usable image, and each costs a request to find out.
3. Rule 2: download with browser headers; drop non-200 / non-image / <2 KB.
4. Rule 3+5a (**Agent V**): real product photo, **graded** view, no human
   present, no text/graphic overlay, shoe dominates the frame.

   **`shoe_count` is recorded, not enforced** (v2.3). It was discarding the
   largest pool of clean studio imagery — 7 of 8 retail pairs fuse into one
   silhouette — and it is the least reliable field V returns. `Shoe_Count` and
   `Fused` ride on every row so a strict single-shoe set stays one filter away.

   ```
   view_quality  full     toe + side + top of upper all clear      ACCEPT (preferred)
                 near     three-quarter but shallow                ACCEPT
                 lateral  pure side profile                        ACCEPT (v2.2)
                 other    top / bottom / front / rear              REJECT
   ```

   **The view rule was dropped as a gate in v2.2, on downstream evidence.** It
   existed on one argument: a side view gives too little depth, so the mesh
   would have wrong proportions. The user has since reconstructed exactly these
   cases in Meshy successfully — it denoises and infers the missing depth. An
   upstream rule justified entirely by a downstream failure has to yield when
   the downstream stops failing.

   `view_rank` (`full` < `near` < `lateral`) is recorded so exemplar ranking can
   still prefer a three-quarter shot where one exists. `other` stays rejected:
   a top-down or outsole shot shows no side profile, and the profile is the
   silhouette that gets mirrored to produce the opposite shoe.

   **What replaced it** is what actually governs the reconstruction:

   - `structure_clear` — the WHOLE shoe in frame, in focus, evenly lit, with
     outline, sole and upper each legible. Rejects motion blur, deep shadow,
     extreme detail crops, and shoes cut by the frame edge.
   - `background_clean` — plain studio backdrop or simple gradient. This was
     previously recorded but only used to decide whether to matte; it is now a
     gate, because a busy background is what the shoe-on-a-box asset had.

   **Ask counts, not confirmations.** `single_shoe` was a leading yes/no and
   came back `true` for a pair worn on someone's feet. It is now
   `shoe_count: <integer>`. `has_human` and `has_overlay` were added for the two
   failure modes that slipped through as "product photos": worn shots and
   marketing banners. `has_human` is checked **before** the count — a worn pair
   is disqualified by occlusion, and no crop recovers geometry hidden behind a
   sock.
5. Rule 4: perceptual-hash uniqueness against everything already attached.
6. Rule 5b–d: `prune.py` → **scene guard**, trim to the dominant component,
   crop to subject, matte uniform background, square 1024×1024 →
   `assets/<sha1>.png`.

   The **scene guard** needs no model: if the subject mask covers more than
   `SCENE_FRAC = 0.60` of the frame, the border colour was never a background
   and nothing has been isolated — cropping would return the whole photograph
   with a margin. The v2 trace's shoe-on-a-box-against-wallpaper asset measures
   0.788 and is rejected on the pixels alone.

   **Trimming** (rule 5a as repair rather than rejection): a multi-shoe frame is
   cropped to its dominant connected component. Measured on 8 real pair photos,
   7 of 8 are a single component at every kernel from 3×3 to 13×13 — retail
   pairs touch and the contact shadow bridges them — so under Layer A this
   recovers little. It activates properly under Layer B (`rembg`).

   When the shoes will not separate the frame is **kept and flagged `Fused`**
   (v2.3), not rejected. That flag is the only record that the asset's
   proportions describe two shoes rather than one, so it must survive into any
   geometry step.

**Everything downstream scores the PRUNED asset, not the raw download** — the
rating must describe the image the user will actually be shown.

## Phase 2 — Flat word inspection (Agent W ×3)

Each word of the path judged **independently**: `yes` / `no` / `n/a`.
No attempt to verify the L1→L2→L3 relationship — R4–R9 already guarantee the
tree at build time; the image only has to match the words.

Aggregate by **majority vote per word** (3 raters, ties → `n/a`, the
conservative answer). Record the vote split as `word_agreement`.

**Gate (`sd_score.gate_decision`, the single source of truth — the trace calls
it too):** at least `MIN_CONFIRMED = 2` *determinable* words confirmed, **and the
L1 root not denied**.

`n/a` words leave the denominator — requiring a word no photograph can settle
makes the re-search loop non-terminating. A 2-word L2 path therefore still needs
both (`min(2, n_determinable)` = 2 of 2); the relaxation only bites at L3.

**Why the root clause.** The root defines which branch the image illustrates. An
image confirming `abundant` + `plush` but denying `light` is a correct image of
the *wrong branch* — without this clause the ≥2 rule would happily attach it.

**Why relaxed at all.** Under the old "all determinable confirmed" rule a
measured 5-path trace attached nothing: 3 of 3 images reaching W were rejected,
each on one word. Three independent judgements about one photograph is a
near-impossible conjunction.

**What is relaxed is the attachment, not the evidence.** Every row records
`Words_Unconfirmed` and `Gate_Margin` (`n_confirmed / n_determinable`). Those
(image, word) pairs stay **out of the scored set** — the row is node imagery,
never a measurement of a word the image failed to show.

Fail here → **skip Phase 3 entirely** and move to the next candidate.

## Phase 3 — SD rating (Agent S ×3, blinded)

7-point, −3…+3, on the L1 bipolar axis only.

- **Point estimate:** median of 3 (robust to one outlier; mean would let a
  single −3 drag a +2/+2 consensus).
- **Dispersion:** report the range as MODEL uncertainty. It is *not* perceptual
  variance across people, and must never be reported as such.
- **Wrong-pole reject:** the L1 word is always the positive end, so a median
  ≤ −1 means the photo shows the opposite of what it was retrieved for. This is
  the only check in the entire pipeline that can actively *disprove* a match
  rather than merely fail to confirm it.

## Phase 4 — Attach, or go back

```
candidate passes Phase 2 gate AND Phase 3 wrong-pole check
    → ATTACH. TARGET_PER_PATH = 1, so the path is done.

candidate fails
    → next candidate from the same query        (walk within one round)

all 20 exhausted
    → re-query with a varied template            (round += 1)
         r2  "{L3} {L2} {L1} shoe"
         r3  "{L3} {L1} sneaker"                 drop the middle term
         r4  "{L2} {L1} sneaker product photo"   drop the leaf, ask for studio
         r5  "{L1} sneaker three quarter view"   root only, last resort
    → up to MAX_ATTACH_ROUNDS = 5 rounds, stopping the moment the path fills

budget exhausted
    → leave the path EMPTY; the UI inherits an image from the L2 subtree at
      display time (never a false attachment)
```

`Attach_Round` is written on every row. Rounds 4–5 drop specificity on purpose,
so an image found there confirms fewer words **by construction** — the round must
feed exemplar ranking, with round-1 images outranking round-5 images for the same
node. A path that fills on round 1 never pays for rounds 2–5.

## Phase 5 — Expert annotation (Agent E, the 20%)

`make_expert_sheet.py` emits a stratified 20% sample:

- **deep** subset — a few axes at ~40 images each, enough for a stable ICC
- **thin** spot-audit across the remaining axes, enough to catch a broken axis
- **~30% of the sample double-rated** by two annotators

The double-rated slice is not optional: with one rater per image, human–human
agreement is uncomputable, and without it a VLM–human correlation of 0.68 cannot
be judged good or bad.

## Phase 6 — Combine (the part that is easy to get wrong)

**Never average an expert score with a VLM score for the same image.** Doing so
destroys the gold set: PPI needs untouched human labels to estimate the model's
bias, and a blended label makes the intervals invalid.

Each of the 20% images stores **both**, side by side:

| field | meaning |
|---|---|
| `sd_expert` | the gold label — displayed, and used as truth |
| `sd_vlm` | the model's prediction for the same image — used only to measure bias |

Then, per axis:

1. **Human–human ICC(2,k)** on the double-rated slice → the ceiling.
2. **VLM–human ICC** on the same images → the achieved level.
3. **Keep or drop the axis:** trust the VLM where it reaches ≈80% of the
   ceiling. Below that, the axis is expert-only; its words stay *selectable* in
   the ontology but leave the *scored* set.
4. **Calibrate:** fit `expert ≈ a + b·sd_vlm` per axis on the 20%. Apply to the
   80%. Output is continuous — `+1.8`, not `+2`.
5. **PPI** for every aggregate: node means, axis means, and the design-feature
   regression coefficients.

**Disagreement handling.** `|sd_expert − sd_vlm| ≥ 3` on a gold image → flag for
adjudication rather than silently calibrating it away; a cluster of these
usually means the *word* is ambiguous, not that the model is broken. Two experts
differing by ≥ 3 → third rater.

## Phase 7 — Outputs

| File | Granularity | Score source | Interval |
|---|---|---|---|
| `kansei_image_scores.tsv` | one row per (image, node) | `expert` (20%) or `vlm_calibrated` (80%) | prediction interval from calibration residuals |
| `kansei_sd_estimates.tsv` | one row per aggregate | `ppi` | **PPI confidence interval** |
| `kansei_word_reliability.tsv` | one row per word | — | ICC + `n/a` rate |

`ppi` never appears on an image row: PPI estimates population quantities, not
individual labels. There is no "PPI score of one image".

---

## Cost per accepted image

The estimate below was the design assumption. The **measured** v2 trace
(5 paths, 2026-08-03) came in at **79.8 vision calls per attached image** — 8×
the estimate. Both are kept, because the gap is the interesting part.

| Stage | Estimated | Measured (5-path trace) |
|---|---|---|
| V — vetting | 1 per candidate (≈2–4 before one passes) | 148 for 4 images (37 each) |
| W — words | 3 | 159 for 4 images (**53 candidates reached W**) |
| S — SD | 3 (only if W gated through) | 12 (only 4 candidates survived W) |
| **Total** | **≈9–10 per attached image** | **≈80 per attached image** |

**W is no longer the cheap gate — it is the budget.** 53 candidates cost a W
triple; 4 got through. The estimate assumed a candidate reaching W would usually
pass it.

Scaling to ~1,000 paths on gpt-4o-mini: the design estimate was **$10–25** and a
few hours; the measured rate implies **≈$80–200** and **30–50 hours** at 8
workers. Cut it by running W and S single-instance (≈57 of the 80 calls): the
inference stays valid, the intervals just widen.

## Failure modes to watch

- **Rule 5a `single_shoe` is still untested.** Until the v2 fix, `single_shoe` /
  `shoe_dominates` were requested from the model, returned, and thrown away by an
  `update()` with an explicit field list — so the rule has never gated anything.
  It runs now. If the fill rate collapses because of it, the fix is query tuning,
  not relaxing the rule: a two-shoe photo reconstructs badly.
- **Stale caches serve old answers as current.** `cache_vlm` keys on URL alone,
  so a prompt change must be followed by archiving the folder. `cache_sd` keys on
  `GATE_VERSION`, so it retires itself. `cache_serper` records the `num` it was
  fetched with, so raising `FETCH_N` re-fetches instead of capping the pool.
- **Ensemble underdispersion.** Three agents agreeing means little; they share a
  model and a prompt. Never present ensemble tightness as confidence.
- **Thin 20%.** 20% spread evenly over 20 axes ≈ 20 images/axis, too few for a
  stable ICC. Hence deep/thin stratification.
- **Cost scales with rounds, not paths.** An EMPTY path now costs up to 5 Serper
  queries and vetting on up to 100 candidates. Measure the fill rate on a 20-path
  trial (`python ui/trace_run.py 20`) before committing to the ~1,000-path sweep —
  at the v1 rate of 0/5 the sweep would spend real money and produce nothing.
