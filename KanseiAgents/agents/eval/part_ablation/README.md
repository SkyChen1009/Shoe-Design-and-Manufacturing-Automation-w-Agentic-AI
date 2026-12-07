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
git clone -b agentic-restructure https://github.com/SkyChen1009/Shoe-Design-and-Manufacturing-Automation-w-Agentic-AI.git "D:\KE engine"
cd "D:\KE engine"
powershell -ExecutionPolicy Bypass -File KanseiAgents\agents\eval\part_ablation\setup_eval.ps1
```

### Carry over Claude Code's memory

`doc/claude_memory/` is a copy of the project memory from the first machine, with personal details removed. Open Claude Code in the repo and ask it to copy these files into its own project memory folder (`%USERPROFILE%\.claude\projects\<slug>\memory\`, where `<slug>` comes from the clone path, e.g. `D--KE-engine`). Do this before starting work.

Then continue with CP2 (spec section 6).
