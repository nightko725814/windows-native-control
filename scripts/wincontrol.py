"""Bounded foreground Win32 input for an explicitly selected window. No hooks."""
import argparse, ctypes as C, json, math, os, time
from ctypes import wintypes as W
from pathlib import Path
from dataclasses import dataclass, asdict
if os.name!='nt':
    raise RuntimeError('Windows interactive desktop required')
u=C.WinDLL('user32',use_last_error=True)
k=C.WinDLL('kernel32',use_last_error=True)
H,D,I,P=W.HWND,W.DWORD,C.c_int,C.POINTER
def api(lib,name,result,*args):
    fn=getattr(lib,name); fn.restype=result; fn.argtypes=args
    return fn
def require(val):
    if not val: raise OSError(C.get_last_error(),'Win32 call failed')
    return val
api(u,'SetProcessDpiAwarenessContext',I,H)(-4)
if not api(u,'AreDpiAwarenessContextsEqual',I,H,H)(api(u,'GetThreadDpiAwarenessContext',H)(),-4):
    raise RuntimeError('Run in a fresh Python process with per-monitor DPI v2')
front=api(u,'GetForegroundWindow',H)
pidfn=api(u,'GetWindowThreadProcessId',D,H,P(D))
titlefn=api(u,'GetWindowTextW',I,H,W.LPWSTR,I)
classfn=api(u,'GetClassNameW',I,H,W.LPWSTR,I)
visible=api(u,'IsWindowVisible',I,H)
enabled=api(u,'IsWindowEnabled',I,H)
mini=api(u,'IsIconic',I,H)
sizefn=api(u,'GetClientRect',I,H,P(W.RECT))
origin=api(u,'ClientToScreen',I,H,P(W.POINT))
dpi=api(u,'GetDpiForWindow',I,H)
state=api(u,'GetAsyncKeyState',C.c_short,I)
at=api(u,'WindowFromPoint',H,W.POINT)
ancestor=api(u,'GetAncestor',H,H,I)
setcur=api(u,'SetCursorPos',I,I,I)
getcur=api(u,'GetCursorPos',I,P(W.POINT))
activate=api(u,'SetForegroundWindow',I,H)
op=api(k,'OpenProcess',H,D,I,D)
query=api(k,'QueryFullProcessImageNameW',I,H,D,W.LPWSTR,P(D))
close=api(k,'CloseHandle',I,H)
callback=C.WINFUNCTYPE(I,H,W.LPARAM)
enum=api(u,'EnumWindows',I,callback,W.LPARAM)
class GUI(C.Structure):
    _fields_=[('cbSize',D),('flags',D)]+[(a,H) for a in ('active','focus','capture','menu','move','caret')]+[('rc',W.RECT)]
gui=api(u,'GetGUIThreadInfo',I,D,P(GUI))
class KEY(C.Structure):
    _fields_=[('vk',W.WORD),('sc',W.WORD),('flags',D),('time',D),('extra',C.c_size_t)]
class MOUSE(C.Structure):
    _fields_=[('dx',W.LONG),('dy',W.LONG),('data',D),('flags',D),('time',D),('extra',C.c_size_t)]
class PAYLOAD(C.Union):
    _fields_=[('key',KEY),('mouse',MOUSE)]
class INPUT(C.Structure):
    _fields_=[('kind',D),('data',PAYLOAD)]
send=api(u,'SendInput',D,D,P(INPUT),I)
def key(v,up=False,unicode=False):
    f=(2 if up else 0)|(4 if unicode else int(v in (*range(33,41),45,46)))
    return INPUT(1,PAYLOAD(key=KEY(0 if unicode else v,v if unicode else 0,f)))
def mouse(flag,value=0):
    return INPUT(0,PAYLOAD(mouse=MOUSE(0,0,value & 0xffffffff,flag)))
class Stop(RuntimeError): pass
def emit(events):
    n=len(events)
    if not n:return
    sent=send(n,(INPUT*n)(*events),C.sizeof(INPUT))
    if sent!=n:
        for item in reversed(events[:sent]):
            if item.kind==1 and not item.data.key.flags&2:
                item.data.key.flags|=2
                send(1,C.byref(item),C.sizeof(INPUT))
        raise Stop(f'Only {sent}/{n} events sent; inspect state, do not replay')
def info(h):
    pid=D();tid=pidfn(h,C.byref(pid))
    return pid.value,tid
def title(h):
    b=C.create_unicode_buffer(4096);titlefn(h,b,len(b));return b.value
def cls(h):
    b=C.create_unicode_buffer(256);classfn(h,b,len(b));return b.value
def exe(pid):
    ph=op(0x1000,0,pid)
    if not ph:return ''
    try:
        b=C.create_unicode_buffer(32768);n=D(len(b))
        return Path(b.value).name if query(ph,0,b,C.byref(n)) else ''
    finally:close(ph)
def geom(h):
    p=W.POINT();r=W.RECT()
    require(sizefn(h,C.byref(r)));require(origin(h,C.byref(p)))
    return p.x,p.y,r.right,r.bottom,dpi(h)
@dataclass(frozen=True)
class Window:
    hwnd:int
    pid:int
    tid:int
    exe:str
    title:str
    kind:str
def windows(app,contains=''):
    results=[]
    @callback
    def visit(h,_):
        if visible(h):
            pid,tid=info(h)
            if exe(pid).casefold()==app.casefold():
                name=title(h)
                if name and contains.casefold() in name.casefold():
                    results.append(Window(h,pid,tid,app,name,cls(h)))
        return 1
    require(enum(visit,0))
    return results
def unique(app,contains='',*,hwnd=None,pid=None):
    hits=[w for w in windows(app,contains) if (hwnd is None or w.hwnd==hwnd) and (pid is None or w.pid==pid)]
    if len(hits)!=1:raise Stop(f'Expected exactly one target; found {len(hits)}')
    return hits[0]
VK={'ctrl':17,'shift':16,'alt':18,'enter':13,'tab':9,'space':32,'backspace':8,'delete':46,
    'left':37,'up':38,'right':39,'down':40,'home':36,'end':35,'pgup':33,'pgdn':34}
VK.update({f'f{i}':111+i for i in range(1,13)})
VK.update({s.lower():ord(s) for s in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'})
def cursor():
    p=W.POINT();require(getcur(C.byref(p)));return p.x,p.y
class Control:
    def __init__(self,w,*,focus=False,anchor=None,timeout=60):
        self.w=w;self.h=w.hwnd;self.anchor=anchor or w.title
        if not 0<timeout<=600:raise ValueError('timeout 0..600s')
        self.end=time.monotonic()+timeout
        self.cancelled=False
        if not self.anchor or self.anchor not in w.title or title(self.h)!=w.title or info(self.h)!=(w.pid,w.tid) or cls(self.h)!=w.kind or exe(w.pid).lower()!=w.exe.lower():
            raise Stop('Stale or mismatched window')
        if focus and front()!=self.h:
            if state(27)&0x8000:raise Stop('Esc')
            activate(self.h);time.sleep(.18)
            if front()!=self.h and len([v for v in windows(w.exe) if v.pid==w.pid])==1:
                # Only opt-in, single-window process. Check HWND again before input.
                import subprocess
                ps=str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe')
                cmd=f'$null=(New-Object -ComObject WScript.Shell).AppActivate([int]{int(w.pid)})'
                subprocess.run([ps,'-NoProfile','-NonInteractive','-Command',cmd],timeout=4,
                               check=True,creationflags=subprocess.CREATE_NO_WINDOW)
                time.sleep(.2)
        self.box=geom(self.h);self.guard()
    def guard(self):
        if self.cancelled:raise Stop('Already stopped; inspect and rebind')
        try:self._check()
        except (Stop,OSError):
            self.cancelled=True
            raise
    def _check(self):
        if time.monotonic()>=self.end:raise Stop('Deadline')
        if state(27)&0x8000:raise Stop('Esc')
        if front()!=self.h or info(self.h)!=(self.w.pid,self.w.tid):raise Stop('Lost foreground')
        if not enabled(self.h) or not visible(self.h) or mini(self.h) or self.anchor not in title(self.h):
            raise Stop('Modal, hidden or changed document')
        if geom(self.h)!=self.box:raise Stop('Geometry or DPI changed; recalibrate')
        if any(state(v)&0x8000 for v in (16,17,18,91,92)):raise Stop('Modifier held')
    def wait(self,secs):
        until=time.monotonic()+secs
        while True:
            self.guard();dt=until-time.monotonic()
            if dt<=0:return
            time.sleep(min(.012,dt))
    def point(self,x,y):
        X,Y,w,h,_=self.box
        x,y=round(x),round(y)
        if not(0<=x<w and 0<=y<h):raise Stop('Outside client')
        return X+x,Y+y
    def hit(self,p):
        if ancestor(at(W.POINT(*p)),2)!=self.h:raise Stop('Point obscured')
    def move(self,x,y):
        p=self.point(x,y);self.guard();self.hit(p);require(setcur(*p))
        if cursor()!=p:raise Stop('Pointer displaced')
    def click(self,x,y,button='left'):
        down,up={'left':(2,4),'right':(8,16)}[button]
        if any(state(v)&0x8000 for v in (1,2,4)):raise Stop('Button held')
        self.move(x,y);self.wait(.037)
        p=self.point(x,y);self.hit(p)
        if cursor()!=p:raise Stop('Pointer moved')
        try:emit([mouse(down)])
        finally:emit([mouse(up)])
        time.sleep(.06)
    def wheel(self,x,y,steps):
        if not isinstance(steps,int) or not 1<=abs(steps)<=30:raise ValueError('steps')
        self.move(x,y);self.wait(.035)
        for _ in range(abs(steps)):
            self.guard();self.hit(self.point(x,y))
            if cursor()!=self.point(x,y):raise Stop('Pointer moved')
            emit([mouse(0x800,120 if steps>0 else -120)]);time.sleep(.04)
    def drag(self,points,*,step=4,delay=.004):
        pts=list(points)
        if not 2<=len(pts)<=10000 or not 1<=step<=32 or not .001<=delay<=.05:raise ValueError('path')
        for pt in pts:self.point(*pt)
        if any(state(v)&0x8000 for v in (1,2,4)):raise Stop('Button held')
        x,y=pts[0];self.move(x,y);self.wait(.04)
        prev=self.point(x,y);self.hit(prev)
        if cursor()!=prev:raise Stop('Pointer moved')
        try:
            emit([mouse(2)]);time.sleep(.016)
            for a,b in pts[1:]:
                count=max(1,math.ceil(math.hypot(a-x,b-y)/step))
                for i in range(1,count+1):
                    if cursor()!=prev:raise Stop('Pointer moved')
                    pos=x+(a-x)*i/count,y+(b-y)*i/count
                    self.move(*pos);prev=self.point(*pos);time.sleep(delay)
                x,y=a,b
        finally:emit([mouse(4)])
        time.sleep(.035)
    def hotkey(self,*keys):
        codes=[VK[s.lower()] for s in keys]
        if not 1<=len(codes)<=4 or len(set(codes))!=len(codes):raise ValueError('keys')
        self.guard()
        emit([key(v) for v in codes]+[key(v,True) for v in codes[::-1]])
        time.sleep(.08)
    def focused(self):
        g=GUI();g.cbSize=C.sizeof(g);require(gui(self.w.tid,C.byref(g)))
        if not g.focus or ancestor(g.focus,2)!=self.h:raise Stop('No focused child')
        return g.focus
    def type_text(self,text,*,batch=12,delay=.006,multiline=False,verify=None):
        """Send UTF-16, not clipboard. Explicit Enter opt-in."""
        text=text.replace('\r\n','\n').replace('\r','\n')
        if any(ord(ch)<32 and not (multiline and ch=='\n') for ch in text):raise ValueError('Control character')
        if not isinstance(batch,int) or not 1<=batch<=32 or not .002<=delay<=.5:raise ValueError('pacing')
        text.encode('utf-16-le')
        self.guard();dest=self.focused()
        # A Return can commit or change focus. Never batch text across it.
        start=0
        while start<len(text):
            stop=min(len(text),start+batch)
            pos=text.find(chr(10),start,stop)
            if pos>=0:stop=pos if pos>start else pos+1
            events=[]
            for ch in text[start:stop]:
                if ch=='\n':events.extend((key(13),key(13,True)));continue
                data=ch.encode('utf-16-le')
                for i in range(0,len(data),2):
                    v=int.from_bytes(data[i:i+2],'little')
                    events.extend((key(v,unicode=True),key(v,True,True)))
            self.guard()
            if self.focused()!=dest:raise Stop('Text focus changed')
            emit(events)
            self.wait(max(delay,.045) if text[start:stop]==chr(10) else delay)
            start=stop
        if verify is not None:
            self.until(verify,.9)
    def until(self,check,seconds=2):
        """Wait for a read-only postcondition. Never repeats an action."""
        stop=time.monotonic()+seconds
        while True:
            self.guard()
            if check():return
            if time.monotonic()>=stop:raise Stop('Postcondition failed; inspect before retry')
            self.wait(.03)
    def controls(self,limit=75):
        """UIA discovery. Screen rectangles -> client physical pixels."""
        import subprocess
        self.guard()
        cmd=[str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'),
            '-NoProfile','-NonInteractive','-File',str(Path(__file__).with_name('controls.ps1')),
            '-WindowHandle',str(self.h),'-ProcessId',str(self.w.pid),'-NamePart',self.anchor,'-Limit',str(limit)]
        data=subprocess.check_output(cmd,timeout=8,creationflags=subprocess.CREATE_NO_WINDOW)
        self.guard()
        items=json.loads(data.decode('utf-8-sig'))
        for item in items:
            x,y,w,h=item.pop('screen')
            item['client']=[x-self.box[0],y-self.box[1],w,h]
        return items
    def snapshot(self,path,region=None):
        from PIL import ImageGrab
        self.guard()
        x,y,w,h=region or (0,0,*self.box[2:4])
        if w<1 or h<1:raise ValueError('region')
        a,b=self.point(x,y);self.point(x+w-1,y+h-1)
        for dx in (0,w//2,w-1):
            for dy in (0,h//2,h-1):self.hit((a+dx,b+dy))
        im=ImageGrab.grab((a,b,a+w,b+h),all_screens=True)
        self.guard()
        with open(path,'xb') as f:im.save(f,'PNG')
    def find(self,template,region,threshold=.95):
        import cv2 as cv,numpy as np, tempfile
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'roi.png';self.snapshot(f,region)
            def read(p):return cv.imdecode(np.fromfile(p,dtype=np.uint8),cv.IMREAD_COLOR)
            a,t=read(f),read(template)
        if t is None or t.std((0,1)).max()<4:raise Stop('Template lacks detail')
        h,w=t.shape[:2]
        if h>a.shape[0] or w>a.shape[1] or not .85<=threshold<=1:raise ValueError('template or threshold')
        scores=cv.matchTemplate(a,t,cv.TM_CCOEFF_NORMED)
        _,score,_,(x,y)=cv.minMaxLoc(scores)
        scores[max(0,y-h//2):y+h//2+1,max(0,x-w//2):x+w//2+1]=-1
        if score<threshold or scores.max()>=threshold:raise Stop('Missing or ambiguous match')
        return region[0]+x+w//2,region[1]+y+h//2
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('app');p.add_argument('contains',nargs='?',default='')
    a=p.parse_args()
    print(json.dumps([asdict(w) for w in windows(a.app,a.contains)],ensure_ascii=False))
