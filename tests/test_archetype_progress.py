import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/deployment'))
from archetype_progress import summarize


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.build = dict(id='one',name='Example',revision=1,spells=[10,10],enchants=[20,20],ground_mount=1,flying_mount=2)
        self.status = {('advancement',100):'VERIFIED',('mystic',20):'VERIFIED'}

    def count(self):
        return summarize([1,2,3],[self.build],self.status,{'10':[100]})

    def test_distinct_definitions_and_duplicate_assignments(self):
        count, audit = self.count()
        self.assertEqual((count['Total'],count['VERIFIED'],count['CERTIFIED']),(3,1,1))
        self.assertTrue(audit[0]['qualifies'])

    def test_missing_mount_or_unverified_requirement(self):
        for field in ('ground_mount','flying_mount'):
            original=self.build[field];self.build[field]=0
            self.assertEqual(self.count()[0]['CERTIFIED'],0)
            self.build[field]=original
        self.status[('mystic',20)]='NOT VERIFIED'
        self.assertEqual(self.count()[0]['CERTIFIED'],0)

    def test_unmapped_and_empty_do_not_qualify(self):
        self.build['spells']=[999]
        self.assertEqual(self.count()[0]['CERTIFIED'],0)
        self.build.update(spells=[],enchants=[])
        self.assertEqual(self.count()[0]['CERTIFIED'],0)

    def test_duplicate_build_rejected(self):
        with self.assertRaises(ValueError):
            summarize([1],[self.build,self.build],self.status,{'10':[100]})
