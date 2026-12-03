$Area52KeepaliveName = 'Area52 dml-arch Keepalive'
$Area52KeepaliveArgs = '-d dml-arch --exec /usr/bin/env --argv0=area52-dml-arch-keepalive /usr/bin/sleep infinity'
function Assert-Area52Keepalive {
    $task = Get-ScheduledTask -TaskPath '\' -TaskName $Area52KeepaliveName -ErrorAction Stop
    $actions = @($task.Actions)
    if (!$task.Settings.Enabled -or $task.State -ne 'Running' -or $actions.Count -ne 1 -or
        $actions[0].Execute -ne "$env:SystemRoot\System32\wsl.exe" -or $actions[0].Arguments -cne $Area52KeepaliveArgs) {
        throw 'Area52 independent WSL keepalive is stopped or its task definition differs.'
    }
    & "$env:SystemRoot\System32\wsl.exe" -d dml-arch --exec /usr/bin/pgrep -f -x 'area52-dml-arch-keepalive infinity' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Area52 independent WSL keepalive process is missing in dml-arch.' }
}
