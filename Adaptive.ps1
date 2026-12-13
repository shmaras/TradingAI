$ErrorActionPreference='Stop'
$pkg=Get-AppxPackage 'OpenAI.CodexPrimaryRuntime*' | Sort-Object Version -Descending | Select-Object -First 1
$python=Join-Path $pkg.InstallLocation 'dependencies\python\python.exe'
& $python -I "$PSScriptRoot\adaptive\forward.py"
exit $LASTEXITCODE
