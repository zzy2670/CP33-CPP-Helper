. (Join-Path $PSScriptRoot 'runtime_windows.ps1')
$python = Get-SuitePython 'qigumi'
$env:QIGUMI_GRABBER_CONFIG = Join-Path $root 'repos\config.json'
Push-Location -LiteralPath (Join-Path $root 'repos')
try {
    & $python -m qigumi_grabber --headless @args
    if ($LASTEXITCODE -ne 0) { throw "Qigumi exited: $LASTEXITCODE" }
} finally { Pop-Location }
