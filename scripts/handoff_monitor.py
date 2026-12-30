"""Background human-input quiet timer. Observation eligibility is not input authorization."""
from threading import Event,Thread,Lock
import time
from idle_handback import IdleHandback,InputSample

class Monitor:
    def __init__(self,sample,quiet=12,timeout=120,interval=.2):
        self.sample=sample;self.gate=IdleHandback(quiet,enabled=True,timeout_s=timeout)
        self.interval=interval;self.end=Event();self.lock=Lock();self.value="yielded"
        self.thread=Thread(target=self._run,daemon=True);self.thread.start()
    def _run(self):
        try:
            while not self.end.is_set():
                value=self.refresh()
                if value in ("cancelled","timed_out"):return
                # Keep sampling even when eligible; fresh user activity revokes eligibility.
                self.end.wait(self.interval)
        except Exception:
            with self.lock:self.value="monitor_error"
    def refresh(self):
        with self.lock:
            if self.value=="monitor_error":return self.value
            self.value=self.gate.update(self.sample())
            return self.value
    def snapshot(self):
        with self.lock:
            prev=self.gate.prev
            return {"quiet_since":self.gate.since,"last_input_tick":prev.last_input_tick if prev else None,
                    "sample_at":prev.at if prev else None}
    def status(self):
        with self.lock:return self.value
    def stop(self):
        self.end.set();self.thread.join(timeout=1)
