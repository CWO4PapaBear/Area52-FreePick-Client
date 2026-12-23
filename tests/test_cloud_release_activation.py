import importlib.util,json,tempfile,unittest,os,shutil
from pathlib import Path
from unittest.mock import patch
import subprocess

path=Path(__file__).parents[1]/'tools/deployment/cloud_release_activation.py'
spec=importlib.util.spec_from_file_location('cloud_release',path)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Flow(unittest.TestCase):
 def test_december7_free_unlearning_approval_is_exact(self):
  def manifest(h):return {'components':[{'files':[{'path':'Extensions.dll','sha256':h}]}]}
  old='0abb7cb9e3f12fbd468bd8d3603998d8b6b6d6129c8c2faa14588fae557e02bc'
  new='72e714af4ddbbb7f25637b4286f9a03e759ace15e96f9f0213fc0652446713df'
  p={'id':'area52-combined-cloud-release-20261207','extensions_dll':'approved_tester_free_unlearning'}
  m.validate_dll(p,manifest(old),manifest(new))
  for ident,before,after in [('area52-other',old,new),(p['id'],'a'*64,new),(p['id'],old,'b'*64)]:
   with self.assertRaises(ValueError):m.validate_dll(dict(p,id=ident),manifest(before),manifest(after))
  with self.assertRaises(ValueError):m.validate_dll(dict(p,extensions_dll='approved_tester_weapon_preview'),manifest(old),manifest(new))

 def test_december4_hoplite_dll_approval_is_exact(self):
  def manifest(h):return {'components':[{'files':[{'path':'Extensions.dll','sha256':h}]}]}
  old='f1969c9d338ec1c643012e4ec52cf48274b9d852439fee42fe93b91310da8c94'
  new='0abb7cb9e3f12fbd468bd8d3603998d8b6b6d6129c8c2faa14588fae557e02bc'
  p={'id':'area52-development-cloud-release-20261204','extensions_dll':'approved_tester_weapon_preview'}
  m.validate_dll(p,manifest(old),manifest(new))
  for ident,before,after in [('area52-other',old,new),(p['id'],'a'*64,new),(p['id'],old,'b'*64)]:
   with self.assertRaises(ValueError):m.validate_dll(dict(p,id=ident),manifest(before),manifest(after))

 def test_windows_canonical_containment_handles_extended_drive_and_unc(self):
  self.assertTrue(m.windows_compare_path('\\\\?\\C:\\release\\file').is_relative_to(m.windows_compare_path('C:\\release')))
  self.assertTrue(m.windows_compare_path('\\\\?\\UNC\\host\\share\\release\\file').is_relative_to(m.windows_compare_path('\\\\host\\share\\release')))
  self.assertFalse(m.windows_compare_path('\\\\?\\C:\\release-other\\file').is_relative_to(m.windows_compare_path('C:\\release')))
  with self.assertRaises(ValueError):m.windows_compare_path('\\\\?\\GLOBALROOT\\Device\\HarddiskVolume1\\file')
  self.assertEqual(str(m.windows_extended_path('C:\\release\\file')),'\\\\?\\C:\\release\\file')
  self.assertEqual(str(m.windows_extended_path('\\\\host\\share\\release')),'\\\\?\\UNC\\host\\share\\release')
  self.assertEqual(str(m.windows_extended_path('\\\\?\\C:\\release')),'\\\\?\\C:\\release')

 @unittest.skipUnless(os.name=='nt','Windows actual artifact validation')
 def test_actual_validate_accepts_long_alias_artifact_and_rejects_escape(self):
  with tempfile.TemporaryDirectory() as d:
   base=Path(d);tx=base/('long-validation-root-'+'x'*125)/'area52-development-cloud-release-20261203';tx.mkdir(parents=True)
   alias=m.publication_transaction(tx,True,base/'links')
   try:
    root=alias/'payload-preparing';root.mkdir();name='cloud/catalog-baseline/development-bundle-20261203-rewards-appearances';f=root/name;f.parent.mkdir(parents=True);f.write_bytes(b'pinned fixture')
    package={'id':'area52-fixture','target':'cloud_release','extensions_dll':'excluded','requires_client_closed':False,'runner_sha256':m.sha(m.__file__),'artifacts':[{'path':name,'sha256':m.sha(f)}]}
    manifest=root/'package.json';manifest.write_text(json.dumps(package));self.assertGreater(len(str(f.resolve())),260)
    with self.assertRaisesRegex(ValueError,'Missing required release inputs'):m.validate(manifest)
    f.write_bytes(b'corrupted')
    with self.assertRaisesRegex(ValueError,'Artifact mismatch'):m.validate(manifest)
    outside=alias/'outside';outside.write_bytes(b'outside');package['artifacts']=[{'path':'../outside','sha256':m.sha(outside)}];manifest.write_text(json.dumps(package))
    with self.assertRaisesRegex(ValueError,'Artifact mismatch'):m.validate(manifest)
   finally:
    if alias.resolve()==tx.resolve() and tx.resolve().is_relative_to(base.resolve()):
     if (alias/'payload-preparing').exists():shutil.rmtree(alias/'payload-preparing')
     if (alias/'outside').exists():(alias/'outside').unlink()
     os.rmdir(alias)

 def test_checkonly_does_not_create_transaction_or_alias(self):
  with tempfile.TemporaryDirectory() as d:
   base=Path(d);manifest=base/'package.json';manifest.write_text('{}');p={'id':'area52-checkonly-fixture'}
   before={str(x):x.read_bytes() for x in base.rglob('*') if x.is_file()}
   with patch.object(m,'__file__',str(base/'cloud_release_activation.py')),patch.object(m,'validate',return_value=p),patch.object(m,'Backend'),patch.object(m,'orchestrate') as flow,patch('sys.argv',['runner',str(manifest),'--check-only']):m.main()
   self.assertTrue(flow.call_args.args[1]);self.assertFalse((base/'cloud-release-transactions').exists())
   self.assertEqual(before,{str(x):x.read_bytes() for x in base.rglob('*') if x.is_file()})

 @unittest.skipUnless(os.name=='nt','Windows long-path transaction copy')
 def test_payload_copy_uses_short_alias_and_preserves_incomplete_copy(self):
  with tempfile.TemporaryDirectory() as d:
   base=Path(d);source=base/'source';source.mkdir();(source/'package.json').write_text('{}')
   nested=Path('cloud/catalog-baseline/development-bundle-20261203-rewards-appearances')
   (source/nested).parent.mkdir(parents=True);(source/nested).write_bytes(b'pinned fixture')
   tx=base/('long-transaction-root-'+'x'*125)/'area52-development-cloud-release-20261203';tx.mkdir(parents=True)
   self.assertGreater(len(str(tx/'payload-preparing'/nested)),260)
   links=base/'links';seen=[]
   with patch.object(m,'validate',side_effect=lambda manifest:seen.append(manifest)):
    alias=m.prepare_payload(source,tx,links)
   try:
    self.assertEqual((alias/'payload'/nested).read_bytes(),b'pinned fixture');self.assertLess(len(str(seen[0])),260)
    marker=alias/'payload-preparing';marker.mkdir();(marker/'evidence').write_bytes(b'keep failed copy')
    with self.assertRaises(RuntimeError):m.prepare_payload(source,tx,links)
    self.assertEqual((marker/'evidence').read_bytes(),b'keep failed copy')
   finally:
    if alias.is_dir() and alias.resolve()==tx.resolve() and tx.resolve().is_relative_to(base.resolve()):
     for name in ('payload','payload-preparing'):
      if (alias/name).exists():shutil.rmtree(alias/name)
     os.rmdir(alias)

 def test_exact_approved_dll_release_is_scoped(self):
  before={'components':[{'files':[{'path':'Extensions.dll','sha256':'374e53cad18d5e1a572aebbcff9e35be62061020eb074d4355a44172de32e9e7'}]}]}
  after={'components':[{'files':[{'path':'Extensions.dll','sha256':'f1969c9d338ec1c643012e4ec52cf48274b9d852439fee42fe93b91310da8c94'}]}]}
  p={'id':'area52-development-cloud-release-20261203','extensions_dll':'approved_tester_weapon_preview'}
  m.validate_dll(p,before,after)
  for change in ({'id':'area52-other'},{'extensions_dll':'excluded'}):
   with self.assertRaises(ValueError):m.validate_dll(dict(p,**change),before,after)
  after['components'][0]['files'][0]['sha256']='a'*64
  with self.assertRaises(ValueError):m.validate_dll(p,before,after)

 def test_integrated_excluded_dll_cannot_bypass_baseline_comparison(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);base=root/'cloud/publication/release-baseline';after=root/'cloud/publication/release';base.mkdir(parents=True);after.mkdir()
   def manifest(value):return {'components':[{'files':[{'path':'Extensions.dll','sha256':value}]}]}
   (base/'manifest.json').write_text(json.dumps(manifest('old')));(after/'manifest.json').write_text(json.dumps(manifest('new')))
   with self.assertRaises(ValueError):m.validate_release_dll_files({'extensions_dll':'excluded'},root,{'cloud/publication/release-baseline/manifest.json'})
   (after/'manifest.json').write_text((base/'manifest.json').read_text())
   m.validate_release_dll_files({'extensions_dll':'excluded'},root,{'cloud/publication/release-baseline/manifest.json'})

 def test_renderer_upgrade_only_accepts_pinned_supported_inputs(self):
  before={'database':{'secret':'same'},'renderer':{'archive':{'path':'/inputs/old','sha256':'a'*64},'items':{'path':'/inputs/items','sha256':'b'*64},'rewards':{'vanity':{'path':'/inputs/v','sha256':'c'*64},'appearances':{'path':'/inputs/a','sha256':'d'*64},'defaults':{'path':'/inputs/defaults','sha256':'e'*64}}},'release':{}}
  import copy
  after=copy.deepcopy(before);after['renderer']['items']={'path':'/inputs/new-items','sha256':'f'*64}
  h={'artifacts':{'new-items':'f'*64}}
  m.validate_renderer(before,after,h)
  after['renderer']['rewards']['defaults']['sha256']='f'*64
  with self.assertRaises(ValueError):m.validate_renderer(before,after,h)

 def test_preflight_has_no_writes(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'receipt.json';calls=[]
   m.orchestrate(p,True,False,lambda phase:calls.append(phase) or False)
   self.assertEqual(calls,['server_state','server_preflight','publication_preflight','catalog_preflight','notes_preflight'])
   self.assertFalse(p.exists())
 def test_success_order(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'receipt.json';calls=[]
   def invoke(phase):calls.append(phase);return phase=='server_state' and 'server_activate' in calls
   m.orchestrate(p,False,False,invoke)
   self.assertEqual(calls[5:],['stage','suspend','server_activate','server_state','publish','verify_delivery','adopt','start','verify_catalog','announce','verify_notes'])
   self.assertEqual(json.loads(p.read_text())['status'],'complete')
 def test_publication_resume_never_restarts(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'receipt.json';calls=[];active=[False]
   def invoke(phase):
    calls.append(phase)
    if phase=='server_state':return active[0]
    if phase=='server_activate':active[0]=True
    if phase=='publish':raise RuntimeError('upload interrupted')
   with self.assertRaises(RuntimeError):m.orchestrate(p,False,False,invoke)
   calls.clear()
   m.orchestrate(p,False,True,lambda phase:calls.append(phase) or phase=='server_state')
   self.assertNotIn('server_activate',calls);self.assertNotIn('server_preflight',calls)
   self.assertIn('verify_delivery',calls)
 def test_lost_restart_response(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'receipt.json'
   p.write_text(json.dumps(dict(done=['stage','suspend'],status='failed',phase='server_activate')))
   calls=[]
   m.orchestrate(p,False,True,lambda phase:calls.append(phase) or phase=='server_state')
   self.assertNotIn('server_activate',calls)
 def test_resume_requires_remote_completion(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(RuntimeError):m.orchestrate(Path(d)/'r',False,True,lambda phase:False)
 def test_all_preflight_failures_stop_before_mutation(self):
  for failure in ('server_state','server_preflight','publication_preflight','catalog_preflight','notes_preflight'):
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'r';calls=[]
    def invoke(phase):
     calls.append(phase)
     if phase==failure:raise RuntimeError('blocked')
     return False
    with self.assertRaises(RuntimeError):m.orchestrate(p,False,False,invoke)
    self.assertFalse(p.exists());self.assertNotIn('stage',calls)
 def test_complete_readback_only(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'r';p.write_text(json.dumps(dict(done=[],status='complete')));calls=[]
   m.orchestrate(p,False,False,lambda phase:calls.append(phase) or True)
   self.assertEqual(calls,['server_state','verify_delivery','verify_catalog','verify_notes'])
 def test_each_execution_failure_is_journaled_and_stops(self):
  for failure in ('stage','suspend','server_activate','publish','verify_delivery','adopt','start','verify_catalog','announce','verify_notes'):
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'r';calls=[];active=[False]
    def invoke(phase):
     calls.append(phase)
     if phase=='server_state':return active[0]
     if phase==failure:raise RuntimeError('injected')
     if phase=='server_activate':active[0]=True
    with self.assertRaises(RuntimeError):m.orchestrate(p,False,False,invoke)
    self.assertEqual(json.loads(p.read_text())['failed_phase'],failure)
    self.assertEqual(calls[-1],failure)
 def test_remote_readback_code_compiles_and_failure_blocks(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'server').mkdir();(root/'server/worldserver').write_bytes(b'bin');(root/'server/status').write_bytes(b'status')
   (root/'server/package.json').write_text(json.dumps(dict(id='area52-test',runner_sha256='abc',binary='worldserver',status='status')))
   backend=object.__new__(m.Backend);backend.root=root
   def run(cmd,**kwargs):
    code=kwargs['input'].decode();compile(code,'remote','exec')
    self.assertIn('m.digest(m.STATUS)',code)
    self.assertNotIn("'stop'",code)
    return subprocess.CompletedProcess(cmd,0,b'{"complete": false}',b'')
   with patch.object(m.subprocess,'run',side_effect=run):self.assertFalse(backend.server_state())
   with patch.object(m.subprocess,'run',return_value=subprocess.CompletedProcess([],1,b'',b'')):
    with self.assertRaisesRegex(RuntimeError,'no restart retry'):backend.server_state()

if __name__=='__main__':unittest.main()
