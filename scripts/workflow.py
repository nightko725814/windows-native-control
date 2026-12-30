"""Bounded one-stage action contract. No blind retries, no implicit input."""
from dataclasses import dataclass
import time
from typing import Callable

@dataclass(frozen=True)
class StepResult:
    name:str
    status:str
    phase:str
    elapsed_s:float
    detail:str=''

def execute_step(name:str, precondition:Callable[[],bool], action:Callable[[],None],
                 verify:Callable[[],bool], *, timeout:float=3, poll:float=.15,
                 cancelled:Callable[[],bool]=lambda:False)->StepResult:
    if not 0<timeout<=120 or not .02<=poll<=2:raise ValueError('bounded timeout/poll')
    start=time.monotonic()
    def result(status,phase,detail=''):
        return StepResult(name,status,phase,round(time.monotonic()-start,3),detail)
    if cancelled():return result('blocked','precondition','cancelled')
    try:
        if not precondition():return result('blocked','precondition','not satisfied')
    except Exception as ex:return result('blocked','precondition',type(ex).__name__)
    if cancelled():return result('blocked','precondition','cancelled')
    # Exactly once. On exception, mutation may have partially happened.
    try:action()
    except Exception as ex:return result('uncertain','action',type(ex).__name__)
    end=time.monotonic()+timeout
    while True:
        if cancelled():return result('uncertain','verification','cancelled after action; inspect')
        try:
            if verify():return result('verified','verification')
        except Exception as ex:return result('uncertain','verification',type(ex).__name__)
        remaining=end-time.monotonic()
        if remaining<=0:return result('uncertain','verification','postcondition not observed; never blind retry')
        time.sleep(min(poll,remaining))

@dataclass(frozen=True)
class Stage:
    name:str
    precondition:Callable[[],bool]
    action:Callable[[],None]
    verify:Callable[[],bool]
    timeout:float=3

def execute_plan(stages,*,deadline_s:float=60,cancelled:Callable[[],bool]=lambda:False):
    """Run a finite submitted sequence with per-stage semantic verification and no implicit retry.
    Callbacks must be bounded and use exact authorized windows; stop on uncertainty. This
    reduces model round trips for stable repeat workflows, not unknown screen exploration.
    """
    if not 0<deadline_s<=300:raise ValueError('deadline 0..300s')
    if not isinstance(stages,(tuple,list)) or not 1<=len(stages)<=100:raise ValueError('1..100 declared stages')
    end=time.monotonic()+deadline_s;results=[]
    for stage in stages:
        if not isinstance(stage,Stage):raise ValueError('Stage required')
        remaining=end-time.monotonic()
        if remaining<=0 or cancelled():
            results.append(StepResult(stage.name,'blocked','precondition',0,'plan deadline/cancelled'));break
        r=execute_step(stage.name,stage.precondition,stage.action,stage.verify,timeout=min(stage.timeout,remaining),cancelled=lambda:cancelled() or time.monotonic()>=end)
        results.append(r)
        if r.status!='verified':break
    return results
