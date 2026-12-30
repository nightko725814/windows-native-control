"""Read back an exact focused non-password UIA Edit. No automatic submission."""
import json, os, subprocess, time
from pathlib import Path
import wincontrol as wc

def read_value(control, automation_id):
    if not automation_id or len(automation_id)>200:raise ValueError('exact AutomationId required')
    control.guard()
    cmd=[str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'),
         '-NoProfile','-NonInteractive','-File',str(Path(__file__).with_name('focused_value.ps1')),
         '-WindowHandle',str(control.h),'-ProcessId',str(control.w.pid),
         '-NamePart',control.anchor,'-AutomationId',automation_id]
    try:
        raw=subprocess.check_output(cmd,stderr=subprocess.PIPE,timeout=5,creationflags=subprocess.CREATE_NO_WINDOW)
        value=json.loads(raw.decode('utf-8-sig'))['value']
    except (subprocess.SubprocessError,ValueError,KeyError,UnicodeError) as e:
        raise wc.Stop('Unable to verify exact focused field; do not commit') from e
    control.guard()
    if not isinstance(value,str):raise wc.Stop('Unexpected field value')
    return value

def replace_verified(control, automation_id, text, *, batch=2, delay=.03, settle=.6, read=read_value):
    if not isinstance(text,str) or any(ord(x)<32 for x in text):raise ValueError('single line of text only')
    # Verify identity/focus before replacing; do NOT expose the previous value.
    read(control,automation_id)
    control.hotkey('ctrl','a')
    control.type_text(text,batch=batch,delay=delay)
    control.wait(settle)
    if read(control,automation_id)!=text:
        raise wc.Stop('Field read-back mismatch; leave unsubmitted, reobserve before retry')
    return True
