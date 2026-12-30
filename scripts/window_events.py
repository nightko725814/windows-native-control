"""Scoped Windows accessibility event observer (no keyboard or mouse hooks).

WinEvent is a read-only trigger to reobserve; never treats an event as semantic success.
The callback stores only event code, HWND for allowed processes, and monotonic time.
For unrelated foreground changes it emits an out-of-scope marker without app identity.
"""
import ctypes as C, time
from ctypes import wintypes as W
from threading import Thread, Event, Condition
from collections import deque
import wincontrol as wc
FORE=0x0003
EVENTS={FORE:'foreground',0x8002:'show',0x8003:'hide',0x800A:'state',0x800B:'location'}
CB=C.WINFUNCTYPE(None,W.HANDLE,W.DWORD,W.HWND,W.LONG,W.LONG,W.DWORD,W.DWORD)
class WindowEvents:
    def __init__(self,pids,*,notify=None):
        self.pids=set(int(x) for x in pids)
        if not self.pids:raise ValueError('explicit allowed process scope required')
        self.events=deque(maxlen=128);self.cv=Condition();self.ready=Event();self.closed=Event()
        self.thread=None;self.tid=None;self.error=None;self.notify=notify
    def start(self):
        if self.thread:raise RuntimeError('already started')
        self.thread=Thread(target=self._loop,daemon=True);self.thread.start()
        if not self.ready.wait(3):raise RuntimeError('event observer startup timeout')
        if self.error:raise RuntimeError(self.error)
        return self
    def _loop(self):
        u=wc.u;k=wc.k
        msg=W.MSG();hooks=[]
        try:
            self.tid=wc.api(k,'GetCurrentThreadId',W.DWORD)()
            wc.api(u,'PeekMessageW',W.BOOL,C.POINTER(W.MSG),W.HWND,W.UINT,W.UINT,W.UINT)(C.byref(msg),None,0,0,0)
            @CB
            def callback(hook,event,hwnd,obj,child,tid,win_time):
                if self.closed.is_set():return
                try:
                    if not hwnd:return
                    p,_=wc.info(hwnd)
                    if p in self.pids:
                        # UI control state change is useful even for child objects;
                        # no values, text or key events are captured.
                        if event!=FORE and obj not in (0,-4):return
                        item={'event':EVENTS[event],'hwnd':int(hwnd),'at':time.monotonic()}
                    elif event==FORE:
                        item={'event':'foreground_outside_scope','hwnd':None,'at':time.monotonic()}
                    else:return
                    with self.cv:self.events.append(item);self.cv.notify_all()
                    if self.notify:self.notify()
                except Exception:pass
            self._callback=callback
            sethook=wc.api(u,'SetWinEventHook',W.HANDLE,W.DWORD,W.DWORD,W.HMODULE,CB,W.DWORD,W.DWORD,W.DWORD)
            for event in EVENTS:
                # Foreground hook global to detect leaving allowed scope, no identity captured outside.
                if event==FORE:
                    h=sethook(event,event,None,callback,0,0,0)
                    if not h:raise OSError(C.get_last_error(),'foreground event hook failed')
                    hooks.append(h)
                else:
                    for pid in self.pids:
                        h=sethook(event,event,None,callback,pid,0,0)
                        if not h:raise OSError(C.get_last_error(),'scoped event hook failed')
                        hooks.append(h)
            self.ready.set()
            getmsg=wc.api(u,'GetMessageW',W.BOOL,C.POINTER(W.MSG),W.HWND,W.UINT,W.UINT)
            translate=wc.api(u,'TranslateMessage',W.BOOL,C.POINTER(W.MSG))
            dispatch=wc.api(u,'DispatchMessageW',W.LPARAM,C.POINTER(W.MSG))
            while not self.closed.is_set():
                r=getmsg(C.byref(msg),None,0,0)
                if r<=0:break
                translate(C.byref(msg));dispatch(C.byref(msg))
        except Exception as ex:
            self.error=str(ex);self.ready.set()
        finally:
            unhook=wc.api(u,'UnhookWinEvent',W.BOOL,W.HANDLE)
            for h in hooks:unhook(h)
            self.closed.set()
            with self.cv:self.cv.notify_all()
    def next(self,after=0,timeout=3):
        end=time.monotonic()+timeout
        with self.cv:
            while True:
                for e in self.events:
                    if e['at']>after:return dict(e)
                if self.closed.is_set():return None
                left=end-time.monotonic()
                if left<=0:return None
                self.cv.wait(left)
    def stop(self):
        self.closed.set()
        if self.tid:wc.api(wc.u,'PostThreadMessageW',W.BOOL,W.DWORD,W.UINT,W.WPARAM,W.LPARAM)(self.tid,0x0012,0,0)
        if self.thread:self.thread.join(timeout=3)
