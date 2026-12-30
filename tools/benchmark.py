"""Reproducible tracking regression, independent of live applications and desktop input."""
from pathlib import Path
import sys, random, math, collections
from types import SimpleNamespace
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from dynamic_tracker import Target

FAMILIES=('panel','circle','marker')
KINDS=('drift','reverse','grow','shrink','pulse','approach','missing','duplicate','replacement','occlusion')
def scenario(seed,family,kind):
    rng=random.Random(seed);x,y=rng.randint(106,152),rng.randint(80,109)
    w=rng.randint(44,62);h=rng.randint(53,73)
    vx=rng.choice([-1,1])*rng.randint(5,16);vy=rng.randint(-6,6)
    if family=='panel':vy=rng.randint(-2,2)
    if family=='circle':vy=rng.randint(5,13)
    def design():
        return np.array([[rng.choice([[252,228,137],[12,25,49],[181,53,94],[55,169,156],[232,230,255]]) for j in range(6)] for i in range(6)],dtype=np.uint8)
    badge=design();other=design()
    def sprite(data,dx,dy,phase):
        v,u=np.indices((dy,dx));u=(u+.5)/dx;v=(v+.5)/dy
        if family=='circle':u=np.clip(u+(v-.5)*.07*phase,0,.9999)
        a=data[(v*6).astype(int),(u*6).astype(int)].copy()
        if family=='panel':a[(v<.07)|(v>.93)|(u<.07)|(u>.93)]=[219,163,101]
        if family=='circle':a[((u-.5)**2+(v-.5)**2)>.244]=[36,55,64]
        if family=='marker':a[(v<.15)&(np.abs(u-.5)>v*3)]=[54,67,82]
        if kind=='pulse':a[(v>.8)&(u<.25)]=[phase*60,140,103]
        return a
    s=rng.uniform(.065,.13)
    scales={'grow':1+s,'shrink':1-s,'approach':1+rng.uniform(.115,.17)}
    out=[]
    for i in range(4):
        arr=np.full((220,310,3),[36,55,64],dtype=np.uint8)
        if family=='circle':arr[:88]=[54,67,82]
        if family=='marker':arr[:,::13]=[53,61,72]
        factor=1+(scales.get(kind,1)-1)*i/3
        dx,dy=round(w*factor),round(h*factor)
        cx=x+vx*(i if kind!='reverse' or i<3 else 1);cy=y+vy*i
        a,b=cx-dx//2,cy-dy//2
        neg=i==3 and kind in KINDS[-4:]
        if not (neg and kind=='missing'):
            arr[b:b+dy,a:a+dx]=sprite(other if neg and kind=='replacement' else badge,dx,dy,i)
        if neg and kind=='occlusion':arr[b+dy//5:b+dy*4//5,a:a+dx]=[50,60,65]
        if neg and kind=='duplicate':
            x2=a+(dx+5)*(1 if vx<0 else -1)
            arr[b:b+dy,x2:x2+dx]=sprite(badge,dx,dy,i)
        elif i>0:
            x2=12 if cx>140 else 228
            arr[15:15+h,x2:x2+w]=sprite(other,w,h,i)
        ox,oy=11,14
        f=SimpleNamespace(image=Image.fromarray(arr),region=(ox,oy,310,220),at=i*.18,seq=i+1,identity=(1,))
        out.append((f,(a+ox,b+oy,dx,dy),(cx+ox,cy+oy)))
    return out

def run(allow_scale):
    results = collections.Counter()
    for family in FAMILIES:
        for kind in KINDS:
            for i in range(6):
                frames = scenario(f"public-v1/{family}/{kind}/{i}", family, kind)
                first, rect, _ = frames[0]
                tracker = Target(first, rect, 96, allow_scale=allow_scale)
                negative = kind in KINDS[-4:]
                for step, (frame, _, center) in enumerate(frames[1:], 1):
                    match = tracker.update(frame, now=frame.at)
                    if match is None:
                        results["refused" if negative and step == 3 else "early_loss" if negative else "loss"] += 1
                        break
                    x, y, w, h = match.rect
                    if (negative and step == 3) or math.dist((x + w//2, y + h//2), center) > 3:
                        results["wrong_accept"] += 1
                        break
                else:
                    results["hit"] += 1
    return results

if __name__ == "__main__":
    for mode in (False, True):
        print("allow_scale =", mode, dict(run(mode)), flush=True)
