. (Join-Path $PSScriptRoot 'runtime_windows.ps1')
$python = Get-SuitePython 'bili'
$repo = Join-Path $root 'repos\biliTickerBuy'
$env:BTB_LOG_DIR = Join-Path $root 'logs\bili'
$env:BTB_CONFIG_PATH = Join-Path $repo 'config.json'
$env:BTB_COOKIES_PATH = Join-Path $repo 'cookies.json'
$env:BTB_SERVER_NAME = '127.0.0.1'
$env:BTB_PORT = '7860'
$env:BTB_SHARE = 'False'
$env:BTB_DOCKER = '0'
New-Item -ItemType Directory -Force -Path $env:BTB_LOG_DIR | Out-Null
Push-Location -LiteralPath $repo
try {
    & $python main.py ui --server-name 127.0.0.1 --port 7860 --no-share
    if ($LASTEXITCODE -ne 0) { throw "Bilibili exited: $LASTEXITCODE" }
} finally { Pop-Location }
