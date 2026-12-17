# Shared portable environment. Dot-source from launchers.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$env:TEMP = Join-Path $root 'tmp'
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $root 'cache\pip'
$env:PYTHONPYCACHEPREFIX = Join-Path $root 'cache\pycache'
$env:XDG_CACHE_HOME = Join-Path $root 'cache'
$env:HF_HOME = Join-Path $root 'cache\huggingface'
$env:GRADIO_TEMP_DIR = $env:TEMP
$env:GRADIO_ANALYTICS_ENABLED = 'False'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONNOUSERSITE = '1'
$env:NO_PROXY = '127.0.0.1,localhost,::1'
$env:no_proxy = $env:NO_PROXY
foreach ($directory in @($env:TEMP, $env:PIP_CACHE_DIR, $env:PYTHONPYCACHEPREFIX, $env:HF_HOME)) {
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
}
function Get-SuitePython([string]$Platform) {
    $path = Join-Path $root ".venvs\$Platform\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Missing environment: $Platform. Run setup_windows.bat first (or setup_windows.bat $Platform)."
    }
    return $path
}
