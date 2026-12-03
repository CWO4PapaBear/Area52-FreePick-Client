"""Development client-only transactions; never invoke realm operations."""
import json
from pathlib import Path
import activate as a

TRANSACTIONS = Path('/home/dml/builds/area52-gm-pilot/client-deployments')

def run(path, check_only=False, resume=False):
    import fcntl
    a.require(not resume, 'Development client tests have no publication')
    package = json.loads(path.read_text())
    a.require(package.get('target') == 'development' and package.get('mode') == 'client_test', 'Wrong client target')
    a.validate(package, path.parent)
    TRANSACTIONS.mkdir(parents=True, exist_ok=True)
    with (TRANSACTIONS/'activation.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        tx = TRANSACTIONS/package['id']
        for other in TRANSACTIONS.iterdir():
            if not other.is_dir(): continue
            state = json.loads((other/'state.json').read_text()) if (other/'state.json').exists() else {}
            a.require(state.get('status') in ('complete','aborted','rolled_back','superseded'), 'Unfinished client transaction: '+str(other))
        a.client_closed(package)
        if tx.exists():
            a.require(json.loads((tx/'package.json').read_text()) == package, 'Completed manifest differs')
            for hook in package['hooks']: a.run_step(hook['verify'], tx/'payload', tx)
            print('Development client package already complete; readback passed.')
            return
        for hook in package['hooks']: a.run_step(hook['preflight'], path.parent, TRANSACTIONS/'check-only')
        if check_only:
            print('Development client-only preflight passed; no installation or realm changes.')
            return
        tx.mkdir()
        a.write_state(tx,'preparing')
        a.activate_client_test(package,path.parent,tx)
        print('Development client installation completed; no restart or publication.')
