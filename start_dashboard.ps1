[CmdletBinding()]
param([ValidateRange(1024,65535)][int]$Port = 8888, [switch]$NoBrowser)
. (Join-Path $PSScriptRoot 'runtime_windows.ps1')
$python = Get-SuitePython 'cpp'
$url = "http://127.0.0.1:$Port"
function Test-SuiteDashboard {
    try {
        $data = Invoke-RestMethod -Uri "$url/api/overview" -TimeoutSec 2
        return ($data.suite_root -eq $root -and @($data.channels).Count -eq 3)
    } catch { return $false }
}
$logDir = Join-Path $root 'logs\dashboard'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
if (-not (Test-SuiteDashboard)) {
    $listener = New-Object System.Net.Sockets.TcpClient
    try {
        if ($listener.ConnectAsync('127.0.0.1', $Port).Wait(600)) {
            throw "Port $Port is occupied. No process was stopped."
        }
    } catch [System.AggregateException] { }
    finally { $listener.Dispose() }
    $serverPath = Join-Path $root 'dashboard\server.py'
    $started = Start-Process -FilePath $python -ArgumentList @(('"' + $serverPath + '"'), '--port', $Port) -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDir "server-$Port.stdout.log") -RedirectStandardError (Join-Path $logDir "server-$Port.stderr.log")
    $deadline = [DateTime]::UtcNow.AddSeconds(35)
    $ready = $false
    do {
        if (Test-SuiteDashboard) { $ready = $true; break }
        $started.Refresh()
        if ($started.HasExited) { break }
        Start-Sleep -Milliseconds 300
    } while ([DateTime]::UtcNow -lt $deadline)
    if (-not $ready) {
        $started.Refresh()
        if (-not $started.HasExited) { & "$env:SystemRoot\System32\taskkill.exe" /PID $started.Id /T /F | Out-Null }
        throw "Dashboard startup failed. See $logDir"
    }

}
$status = Invoke-RestMethod -Uri "$url/api/overview" -TimeoutSec 12
Write-Host "Dashboard PID: $($status.server_pid). Stop this PID to exit the dashboard."
Write-Host "Dashboard: $url"
if (-not $NoBrowser) { Start-Process "$url/" }
