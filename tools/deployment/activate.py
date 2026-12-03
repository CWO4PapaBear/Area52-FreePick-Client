"""Prepared-package activation; run inside dml-arch as root through the PowerShell wrapper."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from client_state import ensure_closed

PRIVATE = Path('/home/dml/games/ascension-freepick-test/private')
COMPOSE = PRIVATE / 'compose.realm.json'
TRANSACTIONS = PRIVATE / 'deployments'
WORLD = 'ascension-freepick-worldserver'
PROTECTED = ('ascension-freepick-authserver', 'ascension-freepick-database')


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def execute(args, timeout=60):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=timeout)
    require(result.returncode == 0, 'Command failed: ' + ' '.join(args[:3]) + '\n' + result.stdout[-3000:])
    return result.stdout


def inspect(name):
    return json.loads(execute(['docker', 'inspect', name]))[0]


def compose(*args):
    return execute(['docker', 'compose', '-p', 'ascension-freepick-runtime', '-f', str(COMPOSE),
                    '--profile', 'world-data-ready', *args], timeout=180)


def atomic_copy(source, target):
    target = Path(target)
    temporary = target.with_name(target.name + '.activation-tmp')
    require(not temporary.exists(), 'Temporary file already exists: ' + str(temporary))
    shutil.copy2(source, temporary)
    os.replace(temporary, target)


def relative_file(root, name):
    require(isinstance(name, str) and not Path(name).is_absolute(), 'Package paths must be relative')
    candidate = (root / name).resolve()
    require(candidate.is_relative_to(root.resolve()) and candidate.is_file(), 'Invalid package file: ' + name)
    return candidate


def validate(package, root):
    require(package.get('schema') == 1, 'Unsupported package schema')
    require(package.get('mode', 'server') in ('server', 'client_test'), 'Unsupported activation mode')
    if package.get('mode') == 'client_test':
        require(package.get('requires_client_closed') is True, 'Client test requires client closure')
        require(package.get('publication_scope') == 'local_test_only', 'Client test must explicitly exclude publication')
        require(not any(package.get(key) for key in
                        ('binary', 'replacements', 'publish', 'publication_preflight', 'stopped_recovery')),
                'Client test cannot contain server changes or publication')
        require(package.get('hooks'), 'Client test requires reversible installation hooks')
    require(re.fullmatch(r'[a-z0-9][a-z0-9-]{2,79}', package.get('id', '')), 'Invalid package id')
    require(isinstance(package.get('requires_client_closed'), bool), 'Client closure flag required')
    require(package.get('extensions_dll') == 'excluded', 'DLL changes require a separately reviewed runner revision')
    require(isinstance(package.get('announcement'), str) and 1 <= len(package['announcement']) <= 300,
            'An announcement is required')
    require('\n' not in package['announcement'], 'Announcement must be one line')
    artifacts = package.get('artifacts', [])
    require(artifacts, 'Package is empty')
    names = set()
    for artifact in artifacts:
        name = artifact['path']
        require(name not in names, 'Duplicate artifact')
        names.add(name)
        require(digest(relative_file(root, name)) == artifact['sha256'], 'Artifact hash mismatch: ' + name)
    targets = set()
    for replacement in package.get('replacements', []):
        target = Path(replacement['target'])
        require(target.is_absolute() and target.resolve().is_relative_to(PRIVATE) and
                not target.resolve().is_relative_to(TRANSACTIONS), 'Replacement target outside server private directory')
        require(target.resolve() != COMPOSE.resolve(), 'Compose changes must be made by the runner, not replacements')
        require(str(target.resolve()) not in targets, 'Duplicate replacement target')
        targets.add(str(target.resolve()))
        require(replacement['artifact'] in names, 'Undeclared replacement artifact')
        require('before_sha256' in replacement, 'Missing replacement baseline')
    for hook in package.get('hooks', []):
        require(set(hook) == {'name', 'preflight', 'backup', 'apply', 'verify', 'rollback'},
                'Every hook requires preflight, backup, apply, verify and rollback')
        for phase in ('preflight', 'backup', 'apply', 'verify', 'rollback'):
            validate_step(hook[phase], names)
    for step in package.get('publish', []):
        validate_step(step, names)
    for step in package.get('publication_preflight', []):
        validate_step(step, names)
    if package.get('stopped_recovery'):
        require(set(package['stopped_recovery']) == {'check', 'execute'}, 'Recovery requires check and execute steps')
        for step in package['stopped_recovery'].values():
            validate_step(step, names)
    if not (package.get('target') == 'development' and package.get('mode') == 'client_test'):
        require(package.get('expected_binary_sha256'), 'Current binary baseline is required')
        require(package.get('expected_compose_sha256'), 'Current configuration baseline is required')
    if package.get('binary'):
        require(package['binary'] in names, 'Undeclared server binary')


def validate_step(step, names):
    require(set(step) == {'script', 'args', 'timeout'}, 'Invalid hook step')
    require(step['script'] in names and step['script'].endswith('.py'), 'Hook script must be a hashed Python artifact')
    require(isinstance(step['args'], list) and all(isinstance(x, str) for x in step['args']), 'Invalid hook arguments')
    require(isinstance(step['timeout'], int) and 1 <= step['timeout'] <= 1800, 'Invalid hook timeout')


def check_baselines(package):
    require(digest(COMPOSE) == package['expected_compose_sha256'], 'Server configuration changed; rebase this package')
    for item in package.get('replacements', []):
        target = Path(item['target'])
        actual = digest(target) if target.is_file() else None
        require(actual == item['before_sha256'], 'Installed file changed: ' + str(target))
        require(target.parent.is_dir(), 'Missing target directory: ' + str(target.parent))


def current_binary():
    return execute(['docker', 'exec', WORLD, 'sha256sum', '/proc/1/exe']).split()[0]


def client_closed(package):
    if not package['requires_client_closed']:
        return
    ensure_closed()


def repair_publication_readback(payload):
    helper = payload / 'publication/publication_common.py'
    old = '6877982d6d62b8e6b02684df20e893faf0d8c15862abbbb4d4eacb95967fe7f5'
    if not helper.is_file() or digest(helper) != old:
        return
    replacement = Path(__file__).resolve().parent / 'publication_common.py'
    require(digest(replacement) == 'ead9846fbfa819421c5827c80a8ceb8b6601dea4d298e0436b74ff22255433c3',
            'Reviewed publication readback repair changed')
    shutil.copy2(replacement, helper)


def repair_editor_release_notes(payload):
    publication = payload / 'publication'
    config = publication / 'config.json'
    if not config.is_file() or json.loads(config.read_text()).get('id') != 'area52-featured-editor-session-20261102':
        return
    expected = {
        'config.json': 'f10b9d0f3ed2b96036ac29a95ed052840666bf4004664c8914906a9bf8933be7',
        'release-config.json': 'ab96aef7c2346750c55b9c9c11276396e91d9e08ae630f898b7c9ed8509ee21e',
        'publish_client_release.py': '10145bf8b8e5ed4ba9558a875815b22a8645a17f59e10b9b1be8a8634ce95385',
        'release/manifest.json': 'e4d5897d329b1d5b9bb28dcb89b3bc3d8a7ae6d5eb8969040adbad8c4e06ed13',
        'notes.md': '33db3f3f5598b9e5a4b327bd8dcc3f2fc31b38ac7cd3a8cd21cf9162490d09e5',
    }
    for name, value in expected.items():
        require((publication / name).is_file() and digest(publication / name) == value,
                'Reviewed editor publication recovery input changed: ' + name)
    target = publication / 'release/PATCH-NOTES.md'
    if target.exists():
        require(digest(target) == expected['notes.md'], 'Conflicting editor release notes; preserve for review')
    else:
        shutil.copy2(publication / 'notes.md', target)


def check_publication_templates(package, root):
    """Fresh activations must not ship superseded publication implementations."""
    if not package.get('publish'):
        return
    from stage_publication import FILES
    tools = Path(__file__).resolve().parent
    publication = root / 'publication'
    config = json.loads((publication / 'config.json').read_text())
    names = list(FILES)
    if config.get('client_release'):
        names += ['publish_client_release.py', 'verify_channel_promotion.py']
    for name in names:
        source = tools.parent / name if name == 'verify_channel_promotion.py' else tools / name
        staged = publication / name
        require(staged.is_file() and source.is_file() and digest(staged) == digest(source),
                'Prepared publication template is outdated: ' + name +
                '. Repackage with current templates before activation; preserve existing transactions.')


def run_step(step, payload, transaction, publication=False):
    if publication and not str(payload.resolve()).startswith('/mnt/') and sys.platform != 'win32':
        with tempfile.TemporaryDirectory(prefix='publication-bridge-', dir=Path(__file__).resolve().parent) as folder:
            bridge = Path(folder)
            copied_payload = bridge / 'payload'
            shutil.copytree(payload, copied_payload)
            repair_publication_readback(copied_payload)
            repair_editor_release_notes(copied_payload)
            pub = copied_payload / 'publication'
            if transaction.name == 'area52-shadow-waste-wardrobe-filter-20261113':
                require(digest(pub/'release-config.json') == '3276533f49000898c04dada694a91a6f1cf9eb3924caac89753f89f89f2373b3'
                        and digest(pub/'publish_client_release.py') == 'c625cdd18800bc7030835bb025223a0b771cc8be2f1eaab7273590b0050847a7',
                        'Rollover recovery inputs differ')
                replacement = Path(__file__).resolve().parent/'publish_client_release.py'
                require(digest(replacement) == '5c1b6bf0e9ff591719c88ba5d60ca5737f5d1d200d6a500d0951d01988ee4752',
                        'Reviewed rollover publisher changed')
                shutil.copy2(replacement, pub/'publish_client_release.py')
                config = json.loads((pub/'release-config.json').read_text())
                config['launcher'] = 'C:/Users/danie/Documents/Codex/bc316'
                (pub/'release-config.json').write_text(json.dumps(config))
            copied_transaction = bridge / 'transaction'
            copied_transaction.mkdir()
            if (transaction / 'state.json').is_file():
                shutil.copy2(transaction / 'state.json', copied_transaction / 'state.json')
            if (transaction / 'publication').is_dir():
                shutil.copytree(transaction / 'publication', copied_transaction / 'publication')
            try:
                run_step(step, copied_payload, copied_transaction, publication=True)
            finally:
                if (copied_transaction / 'publication').is_dir():
                    shutil.copytree(copied_transaction / 'publication', transaction / 'publication', dirs_exist_ok=True)
        return
    env = os.environ.copy()
    env['AREA52_PACKAGE_DIR'] = str(payload)
    env['AREA52_TRANSACTION_DIR'] = str(transaction)
    env['AREA52_ACTIVATION_RUNNER'] = str(Path(__file__).resolve())
    subprocess.run(['python3', str(relative_file(payload, step['script'])), *step['args']],
                   check=True, timeout=step['timeout'], env=env,
                   cwd=Path(__file__).resolve().parent if publication else payload)


def retain_startup_failure(transaction, phase, container):
    """Keep bounded local diagnostics before Compose replaces the container."""
    state = container['State']
    path = transaction / (phase + '-startup.log')
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
        stream.write((json.dumps({key: state.get(key) for key in
                                  ('Status', 'ExitCode', 'OOMKilled', 'StartedAt', 'FinishedAt')}) + '\n').encode())
        result = subprocess.run(['docker', 'logs', '--tail', '250', '--since', state['StartedAt'],
                                 container['Id']], capture_output=True, timeout=8)
        if result.returncode == 0:
            stream.write((result.stdout + result.stderr)[-131072:])


def ready(timeout=300, transaction=None, phase='candidate'):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        container = inspect(WORLD)
        state = container['State']
        if not state['Running']:
            if transaction is not None:
                try:
                    retain_startup_failure(transaction, phase, container)
                except (OSError, subprocess.SubprocessError, KeyError):
                    pass  # Diagnostic collection must never prevent rollback.
            raise RuntimeError('Worldserver exited during startup (exit code ' + str(state.get('ExitCode')) + ')')
        logs = execute(['docker', 'logs', '--since', state['StartedAt'], WORLD])
        if '(worldserver-daemon) ready...' in logs:
            return
        time.sleep(2)
    raise RuntimeError('Worldserver readiness timed out')


def gm(command):
    import base64
    import xml.etree.ElementTree as ET
    from xml.sax.saxutils import escape
    credentials = json.loads((PRIVATE / 'remote-gm/credentials.json').read_text())
    body = ('<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ns1="urn:AC">'
            '<SOAP-ENV:Body><ns1:executeCommand><command>' + escape(command) +
            '</command></ns1:executeCommand></SOAP-ENV:Body></SOAP-ENV:Envelope>')
    authorization = base64.b64encode((credentials['username'] + ':' + credentials['password']).encode()).decode()
    child = ('import json,sys,urllib.request\nr=json.load(sys.stdin)\n'
             'q=urllib.request.Request("http://127.0.0.1:7878/",data=r["body"].encode(),'
             'headers={"Content-Type":"text/xml; charset=utf-8","SOAPAction":"urn:AC#executeCommand",'
             '"Authorization":"Basic "+r["authorization"]})\n'
             'with urllib.request.urlopen(q,timeout=30) as s: print(s.read().decode())\n')
    result = subprocess.run(['nsenter', '-t', str(inspect(WORLD)['State']['Pid']), '-n', 'python3', '-c', child],
                            input=json.dumps({'body': body, 'authorization': authorization}),
                            text=True, capture_output=True, timeout=40)
    require(result.returncode == 0, 'GM command failed; credentials were not displayed')
    response = ET.fromstring(result.stdout)
    require(not any(e.tag.endswith('Fault') for e in response.iter()), 'GM command returned a SOAP fault')


def write_state(transaction, status, **fields):
    record = {'status': status, 'updated': time.time(), **fields}
    temporary = transaction / 'state.tmp'
    temporary.write_text(json.dumps(record, indent=2) + '\n')
    os.replace(temporary, transaction / 'state.json')
    print(status.replace('_', ' ').upper(), flush=True)


def activate_client_test(package, source, transaction):
    payload = transaction / 'payload'
    payload.mkdir()
    for artifact in package['artifacts']:
        target = payload / artifact['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(relative_file(source, artifact['path']), target)
    validate(package, payload)
    require(package.get('mode') == 'client_test', 'Client test mode required')
    (transaction / 'package.json').write_text(json.dumps(package, indent=2))
    applied = []
    try:
        client_closed(package)
        for hook in package['hooks']:
            run_step(hook['preflight'], payload, transaction)
        for hook in package['hooks']:
            run_step(hook['backup'], payload, transaction)
        write_state(transaction, 'applying_client_test')
        for hook in package['hooks']:
            client_closed(package)
            applied.append(hook)
            run_step(hook['apply'], payload, transaction)
        for hook in package['hooks']:
            run_step(hook['verify'], payload, transaction)
    except BaseException as error:
        try:
            for hook in reversed(applied):
                client_closed(package)
                run_step(hook['rollback'], payload, transaction)
            write_state(transaction, 'rolled_back' if applied else 'aborted', error=str(error))
        except BaseException as rollback_error:
            write_state(transaction, 'rollback_failed', error=str(error), rollback_error=str(rollback_error))
            raise RuntimeError('Client rollback needs review: ' + str(transaction)) from rollback_error
        raise
    write_state(transaction, 'complete', client_release='local test only; not published', server_restart=False)


def activate(package, source, transaction):
    payload = transaction / 'payload'
    payload.mkdir()
    for artifact in package['artifacts']:
        target = payload / artifact['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(relative_file(source, artifact['path']), target)
    validate(package, payload)
    (transaction / 'package.json').write_text(json.dumps(package, indent=2))
    protected = {n: inspect(n)['State']['StartedAt'] for n in PROTECTED}
    old_compose = transaction / 'compose.before.json'
    shutil.copy2(COMPOSE, old_compose)
    candidate = json.loads(COMPOSE.read_text())
    if package.get('binary'):
        binary = payload / package['binary']
        binary.chmod(0o755)
        service = candidate['services']['worldserver']
        service['volumes'] = [v for v in service['volumes'] if ':/area52-package:' not in v]
        service['volumes'].append(str(payload) + ':/area52-package:ro')
        service['entrypoint'] = ['/area52-package/' + package['binary']]
    candidate_path = transaction / 'compose.candidate.json'
    candidate_path.write_text(json.dumps(candidate, indent=2))
    execute(['docker', 'compose', '-f', str(candidate_path), '--profile', 'world-data-ready', 'config', '--quiet'])
    backups = []
    applied_hooks = []
    countdown = False
    stopped = False
    candidate_container = None
    try:
        for hook in package.get('hooks', []):
            run_step(hook['preflight'], payload, transaction)
        client_closed(package)
        gm('server info')
        gm('announce Area 52 restart in 3 minutes. ' + package['announcement'])
        countdown = True
        gm('server shutdown 180')
        write_state(transaction, 'countdown')
        deadline = time.monotonic() + 300
        while inspect(WORLD)['State']['Running']:
            require(time.monotonic() < deadline, 'Graceful shutdown timed out; no forced stop attempted')
            time.sleep(2)
        stopped = True
        write_state(transaction, 'applying')
        require(digest(COMPOSE) == digest(old_compose), 'Compose configuration changed during countdown')
        check_baselines(package)
        client_closed(package)
        for index, replacement in enumerate(package.get('replacements', [])):
            target = Path(replacement['target'])
            backup = transaction / ('file-' + str(index) + '.before')
            existed = target.exists()
            if existed:
                shutil.copy2(target, backup)
            backups.append((target, backup, existed))
            atomic_copy(payload / replacement['artifact'], target)
        for hook in package.get('hooks', []):
            run_step(hook['backup'], payload, transaction)
            applied_hooks.append(hook)
            run_step(hook['apply'], payload, transaction)
        atomic_copy(candidate_path, COMPOSE)
        compose('up', '-d', '--no-deps', 'worldserver')
        candidate_container = inspect(WORLD)['Id']
        ready(transaction=transaction)
        expected = next((a['sha256'] for a in package['artifacts'] if a['path'] == package.get('binary')),
                        package['expected_binary_sha256'])
        # The ready banner precedes ScriptMgr::OnStartup and the world command queue.
        # Use the same read-only command required before countdown to prove responsiveness.
        gm('server info')
        require(current_binary() == expected, 'Running binary hash mismatch')
        for hook in package.get('hooks', []):
            run_step(hook['verify'], payload, transaction)
        require(protected == {n: inspect(n)['State']['StartedAt'] for n in protected},
                'Authentication or database service restarted unexpectedly')
    except BaseException as error:
        if stopped:
            try:
                if candidate_container and not (transaction / 'candidate-startup.log').exists():
                    try:
                        retain_startup_failure(transaction, 'candidate', inspect(candidate_container))
                    except (OSError, subprocess.SubprocessError, RuntimeError, KeyError):
                        pass  # Preserve the original failure and proceed with rollback.
                compose('stop', '-t', '60', 'worldserver')
                for hook in reversed(applied_hooks):
                    run_step(hook['rollback'], payload, transaction)
                for target, backup, existed in reversed(backups):
                    if existed:
                        atomic_copy(backup, target)
                    else:
                        target.unlink(missing_ok=True)
                atomic_copy(old_compose, COMPOSE)
                compose('up', '-d', '--no-deps', 'worldserver')
                ready(transaction=transaction, phase='rollback')
                require(current_binary() == package['expected_binary_sha256'], 'Rollback binary mismatch')
                write_state(transaction, 'rolled_back', error=str(error))
            except BaseException as rollback_error:
                write_state(transaction, 'rollback_failed', error=str(error), rollback_error=str(rollback_error))
                raise RuntimeError('Rollback incomplete. Stop and inspect ' + str(transaction)) from rollback_error
        else:
            if countdown:
                try:
                    gm('server shutdown cancel')
                except Exception:
                    write_state(transaction, 'cancel_failed', error=str(error))
                    raise RuntimeError('Could not confirm countdown cancellation. Inspect worldserver immediately.') from error
            write_state(transaction, 'aborted', error=str(error))
        raise
    write_state(transaction, 'server_ready')
    publish(package, payload, transaction)


def publish(package, payload, transaction):
    try:
        for step in package.get('publish', []):
            run_step(step, payload, transaction, publication=True)
    except BaseException as error:
        write_state(transaction, 'publish_failed', error=str(error))
        raise RuntimeError('Server is ready, but client publication failed or other publication is incomplete. '
                           'Use -ResumePublish after review; no reactivation is needed: ' + str(transaction)) from error
    write_state(transaction, 'complete', client_release='published' if package.get('publish') else 'not required')


def resume_publish(package, transaction, check_only=False):
    saved = json.loads((transaction / 'package.json').read_text())
    require(saved == package, 'Publication resume requires the original immutable package manifest')
    payload = transaction / 'payload'
    validate(saved, payload)
    state = json.loads((transaction / 'state.json').read_text())
    require(state.get('status') in ('server_ready', 'publish_failed', 'complete'),
            'Only a successfully deployed package can resume publication')
    if state['status'] == 'complete':
        print('Package already completed. No restart or publication performed.')
        return
    ready()
    expected = next((a['sha256'] for a in saved['artifacts'] if a['path'] == saved.get('binary')),
                    saved['expected_binary_sha256'])
    require(current_binary() == expected, 'Deployed binary changed; publication resume refused')
    require(digest(COMPOSE) == digest(transaction / 'compose.candidate.json'), 'Deployed compose changed')
    for item in saved.get('replacements', []):
        require(digest(item['target']) == digest(payload / item['artifact']), 'Deployed replacement changed')
    for step in saved.get('publication_preflight', []):
        run_step(step, payload, transaction, publication=True)
    if check_only:
        print('CHECK ONLY: publication resume validated; no publication performed.')
        return
    publish(saved, payload, transaction)


def main():
    import fcntl
    parser = argparse.ArgumentParser()
    parser.add_argument('package', type=Path)
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--resume-publish', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    selected = json.loads(args.package.read_text())
    if selected.get('target') == 'development' and selected.get('mode') == 'client_test':
        from development_client_activation import run
        run(args.package, args.check_only, args.resume_publish)
        return
    if selected.get('target') == 'development':
        from development_activation import run
        run(args.package, args.check_only, args.resume_publish)
        return
    require('target' not in selected, 'Unknown deployment target')
    TRANSACTIONS.mkdir(parents=True, exist_ok=True)
    with (TRANSACTIONS / 'activation.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        package = json.loads(args.package.read_text())
        validate(package, args.package.parent)
        transaction = TRANSACTIONS / package['id']
        if args.resume_publish:
            require(package.get('mode') != 'client_test', 'Local client tests have no publication to resume')
            require(transaction.is_dir(), 'No deployed transaction to resume')
            resume_publish(package, transaction, args.check_only)
            return
        if transaction.exists():
            state = json.loads((transaction / 'state.json').read_text()) if (transaction / 'state.json').exists() else {}
            require(state.get('status') == 'complete', 'Previous attempt needs review: ' + str(transaction))
            print('Package already completed. No restart performed.')
            return
        if package.get('stopped_recovery'):
            phase = 'check' if args.check_only else 'execute'
            run_step(package['stopped_recovery'][phase], args.package.parent, transaction)
            return
        hooks = args.package.parent / 'hooks'
        if (hooks / 'task-before.xml').is_file() and (hooks / 'Task.ps1').is_file():
            require(digest(hooks / 'Task.ps1') == digest(Path(__file__).with_name('CatalogTask.ps1')),
                    'Catalog task hook is outdated. Stage CatalogTask.ps1 as hooks/Task.ps1 before activation.')
        check_publication_templates(package, args.package.parent)
        for folder in TRANSACTIONS.iterdir():
            if folder.is_dir():
                state = json.loads((folder / 'state.json').read_text()) if (folder / 'state.json').exists() else {}
                require(state.get('status') in ('complete', 'rolled_back', 'aborted', 'superseded'),
                        'Unfinished deployment needs review: ' + str(folder))
        require(inspect(WORLD)['State']['Running'], 'Worldserver must be running for an announced activation')
        require(current_binary() == package['expected_binary_sha256'], 'Server version changed; rebase this package')
        check_baselines(package)
        client_closed(package)
        if package.get('mode') != 'client_test':
            gm('server info')
        for step in package.get('publication_preflight', []):
            run_step(step, args.package.parent, TRANSACTIONS / 'check-only', publication=True)
        print('Package integrity and installed baselines passed.', flush=True)
        if args.check_only:
            for hook in package.get('hooks', []):
                run_step(hook['preflight'], args.package.parent, TRANSACTIONS / 'check-only')
            print('CHECK ONLY: hook preflight passed; no announcement, shutdown, installation or publication performed.')
            return
        transaction.mkdir()
        write_state(transaction, 'preparing')
        if package.get('mode') == 'client_test':
            activate_client_test(package, args.package.parent, transaction)
        else:
            activate(package, args.package.parent, transaction)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('ACTIVATION STOPPED: ' + str(error), file=sys.stderr)
        sys.exit(1)
