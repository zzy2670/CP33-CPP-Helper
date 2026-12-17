$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

try {
    $runtimePath = Join-Path $PSScriptRoot '.runtime'
    New-Item -ItemType Directory -Force -Path $runtimePath | Out-Null
    $env:TEMP = $runtimePath
    $env:TMP = $runtimePath
    $env:TMPDIR = $runtimePath
    $env:PYTHONPYCACHEPREFIX = Join-Path $runtimePath 'pycache'
    $env:PYTHONUTF8 = '1'
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython)) { throw 'Run setup_windows.bat first.' }

    # Refuse an occupied port; never stop another application.
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 5000)
    try { $listener.Start() } catch { throw 'Port 5000 is already in use. This script will not stop the existing service.' } finally { $listener.Stop() }

    # Use this environment directly so PowerShell activation policy does not matter.
    $env:VIRTUAL_ENV = Join-Path $PSScriptRoot '.venv'
    $env:PATH = (Join-Path $env:VIRTUAL_ENV 'Scripts') + ';' + $env:PATH
    $browserJob = Start-Job -ScriptBlock {
        for ($attempt = 0; $attempt -lt 30; $attempt++) {
            try {
                $reply = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:5000/api/status' -TimeoutSec 1
                if ($reply.StatusCode -eq 200) {
                    Start-Process 'http://127.0.0.1:5000/'
                    return
                }
            } catch { }
            Start-Sleep -Seconds 1
        }
    }
    try {
        Write-Host 'Starting http://127.0.0.1:5000/ . Keep this window open; Ctrl+C stops the server.'
        & $venvPython (Join-Path $PSScriptRoot 'webui_server.py') --host 127.0.0.1 --port 5000
        if ($LASTEXITCODE -ne 0) { throw 'WebUI exited with an error.' }
    } finally {
        Stop-Job $browserJob -ErrorAction SilentlyContinue
        Remove-Job $browserJob -Force -ErrorAction SilentlyContinue
    }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
