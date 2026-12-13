Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Net.Http
Add-Type -AssemblyName System.Security

function Save-PracticeKey($Path, [securestring]$Key, [securestring]$Secret) {
    $id = [pscredential]::new('key',$Key).GetNetworkCredential().Password
    $token = [pscredential]::new('secret',$Secret).GetNetworkCredential().Password
    if ($id -notmatch '^[!-9;-~]+$' -or $token -notmatch '^[!-~]+$') { throw 'Invalid input' }
    $bytes = [Text.Encoding]::UTF8.GetBytes($id + ':' + $token)
    try {
        $cipher = [Security.Cryptography.ProtectedData]::Protect($bytes,$null,'CurrentUser')
        $temp = $Path + '.' + [guid]::NewGuid()
        [IO.File]::WriteAllBytes($temp,$cipher)
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($temp,$Path,$Path+'.bak'); [IO.File]::Delete($Path+'.bak') }
        else { [IO.File]::Move($temp,$Path) }
    } finally { [Array]::Clear($bytes,0,$bytes.Length) }
}

function Read-PracticeKey($Path) {
    $bytes = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($Path),$null,'CurrentUser')
    try { [Convert]::ToBase64String($bytes) }
    finally { [Array]::Clear($bytes,0,$bytes.Length) }
}

function New-PracticeClient {
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $handler.UseCookies = $false
    $handler.UseProxy = $false
    $client = [Net.Http.HttpClient]::new($handler)
    $client.Timeout = [timespan]::FromSeconds(15)
    $client.MaxResponseContentBufferSize = 4194304
    $client
}

function Get-PracticeData($Client,[ValidateSet('account/summary','positions')] [string]$Route,$Auth,[switch]$Live) {
    $base = 'https://demo.trading212.com/api/v0/equity/'
    if ($Live) { $base = 'https://live.trading212.com/api/v0/equity/' }
    $request = [Net.Http.HttpRequestMessage]::new([Net.Http.HttpMethod]::Get,
        ($base+$Route))
    try {
        $request.Headers.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new('Basic',$Auth)
        $response = $Client.SendAsync($request).GetAwaiter().GetResult()
        try {
            if ([int]$response.StatusCode -ne 200) { throw ('HTTP '+[int]$response.StatusCode) }
            $raw = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult().Trim()
            if ($Route -eq 'positions') {
                if (!$raw.StartsWith('[')) { throw 'Invalid response' }
            } elseif (!$raw.StartsWith('{')) { throw 'Invalid response' }
            ConvertFrom-Json -InputObject $raw -ErrorAction Stop
        } finally { $response.Dispose() }
    } finally { $request.Dispose() }
}

function Get-Amount($Value) {
    if ($Value -isnot [int] -and $Value -isnot [long] -and $Value -isnot [double] -and $Value -isnot [decimal]) { throw 'Invalid response' }
    [decimal]$Value
}

function Get-PracticeSnapshot($Client,$Auth,[switch]$Live,[switch]$Detailed) {
    $a = Get-PracticeData $Client 'account/summary' $Auth -Live:$Live
    if ($a.currency -cnotmatch '^[A-Z]{3}$') { throw 'Invalid response' }
    $rows = @(foreach ($p in (Get-PracticeData $Client 'positions' $Auth -Live:$Live)) {
        if ($p.instrument.ticker -notmatch '^[a-z0-9_.-]{1,64}$') { throw 'Invalid response' }
        $row=[ordered]@{ ticker=$p.instrument.ticker; quantity=Get-Amount $p.quantity
            value=Get-Amount $p.walletImpact.currentValue }
        if ($Detailed) {
            if ($p.walletImpact.currency -cne $a.currency) { throw 'Currency mismatch' }
            $row.pnl=Get-Amount $p.walletImpact.unrealizedProfitLoss
            $row.cost=Get-Amount $p.walletImpact.totalCost
        }
        $row
    })
    $snapshot=[ordered]@{ utc=[datetime]::UtcNow.ToString('o'); currency=$a.currency
        totalValue=Get-Amount $a.totalValue; availableToTrade=Get-Amount $a.cash.availableToTrade
        reservedForOrders=Get-Amount $a.cash.reservedForOrders; inPies=Get-Amount $a.cash.inPies
        positions=$rows }
    if ($Detailed) {
        $snapshot.account=Get-Amount $a.id
        $snapshot.pnl=Get-Amount $a.investments.unrealizedProfitLoss
        $snapshot.invested=Get-Amount $a.investments.currentValue
    }
    $snapshot
}

function Write-PracticeEvent($Folder,$Event) {
    $now = [datetime]::UtcNow
    $log = Join-Path $Folder ($now.ToString('yyyy-MM')+'.log')
    [IO.File]::AppendAllText($log,$now.ToString('o')+' '+$Event+[Environment]::NewLine)
}
