"""Optional durable host wrapper for a user-authorized Codex task.
No desktop input, application launch, permission changes, or new model provider.
Only restart a *failed* departed child once after exact-window + quiet validation.
Use this explicitly for a chosen task; never run it as an autostart service.
"""
import argparse,os,subprocess,time,json,sys
from pathlib import Path
from task_journal import Journal,LIVE,FINAL
from idle_handback import IdleHandback,InputSample

def recovery_allowed(record,exit_code,attempt,now,child_alive=False):
    return bool(not child_alive and isinstance(exit_code,int) and exit_code!=0 and attempt==0 and record.get("recover") and record.get("auto_handback") and record.get("target") and record["state"] in LIVE and now<record["expires"])

def finish_departed(journal,task,exit_code):
    """A child exit is not a verified task outcome. Never reopen a terminal record."""
    r=journal.read(task)
    if r["state"] in FINAL or r["state"]=="parked":return r
    state="needs_review" if exit_code==0 or r.get("uncertain_action") else "blocked"
    if time.time()>=r["expires"]:state="abandoned"
    return journal.change(task,expected=r["state"],state=state)

def quiet_same_target(record,timeout=45):
    import wincontrol as wc
    from handoff import identity
    from input_activity import last_input_tick
    target=tuple(record["target"]);hwnd,pid,tid,exe,kind=target
    gate=IdleHandback(12,enabled=True,timeout_s=timeout)
    while True:
        try:exact=wc.front()==hwnd and identity(wc.unique(exe,hwnd=hwnd,pid=pid))==target
        except (wc.Stop,OSError):return False
        if not exact:return False
        state=gate.update(InputSample(time.monotonic(),wc.cursor(),last_input_tick(),exact,
          any(wc.state(v)&0x8000 for v in (1,2,4,16,17,18,91,92)),bool(wc.state(27)&0x8000)))
        if state=="eligible_to_reobserve":return True
        if state in ("cancelled","timed_out"):return False
        time.sleep(.2)

def no_other_controller():
    from ownership import Ownership
    lease=Ownership()
    if not lease.acquire():return False
    lease.close();return True

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--goal",required=True);ap.add_argument("--codex",required=True);ap.add_argument("--output",required=True);ap.add_argument("--minutes",type=int,default=40);ap.add_argument("--authorize-one-recovery",action="store_true")
    args=ap.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    code=Path(args.codex)
    if not code.is_file() or code.name.lower() not in ("codex.exe","codex.cmd"):raise ValueError("explicit installed Codex CLI required")
    if not no_other_controller():raise RuntimeError("Desktop already leased; no child started")
    j=Journal();record=j.begin(args.goal,True,args.authorize_one_recovery,args.minutes)
    started=time.time()
    (out/"task-stage.json").write_text(json.dumps({"status":"running","version":"V82-candidate","task_id":record["id"],"started_epoch":started}),encoding="utf8")
    (out/"task-id.txt").write_text(record["id"],encoding="utf8")
    def invoke(attempt):
        log_name="task-events.jsonl" if attempt==0 else "task-events-recovery.jsonl"
        error_name="task-stderr.txt" if attempt==0 else "task-stderr-recovery.txt"
        id=record["id"]
        if attempt==0:directive=f"First call native-realtime-control.attach_task({id!r}) and bind the user-authorized exact target."
        else:directive=f"Recover prior interrupted task {id}: call recover_task, wait handback_status for fresh reconciliation, then reconcile_handoff. Never replay or restart the app."
        prompt=f"{directive}\nUser goal: {record['goal']}\nUse only native-realtime-control, no other desktop tools, no shell, no starting/relaunching apps. Save verified progress with checkpoint_task; complete_task only for verified outcome. Explicit user cancel calls stop and never restart. For real human takeovers use handback_status(wait_seconds=18) while quiet monitor runs, then reconcile latest actual state and resume unfinished stage, never ask repeatedly for permission when task opt-in. Minor jitter is not takeover. Use observe_sequence for animation or moving UI, then the latest exact frame; low-risk visible animated nodes may use stable_lease=true, animated_lease=true, wait_match=1.2. For selected moving visual object prefer click_visual_target on one distinctive 24..160px rectangle with explicit low-risk authorization and stable context regions. Never click a predicted position. Use small authorized ROI on dense scenes when necessary, but keep sufficient context to distinguish similar controls. Do not use any animation or tracking permission on consequential account/file actions. Avoid redundant observe/observe_event calls; act on semantic evidence when clear. No blind repetitions, new frame after every action. If same target repeatedly rejects, use a different safe method or report blocker instead of dozens of loops. End within authorized task budget."
        argv=[str(code),"exec","--skip-git-repo-check","--ephemeral","--no-subagents","--no-read-memories","--disable","shell_tool","--json","-"]
        if code.suffix.lower()==".cmd":argv=[os.environ.get("COMSPEC","cmd.exe"),"/d","/c",*argv]
        with (out/log_name).open("wb") as log,(out/error_name).open("wb") as err:
            proc=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=log,stderr=err,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            proc.stdin.write(prompt.encode("utf8"));proc.stdin.close()
            # Never kill a hung controller or start overlapping one. Host can see child state.
            (out/"child.json").write_text(json.dumps({"pid":proc.pid,"attempt":attempt,"state":"running"}),encoding="utf8")
            log_path=out/log_name
            while proc.poll() is None:
                now=time.time();last=log_path.stat().st_mtime
                task=j.read(id)
                state="running" if now-last<90 else "stalled_no_restart_while_child_alive"
                if task["state"]=="cancelled":state="cancelled_waiting_for_child_exit"
                (out/"child.json").write_text(json.dumps({"pid":proc.pid,"attempt":attempt,"state":state,"last_log_age_s":round(now-last,1)}),encoding="utf8")
                time.sleep(2)
            return proc.returncode
    try:exit_code=invoke(0)
    except OSError:
        # A failed write/launch may leave a live child: never attempt a second launch.
        finish_departed(j,record["id"],0)
        raise
    r=j.read(record["id"])
    if r.get("schema")==2 and recovery_allowed(r,exit_code,0,time.time()) and quiet_same_target(r) and no_other_controller():
        original_target=r["target"]
        r=j.read(record["id"])
        if recovery_allowed(r,exit_code,0,time.time()) and r["target"]==original_target:
            try:exit_code=invoke(1)
            except OSError:
                finish_departed(j,record["id"],0)
                raise
    finish_departed(j,record["id"],exit_code)
    (out/"child.json").write_text(json.dumps({"state":"finished","exit":exit_code,"task":j.read(record["id"])["state"]}),encoding="utf8")
    (out/"task-stage.json").write_text(json.dumps({"status":"finished","version":"V82-candidate","task_id":record["id"],"exit_code":exit_code,"elapsed_s":time.time()-started,"journal_state":j.read(record["id"])["state"]}),encoding="utf8")
    return exit_code
if __name__=="__main__":sys.exit(main())
