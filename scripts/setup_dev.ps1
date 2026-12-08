$ErrorActionPreference = 'Stop'

$PythonVersion = '3.10'
$VenvDir = '.venv'
$VenvPy = "$VenvDir\Scripts\python.exe"
$VersionCheck = 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'

Set-Location (Join-Path $PSScriptRoot '..')

# Run a program quietly and return whether it succeeded
function Test-Run([string]$exe, [string[]]$arguments) {
    # Windows PowerShell 5.1 turns redirected stderr into an exception under 'Stop'
    $ErrorActionPreference = 'Continue'
    try {
        & $exe @arguments 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

# Run uv and stop the script if it fails
function Invoke-Uv([string[]]$arguments) {
    & uv @arguments
    if ($LASTEXITCODE -ne 0) { throw "setup_dev: uv $arguments failed" }
}

# Add uv to PATH
$env:Path = "$HOME\.local\bin;$env:Path"

# Check uv
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host 'Installing uv...'
    powershell -NoProfile -ExecutionPolicy Bypass -Command 'irm https://astral.sh/uv/install.ps1 | iex'
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        throw 'setup_dev: uv installation failed'
    }
}

# Remove a broken or too old virtual environment
if ((Test-Path $VenvDir) -and -not (Test-Run $VenvPy @('-c', $VersionCheck))) {
    Write-Host "Removing $VenvDir (broken or older than $PythonVersion)..."
    Remove-Item -Recurse -Force $VenvDir
}

# Install Python if missing
if (-not (Test-Run 'uv' @('python', 'find', $PythonVersion))) {
    Write-Host "Installing Python $PythonVersion..."
    Invoke-Uv @('python', 'install', $PythonVersion)
}

# Create virtual environment if missing
if (-not (Test-Path $VenvDir)) {
    Write-Host 'Creating virtual environment...'
    Invoke-Uv @('venv', $VenvDir, '--python', $PythonVersion)
}

# Install dependencies
Write-Host 'Installing dependencies...'
Invoke-Uv @('pip', 'install', '--python', $VenvPy, '-r', 'tests/requirements.txt')
Invoke-Uv @('pip', 'install', '--python', $VenvPy, '-r', 'app/client/requirements.txt')

Write-Host 'Development environment ready.'
