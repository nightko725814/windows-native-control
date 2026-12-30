import unittest
from types import SimpleNamespace
from handoff import Handoff,identity
from realtime import next_frame_id
def w(hwnd=10,pid=20,tid=30,exe='TEST.EXE',kind='C',title='Original'):
    return SimpleNamespace(hwnd=hwnd,pid=pid,tid=tid,exe=exe,kind=kind,title=title)
class HandoffTests(unittest.TestCase):
    def test_title_change_allowed_but_requires_reconciliation(self):
        h=Handoff(identity(w()),'goal')
        h.bind(w(title='edited'),42)
        self.assertEqual(h.phase,'reconciling')
        h.acknowledge(42,42,'already completed; save only')
        self.assertEqual(h.phase,'ready')
    def test_wrong_window_never_resumes(self):
        for candidate in (w(hwnd=11),w(pid=21),w(tid=31),w(kind='other'),w(exe='other.exe')):
            h=Handoff(identity(w()),'goal')
            with self.assertRaises(ValueError):h.bind(candidate,42)
            self.assertEqual(h.phase,'yielded')
    def test_stale_observation_rejected(self):
        h=Handoff(identity(w()),'goal');h.bind(w(),42);h.refresh(43)
        with self.assertRaises(ValueError):h.acknowledge(42,43,'old')
        self.assertEqual(h.phase,'reconciling')
    def test_no_empty_reconcile(self):
        h=Handoff(identity(w()),'goal');h.bind(w(),42)
        with self.assertRaises(ValueError):h.acknowledge(42,42,' ')
    def test_unique_frame_ids(self):
        a=next_frame_id();b=next_frame_id()
        self.assertGreater(b,a);self.assertLess(b,2**53)
if __name__=='__main__':unittest.main()
