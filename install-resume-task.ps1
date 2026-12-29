# Explicit opt-in. No elevation or saved password; current user must be logged in.
param([switch]$Enable)
$ErrorActionPreference = 'Stop'
$name = 'HOME-Codex-Resume'
$script = Join-Path $PSScriptRoot 'scripts\resume_queue.py'
if (-not (Test-Path -LiteralPath $script)) { throw "Queue script missing" }
$python = (Get-Command python.exe -CommandType Application -ErrorAction Stop).Source
& $python --version
if ($LASTEXITCODE -ne 0) { throw "Python is not runnable" }
if (-not (Get-Command codex -ErrorAction SilentlyContinue)) { throw "Codex CLI missing" }
if (-not $Enable) {
    Write-Host "Checks passed. Run with -Enable to register an hourly task; no changes made."
    exit 0
}
if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
    throw "Task already exists; inspect it before changing it."
}
$action = New-ScheduledTaskAction -Execute $python -Argument ('"' + $script + '" tick') -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Hours 1)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal
