"""JSON-lines local session. Caller supplies its own planning and verification.

Commands: {"op":"latest","save":true}, {"op":"action","seq":1,"kind":"click","args":{"x":10,"y":10}},
{"op":"await_change","seq":1}, {"op":"stop"}. No remote endpoints; only local stdin/stdout.
Only the explicitly bound foreground window is observed. A focus change stops the stream.
"""
import argparse,json,sys,tempfile,uuid
from pathlib import Path
import wincontrol as wc
from realtime import Stream,metadata

def main():
    p=argparse.ArgumentParser();p.add_argument('exe');p.add_argument('--hwnd',type=int,required=True)
    p.add_argument('--pid',type=int,required=True);p.add_argument('--contains',default='')
    p.add_argument('--region',nargs=4,type=int);p.add_argument('--fps',type=int,default=6)
    p.add_argument('--output-dir',type=Path,required=True)
    a=p.parse_args();out=a.output_dir.resolve()
    if not out.is_dir():raise ValueError('Create the dedicated authorized capture directory first')
    w=wc.unique(a.exe,a.contains,hwnd=a.hwnd,pid=a.pid)
    s=Stream(w,a.region,fps=a.fps).start()
    def emit(x):print(json.dumps(x,ensure_ascii=False),flush=True)
    try:
        emit({'status':'ready','note':'Continuous observation only. Each action requires a fresh frame, exact target and independent verification.'})
        for line in sys.stdin:
            try:
                q=json.loads(line);op=q.get('op')
                if op=='stop':emit({'status':'stopped'});break
                if op=='latest':
                    f=s.latest(after=int(q.get('after',0)),timeout=3)
                    result=metadata(f);result['event_hook_active']=bool(s.events and not s.events.closed.is_set())
                    if s.event_error:result['event_hook_error']=s.event_error
                    if q.get('save'):
                        s.pin(f)
                        dest=out/('frame-'+str(f.seq)+'-'+uuid.uuid4().hex+'.png')
                        with dest.open('xb') as file:f.image.save(file,'PNG')
                        result['path']=str(dest)
                    emit(result)
                elif op=='events':
                    emit({'events':list(s.events.events)[-10:] if s.events else [],'event_hook_error':s.event_error})
                elif op=='action':
                    emit(s.action(int(q['seq']),q['kind'],q['args'],stable_lease=bool(q.get('stable_lease',False))))
                elif op=='await_change':
                    emit(s.await_change(int(q['seq']),timeout=float(q.get('timeout',3))))
                else:emit({'status':'rejected','reason':'unknown operation'})
            except Exception as e:
                emit({'status':'blocked_or_uncertain','reason':str(e)})
    finally:s.stop()
if __name__=='__main__': main()
