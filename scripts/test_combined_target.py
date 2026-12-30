import unittest
from unittest.mock import MagicMock,patch
import native_realtime_mcp as m
class Combined(unittest.TestCase):
    def test_one_call_target_and_click(self):
        old=m.session;s=MagicMock();m.session=s
        try:
            s.register_target.return_value="target-id"
            with patch.object(m,"click_tracked",return_value=m.text_result({"status":"action_sent_not_verified"})) as click:
                r=m.click_visual_target(123,[10,20,48,60],True)
                s.register_target.assert_called_once_with(123,[10,20,48,60],72)
                click.assert_called_once_with("target-id",True)
                self.assertIn("combined_elapsed_ms",r[0].text)
        finally:m.session=old
    def test_requires_explicit_low_risk(self):
        old=m.session;s=MagicMock();m.session=s
        try:
            self.assertIn("explicit_low_risk",m.click_visual_target(123,[10,20,48,60])[0].text)
            s.register_target.assert_not_called()
        finally:m.session=old
