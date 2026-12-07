$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$logDir = Join-Path $root "data\logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ("collect-" + (Get-Date -Format "yyyy-MM-dd") + ".log")
& python -m trendai collect *>> $log
exit $LASTEXITCODE
