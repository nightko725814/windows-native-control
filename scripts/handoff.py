from dataclasses import dataclass
def identity(w):
    return (w.hwnd,w.pid,w.tid,w.exe.casefold(),w.kind)

@dataclass
class Handoff:
    target:tuple
    checkpoint:str
    region:tuple|None=None
    phase:str="yielded"
    fresh_seq:int|None=None
    def bind(self,window,seq):
        if self.phase!="yielded" or identity(window)!=self.target:
            raise ValueError("different target or handoff not yielded")
        self.phase="reconciling";self.fresh_seq=seq
    def acknowledge(self,seq,current_seq,summary):
        if self.phase!="reconciling" or seq!=self.fresh_seq or current_seq!=seq or not summary.strip():
            raise ValueError("fresh post-handoff state must be reconciled")
        self.phase="ready"
    def refresh(self,seq):
        if self.phase=="reconciling":self.fresh_seq=seq
