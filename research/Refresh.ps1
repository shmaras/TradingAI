$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
$pkg=Get-AppxPackage 'OpenAI.CodexPrimaryRuntime*' | Sort-Object Version -Descending | Select-Object -First 1
$python=Join-Path $pkg.InstallLocation 'dependencies\python\python.exe'
$log=Join-Path $root 'research.log'
Add-Content $log ([datetime]::UtcNow.ToString('o')+' starting') -Encoding UTF8
& $python -I "$PSScriptRoot\run.py" 2>&1 | Out-File -FilePath $log -Append -Encoding UTF8
exit $LASTEXITCODE
