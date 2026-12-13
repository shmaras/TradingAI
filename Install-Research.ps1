$ErrorActionPreference='Stop'
$root=Join-Path $env:USERPROFILE 'TradingAI-Research'
[void][IO.Directory]::CreateDirectory($root)
# Restrict the deployed scripts and grant the Task Scheduler service traversal.
$acl=New-Object Security.AccessControl.DirectorySecurity
$acl.SetAccessRuleProtection($true,$false)
foreach ($sid in @([Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544')) {
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        [Security.Principal.SecurityIdentifier]::new($sid),'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
}
[IO.Directory]::SetAccessControl($root,$acl)
[void][IO.Directory]::CreateDirectory("$root\app")
$pkg=Get-AppxPackage 'OpenAI.CodexPrimaryRuntime*' | Sort-Object Version -Descending | Select-Object -First 1
$python=Join-Path $pkg.InstallLocation 'dependencies\python\python.exe'
if (!(Test-Path "$root\lib\duckdb-2.0.1.dist-info")) {
    & $python -I -m pip install --require-hashes --disable-pip-version-check --only-binary=:all: --no-deps --target "$root\lib" -r "$PSScriptRoot\research\requirements.txt"
    if ($LASTEXITCODE) { throw 'DuckDB install failed' }
}
& $python -I "$PSScriptRoot\research\test_engine.py"
if ($LASTEXITCODE) { throw 'Offline checks failed' }
foreach ($file in 'run.py','engine.py','feed.py','Refresh.ps1','Research.html') {
    Copy-Item -LiteralPath "$PSScriptRoot\research\$file" -Destination "$root\app\$file" -Force
}
$name='TradingAI-Market-Research'
$ps="$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$action=New-ScheduledTaskAction -Execute $ps -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File "'+$root+'\app\Refresh.ps1"')
$trigger=New-ScheduledTaskTrigger -Daily -At '06:30'
$user=New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$options=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 15) -StartWhenAvailable -RestartCount 1 -RestartInterval (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $options -Principal $user -Description 'Public daily US market data and simulated strategies. No broker access.' -Force | Out-Null
Start-ScheduledTask $name
