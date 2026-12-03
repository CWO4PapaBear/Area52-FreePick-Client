"""One client-only transaction: local installation, tester delivery and catalog adoption."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

# Exact, reviewed recovery for the failed read-only candidate mount probe.
# The original package and transaction payload remain immutable. Only this one
# helper hash may be substituted, and only for this original manifest/runner.
RECOVERIES = {
    '3da427ec0594276ca0aa362f683c0cae25a05a08e31d84578897c1cc79c7e3a8': {
        'id': 'area52-luna-mount-integrated-r2-20261130',
        'runner': '86938fbda265e6752e9bdc4443202a66f903cb81ae1bdccd2ec5a61703b38ad2',
        'handoff_before': '301c05e686d510d78cbc392460df7ac131efe550c63a74b54ee0ce4abc9d3e6a',
        'handoff_after': '3adea1588736b7192d6940a585a23edaa7ff802c941feae38691ab5b768be16a',
    }
}


def recovery(manifest, package):
    record = RECOVERIES.get(sha(manifest))
    if record and package.get('id') == record['id'] and package.get('runner_sha256') == record['runner']:
        return record
    return None


def handoff_source(manifest, package):
    original = manifest.parent/'cloud/catalog_handoff.py'
    current = Path(__file__).with_name('client_catalog_handoff.py')
    if sha(original) == sha(current):
        return original
    record = recovery(manifest, package)
    if record and sha(original) == record['handoff_before'] and sha(current) == record['handoff_after']:
        return current
    raise ValueError('Outdated catalog handoff template; no matching reviewed recovery')


def publication_transaction(tx, create=False, links=None):
    """Short Windows alias, preserving the original immutable payload and journals."""
    if os.name != 'nt':
        return tx
    tx = tx.resolve()
    links = links or Path.home()/'Documents/Codex/.area52-release-links'
    alias = links/hashlib.sha256(str(tx).casefold().encode()).hexdigest()[:16]
    if alias.exists() or alias.is_symlink():
        if not alias.is_dir() or alias.resolve() != tx:
            raise RuntimeError('Publication alias points to a different transaction')
        return alias
    if not create:
        return tx
    if not tx.is_dir():
        raise RuntimeError('Publication transaction is missing')
    links.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, AREA52_RELEASE_ALIAS=str(alias), AREA52_RELEASE_TARGET=str(tx))
    script = "$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:AREA52_RELEASE_ALIAS -Target $env:AREA52_RELEASE_TARGET | Out-Null"
    subprocess.run(['powershell','-NoProfile','-NonInteractive','-Command',script],env=env,check=True,capture_output=True)
    if alias.resolve() != tx:
        raise RuntimeError('Publication alias verification failed')
    return alias


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def orchestrate(receipt, check_only, resume, invoke):
    state = json.loads(receipt.read_text()) if receipt.exists() else {'done': [], 'status': 'new'}
    done = state['done']
    if resume and 'local_install' not in done:
        raise RuntimeError('No completed local installation to resume; use normal activation to reconcile it')
    if state['status'] == 'complete':
        invoke('verify_delivery')
        invoke('verify_catalog')
        return
    if 'local_install' not in done:
        invoke('local_preflight')
    invoke('publication_preflight')
    invoke('catalog_preflight')
    if check_only:
        print('CHECK ONLY: local client, Cloud publication and catalog preflights passed; no activation or publication.')
        return
    for phase in ('local_install', 'stage', 'suspend', 'publish', 'verify_delivery', 'adopt', 'start', 'verify_catalog'):
        # Delivery must be rechecked on resume before any adoption/start, even if previously verified.
        if phase in done and phase not in ('verify_delivery', 'verify_catalog'):
            continue
        state.update(status='running', phase=phase)
        save(receipt, state)
        try:
            invoke(phase)
        except Exception:
            state.update(status='failed', failed_phase=phase)
            save(receipt, state)
            raise
        if phase not in done:
            done.append(phase)
        save(receipt, state)
    state.update(status='complete')
    save(receipt, state)
    print('Local client installed, tester launcher delivery verified, Cloud catalog handoff complete. No game-server restart.')


def validate(manifest):
    root = manifest.resolve().parent
    p = json.loads(manifest.read_text())
    if (p.get('schema') != 1 or p.get('target') != 'client_release' or
            p.get('extensions_dll') != 'excluded' or p.get('publish') or
            p.get('requires_client_closed') is not True or
            not re.fullmatch(r'area52-[a-z0-9-]+', p.get('id', ''))):
        raise ValueError('Invalid integrated client-release scope')
    if p.get('runner_sha256') != sha(__file__) and not recovery(manifest, p):
        raise ValueError('Client-release runner changed; requalify package')
    names = set()
    for row in p['artifacts']:
        path = (root / row['path']).resolve()
        if row['path'] in names or not path.is_relative_to(root) or not path.is_file() or sha(path) != row['sha256']:
            raise ValueError('Client-release package integrity failed')
        names.add(row['path'])
    for required in ('development/package.json', 'cloud/catalog_handoff.py', 'cloud/catalog-baseline/handoff.json',
                     'cloud/publication/publish_client_release.py', 'cloud/publication/release-config.json'):
        if required not in names:
            raise ValueError('Missing pinned release input: ' + required)
    child = json.loads((root/'development/package.json').read_text())
    if child.get('target') != 'development' or child.get('mode') != 'client_test' or child.get('publish'):
        raise ValueError('Local child must be a reversible client-only package')
    for field in ('binary', 'replacements', 'apply', 'rollback'):
        if p.get(field):
            raise ValueError('Client release cannot change a game server')
    # Require current publisher templates and an unchanged worker configuration
    # except the three release pins. A release must not smuggle unrelated worker edits.
    for name in ('publish_client_release.py', 'publication_common.py', 'publish_package.py'):
        if sha(root/'cloud/publication'/name) != sha(Path(__file__).with_name(name)):
            raise ValueError('Outdated publication template: '+name)
    handoff_source(manifest.resolve(), p)
    catalog = root/'cloud/catalog-baseline'
    before = json.loads((catalog/'worker-before.json').read_text())
    after = json.loads((catalog/'worker.json').read_text())
    before['renderer']['archive'] = after['renderer']['archive']
    for key in ('manifest','pointer','archive_sha256'):
        before['release'][key] = after['release'][key]
    if before != after:
        raise ValueError('Unrelated catalog configuration change')
    h = json.loads((catalog/'handoff.json').read_text())
    for name, digest in h['artifacts'].items():
        if Path(name).name != name or sha(catalog/name) != digest:
            raise ValueError('Catalog handoff input mismatch')
    for pin in (after['renderer']['archive'],after['release']['manifest'],after['release']['pointer']):
        if pin['path'] != '/inputs/'+Path(pin['path']).name or sha(catalog/Path(pin['path']).name) != pin['sha256']:
            raise ValueError('Catalog pin differs')
    pub = root/'cloud/publication/release'
    if (after['release']['manifest']['sha256'] != sha(pub/'manifest.json') or
            after['release']['pointer']['sha256'] != sha(pub/'area52.json') or
            h['candidate_manifest_sha256'] != sha(pub/'manifest.json')):
        raise ValueError('Catalog and launcher release disagree')
    manifest = json.loads((pub/'manifest.json').read_text())
    archives = [f for c in manifest['components'] for f in c['files']
                if f['path'].casefold() == 'data/area-52/patch-e.mpq']
    if len(archives) != 1 or archives[0]['sha256'] != after['renderer']['archive']['sha256']:
        raise ValueError('Published archive and catalog baseline differ')
    config = json.loads((root/'cloud/publication/release-config.json').read_text())
    if config.get('fixed_manifest') is not True:
        raise ValueError('Catalog release requires fixed manifest URLs')
    return p


class Backend:
    def __init__(self, root, tx, package, read_only=False):
        self.root, self.tx, self.package = root, tx, package
        self.read_only = read_only
        self.pub = root/'cloud/publication'
        self.catalog = root/'cloud/catalog-baseline'
        self.handoff = json.loads((self.catalog/'handoff.json').read_text())
        self.config = json.loads((self.pub/'release-config.json').read_text())

    def local(self, check):
        command = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                   str(Path(__file__).with_name('Activate-Area52.ps1')), '-Package', str(self.root/'development/package.json')]
        if check:
            command.append('-CheckOnly')
        subprocess.run(command, check=True)

    def remote(self, phase):
        code = handoff_source(self.root/'package.json', self.package).read_bytes()
        request = dict(id=self.package['id'], phase=phase, handoff=self.handoff,
                       worker=json.loads((self.catalog/'worker.json').read_text()),
                       adopted=json.loads((self.catalog/'adopted.json').read_text()))
        # Use the exact serialized bytes from the package during adoption.
        request['worker_text'] = (self.catalog/'worker.json').read_bytes().decode('utf-8')
        request['adopted_text'] = (self.catalog/'adopted.json').read_bytes().decode('utf-8')
        header = json.dumps(request).encode()
        if not 0<len(code)<=1024*1024:
            raise RuntimeError('Catalog helper length outside transport bounds')
        bootstrap=("import sys,hashlib;s=sys.stdin.buffer;n=int.from_bytes(s.read(8),'big');"
                   "assert 0<n<=1048576;code=s.read(n);assert len(code)==n;"
                   "assert hashlib.sha256(code).hexdigest()=='"+hashlib.sha256(code).hexdigest()+"';"
                   "exec(compile(code,'<hash-pinned-catalog-handoff>','exec'))")
        with tempfile.TemporaryFile() as stream:
            stream.write(len(code).to_bytes(8,'big'));stream.write(code)
            stream.write(len(header).to_bytes(8, 'big')); stream.write(header)
            if phase == 'stage':
                with tarfile.open(fileobj=stream, mode='w|') as archive:
                    for name in self.handoff['artifacts']:
                        archive.add(self.catalog/name, arcname=name, recursive=False)
            stream.seek(0)
            command = ['C:/Windows/System32/OpenSSH/ssh.exe', '-i', str(Path.home()/'.ssh/area52_bluehost_staging'),
                       '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=15',
                       'root@129.121.172.245', 'python3', '-c', '"'+bootstrap+'"']
            result = subprocess.run(command, stdin=stream, capture_output=True, timeout=300)
        if result.returncode:
            raise RuntimeError('Cloud catalog '+phase+' failed; inspect retained transaction; remote details withheld')
        result = json.loads(result.stdout)
        if result.get('phase') != phase or result.get('ok') is not True:
            raise RuntimeError('Cloud catalog success receipt missing')
        return result

    def publication(self, phase):
        # A handoff pins exact release URLs; disallow silent capacity rollover.
        sys.path.insert(0, str(self.pub))
        if self.config.get('fresh_release'):
            if self.config.get('fixed_manifest') is not True:
                raise RuntimeError('Fresh release requires fixed manifest protection')
            # The publisher checks capacity, feed and journal ownership under its
            # repository lock, including a tag which does not yet exist.
        else:
            from publish_client_release import check_release_capacity
            from publication_common import GitHub
            needed = {p.name for p in (self.pub/'release').glob('*.bin')}
            for name in ('manifest.json', 'PATCH-NOTES.md'):
                needed.update((name, 'before-'+self.config['id']+'-'+name))
            check_release_capacity(GitHub(self.config['gh']), self.config['repo'], self.config['tag'], needed)
        publication_tx = publication_transaction(self.tx, create=phase == 'publish')
        publication_root = self.pub
        if publication_tx != self.tx and self.pub.is_relative_to(self.tx):
            publication_root = publication_tx/self.pub.relative_to(self.tx)
        subprocess.run([sys.executable, str(publication_root/'publish_client_release.py'), phase, str(publication_root), str(publication_tx)], check=True)

    def verify_delivery(self):
        sys.path[:0] = [self.config['launcher'], str(Path(self.config['launcher'])/'tools')]
        from launcher import updater, fullclient
        expected = json.loads((self.pub/'release/area52.json').read_text())
        pointer = json.loads(updater.fetch('https://raw.githubusercontent.com/'+self.config['repo']+'/main/channels/area52.json'))
        if pointer != expected:
            raise RuntimeError('Live launcher pointer differs; retain stopped catalog worker')
        data = updater.fetch(pointer['manifest_url'])
        if hashlib.sha256(data).hexdigest() != expected['manifest_sha256']:
            raise RuntimeError('Live manifest differs')
        manifest = fullclient.validate(json.loads(data), self.config['repo'])
        baseline = json.loads((self.pub/'release-baseline/manifest.json').read_text())
        checked = []
        for component in manifest['components']:
            if component in baseline['components']:
                continue
            for chunk in component['chunks']:
                raw = updater.fetch(chunk['url'], limit=fullclient.CHUNK_LIMIT+1024)
                if len(raw) != chunk['bytes'] or hashlib.sha256(raw).hexdigest() != chunk['sha256']:
                    raise RuntimeError('Tester chunk readback differs')
                checked.append(chunk['sha256'])
        return dict(manifest_sha256=expected['manifest_sha256'], changed_chunks=checked)

    def __call__(self, phase):
        if phase in ('local_preflight', 'local_install'):
            return self.local(phase == 'local_preflight')
        if phase in ('publication_preflight', 'publish'):
            return self.publication('preflight' if phase == 'publication_preflight' else 'publish')
        if phase == 'verify_delivery':
            result = self.verify_delivery()
        else:
            result = self.remote({'catalog_preflight': 'preflight', 'verify_catalog': 'verify'}.get(phase, phase))
        if not self.read_only and phase not in ('catalog_preflight',):
            save(self.tx/'receipts'/(phase+'.json'), result)
        return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--resume-publish', action='store_true')
    args = parser.parse_args()
    p = validate(args.manifest)
    transactions = Path(__file__).parent/'client-release-transactions'
    tx = transactions/p['id']
    if args.check_only:
        root = tx/'payload' if (tx/'payload/package.json').exists() else args.manifest.resolve().parent
        if (root/'package.json').read_bytes() != args.manifest.read_bytes():
            raise RuntimeError('Transaction manifest differs')
        validate(root/'package.json')
        orchestrate(tx/'receipt.json', True, args.resume_publish, Backend(root, tx, p, read_only=True))
        return
    transactions.mkdir(exist_ok=True)
    import msvcrt
    with (transactions/'activation.lock').open('a+b') as lock:
        if lock.tell() == 0: lock.write(b'0'); lock.flush()
        lock.seek(0); msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            for other in transactions.iterdir():
                if other.is_dir() and other != tx and (other/'payload').exists():
                    receipt = other/'receipt.json'
                    if not receipt.exists() or json.loads(receipt.read_text())['status'] != 'complete':
                        raise RuntimeError('Unfinished client release: '+other.name)
            if not (tx/'payload').exists():
                if args.resume_publish: raise RuntimeError('No client release transaction to resume')
                # All remote/local preflights pass before creating the immutable transaction.
                orchestrate(tx/'receipt.json', True, False, Backend(args.manifest.resolve().parent, tx, p))
                tx.mkdir(exist_ok=True)
                temporary = tx/'payload-preparing'
                if temporary.exists(): raise RuntimeError('Incomplete payload copy; inspect before retry')
                shutil.copytree(args.manifest.resolve().parent, temporary)
                validate(temporary/'package.json'); temporary.rename(tx/'payload')
            root = tx/'payload'
            if (root/'package.json').read_bytes() != args.manifest.read_bytes():
                raise RuntimeError('Immutable transaction differs')
            validate(root/'package.json')
            orchestrate(tx/'receipt.json', False, args.resume_publish, Backend(root, tx, p))
        finally:
            lock.seek(0); msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == '__main__': main()
