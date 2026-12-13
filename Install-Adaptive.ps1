$ErrorActionPreference='Stop'
$pkg=Get-AppxPackage 'OpenAI.CodexPrimaryRuntime*' | Sort-Object Version -Descending | Select-Object -First 1
$python=Join-Path $pkg.InstallLocation 'dependencies\python\python.exe'
& $python -I "$PSScriptRoot\adaptive\test_model.py"
if ($LASTEXITCODE) {throw 'Validation failed'}
$root=Join-Path $env:USERPROFILE 'TradingAI-Research\adaptive'
if (!(Test-Path "$root\forward.json")) {throw 'Paper state missing'}
[void][IO.Directory]::CreateDirectory("$root\adaptive")
foreach($file in 'model.py','forward.py'){
    Copy-Item "$PSScriptRoot\adaptive\$file" "$root\adaptive\$file" -Force
}
Copy-Item "$PSScriptRoot\Adaptive.ps1" "$root\Adaptive.ps1" -Force
$name='TradingAI-Adaptive-Paper'
$action=New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File "'+$root+'\Adaptive.ps1"')
$trigger=New-ScheduledTaskTrigger -Daily -At '08:00'
$user=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$options=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -StartWhenAvailable -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 20)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $options -Principal $user -Description 'Phase 6 GBP simulation only. No broker connection.' -Force | Out-Null
Start-ScheduledTask $name
