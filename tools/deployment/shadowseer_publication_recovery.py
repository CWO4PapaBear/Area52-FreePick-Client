"""Exact publication-only recovery; original release payload and journal stay immutable."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

MANIFEST = '29943be17f254ffb4292e3ff79c465e03adfe15a53852862b9f3f45f98666e4f'
IDENTITY = 'area52-shadowseer-cloud-20261222-r3'
RUNNER = 'e2048ce01104401aa98c48f7b2cec2bc70bb7fbe77283c55d82d45e77cdb74a0'
VERIFIER = '7bb8d32308a10fa625ff3034a3916d65aa3329820d192cf57b2ff6d09b4bf217'

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def reviewed_path(root, target):
    if os.name == 'nt':
        from cloud_release_activation import windows_compare_path
        return windows_compare_path(str(target.resolve())).is_relative_to(windows_compare_path(str(root.resolve())))
    return target.resolve().is_relative_to(root.resolve())

def reviewed_inventory(root):
    manifest = json.loads((Path(root)/'cloud/publication/release/manifest.json').read_text())
    return {row['path']: row['sha256'] for component in manifest['components'] for row in component['files']
            if row['path'].casefold().startswith('interface/addons/area52mysticrules/')}

def matches_manifest(path):
    path = Path(path)
    if digest(path) != MANIFEST:
        return False
    package = json.loads(path.read_text())
    return package.get('id') == IDENTITY and package.get('runner_sha256') == RUNNER

def validate_sources(root, tx):
    root, tx = Path(root), Path(tx)
    if not matches_manifest(root/'package.json'):
        raise ValueError('Recovery does not match the exact original release')
    state = json.loads((tx/'receipt.json').read_text())
    if 'server_activate' not in state.get('done', []):
        raise ValueError('Publication recovery requires the completed server activation')
    source = Path(__file__).parent.parent/'verify_channel_promotion.py'
    if digest(source) != VERIFIER:
        raise ValueError('Recovery verifier differs from reviewed source')
    rows = [r for r in json.loads((root/'package.json').read_text())['artifacts']
            if r['path'].startswith('cloud/publication/')]
    if not rows:
        raise ValueError('Original publication inventory is missing')
    for row in rows:
        if digest(root/row['path']) != row['sha256']:
            raise ValueError('Original immutable publication artifact changed')
    return rows, source

def populate(root, destination, rows, source, config):
    for row in rows:
        relative = Path(row['path']).relative_to('cloud/publication')
        target = destination/'publication'/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root/row['path'], target)
    shutil.copy2(source, destination/'publication/verify_channel_promotion.py')
    sys.path[:0] = [config['launcher'], str(Path(config['launcher'])/'tools')]
    from launcher import fullclient, updater
    manifest = fullclient.validate(json.loads((root/'cloud/publication/release/manifest.json').read_text()), config['repo'])
    reviewed = {}
    for component in manifest['components']:
        record = component['files'][0]
        if not record['path'].casefold().startswith('interface/addons/area52mysticrules/'):
            continue
        target = destination/'client'/record['path']
        if not reviewed_path(destination/'client', target):
            raise ValueError('Invalid reviewed addon path')
        target.parent.mkdir(parents=True, exist_ok=True)
        fullclient.stage(component, target, destination/'cache', updater.fetch, lambda _: None)
        if digest(target) != record['sha256']:
            raise ValueError('Reviewed published addon differs from manifest')
        reviewed[record['path']] = record['sha256']
    if not reviewed:
        raise ValueError('Recovery must validate a nonempty reviewed addon inventory')
    record = {'original_manifest_sha256': MANIFEST, 'verifier_sha256': VERIFIER,
              'reviewed_addon_files': reviewed, 'original_payload_unchanged': True}
    (destination/'ready.json').write_text(json.dumps(record, indent=2))

def verify_bridge(root, destination, rows):
    receipt = json.loads((destination/'ready.json').read_text())
    if receipt['original_manifest_sha256'] != MANIFEST or receipt['verifier_sha256'] != VERIFIER:
        raise ValueError('Recovery bridge belongs to another release')
    if digest(destination/'publication/verify_channel_promotion.py') != VERIFIER:
        raise ValueError('Recovery bridge verifier changed')
    for row in rows:
        relative = Path(row['path']).relative_to('cloud/publication')
        if digest(destination/'publication'/relative) != row['sha256']:
            raise ValueError('Recovery bridge publication artifact changed')
    if not receipt['reviewed_addon_files'] or receipt['reviewed_addon_files'] != reviewed_inventory(root):
        raise ValueError('Recovery addon inventory missing')
    for relative, expected in receipt['reviewed_addon_files'].items():
        if digest(destination/'client'/relative) != expected:
            raise ValueError('Recovery bridge addon changed')

@contextmanager
def publication_bridge(root, tx, config, read_only):
    root, tx = Path(root), Path(tx)
    rows, source = validate_sources(root, tx)
    if read_only:
        with tempfile.TemporaryDirectory(prefix='area52-shadowseer-publication-') as temporary:
            destination = Path(temporary)
            populate(root, destination, rows, source, config)
            verify_bridge(root, destination, rows)
            yield destination/'publication'
        return
    destination = tx/'recovery/launcher-verifier-v2'
    if not destination.exists():
        destination.mkdir(parents=True)
        populate(root, destination, rows, source, config)
    verify_bridge(root, destination, rows)
    yield destination/'publication'
