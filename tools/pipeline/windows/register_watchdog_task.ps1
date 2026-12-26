<#
  Register the pipeline watchdog in Windows Task Scheduler (run once, normal PowerShell, no admin needed):

    powershell -ExecutionPolicy Bypass -File \\wsl.localhost\Ubuntu-24.04\...\register_watchdog_task.ps1
    # or from the repo on E:
    powershell -ExecutionPolicy Bypass -File E:\PythonProject\LinkedinJobSearcher\tools\pipeline\windows\register_watchdog_task.ps1

  Options: -Distro Ubuntu-24.04  -Repo /mnt/e/PythonProject/LinkedinJobSearcher  -RunNow  -Unregister
#>
param(
  [string]$Distro = "Ubuntu-24.04",
  [string]$Repo = "/mnt/e/PythonProject/LinkedinJobSearcher",
  [string]$TaskName = "AI Pipeline Watchdog",
  [switch]$RunNow,
  [switch]$Unregister
)
$ErrorActionPreference = "Stop"

if ($Unregister) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
  Write-Host "已移除排程:$TaskName"
  exit 0
}

$distros = (wsl.exe -l -q) -replace "`0", "" | Where-Object { $_.Trim() }
if (-not ($distros | Where-Object { $_.Trim() -eq $Distro })) {
  throw "找不到 WSL distro '$Distro'。現有:$($distros -join ', ')。用 -Distro 指定。"
}

$xmlPath = Join-Path $PSScriptRoot "watchdog_task.xml"
$xml = (Get-Content -Raw -Encoding UTF8 $xmlPath).Replace("__DISTRO__", $Distro).Replace("__REPO__", $Repo)
$user = "$env:USERDOMAIN\$env:USERNAME"
Register-ScheduledTask -TaskName $TaskName -Xml $xml -User $user -Force | Out-Null
Write-Host "已註冊排程「$TaskName」:每天 06:30 / 09:00 / 13:30 / 18:30(台北時間),不喚醒電腦,錯過時醒來後補跑;只通知不重跑;使用者 $user(需保持登入,鎖定畫面即可)。"
wsl.exe -d $Distro -- bash -lc "cd '$Repo' && WATCHDOG_TOAST=0 python3 tools/pipeline/watchdog.py --no-toast"

if ($RunNow) {
  Start-ScheduledTask -TaskName $TaskName
  Write-Host "已啟動一次。結果:$Repo/data/pipeline/alerts/"
}
