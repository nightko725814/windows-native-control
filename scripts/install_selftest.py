"""Local, non-invasive compatibility check. Live input requires explicit Start in a disposable fixture."""
import argparse, ctypes as C, hashlib, json, os, platform, sys, time
from pathlib import Path
from ctypes import wintypes as W

def display_inventory():
    u=C.WinDLL("user32",use_last_error=True)
    class MI(C.Structure):
        _fields_=[("cbSize",W.DWORD),("rcMonitor",W.RECT),("rcWork",W.RECT),("dwFlags",W.DWORD)]
    callback=C.WINFUNCTYPE(W.BOOL,W.HANDLE,W.HDC,C.POINTER(W.RECT),W.LPARAM)
    out=[]
    @callback
    def collect(h,dc,r,data):
        m=MI();m.cbSize=C.sizeof(m)
        if not u.GetMonitorInfoW(h,C.byref(m)):return True
        rect=lambda x:[x.left,x.top,x.right,x.bottom]
        x,y=C.c_uint(),C.c_uint()
        dp=None
        try:
            sh=C.WinDLL("shcore",use_last_error=True)
            fn=sh.GetDpiForMonitor;fn.argtypes=[W.HANDLE,C.c_int,C.POINTER(C.c_uint),C.POINTER(C.c_uint)];fn.restype=C.c_long
            if fn(h,0,C.byref(x),C.byref(y))==0:dp=[x.value,y.value]
        except OSError:pass
        out.append({"bounds":rect(m.rcMonitor),"work":rect(m.rcWork),"primary":bool(m.dwFlags&1),"reported_dpi":dp})
        return True
    u.GetMonitorInfoW.argtypes=[W.HANDLE,C.POINTER(MI)]
    u.EnumDisplayMonitors.argtypes=[W.HDC,C.POINTER(W.RECT),callback,W.LPARAM]
    if not u.EnumDisplayMonitors(None,None,collect,0):raise OSError("monitor enumeration failed")
    return sorted(out,key=lambda d:d["bounds"])

def preflight():
    result={"status":"blocked","live_verified":False,"checks":{}}
    checks=result["checks"]
    checks["windows"]=sys.platform=="win32"
    checks["python_64bit"]=C.sizeof(C.c_void_p)==8
    checks["python_version"]=list(sys.version_info[:3])
    if not checks["windows"]:return result
    try:
        # Import native controller first so process DPI context is set before any windows exist.
        import wincontrol as wc
        import tkinter
        from PIL import Image
        import numpy
        checks["native_api_and_dpi_context"]=True
        checks["dependencies"]=True
        result["windows_version"]=platform.win32_ver()[1:3]
        result["displays"]=display_inventory()
        checks["monitor_enumeration"]=bool(result["displays"])
        identity={"host":platform.node(),"windows":result["windows_version"],"python":checks["python_version"],"displays":result["displays"],"core":hashlib.sha256(Path(__file__).with_name("wincontrol.py").read_bytes()).hexdigest(),"selftest":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        result["fingerprint"]=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
        result["status"]="ready_for_live_test" if checks["python_64bit"] and checks["monitor_enumeration"] else "blocked"
    except Exception as exc:
        checks["native_or_dependency_error"]=f"{type(exc).__name__}: {exc}"
    return result

def live(result,monitor_index=None):
    import tkinter as tk
    import wincontrol as wc
    root=tk.Tk()
    token="Native Control compatibility test "+str(os.getpid())
    root.title(token);root.geometry("520x310")
    monitor_note=f"Monitor {monitor_index+1} of {len(result['displays'])}: {result['displays'][monitor_index]['bounds']}" if monitor_index is not None else "Current monitor"
    msg=tk.Label(root,text="Only this test window will receive input.\n"+monitor_note+"\nMove this window to that display, press Start and release the mouse.\nCancel or close to stop. No settings are changed.",justify="left")
    msg.pack(padx=14,pady=12)
    entry=tk.Entry(root,width=35);entry.pack(pady=7)
    target=tk.Button(root,text="Test click target",state="normal");target.pack(pady=6)
    start=tk.Button(root,text="Start test");start.pack(pady=7)
    cancel=tk.Button(root,text="Cancel / close",command=root.destroy);cancel.pack(pady=4)
    clicks=[]
    target.configure(command=lambda:clicks.append(1))
    expected="Native test 中文 123"
    report={"click_verified":False,"unicode_verified":False,"foreground_verified":False,"outside_target_blocked":False}
    c=None
    def point(widget,ctrl):
        root.update_idletasks()
        return widget.winfo_rootx()-ctrl.box[0]+widget.winfo_width()//2,widget.winfo_rooty()-ctrl.box[1]+widget.winfo_height()//2
    def start_test():
        start.configure(state="disabled")
        root.after(250,run_test)
    def run_test():
        nonlocal c
        try:
            w=wc.unique(Path(sys.executable).name,token,pid=os.getpid())
            if wc.front()!=w.hwnd:raise wc.Stop("Test window not foreground")
            c=wc.Control(w,timeout=15)
            report["foreground_verified"]=True
            report["actual_window_dpi"]=c.box[-1]
            report["actual_window_bounds"]=list(c.box[:4])
            X,Y,Wd,Hd=c.box[:4]
            def overlap(d):
                l,t,r,b=d["bounds"]
                return max(0,min(X+Wd,r)-max(X,l))*max(0,min(Y+Hd,b)-max(Y,t))
            actual=max(range(len(result["displays"])),key=lambda idx:overlap(result["displays"][idx]))
            report["monitor_index"]=actual
            if monitor_index is not None and actual!=monitor_index:raise wc.Stop("Wrong monitor; move the fixture and retry")
            if overlap(result["displays"][actual]) != Wd*Hd:raise wc.Stop("Test window crosses a monitor edge; move it fully inside")
            try:c.point(-1,-1)
            except wc.Stop:report["outside_target_blocked"]=True
            x,y=point(target,c);c.click(x,y)
            root.update()
            previous_pointer=wc.cursor()
            report["click_verified"]=len(clicks)==1
            if not report["click_verified"]:raise wc.Stop("Independent click event missing")
            x,y=point(entry,c)
            if wc.cursor()!=previous_pointer:raise wc.Stop("User moved pointer; stop")
            c.click(x,y);root.update()
            if root.focus_get()!=entry:raise wc.Stop("Entry not focused")
            c.type_text(expected)
            root.update()
            report["unicode_verified"]=entry.get()==expected
            if not report["unicode_verified"]:raise wc.Stop("Independent text readback differs")
            if all(report[k] for k in ("click_verified","unicode_verified","foreground_verified","outside_target_blocked")):
                result["status"]="passed";result["live_verified"]=True
        except Exception as ex:
            result["status"]="blocked";report["reason"]=f"{type(ex).__name__}: {ex}"
        finally:
            result["live_check"]=report
            msg.config(text="PASS: this monitor tested." if result["live_verified"] else "BLOCKED: no further actions. See report.")
            root.after(1300,root.destroy)
    start.configure(command=start_test)
    root.protocol("WM_DELETE_WINDOW",root.destroy)
    root.after(120000,root.destroy)
    root.mainloop()
    if not result["live_verified"] and result["status"]=="ready_for_live_test":result["status"]="not_verified"
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--live",action="store_true",help="show local test fixture; input starts only after user's Start")
    p.add_argument("--report",type=Path)
    p.add_argument("--monitor-index",type=int)
    p.add_argument("--verify-report",type=Path)
    a=p.parse_args()
    result=preflight()
    if a.verify_report:
        try:
            r=json.loads(a.verify_report.read_text(encoding="utf-8-sig"))
            valid=result["status"]=="ready_for_live_test" and r.get("status")=="passed" and r.get("fingerprint")==result.get("fingerprint") and set(r.get("verified_monitors",[]))==set(range(len(result["displays"])))
        except (OSError,ValueError,KeyError):valid=False
        result["status"]="verified" if valid else "recheck_required"
        result["live_verified"]=bool(valid)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if valid else 2
    if a.live and result["status"]=="ready_for_live_test":
        if a.monitor_index is not None and not 0<=a.monitor_index<len(result["displays"]):raise ValueError("Invalid monitor index")
        result=live(result,a.monitor_index)
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True)
        a.report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result["status"]==("passed" if a.live else "ready_for_live_test") else 2
if __name__=="__main__":sys.exit(main())
