$ico = Join-Path $PSScriptRoot 'cyber-egg.ico'
$shell = New-Object -ComObject WScript.Shell
$paths = @(
  (Join-Path $env:USERPROFILE 'Desktop\CyberEgg.lnk'),
  (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup\CyberEgg.lnk')
)
# also discover any CyberEgg lnk in those dirs
$found = @()
foreach ($dir in @((Join-Path $env:USERPROFILE 'Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'))) {
  Get-ChildItem $dir -Filter '*CyberEgg*.lnk' -ErrorAction SilentlyContinue | ForEach-Object { $found += $_.FullName }
}
$targets = ($paths + $found) | Select-Object -Unique
foreach ($p in $targets) {
  if (Test-Path $p) {
    $lnk = $shell.CreateShortcut($p)
    $lnk.IconLocation = "$ico,0"
    $lnk.Save()
    $check = $shell.CreateShortcut($p)
    Write-Output "OK $p Icon=$($check.IconLocation) Target=$($check.TargetPath)"
  } else {
    Write-Output "MISSING $p"
  }
}
Get-ChildItem (Join-Path $PSScriptRoot 'cyber-egg.ico'),(Join-Path $PSScriptRoot 'logo.png') | Select-Object Name,Length | Format-Table -AutoSize
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'cyber_egg' } | Select-Object ProcessId,SessionId,Name | Format-Table -AutoSize
