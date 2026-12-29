import unittest
from unittest.mock import patch
from backend.kernel.settings import pages_origin

class CloudTest(unittest.TestCase):
    def test_local(self):
        with patch.dict('os.environ', {'FRESHCHEF_PAGES_ORIGIN':''}):
            self.assertIsNone(pages_origin())
    def test_pages(self):
        with patch.dict('os.environ', {'FRESHCHEF_PAGES_ORIGIN':'https://team.github.io'}):
            self.assertEqual(pages_origin(),'https://team.github.io')
    def test_invalid(self):
        for origin in ('*','http://team.github.io','https://team.github.io/repo','https://user@team.github.io','https://team.github.io?x=1'):
            with self.subTest(origin=origin), patch.dict('os.environ', {'FRESHCHEF_PAGES_ORIGIN':origin}):
                with self.assertRaises(ValueError): pages_origin()
