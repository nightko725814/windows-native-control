import unittest
from idle_handback import IdleHandback,InputSample
def s(t,p=(0,0),tick=1,fg=True,held=False,stop=False):return InputSample(t,p,tick,fg,held,stop)
def samples(a,start,end,**kw):
    for t in range(start,end+1):result=a.update(s(t,**kw))
    return result
class IdlePolicy(unittest.TestCase):
    def test_opt_in(self):self.assertEqual(IdleHandback().update(s(20)),"explicit_handback_required")
    def test_quiet(self):
        a=IdleHandback(enabled=True)
        self.assertEqual(samples(a,0,11),"yielded");self.assertEqual(a.update(s(12)),"eligible_to_reobserve")
    def test_mouse_movement_resets(self):
        a=IdleHandback(enabled=True);samples(a,0,10);a.update(s(11,p=(1,2)))
        self.assertEqual(samples(a,12,22,p=(1,2)),"yielded")
        self.assertEqual(a.update(s(23,p=(1,2))),"eligible_to_reobserve")
    def test_keyboard_click_without_cursor_motion(self):
        a=IdleHandback(enabled=True);samples(a,0,10);a.update(s(11,tick=2))
        self.assertEqual(samples(a,12,20,tick=2),"yielded")
    def test_foreign_window_resets(self):
        a=IdleHandback(enabled=True);samples(a,0,10);samples(a,11,24,fg=False);a.update(s(25))
        self.assertEqual(samples(a,26,36),"yielded");self.assertEqual(a.update(s(37)),"eligible_to_reobserve")
    def test_held_button(self):
        a=IdleHandback(enabled=True);samples(a,0,10);samples(a,11,20,held=True)
        self.assertEqual(a.update(s(21)),"yielded")
    def test_cancel_terminal(self):
        a=IdleHandback(enabled=True);a.update(s(0));self.assertEqual(a.update(s(2,stop=True)),"cancelled");self.assertEqual(a.update(s(80)),"cancelled")
    def test_timeout(self):
        a=IdleHandback(enabled=True);a.update(s(0));self.assertEqual(a.update(s(120)),"timed_out")
    def test_monitoring_gap_resets(self):
        a=IdleHandback(enabled=True);a.update(s(0));self.assertEqual(a.update(s(20)),"yielded")
if __name__=="__main__":unittest.main()
