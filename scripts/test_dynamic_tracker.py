import unittest,time
from types import SimpleNamespace
from PIL import Image,ImageDraw
from dynamic_tracker import Target,TrackWorker
def frame(seq,x=80,y=60,removed=False,duplicate=False,scope=1):
    im=Image.new("RGB",(300,220),(36,38,44))
    def paste(x,y):
        a=ImageDraw.Draw(im)
        a.rectangle((x,y,x+47,y+59),fill="#F2d694",outline="#111111",width=3)
        a.ellipse((x+7,y+7,x+38,y+38),fill="#AA2055",outline="#202020",width=3)
        a.line((x+7,y+44,x+40,y+50),fill="black",width=3)
    if not removed:paste(x,y)
    if duplicate:paste(x+65,y)
    return SimpleNamespace(seq=seq,at=seq*.1,image=im,region=(0,0,300,220),identity=(scope,))
class Tracking(unittest.TestCase):
    def test_translation_and_prediction_not_used_as_match(self):
        t=Target(frame(1),(80,60,48,60))
        for n,x,y in [(2,91,64),(3,107,76),(4,118,80)]:
            m=t.update(frame(n,x,y),now=n*.1)
            self.assertIsNotNone(m,t.lost)
            self.assertLessEqual(abs(m.rect[0]-x),2)
            self.assertLessEqual(abs(m.rect[1]-y),2)
    def test_identical_duplicate_and_removed_rejected(self):
        for f in [frame(2,duplicate=True),frame(2,removed=True),frame(2,scope=2)]:
            t=Target(frame(1),(80,60,48,60))
            self.assertIsNone(t.update(f,now=.2))
    def test_worker_claim_once(self):
        start=time.monotonic()
        a=frame(1);a.at=start;b=frame(2,90,65);b.at=start+.1
        worker=TrackWorker()
        try:
            tid=worker.register(a,(80,60,48,60))
            worker.submit(b)
            deadline=time.monotonic()+2
            while worker.get(tid).get("seq")!=2 and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(worker.get(tid)["seq"],2)
            _,m=worker.claim(tid,b)
            self.assertEqual(m.seq,2)
            with self.assertRaises(ValueError):worker.claim(tid,b)
        finally:worker.stop()
