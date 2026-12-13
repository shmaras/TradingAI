param(
    [ValidateSet('Collect','Report','Alerts','Acknowledge','History')][string]$Action='Report',
    [string]$Through=''
)
$ErrorActionPreference='Stop'
$stage='startup'
$store=$null
$lock=$null
$root=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'TradingAI-Live'
try {
    . "$PSScriptRoot\src\Practice.ps1"
    . "$PSScriptRoot\src\Analysis.ps1"
    [System.Threading.Thread]::CurrentThread.CurrentCulture=[Globalization.CultureInfo]::InvariantCulture
    Add-Type -Path "$PSScriptRoot\src\History.cs" -ReferencedAssemblies System.Security,System
    function Publish-Text($Path,$Text) {
        $temp=$Path+'.'+[guid]::NewGuid()
        [IO.File]::WriteAllText($temp,$Text,[Text.UTF8Encoding]::new($false))
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($temp,$Path,[NullString]::Value) }
        else { [IO.File]::Move($temp,$Path) }
    }
    $stage='history'
    $store=[PortfolioStore]::new((Join-Path $root 'history.sqlite'))
    $cursor=Join-Path $root 'seen.txt'
    if ($Action -eq 'Collect') {
        $stage='collector lock'
        $lock=[IO.File]::Open((Join-Path $root 'collect.lock'),'OpenOrCreate','ReadWrite','None')
        $previous=$store.Latest() | ConvertFrom-Json
        if ($previous -and ([datetimeoffset]::UtcNow-[datetimeoffset]::Parse($previous.utc)).TotalSeconds -lt 8) { return }
        $stage='live credentials'
        $auth=Read-PracticeKey (Join-Path $root 'live.dpapi')
        $stage='live read'
        [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
        $client=New-PracticeClient
        try { $s=Get-PracticeSnapshot $client $auth -Live -Detailed }
        finally { $client.Dispose(); $auth=$null }
        $stage='analysis'
        $daily=@($store.Daily() | ConvertFrom-Json)
        Add-PortfolioRisk $s $previous $daily
        $stage='database write'
        $store.Save($s.utc,$s.day,($s | ConvertTo-Json -Depth 6 -Compress))
        $stage='publishing'
        $reports=[IO.Directory]::CreateDirectory((Join-Path $root 'reports')).FullName
        $report=Get-SafeReport $s
        Publish-Text (Join-Path $reports ($s.day+'.json')) ($report | ConvertTo-Json -Depth 6)
        $points=@(foreach ($d in ($daily + @($s))) {
            if ($d.day -ne $s.day -or $d.utc -eq $s.utc) { [ordered]@{day=$d.day;value=$d.totalValue} }
        })
        $json=@{report=$report;points=$points} | ConvertTo-Json -Depth 7 -Compress
        $template=[IO.File]::ReadAllText("$PSScriptRoot\src\Dashboard.html")
        Publish-Text (Join-Path $root 'Dashboard.html') ($template.Replace('__PORTFOLIO__',$json.Replace('<','\u003c')))
        Write-PracticeEvent $root 'portfolio collected'
        "Snapshot stored $($s.utc)"
    } elseif ($Action -eq 'History') {
        $store.Daily() | ConvertFrom-Json | Select-Object day,totalValue,currency,pnl,drawdown | ConvertTo-Json
    } else {
        $latest=$store.Latest() | ConvertFrom-Json
        if (!$latest) { throw 'No data' }
        $age=[math]::Round(([datetimeoffset]::UtcNow-[datetimeoffset]::Parse($latest.utc)).TotalMinutes,1)
        if ($Action -eq 'Report') {
            $report=Get-SafeReport $latest
            $report | Add-Member NoteProperty ageMinutes $age
            $report | ConvertTo-Json -Depth 6
        } else {
            $seen=''
            if (Test-Path -LiteralPath $cursor) { $seen=[IO.File]::ReadAllText($cursor) }
            $batch=@($store.Since($seen) | ConvertFrom-Json)
            $last=$seen
            if ($batch.Count) { $last=$batch[-1].utc }
            if ($Action -eq 'Acknowledge') {
                if (!$Through -or $Through -lt $seen -or $Through -gt $last -or $Through -notmatch '^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{7}Z$') { throw 'Bad timestamp' }
                Publish-Text $cursor $Through
            } else {
                $events=@(foreach ($item in $batch) {
                    foreach ($event in $item.events) { "$($item.utc) $event" }
                })
                [ordered]@{stale=($age -gt 35 -or $age -lt 0);ageMinutes=$age;through=$last;events=$events} | ConvertTo-Json
            }
        }
    }
} catch {
    $msg='Monitor failed during '+$stage
    if ($_.Exception.Message -cmatch '^HTTP [0-9]{3}$|^Different account$') { $msg+=' '+$_.Exception.Message }
    $msg+=' (line '+$_.InvocationInfo.ScriptLineNumber+')'
    try { Write-PracticeEvent $root $msg } catch {}
    [Console]::Error.WriteLine($msg)
    exit 1
} finally {
    if ($null -ne $store) { $store.Dispose() }
    if ($null -ne $lock) { $lock.Dispose() }
}
