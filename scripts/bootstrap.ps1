[CmdletBinding()]
param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [switch]$Build
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath $ProjectRoot).Path
$pythonVersion = '3.12.13'
$uv = (Get-Command uv -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$work = Join-Path $project '.agent-work'
$environment = Join-Path $project '.venv'
$python = Join-Path $environment 'Scripts\python.exe'
$settings = @{
    UV_CACHE_DIR = (Join-Path $work 'uv-cache')
    UV_PYTHON_INSTALL_DIR = (Join-Path $work 'python')
    UV_PROJECT_ENVIRONMENT = $environment
    PYTHONNOUSERSITE = '1'
}
$previous = @{}
foreach ($name in $settings.Keys) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}

function Invoke-Uv {
    param([string[]]$Arguments)
    & $uv @Arguments
    if ($LASTEXITCODE -ne 0) { throw "uv failed with exit code $LASTEXITCODE" }
}

try {
    foreach ($name in $settings.Keys) {
        [Environment]::SetEnvironmentVariable($name, $settings[$name], 'Process')
    }
    if (Test-Path -LiteralPath $python) {
        $existing = & $python -I -c 'import platform; print(platform.python_version())'
        if ($LASTEXITCODE -ne 0 -or $existing -ne $pythonVersion) {
            throw 'Existing .venv has a different or unusable interpreter; preserve it and ask INT for a fresh checkout.'
        }
    }
    Invoke-Uv -Arguments @('python', 'install', $pythonVersion, '--no-bin', '--no-registry')
    Invoke-Uv -Arguments @('sync', '--project', $project, '--python', $pythonVersion,
        '--no-python-downloads', '--locked', '--group', 'dev')
    & $python -I -c 'import platform, m9, scorer, pydantic, pytest; from scorer import load_sample_tasks; assert platform.python_version() == "3.12.13"; assert len(load_sample_tasks("sample")[0]) == 6; assert len(load_sample_tasks("dev")[0]) == 12; print("Editable imports and bundled fixtures: OK")'
    if ($LASTEXITCODE -ne 0) { throw "Editable smoke failed with exit code $LASTEXITCODE" }
    if ($Build) {
        $buildOutput = Join-Path $work ('dist\build-' + [Guid]::NewGuid().ToString('N'))
        & $python -I -m build --no-isolation --outdir $buildOutput $project
        if ($LASTEXITCODE -ne 0) { throw "Build failed with exit code $LASTEXITCODE" }
        Write-Output "Build artifacts: $buildOutput"
    }
    Write-Output "Ready: $python (Python $pythonVersion); sample/dev only, no provider access."
} finally {
    foreach ($name in $settings.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
}
