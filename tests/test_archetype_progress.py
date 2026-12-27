import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/deployment'))
from archetype_progress import summarize


class ProgressTests(unittest.TestCase):
    def test_ready_is_explicit_and_independent_of_engineering(self):
        builds = [dict(id='one', name='Example', revision=1, ready=True, featured=False),
                  dict(id='two', name='Other', revision=2, ready=False, featured=True)]
        counts, audit = summarize([1, 2, 3], builds, {}, {})
        self.assertEqual((counts['Total'], counts['VERIFIED'], counts['CERTIFIED']), (3, 1, 1))
        self.assertTrue(audit[0]['ready'])
        self.assertFalse(audit[1]['ready'])

    def test_missing_or_ambiguous_ready_rejected(self):
        for value in (None, 1, '1:1'):
            with self.assertRaises(ValueError):
                summarize([1], [dict(id='one', name='Example', revision=1, ready=value)])

    def test_duplicate_current_build_rejected(self):
        build = dict(id='one', name='Example', revision=1, ready=True)
        with self.assertRaises(ValueError):
            summarize([1], [build, build])

    def test_invalid_catalog_rejected(self):
        for catalog in ([], [1, 1]):
            with self.assertRaises(ValueError):
                summarize(catalog, [])
