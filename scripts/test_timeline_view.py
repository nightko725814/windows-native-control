import unittest
from types import SimpleNamespace
from PIL import Image
from timeline_view import build_timeline
class Timeline(unittest.TestCase):
    def test_timed_history_separate_from_action_coordinates(self):
        frames=[SimpleNamespace(at=i*.1,region=(20,30,200,100),identity=(1,),image=Image.new("RGB",(200,100),(i*30,0,0))) for i in range(5)]
        im,ts=build_timeline(frames,[20,30,100,100],4)
        self.assertEqual(len(ts),4);self.assertEqual(ts[-1],0);self.assertEqual(ts[0],-400)
        self.assertEqual(im.size,(700,430))
        with self.assertRaises(ValueError):build_timeline(frames,[0,0,100,100])
