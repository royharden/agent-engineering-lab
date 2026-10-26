param([string]$Python = (Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'))
$ErrorActionPreference = 'Stop'
& $Python (Join-Path $PSScriptRoot 'check.py') @args
exit $LASTEXITCODE
