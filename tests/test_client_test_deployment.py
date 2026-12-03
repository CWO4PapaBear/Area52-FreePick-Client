import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('client_test_activation', Path(__file__).parents[1] / 'tools/deployment/activate.py')
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


class ClientTestDeployment(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        (self.source / 'hook.py').write_text('pass\n')
        self.transaction = self.root / 'transaction'
        self.transaction.mkdir()
        step = lambda name: {'script':'hook.py', 'args':[name], 'timeout':10}
        self.package = {'schema':1,'id':'client-test-fixture','mode':'client_test','publication_scope':'local_test_only',
                        'requires_client_closed':True,'extensions_dll':'excluded','announcement':'Local test.',
                        'expected_binary_sha256':'unchanged','expected_compose_sha256':'unchanged',
                        'artifacts':[{'path':'hook.py','sha256':a.digest(self.source / 'hook.py')}],
                        'hooks':[{'name':'client', **{name:step(name) for name in ('preflight','backup','apply','verify','rollback')}}]}
        for name in ('gm','compose','inspect','ready','publish','current_binary'):
            self.enterContext(patch.object(a,name,side_effect=AssertionError('Server/publication operation called')))
        self.enterContext(patch.object(a,'client_closed'))

    def test_no_restart_or_publish(self):
        with patch.object(a,'run_step') as run:
            a.activate_client_test(self.package,self.source,self.transaction)
        self.assertEqual([call.args[0]['args'][0] for call in run.call_args_list], ['preflight','backup','apply','verify'])
        state=json.loads((self.transaction/'state.json').read_text())
        self.assertEqual(state['status'],'complete')
        self.assertFalse(state['server_restart'])

    def test_partial_apply_rolls_back(self):
        phases=[]
        def run(step,*args):
            phases.append(step['args'][0])
            if phases[-1]=='apply': raise RuntimeError('partial apply')
        with patch.object(a,'run_step',side_effect=run), self.assertRaisesRegex(RuntimeError,'partial apply'):
            a.activate_client_test(self.package,self.source,self.transaction)
        self.assertEqual(phases,['preflight','backup','apply','rollback'])
        self.assertEqual(json.loads((self.transaction/'state.json').read_text())['status'],'rolled_back')

    def test_preflight_failure_never_applies(self):
        with patch.object(a,'run_step',side_effect=RuntimeError('drift')) as run, self.assertRaises(RuntimeError):
            a.activate_client_test(self.package,self.source,self.transaction)
        self.assertEqual(run.call_count,1)
        self.assertEqual(json.loads((self.transaction/'state.json').read_text())['status'],'aborted')

    def test_mode_rejects_publication_server_changes_and_open_client_flag(self):
        for key,value in [('binary','worldserver'),('replacements',[{}]),('publish',[{}]),
                          ('publication_preflight',[{}]),('stopped_recovery',{}),('requires_client_closed',False),
                          ('publication_scope','public')]:
            if key=='stopped_recovery': value={'check':{}}
            package=dict(self.package,**{key:value})
            with self.subTest(key=key),self.assertRaises(RuntimeError): a.validate(package,self.source)


if __name__=='__main__': unittest.main()
