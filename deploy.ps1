# CyberEgg deploy / autostart script (pure ASCII for Windows PowerShell 5.1 compatibility).
# Autostart uses ONLY Scheduled Task CyberEggIsland. Legacy Startup-folder shortcuts are removed.
$ErrorActionPreference = 'Stop'

$appDir = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
$scriptPath = Join-Path $appDir 'cyber_egg.py'
$taskName = 'CyberEggIsland'

if (-not (Test-Path -LiteralPath $scriptPath)) {
    throw "Script not found: $scriptPath"
}

# 1. Find a pythonw.exe that actually has PyQt6 and pywin32 installed (skip other Pythons on PATH).
$candidates = @()
$existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existingTask -and $existingTask.Actions) {
    foreach ($a in $existingTask.Actions) {
        if ($a.Execute) { $candidates += $a.Execute }
    }
}
foreach ($cmd in (Get-Command pythonw.exe -All -ErrorAction SilentlyContinue)) {
    if ($cmd.Source) { $candidates += $cmd.Source }
}
foreach ($cmd in (Get-Command python.exe -All -ErrorAction SilentlyContinue)) {
    if ($cmd.Source) {
        $sibling = Join-Path (Split-Path -Parent $cmd.Source) 'pythonw.exe'
        if (Test-Path -LiteralPath $sibling) { $candidates += $sibling }
    }
}

$pyw = $null
$seen = @{}
foreach ($cand in $candidates) {
    if (-not $cand -or $seen.ContainsKey($cand)) { continue }
    $seen[$cand] = $true
    if (-not (Test-Path -LiteralPath $cand)) { continue }
    try {
        & $cand -c "import PyQt6, win32com.client" 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $pyw = $cand
            break
        }
    } catch {
        continue
    }
}
if (-not $pyw) {
    throw "No pythonw.exe with PyQt6 + pywin32 found. Run 'python -m pip install PyQt6 pywin32' on your target Python first."
}
Write-Output "pythonw=$pyw"

# 2. Stop old task / old running instances so the new code loads and single-instance guard starts clean.
# Send a graceful close (taskkill without /F -> WM_CLOSE) first; force-kill only after a 3s grace period.
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 500
$procs = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue
$targetPids = @()
$savedEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
foreach ($p in $procs) {
    if ($p.ProcessId -eq $PID -or -not $p.CommandLine) { continue }
    if ($p.CommandLine.IndexOf('cyber_egg.py', [StringComparison]::OrdinalIgnoreCase) -ge 0) {
        $targetPids += [int]$p.ProcessId
        if (Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue) {
            & taskkill.exe /PID $p.ProcessId 2>&1 | Out-Null
        }
        Write-Output "sent graceful close to old instance pid=$($p.ProcessId)"
    }
}
if ($targetPids.Count -gt 0) {
    Start-Sleep -Seconds 3
    foreach ($oldPid in $targetPids) {
        $stillRunning = Get-Process -Id $oldPid -ErrorAction SilentlyContinue
        if ($stillRunning) {
            & taskkill.exe /PID $oldPid /F 2>&1 | Out-Null
            Write-Output "force-stopped lingering instance after grace period pid=$oldPid"
        } else {
            Write-Output "old instance exited gracefully pid=$oldPid"
        }
    }
}
$ErrorActionPreference = $savedEap

# 3. Desktop shortcut only (one manual launcher).
#    Saving the .lnk must never abort the deploy: a restricted Desktop (or sandbox) would
#    otherwise stop the script before step 5 starts the app, leaving the island down.
$s = New-Object -ComObject WScript.Shell
$desktopLnk = Join-Path $env:USERPROFILE 'Desktop\CyberEgg.lnk'
try {
    $lnk = $s.CreateShortcut($desktopLnk)
    $lnk.TargetPath = $pyw
    $lnk.Arguments = "`"$scriptPath`""
    $lnk.WorkingDirectory = $appDir
    $lnk.Description = 'Cyber Egg Dynamic Island'
    $icoFile = Join-Path $appDir 'cyber-egg.ico'
    if (Test-Path -LiteralPath $icoFile) { $lnk.IconLocation = "$icoFile,0" }
    $lnk.Save()
    Write-Output "desktop shortcut: $desktopLnk"
} catch {
    Write-Warning "Desktop shortcut not updated: $($_.Exception.Message)"
}

# 4. Remove legacy Startup-folder shortcuts that point to this script (leave unrelated shortcuts alone).
$startupDir = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup"
$startupFiles = Get-ChildItem -LiteralPath $startupDir -Filter '*.lnk' -ErrorAction SilentlyContinue
foreach ($f in $startupFiles) {
    try {
        $sl = $s.CreateShortcut($f.FullName)
        if ($sl.Arguments -and $sl.Arguments.IndexOf('cyber_egg.py', [StringComparison]::OrdinalIgnoreCase) -ge 0) {
            Remove-Item -LiteralPath $f.FullName -Force
            Write-Output "removed duplicate startup shortcut: $($f.FullName)"
        }
    } catch {
        Write-Warning "Failed to inspect $($f.Name): $($_.Exception.Message)"
    }
}

# 5. Register or reuse the single logon task, then start it.
# Re-registering (-Force) an existing task can return Access Denied from non-elevated terminals;
# if the existing task already points to this script/interpreter, reuse it directly.
$existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
$needRegister = $true
if ($existingTask -and $existingTask.Actions) {
    $curAct = $existingTask.Actions[0]
    $curTrig = $existingTask.Triggers
    $hasLogonTrigger = $false
    foreach ($tr in $curTrig) { if ($tr.CimClass.CimClassName -like '*LogonTrigger*') { $hasLogonTrigger = $true } }
    if ($curAct.Execute -eq $pyw -and $curAct.WorkingDirectory -eq $appDir `
            -and $curAct.Arguments -like "*$scriptPath*" -and $hasLogonTrigger) {
        $needRegister = $false
    }
}

if ($needRegister) {
    $action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$scriptPath`"" -WorkingDirectory $appDir
    $updated = $false
    if ($existingTask) {
        try {
            # Update Action in place (keeps existing triggers/principal/settings, avoids Register -Force ACL issues).
            Set-ScheduledTask -TaskName $taskName -Action $action -ErrorAction Stop | Out-Null
            $updated = $true
            Write-Output "updated existing scheduled task action/workdir via Set-ScheduledTask"
        } catch {
            Write-Warning "Set-ScheduledTask failed: $($_.Exception.Message)"
        }
    }
    if (-not $updated) {
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
        $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
            -ExecutionTimeLimit (New-TimeSpan -Hours 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
        try {
            Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force -ErrorAction Stop | Out-Null
        } catch {
            $stillThere = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
            if ($stillThere) {
                Write-Warning "Register-ScheduledTask was denied; reusing existing task definition."
            } else {
                throw "Cannot create Scheduled Task. Run PowerShell as Administrator and re-run deploy.ps1. ($($_.Exception.Message))"
            }
        }
    }
} else {
    Write-Output "existing task action/trigger already matches; reusing it"
}
Start-ScheduledTask -TaskName $taskName
Start-Sleep 5

$running = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" | Where-Object { $_.CommandLine -like '*cyber_egg.py*' }
$running | Select-Object ProcessId, SessionId, Name | Format-Table -AutoSize
Write-Output "running cyber_egg process count: $(@($running).Count)"
Write-Output "task state: $((Get-ScheduledTask -TaskName $taskName).State)"
Get-Content (Join-Path $appDir 'cyber_egg.log') -Tail 6 -ErrorAction SilentlyContinue
