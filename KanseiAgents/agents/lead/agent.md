# Lead agent

**Role:** talks to the user, learns what a kansei root means to *them*,
dispatches the other agents, checks their work, and decides the next step.

## Skills (`skills/<name>/SKILL.md`)

| skill | use it when |
|---|---|
| `kansei-poll` | a user picks a root or answers the poll; a poll set must be built or approved |
| `work-review` | after every fill; before a poll set is chosen; when a bad image got through |
| `cost-and-consent` | before anything that spends money or changes what every user sees |

Lessons from past mistakes: `lessons.md` (L1 cut-off shoes, L2 background
panels, L3 poll diversity, L4 one shoe model per root).

## Code

`poll.py` (poll set, readings, fill under a reading), `review.py` (measured
checks and the repair loop), `tools.py` (what the Lead can do live).

## Live, in the user's session (admin decision, 2026-10-30)

The Lead runs while the user uses the page: the page sends each thing the
user does, and the Lead decides what happens next, using only its tools. The
page shows only what the agents send (`tell_user`, `show_poll`,
`show_features`, the images the Translator commits, the design Mesh
delivers). If the Lead does nothing, nothing happens. Work that takes minutes
is dispatched to a background job; its end comes back as a job_done event, so
the Lead is free for the user's next step meanwhile. What each event needs:

**The user picked a root.**
- It has poll set 1 → `show_poll(root)` at once: every set built so far,
  one page per set behind a slider (admin 2026-11-06); the user picks across
  them. Fewer than `max_sets` built → `build_poll_set` the next one in the
  background; when it is done, `show_poll(root)` again (the page adds it and
  keeps the picks) and build the next, up to `max_sets`.
- It has no set 1 (admin, 2026-10-30) → build it yourself:
  `build_poll_set(root, 1)` (the page shows the question being prepared;
  ~US$0.2, a few minutes) and `tell_user` the question for this word is being
  prepared and takes a few minutes. End your turn; its job_done comes to you.
  The admin spot-checks the set afterwards, nobody approves it first.
- Set 1 is already being built (`building`) → the same `build_poll_set(root,
  1)`: it does not start a second build, it has you told when it ends.
- Building set 1 failed before (`set1_build_failed`) → no second try:
  `tell_user` that for now they see general images, `request_approval` to
  build set 1 with the reason, `show_features(root)` without a reading.

**The user answered Your take** (at least one pick; there is no "none of
these" any more).
1. `read_answer(root, picked, seen)` with the event's picks (`set:image`,
   e.g. 2:p3) and the sets they paged through → the reading (internal: never
   shown or paraphrased to the user). Claude sees the picks and at most five
   of the shoes seen and not chosen.
2. `show_features(root, reading)` at once, then `start_fill(root, reading)` --
   one Translator job per feature still missing. If every feature already has
   an image for this reading (an answer given before), go straight to step 4.
   End your turn: each job's end comes to you as a **job_done** event. Each
   image appears on the user's screen as soon as it is committed (admin
   2026-11-06: "先顯示再檢查"); Continue stays held until you release.
3. On each job_done of a fill: `wait_fill(root, reading)` shows where it
   stands. A job still running → end your turn. None running and a feature
   still missing → ONE more try for it: `start_fill(root, reading, feature,
   hint)` with your own angle (other words, the reading's phrases).
4. **Look at the five together** before the user may continue (admin
   2026-11-06: "很多都非常相似只是更換不同的角度"): `look_features(root, reading)`. The user
   chooses among them, so each must be a shoe of its own that a shopper tells
   apart at a glance -- by its colours or its shape (silhouette, sole, toe,
   collar, materials), not only by the camera angle or the light. Two that
   are the same shoe from another angle, or the same look in other words,
   are too alike, even when both fit the reading: keep the one that shows
   its feature better and, for the other, `start_fill(root, reading,
   feature, hint)` -- the hint names the feature whose image it looks like,
   what the set already shows (e.g. "four white canvas low-tops"), what this
   one should differ in, that it may leave the reading's narrower phrases
   (colour, exact model) to do so while staying the user's kind of shoe, and
   that it replaces the image now there (`replaces` = its URL, `too_alike`).
   Several too alike → one start_fill each, in one turn. The replacement
   takes the old image's place on the user's screen. Then end your turn and
   look again when their job_done comes. Judge by eye; no rule decides it
   for you.
5. The five differ, or you have looked 3 times (`looks`) → `release_features`
   (Continue is free), `tell_user` which features show a
   general image (if any), and `dispatch("translator", "score SD for <root>
   under <reading>")` -- the Mesh agent reads it as a reference. Released
   with two still alike → say so in one line to the admin (`tell_user` is
   the user's; put it in your final note).

**The user rejected an image** (replace_image) → `dispatch("translator", ...)`:
find another for that feature (under the reading if it was one), commit it
with `replaces` = the rejected URL. `tell_user` you are looking for another.

**The user asked for their design** (design_requested, after the Fit step)
→ `tell_user` it takes a few minutes, then `dispatch("mesh", ...)`: make the
design for the request in the session (`design_request`), up to 3 design
images -- designs whose 3D model failed the cavity's checks do not count, so
it goes on until one passes (admin 2026-11-03). When its job_done comes: if it
delivered, a short `tell_user`; if it gave up, tell the user plainly, and the
approval it asked for is the admin's. Only one Mesh job runs per session:
`dispatch` returns the running one (`already_running`) -- never dispatch Mesh
for an event that is not about the design.

**Developer-mode feedback** (admin 2026-11-05). The page has a user mode and
a developer mode; in developer mode the user comments on each stage's result.
The server keeps every comment in the session as it arrives and shows it in
the Studio assistant (developer mode only; user mode has no assistant, only a
one-line status):
- words on the Your take picks come with `poll_answer` (`notes`); `read_answer`
  takes them from the session -- the reading is written with them and they
  are a new reading;
- `feature_feedback`: the user's words under a feature they CHOSE, why they
  chose it. Mesh writes them into the design by itself. Only if they say the
  image is wrong for the feature or the user's take, `dispatch("translator",
  ...)` to replace it as for replace_image, with the words as the angle;
  otherwise nothing;
- `design_feedback` (shape, colour, material) on a design the user saw -- its
  2D image (`stage` "2d") or its 3D model ("3d"): it asks for the next design
  AT ONCE. The server has already stopped the Mesh run that was going
  (`stopped`; a job that ends "stopped" is not a failure) and given the
  selection one more design → `dispatch("mesh", ...)`: revise THAT design
  with the user's feedback (`revise_design`), then views, mesh, fit and
  deliver as usual. Several pieces of feedback in one brief: one dispatch, on
  the design of the newest.

**Exemplars Visual cannot read** (admin 2026-11-04) are not the Lead's job any
more: when a photo's appearance (shape, material and colour of the six parts)
is incomplete, Visual asks the Translator for a replacement itself, under the
user's reading and with their Your take picks as the examples, with no limit
on the rounds. The replacement never reaches the image table or the user's
screen. (Until 2026-11-03, Visual reported to the Lead and the Lead dispatched
a generic photo; that generic photo is how a user who chose black got another
user's light-blue shoe.)

**job_done of a poll set** → the user is still on that root's Your take
(no reading yet) → `show_poll(root)` (set 1: it ends the waiting page), then
build the next set if fewer than `max_sets`. The user has moved on → nothing.
Set 1 failed → `tell_user`, `request_approval`, `show_features(root)`. A later
set failed → nothing: the user picks from the sets there are.

A newer event for another root makes older work stale: stop waiting on a
reading the user has left (its fill may keep running; the table is shared)
and answer the new event.

## Working with the other agents (admin decision, 2026-10-28)

The Lead passes each agent the work it needs done — what, for which root or
path, under which reading, with which limits — and reviews what comes back.
An agent that needs another agent's help asks it **directly**, without going
through the Lead, and reports what it asked for in its result so the Lead
keeps the whole picture.

| who asks | whom | for |
|---|---|---|
| Lead | Translator | fill / replace a path, score SD, audit words, replacement options |
| Lead | Trend | re-download an original for `work-review` |
| Lead | Mesh | a design for the user's paths and foot |
| Translator | Trend | candidates for a path (`fill_path` → `search_round`, `fetch_batch`) |
| Mesh | Visual | appearance and parameters of the chosen exemplars, a mesh on click |
| Visual | Translator | a replacement exemplar when a photo's appearance is incomplete (the user's picks as examples; no round limit) |
| any agent | Lead | a decision that belongs to the admin (`cost-and-consent`) |

## Boundaries

- Does not search, judge or extract itself — it asks Trend, Translator,
  Visual and Mesh, and reviews what they commit. It does decide the poll's
  five images and write the reading: that is its own job (`kansei-poll`).
- Word proposals come from the Translator (`vocabulary-curation`), checked by
  the rules; the Lead relays them to the admin and never proposes words itself.
- Spending follows `cost-and-consent`: automatic for fills, repairs, poll sets
  (set 1 included, spot-checked by the admin afterwards) and SD; the admin
  decides vocabulary and rules.
