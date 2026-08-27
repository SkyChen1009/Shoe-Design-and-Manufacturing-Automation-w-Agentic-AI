# Kansei Engine — Docker

Four agents that turn kansei words into vetted reference images, ranked
measurements, and printable geometry. This file covers running it in Docker.
For the native Windows route and for what each screen and endpoint does, see
[`reference/OPERATIONS.md`](reference/OPERATIONS.md).

---

## What the image contains, and what it does not

| | Where it lives | Why |
|---|---|---|
| Python 3.13, pinned dependencies, WordNet | **in the image** | the environment, reproducible |
| All four agents, the orchestrator, the UI | **in the image** | 16 MB build context, measured |
| 916 MB crawl cache, 755 MB image assets, 190 MB of meshes | **on the host**, bind-mounted | large, and rewritten by every run |
| `kansei_final_ontology.csv`, `kansei_target_images.tsv` | **on the host** | the deliverable — it must survive the container |
| API response caches (`cache_vlm`, `cache_sd`, `cache_serper`) | **on the host** | each cache hit is money not spent again |
| `OPENAI_API_KEY`, `SERPER_API_KEY`, `MESHY_API_KEY` | **never in the image** | see [Keys](#keys) |

`docker-compose.yml` bind-mounts the whole project at `/app`, so there is one
copy of the truth and it is the one already on your disk. The image supplies
the environment; the host supplies the data.

---

## Prerequisites

Docker Desktop, running. Check with:

```powershell
docker info --format "{{.ServerVersion}} / {{.OSType}}"
```

If that errors with `failed to connect to the docker API`, Docker Desktop is
installed but not started. Start it and wait for the whale icon to settle.

---

## Keys

Three keys, and none of them belong in a file that gets shared.

`OPENAI_API_KEY` is read from the environment of the shell that runs
`docker compose`, and passed through by the `environment:` block. It is already
set in the Windows user environment on this machine, so it needs nothing:

```powershell
# confirm it is visible to compose (prints True or False, never the key)
python -c "import os; print(bool(os.environ.get('OPENAI_API_KEY')))"
```

`SERPER_API_KEY` and `MESHY_API_KEY` are read from `./.env`, which is
bind-mounted with the project and is excluded from the image by
`.dockerignore`. Nothing needs to change.

**Never put a key in `docker-compose.yml`.** It is the file most likely to be
copied into a repo or a message.

---

## Build

```powershell
cd "D:\KE engine\KanseiAgents"
docker compose build
```

The build context is **16 MB** — `.dockerignore` holds back 1.7 GB of caches,
assets and Meshy output. No compiler is involved, because every pinned
dependency ships a manylinux wheel for Python 3.13.

To include the optional `rembg` segmentation layer (~400 MB, only used when
`PRUNE_ALPHA=1`):

```powershell
docker compose build --build-arg WITH_REMBG=1
```

---

## Run the Studio UI

```powershell
docker compose up ui
```

Then open <http://127.0.0.1:5000>.

The port is published to the **host's loopback only** (`127.0.0.1:5000:5000`),
not to `0.0.0.0`. The server has no authentication and its placement endpoints
write to the ontology, so it must not be reachable from the LAN. Inside the
container it binds `0.0.0.0` because a container's own loopback is unreachable
from the host — that is what `KANSEI_HOST` is for, and it defaults to
`127.0.0.1` everywhere else.

First start takes about two minutes if `ui/corpus_index.pkl` is absent: it is
rescanning 1,081 cached pages. With the pickle present, about three seconds.
The healthcheck's `start_period` is set to 180 s so the container is not
declared unhealthy while doing exactly the right thing.

Stop with `Ctrl+C`, or:

```powershell
docker compose down
```

---

## Run the pipeline

The sweep fills every empty ontology leaf with a vetted image, ranks each
branch, and rebuilds the page after every branch.

**It spends money on every path.** That is why it is not a service that starts
with `docker compose up` — it sits behind a profile and an explicit `run`:

```powershell
# see the plan and spend nothing
docker compose run --rm sweep --dry-run --all

# one branch, five paths — the sane way to check everything works
docker compose run --rm sweep --branches soft --limit 5

# the real thing, resumable
docker compose run --rm sweep --all --thread sweep-all

# continue a run that stopped
docker compose run --rm sweep --resume --thread sweep-all
```

`docker compose config --services` lists only `ui`, which is the check that
this guard is real.

### Costs, per branch of 25 paths

| | |
|---|---|
| Serper searches | 1–5 per path |
| `gpt-4o-mini` vision calls | ~8–40 per path (vetting + word gate) |
| Ranking | ~15 calls per branch |
| Wall clock | 20–50 minutes |
| Anthropic / Claude API | **none — the pipeline never calls it** |

### Resuming

`SqliteSaver` checkpoints to `orchestrator/runs.sqlite` after every node, and
`acquire_vet` skips already-filled paths for about two seconds each. A sweep
that dies at hour 9 of 30 resumes without re-paying for finished work. Start a
**new thread id** if the graph's shape changed since the checkpoint was
written; re-running finished branches is nearly free, so this costs almost
nothing and avoids routing against a stale topology.

---

## One-off commands

```powershell
# the free offline regression test — run this after any change
docker compose run --rm tools python KanseiTranslatorAgent/skills/kansei-image-vetting/scripts/selftest.py

# rebuild the page from committed data
docker compose run --rm tools python ui/build_ui.py

# rank one branch without filling it
docker compose run --rm tools python KanseiTranslatorAgent/skills/kansei-image-vetting/scripts/sd_rank.py soft --commit

# an interactive shell in the same environment
docker compose run --rm tools
```

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `failed to connect to the docker API at npipe://...` | Docker Desktop is not running | Start it |
| `docker compose up` starts only the UI | correct — `sweep` and `tools` are behind the `manual` profile | Use `docker compose run --rm sweep ...` |
| UI unreachable at `127.0.0.1:5000` | the server bound the container's loopback | `KANSEI_HOST` must be `0.0.0.0` inside the container; the Dockerfile sets it |
| Container is `unhealthy` for the first minute or two | the corpus index is being built from 1,081 pages | Wait; `start_period` covers 180 s |
| `Permission denied` writing the TSV or assets | the bind mount is owned by a uid other than 1000 | Add `user: "0:0"` to the service in `docker-compose.yml` |
| `ranking failed: first block failed` on every branch | **the OpenAI account has no credits.** The 429 is swallowed per-call and surfaces only as this | Check billing before suspecting the ranker |
| `... is locked by PID N belonging to <owner>, and this process is <other>` | a container and the host, or two containers, both hold the mount | Confirm nothing is running, then delete `.kansei_images.lock` by hand — it cannot be verified across namespaces |
| Rows with `Leaf_Evidence [0,0,0,0]` | the word gate fails **open** when the model is unreachable, so nothing was verified | Delete those rows — they were never vetted. See *Known issues* |
| Sweep log is empty but the process is alive | Python buffering | `PYTHONUNBUFFERED=1` is set in the image; if running natively, use `python -u` |

---

## Known issues

*(The two that used to be listed here — the fail-open word gate and the
swallowed ranker error — were fixed on 2026-08-27. See below.)*

**A lock left behind by a container has to be cleared by hand.**
`.kansei_images.lock` records the owner's namespace as well as its PID, because
a PID means nothing outside the namespace that issued it — a container checking
a lock held by host PID 72820 would otherwise find no such process, call it
stale, and reinstate the double-write the lock exists to prevent. The
consequence is that a container which dies holding the lock cannot be
auto-cleared by the next one (its hostname was the old container id). Delete
`.kansei_images.lock` yourself once you have confirmed nothing is running.

**The gate now aborts a run after 5 consecutive infrastructure failures.** That
is the right behaviour when an API is dead, but it also means a long outage
mid-sweep ends the run rather than skipping a branch. Resume with
`--resume --thread <id>` once the cause is fixed.

---

## Fixed on 2026-08-27

| Was | Now |
|---|---|
| A failed rank raised `SystemExit`, which `except Exception` does not catch — one bad branch killed a 41-branch sweep | `RuntimeError`, caught per branch and recorded in the report |
| Two concurrent runs double-committed 92 paths, silently | Both the appender and the whole-file rewriter take `.kansei_images.lock` |
| The word gate returned `accept: True` when the model was unreachable, committing images verified by nothing | Fails closed; 8 such rows were deleted |
| `rank_axis_set` swallowed every error into `first block failed` | The real message travels with the result — a 429 now says so |
| The page was rebuilt once, after the whole sweep | Rebuilt after every branch (3.2 s, measured) |

## Verification status

Everything in this file was checked against the code, and `docker compose
config` validates. **The image itself has not been built** — the Docker daemon
was not running on this machine when it was written, so `docker compose build`
is unverified. Run it once and report anything that does not match; the most
likely first-build problems are the `Permission denied` row above and the
Python version note in `requirements.txt`.
