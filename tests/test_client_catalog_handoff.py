import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import io
import tarfile
import copy
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1]/'tools/deployment/client_catalog_handoff.py'


class HandoffTests(unittest.TestCase):
    def test_docker_absence_is_case_insensitive_but_errors_fail_closed(self):
        from types import SimpleNamespace
        for stderr in (b'Error: No such object: worker', b'Error: no such object: worker', b'No such container: worker'):
            with self.subTest(stderr=stderr), patch.object(self.m.subprocess, 'run', return_value=SimpleNamespace(returncode=1, stderr=stderr)):
                self.assertIsNone(self.m.named_worker('worker'))
        for stderr in (b'permission denied', b'Cannot connect to Docker daemon', b'inspection timeout'):
            with self.subTest(stderr=stderr), patch.object(self.m.subprocess, 'run', return_value=SimpleNamespace(returncode=1, stderr=stderr)):
                with self.assertRaisesRegex(RuntimeError, 'inspection failed'):self.m.named_worker('worker')

    def test_oom_default_equivalence_does_not_hide_runtime_drift(self):
        original={'Image':'image'}
        expected={'HostConfig':{'OomKillDisable':False,'ReadonlyRootfs':True}}
        current={'Image':'image','Config':{},'HostConfig':{'OomKillDisable':None,'ReadonlyRootfs':True}}
        with patch.object(self.m, 'upgrade_spec', return_value=expected):
            for value in (None,False):
                current['HostConfig']['OomKillDisable']=value
                self.m.verify_upgrade(self.request,current,original,'network')
            current['HostConfig']['OomKillDisable']=True
            with self.assertRaisesRegex(RuntimeError,'OomKillDisable'):self.m.verify_upgrade(self.request,current,original,'network')
            current['HostConfig']['OomKillDisable']=False
            current['HostConfig']['ReadonlyRootfs']=None
            with self.assertRaisesRegex(RuntimeError,'ReadonlyRootfs'):self.m.verify_upgrade(self.request,current,original,'network')

    def test_runtime_fingerprint_ignores_only_mount_order(self):
        a={'Image':'image','Config':{'Env':['secret=unchanged']},'HostConfig':{'ReadonlyRootfs':True},'Mounts':[{'Destination':'/state','Source':'/original/state','RW':True},{'Destination':'/inputs','Source':'/original/inputs','RW':False}]}
        b=copy.deepcopy(a);b['Mounts'].reverse()
        self.assertEqual(self.m.runtime_hash(a),self.m.runtime_hash(b))
        b['Mounts'][0]['RW']=True
        self.assertNotEqual(self.m.runtime_hash(a),self.m.runtime_hash(b))
        b=copy.deepcopy(a);b['Mounts'][0]['Source']='/different/state'
        self.assertNotEqual(self.m.runtime_hash(a),self.m.runtime_hash(b))
        b=copy.deepcopy(a);b['Mounts'].append(copy.deepcopy(b['Mounts'][0]))
        with self.assertRaisesRegex(RuntimeError,'Duplicate'):self.m.runtime_hash(b)

    def test_upgrade_modules_are_exact_allowlist_and_pinned(self):
        self.h['worker_modules']={'catalog_worker.py':'/opt/featured-catalog/catalog_worker.py'}
        with self.assertRaises(RuntimeError):self.m.module_bindings(self.request,self.stage)

    def test_unstaged_upgrade_probe_keeps_current_inputs(self):
        spec=importlib.util.spec_from_file_location('unstaged_handoff',PATH);real=importlib.util.module_from_spec(spec);spec.loader.exec_module(real)
        current={'Image':'image','HostConfig':{'NetworkMode':'container:retired'},'Mounts':[{'Source':'/old/module','Destination':'/opt/featured-catalog/catalog_worker.py'}]}
        with patch.object(real,'inspect_worker',return_value=current),patch.object(real,'named_worker',return_value={'Id':'active','State':{'Running':True}}),patch.object(real.subprocess,'run') as run:
            real.probe(current_world_network=True)
            cmd=run.call_args.args[0]
            self.assertEqual(cmd[cmd.index('--network')+1],'container:active')
            self.assertIn('/old/module:/opt/featured-catalog/catalog_worker.py:ro',cmd)
            self.assertNotIn('/tmp/area52-candidate',str(cmd))
            real.probe()
            cmd=run.call_args.args[0]
            self.assertEqual(cmd[cmd.index('--network')+1],'container:retired')
        with patch.object(real,'inspect_worker',return_value=current),patch.object(real,'named_worker',return_value={'State':{'Running':False}}),self.assertRaises(RuntimeError):
            real.probe(current_world_network=True)

    def test_candidate_probe_uses_new_modules_and_active_namespace(self):
        spec=importlib.util.spec_from_file_location('real_upgrade_handoff',PATH);real=importlib.util.module_from_spec(spec);spec.loader.exec_module(real)
        current={'Image':'image','HostConfig':{'NetworkMode':'container:retired'},'Mounts':[{'Source':'/old/module','Destination':'/opt/featured-catalog/catalog_worker.py'},{'Source':'/old/inputs','Destination':'/inputs'}]}
        self.h['worker_modules']={'catalog_worker.py':'/opt/featured-catalog/catalog_worker.py'};self.h['artifacts']['catalog_worker.py']='a'*64
        with patch.object(real,'inspect_worker',return_value=current),patch.object(real,'locations',return_value=(self.stage,self.backup)),patch.object(real,'named_worker',return_value={'Id':'active','State':{'Running':True}}),patch.object(real.subprocess,'run') as run:
            real.probe(self.request)
        cmd=run.call_args.args[0];self.assertEqual(cmd[cmd.index('--network')+1],'container:active');self.assertEqual(cmd[cmd.index('--user')+1],'1000:1000')
        self.assertIn(str(self.stage/'catalog_worker.py')+':/opt/featured-catalog/catalog_worker.py:ro',cmd)
        self.assertNotIn('/old/module:/opt/featured-catalog/catalog_worker.py:ro',cmd)
        compile(cmd[-1],'candidate-probe','exec');self.assertIn("c['renderer'].get('rewards'",cmd[-1]);self.assertIn('else path',cmd[-1])
        self.h['artifacts']['catalog_worker.py']='a'*64
        self.assertEqual(self.m.module_bindings(self.request,self.stage),[str(self.stage/'catalog_worker.py')+':/opt/featured-catalog/catalog_worker.py:ro'])
        self.h['worker_modules']['catalog_worker.py']='/config/worker.json'
        with self.assertRaises(RuntimeError):self.m.module_bindings(self.request,self.stage)

    def test_recreated_worker_preserves_environment_and_security(self):
        current={'Image':'image','Config':{'User':'1000:1000','Env':['SECRET=preserved'],'Hostname':'old','Labels':{}},'HostConfig':{'Binds':['/state:/state'],'NetworkMode':'container:old','ReadonlyRootfs':True,'CapDrop':['ALL']}}
        self.h.update(worker_modules={'catalog_worker.py':'/opt/featured-catalog/catalog_worker.py'})
        self.h['artifacts']['catalog_worker.py']='a'*64
        body=self.m.upgrade_spec(self.request,current,'new-network')
        self.assertEqual(body['Env'],['SECRET=preserved']);self.assertNotIn('Hostname',body)
        self.assertEqual(body['HostConfig']['NetworkMode'],'container:new-network')
        self.assertEqual(body['HostConfig']['CapDrop'],['ALL']);self.assertTrue(body['HostConfig']['ReadonlyRootfs'])
        self.assertIn('/state:/state',body['HostConfig']['Binds'])
        self.assertIn('area52.catalog.handoff',body['Labels'])

    def test_upgrade_recovers_each_lost_mutation_response_without_duplicate_create(self):
        for failure in ('create','rename_old','rename_new'):
            with self.subTest(failure=failure):
                original={'Id':'original','Image':'image','Config':{'User':'1000:1000','Env':['SECRET=preserved'],'WorkingDir':'/opt/featured-catalog','Entrypoint':['python3'],'Cmd':['worker.py'],'Labels':{}},'HostConfig':{'Binds':['/state:/state'],'NetworkMode':'container:old','ReadonlyRootfs':True,'CapDrop':['ALL']},'Mounts':[],'State':{'Running':False}}
                self.h['worker_modules']={'catalog_worker.py':'/opt/featured-catalog/catalog_worker.py'};self.h['artifacts']['catalog_worker.py']='a'*64
                self.h['worker_runtime_before_sha256']=self.m.runtime_hash(original)
                self.backup.mkdir(exist_ok=True);(self.backup/'runtime-before.json').write_text(json.dumps(original))
                containers={self.m.NAME:copy.deepcopy(original),'area52-staging-worldserver-1':{'Id':'new-network','State':{'Running':True}}};calls=[];failed=[]
                self.m.named_worker=lambda name:containers.get(name)
                self.m.inspect_worker=lambda:containers[self.m.NAME]
                def create(name,body):
                    calls.append('create');containers[name]={'Id':'new','Image':body['Image'],'Config':{k:v for k,v in body.items() if k not in ('HostConfig','Image')},'HostConfig':body['HostConfig'],'State':{'Running':False}}
                    if failure=='create' and not failed:failed.append(1);raise RuntimeError('lost response')
                def rename(cmd,**kwargs):
                    _,_,src,dst=cmd;kind='rename_old' if src==self.m.NAME else 'rename_new';calls.append(kind);containers[dst]=containers.pop(src)
                    if failure==kind and not failed:failed.append(1);raise RuntimeError('lost response')
                self.m.create_worker=create
                with patch.object(self.m.subprocess,'run',side_effect=rename):
                    with self.assertRaises(RuntimeError):self.m.upgrade_worker(self.request)
                    self.m.upgrade_worker(self.request);self.m.upgrade_worker(self.request)
                self.assertEqual(calls.count('create'),1);self.assertEqual(calls.count('rename_old'),1);self.assertEqual(calls.count('rename_new'),1)
                self.assertFalse(containers[self.m.NAME]['State']['Running']);self.assertEqual(containers[self.m.NAME+'-before-'+self.request['id']]['Id'],'original')

    def test_candidate_probe_does_not_mount_new_files_below_readonly_inputs(self):
        current={'Image':'image','HostConfig':{'NetworkMode':'none'},'Mounts':[{'Source':'/original/inputs','Destination':'/inputs'},{'Source':'/original/config','Destination':'/config'}]}
        self.request['worker']={'renderer':{'archive':{'path':'/inputs/new.mpq'}},'release':{'manifest':{'path':'/inputs/new.json'},'pointer':{'path':'/inputs/new-pointer.json'}}}
        # Use the production probe, not setUp's no-service adapter.
        spec=importlib.util.spec_from_file_location('real_handoff',PATH);real=importlib.util.module_from_spec(spec);spec.loader.exec_module(real)
        with patch.object(real,'inspect_worker',return_value=current),patch.object(real,'locations',return_value=(self.stage,self.backup)),patch.object(real.subprocess,'run') as run:
            real.probe(self.request)
        cmd=run.call_args.args[0];mounts=[cmd[i+1] for i,x in enumerate(cmd) if x=='-v']
        self.assertFalse(any(':/inputs/' in x for x in mounts),'Docker cannot create new mountpoints below read-only /inputs')
        self.assertIn(str(self.stage)+':/tmp/area52-candidate:ro',mounts)
        self.assertIn('/tmp/area52-candidate/worker.json',cmd[-1])

    def setUp(self):
        self.assertTrue(PATH.exists(), 'Resumable catalog handoff is missing')
        spec = importlib.util.spec_from_file_location('handoff', PATH)
        self.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.live = self.root/'live'; self.stage = self.root/'stage'; self.backup = self.root/'backup'
        self.stage.mkdir(); self.calls = []; self.running = True
        self.files = {'config/worker.json': b'{"old":true}', 'state/adopted.json': b'{"old":true}', 'state/publication.json': b'{"pending":null}'}
        for name, data in self.files.items():
            p=self.live/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data)
        self.h = {'expected_before': {k:hashlib.sha256(v).hexdigest() for k,v in self.files.items()}, 'worker_image_before':'image',
                  'artifacts':{'worker.json':hashlib.sha256(b'{"new":true}').hexdigest(),'adopted.json':hashlib.sha256(b'{"new":true}').hexdigest()}}
        for name in self.h['artifacts']:(self.stage/name).write_bytes(b'{"new":true}')
        self.request = {'id':'area52-test-release','handoff':self.h}
        self.m.ROOT = self.live
        self.m.locations = lambda req:(self.stage,self.backup)
        self.m.inspect_worker = lambda: {'Image':'image','State':{'Running':self.running}}
        self.m.check_mounts = lambda:None
        self.m.probe = lambda **kwargs:self.calls.append('probe')
        self.m.verify_feed = lambda req:self.calls.append('feed')
        self.m.copy_atomic = lambda source,target:target.write_bytes(source.read_bytes())
        def docker(action):
            self.calls.append(action)
            self.running=action=='start'
        self.m.service=docker

    def test_preflight_is_read_only(self):
        self.m.run(self.request,'preflight')
        self.assertFalse(self.backup.exists());self.assertEqual(self.calls,['probe'])
        self.assertTrue(self.running)

    def test_pending_job_rejected_before_stop(self):
        (self.live/'state/publication.json').write_text('{"pending":{"job":1}}')
        with self.assertRaises(RuntimeError):self.m.run(self.request,'suspend')
        self.assertNotIn('stop',self.calls)

    def test_suspend_and_lost_response_are_idempotent(self):
        self.m.run(self.request,'suspend');self.m.run(self.request,'suspend')
        self.assertEqual(self.calls.count('stop'),1)
        self.assertEqual((self.backup/'state/publication.json').read_bytes(),self.files['state/publication.json'])

    def test_partial_adopt_recovers_and_preserves_notifications(self):
        self.m.run(self.request,'suspend')
        (self.live/'config/worker.json').write_bytes((self.stage/'worker.json').read_bytes())
        self.m.run(self.request,'adopt');self.m.run(self.request,'adopt')
        self.m.run(self.request,'start');self.m.run(self.request,'start');self.m.run(self.request,'verify')
        self.assertEqual(self.calls.count('start'),1)
        self.assertEqual((self.live/'state/publication.json').read_bytes(),self.files['state/publication.json'])
        self.assertEqual((self.live/'state/adopted.json').read_bytes(),b'{"new":true}')

    def test_feed_failure_never_adopts_or_starts(self):
        self.m.run(self.request,'suspend')
        self.m.verify_feed=lambda req:(_ for _ in ()).throw(RuntimeError('stale feed'))
        with self.assertRaises(RuntimeError):self.m.run(self.request,'adopt')
        self.assertFalse(self.running)
        self.assertEqual((self.live/'config/worker.json').read_bytes(),self.files['config/worker.json'])

    def test_unrelated_drift_blocks_resume(self):
        self.m.run(self.request,'suspend');(self.live/'config/worker.json').write_text('{}')
        with self.assertRaises(RuntimeError):self.m.run(self.request,'adopt')
        self.assertFalse(self.running)

    def test_start_without_adoption_rejected(self):
        self.m.run(self.request,'suspend')
        with self.assertRaises(RuntimeError):self.m.run(self.request,'start')
        self.assertFalse(self.running)

    def test_preflight_resume_partial_adoption_is_read_only(self):
        self.m.run(self.request,'suspend')
        (self.live/'config/worker.json').write_bytes((self.stage/'worker.json').read_bytes())
        snapshot={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.m.run(self.request,'preflight')
        self.assertEqual(snapshot,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        self.assertFalse(self.running)

    def test_stage_rejects_path_traversal(self):
        data=io.BytesIO()
        with tarfile.open(fileobj=data,mode='w') as tar:
            info=tarfile.TarInfo('../escape');info.size=3;tar.addfile(info,io.BytesIO(b'bad'))
        data.seek(0)
        with self.assertRaises(RuntimeError):self.m.stage_files(self.request,data)
        self.assertFalse((self.root/'escape').exists());self.assertNotIn('stop',self.calls)

    def test_stage_hash_failure_does_not_stop_worker(self):
        data=io.BytesIO()
        with tarfile.open(fileobj=data,mode='w') as tar:
            info=tarfile.TarInfo('worker.json');info.size=3;tar.addfile(info,io.BytesIO(b'bad'))
        data.seek(0)
        with self.assertRaises(RuntimeError):self.m.stage_files(self.request,data)
        self.assertTrue(self.running)

    def test_stage_is_idempotent_and_probes_candidate_as_worker(self):
        def source():
            data=io.BytesIO()
            with tarfile.open(fileobj=data,mode='w') as tar:
                for name in self.h['artifacts']:
                    payload=b'{"new":true}';info=tarfile.TarInfo(name);info.size=len(payload);tar.addfile(info,io.BytesIO(payload))
            data.seek(0);return data
        self.m.probe=lambda req:self.calls.append(('candidate',req['id']))
        self.m.stage_files(self.request,source());self.m.stage_files(self.request,source())
        self.assertEqual(self.calls,[('candidate',self.request['id'])]*2)
        self.assertTrue(self.running)


if __name__=='__main__':unittest.main()
