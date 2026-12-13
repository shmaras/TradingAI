. "$PSScriptRoot\..\src\Practice.ps1"
function Assert-True($Condition) { if (!$Condition) { throw 'Assertion failed' } }
function Assert-Fails($Block,$Expected) {
    try { & $Block | Out-Null } catch { if ($_.Exception.Message -notlike $Expected) { throw "Expected $Expected got $($_.Exception.Message)" }; return }
    throw 'Expected failure'
}
$dir=[IO.Directory]::CreateDirectory((Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))).FullName
$file=Join-Path $dir 'test.dpapi'
try {
    $fake=ConvertTo-SecureString 'synthetic' -AsPlainText -Force
    1..2 | ForEach-Object { Save-PracticeKey $file $fake $fake }
    Assert-True ((Read-PracticeKey $file) -ceq [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('synthetic:synthetic')))
    Assert-True (![Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($file)).Contains('synthetic'))
    [IO.File]::WriteAllBytes($file,[byte[]](1,2))
    Assert-Fails { Read-PracticeKey $file } '*'
    Write-PracticeEvent $dir 'snapshot succeeded'
    Assert-True ((Get-Content "$dir\*.log") -match 'snapshot succeeded')
} finally {
    Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
    Get-ChildItem $dir -Filter '*.log' | Remove-Item
    [IO.Directory]::Delete($dir)
}
'PASS encryption, rotation, corruption and logging'
$mock=[pscustomobject]@{status=200; body='[]'; calls=0}
$mock | Add-Member ScriptMethod SendAsync {
    param($r)
    $this.calls++
    Assert-True ($r.Method.Method -eq 'GET')
    Assert-True ($r.Headers.Authorization.ToString() -ceq 'Basic fake')
    $expectedHost=if ($this.calls -gt 2 -and $this.calls -le 4) { 'live.trading212.com' } else { 'demo.trading212.com' }
    Assert-True ($r.RequestUri.Host -eq $expectedHost)
    $body=switch -Exact ($r.RequestUri.AbsoluteUri.Replace('live.trading212.com','demo.trading212.com')) {
        'https://demo.trading212.com/api/v0/equity/account/summary' { '{"id":101,"currency":"GBP","totalValue":10,"investments":{"currentValue":3,"unrealizedProfitLoss":-1},"cash":{"availableToTrade":2.5,"inPies":0,"reservedForOrders":1}}' }
        'https://demo.trading212.com/api/v0/equity/positions' { $this.body }
        default { throw 'Unexpected URL' }
    }
    $response=[Net.Http.HttpResponseMessage]::new([Enum]::ToObject([Net.HttpStatusCode],[int]$this.status))
    $response.Content=[Net.Http.StringContent]::new($body)
    [Threading.Tasks.Task[Net.Http.HttpResponseMessage]]::FromResult($response)
}
$s=Get-PracticeSnapshot $mock fake
Assert-True ($s.positions.Count -eq 0 -and $s.availableToTrade -eq 2.5 -and $mock.calls -eq 2)
$mock.body='[{"instrument":{"ticker":"TEST_EQ"},"quantity":0.25,"walletImpact":{"currency":"GBP","totalCost":4,"unrealizedProfitLoss":-1,"currentValue":3}}]'
$s=Get-PracticeSnapshot $mock fake -Live -Detailed
Assert-True ($s.account -eq 101 -and $s.positions[0].pnl -eq -1 -and $s.positions[0].cost -eq 4)
Assert-True ($s.positions.Count -eq 1 -and $s.positions[0].quantity -eq 0.25)
'PASS demo and live GET requests, balances, P/L, empty and fractional holdings'
Assert-Fails { Get-PracticeData $mock orders fake } '*Route*'
$mock.body='{}'
Assert-Fails { Get-PracticeSnapshot $mock fake } 'Invalid response'
foreach ($code in 302,401,403,429,500) {
    $mock.status=$code
    Assert-Fails { Get-PracticeSnapshot $mock fake } "HTTP $code"
}
'PASS route restriction, invalid shape and HTTP failures'
. "$PSScriptRoot\Monitor.Tests.ps1"



