param([switch]$SelfTest)
. "$PSScriptRoot\src\Practice.ps1"
Add-Type -AssemblyName System.Windows.Forms
[Windows.Forms.Application]::EnableVisualStyles()
$folder=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'TradingAI-Live'
$path=Join-Path $folder 'live.dpapi'
$form=New-Object Windows.Forms.Form
$form.Text='Trading 212  |  LIVE  |  Read only'
$form.Font=New-Object Drawing.Font('Segoe UI',10)
$form.ClientSize=New-Object Drawing.Size(550,385)
$form.StartPosition='CenterScreen'
$form.FormBorderStyle='FixedDialog'
$form.MaximizeBox=$false
function Add-Field($type,$caption,$top,$height=27) {
    $control=New-Object "Windows.Forms.$type"
    $control.SetBounds(22,$top,506,$height)
    $control.Text=$caption
    $form.Controls.Add($control)
    $control
}
$intro=Add-Field Label 'Revoke the exposed pair first. Use a NEW live key with only Account and Portfolio read permissions.' 16 49
$label1=Add-Field Label 'API key' 70
$keyBox=Add-Field TextBox '' 95
$label2=Add-Field Label 'API secret' 133
$secretBox=Add-Field TextBox '' 158
$keyBox.UseSystemPasswordChar=$true
$secretBox.UseSystemPasswordChar=$true
$save=Add-Field Button 'Save encrypted keys' 205 39
$view=Add-Field Button 'Read live balances and positions' 252 39
$status=Add-Field Label 'Saving is local. Only the Read button contacts Trading 212.' 308 65
$view.Enabled=[IO.File]::Exists($path)
$save.Add_Click({
    try {
        if (!$keyBox.Text.Trim() -or !$secretBox.Text.Trim()) { $status.Text='Paste both values first.'; return }
        [void][IO.Directory]::CreateDirectory($folder)
        Save-PracticeKey $path (ConvertTo-SecureString $keyBox.Text.Trim() -AsPlainText -Force) (ConvertTo-SecureString $secretBox.Text.Trim() -AsPlainText -Force)
        $view.Enabled=$true
        $status.Text='Saved locally. Click Read to verify the live account.'
    } catch { $status.Text='Could not save. Check both values and Windows profile access.' }
    finally { $keyBox.Clear(); $secretBox.Clear() }
})
$view.Add_Click({
    if ($keyBox.Text -or $secretBox.Text) { $status.Text='Save or clear both fields before reading.'; return }
    $form.UseWaitCursor=$true
    try {
        [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
        $client=New-PracticeClient
        try { $data=Get-PracticeSnapshot $client (Read-PracticeKey $path) -Live }
        finally { $client.Dispose() }
        Write-PracticeEvent $folder 'live snapshot succeeded'
        $status.Text='Live account verified. No orders submitted.'
        $dialog=New-Object Windows.Forms.Form
        $dialog.Text='Live account | Read only'
        $dialog.ClientSize=New-Object Drawing.Size(600,450)
        $output=New-Object Windows.Forms.TextBox
        $output.Multiline=$true
        $output.ReadOnly=$true
        $output.Dock='Fill'
        $output.ScrollBars='Vertical'
        $output.Text=($data | ConvertTo-Json -Depth 5)
        $dialog.Controls.Add($output)
        [void]$dialog.ShowDialog($form)
        $dialog.Dispose()
    } catch {
        $status.Text='Read failed. Check network, saved keys and permissions.'
        if ($_.Exception.Message -cmatch '^HTTP [0-9]{3}$') { $status.Text+=' '+$_.Exception.Message }
        try { Write-PracticeEvent $folder $status.Text } catch {}
    } finally { $form.UseWaitCursor=$false }
})
try {
    if ($SelfTest) {
        if (!$keyBox.UseSystemPasswordChar -or !$secretBox.UseSystemPasswordChar) { throw 'Masking failed' }
        'PASS live form and masked fields'
    } else { [void]$form.ShowDialog() }
} finally { $form.Dispose() }
