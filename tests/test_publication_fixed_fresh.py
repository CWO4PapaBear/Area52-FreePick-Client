import json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from test_publication_release_recovery import release

class FixedFreshTests(unittest.TestCase):
 def fixture(self):
  return dict(repo='o/r',tag='area52-new',id='package',fixed_manifest=True,fresh_release=True),dict(baseline_pointer_sha256='a'*64,candidate_pointer_sha256='b'*64,candidate_manifest_sha256='c'*64)
 def test_preflight_missing_is_readonly(self):
  cfg,pins=self.fixture();api=Mock();api.api.return_value=None
  with tempfile.TemporaryDirectory() as d:
   self.assertIsNone(release.ensure_fixed_release(api,cfg,Path(d),'preflight',pins));self.assertEqual(list(Path(d).iterdir()),[])
  self.assertTrue(all(not call.kwargs.get('data') and len(call.args)==1 for call in api.api.call_args_list))
 def test_lost_create_response_is_readback_without_replay(self):
  cfg,pins=self.fixture();api=Mock();state={'row':None,'writes':0}
  def action(endpoint,data=None,**kwargs):
   if data:
    state['writes']+=1;state['row']=dict(id=42,tag_name=cfg['tag'],name=cfg['tag'],body=data['body']);raise RuntimeError('response lost')
   return state['row']
  api.api.side_effect=action
  with tempfile.TemporaryDirectory() as d,patch.object(release.time,'sleep'):
   self.assertEqual(release.ensure_fixed_release(api,cfg,Path(d),'publish',pins)['id'],42)
   self.assertEqual(release.ensure_fixed_release(api,cfg,Path(d),'publish',pins)['id'],42)
   self.assertEqual(state['writes'],1)
 def test_unresolved_creation_never_retried(self):
  cfg,pins=self.fixture();api=Mock();writes=[]
  def action(endpoint,data=None,**kwargs):
   if data:writes.append(data);raise RuntimeError('lost')
   return None
  api.api.side_effect=action
  with tempfile.TemporaryDirectory() as d,patch.object(release.time,'sleep'):
   for _ in range(2):
    with self.assertRaisesRegex(RuntimeError,'Unresolved'):release.ensure_fixed_release(api,cfg,Path(d),'publish',pins)
   self.assertEqual(len(writes),1)
 def test_existing_unowned_release_rejected(self):
  cfg,pins=self.fixture();api=Mock();api.api.return_value=dict(id=1,tag_name=cfg['tag'],name=cfg['tag'],body='other')
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(RuntimeError,'journal'):release.ensure_fixed_release(api,cfg,Path(d),'preflight',pins)
 def test_journal_rejects_changed_candidate(self):
  cfg,pins=self.fixture();api=Mock();state={}
  def action(endpoint,data=None,**kwargs):
   if data:state.update(id=1,tag_name=cfg['tag'],name=cfg['tag'],body=data['body'])
   return state or None
  api.api.side_effect=action
  with tempfile.TemporaryDirectory() as d:
   release.ensure_fixed_release(api,cfg,Path(d),'publish',pins)
   with self.assertRaisesRegex(RuntimeError,'journal'):release.ensure_fixed_release(api,cfg,Path(d),'publish',dict(pins,candidate_manifest_sha256='d'*64))

class FixedFreshIntegrationTests(unittest.TestCase):
 def setup_root(self,root):
  import hashlib
  (root/'release').mkdir();(root/'release-baseline').mkdir()
  old=dict(tag='area52-old',components=[]);new=dict(tag='area52-new',components=[])
  for folder,value in [('release-baseline',old),('release',new)]:
   raw=json.dumps(value).encode();(root/folder/'manifest.json').write_bytes(raw)
   pointer=dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),manifest_url='https://github.com/o/r/releases/download/'+value['tag']+'/manifest.json')
   (root/folder/'area52.json').write_text(json.dumps(pointer));(root/folder/'PATCH-NOTES.md').write_text(folder+' notes')
  (root/'release-config.json').write_text(json.dumps(dict(repo='o/r',tag='area52-new',id='package',gh='gh',launcher=str(root),fixed_manifest=True,fresh_release=True)))
 def test_preflight_and_publish_fresh_release_keep_backups(self):
  import types
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.setup_root(root);api=Mock();state={'release':None,'writes':0};api.file.return_value=((root/'release-baseline/area52.json').read_bytes(),None)
   def action(endpoint,data=None,**kwargs):
    if endpoint=='repos/o/r':return {'permissions':{'push':True}}
    if data:state['writes']+=1;state['release']=dict(id=1,tag_name='area52-new',name='area52-new',body=data['body']);return state['release']
    if '/assets?' in endpoint:return []
    return state['release']
   api.api.side_effect=action;launcher=types.ModuleType('launcher');launcher.fullclient=types.SimpleNamespace(validate=lambda m,r:m);calls=[]
   def assets(rows,remote,upload):
    calls.append(rows)
    if len(calls)==3:raise RuntimeError('stop before asset uploads')
   with patch.object(release,'validate_inputs'),patch.object(release,'GitHub',return_value=api),patch.object(release,'release_command',return_value=b'{"assets":[]}'),patch.object(release,'reconcile_assets',side_effect=assets),patch.dict('sys.modules',{'launcher':launcher}):
    release.execute_locked(root,root/'tx','preflight');self.assertEqual(state['writes'],0);self.assertFalse((root/'tx').exists())
    with self.assertRaisesRegex(RuntimeError,'stop before asset uploads'):release.execute_locked(root,root/'tx','publish')
   self.assertEqual(state['writes'],1)
   self.assertEqual({r[0] for r in calls[0]},{'before-package-manifest.json','before-package-PATCH-NOTES.md'})
   for name,path,exists in calls[0]:self.assertEqual(path.read_bytes(),(root/'release-baseline'/name.removeprefix('before-package-')).read_bytes())
 def test_drifted_feed_stops_before_release_creation(self):
  import types
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.setup_root(root);api=Mock();api.file.return_value=(b'foreign feed',None);api.api.return_value={'permissions':{'push':True}}
   launcher=types.ModuleType('launcher');launcher.fullclient=types.SimpleNamespace(validate=lambda m,r:m)
   with patch.object(release,'validate_inputs'),patch.object(release,'GitHub',return_value=api),patch.dict('sys.modules',{'launcher':launcher}):
    with self.assertRaisesRegex(RuntimeError,'Public channel changed'):release.execute_locked(root,root/'tx','publish')
   self.assertFalse((root/'tx').exists());self.assertTrue(all(len(c.args)==1 for c in api.api.call_args_list))

class FixedFreshBoundaryTests(FixedFreshIntegrationTests):
 def test_candidate_feed_with_missing_manifest_rejected(self):
  import types
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.setup_root(root);api=Mock();api.file.return_value=((root/'release/area52.json').read_bytes(),None)
   api.api.side_effect=lambda endpoint,**kwargs: {'permissions':{'push':True}} if endpoint=='repos/o/r' else None
   launcher=types.ModuleType('launcher');launcher.fullclient=types.SimpleNamespace(validate=lambda m,r:m)
   with patch.object(release,'validate_inputs'),patch.object(release,'GitHub',return_value=api),patch.dict('sys.modules',{'launcher':launcher}):
    with self.assertRaisesRegex(RuntimeError,'unchanged baseline'):release.execute_locked(root,root/'tx','publish')
   self.assertFalse((root/'tx').exists())

class FixedFreshDelayedTests(FixedFreshTests):
 def test_delayed_create_readback_and_exact_owner(self):
  cfg,pins=self.fixture();api=Mock();state={'row':None,'reads':0,'writes':0}
  def action(endpoint,data=None,**kwargs):
   if data:state['writes']+=1;state['row']=dict(id=42,tag_name=cfg['tag'],name=cfg['tag'],body=data['body']);return state['row']
   state['reads']+=1
   return state['row'] if state['reads']>=4 else None
  api.api.side_effect=action
  with tempfile.TemporaryDirectory() as d,patch.object(release.time,'sleep'):
   self.assertEqual(release.ensure_fixed_release(api,cfg,Path(d),'publish',pins)['id'],42);self.assertEqual(state['writes'],1)
   state['row']['body']='foreign owner'
   with self.assertRaisesRegex(RuntimeError,'ownership'):release.ensure_fixed_release(api,cfg,Path(d),'publish',pins)
