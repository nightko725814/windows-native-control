"""Bounded identity tracking; motion prediction only guides search, never authorizes input."""
import time
from threading import Condition,Thread,Lock
from dataclasses import dataclass
from secrets import token_hex
import numpy as np
from PIL import Image

def gray(im):return np.asarray(im.convert("L"),dtype=np.float32)
def crop(frame,rect):
    X,Y,W,H=frame.region;x,y,w,h=rect
    if x<X or y<Y or x+w>X+W or y+h>Y+H:raise ValueError("outside observed region")
    return frame.image.crop((x-X,y-Y,x-X+w,y-Y+h))

@dataclass(frozen=True)
class Match:
    seq:int
    rect:tuple
    confidence:float
    margin:float
    predicted:tuple

def locate(area, template):
    """Valid correlation: wraparound from circular padding is wholly outside the
    valid rectangle. Pad the search image to a small smooth size, not H+h by W+w.
    """
    H,W=area.shape;h,w=template.shape
    fast=lambda n:next(m for m in (32,48,64,80,96,120,128,144,160,180,192,216,240,256,288,300,320,360,384,400,432,480,512) if m>=n)
    shape=fast(H),fast(W)
    fa=np.fft.rfft2(area,s=shape,axes=(0,1))
    ft=np.fft.rfft2(template,s=shape,axes=(0,1))
    corr=np.fft.irfft2(fa*ft.conj(),s=shape,axes=(0,1))[:H-h+1,:W-w+1]
    sq=np.pad((area*area).cumsum(0,dtype=np.float64).cumsum(1,dtype=np.float64),((1,0),(1,0)))
    energy=sq[h:,w:]-sq[:-h,w:]-sq[h:,:-w]+sq[:-h,:-w]
    scores=np.sqrt(np.maximum(0,energy+float((template*template).sum())-2*corr)/(h*w))/255.
    sy,sx=map(int,np.unravel_index(scores.argmin(),scores.shape))
    score=float(scores[sy,sx]);radius=max(7,min(w,h)//3)
    scores[max(0,sy-radius):sy+radius+1,max(0,sx-radius):sx+radius+1]=np.inf
    return sx,sy,score,float(scores.min())-score

def shape_proposal(area,t,sx,sy):
    """Estimate small scale and horizontal shear from a sparse inner grid.
    A proposal cannot authorize input. Full RGB, uniqueness and scope still required.
    No template drift: all warps originate from the immutable delivered crop.
    """
    H,W=area.shape;h,w=t.shape
    # Compare candidate projections at sparse source points. Fit also permits a
    # two-pixel correction from the translation-only peak.
    # Coarse search and re-rank against a denser, staggered grid. Minimize
    # sampled SSD, including the perimeter, instead of relying on the interior
    # (which can be flat or highly repetitive).
    scale,skew=np.meshgrid(np.linspace(.85,1.15,13),np.linspace(-.20,.20,9))
    scale,skew=scale.ravel(),skew.ravel()
    def rank(scale,skew,n,radius):
        ww=np.rint(w*scale).astype(int)[:,None];hh=np.rint(h*scale).astype(int)[:,None]
        j,i=np.indices((n,n))
        u=(i.ravel()+.5+.28*np.sin(j.ravel()*7.))/n
        v=(j.ravel()+.5+.28*np.cos(i.ravel()*5.))/n
        qx=np.floor(u*ww).astype(int);qy=np.floor(v*hh).astype(int)
        beta=(qy+.5)/hh;alpha=(qx+.5)/ww+skew[:,None]*(beta-.5)
        ref=t[(beta*h).astype(int).clip(0,h-1),(alpha*w).astype(int).clip(0,w-1)]
        ix=qx+sx+w//2-ww//2;iy=qy+sy+h//2-hh//2
        losses=np.full(len(scale),np.inf)
        for a in range(-radius,radius+1):
            for b in range(-radius,radius+1):
                sample=area[(iy+b).clip(0,H-1),(ix+a).clip(0,W-1)]
                losses=np.minimum(losses,np.mean((sample-ref)**2,axis=1))
        return losses.argsort()
    top=rank(scale,skew,12,2)[:10]
    k=top[rank(scale[top],skew[top],27,2)[0]]
    nw=round(w*scale[k]);nh=round(h*scale[k]);skew=float(skew[k])
    if not (24<=nw<=160 and 24<=nh<=160):return None
    y,x=np.indices((nh,nw));b=(y+.5)/nh;a=(x+.5)/nw+skew*(b-.5)
    return (np.floor(b*h).astype(int).clip(0,h-1),np.floor(a*w).astype(int).clip(0,w-1))

def lookalike_in_scope(frame,rect):
    """Independent VETO only, no coordinates returned. Compare the actual observed
    patch against the rest of the already-authorized frame at the same scale.
    Seek near-copies with a sparse luminance screen, then check full RGB.
    Cap verification work on very repetitive textures, refusing rather than guessing.
    """
    X,Y,W,H=frame.region
    x,y,w,h=rect;x-=X;y-=Y
    if W*H>16_800_000:return True
    image=np.asarray(frame.image.convert("L"))
    ref=image[y:y+h,x:x+w]
    # Choose separated intensity levels from the actual object, not its prediction.
    grid=ref[1::3,1::3];order=grid.argsort(axis=None)
    n=len(order)
    anchors=[]
    for q in (.08,.92,.29,.71,.40,.60):
        j,i=divmod(int(order[int((n-1)*q)]),grid.shape[1])
        j=1+3*j;i=1+3*i;v=int(ref[j,i])
        anchors.append((j,i,max(0,v-16),min(255,v+16)))
    radius=max(7,min(w,h)//3)
    template=None;tested=0
    for start in range(0,H-h+1,192):
        stop=min(start+192,H-h+1)
        mask=np.ones((stop-start,W-w+1),dtype=bool)
        for j,i,lo,hi in anchors:
            view=image[start+j:stop+j,i:i+W-w+1]
            mask&=view>=lo;mask&=view<=hi
            if not mask.any():break
        a=max(start,y-radius);b=min(stop,y+radius+1)
        if a<b:mask[a-start:b-start,max(0,x-radius):x+radius+1]=False
        tested+=np.count_nonzero(mask)
        if tested>256:return True
        for ry,rx in zip(*np.nonzero(mask)):
            rx=int(rx);ry=int(ry)+start
            if template is None:
                template=np.asarray(crop(frame,rect).convert("RGB"),dtype=np.int16)
            candidate=crop(frame,(X+rx,Y+ry,w,h))
            if np.abs(template-np.asarray(candidate.convert("RGB"),dtype=np.int16)).mean()<=12:
                return True
    return False

class Target:
    def __init__(self,base,rect,step=72,ttl=12,*,allow_scale=False):
        x,y,w,h=map(int,rect)
        if not(24<=w<=160 and 24<=h<=160 and 12<=step<=96 and 0<ttl<=12):raise ValueError("bounded target size, travel and duration")
        self.allow_scale=allow_scale;self.context=();self.lock=Lock();self.id=token_hex(8);self.base=base;self.origin=(x,y,w,h);self.rect=self.origin;self.step=step
        self.template=crop(base,self.origin);self.raw=gray(self.template);self.rgb=np.asarray(self.template.convert("RGB"),dtype=np.float32)
        if self.raw.std()<18:raise ValueError("insufficient distinctive texture")
        self.expiry=base.at+ttl;self.prev_at=base.at;self.velocity=(0.,0.);self.last_seq=base.seq
        self.match=Match(base.seq,self.origin,1.,1.,self.origin[:2]);self.lost=None;self.used=False
    def update(self,frame,now=None):
        now=time.monotonic() if now is None else now
        if self.used or self.lost:return None
        if now>self.expiry or frame.identity!=self.base.identity or frame.region!=self.base.region:
            self.lost="expired or scope changed";return None
        if frame.seq<self.last_seq:return None
        if frame.seq==self.last_seq:return self.match
        X,Y,W,H=frame.region
        x,y,pw,ph=self.rect;cx=x+pw//2;cy=y+ph//2
        ox,oy,w,h=self.origin;ax=ox+w//2;ay=oy+h//2
        dt=max(.001,frame.at-self.prev_at)
        predicted=self.forecast_center(min(dt,.35))

        def search(t):
            sh,sw=t.shape
            left=max(X,max(cx-self.step,ax-128)-sw//2)
            top=max(Y,max(cy-self.step,ay-128)-sh//2)
            right=min(X+W-sw,min(cx+self.step,ax+128)-sw//2)
            bottom=min(Y+H-sh,min(cy+self.step,ay+128)-sh//2)
            if right<left or bottom<top:return None
            a=gray(crop(frame,(left,top,right-left+sw,bottom-top+sh)))
            sx,sy,score,margin=locate(a,t)
            return a,sx,sy,left+sx,top+sy,score,margin

        result=search(self.raw)
        if not result:self.lost="target left scope";return None
        a,sx,sy,nx,ny,score,margin=result
        if margin<.045:self.lost="target missing or ambiguous";return None

        def errors(rx,ry,t,rgb):
            sh,sw=t.shape
            im=crop(frame,(rx,ry,sw,sh))
            dev=np.abs(np.asarray(im.convert("RGB"),dtype=np.float32)-rgb)/255.
            return (float(np.abs(gray(im)-t).mean()/255.),float(dev.mean()),
                    float(dev[sh//4:sh-sh//4,sw//4:sw-sw//4].mean()))

        err,color,core=errors(nx,ny,self.raw,self.rgb)
        if score>.15 or err>.10 or color>.08 or (self.allow_scale and core>.10):
            if not self.allow_scale or score>.265:
                self.lost="target missing or ambiguous";return None
            warp=shape_proposal(a,self.raw,sx,sy)
            if warp is None:self.lost="shape outside bounds";return None
            t=self.raw[warp];result=search(t)
            if not result:self.lost="shape outside scope";return None
            _,_,_,rx,ry,score,margin=result
            nh,nw=t.shape
            # Require both searches to identify the SAME local object.
            if (score>.15 or margin<.055 or abs(rx+nw//2-nx-w//2)>4 or abs(ry+nh//2-ny-h//2)>4):
                self.lost="shape not uniquely verified";return None
            err,color,core=errors(rx,ry,t,self.rgb[warp])
            if err>.09 or color>.075 or core>.095:
                self.lost="original target appearance not verified";return None
            nx,ny,w,h=rx,ry,nw,nh
        dx=nx+w//2-cx;dy=ny+h//2-cy
        if abs(dx)>self.step or abs(dy)>self.step:self.lost="target travel exceeded";return None
        if lookalike_in_scope(frame,(nx,ny,w,h)):
            self.lost="ambiguous duplicate or repetitive texture in observed scope";return None
        self.velocity=(dx/dt,dy/dt);self.prev_at=frame.at
        self.rect=(nx,ny,w,h);self.last_seq=frame.seq
        self.match=Match(frame.seq,self.rect,1-err,margin,(predicted[0]-w//2,predicted[1]-h//2))
        return self.match
    def forecast_center(self,horizon=.18):
        """Advisory only; never substitute this estimate for the observed center."""
        if not 0<=horizon<=.35:raise ValueError("forecast horizon")
        x,y,w,h=self.rect;ox,oy,ow,oh=self.origin
        def project(pos,origin,speed):
            p=pos+max(-self.step,min(self.step,speed*horizon))
            return round(max(origin-128,min(origin+128,p)))
        return (project(x+w//2,ox+ow//2,self.velocity[0]),project(y+h//2,oy+oh//2,self.velocity[1]))

class TrackWorker:
    """Latest-only tracking runs while Codex thinks, independent of encoder."""
    def __init__(self):
        self.cv=Condition();self.pending=None;self.target=None;self.closed=False
        self.thread=Thread(target=self._run,daemon=True);self.thread.start()
    def register(self,base,rect,step=72,*,allow_scale=False,context=()):
        with self.cv:
            self.target=Target(base,rect,step,allow_scale=allow_scale)
            self.target.context=context
            self.pending=None;return self.target.id
    def submit(self,frame):
        with self.cv:
            if self.closed or self.target is None:return
            self.pending=frame;self.cv.notify()
    def _run(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda:self.closed or self.pending is not None)
                if self.closed:return
                f=self.pending;self.pending=None
                t=self.target
            if t:
                with t.lock:
                    try:t.update(f)
                    except Exception:t.lost="tracking error"
    def get(self,track_id):
        with self.cv:
            t=self.target
            if not t or t.id!=track_id:return {"status":"unknown_track"}
        with t.lock:
            if t.used:return {"status":"consumed"}
            if t.lost or time.monotonic()>t.expiry:return {"status":"lost","reason":t.lost or "expired"}
            m=t.match
            return {"status":"tracking","track":t.id,"seq":m.seq,"rect":list(m.rect),"confidence":round(m.confidence,4),"margin":round(m.margin,4),"predicted":list(m.predicted),"forecast_center_180ms":list(t.forecast_center())}
    def claim(self,track_id,frame,preflight=None):
        with self.cv:
            t=self.target
            if not t or t.id!=track_id:raise ValueError("unknown track")
        with t.lock:
            if t.used:raise ValueError("consumed track")
            if preflight:preflight(t.base)
            m=t.update(frame)
            if not m:raise ValueError(t.lost or "fresh track match unavailable")
            t.used=True
            return t,m
    def stop(self):
        with self.cv:self.closed=True;self.pending=None;self.target=None;self.cv.notify_all()
        self.thread.join(timeout=2)
