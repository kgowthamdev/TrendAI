param(
    [int]$CollectEveryMinutes = 30,
    [string]$DigestTime = "07:00"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$collectScript = Join-Path $root "scripts\run-collect.ps1"
$digestScript = Join-Path $root "scripts\run-digest.ps1"

foreach ($script in @($collectScript, $digestScript)) {
    if (-not (Test-Path $script)) {
        throw "Missing script: $script"
    }
}

$collectAction = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$collectScript`""

$collectTrigger = New-ScheduledTaskTrigger `
    -Once `
    -At (Get-Date).Date `
    -RepetitionInterval (New-TimeSpan -Minutes $CollectEveryMinutes) `
    -RepetitionDuration ([TimeSpan]::MaxValue)

$digestAction = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$digestScript`""

$digestTrigger = New-ScheduledTaskTrigger -Daily -At $DigestTime

$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -DontStopOnIdleEnd `
    -MultipleInstances IgnoreNew

Register-ScheduledTask `
    -TaskName "TrendAI-Collect" `
    -Action $collectAction `
    -Trigger $collectTrigger `
    -Settings $settings `
    -Description "TrendAI source collection every $CollectEveryMinutes minutes" `
    -Force | Out-Null

Register-ScheduledTask `
    -TaskName "TrendAI-Digest" `
    -Action $digestAction `
    -Trigger $digestTrigger `
    -Settings $settings `
    -Description "TrendAI daily digest at $DigestTime" `
    -Force | Out-Null

Write-Host "Registered TrendAI-Collect (every $CollectEveryMinutes min) and TrendAI-Digest (daily at $DigestTime)."
Write-Host "Logs: $root\data\logs"
Write-Host "Remove with: Unregister-ScheduledTask -TaskName TrendAI-Collect,TrendAI-Digest -Confirm:`$false"
