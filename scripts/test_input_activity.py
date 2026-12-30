import unittest
from test_realtime import frame
from realtime import validate_decision
import wincontrol as wc
class ActivityGuard(unittest.TestCase):
    def test_stationary_mouse_keyboard_activity_blocks(self):
        a=frame();b=frame(seq=2,when=.1)
        a.input_tick=100;b.input_tick=101
        with self.assertRaisesRegex(wc.Stop,'Input activity changed'):validate_decision(a,b,now=.2,max_age=1,drift=.04)
    def test_one_pixel_without_activity_does_not_block(self):
        a=frame();b=frame(seq=2,when=.1,pointer=(5,7));a.input_tick=b.input_tick=100
        validate_decision(a,b,now=.2,max_age=1,drift=.04)
    def test_minor_motion_with_activity_refreshes_without_takeover(self):
        a=frame();b=frame(seq=2,when=.1,pointer=(5,7));a.input_tick=100;b.input_tick=101
        with self.assertRaisesRegex(wc.Stop,'Minor pointer motion.*no takeover inferred'):
            validate_decision(a,b,now=.2,max_age=1,drift=.04)
    def test_large_motion_yields(self):
        a=frame();b=frame(seq=2,when=.1,pointer=(40,60));a.input_tick=b.input_tick=100
        with self.assertRaisesRegex(wc.Stop,'yield to user'):
            validate_decision(a,b,now=.2,max_age=1,drift=.04)
if __name__=='__main__':unittest.main()
