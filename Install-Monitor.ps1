# Run as the signed-in Windows user that saved the DPAPI key.
$ErrorActionPreference='Stop'
$root=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'TradingAI-Live'
if (!(Test-Path (Join-Path $root 'live.dpapi'))) { throw 'Save the live pair first.' }
$dest=Join-Path $root 'app'
[void][IO.Directory]::CreateDirectory("$dest\src")
foreach ($file in 'Monitor.ps1','src\Practice.ps1','src\History.cs','src\Dashboard.html','src\Analysis.ps1') {
    Copy-Item -LiteralPath "$PSScriptRoot\$file" -Destination "$dest\$file" -Force
}
$name='TradingAI-Live-ReadOnly'
$who=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$program="$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$action=New-ScheduledTaskAction -Execute $program -WorkingDirectory $dest -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File "'+$dest+'\Monitor.ps1" Collect')
$now=Get-Date
$next=$now.Date.AddMinutes(15*([math]::Floor($now.TimeOfDay.TotalMinutes/15)+1))
$repeat=New-ScheduledTaskTrigger -Once -At $next -RepetitionInterval (New-TimeSpan -Minutes 15)
$logon=New-ScheduledTaskTrigger -AtLogOn -User $who
$principal=New-ScheduledTaskPrincipal -UserId $who -LogonType Interactive -RunLevel Limited
$options=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 3) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 1 -RestartInterval (New-TimeSpan -Minutes 2)
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($repeat,$logon) -Settings $options -Principal $principal -Description 'Read Trading 212 balances and positions into private local history.' -Force | Out-Null
Start-ScheduledTask -TaskName $name
Get-ScheduledTaskInfo -TaskName $name | Select-Object TaskName,NextRunTime
