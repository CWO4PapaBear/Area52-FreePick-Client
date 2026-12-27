import importlib.util,json,tempfile,unittest
from pathlib import Path
path=Path(__file__).parents[1]/'tools/deployment/cloud_release_activation.py'
spec=importlib.util.spec_from_file_location('cloud_optional_notes',path)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class OptionalNotes(unittest.TestCase):
 def test_no_announcement_preflight_activation_and_recheck(self):
  with tempfile.TemporaryDirectory() as directory:
   receipt=Path(directory)/'receipt.json';calls=[];state={'online':False}
   def invoke(phase):
    calls.append(phase)
    if phase=='server_state':return state['online']
    if phase=='server_activate':state['online']=True
   m.orchestrate(receipt,True,False,invoke,False)
   self.assertFalse(receipt.exists());self.assertFalse(any('notes' in x or x=='announce' for x in calls))
   calls.clear();m.orchestrate(receipt,False,False,invoke,False)
   self.assertEqual(json.loads(receipt.read_text())['status'],'complete')
   self.assertLess(calls.index('server_activate'),calls.index('publish'))
   self.assertFalse(any('notes' in x or x=='announce' for x in calls))
   calls.clear();m.orchestrate(receipt,False,True,invoke,False)
   self.assertEqual(calls,['server_state','verify_delivery','verify_catalog'])
 def test_legacy_default_still_requires_announcement(self):
  with tempfile.TemporaryDirectory() as directory:
   calls=[]
   m.orchestrate(Path(directory)/'receipt.json',True,False,lambda phase:calls.append(phase))
   self.assertIn('notes_preflight',calls)
 def test_details_change_requires_pinned_artifact(self):
  before={'renderer':{'details':{'path':'/inputs/old','sha256':'a'*64}},'release':{}}
  after={'renderer':{'details':{'path':'/inputs/new','sha256':'b'*64}},'release':{}}
  m.validate_renderer(before,after,{'artifacts':{'new':'b'*64}})
  with self.assertRaises(ValueError):m.validate_renderer(before,after,{'artifacts':{}})

if __name__=='__main__':unittest.main()
