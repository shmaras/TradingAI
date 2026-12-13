$ErrorActionPreference='Stop'
$pkg=Get-AppxPackage 'OpenAI.CodexPrimaryRuntime*' | Sort-Object Version -Descending | Select-Object -First 1
$python=Join-Path $pkg.InstallLocation 'dependencies\python\python.exe'
foreach ($file in 'study','bots','controls','report','test_study') {
    & $python -I "$PSScriptRoot\validation\$file.py"
    if ($LASTEXITCODE) { throw "Replay stopped in $file" }
}
