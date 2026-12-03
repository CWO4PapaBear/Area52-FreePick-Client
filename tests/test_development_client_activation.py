import importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools/deployment'))
import development_client_activation as d
class DevelopmentClient(unittest.TestCase):
 def test_preflight_no_server_and_no_install(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);p=r/'package.json';p.write_text(json.dumps({'id':'fixture','target':'development','mode':'client_test','hooks':[{'preflight':{}}]}))
   with patch.object(d,'TRANSACTIONS',r/'tx'),patch.object(d.a,'validate'),patch.object(d.a,'client_closed'),patch.object(d.a,'run_step') as step,patch.object(d.a,'activate_client_test',side_effect=AssertionError('installation')),patch.object(d.a,'inspect',side_effect=AssertionError('server')):
    d.run(p,True);self.assertEqual(step.call_count,1)
 def test_rejects_resume(self):
  with self.assertRaises(RuntimeError):d.run(Path('unused'),resume=True)
 def test_rejects_cloud(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'package.json';p.write_text('{"target":"cloud","mode":"client_test"}')
   with self.assertRaises(RuntimeError):d.run(p,True)
if __name__=='__main__':unittest.main()
