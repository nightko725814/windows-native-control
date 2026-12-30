import unittest
from recovery_supervisor import recovery_allowed
class Supervisor(unittest.TestCase):
    def test_only_abnormal_departed_child_with_opt_in(self):
        a=dict(recover=True,auto_handback=True,target=[1],state="active",expires=100)
        self.assertTrue(recovery_allowed(a,1,0,10))
        self.assertFalse(recovery_allowed(a,0,0,10));self.assertFalse(recovery_allowed(a,1,1,10))
        self.assertFalse(recovery_allowed(a,1,0,10,True))
        for k,v in [("recover",False),("auto_handback",False),("target",None),("state","cancelled"),("state","completed"),("expires",5)]:
            self.assertFalse(recovery_allowed({**a,k:v},1,0,10))
