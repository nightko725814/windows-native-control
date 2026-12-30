"""Local latest-only visual encoder; no network, screen acquisition or input."""
from io import BytesIO
from threading import Condition, Thread
import time

def encode_png(image):
    start=time.monotonic()
    out=BytesIO()
    image.save(out,"PNG",compress_level=1)
    return out.getvalue(),(time.monotonic()-start)*1000

MAX_IMAGE_BYTES=490_000

def dense_transport(image,budget):
    """Small distributed complexity probe, not a downsample of the delivered frame.
    Skip a costly doomed full PNG trial only on large opaque, high-detail frames.
    Never alter the source used for decisions or the JPEG quality ladder.
    """
    w,h=image.size
    if image.mode!="RGB" or min(w,h)<384 or w*h<900000:return False
    # Fail conservative for mixed or sparse screenshots.
    votes=0
    for x,y in ((.24,.35),(.72,.64),(.5,.49),(.21,.79),(.78,.21),(.5,.82),(.49,.19)):
        a,b=int(x*w)-40,int(y*h)-40
        data,_=encode_png(image.crop((a,b,a+80,b+80)))
        if (len(data)-128)*w*h > budget*80*80*2.5:votes+=1
        if votes>=4:return True
    return False

def encode_transport(image,budget=MAX_IMAGE_BYTES):
    """Bound only model-facing transport, never the original validation frame."""
    start=time.monotonic()
    dense=dense_transport(image,budget)
    if not dense:
        out=BytesIO();image.save(out,"PNG",compress_level=6)
        data=out.getvalue()
        if len(data)<=budget:return data,(time.monotonic()-start)*1000,"png"
    # Keep original geometry; choose the highest tested quality within budget.
    rgb=image.convert("RGB")
    for quality in (90,82,74,65,50,35,25):
        out=BytesIO();rgb.save(out,"JPEG",quality=quality,subsampling=0 if quality>=82 else 2)
        data=out.getvalue()
        if len(data)<=budget:return data,(time.monotonic()-start)*1000,"jpeg"
    if dense:  # No JPEG fit: never drop an otherwise deliverable PNG.
        out=BytesIO();image.save(out,"PNG",compress_level=6)
        if out.tell()<=budget:return out.getvalue(),(time.monotonic()-start)*1000,"png"
    return None,(time.monotonic()-start)*1000,None

class LatestEncoder:
    """One worker, one pending frame, one result. Never substitute a stale image."""
    def __init__(self, encoder=encode_transport):
        self.cv=Condition()
        self.encoder=encoder
        self.pending=None
        self.ready=None
        self.closed=False
        self.submitted=0
        self.dropped=0
        self.encoded=0
        self.errors=0
        self.thread=Thread(target=self._run,daemon=True)
        self.thread.start()
    def submit(self,seq,image):
        with self.cv:
            if self.closed:return
            self.submitted+=1
            if self.pending is not None:self.dropped+=1
            self.pending=(seq,image)
            self.cv.notify_all()
    def _run(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda:self.closed or self.pending is not None)
                if self.closed:return
                seq,image=self.pending;self.pending=None
            try:
                encoded=self.encoder(image)
                data,ms,fmt=encoded if len(encoded)==3 else (*encoded,"png")
            except Exception:
                with self.cv:self.errors+=1
                continue
            with self.cv:
                if self.closed:return
                self.ready=(seq,data,ms,fmt)
                self.encoded+=1
                self.cv.notify_all()
    def get(self,seq):
        with self.cv:
            if not self.closed and self.ready and self.ready[0]==seq:
                return self.ready[1:]
        return None
    def stats(self):
        with self.cv:return dict(submitted=self.submitted,dropped=self.dropped,encoded=self.encoded,errors=self.errors,ready_seq=self.ready[0] if self.ready else None)
    def stop(self):
        with self.cv:
            self.closed=True;self.pending=None;self.ready=None;self.cv.notify_all()
        self.thread.join(timeout=2)
