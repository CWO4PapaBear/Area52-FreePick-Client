import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

TOOLS=Path(__file__).resolve().parents[1]/'tools/deployment'


@unittest.skipUnless(os.name=='nt','Windows wrapper')
class WrapperTests(unittest.TestCase):
    def test_checkonly_resume_execution_and_failure_routing(self):
        self.check_target('client_release')

    def test_cloud_checkonly_resume_execution_and_failure_routing(self):
        self.check_target('cloud_release')

    def check_target(self, target):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);stub=root/'python-stub.ps1'
            original=(TOOLS/'Activate-Area52.ps1').read_text()
            source=original.replace("'C:\\Users\\danie\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\python\\python.exe'", "'"+str(stub)+"'")
            (root/'Activate-Area52.ps1').write_text(source)
            (root/'publication_tls.ps1').write_text('function New-Area52PublicationTrust { param($Directory) $p=Join-Path $Directory "publication-ca.pem"; Set-Content $p "fixture"; return $p }')
            manifest=root/'package.json';manifest.write_text(json.dumps(dict(target=target,requires_client_closed=True,requires_windows_administrator=False)))
            fixture=root/'fixture.ps1'
            for switches in ('-CheckOnly','-ResumePublish -CheckOnly','','-ResumePublish'):
                for code in (0,7):
                    with self.subTest(switches=switches,code=code):
                        stub.write_text("Write-Output ('DISPATCH '+($args -join ' ')); if (-not (Test-Path $env:SSL_CERT_FILE)) {throw 'Missing TLS'}; $global:LASTEXITCODE="+str(code))
                        fixture.write_text("function Get-Process { return $null }\nfunction wsl.exe { throw 'Unexpected WSL dispatch' }\n$env:SSL_CERT_FILE='original-cert'\ntry { & '"+str(root/'Activate-Area52.ps1')+"' -Package '"+str(manifest)+"' "+switches+" } finally { Write-Output ('RESTORED '+$env:SSL_CERT_FILE) }")
                        r=subprocess.run(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',str(fixture)],capture_output=True,text=True,timeout=20)
                        self.assertEqual(r.returncode==0,code==0,r.stderr)
                        self.assertIn(target+'_activation.py',r.stdout)
                        self.assertEqual('--check-only' in r.stdout,'-CheckOnly' in switches)
                        self.assertEqual('--resume-publish' in r.stdout,'-ResumePublish' in switches)
                        self.assertIn('RESTORED original-cert',r.stdout)
                        if code:self.assertIn('-ResumePublish',r.stderr)


if __name__=='__main__':unittest.main()
