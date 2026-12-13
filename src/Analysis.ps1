$london=[TimeZoneInfo]::FindSystemTimeZoneById('GMT Standard Time')
function Get-LondonDay([string]$Utc) {
    [TimeZoneInfo]::ConvertTime([datetimeoffset]::Parse($Utc),$london).ToString('yyyy-MM-dd')
}

function Get-Change($Value,$Basis) {
    if ($null -ne $Basis -and $Basis -gt 0) { [math]::Round(([decimal]$Value/$Basis-1)*100,4) }
}

# Sample standard deviation of consecutive completed London day-end observations.
function Get-Volatility($Days) {
    $changes=@(for ($i=1;$i -lt $Days.Count;$i++) {
        if (([datetime]$Days[$i].day - [datetime]$Days[$i-1].day).Days -eq 1) {
            Get-Change $Days[$i].totalValue $Days[$i-1].totalValue
        }
    })
    if ($changes.Count -lt 5) { return }
    $mean=($changes | Measure-Object -Average).Average
    $sum=0
    foreach ($x in $changes) { $sum+=[math]::Pow(($x-$mean),2) }
    [math]::Round([math]::Sqrt($sum/($changes.Count-1)),3)
}

function Add-PortfolioRisk($Sample,$Previous,$Daily) {
    $Sample.day=Get-LondonDay $Sample.utc
    $Sample.peak=$Sample.totalValue
    $Sample.stepPct=$null
    $Sample.dayPct=$null
    $Sample.gapMinutes=$null
    $priorFlags=@()
    if ($null -ne $Previous) {
        if ($Previous.account -ne $Sample.account -or $Previous.currency -cne $Sample.currency) { throw 'Different account' }
        $gap=([datetimeoffset]::Parse($Sample.utc)-[datetimeoffset]::Parse($Previous.utc)).TotalMinutes
        if ($gap -le 0) { throw 'Clock mismatch' }
        $Sample.gapMinutes=[math]::Round($gap,1)
        $Sample.stepPct=Get-Change $Sample.totalValue $Previous.totalValue
        $Sample.peak=[math]::Max([decimal]$Previous.peak,[decimal]$Sample.totalValue)
        $priorFlags=@($Previous.flags)
    }
    $Sample.drawdown=Get-Change $Sample.totalValue $Sample.peak
    $closed=@($Daily | Where-Object { $_.day -lt $Sample.day } | Select-Object -Last 31)
    if ($closed.Count -and ([datetime]$Sample.day - [datetime]$closed[-1].day).Days -eq 1) {
        $Sample.dayPct=Get-Change $Sample.totalValue $closed[-1].totalValue
    }
    $Sample.volatility=Get-Volatility $closed
    $flags=@()
    $events=@()
    $sum=[decimal]0
    foreach ($row in $Sample.positions) {
        $sum+=$row.value
        $row.weight=$null
        if ($Sample.totalValue -gt 0) { $row.weight=[math]::Round($row.value/$Sample.totalValue*100,4) }
        if ($row.weight -ge 40) { $flags+="Heavy allocation | $($row.ticker) at least 40%" }
        $row.pnlPct=Get-Change ($row.cost+$row.pnl) $row.cost
    }
    $Sample.positions=@($Sample.positions | Sort-Object { $_.value } -Descending)
    if ([math]::Abs($sum-$Sample.invested) -gt [math]::Max(1.0,[double]$Sample.invested*0.001)) {
        $flags+='Position values differ from summary. Recheck the next reading.'
    }
    if ($null -ne $Sample.drawdown -and $Sample.drawdown -le -5) { $flags+='Account at least 5% below recorded peak' }
    if ($Sample.volatility -ge 3) { $flags+='Daily account volatility at least 3%' }
    if ($null -ne $Sample.dayPct -and [math]::Abs($Sample.dayPct) -ge 3) {
        if ($Sample.dayPct -lt 0) { $flags+='Account down at least 3% today' }
        else { $flags+='Account up at least 3% today' }
    }
    foreach ($flag in $flags) { if ($flag -notin $priorFlags) { $events+="New | $flag" } }
    foreach ($flag in $priorFlags) { if ($flag -notin $flags) { $events+="Cleared | $flag" } }
    if ($null -ne $Sample.stepPct -and [math]::Abs($Sample.stepPct) -ge 2) {
        $events+="Account change $($Sample.stepPct)% in $($Sample.gapMinutes) min"
    }
    if ($Sample.gapMinutes -gt 35) { $events+="Collection resumed after $($Sample.gapMinutes) min" }
    $Sample.flags=$flags
    $Sample.events=$events
}

function Get-SafeReport($Sample) {
    # Explicit allowlist excludes broker account identifiers.
    [pscustomobject]@{
        utc=$Sample.utc; day=$Sample.day; currency=$Sample.currency; totalValue=$Sample.totalValue
        availableToTrade=$Sample.availableToTrade; invested=$Sample.invested; pnl=$Sample.pnl
        reservedForOrders=$Sample.reservedForOrders; inPies=$Sample.inPies; positions=$Sample.positions
        drawdown=$Sample.drawdown; dayPct=$Sample.dayPct; volatility=$Sample.volatility
        stepPct=$Sample.stepPct; gapMinutes=$Sample.gapMinutes; peak=$Sample.peak
        flags=$Sample.flags; events=$Sample.events
    }
}
