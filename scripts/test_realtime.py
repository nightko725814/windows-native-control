import unittest,time
import numpy as np
from PIL import Image
from realtime import choose_visible_region,Frame,validate_decision,validate_region,visual_delta,signature
import wincontrol as wc

def frame(seq=1, when=0, color=0, pointer=(5,6), identity=(1,2),region=(0,0,10,10)):
    im=Image.new('RGB',(10,10),(color,)*3)
    return Frame(seq,when,identity,region,pointer,im,signature(im),1)
class Realtime(unittest.TestCase):
    def test_stable(self):
        validate_decision(frame(),frame(seq=2,when=.1),now=.2,max_age=1,drift=.04)
    def test_old_observation(self):
        with self.assertRaisesRegex(wc.Stop,'expired'):
            validate_decision(frame(),frame(2,2),now=2,max_age=1,drift=.04)
    def test_new_window(self):
        with self.assertRaisesRegex(wc.Stop,'identity'):
            validate_decision(frame(),frame(2,.1,identity=(3,2)),now=.2,max_age=1,drift=.04)
    def test_visual_change(self):
        with self.assertRaisesRegex(wc.Stop,'Visible state'):
            validate_decision(frame(),frame(2,.1,color=255),now=.2,max_age=1,drift=.04)
    def test_user_pointer(self):
        with self.assertRaisesRegex(wc.Stop,'Pointer moved'):
            validate_decision(frame(),frame(2,.1,pointer=(80,80)),now=.2,max_age=1,drift=.04)
    def test_outside_region(self):
        with self.assertRaisesRegex(wc.Stop,'outside observed'):
            validate_region(frame(),frame(),[(20,20)])
    def test_target_patch_change(self):
        from PIL import ImageDraw
        a=Image.new('RGB',(400,300),(0,0,0));b=a.copy()
        ImageDraw.Draw(b).rectangle((180,130,220,170),fill='white')
        fa=Frame(1,0,(1,2),(0,0,400,300),(5,6),a,signature(a),1)
        fb=Frame(2,.1,(1,2),(0,0,400,300),(5,6),b,signature(b),1)
        self.assertLess(visual_delta(fa.sig,fb.sig),.015)
        with self.assertRaisesRegex(wc.Stop,'Target patch changed'):
            validate_region(fa,fb,[(200,150)])
    def test_visible_inset(self):
        class C:
            box=(0,0,400,300)
            def guard(self):pass
            def point(self,x,y):return x,y
            def hit(self,p):
                if p[0]<24 and p[1]>270:raise wc.Stop('Point obscured')
        self.assertEqual(choose_visible_region(C()),(32,32,336,236))
        with self.assertRaisesRegex(wc.Stop,'Point obscured'):choose_visible_region(C(),(0,0,400,300))
    def test_middle_occlusion_stops(self):
        class C:
            box=(0,0,400,300)
            def guard(self):pass
            def point(self,x,y):return x,y
            def hit(self,p):
                if p==(200,150):raise wc.Stop('Point obscured')
        with self.assertRaisesRegex(wc.Stop,'Point obscured'):choose_visible_region(C())
    def test_signature(self):self.assertAlmostEqual(visual_delta(frame().sig,frame(color=255).sig),1.0)
if __name__=='__main__': unittest.main(verbosity=2)
