import unittest,tempfile,time
from task_journal import Journal
from handoff_monitor import Monitor
from idle_handback import InputSample
from threading import Event
class Recovery(unittest.TestCase):
    def test_durable_reload_and_uncertainty(self):
        with tempfile.TemporaryDirectory() as d:
            a=Journal(d);r=a.begin("test task",True,True,5);id=r["id"]
            target=[1,2,3,"fixture.exe","C"]
            a.change(id,target=target,region=[0,0,100,100],checkpoint="first stage",uncertain_action=True)
            b=Journal(d);self.assertTrue(b.eligible(id,target));self.assertTrue(b.read(id)["uncertain_action"])
            self.assertFalse(b.eligible(id,[1,9,3,"fixture.exe","C"]))
            b.change(id,state="cancelled");self.assertFalse(a.eligible(id,target))
            with self.assertRaises(ValueError):a.change(id,state="active")
    def test_recovery_opt_in_and_expiry(self):
        with tempfile.TemporaryDirectory() as d:
            a=Journal(d);r=a.begin("test",False,False,1);a.change(r["id"],target=[1])
            self.assertFalse(a.eligible(r["id"],[1]))
            r=a.begin("test",True,True,1);a.change(r["id"],target=[1])
            self.assertFalse(a.eligible(r["id"],[1],r["expires"]+1))
