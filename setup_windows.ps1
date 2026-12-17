[CmdletBinding()]
param([ValidateSet('all','cpp','bili','qigumi')][string[]]$Platforms = @('all'))
. (Join-Path $PSScriptRoot 'runtime_windows.ps1')
try {
    $selected = if ($Platforms -contains 'all') { @('cpp','bili','qigumi') } else { @($Platforms | Select-Object -Unique) }
    $pythonCommand = $null
    $pythonArguments = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($version in @('3.12','3.11')) {
            try { & py "-$version" -c 'import sys; assert (3,11) <= sys.version_info[:2] <= (3,12)' 2>$null } catch { continue }
            if ($LASTEXITCODE -eq 0) { $pythonCommand = 'py'; $pythonArguments = @("-$version"); break }
        }
    }
    if (-not $pythonCommand -and (Get-Command python -ErrorAction SilentlyContinue)) {
        try { & python -c 'import sys; assert (3,11) <= sys.version_info[:2] <= (3,12)' 2>$null } catch { }
        if ($LASTEXITCODE -eq 0) { $pythonCommand = 'python' }
    }
    $sources = @{ cpp='RanaRun'; bili='biliTickerBuy'; qigumi='Gugugaga' }
    $imports = @{
        cpp='import flask, flask_cors, requests, brotli, Crypto, rich, socks, random_user_agent'
        bili='import gradio, requests, loguru, tinydb, ntplib, pydantic, numpy, PIL, qrcode, retry, playsound3'
        qigumi='import requests, rich, Crypto, playsound3, win32api'
    }
    foreach ($platform in $selected) {
        $venv = Join-Path $root ".venvs\$platform"
        $python = Join-Path $venv 'Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $python)) {
            if (-not $pythonCommand) { throw 'Install Python 3.11-3.12 from python.org with Python Launcher / Add to PATH, then retry.' }
            & $pythonCommand @pythonArguments -m venv $venv
            if ($LASTEXITCODE -ne 0) { throw "Could not create environment: $platform" }
        }
        & $python -c 'import sys; assert (3,11) <= sys.version_info[:2] <= (3,12)'
        if ($LASTEXITCODE -ne 0) { throw "Unsupported Python in $venv. Use Python 3.11-3.12." }
        & $python -m pip install --upgrade pip
        if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed: $platform" }
        & $python -m pip install -r (Join-Path $root "repos\$($sources[$platform])\requirements.txt")
        if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed: $platform. Check network and retry." }
        & $python -c $imports[$platform]
        if ($LASTEXITCODE -ne 0) { throw "Dependency import failed: $platform" }
        Write-Host "$platform ready" -ForegroundColor Green
    }
    Write-Host 'Setup complete. Run start_dashboard.bat next. Dashboard uses the cpp environment.'
} catch { Write-Host $_.Exception.Message -ForegroundColor Red; exit 1 }
