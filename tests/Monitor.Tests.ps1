. "$PSScriptRoot\..\src\Analysis.ps1"
Add-Type -Path "$PSScriptRoot\..\src\History.cs" -ReferencedAssemblies System.Security,System
function New-TestReading($Utc,$Total,$Value) {
    [ordered]@{ utc=$Utc;totalValue=[decimal]$Total;invested=$Value;currency='GBP';account=123456
        availableToTrade=$Total-$Value;reservedForOrders=0;inPies=0;pnl=$Value-50
        positions=@([ordered]@{ticker='SYNTH_EQ';value=$Value;quantity=2;cost=50;pnl=$Value-50}) }
}
Assert-True ((Get-LondonDay '2026-06-10T23:10:00Z') -eq '2026-06-11')
$a=New-TestReading '2026-01-01T23:50:00Z' 100 50
Add-PortfolioRisk $a $null @()
Assert-True ($a.flags.Count -eq 1 -and $a.events.Count -eq 1 -and $null -eq $a.volatility)
$b=New-TestReading '2026-01-02T00:05:00Z' 100 50
Add-PortfolioRisk $b $a @($a)
Assert-True ($b.flags.Count -eq 1 -and $b.events.Count -eq 0 -and $b.dayPct -eq 0)
$c=New-TestReading '2026-01-02T00:55:00Z' 90 30
Add-PortfolioRisk $c $b @($a,$b)
Assert-True ($c.drawdown -eq -10 -and $c.stepPct -eq -10 -and $c.dayPct -eq -10)
Assert-True ($c.events.Count -eq 5 -and $c.positions[0].pnlPct -eq -40)
Assert-True (!(Get-SafeReport $c).PSObject.Properties['account'])
$d=New-TestReading '2026-01-02T01:10:00Z' 0 0
$d.positions=@()
$d.account=99
Assert-Fails { Add-PortfolioRisk $d $c @() } 'Different account'
$d.account=$c.account
Add-PortfolioRisk $d $c @()
Assert-True ($d.drawdown -eq -100 -and $d.positions.Count -eq 0)
$series=@(1..6 | ForEach-Object {
    [pscustomobject]@{day=('2026-02-0'+$_);totalValue=if ($_ -eq 6) { 110 } else { 100 }}
})
Assert-True ((Get-Volatility $series) -eq 4.472)
$series[-1].day='2026-02-07'
Assert-True ($null -eq (Get-Volatility $series))
'PASS day boundaries, volatility, gaps, drawdown, alerts, empty accounts and identity guard'
$dbFile=Join-Path ([IO.Path]::GetTempPath()) (([guid]::NewGuid().ToString())+'.sqlite')
$db=[PortfolioStore]::new($dbFile)
try {
    foreach ($sample in $a,$b,$c) { $db.Save($sample.utc,$sample.day,($sample | ConvertTo-Json -Depth 6)) }
    $results=@($db.Daily() | ConvertFrom-Json)
    Assert-True ($results.Count -eq 2 -and $results[1].totalValue -eq 90)
    Assert-True ($db.Since($a.utc).Length -eq 2)
    Assert-True (($db.Latest() | ConvertFrom-Json).positions[0].ticker -eq 'SYNTH_EQ')
    Assert-Fails { $db.Save($c.utc,$c.day,'{}') } '*SQLite*'
    $db.Dispose()
    Assert-True (![Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($dbFile)).Contains('SYNTH_EQ'))
} finally {
    $db.Dispose()
    [IO.File]::Delete($dbFile)
}
'PASS encrypted SQLite, latest reading, daily selection, event cursor and duplicate protection'
