"""Explicitly opted-in local task checkpoint; no images, keystrokes, or typed payloads."""
import json,os,time,re
from pathlib import Path
from secrets import token_hex
from threading import RLock

from ownership import Ownership
LIVE=frozenset(("active","yielded","reconciling"))
FINAL=frozenset(("completed","cancelled","blocked","needs_review","abandoned"))
def current(record,now=None):
    # Legacy records lack a close-out decision: never infer a fresh grant from one.
    return (record.get("schema")==2 and record["expires"]>(time.time() if now is None else now)
            and record["state"] in LIVE)

class Journal:
    def __init__(self,directory=None):
        self.dir=Path(directory or Path(os.environ.get("LOCALAPPDATA",Path.home()))/"NativeControl"/"tasks")
        self.lock=RLock()
    def path(self,task_id):
        if not isinstance(task_id,str) or not re.fullmatch(r"[a-f0-9]{32}",task_id):raise ValueError("invalid task id")
        return self.dir/(task_id+".json")
    def read(self,task_id):
        with self.lock:return json.loads(self.path(task_id).read_text(encoding="utf8"))
    def _write(self,r):
        self.dir.mkdir(parents=True,exist_ok=True)
        path=self.path(r["id"]);tmp=path.with_suffix("."+token_hex(4)+".tmp")
        with tmp.open("w",encoding="utf8") as f:
            json.dump(r,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        return r
    def begin(self,goal,auto_handback=False,recover=False,minutes=60):
        if not isinstance(goal,str) or not goal.strip() or not 1<=len(goal)<=500 or not 1<=minutes<=120:raise ValueError("bounded task goal and duration")
        now=time.time()
        with self.lock:return self._write({"schema":2,"id":token_hex(16),"goal":goal,"state":"active","created":now,"updated":now,"expires":now+minutes*60,"auto_handback":bool(auto_handback),"recover":bool(recover),"target":None,"region":None,"checkpoint":"","uncertain_action":False})
    def change(self,task_id,*,expected=None,**values):
        # Serialize read-modify-replace across supervisor and independent clients.
        # A contention error cannot grant an input, erase cancellation or unpark twice.
        with self.lock:
            mutex=Ownership(self.path(task_id).with_suffix(".guard"))
            if not mutex.acquire():raise ValueError("checkpoint busy")
            try:return self._change(task_id,expected,values)
            finally:mutex.close()
    def _change(self,task_id,expected,values):
        with self.lock:
            r=self.read(task_id)
            if r.get("schema")!=2 or r["state"] in FINAL:raise ValueError("legacy or terminal task")
            if expected is not None and r["state"]!=expected:raise ValueError("task state changed")
            dest=values.get("state",r["state"])
            if dest not in LIVE|FINAL|{"parked"}:raise ValueError("invalid task state")
            if dest not in FINAL:
                if r["expires"]<=time.time():raise ValueError("expired task")
                if r["state"]=="parked" and (expected!="parked" or dest!="yielded"):
                    raise ValueError("parked task needs exact fresh resumption")
            allowed={"human_contribution","state","target","region","checkpoint","uncertain_action","last_action_kind"}
            if set(values)-allowed:raise ValueError("unknown checkpoint field")
            if "checkpoint" in values:values["checkpoint"]=str(values["checkpoint"])[:1000]
            if "human_contribution" in values:
                # Accumulated provenance can never be reset to erase human steps.
                order=("none_reported","unknown","human_steps")
                values["human_contribution"]=max(r.get("human_contribution",order[0]),
                    values["human_contribution"],key=order.index)
            if dest in FINAL:values.update(recover=False,auto_handback=False)
            r.update(values);r["updated"]=time.time()
            return self._write(r)
    def eligible(self,task_id,target,now=None):
        r=self.read(task_id);now=time.time() if now is None else now
        return bool(r["recover"] and current(r,now) and r["target"] and list(target)==r["target"])
