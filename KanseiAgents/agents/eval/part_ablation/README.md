# Part ablation: handoff

Spec: `doc/eval/part_ablation_spec.md`. Follow `CLAUDE.md`: explain each step in Chinese and ask Sky before running it.

## Status (2026-12-07)

CP1 is decided. The experiment runs on a second machine: Windows 11, RTX 4060 Ti 8 GB, Blender installed. Rendering (S1) also runs there.

| Item | Decision |
|---|---|
| Environment | `.venv-eval\` at the repo root, Python 3.11 (or 3.12), `torch 2.11.0+cu128` |
| Weights | `.cache_eval\`: OpenCLIP ViT-L-14 laion2b_s32b_b82k, big-lama (TorchScript, loaded with `torch.jit.load`), SAM ViT-H, Grounding DINO base, DINOv2 base |
| PerSAM | `.cache_eval\third_party\Personalize-SAM` (pinned commit). Add the folder to `sys.path` to import `per_segment_anything` |
| Blender path | `.cache_eval\env.json` (override with `KE_BLENDER`). Do not hard-code `D:\Blender` |
| Inputs | The three designs' `.png`, `.pruned.png`, `parts/*.png` and `.glb` under `KanseiAgents/data/generated/` were force-added to git. The rest of that folder is still ignored |

## Start on a new machine

`shoe-last-template.obj` (121 MB) is stored with Git LFS, so run `git lfs install` once before cloning. Git for Windows includes git-lfs.

```powershell
git lfs install
git clone -b agentic-restructure https://github.com/SkyChen1009/Shoe-Design-and-Manufacturing-Automation-w-Agentic-AI.git "D:\Sky\KE engine"
cd "D:\Sky\KE engine"
powershell -ExecutionPolicy Bypass -File KanseiAgents\agents\eval\part_ablation\setup_eval.ps1
```

### Carry over Claude Code's memory

`doc/claude_memory/` is a copy of the project memory from the first machine, with personal details removed. Open Claude Code in the repo and ask it to copy these files into its own project memory folder (`%USERPROFILE%\.claude\projects\<slug>\memory\`, where `<slug>` comes from the clone path, e.g. `D--Sky-KE-engine`). Do this before starting work.

Then continue with CP2 (spec section 6).

## Status (2026-12-08): ablation run, round 2

Round 1 (anatomical point prompts) and round 2 (masks fixed + four benchmarks) both ran on this machine. Results: `results/part_ablation/REPORT.md` (full report, Chinese) and `RUN_LOG.md` (every change).

| File | Round 2 role |
|---|---|
| `annotate.py`, `polygons.json` | Part masks drawn by Claude along the seams, one polygon set per image. `python annotate.py build` rebuilds `masks_polygon/` |
| `bench.py` | Benchmark variants: mask method (polygon / point / spec PerSAM), fill (LaMa / mean / blur / white), engine (EEVEE / Workbench), delta rule |
| `bench_all.ps1` | Runs every benchmark measurement unattended (about 45 min on the RTX 4060 Ti) |
| `bench_report.py` | Writes `REPORT.md`. The hand-written reading of the results is `results/part_ablation/bench/discussion.md` |

One command: `python run.py --stage bench`.

## Status (2026-12-08): round 3

Round 2's score (similarity to the root sentence) mostly measured "looks like a clean
shoe": with all six parts filled, the sporty shoe scored higher than the shoe. Round 3:

- score = similarity to the root sentence − similarity to the same sentence without the
  root word (`score.PAIRS`, 5 pairs)
- no thresholds and no random same-area controls; effects with 95 % template intervals
  and their rank inside each image
- laces and unassigned pixels are pasted back after every fill (the 15 px growth erased
  thin laces in rounds 1–2)
- `python run.py --stage measure` then `--stage report`; results in
  `results/part_ablation/<design>/style_<variant>/`, `bench/`, `REPORT.md`
- rounds 1–2 (code and results): `results/part_ablation/round1_point/`, `round2_rtilde/`

## Status (2026-12-08): round 4

Round 3 showed CLIP could not tell the root of two shoes (retro_chic's 3/4 view and all
three minimal_light images were read as sporty). Sky: replace them instead of letting
CLIP keep being wrong.

- retro: `design_retro_colorful_20261105-233348` (read as retro in all three images)
- minimal: a new shoe made in the UI, `design_minimal_streamlined_20261208-181344`
  (white laceless slip-on: no eyelet, so five parts); its 3/4 view is still not read as
  minimal (no existing minimal shoe was either), flagged in the report
- sporty unchanged; framing unchanged
- `bench.across()`: the three shoes side by side -- per shoe and part, the Shapley value
  averaged over the three images, its share of the shoe's whole-part effect, ranks
  within the shoe and across shoes, and every pairwise difference (`bench/across*.csv`,
  REPORT §4, workbook sheet 三雙鞋比較)
- round 3 (old shoes): `results/part_ablation/round3_style/`
