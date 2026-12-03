import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'tools/deployment'))
from cloud_release_notes import validate_snapshot,dispatch_once

class NotesTests(unittest.TestCase):
 def test_status_can_advance_but_catalog_and_certifications_cannot_drift(self):
  before={k:k for k in ('featured','certified','files','summary','mounts')};after=dict(before,status='candidate')
  validate_snapshot(before,after)
  for key in before:
   changed=dict(after);changed[key]='changed'
   with self.assertRaises(RuntimeError):validate_snapshot(before,changed)
 def test_exact_planned_catalog_transition(self):
  before={k:k for k in ('featured','certified','files','summary','mounts')}
  after=dict(before,featured='reviewed revision3')
  expected=dict(before,planned_after=after)
  validate_snapshot(expected,before)
  validate_snapshot(expected,after)
  validate_snapshot(expected,after,require_after=True)
  with self.assertRaises(RuntimeError):validate_snapshot(expected,before,require_after=True)
  with self.assertRaises(RuntimeError):validate_snapshot(expected,dict(after,featured='unreviewed'))
  with self.assertRaises(RuntimeError):validate_snapshot(expected,dict(after,certified='drift'))
 def test_lost_dispatch_never_retried(self):
  class API:
   def __init__(self):self.writes=0
   def api(self,url,data=None):
    if data:self.writes+=1;raise RuntimeError('lost response')
    return dict(workflow_runs=[])
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'intent';api=API()
   with self.assertRaises(RuntimeError):dispatch_once(api,'workflow','area52-test',p)
   with self.assertRaisesRegex(RuntimeError,'Uncertain'):dispatch_once(api,'workflow','area52-test',p)
   self.assertEqual(api.writes,1)
 def test_existing_run_is_reused(self):
  class API:
   def api(self,url,data=None):
    assert data is None
    return dict(workflow_runs=[dict(display_title='Area52 publication area52-test')])
  with tempfile.TemporaryDirectory() as d:dispatch_once(API(),'workflow','area52-test',Path(d)/'intent')
