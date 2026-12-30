"""Read only: session last-input tick, never record keys or raw input data."""
import ctypes as C
from ctypes import wintypes as W
class LASTINPUTINFO(C.Structure):
    _fields_=[('cbSize',W.UINT),('dwTime',W.DWORD)]
def last_input_tick():
    fn=C.WinDLL('user32',use_last_error=True).GetLastInputInfo
    fn.argtypes=[C.POINTER(LASTINPUTINFO)];fn.restype=W.BOOL
    li=LASTINPUTINFO(C.sizeof(LASTINPUTINFO),0)
    if not fn(C.byref(li)):raise OSError('Cannot read session input-activity timestamp')
    return int(li.dwTime)
