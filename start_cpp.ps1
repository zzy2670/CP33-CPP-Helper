[CmdletBinding()]
param([switch]$Tui)
. (Join-Path $PSScriptRoot 'runtime_windows.ps1')
$python = Get-SuitePython 'cpp'
Push-Location -LiteralPath (Join-Path $root 'repos\RanaRun')
try {
    if ($Tui) { & $python tui.py }
    else { & $python webui_server.py --host 127.0.0.1 --port 5000 }
    if ($LASTEXITCODE -ne 0) { throw "CPP exited: $LASTEXITCODE" }
} finally { Pop-Location }
