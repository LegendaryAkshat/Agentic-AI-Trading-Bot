$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')
$log = 'runtime/research.log'
function Write-ResearchStatus([string]$message) {
    Add-Content -Path $log -Value ("{0:o} {1}" -f (Get-Date),$message)
}
Write-ResearchStatus 'Started'
python research.py
if ($LASTEXITCODE) { Write-ResearchStatus 'Inference failed'; exit 1 }
python scripts/public_signals.py --dispatch
if ($LASTEXITCODE) { Write-ResearchStatus 'Dispatch failed'; exit 1 }
Write-ResearchStatus 'Dispatched'
