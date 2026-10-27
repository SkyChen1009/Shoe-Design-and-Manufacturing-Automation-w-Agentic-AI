# Lead agent

**Job:** talk to the user, learn what a kansei root means to *them*, and direct
the other agents. Today it runs the poll; in step 5 it also plans and dispatches
every other agent's loop.

## The poll (`poll.py`)

| step | what happens | who pays |
|---|---|---|
| `build <root>` | search the root, vet candidates (photo checks + root shown + a style line), Claude picks 5 mutually different ones | once per root, shared |
| `show <root>` | the same 5 images for **every** user | free |
| `refresh <root>` | only when a user picks **none**: old set → `history/<n>/`, a new set with no repeats, same folder | once per refresh |
| `read <root> p1 p3 …` | picks = positives, the rest = negatives; Claude writes a reading (what the user means / does not mean) and 3 search queries per feature word. **Never shown to the user.** Same picks → same reading id | one Claude call per new answer |
| `fill <root> <reading>` | for each of the root's 5 paths: search with the reading's queries, judge each candidate in **one** vision call with the 5 poll images as low-detail references, accept closeness ≥ 4; rows go to the shared image table tagged `Reading`; then **review** (below) and refill anything it rejects | per path not yet filled |

Data: `data/poll/<root>/` — `manifest.json`, `p1–p5.png`, `history/`, `readings/`.

## Checking the work (`review.py`, lessons in `lessons.md`)

After **every** fill the Lead agent reviews what was committed, with measured
checks rather than a model's opinion:

    python agents/lead/review.py <root>            # report
    python agents/lead/review.py <root> --repair   # ban + drop failures, refill,
                                                   # review again (<= 3 rounds)

| check | catches | from lesson |
|---|---|---|
| `whole_shoe_in_frame` | close-ups with the toe or heel cut off | L1 |
| `is_a_shoe_shape` | a background panel cut out instead of the shoe | L2 |

Every new mistake that reaches the image table becomes a lesson in
`lessons.md`, and a check in `review.py` whenever it can be measured.

## Rules the Lead agent keeps

- Read `data/ontology/overrides.json` before proposing any word: banned words
  are never offered again for that root; pinned branches are the user's.
- The user may swap any feature word at any time
  (`translator/ontology.py --candidates / --swap`); a swap changes one branch only.
- Nothing that spends money runs without the user's go-ahead.
