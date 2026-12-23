"""One Cloud server, launcher and catalog transaction; no Development operations."""
import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).parent))
from client_release_activation import Backend as ClientBackend, sha, save, publication_transaction


RECOVERY_MANIFEST = '29943be17f254ffb4292e3ff79c465e03adfe15a53852862b9f3f45f98666e4f'
RECOVERY_HELPER = 'b8c828b1891922f4638483b5a4dc656e8e8c3f39c09eda76ff5b17cf4e42b24f'


def shadowseer_recovery(manifest):
    if sha(manifest) != RECOVERY_MANIFEST:
        return False
    helper = Path(__file__).with_name('shadowseer_publication_recovery.py')
    if sha(helper) != RECOVERY_HELPER:
        raise ValueError('Exact publication recovery helper changed')
    import shadowseer_publication_recovery
    return shadowseer_publication_recovery.matches_manifest(manifest)


def validate_dll(package, before, after):
    def hashes(manifest):
        return [f['sha256'] for c in manifest['components'] for f in c['files'] if f['path'].replace('\\','/').casefold()=='extensions.dll']
    old,new=hashes(before),hashes(after)
    if package.get('extensions_dll')=='excluded':
        if old!=new:raise ValueError('Unapproved tester DLL change')
        return
    approvals={
        'area52-development-cloud-release-20261203':(
            '374e53cad18d5e1a572aebbcff9e35be62061020eb074d4355a44172de32e9e7',
            'f1969c9d338ec1c643012e4ec52cf48274b9d852439fee42fe93b91310da8c94'),
        'area52-development-cloud-release-20261204':(
            'f1969c9d338ec1c643012e4ec52cf48274b9d852439fee42fe93b91310da8c94',
            '0abb7cb9e3f12fbd468bd8d3603998d8b6b6d6129c8c2faa14588fae557e02bc')}
    approvals['area52-combined-cloud-release-20261207']=(
        '0abb7cb9e3f12fbd468bd8d3603998d8b6b6d6129c8c2faa14588fae557e02bc',
        '72e714af4ddbbb7f25637b4286f9a03e759ace15e96f9f0213fc0652446713df')
    approved=approvals.get(package.get('id'))
    flag=('approved_tester_free_unlearning' if package.get('id')=='area52-combined-cloud-release-20261207'
          else 'approved_tester_weapon_preview')
    if (package.get('extensions_dll')!=flag or
        not approved or old!=[approved[0]] or new!=[approved[1]]):
        raise ValueError('Tester DLL approval does not match exact release and hashes')


def validate_renderer(before, after, handoff):
    if set(before)!=set(after):raise ValueError('Worker configuration keys drift')
    for key in before:
        if key not in ('renderer','release') and before[key]!=after[key]:raise ValueError('Worker configuration drift')
    a,b=before['renderer'],after['renderer']
    if set(a)!=set(b):raise ValueError('Renderer configuration keys drift')
    def pinned(value):
        if (not isinstance(value,dict) or set(value)!={'path','sha256'} or
            value['path']!='/inputs/'+Path(value['path']).name or
            handoff['artifacts'].get(Path(value['path']).name)!=value['sha256']):
            raise ValueError('Changed renderer input is not staged and pinned')
    for key in a:
        if a[key]==b[key]:continue
        if key in ('archive','items','details'):pinned(b[key])
        elif key=='rewards':
            if set(a[key])!=set(b[key]):raise ValueError('Reward configuration keys drift')
            for name in a[key]:
                if a[key][name]==b[key][name]:continue
                if name not in ('vanity','appearances'):raise ValueError('Unsupported reward input change')
                pinned(b[key][name])
        else:raise ValueError('Renderer configuration drift')


def validate_release_dll_files(package, root, names):
    baseline=root/'cloud/publication/release-baseline/manifest.json'
    if 'cloud/publication/release-baseline/manifest.json' not in names:raise ValueError('Missing pinned tester DLL baseline')
    if package.get('extensions_dll')!='excluded':
        duplicate=root/'cloud/publication/manifest-before.json'
        if 'cloud/publication/manifest-before.json' not in names or sha(duplicate)!=sha(baseline):raise ValueError('Approved DLL baseline differs from publisher baseline')
    validate_dll(package,json.loads(baseline.read_text()),json.loads((root/'cloud/publication/release/manifest.json').read_text()))


def windows_compare_path(value):
    value=str(value)
    if value[:8].casefold()=='\\\\?\\unc\\':value='\\\\'+value[8:]
    elif value.startswith('\\\\?\\'):
        if not re.match(r'^[A-Za-z]:\\',value[4:]):raise ValueError('Unsupported Windows path namespace')
        value=value[4:]
    if value.startswith('\\\\.\\'):raise ValueError('Unsupported Windows device path')
    result=PureWindowsPath(value)
    if not result.is_absolute():raise ValueError('Absolute resolved Windows path required')
    return result


def contained_path(root, path):
    parent,child=root.resolve(),path.resolve()
    if os.name=='nt':parent,child=windows_compare_path(parent),windows_compare_path(child)
    return child.is_relative_to(parent)


def windows_extended_path(path):
    value=str(windows_compare_path(path))
    return PureWindowsPath('\\\\?\\UNC\\'+value[2:] if value.startswith('\\\\') else '\\\\?\\'+value)


def orchestrate(receipt,check_only,resume,invoke,announce_release=True):
    state=json.loads(receipt.read_text()) if receipt.exists() else dict(done=[],status='new')
    done=state['done']
    complete=invoke('server_state')
    if resume and not complete:
        raise RuntimeError('Cloud activation is not independently verified complete; review server transaction')
    if state['status']=='complete':
        if not complete:raise RuntimeError('Completed server has drifted')
        invoke('verify_delivery');invoke('verify_catalog')
        if announce_release:invoke('verify_notes')
        return
    if 'server_activate' in done and not complete:
        raise RuntimeError('Recorded server completion no longer matches Cloud')
    if not complete:invoke('server_preflight')
    invoke('publication_preflight');invoke('catalog_preflight')
    if announce_release:invoke('notes_preflight')
    if check_only:
        print('CHECK ONLY: integrated Cloud server, launcher and catalog preflights passed; no activation or publication.')
        return
    if complete and 'server_activate' not in done:done.append('server_activate')
    phases=('stage','suspend','server_activate','publish','verify_delivery','adopt','start','verify_catalog')
    if announce_release:phases+=('announce','verify_notes')
    for phase in phases:
        if phase in done and phase not in ('verify_delivery','verify_catalog','verify_notes'):continue
        state.update(status='running',phase=phase);save(receipt,state)
        try:
            invoke(phase)
            if phase=='server_activate' and not invoke('server_state'):
                raise RuntimeError('Cloud completion readback missing; no publication attempted')
        except Exception:
            state.update(status='failed',failed_phase=phase);save(receipt,state);raise
        if phase not in done:done.append(phase)
        save(receipt,state)
    state.update(status='complete');save(receipt,state)
    print('Cloud server, launcher delivery and catalog handoff completed.' + (' Discord receipt verified.' if announce_release else ' No announcement requested.'))


def validate(manifest):
    root=manifest.absolute().parent;p=json.loads(manifest.read_text())
    if p.get('target')!='cloud_release' or p.get('extensions_dll') not in ('excluded','approved_tester_weapon_preview','approved_tester_free_unlearning') or not re.fullmatch(r'area52-[a-z0-9-]{1,70}',p.get('id','')):
        raise ValueError('Invalid integrated Cloud scope')
    if p.get('requires_client_closed') or (p.get('runner_sha256')!=sha(__file__) and not shadowseer_recovery(manifest)):raise ValueError('Cloud coordinator mismatch')
    names=set()
    for row in p['artifacts']:
        f=(root/row['path']).absolute()
        if row['path'] in names or not contained_path(root,f) or not f.is_file() or sha(f)!=row['sha256']:raise ValueError('Artifact mismatch: '+row['path'])
        names.add(row['path'])
    if type(p.get('announce_release',True)) is not bool:raise ValueError('Invalid announcement scope')
    required={'server/package.json','cloud/catalog_handoff.py','cloud/catalog-baseline/handoff.json','cloud/catalog-baseline/worker-before.json','cloud/publication/release-config.json'}
    if not shadowseer_recovery(manifest):required.add('cloud/publication/verify_channel_promotion.py')
    if p.get('announce_release',True):required.update({'announcement/config.json','announcement/notes.md','announcement/progress.json','announcement/snapshot.json','announcement/snapshot-remote.py'})
    if not required<=names:raise ValueError('Missing required release inputs')
    for name in ('client_release_activation.py','client_catalog_handoff.py','cloud_transport.py','cloud_activation.py','cloud_release_notes.py'):
        if p['helper_sha256'].get(name)!=sha(Path(__file__).with_name(name)):raise ValueError('Helper changed: '+name)
    if sha(root/'cloud/catalog_handoff.py')!=sha(Path(__file__).with_name('client_catalog_handoff.py')):raise ValueError('Catalog helper changed')
    child=json.loads((root/'server/package.json').read_text())
    if child.get('target')!='cloud' or child.get('publish') or child.get('client_replacements'):raise ValueError('Invalid server child')
    import cloud_activation
    childroot=root/'server'
    if os.name=='nt':childroot=Path(windows_extended_path(childroot.resolve()))
    cloud_activation.validate(child,childroot)
    for name in ('publish_client_release.py','publication_common.py','publish_package.py'):
        if sha(root/'cloud/publication'/name)!=sha(Path(__file__).with_name(name)):raise ValueError('Publisher changed')
    before=json.loads((root/'cloud/catalog-baseline/worker-before.json').read_text())
    after=json.loads((root/'cloud/catalog-baseline/worker.json').read_text())
    release=root/'cloud/publication/release';h=json.loads((root/'cloud/catalog-baseline/handoff.json').read_text())
    validate_renderer(before,after,h)
    import client_catalog_handoff
    client_catalog_handoff.module_bindings({'handoff':h},root/'cloud/catalog-baseline')
    if h.get('worker_modules') and not re.fullmatch(r'[0-9a-f]{64}',h.get('worker_runtime_before_sha256','')):raise ValueError('Missing worker runtime guard')
    validate_release_dll_files(p,root,names)
    for name,digest in h['artifacts'].items():
        if Path(name).name!=name or sha(root/'cloud/catalog-baseline'/name)!=digest:raise ValueError('Invalid catalog artifact')
    if after['release']['manifest']['sha256']!=sha(release/'manifest.json') or h['candidate_manifest_sha256']!=sha(release/'manifest.json') or after['release']['pointer']['sha256']!=sha(release/'area52.json'):raise ValueError('Catalog/feed mismatch')
    files=[f for c in json.loads((release/'manifest.json').read_text())['components'] for f in c['files'] if f['path'].lower()=='data/area-52/patch-e.mpq']
    if len(files)!=1 or files[0]['sha256']!=after['renderer']['archive']['sha256']:raise ValueError('Archive mismatch')
    if json.loads((root/'cloud/publication/release-config.json').read_text()).get('fixed_manifest') is not True:raise ValueError('Fixed release required')
    if p.get('announce_release',True):
        notes=json.loads((root/'announcement/config.json').read_text())
        if notes['id']!=p['id'] or notes.get('include_progress') is not True:raise ValueError('Announcement scope mismatch')
        for name in ('announce_package.py','publication_common.py','render_progress.py'):
            if sha(root/'announcement'/name)!=sha(Path(__file__).with_name(name)):raise ValueError('Announcement helper changed')
    return p


class Backend(ClientBackend):
    def publication(self, phase):
        if not shadowseer_recovery(self.root/'package.json'):
            return super().publication(phase)
        from shadowseer_publication_recovery import publication_bridge
        transaction = publication_transaction(self.tx, create=phase == 'publish')
        with publication_bridge(self.root, transaction, self.config, phase == 'preflight') as root:
            subprocess.run([sys.executable, str(root/'publish_client_release.py'), phase, str(root), str(transaction)], check=True)

    def server_state(self):
        child=json.loads((self.root/'server/package.json').read_text())
        code='''import json,hashlib,importlib.util
from pathlib import Path
p=Path('/srv/area52-staging/deployments')/IDENTITY
if not p.exists():print(json.dumps({'complete':False}))
else:
 assert json.loads((p/'state.json').read_text())['status']=='complete','Unfinished Cloud activation; review before retry'
 manifest=p/'payload/package.json'
 assert hashlib.sha256(manifest.read_bytes()).hexdigest()==MANIFEST,'Different server transaction'
 runner=p/'payload/cloud_activation.py'
 assert hashlib.sha256(runner.read_bytes()).hexdigest()==RUNNER,'Server runner changed'
 spec=importlib.util.spec_from_file_location('cloud',runner);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 package=json.loads(manifest.read_text());m.validate(package,manifest.parent)
 assert m.inspect(m.WORLD)['State']['Running']
 assert m.command(['docker','exec',m.WORLD,'sha256sum','/proc/1/exe']).decode().split()[0]==BINARY
 assert m.digest(m.STATUS)==EXPECTED_STATUS_HASH
 assert m.readback(package)==package['after_rows_sha256']
 print(json.dumps({'complete':True}))
'''.replace('IDENTITY',repr(child['id'])).replace('MANIFEST',repr(sha(self.root/'server/package.json'))).replace('RUNNER',repr(child['runner_sha256'])).replace('BINARY',repr(sha(self.root/'server'/child['binary']))).replace('EXPECTED_STATUS_HASH',repr(sha(self.root/'server'/child['status'])))
        cmd=['C:/Windows/System32/OpenSSH/ssh.exe','-i',str(Path.home()/'.ssh/area52_bluehost_staging'),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=15','root@129.121.172.245','python3 -']
        result=subprocess.run(cmd,input=code.encode(),capture_output=True,timeout=120)
        if result.returncode:raise RuntimeError('Cloud server receipt/runtime reconciliation failed; no restart retry allowed')
        return json.loads(result.stdout)['complete']

    def __call__(self,phase):
        if phase in ('notes_preflight','announce','verify_notes'):
            import cloud_release_notes
            return cloud_release_notes.execute(self.root/'announcement',self.tx,{'notes_preflight':'preflight','announce':'publish','verify_notes':'verify'}[phase])
        if phase=='server_state':return self.server_state()
        if phase in ('server_preflight','server_activate'):
            cmd=[sys.executable,str(Path(__file__).with_name('cloud_transport.py')),str(self.root/'server/package.json')]
            if phase=='server_preflight':cmd.append('--check-only')
            subprocess.run(cmd,check=True);return
        return super().__call__(phase)


def prepare_payload(source, canonical_tx, links=None):
    canonical_tx.mkdir(exist_ok=True)
    tx=publication_transaction(canonical_tx,create=True,links=links)
    temporary=tx/'payload-preparing'
    if temporary.exists():raise RuntimeError('Interrupted payload copy; inspect before retry')
    if (tx/'payload').exists():raise RuntimeError('Immutable payload already exists')
    shutil.copytree(source,temporary)
    validate(temporary/'package.json')
    temporary.rename(tx/'payload')
    return tx


def main():
    parser=argparse.ArgumentParser();parser.add_argument('manifest',type=Path);parser.add_argument('--check-only',action='store_true');parser.add_argument('--resume-publish',action='store_true');args=parser.parse_args()
    p=validate(args.manifest);transactions=Path(__file__).parent/'cloud-release-transactions';canonical_tx=transactions/p['id']
    tx=publication_transaction(canonical_tx,create=False)
    root=tx/'payload' if (tx/'payload').exists() else args.manifest.absolute().parent
    if (root/'package.json').read_bytes()!=args.manifest.read_bytes():raise RuntimeError('Immutable release differs')
    validate(root/'package.json')
    if args.check_only:
        orchestrate(tx/'receipt.json',True,args.resume_publish,Backend(root,tx,p,read_only=True),p.get('announce_release',True));return
    import msvcrt
    transactions.mkdir(exist_ok=True)
    with (transactions/'activation.lock').open('a+b') as lock:
        if lock.tell()==0:lock.write(b'0');lock.flush()
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        try:
            for other in transactions.iterdir():
                if other.is_dir() and other.resolve()!=canonical_tx.resolve() and ((other/'payload').exists() or (other/'payload-preparing').exists()):
                    if not (other/'receipt.json').exists() or json.loads((other/'receipt.json').read_text())['status']!='complete':raise RuntimeError('Unfinished Cloud release: '+other.name)
            if root!=tx/'payload':
                if args.resume_publish:raise RuntimeError('No immutable release to resume')
                orchestrate(tx/'receipt.json',True,False,Backend(root,tx,p,read_only=True),p.get('announce_release',True))
                tx=prepare_payload(root,canonical_tx);root=tx/'payload'
            orchestrate(tx/'receipt.json',False,args.resume_publish,Backend(root,tx,p),p.get('announce_release',True))
        finally:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)


if __name__=='__main__':main()
