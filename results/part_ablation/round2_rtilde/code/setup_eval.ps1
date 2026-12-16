# Set up the part-ablation evaluation environment on a Windows + NVIDIA machine.
#
#   powershell -ExecutionPolicy Bypass -File KanseiAgents\agents\eval\part_ablation\setup_eval.ps1
#
# Creates (both git-ignored, both at the repo root):
#   .venv-eval\    Python 3.11/3.12 venv with torch cu128 + requirements-eval.txt
#   .cache_eval\   model weights (~5.8 GB), PerSAM source, env.json (paths)
# Safe to re-run: finished steps are skipped.

$ErrorActionPreference = "Stop"
$Here = $PSScriptRoot
$Root = (Resolve-Path (Join-Path $Here "..\..\..\..")).Path
$Venv = Join-Path $Root ".venv-eval"
$Cache = Join-Path $Root ".cache_eval"
$PersamSha = "a7e87245156e0b8efcba10a15a745e699c679d9d"
Write-Host "repo root: $Root"

# 1. Python 3.11 or 3.12 (torch cu128 wheels exist for both)
$PyVer = $null
foreach ($v in @("3.11", "3.12")) {
    # PowerShell 5.1 + "Stop" turns py's "No suitable Python runtime" on
    # stderr into a fatal error, so a missing 3.11 never reached 3.12
    $ErrorActionPreference = "Continue"
    & py "-$v" -c "import sys" 2>$null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = "Stop"
    if ($ok) { $PyVer = $v; break }
}
if (-not $PyVer) { throw "Python 3.11 or 3.12 not found. Install with: winget install Python.Python.3.11" }
Write-Host "using Python $PyVer"

# 2. venv
$Py = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $Py)) { & py "-$PyVer" -m venv $Venv }
& $Py -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }

# 3. packages
& $Py -m pip install torch==2.11.0+cu128 torchvision==0.26.0+cu128 --index-url https://download.pytorch.org/whl/cu128
if ($LASTEXITCODE -ne 0) { throw "torch install failed" }
& $Py -m pip install -r (Join-Path $Here "requirements-eval.txt")
if ($LASTEXITCODE -ne 0) { throw "requirements install failed" }
& $Py -m pip freeze | Out-File -Encoding utf8 (Join-Path $Here "requirements-eval.lock.txt")

# 4. PerSAM source (its per_segment_anything is used for PerSAM and the SAM fallback)
$Persam = Join-Path $Cache "third_party\Personalize-SAM"
if (-not (Test-Path $Persam)) {
    git clone https://github.com/ZrrSkywalker/Personalize-SAM.git $Persam
    if ($LASTEXITCODE -ne 0) { throw "PerSAM clone failed" }
}
git -C $Persam checkout --quiet $PersamSha
if ($LASTEXITCODE -ne 0) { throw "PerSAM checkout failed" }

# 5. weights
& $Py (Join-Path $Here "fetch_weights.py") $Cache
if ($LASTEXITCODE -ne 0) { throw "weight download failed" }

# 6. Blender: $env:KE_BLENDER, else the usual install locations
$Blender = $env:KE_BLENDER
if (-not $Blender) {
    $cands = @(Get-ChildItem "C:\Program Files\Blender Foundation\*\blender.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object { $_.FullName })
    $cands += @("D:\Blender\blender.exe")
    foreach ($c in $cands) { if (Test-Path $c) { $Blender = $c; break } }
}
if (-not $Blender) { Write-Warning "Blender not found; set KE_BLENDER to blender.exe and re-run" }

@{ python = $Py; blender = $Blender; cache = $Cache; persam = $Persam } |
    ConvertTo-Json | Out-File -Encoding utf8 (Join-Path $Cache "env.json")

# 7. sanity check
& $Py -c "import torch, open_clip, transformers; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"
Write-Host "blender: $Blender"
Write-Host "done. paths written to $Cache\env.json"
