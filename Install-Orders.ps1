$ErrorActionPreference='Stop'
$pkg=Get-AppxPackage 'OpenAI.CodexPrimaryRuntime*' | Sort-Object Version -Descending | Select-Object -First 1
$python=Join-Path $pkg.InstallLocation 'dependencies\python\python.exe'
& $python -I "$PSScriptRoot\orders\test_gateway.py"
if ($LASTEXITCODE) { throw 'Order safety checks failed' }
& $python -I "$PSScriptRoot\orders\test_activity.py"
if ($LASTEXITCODE) { throw 'Activity checks failed' }
$root=Join-Path $env:USERPROFILE 'TradingAI-Orders'
[void][IO.Directory]::CreateDirectory($root)
$acl=New-Object Security.AccessControl.DirectorySecurity
$acl.SetAccessRuleProtection($true,$false)
foreach ($sid in @([Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544')) {
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        [Security.Principal.SecurityIdentifier]::new($sid),'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
}
[IO.Directory]::SetAccessControl($root,$acl)
foreach ($file in 'Enroll.ps1','OrderSetup.cmd','Operator.ps1','gateway.py','activity.py','Activity.ps1') {
    Copy-Item -LiteralPath "$PSScriptRoot\orders\$file" -Destination "$root\$file" -Force
}
& "$root\Enroll.ps1" -SelfTest
& $python -I "$root\gateway.py" init
if ($LASTEXITCODE) { throw 'Initialisation failed' }
& $python -I "$root\gateway.py" status
exit $LASTEXITCODE
