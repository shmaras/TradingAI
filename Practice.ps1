param([ValidateSet('Setup','Snapshot')][string]$Action='Snapshot')
$ErrorActionPreference='Stop'
$stage='initialization'
try {
    . "$PSScriptRoot\src\Practice.ps1"
    $folder=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'TradingAI-Practice'
    [void][IO.Directory]::CreateDirectory($folder)
    $path=Join-Path $folder 'practice.dpapi'
    $stage='credentials'
    if ($Action -eq 'Setup') {
        $key=Read-Host 'Practice API key' -AsSecureString
        $secret=Read-Host 'Practice API secret' -AsSecureString
        Save-PracticeKey $path $key $secret
        Write-PracticeEvent $folder 'credentials saved'
        'Saved encrypted practice credentials.'
    } else {
        $auth=Read-PracticeKey $path
        $stage='request or response validation'
        [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
        $client=New-PracticeClient
        try { $result=Get-PracticeSnapshot $client $auth }
        finally { $client.Dispose() }
        $stage='logging'
        Write-PracticeEvent $folder 'snapshot succeeded'
        $result | ConvertTo-Json -Depth 5
    }
} catch {
    $message='Failure during '+$stage
    if ($_.Exception.Message -cmatch '^HTTP [0-9]{3}$') { $message+=' '+$_.Exception.Message }
    try { Write-PracticeEvent $folder $message } catch {}
    [Console]::Error.WriteLine($message)
    exit 1
}
