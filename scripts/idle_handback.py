"""Opt-in idle handback policy candidate. Pure state machine; no input or window activation."""
from dataclasses import dataclass

@dataclass(frozen=True)
class InputSample:
    at:float
    pointer:tuple[int,int]
    last_input_tick:int
    exact_foreground:bool
    button_or_modifier_held:bool=False
    cancelled:bool=False

class IdleHandback:
    """Only returns permission to observe again; never permission to replay an action."""
    def __init__(self, quiet_s=12.0,*,enabled=False,timeout_s=120.0):
        if not 10<=quiet_s<=60 or not quiet_s<timeout_s<=300:raise ValueError("bounded wait")
        self.quiet_s=quiet_s;self.enabled=enabled;self.timeout_s=timeout_s
        self.started=None;self.since=None;self.prev=None;self.terminal=None
    def update(self,s:InputSample):
        if self.terminal:return self.terminal
        if not self.enabled:return "explicit_handback_required"
        if s.cancelled:
            self.terminal="cancelled";return self.terminal
        if self.started is None:self.started=s.at
        if s.at<self.started or (self.prev and s.at<self.prev.at):raise ValueError("monotonic samples required")
        if s.at-self.started>=self.timeout_s:
            self.terminal="timed_out";return self.terminal
        changed=self.prev is None or s.at-self.prev.at>1.0 or s.pointer!=self.prev.pointer or s.last_input_tick!=self.prev.last_input_tick
        if changed or not s.exact_foreground or s.button_or_modifier_held or (self.prev and not self.prev.exact_foreground): self.since=None
        if s.exact_foreground and not s.button_or_modifier_held:
            if self.since is None:self.since=s.at
        self.prev=s
        if s.exact_foreground and not s.button_or_modifier_held and self.since is not None and s.at-self.since>=self.quiet_s:
            return "eligible_to_reobserve"
        return "yielded"
