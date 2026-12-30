import unittest,tempfile
from pathlib import Path
from ownership import Ownership
class OwnershipTest(unittest.TestCase):
    def test_exclusive_and_release(self):
        with tempfile.TemporaryDirectory() as d:
            a=Ownership(Path(d)/"lock");b=Ownership(Path(d)/"lock")
            try:
                self.assertTrue(a.acquire());self.assertFalse(b.acquire());a.close();self.assertTrue(b.acquire())
            finally:a.close();b.close()
