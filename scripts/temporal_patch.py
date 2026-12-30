"""Conservative same-position temporal template for animated, low-risk UI clicks."""
import numpy as np

def verify_temporal_patch(history,latest,point):
    """Return diagnostics; never actuates or relocates a click.
    History must be same exact scope and precede the model's decision.
    Require multiple samples, sufficient stable edge structure and center support.
    """
    if len(history)<4:return False,"insufficient history"
    base=history[-1]; X,Y,W,H=base.region
    if any(f.identity!=base.identity or f.region!=base.region for f in [*history,latest]):return False,"scope changed"
    x,y=map(round,point);cx,cy=x-X,y-Y
    if not (32<=cx<W-32 and 32<=cy<H-32):return False,"patch at edge"
    if base.at-history[0].at<.20:return False,"insufficient temporal span"
    box=(cx-32,cy-32,cx+33,cy+33)
    a=np.stack([np.asarray(f.image.convert("RGB").crop(box),dtype=np.int16) for f in history])
    b=np.asarray(latest.image.convert("RGB").crop(box),dtype=np.int16)
    ref=np.median(a,axis=0)
    spread=np.max(a,axis=0)-np.min(a,axis=0)
    mask=np.max(spread,axis=2)<=12
    gray=ref.mean(axis=2)
    edge=np.zeros_like(mask)
    edge[1:,:]|=np.abs(gray[1:,:]-gray[:-1,:])>=25
    edge[:,1:]|=np.abs(gray[:,1:]-gray[:,:-1])>=25
    stable_edge=edge&mask
    center=np.zeros_like(mask);center[16:49,16:49]=True
    if mask.mean()<.65 or mask[center].mean()<.60 or stable_edge.sum()<75 or (stable_edge&center).sum()<25:return False,"insufficient stable target structure"
    err=np.max(np.abs(b-ref),axis=2)
    if (err[mask]>18).mean()>.015 or (err[stable_edge]>18).mean()>.025 or (err[stable_edge&center]>18).mean()>.025:return False,"stable structure changed"
    return True,"stable temporal structure matches"
