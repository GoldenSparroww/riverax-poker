$ErrorActionPreference = 'Stop'
$MinMajor = 3
$MinMinor = 10
Set-Location (Join-Path $PSScriptRoot '..')

$check = "import sys; sys.exit(0 if sys.version_info >= ($MinMajor, $MinMinor) else 1)"

function Test-Py([string[]]$cmd) {
    try {
        $exe = $cmd[0]
        $rest = @($cmd | Select-Object -Skip 1)
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $false }
        & $exe @rest -c $check 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

$venvPy = '.venv\Scripts\python.exe'

if ((Test-Path '.venv') -and -not (Test-Py @($venvPy))) {
    Write-Host "setup_venv: .venv is broken or older than $MinMajor.$MinMinor, recreating"
    Remove-Item -Recurse -Force '.venv'
}

if (-not (Test-Path '.venv')) {
    $candidates = @(
        @('py', '-3.14'), @('py', '-3.13'), @('py', '-3.12'), @('py', '-3.11'), @('py', '-3.10'),
        @('python3'), @('python')
    )
    $found = $null
    foreach ($c in $candidates) {
        if (Test-Py $c) { $found = $c; break }
    }
    if (-not $found) {
        Write-Error "setup_venv: Python >= $MinMajor.$MinMinor not found"
        exit 1
    }
    $rest = @($found | Select-Object -Skip 1)
    & $found[0] @rest -m venv .venv
    if ($LASTEXITCODE -ne 0) { exit 1 }
}

& $venvPy -m pip install -q -r tests/requirements.txt -r app/client/requirements.txt
if ($LASTEXITCODE -ne 0) { exit 1 }
New-Item -ItemType File -Force '.venv\.ready' | Out-Null
