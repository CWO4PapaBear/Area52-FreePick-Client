"""Exercise the stable scripts under an ordinary Windows token, with deployment effects intercepted."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools/deployment'


@unittest.skipUnless(os.name == 'nt', 'Windows token tests')
class PrivilegeGate(unittest.TestCase):
    def setUp(self):
        self.assertFalse(ctypes.windll.shell32.IsUserAnAdmin(),
                         'Run this suite from ordinary PowerShell to qualify the non-admin paths')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = dict(os.environ, WRAPPER=str(TOOLS / 'Activate-Area52.ps1'),
                        HOOK=str(TOOLS / 'CatalogTask.ps1'),
                        MANIFEST=str(Path(self.tmp.name) / 'package.json'),
                        XML=str(Path(self.tmp.name) / 'task.xml'))
        Path(self.env['MANIFEST']).write_text(json.dumps({'requires_windows_administrator': True}))
        Path(self.env['XML']).write_text('<Task><Settings><Enabled>true</Enabled></Settings></Task>')

    def run_ps(self, source):
        path = Path(self.tmp.name) / 'fixture.ps1'
        path.write_text("$ErrorActionPreference='Stop'\n" + source)
        return subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                               '-File', str(path)], env=self.env, capture_output=True, text=True, timeout=25)

    def test_wrapper_dispatch(self):
        stub = """
function wsl.exe {
    if ($args -contains 'wslpath') {$global:LASTEXITCODE = 0; return '/fixture'}
    Write-Output ('DISPATCH ' + ($args -join ' '))
    $global:LASTEXITCODE=0
}
"""
        for switches in ('-CheckOnly', '-ResumePublish -CheckOnly', '', '-ResumePublish'):
            with self.subTest(switches=switches):
                result = self.run_ps(stub + '\n& $env:WRAPPER -Package $env:MANIFEST ' + switches)
                if '-CheckOnly' in switches:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn('--check-only', result.stdout)
                    self.assertEqual('--resume-publish' in result.stdout, '-ResumePublish' in switches)
                    self.assertIn('requires Administrator PowerShell', result.stdout)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('requires Administrator PowerShell', result.stderr)
                    self.assertNotIn('DISPATCH', result.stdout)
        result = self.run_ps(stub.replace('LASTEXITCODE=0', 'LASTEXITCODE=3') +
                             '\n& $env:WRAPPER -Package $env:MANIFEST -CheckOnly')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('preflight passed', result.stdout)

    def test_catalog_phases(self):
        # Scheduler XML normalization is orthogonal to the gate. Model the COM object and
        # cmdlets in-process; no live task, WSL process or service is accessed.
        setup = """
function New-Object {
    param([string]$ComObject)
    if ($ComObject -ne 'Schedule.Service') {throw 'Unexpected COM operation'}
    $obj=[pscustomobject]@{}
    $obj | Add-Member ScriptMethod Connect {}
    $obj | Add-Member ScriptMethod NewTask { [pscustomobject]@{XmlText='';Settings=[pscustomobject]@{Enabled=$true}} }
    return $obj
}
function Export-ScheduledTask { $global:observed }
function Get-ScheduledTask { [pscustomobject]@{Settings=[pscustomobject]@{Enabled=$global:enabled}} }
function Disable-ScheduledTask { throw 'Unexpected mutation' }
function Enable-ScheduledTask { throw 'Unexpected mutation' }
function Start-ScheduledTask { throw 'Unexpected mutation' }
$global:observed=Get-Content -Raw -LiteralPath $env:XML
$global:enabled=$true
"""
        for phase, edit, expected in (
                ('preflight', '', 'A52_VANITY_TASK_OK:preflight'),
                ('preflight', '$global:enabled=$false', 'unexpectedly disabled'),
                ('preflight', "$global:observed='<Task><Other/></Task>'", 'baseline changed'),
                ('preflight', "function Export-ScheduledTask {throw 'Read access denied'}", 'Read access denied'),
                ('disable', '', 'Administrator PowerShell is required'),
                ('enable', '', 'Administrator PowerShell is required')):
            with self.subTest(phase=phase, expected=expected):
                result = self.run_ps(setup + '\n' + edit + '\n& $env:HOOK -Before $env:XML -Phase ' + phase)
                self.assertEqual(result.returncode == 0, expected.startswith('A52_'), result.stderr)
                self.assertIn(expected, result.stdout + result.stderr)
                self.assertNotIn('Unexpected mutation', result.stderr)


if __name__ == '__main__':
    unittest.main()
