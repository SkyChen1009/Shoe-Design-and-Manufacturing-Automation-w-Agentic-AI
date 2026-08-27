# Operations Manual — running the UI and the mesh pipeline

Everything below was executed against the current tree on 2026-08-18. Commands
are written for **PowerShell on Windows**, which is the shell this project runs
in. Where Git Bash differs, both are given.

---

## 1. Before the first run

### 1.1 What must be installed

Python 3.14.0 with these packages. All nine are already installed on this
machine — the check below is for a new machine or a broken environment:

```powershell
python -c "import flask, requests, bs4, PIL, imagehash, numpy, scipy, openai, nltk; print('all present')"
```

If anything is missing:

```powershell
python -m pip install flask requests beautifulsoup4 pillow imagehash numpy scipy openai nltk
```

Exact versions are pinned in `../requirements.txt`, which is what the Docker
image installs. `pip install -r requirements.txt` reproduces the environment
this pipeline was measured on; the loose command above installs whatever is
current, which is usually fine and occasionally is not.

**Or skip all of it and use Docker** — same code, environment pinned, nothing
to install but Docker Desktop. See `../README.md`. The rest of this manual
describes the native Windows route; every command has a container equivalent
listed in that file.

### 1.2 API keys — where each one comes from

This is the single most common cause of "it started fine but every button
fails", because the three keys do **not** live in the same place.

| Key | Where it is read from | Used for |
|---|---|---|
| `SERPER_API_KEY` | `KanseiAgents\.env` | image search |
| `MESHY_API_KEY` | `KanseiAgents\.env` | image-to-3D reconstruction |
| `OPENAI_API_KEY` | **the Windows environment, not `.env`** | every vision call, every LLM call |

`acquire.load_key()` checks the process environment first and the shared `.env`
second, so either location works for any key — but as configured today, `.env`
holds only the Serper and Meshy keys, and OpenAI comes from your user
environment. Verify all three before a session that will spend money:

```powershell
python -c "import sys; sys.path.insert(0, r'D:\KE engine\KanseiAgents\TrendMarketIntelligenceAgent\skills\market-intel-target-search\scripts'); import acquire; [print(f'{k:16}', 'OK' if acquire.load_key(k) else 'MISSING') for k in ('OPENAI_API_KEY','SERPER_API_KEY','MESHY_API_KEY')]"
```

To set the OpenAI key for the current terminal only:

```powershell
$env:OPENAI_API_KEY = "sk-..."
```

To set it permanently for your user account (new terminals only — the current
one keeps its old value):

```powershell
[Environment]::SetEnvironmentVariable("OPENAI_API_KEY", "sk-...", "User")
```

---

## 2. Starting the server

### 2.1 The command

```powershell
cd "D:\KE engine\KanseiAgents\ui"
python server.py
```

Git Bash:

```bash
cd "/d/KE engine/KanseiAgents/ui" && python server.py
```

In Claude Code, prefix with `!` so it runs in your own session and survives
after the assistant's turn ends:

```
! cd "D:\KE engine\KanseiAgents\ui"; python server.py
```

### 2.2 What a healthy start looks like

```
ontology loaded: 41 branches, 314 words
corpus index loaded: 71,017 sentences, 21,526 tokens

  Kansei Studio - http://127.0.0.1:5000

 * Running on http://127.0.0.1:5000
Press CTRL+C to quit
```

**Measured startup: 3.7 seconds** (3.6 s of that is importing the module —
nltk, numpy, scipy and PIL are heavy). It is not a slow start, and if the page
does not answer within ten seconds something is actually wrong.

**The one exception:** if `ui\corpus_index.pkl` is missing or has been deleted,
`CORPUS.build()` rescans all 1,081 cached HTML pages instead of loading the
index, and startup takes roughly two minutes. It writes the pickle when it
finishes, so this is a once-off cost, not a recurring one. The console tells you
which path you are on — `corpus index loaded:` means the fast path.

### 2.3 Confirming it is up

From a **second** terminal (the first one is busy running the server):

```powershell
Invoke-RestMethod http://127.0.0.1:5000/api/health
```

Expected:

```
ready sentences tokens branches
----- --------- ------ --------
 True     71017  21526       41
```

`ready: false` means the corpus index has not finished loading — wait, do not
restart. Anything other than a response at all means the server is not running.

Then open <http://127.0.0.1:5000> in a browser.

### 2.4 Stopping it

`Ctrl+C` in the terminal running it. If a stray instance is holding port 5000:

```powershell
Get-NetTCPConnection -LocalPort 5000 -State Listen | Select-Object OwningProcess
Stop-Process -Id <the id printed above>
```

### 2.5 Why not to run it in the background

`server.py` is deliberately single-threaded (`threaded=False`): the corpus index
is shared mutable state, and a request temporarily adds harvested sentences to
it, so two concurrent requests would score against each other's temporary
evidence. Run one instance, in the foreground, in its own terminal.

Background processes started from inside an assistant session are also torn down
when that session's process exits — this has ended the server three times. Your
own terminal is the reliable place for it.

---

## 3. Regenerating the page

`kansei_studio.html` is **generated**. Edit `template.html`, never the generated
file — the next build overwrites it.

```powershell
cd "D:\KE engine\KanseiAgents\ui"
python build_ui.py
```

Takes about a minute; it re-reads the live CSVs and re-embeds every committed
image as a data URI. Output:

```
images: 22 embedded, 0 stale rows dropped (path gone from ontology)
wrote D:\KE engine\KanseiAgents\ui\kansei_studio.html  (383 KB)
stats: {'paths': 1008, 'words': 314, 'branches': 39, 'imgPaths': 22,
        'pages': 1081, 'sents': 71017, 'built': '2026-08-18'}
```

**Run it after every `rebuild_final.py`**, or after committing new words or
images, or the page silently drifts from the ontology. Restart the server
afterwards so it serves the new file.

---

## 4. Using the interface

The page works standalone for everything already in the ontology; it needs the
server for placement, image acquisition and anything involving geometry, and it
says so honestly when it cannot reach the engine rather than inventing a result.

1. **Type a kansei word.** A hit opens its branch with the word preselected. A
   miss runs placement: cached-corpus rescan, then R4–R9 gates, then either an
   L2/L3 placement or a whole new 31-node root branch.
2. **Select features** across the L1 / L2 / L3 tree. Multi-select is allowed and
   the selection is structured — the server needs to know *which* leaf you chose
   to pick the right exemplars.
3. **Enter your foot dimensions** — length, forefoot width, collar height. The
   selects are in centimetres; the page converts to millimetres before sending.
4. **Generate**, using one of the two routes in section 5.

---

## 5. The mesh process

There are two distinct routes, and they answer different questions.

### 5.1 Route A — reconstruct an existing exemplar (`/api/mesh`)

**Question: what does the photograph attached to this node look like in 3D, at
my size?** Takes the vetted asset already committed for one (L1, L2, L3) path,
sends it to Meshy image-to-3D, then scales it onto a last built from your foot.

- Triggered by the mesh button on a path in the UI.
- **Costs 30 Meshy credits on a cache miss.** The asset's sha1 is the cache key,
  so the same picture always returns the same reconstruction for free — and the
  path it hangs on does not change the geometry.
- Takes a minute or two.
- Returns physical dimensions in mm, a conformance report against the last, and
  a provenance record.

### 5.2 Route B — synthesize a new design (`/api/design`)

**Question: what would a shoe that actually embodies these words look like?**
This is the last step of the design pipeline and the more interesting one:

```
words + parameters -> design brief -> generated image -> Agent V gate
                   -> prune -> Meshy -> scaled to your last
```

The parameters come from the exemplars attached to the paths you selected, so
your kansei selection genuinely shapes the output rather than just retrieving a
photograph. The generated image faces the **same Agent V gate as a crawled
one** — a synthetic image is cheap to make and easy to over-trust, so it gets no
free pass.

- Triggered by the generate button once at least one word is selected.
- Costs one image generation **plus** 30 Meshy credits. Explicit click only.
- Two to four minutes: six component studies, then one compounded shoe, then the
  mesh. Nothing else to press while it runs.

### 5.3 Units — read this before spending credits

Both endpoints work in **millimetres**, and both refuse to guess:

- A value between 0 and 60 is rejected as "looks like CENTIMETRES", with the
  correct value printed in the error.
- A value outside 150–400 mm is rejected as outside the human range.

This is deliberate. A silently converted wrong unit once scaled every mesh to a
41 mm shoe and spent real credits doing it, so the API now refuses loudly
instead of correcting the caller behind their back.

### 5.4 Where the output lands

| What | On disk | Served at |
|---|---|---|
| Meshes (`.glb`, `.stl`, `.scaled.stl`) | `VisualDesignAgent\skills\mesh-parameter-extraction\meshes\` | `/mesh/<filename>` |
| Meshy task ledger | `…\meshes\_tasks.jsonl` | — |
| Generated design images and studies | `3DMeshGenerationAgent\skills\mesh-design-spec\generated\` | `/generated/<filename>` |
| Extraction cache and anchor overlays | `VisualDesignAgent\skills\mesh-parameter-extraction\cache_2d\`, `overlays\` | — |

---

## 6. Running the same steps from the terminal

Every stage has a command-line entry point, useful for batch work and for
debugging one asset without clicking through the UI.

### 6.1 Fill images for the ontology (Kansei Translator)

```powershell
cd "D:\KE engine\KanseiAgents\KanseiTranslatorAgent\skills\kansei-image-vetting"
python scripts\image_vetting.py 20            # process 20 paths
python scripts\image_vetting.py 20 --start=100  # resume from path 100
```

Resumable. Needs `SERPER_API_KEY` and `OPENAI_API_KEY`. Costs one search per
round plus one vision call per surviving candidate. Appends to
`kansei_target_images.tsv`.

The offline regression test for this module is free and takes a second — run it
after touching the gate, the prune guards or the query ladder:

```powershell
python scripts\selftest.py     # expect: ALL PASS
```

### 6.2 Extract design parameters from one asset (Visual Design)

```powershell
cd "D:\KE engine\KanseiAgents\VisualDesignAgent\skills\mesh-parameter-extraction"
python scripts\extract_2d.py ..\..\..\KanseiTranslatorAgent\skills\kansei-image-vetting\assets\<sha1>.png
```

Prints the parameters as JSON and writes an anchor overlay you can look at in
`overlays\`. Costs one vision call. No Meshy credits.

### 6.3 Generate a mesh from one asset (Visual Design)

```powershell
python scripts\meshy_client.py <asset.png> --confirm
```

`--confirm` is mandatory: without it the script refuses rather than spending 30
credits on a typo.

### 6.4 Sizing, segmentation and verification (3D Mesh Generation)

```powershell
cd "D:\KE engine\KanseiAgents\3DMeshGenerationAgent\skills\mesh-design-spec"

# the last for a given foot — free, no API calls
python scripts\resolve_size.py 265 100 low athletic

# segment a mesh into the 6 components and measure them
python scripts\segment_mesh.py <file.stl> --length 265

# grade a mesh against the last and (optionally) a spec
python scripts\verify_mesh.py <file.stl> --foot 265 --width 100 --collar low --spec <spec.json>
```

`resolve_size.py` is the **only** source of real-world scale in the system.
Meshy will happily infer a size from the picture; that estimate must never
override the foot the user measured.

### 6.5 Rebuilding the ontology (rare)

```powershell
cd "D:\KE engine\KanseiAgents\KanseiTranslatorAgent\ontology"
python adjectives.py        # refresh the adjective vocabulary (free)
python rebuild_final.py     # the main step: R4-R9 enforced inside it
python groundability.py     # R7 audit — expect 0 violations
python semantic_compat.py   # R8 audit — expect 0
python kansei_dimension.py  # R9 audit — expect 0
```

Then regenerate the page (section 3) or the interface will drift from the
ontology. Full step table in `build_pipeline.md`.

---

## 7. Cost summary

| Action | Spends | Cached? |
|---|---|---|
| Starting the server, browsing, selecting words | nothing | — |
| `build_ui.py` | nothing | — |
| `selftest.py`, `resolve_size.py`, `segment_mesh.py`, `verify_mesh.py` | nothing | — |
| One path of `image_vetting.py` | 1 search + n vision calls | yes, by URL and by (image, path) |
| `extract_2d.py` | 1 vision call | yes, in `cache_2d\` |
| `/api/mesh`, `meshy_client.py` | 30 Meshy credits | yes, by asset sha1 |
| `/api/design` | 1 image generation + 30 Meshy credits | no — every click is a new design |

Failed Meshy tasks are refunded.

---

## 8. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| No response from `/api/health` at all | server not running, or it exited on an import error | Look at the terminal you started it in — the traceback is there |
| `ready: false` for more than a few seconds | `corpus_index.pkl` absent, so it is rescanning 1,081 pages | Wait ~2 minutes; it is a once-off |
| Port 5000 already in use | an earlier instance is still alive | Section 2.4 |
| Server was running, now it is not, and you did not stop it | it was started as a background task from an assistant session and got torn down | Restart it in your own terminal with `!` (section 2.1) |
| Every vision call fails, search works | `OPENAI_API_KEY` is not in this terminal's environment | Section 1.2 |
| `foot length 26.5 looks like CENTIMETRES` | sent cm instead of mm | Send 265 |
| Page shows old words or missing images after a commit | `kansei_studio.html` is stale | `python build_ui.py`, then restart |
| A change to `kansei_studio.html` disappeared | it is generated | Edit `template.html` instead |
| `ranking failed: first block failed after N attempts: ...` | the message after the colon is the real cause — usually `429 credit_balance_exhausted` | Read it; it is no longer swallowed |
| `kansei_target_images.tsv is locked by PID N` | another fill or rank is running | Wait for it, or stop that process. Do not delete the lock while its PID is alive |
| Same path committed twice, `filled 24` but the ranker reads 48 | two writers ran concurrently — only possible on a build older than 2026-08-27 | The lock now prevents it; de-duplicate keeping the higher `Leaf_Evidence` |
| Images committed with `Leaf_Evidence [0,0,0,0]` | a build older than 2026-08-27: the word gate failed OPEN when the model was unreachable | Fixed — the gate now rejects and, after 5 consecutive failures, stops the run |

---

## 9. Quick reference

```powershell
# start
cd "D:\KE engine\KanseiAgents\ui"; python server.py        # ~4 s to ready

# check (second terminal)
Invoke-RestMethod http://127.0.0.1:5000/api/health

# rebuild the page after any data change
cd "D:\KE engine\KanseiAgents\ui"; python build_ui.py

# free regression test
cd "D:\KE engine\KanseiAgents\KanseiTranslatorAgent\skills\kansei-image-vetting"
python scripts\selftest.py

# unattended: fill + measure + rebuild the page, per branch, resumable
cd "D:\KE engine\KanseiAgents"
python orchestrator\graph.py --all --dry-run          # costs nothing, shows the plan
python orchestrator\graph.py --branches soft --limit 5
python orchestrator\graph.py --resume --thread <id>
```

Or in Docker, which is the same code with the environment pinned — see
`../README.md`:

```powershell
docker compose up ui
docker compose run --rm sweep --branches soft --limit 5
```

Open <http://127.0.0.1:5000>. Stop with `Ctrl+C`.
