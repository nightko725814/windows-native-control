"""Local stdio MCP execution substrate for Codex; no model/API key required."""
from io import BytesIO
import json, os, subprocess, time, sys
from pathlib import Path
from typing import Literal
from threading import RLock
import atexit
import wincontrol as wc
from desktop_probe import probe, wait_for_candidate
from realtime import Stream,metadata
from visual_pipeline import LatestEncoder,encode_transport
from timeline_view import build_timeline
from visual_action_wait import wait_same_decision
from handoff import Handoff,identity
from handoff_monitor import Monitor
from task_journal import Journal,current,FINAL
from ownership import Ownership
from idle_handback import IdleHandback,InputSample
from input_activity import last_input_tick
from fastmcp import FastMCP
from fastmcp.utilities.types import Image
from mcp.types import TextContent

mcp=FastMCP('native-control-realtime')
session=None;handoff=None;lock=RLock()
journal=Journal();task_id=None;monitor=None
handoff_timing={}
def end():
    global session
    if session:session.stop();session=None
atexit.register(end)
def text_result(d):
    return [TextContent(type='text',text=json.dumps(d,ensure_ascii=False))]
def result_image(f,extra=None):
    encoder=getattr(session,'encoder',None)
    cached=encoder.get(f.seq) if isinstance(encoder,LatestEncoder) else None
    data,encode_ms,fmt=cached if cached is not None else encode_transport(f.image)
    d=metadata(f)
    d.update({'encoding_ms':round(encode_ms,2),'encoding_cache_hit':cached is not None,'image_bytes':len(data) if data is not None else 0,'image_format':fmt})
    d.update({'frame_age_ms':round((time.monotonic()-f.at)*1000,1),
              'coordinate_space':'client-relative; add region x,y to image pixel',
              'image_size':[f.image.width,f.image.height],
              'capture_scope':'bound visible foreground window only'})
    if extra:d.update(extra)
    if data is None:
        d.update({'image_omitted':True,'next':'Rebind a smaller authorized visible region for readable visual feedback; do not act from metadata alone.'})
        return text_result(d)
    session.pin(f)
    if handoff and handoff.phase=='reconciling':handoff.refresh(f.seq)
    return [*text_result(d),Image(data=data,format=fmt)]
def failure_evidence(result,after=0):
    """Recover observation only, never replay input or silently rebind."""
    try:return result_image(session.latest(after=after,timeout=.8),result)
    except (wc.Stop,OSError) as e:
        result['observation_error']=str(e)
        result['next']='rediscover exact target; rebind after foreground/identity checked'
        return text_result(result)
def task_change(**values):
    if task_id:return journal.change(task_id,**values)

def task_record():
    if task_id is None:return None
    r=journal.read(task_id)
    if not current(r):raise wc.Stop("Expired, parked, legacy or terminal task")
    return r

def record_intent(kind):
    if not task_id:return
    r=task_record()
    if (r["state"]!="active" or list(identity(session.c.w))!=r["target"]
            or list(session.region)!=r["region"]):
        raise wc.Stop("Task scope changed")
    task_change(expected="active",uncertain_action=True,last_action_kind=kind)

def note_dispatch(result):
    if handoff_timing.get("reconciled_at") and not handoff_timing.get("next_dispatch_at"):
        handoff_timing["next_dispatch_at"]=result["dispatch_at"]
        result["handoff_timing"]=dict(handoff_timing)

def open_stream(target,region,fps,activate=False):
    """Acquire the same exclusive lease BEFORE any opt-in foreground switch."""
    r=task_record()
    owned=None;selected=None
    try:
        if activate and (wc.front()!=target.hwnd or wc.mini(target.hwnd)):
            owned=Ownership()
            if not owned.acquire():raise wc.Stop("Desktop already leased")
            original=identity(target);title=target.title
            command=[sys.executable,str(Path(__file__).with_name("scoped_activation.py")),target.exe,str(target.hwnd),str(target.pid),"--title",title]
            activation=json.loads(subprocess.check_output(command,stderr=subprocess.PIPE,timeout=4,creationflags=subprocess.CREATE_NO_WINDOW).decode("utf-8"))
            if activation.get("status")=="blocked":raise wc.Stop(activation.get("reason","Activation declined"))
            target=wc.unique(target.exe,hwnd=target.hwnd,pid=target.pid)
            if identity(target)!=original or target.title!=title or wc.front()!=target.hwnd:
                raise wc.Stop("Foreground verification failed after activation")
        selected=Stream(target,region=region,fps=fps,timeout=300)
        if owned:selected.ownership=owned;owned=None
        selected.authorized_until=r["expires"] if r else None
        selected.before_input=record_intent
        if r:
            def cancel_record(record_id=r["id"]):
                try:journal.change(record_id,state="cancelled")
                except (ValueError,OSError):pass  # stream is stopped regardless
            selected.cancel_task=cancel_record
        return selected.start()
    except Exception:
        if selected:selected.stop()
        if owned:owned.close()
        raise

def stop_monitor():
    global monitor
    if monitor:monitor.stop();monitor=None

def handoff_sample(captured):
    hwnd,pid,tid,exe,kind=captured.target
    exact=wc.front()==hwnd
    if exact:
        try:exact=identity(wc.unique(exe,hwnd=hwnd,pid=pid))==captured.target
        except (wc.Stop,OSError):exact=False
    return InputSample(time.monotonic(),wc.cursor(),last_input_tick(),exact,
        any(wc.state(v)&0x8000 for v in (1,2,4,16,17,18,91,92)),bool(wc.state(27)&0x8000))

@mcp.tool
def begin_task(goal:str,auto_handback:bool=False,recover:bool=False,minutes:int=60):
    """Create a local checkpoint only for explicitly authorized task. No input or restart."""
    global task_id
    with lock:
        if task_id:return {"status":"task_exists","id":task_id}
        if session or handoff:return {"status":"begin_before_binding"}
        r=journal.begin(goal,auto_handback,recover,minutes);task_id=r["id"]
        return {"status":"task_started","id":task_id,"auto_handback":r["auto_handback"],"recover":r["recover"]}

@mcp.tool
def attach_task(id:str):
    """Attach a supervisor-created, authorized, not-yet-bound task. Never recover by this route."""
    global task_id
    with lock:
        if task_id or session or handoff:return {"status":"session_already_active"}
        try:
            r=journal.read(id)
            if not current(r) or r["state"]!="active" or r["target"] is not None:raise ValueError("task not new or expired")
            task_id=id
            return {"status":"task_attached","id":id}
        except (OSError,ValueError) as e:return {"status":"task_attach_blocked","reason":str(e)}

@mcp.tool
def checkpoint_task(observed_state:str):
    """Persist a short redacted description of independently observed progress, not credentials or text payloads."""
    with lock:
        if not task_id:return {"status":"no_task"}
        if not session or (handoff and handoff.phase!="ready") or not observed_state.strip():
            return {"status":"fresh_verified_progress_required"}
        session.c.guard()
        r=task_change(expected="active",checkpoint=observed_state,uncertain_action=False)
        return {"status":"checkpoint_saved","id":r["id"]}

@mcp.tool
def park_task():
    """Suspend a verified window task; release all frames, tracks and input. Checkpoint first.
    This is not a human handoff. It never permits unattended recovery."""
    global task_id,handoff
    with lock:
        if not task_id or not session or (handoff and handoff.phase!="ready"):
            return {"status":"cannot_park"}
        r=task_record()
        if not r["checkpoint"] or r["uncertain_action"] or r["target"]!=list(identity(session.c.w)):
            return {"status":"verified_checkpoint_required"}
        session.c.guard()
        task_change(expected="active",state="parked")
        end();stop_monitor();task_id=None;handoff=None;handoff_timing.clear()
        return {"status":"parked","id":r["id"]}

@mcp.tool
def resume_parked(id:str,fps:int=6,activate:bool=False):
    """User-authorized switch back to a parked task. Optional exact-window activation,
    new stream, same region; reconcile the new image before any input. Never auto-start."""
    global task_id,session,handoff
    with lock:
        if task_id or session or handoff:return text_result({"status":"session_already_active"})
        try:
            r=journal.read(id)
            if (r.get("schema")!=2 or r["state"]!="parked" or r["uncertain_action"]
                or r["expires"]<=time.time() or not r["checkpoint"]):raise ValueError("not resumable")
            hwnd,pid,tid,exe,kind=r["target"]
            w=wc.unique(exe,hwnd=hwnd,pid=pid)
            if identity(w)!=tuple(r["target"]) or (not activate and wc.front()!=hwnd):
                raise wc.Stop("Previous exact window required")
            # Reserve before activation. No other client may claim the same parked ID.
            journal.change(id,expected="parked",state="yielded")
            task_id=id
            handoff=Handoff(identity(w),r["checkpoint"],tuple(r["region"]))
            handoff_timing.clear()
            session=open_stream(w,handoff.region,fps,activate)
            f=session.latest()
            task_change(expected="yielded",state="reconciling")
            handoff.bind(w,f.seq)
            return result_image(f,{"status":"reconciliation_required","checkpoint":r["checkpoint"],"input_enabled":False})
        except (wc.Stop,OSError,ValueError,subprocess.SubprocessError) as e:
            end()
            if task_id:
                try:task_change(state="parked")
                finally:task_id=None;handoff=None
            return text_result({"status":"switch_blocked","reason":str(e)})

@mcp.tool
def recover_task(id:str,fps:int=6):
    """After a genuinely interrupted explicitly recoverable session, verify same foreground
    target and current continuous quiet; return fresh evidence for reconciliation only.
    No activation, no input, no replay. Explicit cancelled/completed tasks never recover."""
    global task_id,handoff
    with lock:
        if session or handoff or task_id:return text_result({"status":"session_already_active"})
        try:
            r=journal.read(id)
            if not current(r) or not r.get("target") or not r.get("recover"):raise ValueError("no current bound target checkpoint")
            hwnd,pid,tid,exe,kind=r["target"]
            w=wc.unique(exe,hwnd=hwnd,pid=pid)
            if not journal.eligible(id,identity(w)) or wc.front()!=hwnd:raise ValueError("task expired, cancelled, permission or foreground changed")
            probe_lease=Ownership()
            if not probe_lease.acquire():raise ValueError("another controller owns the lease")
            probe_lease.close()
            journal.change(id,expected=r["state"],state="yielded")
            task_id=id
            handoff=Handoff(identity(w),r.get("checkpoint","") or "Recover actual task state; do not replay.",tuple(r["region"]))
            handoff_timing.clear();handoff_timing["recovery_at"]=time.monotonic()
            captured=handoff
            start_auto_monitor(captured)
            return text_result({"status":"recovery_waiting_for_quiet","id":id,"checkpoint":handoff.checkpoint,"uncertain_action":r.get("uncertain_action",True)})
        except (ValueError,OSError,wc.Stop) as e:return text_result({"status":"recovery_blocked","reason":str(e)})

def start_auto_monitor(captured):
    global monitor
    stop_monitor()
    if task_id and journal.read(task_id).get("auto_handback"):
        monitor=Monitor(lambda:handoff_sample(captured))

@mcp.tool
def handback_status(wait_seconds:float=0):
    """Optionally await the existing quiet monitor (0..30s) without blocking stop.
    Return one fresh observation only. No reset of accumulated quiet, no input."""
    if not 0<=wait_seconds<=30:raise ValueError("bounded wait 0..30")
    deadline=time.monotonic()+wait_seconds
    with lock:captured=handoff
    while True:
        with lock:
            if not captured or handoff is not captured:return text_result({"status":"no_handoff"})
            if handoff.phase=="reconciling" and session:
                return result_image(session.latest(),{"status":"reconciliation_required","checkpoint":handoff.checkpoint,"input_enabled":False})
            if not monitor:return text_result({"status":"explicit_handback_required"})
            try:
                task_record()
                state=monitor.refresh()
            except (ValueError,OSError,wc.Stop) as e:
                stop_monitor()
                return text_result({"status":"handoff_pending","input_enabled":False,"reason":str(e)})
            if state=="cancelled":stop();return text_result({"status":"cancelled"})
            if state=="eligible_to_reobserve":
                handoff_timing.update(monitor.snapshot())
                return resume_control(True)
            if state!="yielded" or time.monotonic()>=deadline:
                return text_result({"status":"handoff_pending","quiet_status":state,"input_enabled":False})
        time.sleep(min(.2,max(0,deadline-time.monotonic())))

@mcp.tool
def discover(exe:str,contains:str='',wait_seconds:float=0)->dict:
    """Exact process/window discovery. Wait for a bounded startup state if requested; never launches or switches."""
    if not 0<=wait_seconds<=30:raise ValueError('wait_seconds 0..30')
    return wait_for_candidate(exe,contains,wait_seconds) if wait_seconds else probe(exe,contains)

@mcp.tool
def bind(exe:str,hwnd:int,pid:int,contains:str='',region:list[int]|None=None,fps:int=6,activate:bool=False):
    """Bind exact HWND/PID and start continuous capture. activate=true only for a user-authorized foreground switch; no input if switch fails."""
    global session,handoff
    with lock:
        if handoff and handoff.phase!='ready':return text_result({'status':'handoff_pending','next':'resume_control after explicit return; or stop to cancel'})
        try:
            r=task_record()
            target=wc.unique(exe,contains,hwnd=hwnd,pid=pid)
            if r and r["target"] and (list(identity(target))!=r["target"] or
                    list(region if region is not None else r["region"])!=r["region"]):
                return text_result({"status":"different_task_scope","next":"checkpoint, park_task, then begin or resume the other task"})
            if r and r["target"]:region=r["region"]
            handoff=None;end()
            session=open_stream(target,region,fps,activate)
            task_change(target=list(identity(target)),region=list(session.region),state='active')
            return result_image(session.latest(),{'event_hook_active':bool(session.events and not session.events.closed.is_set()),'status':'bound'})
        except (wc.Stop,OSError,ValueError,subprocess.SubprocessError) as e:
            end();result={'status':'not_bound','reason':str(e),'next':'discover actual visible window; use authorized app-switch route or await user; never click blindly'}
            if str(e)=='Point obscured' and "target" in locals():
                try:
                    from obstruction import probe_obstruction
                    result['obstruction']=probe_obstruction(target,region)
                except (wc.Stop,OSError,ValueError):result['obstruction']={'status':'diagnostic_unavailable','capture_allowed':False}
            return text_result(result)

@mcp.tool
def observe(after:int=0):
    """Return latest authorized frame and sequence, pinned for stable local revalidation."""
    with lock:
        if not session and handoff and monitor:return handback_status()
        if not session:return text_result({'status':'not_bound','next':'discover, then bind'})
        try:return result_image(session.latest(after=after))
        except (wc.Stop,OSError) as e:return text_result({'status':'observation_blocked','reason':str(e),'next':'rediscover; bind only exact, available foreground'})

@mcp.tool
def wait_visual(seq:int,timeout:float=3,stable:int=2,min_delta:float=.012):
    """Read-only wait for changed/stable visual state, then return latest image. No input or assumption of semantic success."""
    with lock:
        if not session:return text_result({'status':'not_bound'})
        if not 0<timeout<=10:raise ValueError('timeout 0..10')
        try:
            result=session.await_change(seq,timeout=timeout,stable=stable,min_delta=min_delta)
            return result_image(session.latest(),{'visual':result,'semantic_verified':False})
        except (wc.Stop,OSError) as e:return failure_evidence({'status':'observation_blocked','reason':str(e)})

@mcp.tool
def observe_event(seq:int,region:list[int]|None=None,timeout:float=3,stable:int=1,min_delta:float=.012):
    """Wait for a visual change in a client-relative ROI; stable is 1..5 integer frames, not seconds. No input. On timeout return metadata only.
    Use when awaiting a known transition. Never infer task completion from pixel change."""
    with lock:
        selected=session
        if not selected:return text_result({'status':'not_bound'})
    try:f,event=selected.await_region_change(seq,region,timeout=timeout,stable=stable,min_delta=min_delta)
    except (wc.Stop,OSError,ValueError) as e:return text_result({'status':'observation_blocked','reason':str(e)})
    with lock:
        if selected is not session:return text_result({'status':'observation_blocked','reason':'Session changed'})
        if f is None:return text_result(event)
        try:
            selected.c.guard()
            if selected.end.is_set():raise wc.Stop('Stream stopped')
            # Return the latest frame, rather than a historical event frame, for a fresh decision.
            return result_image(selected.latest(),{'visual_event':event,'semantic_verified':False})
        except (wc.Stop,OSError) as e:return text_result({'status':'observation_blocked','reason':str(e)})

@mcp.tool
def observe_sequence(region:list[int]|None=None,frames:int=4,span:float=1.0):
    """Return short timestamped history plus the current exact visual frame within one
    bounded response. Montage is contextual evidence only, never click coordinates."""
    with lock:
        if not session:return text_result({"status":"not_bound"})
        if not 2<=frames<=4 or not .2<=span<=2:raise ValueError("bounded temporal observation")
        try:
            session.c.guard();latest=session.latest()
            with session.cv:
                history=[f for f in session.frames if f.seq>session.last_action_seq and f.identity==latest.identity and f.region==latest.region and 0<=latest.at-f.at<=span]
            montage,times=build_timeline(history,region,frames)
            a,_,afmt=encode_transport(montage,budget=130000)
            b,_,bfmt=encode_transport(latest.image,budget=350000)
            d=metadata(latest);d.update({"status":"temporal_observation","timeline_offsets_ms":times,"montage_clickable":False,"current_frame_clickable":b is not None,"image_order":(["timeline_context"] if a is not None else [])+(["latest_frame"] if b is not None else []),"coordinate_space":"latest full image: add region origin","semantic_verified":False})
            result=text_result(d)
            if a is not None:result.append(Image(data=a,format=afmt))
            if b is not None:
                session.pin(latest)
                if handoff and handoff.phase=="reconciling":handoff.refresh(latest.seq)
                result.append(Image(data=b,format=bfmt))
            return result
        except (wc.Stop,OSError,ValueError) as e:return text_result({"status":"observation_blocked","reason":str(e)})
@mcp.tool
def track_target(seq:int,region:list[int],max_step:int=72,allow_scale:bool=False,context_regions:list[list[int]]|None=None):
    """Register a semantically selected target from a delivered frame and track translation
    locally while Codex reasons. [x,y,w,h] client pixels, w,h=24..160. Scale requires unchanged context_regions. Read-only; does not confer action permission."""
    with lock:
        if not session:return {"status":"not_bound"}
        if handoff and handoff.phase!="ready":return {"status":"handoff_pending"}
        try:
            tid=session.register_target(seq,region,max_step,**(
                {"allow_scale":allow_scale,"context_regions":context_regions} if allow_scale or context_regions else {}))
            return session.tracker.get(tid)
        except (wc.Stop,OSError,ValueError) as e:return {"status":"tracking_blocked","reason":str(e)}

@mcp.tool
def tracked_state(track_id:str):
    """Return actual matched location and motion prediction separately, without input."""
    with lock:
        if not session:return {"status":"not_bound"}
        return session.tracker.get(track_id)

@mcp.tool
def click_tracked(track_id:str,low_risk_authorized:bool=False):
    """One explicitly authorized low-risk click; never for sends/deletes/commits.
    Fresh actual unique match, same target window, unchanged context and input checks
    are mandatory. Predictions are never clicked. Track is consumed even on uncertainty."""
    with lock:
        if not low_risk_authorized:return text_result({"status":"explicit_low_risk_intent_required"})
        if not session:return text_result({"status":"not_bound"})
        if handoff and handoff.phase!="ready":return text_result({"status":"handoff_pending"})
        previous=session.last_action_seq
        started=time.monotonic()
        try:result=session.click_tracked(track_id)
        except (wc.Stop,OSError,ValueError) as e:
            if str(e)=="Esc":
                stop();return text_result({"status":"cancelled","no_replay":True})
            if str(e).startswith(("Pointer moved","Input activity changed after observation","Button held","Modifier held")):
                attempted=session.last_action_seq!=previous
                _yield("Input activity during tracked click. Reconcile before continuing.")
                return text_result({"status":"yielded_to_user","reason":str(e),"attempted":attempted,"no_replay":True})
            return failure_evidence({"status":"action_maybe_partial_do_not_replay" if session.last_action_seq!=previous else "decision_rejected_no_new_action","reason":str(e)})
        note_dispatch(result)
        try:
            frame=session.latest(after=result["pre_action_seq"])
            result["tool_elapsed_ms"]=round((time.monotonic()-started)*1000,1)
            return result_image(frame,result)
        except (wc.Stop,OSError) as e:return text_result({"status":"action_sent_state_unknown","reason":str(e)})
@mcp.tool
def click_visual_target(seq:int,region:list[int],low_risk_authorized:bool=False,max_step:int=72,allow_scale:bool=False,context_regions:list[list[int]]|None=None):
    """Fast path for one already semantically selected low-risk visual target.
    Register its distinctive template and immediately verify the *current* unique match
    in one call, then click once and return a fresh post-action frame. No prediction-only
    click, replays, or irreversible commits. Region [x,y,w,h] in client pixels, w,h=24..160.
    For stateful scenes supply 1..4 distinct static context_regions [x,y,w,h] covering
    state indicators, e.g. mode/resource/selection. Required for opt-in small scale/shear."""
    with lock:
        if not low_risk_authorized:return text_result({"status":"explicit_low_risk_intent_required"})
        if not session:return text_result({"status":"not_bound"})
        if handoff and handoff.phase!="ready":return text_result({"status":"handoff_pending"})
        start=time.monotonic()
        try:
            tid=session.register_target(seq,region,max_step,**(
                {"allow_scale":allow_scale,"context_regions":context_regions} if allow_scale or context_regions else {}))
        except (wc.Stop,OSError,ValueError) as e:
            if str(e)=="Esc":
                stop();return text_result({"status":"cancelled","no_replay":True})
            return failure_evidence({"status":"decision_rejected_no_new_action","reason":str(e)})
        # Same guarded click implementation and durable uncertainty state, one MCP exchange.
        result=click_tracked(tid,True)
        if result and result[0].type=="text":
            d=json.loads(result[0].text);d["combined_elapsed_ms"]=round((time.monotonic()-start)*1000,2)
            result[0]=TextContent(type="text",text=json.dumps(d,ensure_ascii=False))
        return result

@mcp.tool
def inspect_controls(limit:int=75):
    """Read visible, non-password UI Automation controls for the bound window only. Redacts document/edit values; do not act from stale list."""
    with lock:
        if not session:return {'status':'not_bound'}
        if not 1<=limit<=150:raise ValueError('limit 1..150')
        c=session.c
        try:
            c.guard()
            cmd=[str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'),'-NoProfile','-NonInteractive','-File',str(Path(__file__).with_name('controls.ps1')),'-WindowHandle',str(c.h),'-ProcessId',str(c.w.pid),'-NamePart',c.anchor,'-Limit',str(limit)]
            rows=json.loads(subprocess.check_output(cmd,stderr=subprocess.PIPE,timeout=5,creationflags=subprocess.CREATE_NO_WINDOW).decode('utf-8-sig'))
            c.guard()
            X,Y,*_=c.box
            for row in rows:
                left,top,w,h=row['screen']
                row['client_rect']=[left-X,top-Y,w,h]
            return {'status':'observed_controls','controls':rows,'note':'UIA availability varies; verify live screenshot and enabled state before input.'}
        except (wc.Stop,OSError,subprocess.SubprocessError,ValueError) as e:return {'status':'controls_unavailable','reason':type(e).__name__,'next':'use fresh scoped visual observation if safe'}

@mcp.tool
def act_and_observe(seq:int,kind:Literal["click","drag","wheel","hotkey","type_text","type_short","type_verified"],args:dict,stable_lease:bool=False,wait_change:float=.7,wait_match:float=0,animated_lease:bool=False):
    """Exactly one guarded action, then latest evidence. args: click {x,y,button?}; drag {points:[[x,y],...]}; wheel {x,y,steps}; hotkey {keys:["ctrl","s"]}; type_short {text} sends max 32 printable chars in one batch for confirmed stable local editor, no Enter; type_text {text} paced; type_verified {automation_id,text} reads exact field. Coordinate actions are client-relative. If no input was attempted, returns rejected + fresh frame when safe. If input may have occurred, never replay blindly. Caller's semantic verifier still required. wait_match (0..1.5s) is for explicitly leased low-risk positional clicks on a recurring animation: same exact original frame/point guards, no replay after attempted input, no retries on user activity, expired decisions or different window. animated_lease=true additionally permits same-position temporal stable-structure verification only after existing identity, geometry, input, age and global visual checks pass. Use for low-risk animation only; never for consequential commits."""
    with lock:
        if handoff and handoff.phase!='ready':return text_result({'status':'handoff_pending','next':'reconcile_handoff before input'})
        if not session:return text_result({'status':'not_bound'})
        if not 0<=wait_change<=5:raise ValueError('wait_change 0..5')
        if not 0<=wait_match<=1.5 or (wait_match and (kind!='click' or not stable_lease)):raise ValueError('wait_match only for explicitly leased low-risk clicks, 0..1.5s')
        if animated_lease and (kind!='click' or not stable_lease):raise ValueError('animated_lease only for explicitly leased low-risk click')
        started=time.monotonic();previous_action_seq=session.last_action_seq
        try:result=wait_same_decision(lambda:session.action(seq,kind,args,stable_lease=stable_lease,animated_lease=animated_lease),lambda:session.last_action_seq!=previous_action_seq,wc.Stop,wait_match)
        except (wc.Stop,OSError,ValueError,KeyError) as e:
            attempted=session.last_action_seq!=previous_action_seq
            if str(e)=="Esc":
                stop();return text_result({"status":"cancelled","no_replay":True})
            if str(e).startswith(("Pointer moved","Input activity changed after observation","Button held","Modifier held")):
                _yield('Possible user takeover; verify current goal and previously completed steps. Do not replay uncertain input.')
                return text_result({'status':'yielded_to_user','reason':str(e),'attempted':attempted,'next':'handback_status(wait_seconds=18) for opted-in tasks; otherwise wait for explicit handback. Reconcile first.'})
            return failure_evidence({'status':'action_maybe_partial_do_not_replay' if attempted else 'decision_rejected_no_new_action','decision_seq':seq,'reason':str(e),'semantic_verified':False,'next':'inspect actual state; never replay uncertain action' if attempted else 'use new observation to decide next step'})
        note_dispatch(result)
        result['semantic_verified']=False
        if kind=='type_verified':result['field_readback_matches']=True
        try:
            if wait_change:result['visual']=session.await_change(seq,timeout=wait_change,stable=1)
            f=session.latest(after=result["pre_action_seq"])
            result['tool_elapsed_ms']=round((time.monotonic()-started)*1000,1)
            return result_image(f,result)
        except (wc.Stop,OSError) as e:
            result['status']='action_sent_state_unknown';result['reason']=str(e)
            result['next']='verify postcondition or rediscover; never replay uncertain action'
            return text_result(result)

@mcp.tool
def status()->dict:
    """Read-only session and window event state; no screenshots or input."""
    with lock:
        if not session:return {'bound':False,'handoff_phase':handoff.phase if handoff else None,'checkpoint':handoff.checkpoint if handoff else None}
        with session.cv:
            f=session.frames[-1] if session.frames else None
            age=round((time.monotonic()-f.at)*1000,1) if f else None
        return {'bound':True,'stopped':session.end.is_set(),'error':session.error,'last_frame_seq':f.seq if f else None,'last_frame_age_ms':age,'last_action_seq':session.last_action_seq,
                'event_hook_active':bool(session.events and not session.events.closed.is_set()),
                'events':list(session.events.events)[-10:] if session.events else [],
                'encoder':session.encoder.stats() if isinstance(getattr(session,'encoder',None),LatestEncoder) else None}
@mcp.tool
def stop()->dict:
    """Stop observing and relinquish the session."""
    global handoff,task_id
    with lock:
        stop_monitor();end();handoff=None
        handoff_timing.clear()
        if task_id:
            if journal.read(task_id)["state"] not in FINAL:task_change(state='cancelled')
            task_id=None
        return {'status':'stopped'}

@mcp.tool
def complete_task(observed_verified_outcome:str):
    """Terminate explicitly with independently verified visible/file outcome; no new input."""
    global task_id,handoff
    with lock:
        if not task_id:return {"status":"no_task"}
        if not session or (handoff and handoff.phase!="ready"):return {"status":"verification_required"}
        task_record()
        if not observed_verified_outcome.strip():raise ValueError("verified outcome required")
        r=task_change(state="completed",checkpoint=observed_verified_outcome,uncertain_action=False)
        stop_monitor();end();task_id=None;handoff=None;handoff_timing.clear()
        return {"status":"task_completed","id":r["id"],"human_contribution":r.get("human_contribution","none_reported"),"independently_scored":False}
def _yield(checkpoint):
    global handoff
    if not session:raise ValueError("No bound session to yield")
    handoff_timing.clear();handoff_timing["yield_at"]=time.monotonic()
    w=session.c.w;region=session.region
    end()
    if task_id:
        prior=journal.read(task_id).get("checkpoint","")
        if prior:checkpoint=prior[:700]+" | "+checkpoint
    handoff=Handoff(identity(w),checkpoint[:1000],region)
    task_change(state='yielded',checkpoint=handoff.checkpoint);start_auto_monitor(handoff)
    return {'status':'yielded_to_user','checkpoint':handoff.checkpoint,'input_enabled':False}

@mcp.tool
def yield_control(checkpoint:str):
    """Release capture and input for a human takeover; retain only a bounded task checkpoint in this MCP process."""
    with lock:
        return _yield(checkpoint)

@mcp.tool
def resume_control(user_handed_back:bool, fps:int=6):
    """After explicit human handback, observe only the previous exact target if already foreground.
    Never activate another window or dispatch input. Reconcile the fresh UI before acting."""
    global session
    with lock:
        if not user_handed_back:return text_result({'status':'handoff_pending','input_enabled':False})
        if not handoff or handoff.phase!='yielded':return text_result({'status':'no_yielded_handoff'})
        hwnd,pid,tid,exe,kind=handoff.target
        try:
            w=wc.unique(exe,hwnd=hwnd,pid=pid)
            if identity(w)!=handoff.target or wc.front()!=hwnd:
                raise wc.Stop('Previous exact target is not foreground; no activation or input')
            auto="quiet_since" in handoff_timing
            if monitor and monitor.status()=="cancelled":
                stop();return text_result({"status":"cancelled"})
            session=open_stream(w,handoff.region,fps)
            f=session.latest()
            if auto:
                if monitor:state=monitor.refresh()
                else:
                    sample=handoff_sample(handoff)
                    state="eligible_to_reobserve" if (sample.exact_foreground and not sample.button_or_modifier_held
                        and sample.last_input_tick==handoff_timing["last_input_tick"] and sample.pointer==f.pointer
                        and sample.at-handoff_timing["sample_at"]<1) else "yielded"
                    if sample.cancelled:state="cancelled"
                if state=="cancelled":stop();return text_result({"status":"cancelled"})
                if state!="eligible_to_reobserve" or f.input_tick!=handoff_timing["last_input_tick"]:
                    handoff_timing.pop("quiet_since",None)
                    raise wc.Stop("Activity resumed while reopening observation")
            stop_monitor()
            handoff_timing["fresh_at"]=f.at
            task_change(state="reconciling")
            handoff.bind(w,f.seq)
            return result_image(f,{'status':'reconciliation_required','checkpoint':handoff.checkpoint,'input_enabled':False,'handoff_timing':dict(handoff_timing)})
        except (wc.Stop,OSError,ValueError) as e:
            end();handoff.phase='yielded';handoff.fresh_seq=None;return text_result({'status':'handoff_pending','reason':str(e),'input_enabled':False})

@mcp.tool
def reconcile_handoff(seq:int,observed_state:str,human_contribution:Literal["unknown","human_steps","none_reported"]="unknown"):
    """Acknowledge the fresh observed post-handoff state and decide the next unfinished step.
    Report any user-completed steps as human_steps, otherwise unknown unless explicitly
    verified. This is caller observation, not independent semantic proof. No input."""
    with lock:
        if not handoff or handoff.phase!='reconciling' or not session:
            return {'status':'not_reconciling'}
        try:
            session.c.guard()
            if session.end.is_set():raise wc.Stop('Observation stream stopped; stop and explicitly rebind')
            # Accept a frame actually emitted to the caller, not an arbitrary sequence.
            if seq!=handoff.fresh_seq:raise ValueError('Use latest delivered observation')
            # Read-only check against the exact frame already delivered, with tolerances
            # identical to the guarded stable observation path.
            session.verify_reconciliation(seq)
            if not observed_state.strip():raise ValueError("observed state required")
            task_change(expected="reconciling",state="active",checkpoint=observed_state,uncertain_action=False,human_contribution=human_contribution)
            handoff.acknowledge(seq,seq,observed_state)
            handoff_timing["reconciled_at"]=time.monotonic()
            return {'status':'ready_for_fresh_decision','semantic_verified':False,'handoff_timing':dict(handoff_timing),'next':'fresh decision only; do not replay previous actions'}
        except (wc.Stop,ValueError) as e:
            return {'status':'reconciliation_required','reason':str(e)}


@mcp.tool
def wait_idle_handback(auto_resume_authorized:bool=False,quiet_seconds:float=12,timeout:float=45):
    """Opt-in, bounded read-only wait after a human takeover. Only observe original
    exact foreground target after continuous quiet. Keyboard/click/motion renew the timer.
    Does not activate a window, send input or bypass reconciliation."""
    if not auto_resume_authorized:return text_result({'status':'explicit_handback_required'})
    if not 12<=quiet_seconds<=30 or not quiet_seconds<timeout<=60:raise ValueError('quiet 12..30; timeout >quiet and <=60')
    with lock:
        if not handoff or handoff.phase!='yielded':return text_result({'status':'no_yielded_handoff'})
        captured=handoff
    if quiet_seconds==12 and monitor is not None:
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            with lock:
                if handoff is not captured:return text_result({"status":"cancelled_or_changed"})
            result=handback_status(wait_seconds=min(30,max(0,deadline-time.monotonic())))
            if json.loads(result[0].text).get("quiet_status")!="yielded":return result
        return text_result({"status":"handoff_pending","reason":"idle wait timed out"})
    gate=IdleHandback(quiet_seconds,enabled=True,timeout_s=timeout)
    try:
        while True:
            with lock:
                if handoff is not captured or captured.phase!='yielded':return text_result({'status':'cancelled_or_changed'})
                exact=wc.front()==captured.target[0]
                if exact:
                    try:
                        hwnd,pid,tid,exe,kind=captured.target
                        exact=identity(wc.unique(exe,hwnd=hwnd,pid=pid))==captured.target
                    except (wc.Stop,OSError):exact=False
                sample=InputSample(time.monotonic(),wc.cursor(),last_input_tick(),exact,
                    any(wc.state(v)&0x8000 for v in (1,2,4,16,17,18,91,92)),bool(wc.state(27)&0x8000))
                status=gate.update(sample)
                if status=='eligible_to_reobserve':
                    handoff_timing.update(quiet_since=gate.since,last_input_tick=sample.last_input_tick,sample_at=sample.at)
                    return resume_control(True)
                if status=='cancelled':
                    stop();return text_result({'status':'cancelled'})
                if status=='timed_out':return text_result({'status':'handoff_pending','reason':'idle wait timed out'})
            time.sleep(.2)
    except (wc.Stop,OSError) as exc:
        return text_result({'status':'handoff_pending','reason':str(exc)})

if __name__=='__main__':mcp.run(transport='stdio',show_banner=False)
