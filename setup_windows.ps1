$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

try {
    $runtimePath = Join-Path $PSScriptRoot '.runtime'
    New-Item -ItemType Directory -Force -Path $runtimePath | Out-Null
    $env:TEMP = $runtimePath
    $env:TMP = $runtimePath
    $env:TMPDIR = $runtimePath
    $env:PYTHONPYCACHEPREFIX = Join-Path $runtimePath 'pycache'
    $env:PIP_CACHE_DIR = Join-Path $runtimePath 'pip-cache'
    $env:PYTHONUTF8 = '1'
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'

    if (-not (Test-Path -LiteralPath $venvPython)) {
        $pythonCommand = $null
        $pythonArguments = @()
        if (Get-Command py -ErrorAction SilentlyContinue) {
            foreach ($version in @('3.12', '3.11', '3.10')) {
                try { & py "-$version" -c 'import sys; assert (3,10) <= sys.version_info[:2] <= (3,12)' 2>$null } catch { continue }
                if ($LASTEXITCODE -eq 0) {
                    $pythonCommand = 'py'
                    $pythonArguments = @("-$version")
                    break
                }
            }
        }
        if (-not $pythonCommand -and (Get-Command python -ErrorAction SilentlyContinue)) {
            try {
                & python -c 'import sys; assert (3,10) <= sys.version_info[:2] <= (3,12)' 2>$null
                if ($LASTEXITCODE -eq 0) { $pythonCommand = 'python' }
            } catch { }
        }
        if (-not $pythonCommand) {
            throw 'Install Python 3.10, 3.11 or 3.12 from python.org (include Python Launcher / Add to PATH), then run setup again.'
        }
        & $pythonCommand @pythonArguments -m venv '.venv'
        if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv.' }
    }

    & $venvPython -c 'import sys; assert (3,10) <= sys.version_info[:2] <= (3,12)'
    if ($LASTEXITCODE -ne 0) { throw 'Unsupported Python version in .venv.' }
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed. Check your network and try again.' }
    & $venvPython -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check the pip error above and try again.' }
    & $venvPython -c 'import flask, flask_cors, requests, brotli, Crypto, rich, socks, random_user_agent'
    if ($LASTEXITCODE -ne 0) { throw 'Dependency import verification failed.' }
    Write-Host 'Dependencies OK'
    Write-Host 'Setup complete. Double-click start_webui.bat next.' -ForegroundColor Green
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
