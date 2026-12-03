import os
from pathlib import Path
import subprocess
import tempfile
import unittest

TOOLS = Path(__file__).parents[1] / 'tools/deployment'


@unittest.skipUnless(os.name == 'nt', 'Windows TLS and WSL environment wrapper')
class PublicationTlsTests(unittest.TestCase):
    def test_policy_collection_does_not_emit_index(self):
        source = (TOOLS / 'publication_tls.ps1').read_text()
        line = next(line.strip() for line in source.splitlines()
                    if 'ApplicationPolicy.Add(' in line)
        script = "$chain = [Security.Cryptography.X509Certificates.X509Chain]::new(); "
        script += "$result = @(& { " + line + "; 'certificate' }); "
        script += "if ($result.Count -ne 1 -or $result[0] -ne 'certificate') { exit 1 }; $chain.Dispose()"
        result = subprocess.run(['powershell', '-NoProfile', '-Command', script],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_trust_preparation_forwarding_failure_and_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'Activate-Area52.ps1').write_bytes((TOOLS / 'Activate-Area52.ps1').read_bytes())
            (root / 'publication_tls.ps1').write_text(
                (TOOLS / 'publication_tls.ps1').read_text() + '''
function Get-Area52PublicationAuthorities {
    param([string]$HostName)
    $global:hosts += $HostName
    if ($global:rejectTrust) { throw 'fixture rejected certificate' }
    if ($global:emptyTrust) { return }
    'ZmFrZS1jZXJ0'
}
''')
            (root / 'package.json').write_text('{"publish":[{}],"requires_client_closed":false}')
            script = root / 'test.ps1'
            script.write_text(r'''
$ErrorActionPreference = 'Stop'
function require($value, $message) { if (-not $value) { throw $message } }
$env:SSL_CERT_FILE = 'previous-ca.pem'
$env:WSLENV = 'OTHER/u:SSL_CERT_FILE/p'
$global:rejectTrust = $false
$global:failRunner = $false
$global:hosts = @()
$global:ran = 0
function wsl.exe {
    $global:LASTEXITCODE = 0
    if ($args -contains 'wslpath') { return 'fixture-linux-path' }
    $global:ran++
    require (Test-Path -LiteralPath $env:SSL_CERT_FILE) 'No forwarded CA bundle'
    require ($env:WSLENV -eq 'OTHER/u:SSL_CERT_FILE') 'Wrong cross-boundary environment'
    $global:bundle = $env:SSL_CERT_FILE
    require ((Get-Content -LiteralPath $global:bundle -Raw) -match 'BEGIN CERTIFICATE') 'Missing PEM'
    if ($global:failRunner) { $global:LASTEXITCODE = 1 }
}
$wrapper = Join-Path $PSScriptRoot 'Activate-Area52.ps1'
$package = Join-Path $PSScriptRoot 'package.json'
foreach ($failure in @($false, $true)) {
    $global:failRunner = $failure
    $caught = $false
    try { & $wrapper -Package $package -CheckOnly -ResumePublish } catch { $caught = $true }
    require ($caught -eq $failure) 'Runner outcome not propagated'
    require ($env:SSL_CERT_FILE -eq 'previous-ca.pem') 'CA environment not restored'
    require ($env:WSLENV -eq 'OTHER/u:SSL_CERT_FILE/p') 'WSL environment not restored'
    require (-not (Test-Path -LiteralPath $global:bundle)) 'Temporary CA remains'
}
require ($global:hosts.Count -eq 10) 'All publication hosts not checked on each run'
require ($global:ran -eq 2) 'Wrong runner count'
require ($global:hosts -contains 'uploads.github.com') 'Release upload host missing'
$global:rejectTrust = $true
$caught = $false
try { & $wrapper -Package $package -CheckOnly } catch { $caught = $true }
require $caught 'Invalid chain accepted'
require ($global:ran -eq 2) 'Runner reached after TLS failure'
require ($env:SSL_CERT_FILE -eq 'previous-ca.pem') 'Trust failure lost prior environment'
require ($env:WSLENV -eq 'OTHER/u:SSL_CERT_FILE/p') 'Trust failure lost WSL environment'
$global:rejectTrust = $false
$global:emptyTrust = $true
$caught = $false
try { & $wrapper -Package $package -CheckOnly } catch { $caught = $true }
require $caught 'Empty certificate chain accepted'
require ($global:ran -eq 2) 'Runner reached after empty chain'
Write-Output 'PASS offline TLS setup, forwarding, rejection, runner failure, cleanup and resume'
''')
            result = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                     '-File', str(script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
