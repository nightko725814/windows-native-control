import unittest
from unittest.mock import patch,MagicMock
from types import SimpleNamespace
import native_realtime_mcp as m
from handoff import identity
from PIL import Image
from realtime import Frame,signature,next_frame_id
import time
def target(hwnd=10):
    return SimpleNamespace(hwnd=hwnd,pid=20,tid=30,exe='TEST.EXE',kind='C',title='fixture')
def stream(w):
    s=MagicMock()
    s.c.w=w;s.region=(0,0,100,100)
    im=Image.new('RGB',(100,100),'white')
    f=Frame(next_frame_id(),time.monotonic(),identity(w),s.region,(0,0),im,signature(im),1)
    s.latest.return_value=f;s.start.return_value=s;s.end.is_set.return_value=False
    return s
class McpHandoff(unittest.TestCase):
    def tearDown(self):m.stop()
    def test_pause_resume_reconcile_dispatch_gate(self):
        w=target();old=stream(w);fresh=stream(w);m.session=old
        out=m.yield_control('stage1 completed by user; verify')
        self.assertEqual(out['status'],'yielded_to_user')
        old.stop.assert_called_once()
        self.assertIsNone(m.session)
        self.assertEqual(m.handoff.region,(0,0,100,100))
        self.assertIn('handoff_pending',m.act_and_observe(1,'click',{'x':5,'y':5})[0].text)
        with patch.object(m.wc,'unique',return_value=w),patch.object(m.wc,'front',return_value=99),patch.object(m,'Stream') as ctor:
            self.assertIn('handoff_pending',m.resume_control(True)[0].text)
            ctor.assert_not_called()
        with patch.object(m.wc,'unique',return_value=w),patch.object(m.wc,'front',return_value=10),patch.object(m,'Stream',return_value=fresh) as ctor:
            result=m.resume_control(True)
            self.assertIn('reconciliation_required',result[0].text)
            ctor.assert_called_once_with(w,region=(0,0,100,100),fps=6,timeout=300)
        self.assertIn('handoff_pending',m.act_and_observe(fresh.latest.return_value.seq,'click',{'x':5,'y':5})[0].text)
        fresh.action.assert_not_called()
        self.assertEqual(m.reconcile_handoff(1,'stale')['status'],'reconciliation_required')
        self.assertEqual(m.reconcile_handoff(fresh.latest.return_value.seq,'verified title changed')['status'],'ready_for_fresh_decision')
        fresh.verify_reconciliation.assert_called_once()
        fresh.action.assert_not_called()
    def test_cancel_clears_checkpoint(self):
        m.session=stream(target());m.yield_control('task');m.stop()
        self.assertIsNone(m.handoff)
    def test_pointer_yield(self):
        m.session=stream(target());m.session.last_action_seq=0
        m.session.action.side_effect=m.wc.Stop('Pointer moved after observation; yield to user')
        result=m.act_and_observe(1,'click',{'x':5,'y':5})
        self.assertIn('yielded_to_user',result[0].text)
        self.assertIsNone(m.session)
if __name__=='__main__':unittest.main()
