import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

ROOT = Path('/srv/area52-staging')
WORLD = 'area52-staging-worldserver-1'
DATABASE = 'area52-staging-database-1'
STATUS = ROOT / 'etc/pilot-verified-access.json'
CLIENT = Path('/mnt/d/DML WOTLK Client Side/Ascension A52 Free Pick/ascension-live/ascension-live/Data/area-52')
CLIENT_CERTIFICATION = CLIENT.parents[1] / 'Interface/AddOns/Area52MysticRules/TesterCertification.lua'

WALLET_TABLES = ','.join("'" + name + "'" for name in (
    'account_bazaar_token_reserve', 'area52_account_wallet_balance', 'area52_account_wallet_migration',
    'area52_account_wallet_legacy_source', 'area52_account_wallet_operation', 'area52_account_wallet_reserve',
    'area52_account_wallet_reserve_operation', 'area52_account_wallet_bound_refund',
    'area52_account_wallet_bound_refund_redemption', 'area52_account_wallet_physical_guard',
    'area52_account_wallet_cap_guard', 'area52_account_wallet_source_guard'))
WALLET_SCHEMA_QUERIES = (
    "SELECT JSON_ARRAY(TABLE_NAME,ENGINE,TABLE_COLLATION,CREATE_OPTIONS) FROM information_schema.tables "
    "WHERE TABLE_SCHEMA='acore_characters' AND TABLE_NAME IN (" + WALLET_TABLES + ") ORDER BY TABLE_NAME",
    "SELECT JSON_ARRAY(TABLE_NAME,COLUMN_NAME,COLUMN_TYPE,IS_NULLABLE,COLUMN_DEFAULT,EXTRA,COLLATION_NAME) "
    "FROM information_schema.columns WHERE TABLE_SCHEMA='acore_characters' AND TABLE_NAME IN (" +
    WALLET_TABLES + ") ORDER BY TABLE_NAME,ORDINAL_POSITION",
    "SELECT JSON_ARRAY(TABLE_NAME,INDEX_NAME,NON_UNIQUE,SEQ_IN_INDEX,COLUMN_NAME,SUB_PART,INDEX_TYPE) "
    "FROM information_schema.statistics WHERE TABLE_SCHEMA='acore_characters' AND TABLE_NAME IN (" +
    WALLET_TABLES + ") ORDER BY TABLE_NAME,INDEX_NAME,SEQ_IN_INDEX",
    "SELECT JSON_ARRAY(t.TABLE_NAME,t.CONSTRAINT_NAME,t.CONSTRAINT_TYPE,c.CHECK_CLAUSE) "
    "FROM information_schema.table_constraints t LEFT JOIN information_schema.check_constraints c "
    "ON c.CONSTRAINT_SCHEMA=t.CONSTRAINT_SCHEMA AND c.CONSTRAINT_NAME=t.CONSTRAINT_NAME "
    "WHERE t.TABLE_SCHEMA='acore_characters' AND t.TABLE_NAME IN (" + WALLET_TABLES +
    ") ORDER BY t.TABLE_NAME,t.CONSTRAINT_NAME")
# Owner-approved November 26, packaging/preflight only. Execution still requires
# a separate explicit activation instruction. No other DLL or package is allowed.
PREVIEW_NATIVE_TEST = {
    'id': 'area52-featured-unified-preview-development-20261126-r1',
    'before': '25f6797ce80acc85e7a57efd81a3a667585d47cb11c0d63ce619eba8c680f9bf',
    'after': '77ac2c61bff4178476703cadd662f8b765e917642d6f87e680c20b1ecb203c23',
}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def command(args, data=None, timeout=120):
    result = subprocess.run(args, input=data, capture_output=True, timeout=timeout)
    operation = args[0]
    if args[0] == 'docker' and len(args) > 1 and args[1] in (
            'inspect', 'container', 'exec', 'stop', 'rename', 'create', 'start', 'rm', 'logs'):
        operation += ' ' + args[1]
    require(result.returncode == 0,
            'Cloud operation failed: ' + operation + '; exit ' + str(result.returncode)
            + '; private diagnostics withheld')
    return result.stdout


def inspect(name):
    return json.loads(command(['docker', 'inspect', name]))[0]


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def sql(query):
    return command(['docker', 'exec', '-i', DATABASE, 'sh', '-c',
                    'MYSQL_PWD="$(cat /run/secrets/mysql-root-password)" exec mysql -uroot -BN --raw --default-character-set=utf8mb4 acore_world'],
                   query.encode())


def fingerprint(container):
    data = {key: container[key] for key in ('Config', 'HostConfig', 'Mounts', 'Path', 'Args')}
    data['Mounts'] = sorted(data['Mounts'], key=lambda mount: mount['Destination'])
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def validate(package, payload):
    require(package.get('schema') == 1 and package.get('target') == 'cloud', 'Cloud target required')
    require(re.fullmatch(r'[a-z0-9-]{3,80}', package.get('id', '')), 'Invalid package identifier')
    require(package.get('extensions_dll') == 'excluded', 'DLL changes excluded')
    require(package.get('publication_scope') == 'cloud_server_only' and not package.get('publish'),
            'Cloud activation cannot publish')
    clients = package.get('client_replacements', [])
    require(not clients, 'Cloud client delivery must use the launcher release')
    require(bool(package.get('requires_client_closed')) == bool(clients), 'Client closure requirement mismatch')
    names = set()
    for artifact in package['artifacts']:
        path = (payload / artifact['path']).resolve()
        require(path.is_relative_to(payload.resolve()) and path.is_file(), 'Invalid artifact path')
        require(artifact['path'] not in names, 'Duplicate artifact')
        names.add(artifact['path'])
        require(digest(path) == artifact['sha256'], 'Artifact hash mismatch: ' + artifact['path'])
    for key in ('binary', 'apply', 'rollback', 'status'):
        require(package[key] in names, 'Missing declared artifact: ' + key)
    targets = set()
    for item in clients:
        target = Path(item['target'])
        require((target.parent == CLIENT and target.name in ('patch-D.MPQ', 'patch-E.MPQ'))
                or target == CLIENT_CERTIFICATION,
                'Unapproved cloud client target')
        require(str(target) not in targets and item['artifact'] in names, 'Invalid client artifact')
        targets.add(str(target))
    for item in package.get('configuration_replacements', []):
        target = Path(item['target'])
        require(target in (ROOT / 'etc/worldserver.conf', ROOT / 'etc/certification-ledger.json'),
                'Unapproved Cloud configuration target')
        require(str(target) not in targets and item['artifact'] in names, 'Invalid configuration artifact')
        require(any(Path(row['path']) == target and row['sha256'] == item['before_sha256']
                    for row in package['configuration']), 'Configuration replacement lacks baseline guard')
        targets.add(str(target))
    dbc_names = set()
    for item in package.get('server_dbc_overrides', []):
        require(item['name'] in ('Spell.dbc', 'SpellAffect.dbc', 'SpellItemEnchantment.dbc', 'Item.dbc',
                                'VanityCollection.dbc', 'CharacterAdvancement.dbc'),
                'Unapproved server DBC')
        require(item['name'] not in dbc_names and item['artifact'] in names, 'Invalid server DBC artifact')
        require(re.fullmatch(r'[0-9a-f]{64}', item['before_sha256']) is not None, 'Invalid server DBC baseline')
        dbc_names.add(item['name'])
    require(package['runner_sha256'] == digest(__file__), 'Cloud runner changed; requalify package')
    if 'rollback_rows_sha256' in package:
        require(re.fullmatch(r'[0-9a-f]{64}', package['rollback_rows_sha256']) is not None,
                'Invalid rollback row digest')
    require(type(package.get('featured_cosmetic_v2_rollback_guard', False)) is bool,
            'Invalid cosmetic rollback guard')
    require(type(package.get('account_outfit_readback', False)) is bool, 'Invalid account outfit readback')
    recovery = package.get('account_outfit_recovery_rows_sha256', [])
    require(isinstance(recovery, list) and (not recovery or package.get('account_outfit_readback'))
            and len(recovery) <= 1 and all(isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value)
                                         for value in recovery), 'Invalid account outfit recovery digest')
    require(type(package.get('account_wallet_rollback_guard', False)) is bool, 'Invalid account wallet guard')
    columns = r'`[A-Za-z0-9_]+`(?:,`[A-Za-z0-9_]+`)*'
    tables = r'(?:conditions|creature_template|creature_template_model|acore_characters\.(?:area52_build|area52_build_revision|area52_build_featured|area52_build_archetype)|spell_script_names|spell_ranks|spell_bonus_data|spell_proc|spell_dbc|spell_group|spell_group_stack_rules|item_template|coa_client_vanity_collection|quest_template|quest_template_addon|item_loot_template|manastorm_cache_bracket|manastorm_cache_unlock_requirement|gameobject_template|npc_vendor|acore_playerbots\.(?:playerbots_legendary_class|playerbots_legendary_weight|playerbots_custom_strategy|playerbots_legendary_pick|playerbots_legendary_enchant))'
    pattern = r'SELECT JSON_ARRAY\(' + columns + r'\) FROM ' + tables
    literal = r"(?:-?[0-9]+|'[A-Za-z0-9_-]+')"
    term = r'[A-Za-z0-9_]+\s*(?:=\s*' + literal + r'|IN\s*\(' + literal + r'(?:,\s*' + literal + r')*\))'
    pattern += r' WHERE ' + term + r'(?:\s+(?:AND|OR)\s+' + term + r')* ORDER BY ' + columns
    queries = [query.strip() for query in package['verification_query'].split(';') if query.strip()]
    outfit_query = ('SELECT JSON_ARRAY(c.account,o.guid,c.name,o.name,o.appearances) FROM '
                    'acore_characters.character_appearance_outfit o JOIN acore_characters.characters c '
                    'ON c.guid=o.guid ORDER BY c.account,o.guid,HEX(o.name)')
    wallet_queries = WALLET_SCHEMA_QUERIES if package.get('account_wallet_rollback_guard') else ()
    require(queries and all(re.fullmatch(pattern, query) or query in wallet_queries or
                           (package.get('account_outfit_readback') and query == outfit_query) for query in queries),
            'Preflight requires allowlisted read-only row queries')


def check_cosmetic_rollback(package):
    if not package.get('featured_cosmetic_v2_rollback_guard'):
        return
    result = sql("SELECT COUNT(*) FROM acore_characters.area52_build_revision WHERE "
                 "LOCATE(CONCAT('###AREA52_FEATURED_COSMETICS',CHAR(10),'2:'),"
                 "UNHEX(JSON_UNQUOTE(JSON_EXTRACT(document,'$.wire'))))>0;").strip()
    require(result == b'0',
            'Rollback blocked: six-slot Featured revisions require the new reader; '
            'saved builds and ownership retained. Prepare a compatible recovery package.')


def check_server_dbcs(current, package):
    for item in package.get('server_dbc_overrides', []):
        target = '/data/dbc/' + item['name']
        matches = [mount for mount in current['Mounts'] if mount['Type'] == 'bind'
                   and (target == mount['Destination'] or target.startswith(mount['Destination'].rstrip('/') + '/'))]
        require(bool(matches), 'Missing server DBC baseline mount')
        mount = max(matches, key=lambda row: len(row['Destination']))
        source = Path(mount['Source'])
        relative = target[len(mount['Destination']):].lstrip('/')
        if relative:
            source = source / relative
        require(digest(source) == item['before_sha256'], 'Server DBC baseline drift: ' + item['name'])


def readback(package):
    data = sql(package['verification_query'])
    if package.get('account_outfit_readback'):
        exists = sql("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='acore_characters' "
                     "AND table_name='account_appearance_outfit';")
        require(exists in (b'0\n', b'1\n'), 'Invalid account outfit table readback')
        data += exists
        if exists == b'1\n':
            data += sql('SELECT account_id,HEX(name),HEX(appearances) FROM '
                        'acore_characters.account_appearance_outfit ORDER BY account_id,HEX(name);')
    return hashlib.sha256(data).hexdigest()


def restore_rows(package, payload):
    current = readback(package)
    if current == package['before_rows_sha256']:
        return
    if package.get('account_outfit_readback') and current == package.get('rollback_rows_sha256'):
        return
    require(current in [package['after_rows_sha256'], *package.get('account_outfit_recovery_rows_sha256', [])],
            'Cloud rollback blocked by unexpected database state; retain transaction for review')
    sql('START TRANSACTION;\n' + (payload / package['rollback']).read_text() + '\nCOMMIT;')
    require(readback(package) == package.get('rollback_rows_sha256', package['before_rows_sha256']), 'Rollback row mismatch')


def check_wallet_rollback(package):
    if not package.get('account_wallet_rollback_guard'):
        return
    state = sql("SELECT CASE WHEN EXISTS(SELECT 1 FROM information_schema.tables "
                "WHERE table_schema='acore_characters' AND table_name='area52_account_wallet_migration') "
                "THEN 1 WHEN EXISTS(SELECT 1 FROM information_schema.tables "
                "WHERE table_schema='acore_characters' AND table_name LIKE 'area52_account_wallet%') "
                "THEN 2 ELSE 0 END;").strip()
    require(state in (b'0', b'1'), 'Rollback blocked: incomplete or unreadable wallet schema; retain all records.')
    if state == b'0':
        return
    used = sql("SELECT EXISTS(SELECT 1 FROM acore_characters.area52_account_wallet_migration LIMIT 1) "
               "OR EXISTS(SELECT 1 FROM acore_characters.area52_account_wallet_balance LIMIT 1);").strip()
    require(used == b'0',
            'Rollback blocked: account wallets require a compatible server; retain balances, '
            'receipts, escrow and migration records. Prepare a compatible recovery package.')


def retained_name(package):
    return WORLD + '-before-' + package['id']


def check_deployment_target(package):
    require(not (ROOT / 'deployments' / package['id']).exists(),
            'Existing cloud transaction requires review; no automatic replay')
    names = command(['docker', 'container', 'ls', '--all', '--format', '{{.Names}}']).decode().splitlines()
    require(retained_name(package) not in names,
            'Cloud backup container already exists; preserve it and prepare a fresh package ID')


def preflight(package, payload):
    validate(package, payload)
    check_cosmetic_rollback(package)
    check_wallet_rollback(package)
    require(os.access(payload / package['binary'], os.X_OK),
            'Cloud candidate binary is not executable; repair staged file permissions before activation')
    client_closed(package)
    for item in package.get('client_replacements', []):
        require(digest(item['target']) == item['before_sha256'], 'Local client archive drift')
    current = inspect(WORLD)
    check_server_dbcs(current, package)
    require(current['State']['Running'], 'Cloud worldserver is not running')
    require(fingerprint(current) == package['expected_container_sha256'], 'Cloud container drift')
    require(command(['docker', 'exec', WORLD, 'sha256sum', '/proc/1/exe']).decode().split()[0]
            == package['expected_binary_sha256'], 'Cloud binary drift')
    require(digest(STATUS) == package['expected_status_sha256'], 'Cloud status drift')
    for item in package['configuration']:
        path = Path(item['path'])
        require(path.resolve().is_relative_to((ROOT / 'etc').resolve()), 'Invalid configuration guard')
        require(digest(path) == item['sha256'], 'Cloud configuration drift')
    require(readback(package) == package['before_rows_sha256'], 'Cloud database rows changed')
    check_certification_file()
    check_deployment_target(package)
    require(isinstance(package.get('announcement'), str) and
            1 <= len(package['announcement']) <= 180 and
            not any(ord(c) < 32 or c == '|' for c in package['announcement']),
            'Cloud shutdown requires a short plain-text repair reason')
    gm('server info')
    print('Cloud-only integrity, binary, configuration, status and SQL preflight passed.', flush=True)
    return current


def check_certification_file():
    text = (ROOT / 'etc/worldserver.conf').read_text()
    enabled = re.findall(r'(?m)^CoA\.FreePick\.TesterCertification\s*=\s*(\d+)\s*$', text)
    require(len(enabled) <= 1, 'Duplicate certification enable settings')
    if enabled != ['1']:
        return
    paths = re.findall(r'(?m)^CoA\.FreePick\.CertificationFile\s*=\s*"([^"\r\n]+)"\s*$', text)
    require(len(paths) == 1 and paths[0].startswith('/'), 'Certification ledger path is missing or ambiguous')
    try:
        command(['docker', 'exec', WORLD, 'test', '-f', paths[0]])
        command(['docker', 'exec', WORLD, 'test', '-r', paths[0]])
    except RuntimeError as error:
        raise RuntimeError('Certification is enabled but its ledger is unavailable inside Cloud worldserver') from error


def client_closed(package):
    if package.get('requires_client_closed'):
        from client_state import ensure_closed
        ensure_closed()


def gm(text):
    path = ROOT / 'control/cloud_gm.py'
    require(path.is_file() and path.stat().st_uid == 0 and not path.stat().st_mode & 0o022,
            'Cloud command helper must be root-owned and protected')
    spec = importlib.util.spec_from_file_location('area52_cloud_gm', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.execute(text)


def shutdown_notice(package, current):
    online = sql('SELECT COUNT(*) FROM acore_characters.characters WHERE online <> 0;').decode().strip()
    require(online.isdecimal(), 'Cloud online population could not be established')
    restart = current['HostConfig'].get('RestartPolicy', {}).get('Name', 'no')
    command(['docker', 'update', '--restart', 'no', WORLD])
    try:
        if int(online) == 0:
            command(['docker', 'stop', '--time', '60', WORLD])
            require(not inspect(WORLD)['State']['Running'], 'Empty Cloud worldserver did not stop')
            return
        gm('announce Server restart in 3 minutes: ' + package['announcement'])
        started = time.monotonic()
        gm('server shutdown 180')
        while time.monotonic() - started < 240:
            state = inspect(WORLD)
            require(state['Id'] == current['Id'], 'Cloud container changed during countdown')
            if not state['State']['Running']:
                require(time.monotonic() - started >= 175, 'Cloud exited before shutdown countdown completed')
                return
            time.sleep(2)
        raise RuntimeError('Cloud shutdown countdown did not complete')
    except Exception:
        if inspect(WORLD)['State']['Running']:
            gm('server shutdown cancel')
        command(['docker', 'update', '--restart', restart, WORLD])
        raise


def create_args(current, binary, overrides=(), payload=None):
    host = current['HostConfig']
    require(host['NetworkMode'].startswith('container:'), 'Unexpected cloud network')
    require(not host.get('Privileged') and not host.get('PortBindings'), 'Unsupported cloud host options')
    restart = host.get('RestartPolicy', {}).get('Name', 'no')
    require(restart in ('no', 'always', 'unless-stopped'), 'Unsupported cloud restart policy')
    args = ['docker', 'create', '--name', WORLD, '--network', host['NetworkMode'], '--restart', restart]
    replacements = {'/data/dbc/' + item['name']: str(payload / item['artifact']) for item in overrides}
    mounted = set()
    for mount in current['Mounts']:
        require(mount['Type'] == 'bind', 'Unsupported cloud mount')
        source = str(binary) if mount['Destination'] == '/candidate' else mount['Source']
        destination = mount['Destination']
        if destination in replacements:
            source = replacements[destination]
        args += ['-v', source + ':' + destination + (':ro' if destination in replacements or not mount['RW'] else '')]
        mounted.add(destination)
    for destination, source in replacements.items():
        if destination not in mounted:
            args += ['-v', source + ':' + destination + ':ro']
    config = current['Config']
    for value in config.get('Env') or []:
        args += ['-e', value]
    if config.get('WorkingDir'):
        args += ['-w', config['WorkingDir']]
    if config.get('User'):
        args += ['--user', config['User']]
    args += ['--entrypoint', current['Path'], current['Image'], *current['Args']]
    return args


def ready(expected, wallet=False):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        require(inspect(WORLD)['State']['Running'], 'Cloud worldserver exited during startup')
        logs = command(['docker', 'logs', WORLD])
        if wallet:
            require(not any(marker in logs.lower() for marker in (
                b'account wallet runtime validation failed',
                b'account wallet disabled configuration refused',
                b'account wallet blocked startup')),
                'Cloud wallet startup blocked; retain wallet data and review the failure')
        if b'world initialized' in logs.lower():
            require(command(['docker', 'exec', WORLD, 'sha256sum', '/proc/1/exe']).decode().split()[0]
                    == expected, 'Cloud runtime hash mismatch')
            return
        time.sleep(2)
    raise RuntimeError('Cloud startup readiness timed out')


def run(manifest, check_only, resume_publish=False):
    require(not resume_publish, 'Cloud packages have no publication to resume')
    payload = manifest.parent
    package = json.loads(manifest.read_text())
    current = preflight(package, payload)
    create_args(current, payload / package['binary'], package.get('server_dbc_overrides', []), payload)
    if check_only:
        print('CHECK ONLY: Cloud Server; no activation, restart, installation or publication performed.')
        return
    import fcntl
    transactions = ROOT / 'deployments'
    transactions.mkdir(exist_ok=True)
    with (transactions / 'activation.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        preflight(package, payload)
        tx = transactions / package['id']
        check_deployment_target(package)
        protected = {name: inspect(name)['Id'] for name in
                     ('area52-staging-database-1', 'area52-staging-authserver-1')}
        tx.mkdir(mode=0o700)
        shutil.copytree(payload, tx / 'payload')
        payload = tx / 'payload'
        validate(package, payload)
        shutil.copy2(STATUS, tx / 'status.before.json')
        for index, item in enumerate(package.get('client_replacements', [])):
            shutil.copy2(item['target'], tx / ('client-before-' + str(index)))
        for index, item in enumerate(package.get('configuration_replacements', [])):
            shutil.copy2(item['target'], tx / ('configuration-before-' + str(index)))
        (tx / 'container.before.json').write_text(json.dumps(current))
        retained = retained_name(package)
        state = {'status': 'prepared', 'retained_container': retained}
        def record(value):
            state['status'] = value
            (tx / 'state.json').write_text(json.dumps(state, indent=2))
        renamed = False
        changed = False
        changed_clients = []
        changed_configuration = []
        try:
            record('announcing_cloud_shutdown')
            shutdown_notice(package, current)
            record('stopping_cloud')
            command(['docker', 'stop', '--time', '60', WORLD])
            require(readback(package) == package['before_rows_sha256'], 'SQL changed while stopping')
            check_server_dbcs(current, package)
            record('retaining_cloud')
            command(['docker', 'rename', WORLD, retained])
            renamed = True
            changed = True
            record('applying_payload')
            sql('START TRANSACTION;\n' + (payload / package['apply']).read_text() + '\nCOMMIT;')
            require(readback(package) == package['after_rows_sha256'], 'Applied SQL readback mismatch')
            temporary = STATUS.with_suffix('.activation-tmp')
            require(not temporary.exists(), 'Status temporary file exists')
            shutil.copy2(payload / package['status'], temporary)
            os.replace(temporary, STATUS)
            for index, item in enumerate(package.get('configuration_replacements', [])):
                require(digest(item['target']) == item['before_sha256'], 'Configuration changed during activation')
                target = Path(item['target'])
                temporary = target.with_suffix('.activation-tmp')
                require(not temporary.exists(), 'Configuration temporary file exists')
                shutil.copy2(payload / item['artifact'], temporary)
                changed_configuration.append((index, item))
                os.replace(temporary, target)
                require(digest(target) == digest(payload / item['artifact']), 'Configuration readback mismatch')
            for index, item in enumerate(package.get('client_replacements', [])):
                client_closed(package)
                require(digest(item['target']) == item['before_sha256'], 'Client archive changed during activation')
                target = Path(item['target'])
                temporary = target.with_suffix('.activation-tmp')
                require(not temporary.exists(), 'Client temporary file exists')
                shutil.copy2(payload / item['artifact'], temporary)
                changed_clients.append((index, item))
                os.replace(temporary, target)
                require(digest(target) == digest(payload / item['artifact']), 'Client archive readback mismatch')
            record('creating_cloud')
            command(create_args(current, payload / package['binary'], package.get('server_dbc_overrides', []), payload))
            record('starting_cloud')
            command(['docker', 'start', WORLD])
            expected = digest(payload / package['binary'])
            record('verifying_cloud')
            ready(expected, wallet=True) if package.get('account_wallet_rollback_guard') else ready(expected)
            require(all(inspect(name)['Id'] == identity for name, identity in protected.items()),
                    'Protected container identity changed')
            record('complete')
            print('Cloud activation complete. Original container retained; nothing published.')
        except Exception as error:
            state['failed_phase'] = state['status']
            state['error_category'] = type(error).__name__
            record('rollback_required')
            if not renamed and state['failed_phase'] == 'announcing_cloud_shutdown':
                raise
            if renamed:
                exists = subprocess.run(['docker', 'inspect', WORLD], capture_output=True).returncode == 0
                if exists:
                    command(['docker', 'stop', '--time', '60', WORLD])
                try:
                    check_cosmetic_rollback(package)
                    check_wallet_rollback(package)
                except Exception:
                    record('rollback_blocked')
                    raise
                if exists:
                    command(['docker', 'rm', WORLD])
                if changed:
                    restore_rows(package, payload)
                    shutil.copy2(tx / 'status.before.json', STATUS)
                for index, item in reversed(changed_clients):
                    client_closed(package)
                    require(digest(item['target']) in (item['before_sha256'], digest(payload / item['artifact'])),
                            'Client rollback blocked by unrelated file change')
                    shutil.copy2(tx / ('client-before-' + str(index)), item['target'])
                    require(digest(item['target']) == item['before_sha256'], 'Client rollback mismatch')
                for index, item in reversed(changed_configuration):
                    require(digest(item['target']) in (item['before_sha256'], digest(payload / item['artifact'])),
                            'Configuration rollback blocked by unrelated change')
                    shutil.copy2(tx / ('configuration-before-' + str(index)), item['target'])
                    require(digest(item['target']) == item['before_sha256'], 'Configuration rollback mismatch')
                command(['docker', 'rename', retained, WORLD])
            command(['docker', 'update', '--restart',
                     current['HostConfig'].get('RestartPolicy', {}).get('Name', 'no'), WORLD])
            command(['docker', 'start', WORLD])
            record('rolled_back')
            raise


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    run(args.manifest, args.check_only)
