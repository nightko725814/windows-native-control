"""Offline integration tests: never instantiate Control or an MCP server process.
Actual Stream and Target code, test double for capture, identity and physical dispatch."""
import json, time, unittest, tempfile, threading
from pathlib import Path
from collections import deque
from unittest.mock import MagicMock,patch
from types import SimpleNamespace
import numpy as np
from PIL import Image,ImageDraw
import native_realtime_mcp as m
import realtime as rt
from test_mcp_handoff import target
from task_journal import Journal,FINAL
from recovery_supervisor import finish_departed,recovery_allowed
from dynamic_tracker import TrackWorker,locate,Target
from handoff import identity
from test_dynamic_tracker import frame as texture
from visual_pipeline import encode_transport

def meta(out):return json.loads(out[0].text)
def fixture(x=88,changed=False,duplicate=False,missing=False):
    im=texture(0,x,60,removed=missing,duplicate=duplicate).image
    ImageDraw.Draw(im).rectangle((15,14,24 if not changed else 21,24),fill="white")
    return im

class MemoryStream(rt.Stream):
    """Bounded in-memory frame publisher and independent event sink."""
    def __init__(self,w,region=None,*,fps=6,timeout=300):
        self.c=MagicMock();self.c.w=w
        self.region=tuple(region or (0,0,300,220));self.events=None
        self.frames=deque(maxlen=24);self.pins={};self.cv=threading.Condition()
        self.end=threading.Event();self.wake=threading.Event();self.action_lock=threading.Lock()
        self.error=None;self.last_action_seq=0;self.tracker=TrackWorker()
        self.thread=None;self.ownership=None;self.encoder=None
        self.pointer=(5,6);self.tick=None;self.im=fixture();self.events_seen=[]
        for kind in ("click","hotkey","wheel","drag","type_text"):
            def emit(*args,k=kind,**kw):
                self.events_seen.append((self.c.w.hwnd,k,args))
                self.publish()
            getattr(self.c,kind).side_effect=emit
    def _capture(self):
        return rt.Frame(rt.next_frame_id(),time.monotonic(),identity(self.c.w),self.region,self.pointer,
                        self.im,rt.signature(self.im),.1,self.tick)
    def publish(self):
        f=self._capture()
        with self.cv:self.frames.append(f);self.cv.notify_all()
        return f
    def start(self):self.publish();return self

class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.j=Journal(self.tmp.name);self.w=target();self.foreground=self.w.hwnd
        self.enterContext(patch.object(m,'journal',self.j))
        self.enterContext(patch.object(m,'Stream',MemoryStream))
        self.enterContext(patch.object(m.wc,'front',side_effect=lambda:self.foreground))
        self.enterContext(patch.object(m.wc,'unique',side_effect=lambda *args,**kw:self.w))
        self.enterContext(patch.object(m.wc,'emit',side_effect=AssertionError('no real input')))
        self.enterContext(patch.object(rt,'last_input_tick',return_value=111))
        self.enterContext(patch.object(m,'last_input_tick',return_value=111))
        self.enterContext(patch.object(m.wc,'state',return_value=0))
        self.enterContext(patch.object(m.wc,'cursor',return_value=(5,6)))
        self.addCleanup(m.stop)
    def begin(self):
        self.tid=m.begin_task("reversible fixture",recover=True)["id"]
        f=meta(m.bind("test.exe",self.w.hwnd,self.w.pid))
        self.assertEqual(f["status"],"bound")
        return f["seq"]
    def test_input_fence_and_late_publication(self):
        seq=self.begin();s=m.session;buffered=s.publish();s.pin(buffered)
        original=s.c.click.side_effect
        def delay(*args):
            threading.Timer(.02,lambda:original(*args)).start()
        s.c.click.side_effect=delay
        out=meta(m.act_and_observe(seq,"click",dict(x=40,y=30),wait_change=0))
        self.assertGreater(out["seq"],out["pre_action_seq"])
        self.assertGreater(out["pre_action_seq"],buffered.seq)
        self.assertIn("already used",meta(m.act_and_observe(buffered.seq,"click",dict(x=40,y=30)))["reason"])
        self.assertEqual(len(s.events_seen),1)
    def test_reject_frame_never_delivered(self):
        self.begin();s=m.session;undelivered=s.publish()
        out=meta(m.act_and_observe(undelivered.seq,"click",dict(x=50,y=50)))
        self.assertEqual(out["status"],"decision_rejected_no_new_action")
        self.assertFalse(self.j.read(self.tid)["uncertain_action"]);self.assertFalse(s.events_seen)
    def test_guarded_fast_path_uses_actual_location_once(self):
        seq=self.begin();s=m.session
        s.im=fixture(116)
        res=meta(m.click_visual_target(seq,[88,60,48,60],True,allow_scale=True,context_regions=[[10,10,26,25]]))
        self.assertEqual(res["status"],"action_sent_not_verified")
        self.assertEqual(res["rect"],[116,60,48,60]);self.assertFalse(res["semantic_verified"])
        self.assertEqual(s.events_seen,[(10,'click',(140,90))])
        self.assertTrue(self.j.read(self.tid)["uncertain_action"])
        self.assertIn("already used",meta(m.click_visual_target(seq,[88,60,48,60],True))["reason"])
        self.assertEqual(len(s.events_seen),1)
        self.assertEqual(m.park_task()["status"],"verified_checkpoint_required")
    def test_tiny_state_change_blocks_action(self):
        seq=self.begin();s=m.session;s.im=fixture(97,True)
        out=meta(m.click_visual_target(seq,[88,60,48,60],True,context_regions=[[10,10,26,25]]))
        self.assertIn("anchor changed",out["reason"]);self.assertFalse(s.events_seen)
    def test_scale_requires_distinct_context(self):
        seq=self.begin()
        for context in (None,[[0,0,9,12]],[[250,20,16,16]],[[290,10,32,32]]):
            res=meta(m.click_visual_target(seq,[88,60,48,60],True,allow_scale=True,context_regions=context))
            self.assertEqual(res["status"],"decision_rejected_no_new_action")
        self.assertFalse(m.session.events_seen)
    def test_nearby_copy_outside_motion_bound_is_not_permission(self):
        seq=self.begin();s=m.session;s.im=fixture(112,duplicate=True)
        out=meta(m.click_visual_target(seq,[88,60,48,60],True))
        self.assertEqual(out["status"],"decision_rejected_no_new_action")
        self.assertIn("ambiguous",out["reason"]);self.assertFalse(s.events_seen)
    def test_veto_does_not_expand_authorized_travel(self):
        seq=self.begin();s=m.session;s.im=fixture(178)
        out=meta(m.click_visual_target(seq,[88,60,48,60],True))
        self.assertEqual(out["status"],"decision_rejected_no_new_action")
        self.assertFalse(s.events_seen)
    def test_pointer_takeover_precedes_target_loss(self):
        seq=self.begin();s=m.session;s.pointer=(45,100);s.im=fixture(missing=True)
        out=meta(m.click_visual_target(seq,[88,60,48,60],True))
        self.assertEqual(out["status"],"yielded_to_user");self.assertFalse(s.events_seen)
    def test_ambiguous_never_dispatch(self):
        seq=self.begin();m.session.im=fixture(88,duplicate=True)
        out=meta(m.click_visual_target(seq,[88,60,48,60],True,allow_scale=True,context_regions=[[10,10,26,25]]))
        self.assertIn("ambiguous",out["reason"]);self.assertFalse(m.session.events_seen)
    def test_monitor_cancel_cannot_be_replayed(self):
        self.begin();m.yield_control('pending')
        monitor=MagicMock();m.monitor=monitor;monitor.refresh.return_value="cancelled"
        self.assertEqual(meta(m.handback_status(.1))["status"],"cancelled")
        self.assertEqual(self.j.read(self.tid)["state"],"cancelled")
        self.assertEqual(meta(m.recover_task(self.tid))["status"],"recovery_blocked")
    def test_activity_during_handback_revokes_grant(self):
        self.begin();m.yield_control('pending')
        monitor=MagicMock();m.monitor=monitor;monitor.refresh.side_effect=["eligible_to_reobserve","yielded"]
        monitor.snapshot.return_value=dict(quiet_since=1,last_input_tick=111)
        self.assertEqual(meta(m.handback_status(.1))["status"],"handoff_pending")
        self.assertEqual(m.handoff.phase,"yielded");self.assertIsNone(m.session)
    def test_no_verified_action_by_human_attributed_to_agent(self):
        self.begin();m.checkpoint_task("verified A");m.yield_control("verify progress")
        monitor=MagicMock();m.monitor=monitor;monitor.refresh.side_effect=["yielded","eligible_to_reobserve","eligible_to_reobserve"]
        monitor.snapshot.return_value=dict(quiet_since=1,last_input_tick=None)
        fresh=meta(m.handback_status(1))
        self.assertIn("verified A",fresh["checkpoint"]);self.assertFalse(fresh["input_enabled"])
        self.assertEqual(m.complete_task("not yet")["status"],"verification_required")
        ready=m.reconcile_handoff(fresh["seq"],"B by human; next C","human_steps")
        self.assertFalse(ready['semantic_verified']);self.assertFalse(m.session.events_seen)
        out=meta(m.act_and_observe(fresh["seq"],"click",dict(x=43,y=70),wait_change=0))
        timings=out["handoff_timing"]
        self.assertLessEqual(timings["fresh_at"],timings["reconciled_at"])
        self.assertLessEqual(timings["reconciled_at"],timings["next_dispatch_at"])
        self.assertEqual(len(m.session.events_seen),1)
        m.yield_control('verify C')
        fresh=meta(m.resume_control(True));m.reconcile_handoff(fresh["seq"],'C observed','none_reported')
        final=m.complete_task("C complete, B by human")
        self.assertEqual(final["human_contribution"],"human_steps")
        self.assertFalse(final["independently_scored"])
    def test_pending_wait_does_not_hold_stop_lock(self):
        self.begin();m.yield_control("waiting")
        signal=threading.Event();m.monitor=MagicMock()
        m.monitor.refresh.side_effect=lambda:signal.set() or 'yielded'
        output=[];t=threading.Thread(target=lambda:output.append(meta(m.handback_status(1.5))))
        t.start();self.assertTrue(signal.wait(.4));m.stop();t.join(.7)
        self.assertFalse(t.is_alive());self.assertEqual(output[0]["status"],"no_handoff")
    def test_cross_task_isolation_requires_fresh_frame(self):
        seq=self.begin();tid=self.tid
        track=m.track_target(seq,[88,60,48,60])["track"]
        m.checkpoint_task("A verified");m.park_task()
        self.assertFalse(self.j.eligible(tid,identity(self.w)))
        self.w=target(20);self.begin();m.checkpoint_task("B verified");m.park_task()
        self.assertEqual(meta(m.resume_parked(tid))["status"],"switch_blocked")
        self.w=target()
        out=meta(m.resume_parked(tid));self.assertEqual(out["checkpoint"],"A verified")
        self.assertEqual(meta(m.click_tracked(track,True))["status"],"handoff_pending")
        self.assertEqual(m.reconcile_handoff(seq,"wrong")["status"],"reconciliation_required")
        self.assertEqual(m.reconcile_handoff(out['seq'],"A verified")["status"],"ready_for_fresh_decision")
        self.assertEqual(m.tracked_state(track)["status"],"unknown_track")
        self.assertIn("fresh delivered",meta(m.click_visual_target(seq,[88,60,48,60],True))["reason"])
        self.assertFalse(m.session.events_seen)
    def test_only_reconciled_observation_survives(self):
        self.begin();m.yield_control('human')
        seq=meta(m.resume_control(True))['seq']
        m.session.publish()
        newer=meta(m.observe())['seq']
        self.assertGreater(newer,seq)
        self.assertEqual(m.reconcile_handoff(newer,'verified')['status'],'ready_for_fresh_decision')
        res=meta(m.click_visual_target(seq,[88,60,48,60],True))
        self.assertEqual(res["status"],"decision_rejected_no_new_action")
        self.assertFalse(m.session.events_seen)
    def test_too_short_quiet_wait_is_blocked(self):
        with self.assertRaises(ValueError):m.wait_idle_handback(True,11,13)
    def test_esc_during_registration_permanently_stops(self):
        seq=self.begin();m.session.c.guard.side_effect=m.wc.Stop("Esc")
        self.assertEqual(meta(m.click_visual_target(seq,[88,60,48,60],True))['status'],'cancelled')
        self.assertEqual(self.j.read(self.tid)["state"],"cancelled")
    def test_failed_attempt_never_replayed(self):
        seq=self.begin();s=m.session
        s.c.click.side_effect=m.wc.Stop("partial")
        s.latest=MagicMock(side_effect=m.wc.Stop("no post image"))
        out=meta(m.act_and_observe(seq,"click",dict(x=45,y=61),True,wait_match=.2))
        self.assertEqual(out["status"],"action_maybe_partial_do_not_replay")
        self.assertTrue(self.j.read(self.tid)["uncertain_action"])
        self.assertEqual(s.c.click.call_count,1)
    def test_cross_scope_not_silently_overwritten(self):
        self.begin();old=m.session;self.w=target(12)
        out=meta(m.bind('test.exe',12,20))
        self.assertEqual(out['status'],'different_task_scope');self.assertIs(old,m.session)
    def test_esc_during_input_permanently_stops(self):
        seq=self.begin();m.session.c.click.side_effect=m.wc.Stop('Esc')
        self.assertEqual(meta(m.act_and_observe(seq,"click",dict(x=44,y=37)))['status'],'cancelled')
        self.assertEqual(self.j.read(self.tid)["state"],"cancelled")
    def test_external_terminal_gate(self):
        seq=self.begin();self.j.change(self.tid,state="blocked")
        out=meta(m.click_visual_target(seq,[88,60,48,60],True))
        self.assertEqual(out["status"],"decision_rejected_no_new_action");self.assertFalse(m.session.events_seen)
    def test_no_activation_with_competing_lease(self):
        self.foreground=2
        with patch.object(m,'Ownership') as lease,patch.object(m.subprocess,'check_output') as activate:
            lease.return_value.acquire.return_value=False
            out=meta(m.bind("test.exe",10,20,activate=True))
            self.assertIn("leased",out["reason"]);activate.assert_not_called()

class Policies(unittest.TestCase):
    def test_normal_exit_not_success_and_no_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(d)
            for code,uncertain,state in [(0,False,"needs_review"),(1,False,"blocked"),(2,True,"needs_review")]:
                task=j.begin("unfinished",True,True,5)["id"]
                j.change(task,target=[1],uncertain_action=uncertain)
                r=finish_departed(j,task,code);self.assertEqual(r["state"],state)
                self.assertFalse(j.eligible(task,[1]));self.assertFalse(recovery_allowed(r,1,0,time.time()))
                with self.assertRaises(ValueError):j.change(task,state="active")
    def test_legacy_and_expired_not_eligible(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(d);r=j.begin("old",True,True);r["target"]=[1]
            r.pop("schema");j._write(r)
            self.assertFalse(j.eligible(r["id"],[1]))
            r["schema"]=2;r["expires"]=0;j._write(r)
            self.assertEqual(finish_departed(j,r["id"],0)["state"],"abandoned")
    def test_all_terminal_states_are_sticky(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(d)
            for state in FINAL:
                i=j.begin("test",True,True)["id"];j.change(i,target=[1],state=state)
                self.assertFalse(j.eligible(i,[1]));self.assertEqual(finish_departed(j,i,1)["state"],state)
                self.assertFalse(j.read(i)["recover"])
    def test_park_claim_is_exclusive(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Journal(d),Journal(d);i=a.begin("test")["id"]
            a.change(i,state="parked");a.change(i,expected="parked",state="yielded")
            with self.assertRaises(ValueError):b.change(i,expected="parked",state="yielded")
    def test_valid_fft_extreme_edges(self):
        rng=np.random.default_rng(33)
        for h,w in [(24,31),(57,93),(160,160)]:
            a=rng.uniform(0,255,(h+192,w+192)).astype(np.float32)
            for x,y in ((0,0),(192,192),(0,192),(192,0)):
                u,v,score,margin=locate(a,a[y:y+h,x:x+w])
                self.assertEqual((u,v),(x,y));self.assertLess(score,.001)
    def test_far_copy_across_tile_and_region_offsets(self):
        from dynamic_tracker import lookalike_in_scope
        im=Image.new("RGB",(810,480),"black")
        patch_rgb=fixture().crop((88,60,136,120))
        im.paste(patch_rgb,(25,165))
        f=SimpleNamespace(image=im,region=(16,9,810,480))
        self.assertFalse(lookalike_in_scope(f,(41,174,48,60)))
        # Near-copy with a small global exposure difference at far right bottom.
        other=Image.fromarray((np.asarray(patch_rgb,dtype=np.int16)+7).clip(0,255).astype(np.uint8))
        im.paste(other,(762,420))
        self.assertTrue(lookalike_in_scope(f,(41,174,48,60)))
    def test_repetitive_work_is_bounded_and_rejected(self):
        from dynamic_tracker import lookalike_in_scope
        f=SimpleNamespace(image=Image.new("RGB",(360,300),"black"),region=(0,0,360,300))
        self.assertTrue(lookalike_in_scope(f,(10,12,42,42)))
    def test_forecast_is_not_a_measurement(self):
        t=Target(texture(1),(80,60,48,60))
        m=t.update(texture(2,105,60),now=.2)
        self.assertNotEqual(t.forecast_center(),(m.rect[0]+24,m.rect[1]+30))
        with self.assertRaises(ValueError):t.forecast_center(1)
        actual=t.update(texture(3,98,60),now=.3)
        self.assertEqual(actual.rect[0],98)
    def test_sparse_large_png_remains_lossless(self):
        im=Image.new("RGB",(1600,900),"black")
        data,_,fmt=encode_transport(im)
        self.assertEqual(fmt,"png");self.assertLess(len(data),490000)
    def test_incomplete_child_status_is_never_failure(self):
        r=dict(state="active",expires=400,target=[1],recover=True,auto_handback=True)
        self.assertFalse(recovery_allowed(r,None,0,5))
        self.assertFalse(recovery_allowed(dict(r,state="parked"),1,0,5))
