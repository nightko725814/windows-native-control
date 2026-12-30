"""Opt-in activation of one exact known HWND. No input injection or global grant."""
import ctypes as C, time
from ctypes import wintypes as W
import wincontrol as wc
def exact(w):
    return bool(wc.visible(w.hwnd) and wc.enabled(w.hwnd) and wc.info(w.hwnd)==(w.pid,w.tid) and wc.title(w.hwnd)==w.title and wc.cls(w.hwnd)==w.kind and wc.exe(w.pid).casefold()==w.exe.casefold())
def idle():
    return not any(wc.state(v)&0x8000 for v in (1,2,4,16,17,18,27,91,92))
def activate_scoped(w,timeout=1.0):
    if not 0<timeout<=2:raise ValueError('timeout 0..2')
    if not exact(w) or not idle():raise wc.Stop('Window unavailable or user input active')
    if wc.front()==w.hwnd and not wc.mini(w.hwnd):return {'status':'already_foreground'}
    pointer=wc.cursor(); origin=wc.front(); time.sleep(.10)
    if pointer!=wc.cursor() or origin!=wc.front() or not idle() or not exact(w):raise wc.Stop('Desktop changed during activation; yield')
    show=wc.api(wc.u,'ShowWindowAsync',W.BOOL,W.HWND,C.c_int)
    if wc.mini(w.hwnd):show(w.hwnd,9); time.sleep(.08)
    if not exact(w) or not idle():raise wc.Stop('Target state changed during restore')
    if wc.front()==w.hwnd:return {'status':'restored_foreground'}
    wc.activate(w.hwnd); time.sleep(.09)
    if wc.front()==w.hwnd and exact(w):return {'status':'activated_direct'}
    if wc.front()!=origin or pointer!=wc.cursor() or not idle() or not exact(w):raise wc.Stop('Desktop changed; not attaching')
    current=wc.api(wc.k,'GetCurrentThreadId',W.DWORD)()
    foreground_tid=wc.info(origin)[1] if origin else 0
    if not foreground_tid or not w.tid:raise wc.Stop('No valid foreground/target thread')
    msg=W.MSG();peek=wc.api(wc.u,'PeekMessageW',W.BOOL,C.POINTER(W.MSG),W.HWND,W.UINT,W.UINT,W.UINT);peek(C.byref(msg),0,0,0,0)
    attach=wc.api(wc.u,'AttachThreadInput',W.BOOL,W.DWORD,W.DWORD,W.BOOL)
    bring=wc.api(wc.u,'BringWindowToTop',W.BOOL,W.HWND)
    attached=[]
    try:
        for tid in dict.fromkeys([foreground_tid,w.tid]):
            if tid!=current:
                if attach(current,tid,True):attached.append(tid)
        if not attached:raise wc.Stop('Windows declined thread cooperation; no input')
        if not exact(w) or not idle() or wc.cursor()!=pointer or wc.front() not in (origin,w.hwnd):raise wc.Stop('Input/window changed; yield')
        wc.activate(w.hwnd); bring(w.hwnd)
    finally:
        for tid in reversed(attached):attach(current,tid,False)
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if not exact(w) or not idle() or wc.cursor()!=pointer:raise wc.Stop('Window or user input changed')
        if wc.front()==w.hwnd and not wc.mini(w.hwnd):return {'status':'activated_cooperative'}
        if wc.front()!=origin:raise wc.Stop('Different window became foreground')
        time.sleep(.04)
    raise wc.Stop('Windows declined foreground switch; leave input untouched')

if __name__=='__main__':
    import argparse,json
    parser=argparse.ArgumentParser();parser.add_argument('exe');parser.add_argument('hwnd',type=int);parser.add_argument('pid',type=int);parser.add_argument('--title',required=True);a=parser.parse_args()
    try:
        target=wc.unique(a.exe,a.title,hwnd=a.hwnd,pid=a.pid)
        if target.title!=a.title:raise wc.Stop('Window title changed before activation')
        print(json.dumps(activate_scoped(target)))
    except (wc.Stop,OSError) as e: print(json.dumps({'status':'blocked','reason':str(e)}))
