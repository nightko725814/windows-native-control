import unittest
from workflow import execute_step,Stage,execute_plan
from desktop_probe import classify,probe,process_ids
from verified_text import replace_verified
import wincontrol as wc

class Flow(unittest.TestCase):
    def test_verified(self):
        state=[]
        r=execute_step('save',lambda:True,lambda:state.append(7),lambda:state==[7])
        self.assertEqual(r.status,'verified');self.assertEqual(state,[7])
    def test_no_action_on_block(self):
        state=[]
        self.assertEqual(execute_step('send',lambda:False,lambda:state.append(1),lambda:True).status,'blocked')
        self.assertEqual(state,[])
    def test_no_repeated_mutation_when_unverified(self):
        state=[]
        r=execute_step('send',lambda:True,lambda:state.append(1),lambda:False,timeout=.06,poll=.02)
        self.assertEqual(r.status,'uncertain');self.assertEqual(state,[1])
    def test_plan_stops_at_unverified(self):
        state=[]
        stages=[Stage('first',lambda:True,lambda:state.append(1),lambda:True),Stage('second',lambda:True,lambda:state.append(2),lambda:False,.05),Stage('third',lambda:True,lambda:state.append(3),lambda:True)]
        r=execute_plan(stages);self.assertEqual(state,[1,2]);self.assertEqual([x.status for x in r],['verified','uncertain'])
    def test_plan_cancellation(self):
        state=[]
        stages=[Stage('first',lambda:True,lambda:state.append(1),lambda:True)]
        r=execute_plan(stages,cancelled=lambda:True);self.assertEqual(state,[]);self.assertEqual(r[0].status,'blocked')
    def test_cancel_before(self):
        self.assertEqual(execute_step('send',lambda:True,lambda:self.fail('action'),lambda:True,cancelled=lambda:True).status,'blocked')
    def test_discovery_statuses(self):
        row=dict(visible=True,minimized=False,enabled=True,foreground=False,geometry=[0,0,50,50,96])
        self.assertEqual(classify([],[]),'not_running')
        self.assertEqual(classify([1],[]),'running_no_visible_window')
        self.assertEqual(classify([1],[row]),'background')
        self.assertEqual(classify([1],[dict(row,minimized=True)]),'minimized')
        self.assertEqual(classify([1],[dict(row,foreground=True)]),'foreground')
        self.assertEqual(classify([1],[row,row]),'multiple_visible_windows')
    def test_actual_read_only(self):
        self.assertGreater(len(process_ids('explorer.exe')),0)
        self.assertEqual(probe('wnc_nonexistent_unique_name.exe')['state'],'not_running')
    def test_verify_no_commit(self):
        class Mock:
            def __init__(self):self.events=[]
            def hotkey(self,*keys):self.events.append(keys)
            def type_text(self,text,**kw):self.events.append(text)
            def wait(self,secs):pass
        m=Mock();values=iter(['old','new'])
        self.assertTrue(replace_verified(m,'test','new',read=lambda c,i:next(values)))
        self.assertEqual(m.events,[('ctrl','a'),'new'])
        m=Mock();values=iter(['old','bad'])
        with self.assertRaises(wc.Stop):replace_verified(m,'test','new',read=lambda c,i:next(values))
        self.assertEqual(m.events,[('ctrl','a'),'new'])
if __name__=='__main__':unittest.main(verbosity=2)
