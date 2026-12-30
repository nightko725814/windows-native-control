import unittest,time
from threading import Event,Condition
from collections import deque
from types import SimpleNamespace
from unittest.mock import MagicMock
from io import BytesIO
from PIL import Image,ImageDraw
from visual_pipeline import LatestEncoder,encode_png,encode_transport
from realtime import Stream,Frame,signature
import native_realtime_mcp as m

def frame(seq,im):
    return Frame(seq,time.monotonic(),(1,2,3),(0,0,200,100),(3,4),im,signature(im),1)

class Pipeline(unittest.TestCase):
    def test_lossless(self):
        im=Image.new("RGB",(200,100),(33,189,22))
        data,ms=encode_png(im)
        self.assertEqual(Image.open(BytesIO(data)).tobytes(),im.tobytes())
        self.assertGreaterEqual(ms,0)
    def test_bounded_transport_preserves_geometry(self):
        import numpy as np
        rng=np.random.default_rng(3)
        im=Image.fromarray(rng.integers(0,256,(270,480,3),dtype=np.uint8)).resize((1920,1080),Image.Resampling.BICUBIC)
        data,ms,fmt=encode_transport(im)
        self.assertIsNotNone(data)
        self.assertLessEqual(len(data),490000)
        self.assertEqual(Image.open(BytesIO(data)).size,im.size)
        self.assertEqual(fmt,"jpeg")
        small=Image.new("RGB",(100,100),"white")
        data,ms,fmt=encode_transport(small)
        self.assertEqual(fmt,"png")
        self.assertEqual(Image.open(BytesIO(data)).tobytes(),small.tobytes())
        data,ms,fmt=encode_transport(im,budget=10)
        self.assertIsNone(data)
    def test_backpressure_exact_identity_and_stop(self):
        gate=Event();entered=Event()
        def slow(im):
            entered.set();gate.wait(2);return encode_png(im)
        e=LatestEncoder(slow)
        try:
            im=Image.new("RGB",(20,20))
            e.submit(1,im);self.assertTrue(entered.wait(1))
            e.submit(2,im);e.submit(3,im);e.submit(4,im)
            self.assertIsNone(e.get(4));self.assertEqual(e.stats()["dropped"],2)
            gate.set();deadline=time.monotonic()+2
            while e.get(4) is None and time.monotonic()<deadline:time.sleep(.005)
            self.assertIsNotNone(e.get(4));self.assertIsNone(e.get(1))
        finally:gate.set();e.stop()
        self.assertIsNone(e.get(4))
    def test_roi_local_change_and_timeout(self):
        a=Image.new("RGB",(200,100),"black");b=a.copy()
        ImageDraw.Draw(b).rectangle((0,0,15,15),fill="white")
        f1,f2=frame(1,a),frame(2,b)
        s=Stream.__new__(Stream);s.cv=Condition();s.frames=deque([f1,f2]);s.pins={};s.end=Event();s.error=None
        f,d=s.await_region_change(1,[0,0,20,20],timeout=.05)
        self.assertEqual(f.seq,2);self.assertEqual(d["status"],"region_changed")
        f,d=s.await_region_change(1,[100,0,20,20],timeout=.03)
        self.assertIsNone(f);self.assertEqual(d["status"],"no_region_event")
        with self.assertRaises(ValueError):s.await_region_change(1,[-1,0,20,20])
    def test_mcp_event_input_free_and_fresh_image(self):
        old=m.session;s=MagicMock();m.session=s
        f=frame(2,Image.new("RGB",(200,100),"white"))
        try:
            s.await_region_change.return_value=(None,{"status":"no_region_event"})
            self.assertEqual(len(m.observe_event(1)),1)
            s.await_region_change.return_value=(f,{"status":"region_changed","seq":2})
            s.latest.return_value=f;s.end.is_set.return_value=False
            res=m.observe_event(1)
            self.assertEqual(len(res),2);self.assertIn("semantic_verified",res[0].text)
            s.action.assert_not_called()
        finally:m.session=old
if __name__=="__main__":unittest.main()
