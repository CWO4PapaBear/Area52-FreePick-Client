import importlib.util
import json
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / 'tools/deployment/client_release_activation.py'


class ClientReleaseTests(unittest.TestCase):
    def test_remote_large_helper_uses_bounded_argv_and_preserves_stage_stream(self):
        root=Path(self.tmp.name);catalog=root/'catalog';catalog.mkdir()
        (catalog/'worker.json').write_text('{}');(catalog/'adopted.json').write_text('{}');(catalog/'asset.bin').write_bytes(b'fixture archive bytes')
        helper=root/'helper.py';helper.write_text('#'+('padding'*20000)+'\nimport sys,json,tarfile\ns=sys.stdin.buffer;n=int.from_bytes(s.read(8),"big");r=json.loads(s.read(n))\nwith tarfile.open(fileobj=s,mode="r|") as a:\n m=next(iter(a));assert m.name=="asset.bin";assert a.extractfile(m).read()==b"fixture archive bytes"\nprint(json.dumps(dict(ok=True,phase=r["phase"])))\n')
        backend=object.__new__(self.module.Backend);backend.root=root;backend.package={'id':'area52-fixture'};backend.catalog=catalog;backend.handoff={'artifacts':{'asset.bin':'unused'}}
        original_run=subprocess.run
        def transport(command,**kwargs):
            self.assertLess(sum(map(len,command)),4000)
            self.assertNotIn(helper.read_bytes().hex(),command[-1])
            code=command[-1];self.assertTrue(code.startswith('"') and code.endswith('"'))
            return original_run([sys.executable,'-c',code[1:-1]],input=kwargs['stdin'].read(),capture_output=True)
        with patch.object(self.module,'handoff_source',return_value=helper),patch.object(self.module.subprocess,'run',side_effect=transport):
            self.assertEqual(backend.remote('stage'),{'ok':True,'phase':'stage'})
        def corrupt(command,**kwargs):
            payload=bytearray(kwargs['stdin'].read());payload[9]^=1
            return original_run([sys.executable,'-c',command[-1][1:-1]],input=payload,capture_output=True)
        with patch.object(self.module,'handoff_source',return_value=helper),patch.object(self.module.subprocess,'run',side_effect=corrupt):
            with self.assertRaisesRegex(RuntimeError,'remote details withheld'):backend.remote('stage')

    def setUp(self):
        self.assertTrue(PATH.exists(), 'Integrated client release runner is missing')
        spec = importlib.util.spec_from_file_location('client_release', PATH)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.receipt = Path(self.tmp.name) / 'receipt.json'
        self.calls = []

    def invoke(self, phase):
        self.calls.append(phase)

    def test_read_only_has_no_receipt_or_mutations(self):
        self.module.orchestrate(self.receipt, True, False, self.invoke)
        self.assertEqual(self.calls, ['local_preflight', 'publication_preflight', 'catalog_preflight'])
        self.assertFalse(self.receipt.exists())

    def test_ordered_delivery(self):
        self.module.orchestrate(self.receipt, False, False, self.invoke)
        self.assertEqual(self.calls, ['local_preflight', 'publication_preflight', 'catalog_preflight',
            'local_install', 'stage', 'suspend', 'publish', 'verify_delivery', 'adopt', 'start', 'verify_catalog'])
        self.assertEqual(json.loads(self.receipt.read_text())['status'], 'complete')

    def test_failed_preflight_has_no_mutation(self):
        def fail(phase):
            self.invoke(phase)
            if phase == 'catalog_preflight': raise RuntimeError('drift')
        with self.assertRaises(RuntimeError): self.module.orchestrate(self.receipt, False, False, fail)
        self.assertNotIn('local_install', self.calls)

    def test_failed_publish_keeps_worker_stopped_and_resume_skips_install(self):
        def fail(phase):
            self.invoke(phase)
            if phase == 'publish': raise RuntimeError('uncertain upload')
        with self.assertRaises(RuntimeError): self.module.orchestrate(self.receipt, False, False, fail)
        self.assertNotIn('start', self.calls)
        self.calls.clear()
        self.module.orchestrate(self.receipt, False, True, self.invoke)
        self.assertNotIn('local_install', self.calls)
        self.assertNotIn('local_preflight', self.calls)
        self.assertIn('publish', self.calls)
        self.assertLess(self.calls.index('verify_delivery'), self.calls.index('adopt'))

    def test_lost_adoption_response_reconciles_without_republication(self):
        def fail(phase):
            self.invoke(phase)
            if phase == 'adopt': raise RuntimeError('lost response')
        with self.assertRaises(RuntimeError): self.module.orchestrate(self.receipt, False, False, fail)
        self.calls.clear()
        self.module.orchestrate(self.receipt, False, True, self.invoke)
        self.assertNotIn('publish', self.calls)
        self.assertIn('adopt', self.calls)
        self.assertIn('verify_delivery', self.calls)

    def test_resume_requires_existing_install(self):
        with self.assertRaises(RuntimeError): self.module.orchestrate(self.receipt, False, True, self.invoke)
        self.assertEqual(self.calls, [])

    def test_failed_delivery_never_adopts(self):
        def fail(phase):
            self.invoke(phase)
            if phase == 'verify_delivery': raise RuntimeError('stale CDN')
        with self.assertRaises(RuntimeError): self.module.orchestrate(self.receipt, False, False, fail)
        self.assertNotIn('adopt', self.calls)
        self.assertNotIn('start', self.calls)

    def test_completed_resume_only_readbacks(self):
        self.module.orchestrate(self.receipt, False, False, self.invoke)
        self.calls.clear()
        self.module.orchestrate(self.receipt, False, True, self.invoke)
        self.assertEqual(self.calls, ['verify_delivery', 'verify_catalog'])

    def test_check_only_resume_preserves_receipt(self):
        def fail(phase):
            if phase == 'publish': raise RuntimeError('lost reply')
        with self.assertRaises(RuntimeError): self.module.orchestrate(self.receipt, False, False, fail)
        before=self.receipt.read_bytes()
        self.module.orchestrate(self.receipt, True, True, self.invoke)
        self.assertEqual(self.calls,['publication_preflight','catalog_preflight'])
        self.assertEqual(self.receipt.read_bytes(),before)

    def test_completed_check_only_preserves_receipt(self):
        self.module.orchestrate(self.receipt,False,False,self.invoke)
        before=self.receipt.read_bytes();self.calls.clear()
        self.module.orchestrate(self.receipt,True,True,self.invoke)
        self.assertEqual(self.calls,['verify_delivery','verify_catalog'])
        self.assertEqual(self.receipt.read_bytes(),before)

    def test_path_escape_rejected_before_any_action(self):
        outside=Path(self.tmp.name)/'outside';outside.write_bytes(b'not allowed')
        root=Path(self.tmp.name)/'pkg';root.mkdir();p=root/'package.json'
        p.write_text(json.dumps(dict(schema=1,id='area52-test',target='client_release',extensions_dll='excluded',publish=[],requires_client_closed=True,
            runner_sha256=hashlib.sha256(PATH.read_bytes()).hexdigest(),artifacts=[dict(path='../outside',sha256=hashlib.sha256(outside.read_bytes()).hexdigest())])))
        with self.assertRaisesRegex(ValueError,'integrity'):self.module.validate(p)

    def test_stale_runner_rejected(self):
        p=Path(self.tmp.name)/'package.json'
        p.write_text(json.dumps(dict(schema=1,id='area52-test',target='client_release',extensions_dll='excluded',publish=[],requires_client_closed=True,runner_sha256='0'*64)))
        with self.assertRaisesRegex(ValueError,'runner changed'):self.module.validate(p)

    def test_recovery_is_bound_to_exact_original_manifest(self):
        p=Path(self.tmp.name)/'package.json';p.write_bytes(b'original')
        digest=hashlib.sha256(p.read_bytes()).hexdigest()
        self.module.RECOVERIES={digest:{'id':'area52-fixture','runner':'old','handoff_before':'before','handoff_after':'after'}}
        record=self.module.recovery(p,{'id':'area52-fixture','runner_sha256':'old'})
        self.assertEqual(record['handoff_after'],'after')
        self.assertIsNone(self.module.recovery(p,{'id':'area52-other','runner_sha256':'old'}))
        self.assertIsNone(self.module.recovery(p,{'id':'area52-fixture','runner_sha256':'different'}))
        p.write_bytes(b'edited');self.assertIsNone(self.module.recovery(p,{'id':'area52-fixture','runner_sha256':'old'}))

    def test_recovery_rejects_unreviewed_replacement_helper(self):
        root=Path(self.tmp.name);(root/'cloud').mkdir();original=root/'cloud/catalog_handoff.py';original.write_bytes(b'original helper')
        current=root/'client_catalog_handoff.py';current.write_bytes(b'reviewed helper');p=root/'package.json';p.write_bytes(b'original manifest')
        self.module.__file__=str(root/'client_release_activation.py')
        self.module.RECOVERIES={hashlib.sha256(p.read_bytes()).hexdigest():{'id':'area52-fixture','runner':'old',
            'handoff_before':hashlib.sha256(original.read_bytes()).hexdigest(),'handoff_after':hashlib.sha256(current.read_bytes()).hexdigest()}}
        package={'id':'area52-fixture','runner_sha256':'old'}
        self.assertEqual(self.module.handoff_source(p,package),current)
        current.write_bytes(b'unreviewed change')
        with self.assertRaises(ValueError):self.module.handoff_source(p,package)

    @unittest.skipUnless(os.name=='nt','Windows junction and long-path behavior')
    def test_publication_alias_preserves_original_receipts_and_handles_long_backup(self):
        root=Path(self.tmp.name);tx=root/'original-transaction';tx.mkdir()
        (tx/'receipt.json').write_bytes(b'original receipt')
        links=root/'links'
        self.assertEqual(self.module.publication_transaction(tx,False,links),tx)
        self.assertFalse(links.exists(),'Read-only preflight must not create an alias')
        alias=self.module.publication_transaction(tx,True,links)
        try:
            self.assertEqual(alias.resolve(),tx.resolve())
            self.assertEqual((alias/'receipt.json').read_bytes(),b'original receipt')
            (alias/'backup.json').write_bytes(b'backup')
            self.assertEqual((tx/'backup.json').read_bytes(),b'backup')
            self.assertEqual(self.module.publication_transaction(tx,False,links),alias)
            self.assertEqual(self.module.publication_transaction(tx,True,links),alias)
        finally:os.rmdir(alias)


if __name__ == '__main__': unittest.main()

class FreshReleaseBackendTests(unittest.TestCase):
    def test_fresh_fixed_capacity_is_delegated_to_journal_aware_publisher(self):
        import sys
        from unittest.mock import patch,Mock
        sys.path.insert(0,str(PATH.parent))
        import client_release_activation as module
        import publish_client_release as publisher
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'release').mkdir()
            backend=module.Backend.__new__(module.Backend);backend.pub=root;backend.tx=root/'tx'
            backend.config=dict(id='fresh',repo='o/r',tag='area52-new',gh='gh',fixed_manifest=True,fresh_release=True)
            with patch.object(publisher,'check_release_capacity',side_effect=AssertionError('Fresh tag must be handled inside journal-aware publisher')),patch.object(module,'publication_transaction',return_value=backend.tx),patch.object(module.subprocess,'run') as run:
                backend.publication('preflight')
                self.assertEqual(run.call_args.args[0][2],'preflight')
    def test_fresh_without_fixed_manifest_rejected_before_delegate(self):
        import sys
        from unittest.mock import patch
        sys.path.insert(0,str(PATH.parent))
        import client_release_activation as module
        with tempfile.TemporaryDirectory() as folder:
            backend=module.Backend.__new__(module.Backend);backend.pub=Path(folder);backend.tx=Path(folder)/'tx';backend.config=dict(fresh_release=True)
            with patch.object(module.subprocess,'run') as run:
                with self.assertRaisesRegex(RuntimeError,'fixed'):backend.publication('preflight')
                run.assert_not_called()
