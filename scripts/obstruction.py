"""Read-only classification of foreground capture obstruction; never permits input."""
import ctypes as C
from ctypes import wintypes as W
from collections import Counter
import wincontrol as wc
get_owner=wc.api(wc.u,'GetWindow',W.HWND,W.HWND,C.c_uint)

def relation(root,target,pid,query_pid,owner):
    if root==target:return 'target'
    if not root:return 'unresolved'
    if query_pid(root)!=pid:return 'foreign'
    visited=set(); h=root
    for _ in range(12):
        if h==target:return 'owned_popup'
        if not h or h in visited or query_pid(h)!=pid:break
        visited.add(h);h=owner(h)
    return 'same_process_other_window'

def probe_obstruction(target,region=None):
    if wc.front()!=target.hwnd:return {'status':'target_not_foreground','capture_allowed':False}
    if wc.info(target.hwnd)!=(target.pid,target.tid) or wc.cls(target.hwnd)!=target.kind or wc.title(target.hwnd)!=target.title:
        return {'status':'target_changed','capture_allowed':False}
    X,Y,Wd,Hd,initial_dpi=wc.geom(target.hwnd)
    x,y,w,h=tuple(region or (0,0,Wd,Hd))
    if not (x>=0 and y>=0 and w>0 and h>0 and x+w<=Wd and y+h<=Hd):return {'status':'region_invalid','capture_allowed':False}
    owners=Counter();owned=[]
    for i in (0,w//2,w-1):
        for j in (0,h//2,h-1):
            rt=wc.ancestor(wc.at(W.POINT(X+x+i,Y+y+j)),2)
            rel=relation(rt,target.hwnd,target.pid,lambda handle:wc.info(handle)[0],lambda handle:get_owner(handle,4))
            owners[rel]+=1
            if rel=='owned_popup' and rt not in owned:owned.append(rt)
    gui=wc.GUI();gui.cbSize=C.sizeof(gui);menu_mode=bool(wc.gui(target.tid,C.byref(gui)) and gui.flags&28)
    if wc.front()!=target.hwnd or wc.geom(target.hwnd)!=(X,Y,Wd,Hd,initial_dpi):
        return {'status':'state_changed','capture_allowed':False}
    # Only counters; no foreign window identities, contents, or input. An owned dialog is
    # diagnostic evidence, NOT authorization to act on it; original per-point guards remain.
    return {'status':'diagnosed','samples':dict(owners),'owned_popup_count':len(owned),'menu_mode':menu_mode,'capture_allowed':False,
            'next':'If owned popup/menu, inspect or dismiss intentionally via a separately verified target; if foreign/other, yield and reobserve. Never bypass hit or foreground guards.'}
