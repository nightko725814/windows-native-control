import unittest
from types import SimpleNamespace
from PIL import Image,ImageDraw
from temporal_patch import verify_temporal_patch
def fixture(i,removed=False):
    im=Image.new("RGB",(200,200),(80,80,80));d=ImageDraw.Draw(im)
    if not removed:
        d.ellipse((78,78,122,122),fill="white",outline="black",width=3)
        d.rectangle((88,88,93,112),fill="black");d.rectangle((107,88,112,112),fill="black")
        d.rectangle((96,94,103,106),fill=(i*40%255,)*3)
    return SimpleNamespace(image=im,region=(0,0,200,200),identity=(1,2,3),at=i*.1)
class Temporal(unittest.TestCase):
    def test_animated_decoration_same_structure(self):
        self.assertTrue(verify_temporal_patch([fixture(i) for i in range(5)],fixture(6),(100,100))[0])
    def test_removed_target_reject(self):
        self.assertFalse(verify_temporal_patch([fixture(i) for i in range(5)],fixture(6,True),(100,100))[0])
    def test_flat_patch_reject(self):
        self.assertFalse(verify_temporal_patch([fixture(i,True) for i in range(5)],fixture(6,True),(100,100))[0])
    def test_insufficient_history_reject(self):
        self.assertFalse(verify_temporal_patch([fixture(1)],fixture(2),(100,100))[0])
