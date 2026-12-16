# Round 3, every variant measured in order (bench.py). Log: results/part_ablation/bench/measure.log
$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot "..\..\..\..\.venv-eval\Scripts\python.exe"
$log = Join-Path $PSScriptRoot "..\..\..\..\results\part_ablation\bench"
New-Item -ItemType Directory -Force $log | Out-Null
$log = Join-Path $log "measure.log"
foreach ($v in "polygon", "point", "persam", "mean", "blur", "white", "wb") {
    "=== $v $(Get-Date -Format s)" | Out-File -Append -Encoding utf8 $log
    & $py bench.py measure $v 2>&1 | Where-Object { "$_" -match "images in|Error|error|Traceback|line \d" } |
        Out-File -Append -Encoding utf8 $log
}
"=== done $(Get-Date -Format s)" | Out-File -Append -Encoding utf8 $log
