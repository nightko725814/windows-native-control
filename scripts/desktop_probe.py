"""Read-only exact-image process/window inventory. Never activates a window."""
import argparse, ctypes as C, json, os, time
from ctypes import wintypes as W
import wincontrol as wc

class PROCESSENTRY32W(C.Structure):
    _fields_ = [('dwSize',W.DWORD),('cntUsage',W.DWORD),('th32ProcessID',W.DWORD),
                ('th32DefaultHeapID',C.c_size_t),('th32ModuleID',W.DWORD),
                ('cntThreads',W.DWORD),('th32ParentProcessID',W.DWORD),
                ('pcPriClassBase',W.LONG),('dwFlags',W.DWORD),('szExeFile',W.WCHAR*260)]

def process_ids(exe):
    if not exe or os.path.basename(exe) != exe or not exe.lower().endswith('.exe'):
        raise ValueError('Supply an exact executable basename ending .exe')
    snap = wc.api(wc.k,'CreateToolhelp32Snapshot',W.HANDLE,W.DWORD,W.DWORD)(2,0)
    if not snap or snap==C.c_void_p(-1).value: raise OSError(C.get_last_error(),'process snapshot failed')
    first = wc.api(wc.k,'Process32FirstW',W.BOOL,W.HANDLE,C.POINTER(PROCESSENTRY32W))
    nxt = wc.api(wc.k,'Process32NextW',W.BOOL,W.HANDLE,C.POINTER(PROCESSENTRY32W))
    e=PROCESSENTRY32W(); e.dwSize=C.sizeof(e); found=set()
    try:
        if not first(snap,C.byref(e)): raise OSError(C.get_last_error(),'process enumeration failed')
        while True:
            if e.szExeFile.casefold()==exe.casefold(): found.add(int(e.th32ProcessID))
            if not nxt(snap,C.byref(e)):
                if C.get_last_error()!=18: raise OSError(C.get_last_error(),'process enumeration interrupted')
                break
    finally: wc.close(snap)
    return sorted(found)

def classify(pids, windows):
    if not pids:return 'not_running'
    available=[x for x in windows if x['visible'] and (x['minimized'] or (x['geometry'] is not None and x['geometry'][2]>0 and x['geometry'][3]>0))]
    if any(x['foreground'] and not x['minimized'] and x['enabled'] for x in available):return 'foreground'
    if not available:return 'running_no_visible_window'
    if len(available)>1:return 'multiple_visible_windows'
    if available[0]['minimized']:return 'minimized'
    if not available[0]['enabled']:return 'window_disabled_or_modal'
    return 'background'

def probe(exe, contains=''):
    pids=process_ids(exe); rows=[]; fg=wc.front(); wanted=set(pids)
    @wc.callback
    def visit(h,_):
        pid,tid=wc.info(h)
        if pid not in wanted:return 1
        title=wc.title(h)
        if contains.casefold() not in title.casefold() or not title:return 1
        only=None
        try: only=list(wc.geom(h))
        except OSError:pass
        rows.append({'hwnd':h,'pid':pid,'tid':tid,'exe':exe,'title':title,'class':wc.cls(h),
                     'visible':bool(wc.visible(h)),'enabled':bool(wc.enabled(h)),'minimized':bool(wc.mini(h)),
                     'foreground':fg==h,'geometry':only})
        return 1
    wc.require(wc.enum(visit,0))
    return {'exe':exe,'pids':pids,'windows':rows,'state':classify(pids,rows),
            'note':'No visible matching window is not evidence of logout. Inspect tray or startup state; reobserve before input.'}

def wait_for_candidate(exe, contains='', seconds=12):
    if not 0<seconds<=60:raise ValueError('seconds 0..60')
    deadline=time.monotonic()+seconds
    while True:
        if wc.state(27)&0x8000:raise wc.Stop('Esc')
        data=probe(exe,contains)
        if data['state'] in ('foreground','background','minimized','multiple_visible_windows','window_disabled_or_modal'):return data
        if time.monotonic()>=deadline:return data
        time.sleep(.35)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('exe');a.add_argument('--contains',default='');a.add_argument('--wait',type=float,default=0)
    x=a.parse_args();print(json.dumps(wait_for_candidate(x.exe,x.contains,x.wait) if x.wait else probe(x.exe,x.contains),ensure_ascii=False))
