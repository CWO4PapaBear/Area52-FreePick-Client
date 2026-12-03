import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

WORLD = 'area52-staging-worldserver-1'
CREDENTIALS = Path('/srv/area52-staging/secrets/remote-gm.json')


def validate_command(command):
    if command in ('server info', 'server shutdown 180', 'server shutdown cancel'):
        return command
    if command.startswith('announce ') and 1 <= len(command[9:]) <= 240:
        if not any(ord(c) < 32 or c == '|' for c in command):
            return command
    raise ValueError('Unsupported remote command')


def request_data(command, credentials):
    validate_command(command)
    body = ('<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ns1="urn:AC">'
            '<SOAP-ENV:Body><ns1:executeCommand><command>' + escape(command) +
            '</command></ns1:executeCommand></SOAP-ENV:Body></SOAP-ENV:Envelope>')
    auth = base64.b64encode((credentials['username'] + ':' + credentials['password']).encode()).decode()
    return {'body': body, 'authorization': auth}


def execute(command):
    validate_command(command)
    st = CREDENTIALS.stat()
    if st.st_uid != 0 or st.st_mode & 0o077:
        raise RuntimeError('Remote command credentials must be root-owned and private')
    credentials = json.loads(CREDENTIALS.read_text())
    result = subprocess.run(['docker', 'inspect', WORLD], capture_output=True, check=True, timeout=15)
    current = json.loads(result.stdout)[0]
    if not current['State']['Running']:
        raise RuntimeError('Cloud worldserver is not running')
    child = ('import json,sys,urllib.request\n'
             'v=json.load(sys.stdin)\n'
             'r=urllib.request.Request("http://127.0.0.1:7878/",data=v["body"].encode(),'
             'headers={"Content-Type":"text/xml; charset=utf-8","SOAPAction":"urn:AC#executeCommand",'
             '"Authorization":"Basic "+v["authorization"]})\n'
             'with urllib.request.urlopen(r,timeout=20) as s: sys.stdout.buffer.write(s.read(1048576))\n')
    result = subprocess.run(['nsenter', '-t', str(current['State']['Pid']), '-n', 'python3', '-c', child],
                            input=json.dumps(request_data(command, credentials)).encode(),
                            capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError('Cloud remote command failed; private response withheld')
    response = ET.fromstring(result.stdout)
    if any(e.tag.endswith('Fault') for e in response.iter()):
        raise RuntimeError('Cloud remote command returned a fault; private response withheld')
    if not any(e.tag.endswith('executeCommandResponse') for e in response.iter()):
        raise RuntimeError('Cloud remote command success was not confirmed')
    print('Cloud remote command acknowledged')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command')
    execute(parser.parse_args().command)
