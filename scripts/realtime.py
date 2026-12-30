"""Continuous bounded visual perception and guarded single-action execution.

A local observation/execution layer; a model or caller must still decide tasks.
No network, no hooks, no background input, no cursor/system setting changes.
"""
from dataclasses import dataclass
from collections import deque
from threading import Thread, Event, Condition, Lock
from window_events import WindowEvents
from input_activity import last_input_tick
from visual_pipeline import LatestEncoder
from temporal_patch import verify_temporal_patch
from dynamic_tracker import TrackWorker,crop
from ownership import Ownership
import time
from itertools import count
from secrets import randbits

# Never reuse frame identifiers on rebind; random process prefix also separates restarts.
_frame_ids=count((randbits(40)+1)<<12)
def next_frame_id():return next(_frame_ids)
import numpy as np
from PIL import ImageGrab
import wincontrol as wc

def signature(im):
    return np.asarray(im.convert('L').resize((96,54)),dtype=np.float32)/255

def visual_delta(a,b):
    return float(np.mean(np.abs(a-b)))

@dataclass
class Frame:
    seq:int
    at:float
    identity:tuple
    region:tuple
    pointer:tuple
    image:object
    sig:object
    capture_ms:float
    input_tick:int|None=None

def action_points(kind,args):
    if kind in ('click','wheel'):return [(args['x'],args['y'])]
    if kind=='drag':return args['points']
    return []

def validate_region(base,latest,points,*,patch_threshold=.015):
    X,Y,W,H=base.region
    for x,y in points:
        if not (X<=x<X+W and Y<=y<Y+H):
            raise wc.Stop('Action point outside observed region')
        cx,cy=round(x-X),round(y-Y)
        box=(max(0,cx-32),max(0,cy-32),min(W,cx+33),min(H,cy+33))
        a=signature(base.image.crop(box));b=signature(latest.image.crop(box))
        if visual_delta(a,b)>patch_threshold:
            raise wc.Stop('Target patch changed; reobserve before acting')

def validate_decision(base,latest,*,now,max_age,drift,pointer_tolerance=12,check_pointer=True):
    if base.identity!=latest.identity or base.region!=latest.region:
        raise wc.Stop('Window identity or geometry changed; reobserve')
    if now-base.at>max_age or now-latest.at>max_age:
        raise wc.Stop('Observation expired; request a fresh frame')
    movement=max(abs(a-b) for a,b in zip(base.pointer,latest.pointer))
    activity=base.input_tick is not None and latest.input_tick is not None and base.input_tick!=latest.input_tick
    if check_pointer and movement>pointer_tolerance:
        raise wc.Stop('Pointer moved after observation; yield to user')
    if check_pointer and activity:
        if movement:
            raise wc.Stop('Minor pointer motion with input activity; reobserve, no takeover inferred')
        raise wc.Stop('Input activity changed after observation; yield to user')
    if visual_delta(base.sig,latest.sig)>drift:
        raise wc.Stop('Visible state changed; reobserve before acting')

def choose_visible_region(control,region=None):
    """At bind time only, try a small inset if window edges are obscured.
    Explicit regions are never changed. Preserve exact hit checks and offsets.
    """
    w,h=control.box[2:4]
    candidates=[tuple(region)] if region is not None else [(n,n,w-2*n,h-2*n) for n in (0,8,16,32) if w-2*n>=64 and h-2*n>=64]
    for x,y,dx,dy in candidates:
        control.guard()
        if dx<=0 or dy<=0:raise ValueError('region')
        control.point(x,y);control.point(x+dx-1,y+dy-1)
        X,Y=control.point(x,y)
        try:
            for i in (0,dx//2,dx-1):
                for j in (0,dy//2,dy-1):control.hit((X+i,Y+j))
            control.guard()
            return x,y,dx,dy
        except wc.Stop as e:
            if str(e)!='Point obscured':raise
    raise wc.Stop('Point obscured')

def context_anchors(base,regions):
    """Immutable subregions requested by the planner for an exact state check."""
    if not regions or len(regions)>4:raise ValueError("select 1..4 state anchors")
    out=[]
    for rect in regions:
        x,y,w,h=map(int,rect)
        if not (12<=w<=256 and 12<=h<=160):raise ValueError("anchor size")
        box=(x,y,w,h)
        if np.asarray(crop(base,box).convert("L")).std()<12:raise ValueError("flat context anchor")
        out.append(box)
    return tuple(out)

def validate_context(base,fresh,regions):
    # Do not let a changed digit/button disappear into a full-frame average.
    for box in regions:
        a=np.asarray(crop(base,box).convert("RGB"),dtype=np.int16)
        b=np.asarray(crop(fresh,box).convert("RGB"),dtype=np.int16)
        err=np.max(np.abs(a-b),axis=2)
        if err.mean()>2 or np.count_nonzero(err>24)>=8:
            raise wc.Stop("Local state anchor changed; reobserve before acting")

class Stream:
    def __init__(self,w,region=None,*,fps=6,timeout=300):
        if not 1<=fps<=15:raise ValueError('fps 1..15')
        self.c=wc.Control(w,timeout=timeout)
        self.region=choose_visible_region(self.c,region)
        x,y,dx,dy=self.region
        if dx<=0 or dy<=0:raise ValueError('region')
        self.c.point(x,y);self.c.point(x+dx-1,y+dy-1)
        self.period=1/fps
        self.frames=deque(maxlen=24);self.pins={};self.cv=Condition();self.end=Event();self.action_lock=Lock()
        self.error=None;self.seq=0;self.thread=None;self.last_action_seq=0
        self.wake=Event();self.events=None;self.event_error=None
        self.encoder=None;self.lease_history=None;self.tracker=None;self.ownership=Ownership();self.before_input=None;self.authorized_until=None
    def _identity(self):
        w=self.c.w
        return (w.hwnd,w.pid,w.tid,w.kind,w.exe,w.title,*self.c.box)
    def _capture(self):
        start=time.monotonic();self.c.guard();tick=last_input_tick()
        if self.authorized_until is not None and time.time()>=self.authorized_until:
            raise wc.Stop("Task expired")
        x,y,dx,dy=self.region;X,Y=self.c.point(x,y)
        # Same strict hit checks as original snapshot; do not capture another app.
        for i in (0,dx//2,dx-1):
            for j in (0,dy//2,dy-1):self.c.hit((X+i,Y+j))
        im=ImageGrab.grab((X,Y,X+dx,Y+dy),all_screens=True)
        self.c.guard()
        for i in (0,dx//2,dx-1):
            for j in (0,dy//2,dy-1):self.c.hit((X+i,Y+j))
        self.seq=next_frame_id()
        return Frame(self.seq,time.monotonic(),self._identity(),self.region,wc.cursor(),im,signature(im),(time.monotonic()-start)*1000,tick)
    def start(self):
        if self.thread:raise RuntimeError('stream already started')
        if not self.ownership.f and not self.ownership.acquire():raise wc.Stop('Another native desktop controller owns the lease')
        try:self.events=WindowEvents([self.c.w.pid],notify=self.wake.set).start()
        except Exception as ex:self.event_error=str(ex)
        self.encoder=LatestEncoder();self.tracker=TrackWorker()
        self.thread=Thread(target=self._loop,daemon=True);self.thread.start();return self
    def _loop(self):
        try:
            while not self.end.is_set():
                tick=time.monotonic();self.wake.clear()
                # Don't race clicks/drags or other input on the same controller.
                with self.action_lock:
                    if self.end.is_set():break
                    frame=self._capture()
                with self.cv:
                    self.frames.append(frame);self.cv.notify_all()
                if self.encoder:self.encoder.submit(frame.seq,frame.image)
                if self.tracker:self.tracker.submit(frame)
                self.wake.wait(max(0,self.period-(time.monotonic()-tick)))
                self.end.wait(max(0,1/15-(time.monotonic()-tick)))
        except Exception as ex:
            with self.cv:
                self.error=str(ex);self.end.set();self.cv.notify_all()
            if str(ex)=="Esc" and getattr(self,"cancel_task",None):
                self.cancel_task()
    def latest(self,after=0,timeout=3):
        deadline=time.monotonic()+timeout
        with self.cv:
            while True:
                if self.error:raise wc.Stop(self.error)
                if self.end.is_set():raise wc.Stop('Stream stopped')
                if self.frames and self.frames[-1].seq>max(after,getattr(self,"last_action_seq",0)):return self.frames[-1]
                remaining=deadline-time.monotonic()
                if remaining<=0:raise wc.Stop('No fresh frame within deadline')
                self.cv.wait(remaining)
    def pin(self,frame,ttl=12):
        if not 0<ttl<=12:raise ValueError('pin duration 0..12')
        with self.cv:
            self.pins={k:v for k,v in self.pins.items() if v[1]>time.monotonic()}
            if len(self.pins)>=4:self.pins.pop(next(iter(self.pins)))
            self.pins[frame.seq]=(frame,time.monotonic()+ttl)
            # At most six pre-decision images for the newest returned observation.
            history=[f for f in self.frames if getattr(self,"last_action_seq",0)<f.seq<=frame.seq and 0<=frame.at-f.at<=1.2 and f.identity==frame.identity and f.region==frame.region]
            self.lease_history=(frame.seq,history[-6:])

    def await_change(self,seq,*,min_delta=.012,timeout=3,stable=2):
        if not (0<timeout<=30 and 1<=stable<=8 and 0<min_delta<=1):raise ValueError('bounded observation')
        with self.cv:
            base=next((f for f in self.frames if f.seq==seq),None)
            if base is None and seq in self.pins and self.pins[seq][1]>time.monotonic():base=self.pins[seq][0]
        if base is None:raise wc.Stop('Base observation no longer retained')
        deadline=time.monotonic()+timeout;last=seq;previous=None;count=0
        while time.monotonic()<deadline:
            try:f=self.latest(after=last,timeout=max(.01,deadline-time.monotonic()))
            except wc.Stop:
                if self.error:raise
                return {'status':'unchanged_or_unstable','seq':last}
            last=f.seq;delta=visual_delta(base.sig,f.sig)
            if delta>=min_delta:
                count=count+1 if previous is not None and visual_delta(previous.sig,f.sig)<min_delta/2 else 1
                if count>=stable:return {'status':'visual_change_observed','seq':f.seq,'delta':round(delta,4)}
            else:count=0
            previous=f
        return {'status':'unchanged_or_unstable','seq':last}
    def await_region_change(self,seq,region=None,*,min_delta=.012,timeout=3,stable=1):
        """Observe a changed ROI only; return the precise authorized frame or no frame."""
        if not (0<timeout<=10 and 1<=stable<=5 and 0<min_delta<=1):
            raise ValueError('bounded event observation')
        with self.cv:
            base=next((f for f in self.frames if f.seq==seq),None)
            if base is None and seq in self.pins and self.pins[seq][1]>time.monotonic():base=self.pins[seq][0]
        if base is None:raise wc.Stop('Base observation no longer retained')
        X,Y,W,H=base.region
        x,y,w,h=map(int,region if region is not None else base.region)
        if w<1 or h<1 or x<X or y<Y or x+w>X+W or y+h>Y+H:
            raise ValueError('ROI outside authorized region')
        box=(x-X,y-Y,x-X+w,y-Y+h)
        initial=signature(base.image.crop(box))
        deadline=time.monotonic()+timeout;last=seq;previous=None;count=0
        while time.monotonic()<deadline:
            try:f=self.latest(after=last,timeout=max(.01,deadline-time.monotonic()))
            except wc.Stop:
                if self.error or self.end.is_set():raise
                break
            last=f.seq
            if f.identity!=base.identity or f.region!=base.region:raise wc.Stop('Observation scope changed')
            sig=signature(f.image.crop(box));delta=visual_delta(initial,sig)
            if delta>=min_delta:
                count=count+1 if previous is not None and visual_delta(previous,sig)<min_delta/2 else 1
                if count>=stable:return f,{'status':'region_changed','seq':f.seq,'delta':round(delta,4),'region':[x,y,w,h]}
            else:count=0
            previous=sig
        return None,{'status':'no_region_event','last_seq':last,'region':[x,y,w,h]}

    def register_target(self,seq,rect,step=72,*,allow_scale=False,context_regions=None):
        with self.action_lock:
            self.c.guard()
            if self.end.is_set():raise wc.Stop("stream stopped")
            with self.cv:
                pin=self.pins.get(seq)
                if not pin or pin[1]<=time.monotonic():raise wc.Stop("fresh delivered observation required")
                base=pin[0]
            if seq<=self.last_action_seq:raise wc.Stop("decision already used")
            regions=context_anchors(base,context_regions) if context_regions else ()
            if allow_scale and not regions:raise ValueError("scaled targets require state anchors")
            return self.tracker.register(base,rect,step,allow_scale=allow_scale,context=regions)

    def _commit_barrier(self,fresh,kind):
        # Called under action_lock. Fence *every* frame captured before dispatch,
        # including a frame still awaiting publication by the capture worker.
        if getattr(self,"before_input",None):self.before_input(kind)
        self.c.guard()
        if fresh.input_tick is not None and last_input_tick()!=fresh.input_tick:
            raise wc.Stop("Input activity changed after observation; yield to user")
        self.last_action_seq=fresh.seq
        self.wake.set()
    def click_tracked(self,track_id):
        """One opt-in low-risk click. Match observed actual location, not prediction."""
        with self.action_lock:
            if self.end.is_set():raise wc.Stop("stream stopped")
            fresh=self._capture()
            # Input activity must win over e.g. a simultaneously vanished object.
            t,m=self.tracker.claim(track_id,fresh,lambda ref:
                validate_decision(ref,fresh,now=time.monotonic(),max_age=12,drift=.045))
            if t.base.seq<=self.last_action_seq:raise wc.Stop("decision already used")
            # Strict global context and all input checks remain; visual displacement alone
            # is handled by a unique full-resolution template match at the actual new location.
            validate_decision(t.base,fresh,now=time.monotonic(),max_age=12,drift=.045)
            validate_context(t.base,fresh,t.context)
            x,y,w,h=m.rect;point=(x+w//2,y+h//2)
            self.c.hit(self.c.point(*point))
            self._commit_barrier(fresh,"tracked_click")
            dispatch=time.monotonic()
            self.c.click(*point)
            return {"status":"action_sent_not_verified","track":track_id,"rect":list(m.rect),"confidence":m.confidence,"semantic_verified":False,"pre_action_seq":fresh.seq,"dispatch_at":dispatch,"decision_age_ms":round(1000*(dispatch-t.base.at),1)}
    def verify_reconciliation(self,seq):
        """Read-only freshness and geometry check after handback; no input."""
        with self.action_lock:
            if self.end.is_set():raise wc.Stop('Stream stopped')
            with self.cv:
                pinned=self.pins.get(seq)
                if not pinned or pinned[1]<=time.monotonic():
                    raise wc.Stop('Reconciliation frame expired; observe again')
                base=pinned[0]
            fresh=self._capture()
            validate_decision(base,fresh,now=time.monotonic(),max_age=12,drift=.015)
            # Older images viewed during reconciling cannot authorize a decision.
            with self.cv:
                self.pins={seq:pinned}
            return True

    def action(self,seq,kind,args,*,max_age=2.5,drift=.045,stable_lease=False,animated_lease=False):
        if not 0<max_age<=5 or not 0<drift<=.2:raise ValueError('bounded decision age/drift')
        if kind not in ('click','drag','wheel','hotkey','type_text','type_short','type_verified'):raise ValueError('unsupported action')
        if not isinstance(args,dict):raise ValueError('args')
        with self.action_lock:
            if self.end.is_set():raise wc.Stop('Stream terminated')
            if seq<=self.last_action_seq:raise wc.Stop('Decision was already used; reobserve')
            with self.cv:
                pinned=self.pins.get(seq)
                if not pinned or pinned[1]<=time.monotonic():raise wc.Stop("fresh delivered observation required")
                base=pinned[0]
            if base is None:raise wc.Stop('Decision frame no longer retained')
            fresh=self._capture()
            lease=bool(stable_lease and kind in ('click','wheel','drag') and pinned and pinned[1]>time.monotonic())
            actual_age=12 if lease else max_age
            validate_decision(base,fresh,now=time.monotonic(),max_age=actual_age,drift=min(drift,.015) if lease else drift)
            try:validate_region(base,fresh,action_points(kind,args),patch_threshold=.015 if lease else .04)
            except wc.Stop as exc:
                if not (animated_lease and lease and kind=='click' and str(exc)=='Target patch changed; reobserve before acting'):raise
                with self.cv:
                    history=self.lease_history[1] if self.lease_history and self.lease_history[0]==base.seq else []
                if not history or history[-1].seq!=base.seq:raise
                valid,reason=verify_temporal_patch(history[-10:],fresh,(args['x'],args['y']))
                if not valid:raise wc.Stop('Animated target not verified: '+reason) from exc
            self._commit_barrier(fresh,kind)
            dispatch=time.monotonic()
            # One guarded action only, never retries an uncertain submission.
            if kind=='click':self.c.click(args['x'],args['y'],args.get('button','left'))
            elif kind=='drag':self.c.drag(args['points'])
            elif kind=='wheel':self.c.wheel(args['x'],args['y'],args['steps'])
            elif kind=='hotkey':self.c.hotkey(*args['keys'])
            elif kind=='type_short':
                # Atomic literal, not keystroke shortcuts or Enter. Bound scope and focused child
                # checked immediately before one input batch. Title may change AFTER the input.
                # Still require a fresh bind/semantic verification after a document transition.
                text=args['text']
                if not isinstance(text,str) or not 1<=len(text)<=32 or any(ord(ch)<32 for ch in text):
                    raise ValueError('type_short accepts 1..32 printable characters, no control keys')
                self.c.guard();dest=self.c.focused();events=[]
                data=text.encode('utf-16-le')
                for i in range(0,len(data),2):
                    v=int.from_bytes(data[i:i+2],'little');events.extend((wc.key(v,unicode=True),wc.key(v,True,True)))
                self.c.guard()
                if self.c.focused()!=dest:raise wc.Stop('Text focus changed')
                wc.emit(events)
            elif kind=='type_text':self.c.type_text(args['text'],batch=2,delay=.03)
            else:
                from verified_text import replace_verified
                replace_verified(self.c,args['automation_id'],args['text'])
            return {'status':'action_sent_not_verified','decision_seq':seq,'pre_action_seq':fresh.seq,'dispatch_at':dispatch,'decision_age_ms':round(1000*(dispatch-base.at),1),'pre_action_capture_ms':round(fresh.capture_ms,1)}
    def stop(self):
        self.end.set();self.wake.set()
        with self.cv:self.cv.notify_all()
        if self.thread:self.thread.join(timeout=2)
        if self.events:self.events.stop()
        if self.encoder:self.encoder.stop()
        if self.tracker:self.tracker.stop()
        self.lease_history=None
        if self.ownership and (not self.thread or not self.thread.is_alive()):self.ownership.close()

def metadata(f):
    return {'seq':f.seq,'at_monotonic':round(f.at,4),'identity':list(f.identity),
            'region':list(f.region),'pointer':list(f.pointer),'capture_ms':round(f.capture_ms,2),'input_activity_tick':f.input_tick}
