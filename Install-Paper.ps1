$ErrorActionPreference='Stop'
$root=Join-Path $env:USERPROFILE 'TradingAI-Research'
if (!(Test-Path "$root\summary.json")) {throw 'Install and run Phase 3 first'}
$app=Join-Path $root 'paper\app'
$pkg=Get-AppxPackage 'OpenAI.CodexPrimaryRuntime*' | Sort-Object Version -Descending | Select-Object -First 1
$python=Join-Path $pkg.InstallLocation 'dependencies\python\python.exe'
& $python -I "$PSScriptRoot\paper\test_paper.py"
if ($LASTEXITCODE) { throw 'Paper tests failed' }
[void][IO.Directory]::CreateDirectory($app)
foreach ($file in 'paper\paper.py','paper\Paper.html','paper\Paper.ps1','research\engine.py','research\feed.py') {
    Copy-Item -LiteralPath "$PSScriptRoot\$file" -Destination $app -Force
}
$name='TradingAI-Paper'
$program="$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$action=New-ScheduledTaskAction -Execute $program -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File "'+$app+'\Paper.ps1"')
$trigger=New-ScheduledTaskTrigger -Daily -At '07:30'
$user=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -StartWhenAvailable -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 20)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $user -Description 'Offline paper portfolios using local research data. No broker or credentials.' -Force | Out-Null
Start-ScheduledTask $name
