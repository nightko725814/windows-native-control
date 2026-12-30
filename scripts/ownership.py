"""Cooperative exclusive cross-process desktop controller lease, released on process death."""
import os,msvcrt
from pathlib import Path
class Ownership:
    def __init__(self,path=None):
        self.path=Path(path or Path(os.environ.get("LOCALAPPDATA",Path.home()))/"NativeControl"/"desktop-owner.lock")
        self.f=None
    def acquire(self):
        if self.f:raise ValueError("lease already owned")
        self.path.parent.mkdir(parents=True,exist_ok=True)
        f=self.path.open("a+b")
        try:
            if f.seek(0,2)==0:f.write(b"0");f.flush()
            f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            f.close();return False
        self.f=f;return True
    def close(self):
        if self.f:
            f=self.f;self.f=None
            try:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            finally:f.close()
