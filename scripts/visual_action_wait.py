"""Bounded retry of a visually changed unsubmitted decision, never replay input."""
import time

def wait_same_decision(action,was_attempted,stop_type,wait_seconds=0,clock=time.monotonic,sleep=time.sleep):
    if not 0<=wait_seconds<=1.5:raise ValueError("wait_match 0..1.5 seconds")
    deadline=clock()+wait_seconds
    while True:
        try:return action()
        except stop_type as exc:
            if was_attempted() or str(exc) not in ("Visible state changed; reobserve before acting","Target patch changed; reobserve before acting"):
                raise
            remaining=deadline-clock()
            if remaining<=0:raise
            sleep(min(.08,remaining))
