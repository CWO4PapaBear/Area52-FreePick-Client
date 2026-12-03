"""Journaled Discord delivery, only after the coordinator verifies Cloud and feed."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from zoneinfo import ZoneInfo
from publication_common import GitHub, save, sha, payload
from publish_package import commit_files


def validate_snapshot(expected, actual, require_after=False):
    keys = ('featured', 'certified', 'files', 'summary', 'mounts')
    after = expected.get('planned_after')
    candidates = [after] if require_after and after is not None else [expected] + ([after] if after is not None else [])
    if not any(all(candidate[key] == actual[key] for key in keys) for candidate in candidates):
        raise RuntimeError('Progress inputs changed; expected the exact reviewed catalog snapshot')


def preflight(root, api, config, require_after=False):
    repo=config['notes_repo']
    if not api.api('repos/'+repo).get('permissions',{}).get('push'):
        raise RuntimeError('Patch-note repository write permission unavailable')
    workflow=api.api('repos/'+repo+'/actions/workflows/area52-package-notes.yml')
    if workflow.get('state')!='active':raise RuntimeError('Discord workflow unavailable')
    for name, before in config['tool_baseline'].items():
        raw,_=api.file(repo,'tools/area52_publication/'+name)
        if raw is None or sha(raw) not in (before,sha((root/name).read_bytes())):
            raise RuntimeError('Announcement tool changed upstream: '+name)
    cmd=['C:/Windows/System32/OpenSSH/ssh.exe','-i',str(Path.home()/'.ssh/area52_bluehost_staging'),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','root@129.121.172.245','python3 -']
    r=subprocess.run(cmd,input=(root/'snapshot-remote.py').read_bytes(),capture_output=True,timeout=120)
    if r.returncode:raise RuntimeError('Read-only progress validation failed')
    validate_snapshot(json.loads((root/'snapshot.json').read_text()),json.loads(r.stdout),require_after=require_after)
    payload(config,(root/'notes.md').read_text(encoding='utf-8'),True)


def verify_receipt(api, config, generated):
    raw,_=api.file(config['notes_repo'],'docs/publication/'+config['id']+'/discord-receipt.json')
    if not raw:return None
    receipt=json.loads(raw)
    if receipt.get('status')!='complete':return None
    expected=payload(config,(generated/'notes.md').read_text(encoding='utf-8'),True)
    if receipt.get('content_sha256')!=sha(json.dumps(expected).encode()) or receipt.get('image_sha256')!=sha((generated/'progress.png').read_bytes()) or not receipt.get('message_id') or receipt.get('channel_id')!=config['discord_channel']:
        raise RuntimeError('Discord receipt differs from this release')
    return receipt


def dispatch_once(api, workflow, identity, journal):
    def runs():
        return [r for r in api.api(workflow+'/runs?event=workflow_dispatch&per_page=100')['workflow_runs'] if r['display_title']=='Area52 publication '+identity]
    existing=runs()
    if not existing:
        if journal.exists():raise RuntimeError('Uncertain Discord workflow dispatch; inspect retained intent, never repost blindly')
        save(journal,dict(status='intent',package_id=identity))
        api.api(workflow+'/dispatches',dict(ref='main',inputs=dict(package_id=identity)))
    return runs


def execute(root, tx, phase, api=None):
    api=api or GitHub('C:/Program Files/GitHub CLI/gh.exe')
    config=json.loads((root/'config.json').read_text());generated=tx/'notes-generated'
    if phase=='preflight':
        preflight(root,api,config);print('Discord repository, workflow and progress inputs verified read-only.');return
    if phase=='verify':
        if not generated.exists() or not verify_receipt(api,config,generated):raise RuntimeError('Discord delivery not verified')
        return
    if generated.exists():
        receipt=verify_receipt(api,config,generated)
        if receipt:save(tx/'discord-receipt.json',receipt);return
    else:
        preflight(root,api,config,require_after=True)
        generated.mkdir(parents=True)
        for name in ('config.json','notes.md','progress.json','render_progress.py','CertificationIcon.tga'):
            shutil.copy2(root/name,generated/name)
        report=json.loads((generated/'progress.json').read_text())
        report.update(reporting_date=datetime.now(ZoneInfo('America/Los_Angeles')).strftime('%Y-%m-%d'),snapshot_kind='deployed; coordinator verified server and launcher')
        save(generated/'progress.json',report)
        subprocess.run([sys.executable,str(generated/'render_progress.py'),str(generated)],check=True)
    prefix='docs/publication/'+config['id']
    files={prefix+'/'+name:(generated/name).read_bytes() for name in ('config.json','notes.md','progress.json','progress.png')}
    for name in ('announce_package.py','publication_common.py'):
        files['tools/area52_publication/'+name]=(root/name).read_bytes()
    # commit_files owns durable intent and exact readback, including lost responses.
    commit=commit_files(api,config['notes_repo'],'main',files,'Publish '+config['title'],journal=tx/'notes-commit-intent.json')
    save(tx/'notes-receipt.json',dict(commit=commit,url=config['notes_url']))
    workflow='repos/'+config['notes_repo']+'/actions/workflows/area52-package-notes.yml'
    runs=dispatch_once(api,workflow,config['id'],tx/'notes-dispatch.json')
    for _ in range(48):
        receipt=verify_receipt(api,config,generated)
        if receipt:save(tx/'discord-receipt.json',receipt);print('Discord receipt and progress image verified.');return
        current=runs()
        if current and current[0]['status']=='completed':raise RuntimeError('Discord workflow ended without matching delivery; inspect receipt before recovery')
        time.sleep(5)
    raise RuntimeError('Discord workflow pending; resume only after reviewing retained receipt')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('transaction',type=Path);p.add_argument('phase',choices=('preflight','publish','verify'));a=p.parse_args()
    execute(a.root,a.transaction,a.phase)
