"""Cloud catalog-only handoff. Executed over SSH; never operates game services."""
import hashlib
import copy
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import urllib.request

ROOT = Path('/srv/area52-staging/catalog/area52-cloud-featured-catalog-20261119')
NAME = 'area52-featured-catalog'
MODULES = {'catalog_worker.py','catalog_rewards.py','catalog_auras.py'}


def module_bindings(request, directory):
    h=request['handoff'];modules=h.get('worker_modules',{})
    require(isinstance(modules,dict),'Invalid worker module map')
    result=[]
    for name,target in sorted(modules.items()):
        require(name in MODULES and target=='/opt/featured-catalog/'+name and
                re.fullmatch(r'[0-9a-f]{64}',h['artifacts'].get(name,'')), 'Unpinned or unsupported worker module')
        result.append(str(directory/name)+':'+target+':ro')
    return result


def runtime_hash(current):
    data={k:current[k] for k in ('Image','Config','HostConfig','Mounts')}
    require(len({m['Destination'] for m in data['Mounts']})==len(data['Mounts']),'Duplicate worker mount destinations')
    data['Mounts']=sorted(data['Mounts'],key=lambda m:m['Destination'])
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def upgrade_spec(request, current, network_id):
    body=copy.deepcopy(current['Config']);body.pop('Hostname',None);body.pop('Domainname',None)
    body['Image']=current['Image'];body['HostConfig']=copy.deepcopy(current['HostConfig'])
    if body['HostConfig'].get('OomKillDisable') is None:body['HostConfig']['OomKillDisable']=False
    destinations=set(request['handoff'].get('worker_modules',{}).values())
    body['HostConfig']['Binds']=[v for v in (body['HostConfig'].get('Binds') or []) if v.split(':')[1] not in destinations]+module_bindings(request,ROOT/'inputs'/request['id'])
    body['HostConfig']['NetworkMode']='container:'+network_id
    body['Labels']=dict(body.get('Labels') or {})
    body['Labels']['area52.catalog.handoff']=request['id']
    return body


def named_worker(name):
    p=subprocess.run(['docker','inspect',name],capture_output=True,timeout=30)
    if p.returncode:
        require(b'no such object:' in p.stderr.lower() or b'no such container:' in p.stderr.lower(),'Worker inspection failed')
        return None
    return json.loads(p.stdout)[0]


def create_worker(name, body):
    class Connection(http.client.HTTPConnection):
        def connect(self):
            self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
            self.sock.settimeout(60);self.sock.connect('/var/run/docker.sock')
    c=Connection('localhost',timeout=60)
    try:
        c.request('POST','/containers/create?name='+name,body=json.dumps(body),headers={'Content-Type':'application/json'})
        r=c.getresponse();data=r.read()
        require(r.status==201,'Worker creation rejected; retain recovery journal')
        return json.loads(data)['Id']
    finally:c.close()


def upgrade_worker(request):
    if not request['handoff'].get('worker_modules'):return
    _,backup=locations(request);original=json.loads((backup/'runtime-before.json').read_text())
    require(runtime_hash(original)==request['handoff']['worker_runtime_before_sha256'],'Saved worker runtime differs')
    retained=NAME+'-before-'+request['id'];candidate=NAME+'-candidate-'+request['id']
    world=named_worker('area52-staging-worldserver-1')
    require(world and world['State']['Running'],'Active Cloud worldserver network unavailable')
    body=upgrade_spec(request,original,world['Id'])
    current=named_worker(NAME);new=named_worker(candidate);old=named_worker(retained)
    if current and current['Config'].get('Labels',{}).get('area52.catalog.handoff')==request['id']:
        require(old and old['Id']==original['Id'] and not old['State']['Running'],'Retained worker missing or running')
        verify_upgrade(request,current,original,world['Id']);return
    require((current and current['Id']==original['Id']) or (old and old['Id']==original['Id']),'Original worker ownership differs')
    require(not (current or old)['State']['Running'],'Worker upgrade requires suspension')
    journal(backup/'upgrade.json',dict(status='creating',original=original['Id'],candidate=candidate,retained=retained,network=world['Id']))
    if not new:
        create_worker(candidate,body);new=named_worker(candidate)
    verify_upgrade(request,new,original,world['Id']);require(not new['State']['Running'],'Candidate worker unexpectedly running')
    if current:
        require(not old,'Retained worker name is occupied')
        subprocess.run(['docker','rename',NAME,retained],check=True,capture_output=True,timeout=30)
    subprocess.run(['docker','rename',candidate,NAME],check=True,capture_output=True,timeout=30)
    verify_upgrade(request,inspect_worker(),original,world['Id'])
    journal(backup/'upgrade.json',dict(status='complete',original=original['Id'],candidate=inspect_worker()['Id'],retained=retained,network=world['Id']))


def verify_upgrade(request, current, original, network_id):
    require(current is not None and current['Image']==original['Image'],'Candidate worker image differs')
    expected=upgrade_spec(request,original,network_id)
    for key in ('User','Env','WorkingDir','Entrypoint','Cmd','Labels'):
        require(current['Config'].get(key)==expected.get(key),'Candidate worker configuration differs: '+key)
    for key in expected['HostConfig']:
        actual=current['HostConfig'].get(key);wanted=expected['HostConfig'].get(key)
        if key=='OomKillDisable':
            actual=False if actual is None else actual;wanted=False if wanted is None else wanted
        require(actual==wanted,'Candidate worker runtime differs: '+key)


def check_upgrade(request):
    if not request['handoff'].get('worker_modules'):return
    _,backup=locations(request);current=inspect_worker()
    if current['Config'].get('Labels',{}).get('area52.catalog.handoff')==request['id']:
        original=json.loads((backup/'runtime-before.json').read_text());receipt=json.loads((backup/'upgrade.json').read_text())
        require(runtime_hash(original)==request['handoff']['worker_runtime_before_sha256'],'Saved worker runtime differs')
        verify_upgrade(request,current,original,receipt['network'])
        world=named_worker('area52-staging-worldserver-1')
        require(world and world['State']['Running'] and world['Id']==receipt['network'],'Worker network no longer matches active Cloud worldserver')
        retained=named_worker(NAME+'-before-'+request['id'])
        require(retained and retained['Id']==original['Id'] and not retained['State']['Running'],'Retained worker missing or running')
        for name in request['handoff']['worker_modules']:
            require(sha(ROOT/'inputs'/request['id']/name)==request['handoff']['artifacts'][name],'Adopted worker module drift')
    else:require(runtime_hash(current)==request['handoff']['worker_runtime_before_sha256'],'Worker runtime drift')


def require(ok, message):
    if not ok: raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def locations(request):
    identity = request['id']
    require(bool(re.fullmatch(r'area52-[a-z0-9-]{1,70}', identity)), 'Invalid release identity')
    return Path('/srv/area52-staging/releases')/identity/'catalog', Path('/srv/area52-staging/repairs')/identity


def inspect_worker():
    return json.loads(subprocess.check_output(['docker','inspect',NAME],timeout=30))[0]


def check_mounts():
    mounts={m['Destination']:m['Source'] for m in inspect_worker()['Mounts']}
    for name in ('config','inputs','state'):
        require(mounts['/'+name]==str(ROOT/name), 'Worker mount drift')


def service(action):
    require(action in ('stop','start'), 'Invalid catalog action')
    cmd=['docker',action]
    if action=='stop':cmd+=['--time','30']
    subprocess.run(cmd+[NAME],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60)


def probe(request=None, current=None, current_world_network=False):
    current=current or inspect_worker()
    network=current['HostConfig']['NetworkMode']
    if current_world_network or (request and request['handoff'].get('worker_modules')):
        world=named_worker('area52-staging-worldserver-1')
        require(world and world['State']['Running'],'Active Cloud worldserver network unavailable')
        network='container:'+world['Id']
    args=['docker','run','--rm','--read-only','--user','1000:1000','--network',network,'--tmpfs','/tmp']
    replaced=set(request['handoff'].get('worker_modules',{}).values()) if request else set()
    for m in current['Mounts']:
        if m['Destination'] not in replaced:args+=['-v',m['Source']+':'+m['Destination']+':ro']
    if request is not None:
        stage,_=locations(request)
        args+=['-v',str(stage)+':/tmp/area52-candidate:ro']
        for mount in module_bindings(request,stage):args+=['-v',mount]
    code="""import json,os
from pathlib import Path
from database import Database
from catalog_worker import QUERY,PRICING_QUERY,pinned
from events import Watcher
assert os.getuid()==1000
c=json.loads(Path('/config/worker.json').read_text())
for row in (c['renderer']['archive'],c['release']['manifest'],c['release']['pointer']):pinned(row['path'],row['sha256'])
for key,value in c['renderer'].items():
 if isinstance(value,dict) and 'path' in value:pinned(value['path'],value['sha256'])
for value in c['renderer'].get('rewards',{}).values():pinned(value['path'],value['sha256'])
Watcher(c['signal_path']).close()
q=Database(c['database']);q(QUERY);q(PRICING_QUERY)
"""
    if request is not None:
        code=code.replace("Path('/config/worker.json')", "Path('/tmp/area52-candidate/worker.json')")
        code=code.replace("from events import Watcher", "from events import Watcher\nSTAGED="+repr(set(request['handoff']['artifacts']))+"\ndef candidate(path,digest):\n return pinned('/tmp/area52-candidate/'+Path(path).name if Path(path).name in STAGED else path,digest)")
        code=code.replace("pinned(row['path'],row['sha256'])", "candidate(row['path'],row['sha256'])").replace("pinned(value['path'],value['sha256'])", "candidate(value['path'],value['sha256'])")
    subprocess.run(args+['--entrypoint','python3',current['Image'],'-c',code],check=True,capture_output=True,timeout=90)


def copy_atomic(source,target):
    target.parent.mkdir(parents=True,exist_ok=True)
    stat=target.stat() if target.exists() else None
    temp=target.with_name(target.name+'.client-release-tmp')
    # Incomplete writes can only be replaced with these exact, hash-checked input bytes.
    shutil.copyfile(source,temp)
    os.chown(temp,stat.st_uid if stat else 0,stat.st_gid if stat else 0)
    os.chmod(temp,stat.st_mode&0o777 if stat else 0o644)
    require(sha(temp)==sha(source),'Copy readback failed')
    with temp.open('rb') as f:os.fsync(f.fileno())
    os.replace(temp,target)


def journal(path,data):
    temp=path.with_suffix('.tmp')
    with temp.open('w') as f:json.dump(data,f);f.flush();os.fsync(f.fileno())
    os.replace(temp,path)


def verify_feed(request):
    stage,_=locations(request);h=request['handoff']
    c=json.loads((stage/'worker.json').read_text())
    pointer=json.loads((stage/Path(c['release']['pointer']['path']).name).read_text())
    url='https://raw.githubusercontent.com/CWO4PapaBear/Area52-FreePick-Client/main/channels/area52.json'
    with urllib.request.urlopen(urllib.request.Request(url,headers={'Cache-Control':'no-cache'}),timeout=30) as r:live=json.load(r)
    require(live==pointer,'Published feed differs; keep worker stopped')
    with urllib.request.urlopen(live['manifest_url'],timeout=30) as r:data=r.read()
    require(hashlib.sha256(data).hexdigest()==h['candidate_manifest_sha256'],'Published manifest differs')


def guards(request, allow_candidate=False):
    h=request['handoff'];check_mounts()
    require(inspect_worker()['Image']==h['worker_image_before'],'Worker image drift')
    check_upgrade(request)
    for name,digest in h['expected_before'].items():
        allowed={digest}
        if allow_candidate and name in ('config/worker.json','state/adopted.json'):
            allowed.add(h['artifacts'][Path(name).name])
        require(sha(ROOT/name) in allowed,'Worker state drift: '+name)
    require(not json.loads((ROOT/'state/publication.json').read_text()).get('pending'),'Pending catalog job must be retained')


def run(request,phase):
    stage,backup=locations(request);h=request['handoff']
    fingerprint=hashlib.sha256(json.dumps(request['handoff'],sort_keys=True).encode()).hexdigest()
    owner=backup/'owner.json'
    if owner.exists():require(json.loads(owner.read_text())['handoff']==fingerprint,'Different handoff owns recovery directory')
    if owner.exists() and h.get('worker_modules') and named_worker(NAME) is None:
        original=json.loads((backup/'runtime-before.json').read_text());retained=named_worker(NAME+'-before-'+request['id'])
        receipt=json.loads((backup/'upgrade.json').read_text());candidate=named_worker(NAME+'-candidate-'+request['id'])
        require(retained and runtime_hash(retained)==h['worker_runtime_before_sha256'] and not retained['State']['Running'],'Interrupted switch lost original worker')
        verify_upgrade(request,candidate,original,receipt['network']);require(not candidate['State']['Running'],'Interrupted candidate is running')
        require(not json.loads((ROOT/'state/publication.json').read_text()).get('pending'),'Pending catalog job must be retained')
        for name,digest in h['expected_before'].items():
            require(sha(ROOT/name) in {digest,h['artifacts'].get(Path(name).name,digest)},'Interrupted switch state differs')
        if phase=='preflight':
            probe(request,current=retained);return dict(ok=True,phase=phase)
        require(phase=='adopt','Interrupted switch requires adoption recovery')
        upgrade_worker(request)
    if phase=='preflight':
        guards(request,owner.exists())
        if not owner.exists():require(inspect_worker()['State']['Running'],'Catalog worker is unexpectedly stopped')
        if h.get('worker_modules') and (owner.exists() or stage.exists()):
            for name,digest in h['artifacts'].items():
                require((stage/name).is_file() and sha(stage/name)==digest,'Staged input missing or changed')
            probe(request)
        else:probe(current_world_network=bool(h.get('worker_modules')))
    elif phase=='suspend':
        guards(request)
        backup.mkdir(parents=True,exist_ok=True,mode=0o700)
        if not owner.exists():journal(owner,dict(handoff=fingerprint))
        if h.get('worker_modules') and not (backup/'runtime-before.json').exists():
            journal(backup/'runtime-before.json',inspect_worker());os.chmod(backup/'runtime-before.json',0o600)
        for name,digest in h['expected_before'].items():
            dst=backup/name;dst.parent.mkdir(parents=True,exist_ok=True)
            if not dst.exists():shutil.copy2(ROOT/name,dst)
            require(sha(dst)==digest,'Recovery baseline differs')
        if inspect_worker()['State']['Running']:service('stop')
        guards(request);require(not inspect_worker()['State']['Running'],'Catalog did not stop')
        journal(backup/'status.json',dict(status='suspended'))
    elif phase=='adopt':
        require(owner.exists(),'Missing recovery ownership')
        guards(request,True);require(not inspect_worker()['State']['Running'],'Catalog must remain stopped during adoption')
        for name,digest in h['artifacts'].items():require(sha(stage/name)==digest,'Staged input changed')
        verify_feed(request)
        # Immutable input filenames are additive; never overwrite unrelated input versions.
        for name in h['artifacts']:
            if name in ('worker.json','adopted.json','worker-before.json','adopted-before.json'):continue
            target=ROOT/'inputs'/request['id']/name if name in h.get('worker_modules',{}) else ROOT/'inputs'/name
            if target.exists():require(sha(target)==h['artifacts'][name],'Existing catalog input differs')
            else:copy_atomic(stage/name,target)
        for name,target in [('worker.json','config/worker.json'),('adopted.json','state/adopted.json')]:
            copy_atomic(stage/name,ROOT/target)
        upgrade_worker(request)
        guards(request,True)
        journal(backup/'status.json',dict(status='adopted'))
    elif phase in ('start','verify'):
        require(owner.exists(),'No release handoff')
        require(json.loads((backup/'status.json').read_text())['status'] in ('adopted','complete'),'Adoption not complete')
        check_mounts();require(inspect_worker()['Image']==h['worker_image_before'],'Worker image drift')
        check_upgrade(request)
        for name,target in [('worker.json','config/worker.json'),('adopted.json','state/adopted.json')]:
            require(sha(ROOT/target)==h['artifacts'][name],'Adopted baseline differs')
        verify_feed(request)
        if phase=='start' and not inspect_worker()['State']['Running']:service('start')
        require(inspect_worker()['State']['Running'],'Catalog is not running')
        probe()
        if phase=='start':journal(backup/'status.json',dict(status='complete'))
    else:raise ValueError('Unsupported phase')
    return dict(ok=True,phase=phase)


def stage_files(request,stream):
    stage,_=locations(request);h=request['handoff'];guards(request)
    stage.mkdir(parents=True,exist_ok=True,mode=0o755)
    seen=set()
    with tarfile.open(fileobj=stream,mode='r|') as archive:
        for member in archive:
            require(member.name in h['artifacts'] and member.name not in seen and Path(member.name).name==member.name and member.isfile(), 'Unsafe staged member')
            require(0<=member.size<=128*1024*1024,'Staged member too large')
            seen.add(member.name);target=stage/member.name;temp=stage/(member.name+'.upload')
            with archive.extractfile(member) as source,temp.open('wb') as out:shutil.copyfileobj(source,out)
            require(sha(temp)==h['artifacts'][member.name],'Upload hash differs')
            if target.exists():require(sha(target)==sha(temp),'Existing release stage differs');temp.unlink()
            else:os.chmod(temp,0o644);os.replace(temp,target)
    require(seen==set(h['artifacts']),'Incomplete staged files')
    probe(request)
    return dict(ok=True,phase='stage')


def main():
    stream=sys.stdin.buffer;n=int.from_bytes(stream.read(8),'big')
    require(0<n<1024*1024,'Invalid request size');request=json.loads(stream.read(n))
    phase=request['phase'];locations(request)
    h=request['handoff']
    require(set(h['expected_before'])=={'config/worker.json','state/adopted.json','state/publication.json'},'Unexpected live targets')
    for name in h['artifacts']:require(Path(name).name==name and name not in ('.','..'),'Invalid artifact path')
    for name in ('worker','adopted'):
        require(hashlib.sha256(request[name+'_text'].encode()).hexdigest()==h['artifacts'][name+'.json'],'Candidate configuration differs')
    if phase in ('preflight','verify'):result=run(request,phase)
    else:
        import fcntl
        with (ROOT/'state/client-release.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            result=stage_files(request,stream) if phase=='stage' else run(request,phase)
    print(json.dumps(result))


if __name__=='__main__':main()
