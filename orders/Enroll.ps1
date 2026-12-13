param([switch]$SelfTest)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Security
[Windows.Forms.Application]::EnableVisualStyles()
$target=Join-Path $env:USERPROFILE 'TradingAI-Orders\orders.dpapi'
$form=New-Object Windows.Forms.Form
$form.Text='TradingAI | Live orders | Separate key'
$form.Font=New-Object Drawing.Font('Segoe UI',10)
$form.ClientSize=New-Object Drawing.Size(555,415)
$form.StartPosition='CenterScreen'
$form.FormBorderStyle='FixedDialog'
$form.MaximizeBox=$false
function Add-Control($type,$text,$y,$height) {
    $c=New-Object "Windows.Forms.$type"
    $c.SetBounds(20,$y,515,$height)
    $c.Text=$text
    $form.Controls.Add($c)
    $c
}
$intro=Add-Control Label 'Use a new live key only. Revoke exposed keys first. Required permissions include Account, Portfolio, Metadata, Orders read and execute, and Order history. Execution permission applies to the whole broker account.' 14 95
$l1=Add-Control Label 'New API key' 112 26
$keyBox=Add-Control TextBox '' 139 27
$l2=Add-Control Label 'New API secret' 177 26
$secretBox=Add-Control TextBox '' 204 27
$keyBox.UseSystemPasswordChar=$true
$secretBox.UseSystemPasswordChar=$true
$check=Add-Control CheckBox 'I understand this key allows real orders. Saving submits no order.' 241 44
$save=Add-Control Button 'Save separate live order key' 295 42
$save.Enabled=$false
$check.Add_CheckedChanged({ $save.Enabled=$check.Checked })
$status=Add-Control Label 'Never enter these values into chat. Protect your Windows account.' 350 60
$save.Add_Click({
    try {
        if (!$check.Checked -or $keyBox.Text.Trim() -notmatch '\A[!-9;-~]+\z' -or $secretBox.Text.Trim() -notmatch '\A[!-~]+\z') {throw 'Bad entry'}
        $bytes=[Text.Encoding]::UTF8.GetBytes($keyBox.Text.Trim()+':'+$secretBox.Text.Trim())
        try { $cipher=[Security.Cryptography.ProtectedData]::Protect($bytes,$null,'CurrentUser') }
        finally { [array]::Clear($bytes,0,$bytes.Length) }
        $tmp=$target+'.'+[guid]::NewGuid()
        [IO.File]::WriteAllBytes($tmp,$cipher)
        if ([IO.File]::Exists($target)) { [IO.File]::Replace($tmp,$target,[NullString]::Value) }
        else { [IO.File]::Move($tmp,$target) }
        $status.Text='Encrypted key saved. Return to the chat for a read-only check.'
    } catch { $status.Text='Key not saved. Check both entries and your Windows profile.' }
    finally { $keyBox.Clear(); $secretBox.Clear(); $check.Checked=$false }
})
try {
    if ($SelfTest) {
        if (!$keyBox.UseSystemPasswordChar -or !$secretBox.UseSystemPasswordChar -or $save.Enabled) {throw 'Invalid form'}
        'PASS masked separate setup and opt-in'
    } else { [void]$form.ShowDialog() }
} finally { $form.Dispose() }
