from pathlib import Path
import importlib.util,json,tempfile,unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).parents[1]/"tools/deployment"))
spec=importlib.util.spec_from_file_location('catalog_activation',Path(__file__).parents[1]/'tools/deployment/catalog_activation.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class CatalogActivationTests(unittest.TestCase):
 def test_preflight_never_mutates(self):
  p={'game_containers':{'world':'image'},'signal_directory':'/signal','required_free_bytes':1,'install_root':'/missing',
     'container':'catalog','database_user':'catalog','token_file':'/private','repository':'example/client'}
  with patch.object(m,'validate'),patch.object(m,'check_notification_access') as access,patch.object(m,'inspect',return_value={'State':{'Running':True},'Image':'image'}),patch.object(m.Path,'is_file',return_value=True),patch.object(m.Path,'exists',return_value=False),patch.object(m.shutil,'disk_usage') as disk,patch.object(m,'command',return_value=b'') as command,patch.object(m,'sql',side_effect=[b'0',b'1']) as sql,patch.object(m,'check_token'):
   disk.return_value.free=100;m.preflight(p,Path('/payload'))
   access.assert_called_once_with('/signal')
   self.assertEqual(command.call_args.args[0][0:3],['docker','ps','-a'])
   self.assertTrue(all(call.args[1].startswith('SELECT') for call in sql.call_args_list))
 def test_unsafe_archive_rejected(self):
  import io,tarfile
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);archive=root/'bad.tar'
   with tarfile.open(archive,'w') as stream:
    member=tarfile.TarInfo('../escape');member.size=1;stream.addfile(member,io.BytesIO(b'x'))
   with self.assertRaises(RuntimeError):m.extract_inputs(archive,root/'output')
   self.assertFalse((root/'escape').exists())
 def test_failed_start_stops_only_worker_and_revokes_own_account(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder)/'install';p={'id':'test','install_root':str(root),'database_user':'catalog','image':'candidate','image_id':'image',
    'database_container':'database','container':'catalog','network':'network','token_file':'token','signal_directory':'signal','game_containers':{'world':'unchanged'}}
   (Path(folder)/'worker.json').write_text('{}')
   def run(args,**kwargs):
    if args[:3]==['docker','image','inspect']:return b'[{"Id":"image"}]'
    return b''
   with patch.object(m,'preflight'),patch.object(m,'command',side_effect=run) as commands,patch.object(m,'extract_inputs'),patch.object(m,'sql') as sql,patch.object(m.os,'chown',create=True),patch.object(m.time,'sleep'),patch.object(m,'inspect',return_value={'State':{'Running':False}}):
    with self.assertRaises(RuntimeError):m.activate(p,Path(folder))
    self.assertIn(['docker','stop','catalog'],[c.args[0] for c in commands.call_args_list])
    self.assertNotIn(['docker','stop','world'],[c.args[0] for c in commands.call_args_list])
    self.assertIn("DROP USER IF EXISTS 'catalog'",sql.call_args.args[1])
    self.assertEqual(json.loads((root/'activation.json').read_text())['status'],'failed_retained')
 def test_cloud_transport_uses_service_runner(self):
  path=Path(__file__).parents[1]/'tools/deployment/cloud_transport.py'
  spec=importlib.util.spec_from_file_location('transport',path);t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
  with tempfile.TemporaryDirectory() as folder:
   manifest=Path(folder)/'package.json';manifest.write_text(json.dumps({'target':'cloud','service':'featured_catalog','id':'area52-test','runner_sha256':m.digest(m.__file__)}))
   with patch('sys.argv',['transport',str(manifest),'--check-only']),patch.object(t.subprocess,'run') as run:
    run.return_value.returncode=0
    with self.assertRaises(SystemExit):t.main()
    text=run.call_args.kwargs['input'].decode();self.assertIn('catalog_activation.py',text);self.assertIn('--check-only',text)
    compile(text,'transport','exec')
if __name__=='__main__':unittest.main()
