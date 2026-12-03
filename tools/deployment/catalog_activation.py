from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import time
import urllib.request
from notification_access import check as check_notification_access


def require(value, message):
    if not value:
        raise RuntimeError(message)


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def command(args, data=None, timeout=120):
    result = subprocess.run(args, input=data, capture_output=True, timeout=timeout)
    require(result.returncode == 0, 'Catalog operation failed: ' + args[0] + '; diagnostics withheld')
    return result.stdout


def inspect(name):
    return json.loads(command(['docker', 'inspect', name]))[0]


def sql(package, text):
    return command(['docker', 'exec', '-i', package['database_container'], 'sh', '-c',
                    'MYSQL_PWD="$(cat /run/secrets/mysql-root-password)" exec mysql -uroot -BN --raw'], text.encode())


def validate(package, payload):
    require(package.get('schema') == 1 and package.get('target') == 'cloud'
            and package.get('service') == 'featured_catalog', 'Invalid catalog service package')
    require(re.fullmatch(r'area52-[a-z0-9-]+', package['id']), 'Invalid package identifier')
    require(package.get('restart_game_servers') is False and not package.get('client_replacements'),
            'Catalog package cannot restart game servers or replace installed clients')
    require(package['runner_sha256'] == digest(__file__), 'Catalog runner hash mismatch')
    names = set()
    for entry in package['artifacts']:
        path = (payload / entry['path']).resolve()
        require(path.is_relative_to(payload.resolve()) and path.is_file(), 'Invalid artifact path')
        require(entry['path'] not in names and digest(path) == entry['sha256'], 'Artifact mismatch')
        names.add(entry['path'])
    require({'worker-image.tar', 'inputs.tar', 'worker.json', 'notification_access.py'} <= names, 'Missing catalog artifacts')
    require(re.fullmatch(r'[a-z0-9_]{1,32}', package['database_user']), 'Invalid database account')
    require(re.fullmatch(r'[a-z0-9-]+', package['container']), 'Invalid worker container')
    require(package['container'] not in package['game_containers'], 'Worker overlaps game container')
    require(Path(package['install_root']).is_relative_to('/srv/area52-staging/catalog'), 'Invalid install root')


def check_token(package):
    path = Path(package['token_file'])
    require(path.is_file(), 'Cloud catalog GitHub token is missing; run the private token helper first')
    require(not path.stat().st_mode & 0o077, 'Catalog token file permissions must be 0600')
    text = path.read_text().strip()
    require(text.startswith('GH_TOKEN=') and '\n' not in text and len(text) > 20, 'Invalid token file')
    request = urllib.request.Request('https://api.github.com/repos/' + package['repository'],
        headers={'Authorization': 'Bearer ' + text.split('=', 1)[1], 'User-Agent': 'Featured-Catalog-Preflight',
                 'Accept': 'application/vnd.github+json'})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
    except Exception:
        raise RuntimeError('Catalog repository credential read check failed; details withheld') from None
    require(result.get('permissions', {}).get('push') is True, 'Catalog credential lacks repository write access')


def preflight(package, payload):
    validate(package, payload)
    for name, image in package['game_containers'].items():
        container = inspect(name)
        require(container['State']['Running'] and container['Image'] == image, 'Cloud game baseline changed: ' + name)
    require(Path(package['signal_directory'], 'area52-featured-catalog.signal').is_file(), 'Cloud save signal missing')
    check_notification_access(package['signal_directory'])
    require(shutil.disk_usage('/srv/area52-staging').free >= package['required_free_bytes'], 'Insufficient Cloud storage')
    require(not Path(package['install_root']).exists(), 'Catalog installation already exists; review transaction')
    require(not command(['docker', 'ps', '-a', '--filter', 'name=^/' + package['container'] + '$', '-q']).strip(),
            'Catalog worker container already exists')
    user = package['database_user']
    require(sql(package, "SELECT COUNT(*) FROM mysql.user WHERE User='" + user + "';").strip() == b'0',
            'Catalog database account already exists')
    sql(package, 'SELECT archetype_id FROM acore_characters.area52_build_archetype LIMIT 1;'
                 'SELECT ItemID FROM acore_world.coa_client_vanity_collection LIMIT 1;')
    check_token(package)
    print('Cloud catalog artifact, game-baseline, signal, database and credential preflight passed.', flush=True)


def extract_inputs(archive, destination):
    with tarfile.open(archive) as stream:
        for member in stream.getmembers():
            require(member.isfile() or member.isdir(), 'Unsupported input archive entry')
            require((destination / member.name).resolve().is_relative_to(destination.resolve()), 'Unsafe archive path')
        stream.extractall(destination, filter='data')


def activate(package, payload):
    preflight(package, payload)
    root = Path(package['install_root'])
    root.mkdir(parents=True)
    receipt = root / 'activation.json'
    receipt.write_text(json.dumps({'status': 'preparing', 'package': package['id']}))
    user = package['database_user']
    created_user = False
    created_container = False
    try:
        command(['docker', 'load', '-i', str(payload / 'worker-image.tar')], timeout=600)
        require(json.loads(command(['docker', 'image', 'inspect', package['image']]))[0]['Id'] == package['image_id'],
                'Loaded worker image mismatch')
        extract_inputs(payload / 'inputs.tar', root)
        (root / 'state').mkdir()
        os.chown(root / 'state', 1000, 1000)
        (root / 'config').mkdir()
        shutil.copyfile(payload / 'worker.json', root / 'config/worker.json')
        password = secrets.token_hex(32)
        grants = "CREATE USER '" + user + "'@'%' IDENTIFIED BY '" + password + "';\n"
        for table in ('area52_build', 'area52_build_revision', 'area52_build_archetype', 'area52_build_featured'):
            grants += "GRANT SELECT ON acore_characters." + table + " TO '" + user + "'@'%';\n"
        grants += "GRANT SELECT ON acore_world.coa_client_vanity_collection TO '" + user + "'@'%';\n"
        created_user = True
        sql(package, grants)
        defaults = root / 'config/mysql.cnf'
        defaults.write_text('[client]\nhost=127.0.0.1\nport=3306\nuser=' + user
                            + '\npassword=' + password + '\n')
        defaults.chmod(0o600)
        os.chown(defaults, 1000, 1000)
        args = ['docker', 'create', '--name', package['container'], '--restart', 'unless-stopped',
                '--network', 'container:' + package['database_container'], '--read-only', '--user', '1000:1000', '--cap-drop', 'ALL',
                '--security-opt', 'no-new-privileges:true', '--tmpfs', '/tmp', '--env', 'GH_CONFIG_DIR=/tmp/gh',
                '--env-file', package['token_file']]
        for source, target in ((root / 'config', '/config:ro'), (root / 'inputs', '/inputs:ro'),
                               (root / 'state', '/state'), (Path(package['signal_directory']), '/signals:ro')):
            args += ['--volume', str(source) + ':' + target]
        args += [package['image_id']]
        command(args)
        created_container = True
        probe = ("import os,json; from events import Watcher,signal; from database import Database; "
                 "from catalog_worker import QUERY,PRICING_QUERY; assert os.getuid()==1000; "
                 "assert signal('/signals/area52-featured-catalog.signal'); "
                 "w=Watcher('/signals/area52-featured-catalog.signal'); w.close(); "
                 "c=json.load(open('/config/worker.json')); d=Database(c['database']); "
                 "assert d(QUERY); assert d(PRICING_QUERY)")
        command(['docker', 'run', '--rm', '--read-only', '--tmpfs', '/tmp', '--user', '1000:1000',
                 '--network', 'container:' + package['database_container'],
                 '--volumes-from', package['container'] + ':ro', '--entrypoint', 'python3',
                 package['image_id'], '-c', probe])
        command(['docker', 'start', package['container']])
        time.sleep(3)
        require(inspect(package['container'])['State']['Running'], 'Catalog worker failed to start')
        for name, image in package['game_containers'].items():
            require(inspect(name)['Image'] == image and inspect(name)['State']['Running'], 'Game container changed')
        receipt.write_text(json.dumps({'status': 'worker_running', 'package': package['id'],
                                      'publication': 'separate worker receipts; not yet claimed complete'}, indent=2))
        print('Catalog service started. Game servers were not restarted. Check worker delivery receipts.', flush=True)
    except Exception:
        if created_container:
            command(['docker', 'stop', package['container']])
        if created_user:
            sql(package, "DROP USER IF EXISTS '" + user + "'@'%';")
        receipt.write_text(json.dumps({'status': 'failed_retained', 'package': package['id']}))
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    package = json.loads(args.manifest.read_text())
    (preflight if args.check_only else activate)(package, args.manifest.parent)


if __name__ == '__main__':
    main()
