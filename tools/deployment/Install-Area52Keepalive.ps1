#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'realm_keepalive.ps1')
$existing = @(Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -eq $Area52KeepaliveName)
if (!$existing.Count) {
    $owner = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $principal = New-ScheduledTaskPrincipal -UserId $owner -LogonType S4U -RunLevel Limited
    $action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\wsl.exe" -Argument $Area52KeepaliveArgs
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $Area52KeepaliveName -Principal $principal -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) -Settings $settings -Description 'Keep the Area 52 WSL realm host open independently of catalog and deployment processes.' | Out-Null
} elseif ($existing[0].Actions.Execute -ne "$env:SystemRoot\System32\wsl.exe" -or $existing[0].Actions.Arguments -cne $Area52KeepaliveArgs) {
    throw 'An unrelated task already uses the keepalive name.'
}
if ((Get-ScheduledTask -TaskName $Area52KeepaliveName).State -ne 'Running') { Start-ScheduledTask -TaskName $Area52KeepaliveName }
for ($attempt = 0; $attempt -lt 20; $attempt++) {
    try { Assert-Area52Keepalive; return } catch { if ($attempt -eq 19) { throw }; Start-Sleep -Seconds 1 }
}
