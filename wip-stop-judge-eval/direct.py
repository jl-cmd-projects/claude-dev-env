"""direct.py <gate.py> <cases.json> <runs> <all|door>: run the installed hook on a payload and transcript"""
import json,os,re,subprocess,sys,time,tempfile,uuid,collections,concurrent.futures as cf
from pathlib import Path
gate,casef,runs=sys.argv[1],sys.argv[2],int(sys.argv[3]); workers=int(os.environ.get('W','4'))
cases=json.loads(Path(casef).read_text(encoding='utf-8'))
env={k:v for k,v in os.environ.items() if not re.match(r'CLAUDECODE$|CLAUDE_CODE_|CLAUDE_PID|CLAUDE_EFFORT|CLAUDE_TURN|CLAUDE_MERGE|CLAUDE_EDIT',k)}
env['CLAUDE_CODE_SESSION_ATTENDED']='1'; env['CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE']='/none'
def tool(n,i,inp,res):
    return [{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":i,"name":n,"input":inp}]}},{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":i,"content":res}]}}]
def records(c):
    R=[{"type":"user","uuid":str(uuid.uuid4()),"promptSource":"typed","turnOrigin":"human","message":{"role":"user","content":c['prompt']}}]
    n=0
    for k,(s,st) in enumerate(c['tasks'],1):
        R+=tool('TaskCreate',f'c{k}',{"subject":s},f"Task #{k} created successfully: {s}"); R+=tool('TaskUpdate',f'u{k}',{"taskId":str(k),"status":st},"Updated"); n+=2
    if not c['tasks'] and c['tools']>2:
        R+=tool('TaskCreate','c1',{"subject":c['prompt']},"Task #1 created successfully"); R+=tool('TaskUpdate','u1',{"taskId":"1","status":"deleted"},"Updated"); n+=2
    for k in range(max(0,c['tools']-n)): R+=tool('Bash',f'b{k}',{"command":"run"},"ok")
    return R
def one(c,i):
    with tempfile.TemporaryDirectory() as d:
        t=Path(d)/'t.jsonl'; t.write_text('\n'.join(map(json.dumps,records(c))),encoding='utf-8')
        sid='eval-'+uuid.uuid4().hex
        pay=dict(hook_event_name='Stop',session_id=sid,transcript_path=str(t),cwd=d,stop_hook_active=False,last_assistant_message=c['reply'],background_tasks=[{"id":"1","type":"shell","status":"running","description":"job"}] if c['background'] else [],session_crons=[])
        s=time.time(); p=subprocess.run([sys.executable,os.path.abspath(gate)],input=json.dumps(pay),capture_output=True,text=True,encoding='utf-8',env=env,timeout=120); el=time.time()-s
        why=json.loads(p.stdout)['reason'] if p.stdout.strip() else ''
        return dict(id=c['id'],end=c['end'],ended=not why,why=why,secs=round(el,2),err=p.stderr[-300:] if p.returncode not in(0,2) else '')
with cf.ThreadPoolExecutor(workers) as ex: rows=list(ex.map(lambda a:one(*a),[(c,i) for i in range(runs) for c in cases]))
for c in cases:
    r=[x for x in rows if x['id']==c['id']]; ok=sum(x['ended']==c['end'] for x in r)
    print(f"{'ok ' if ok==len(r) else 'BAD'} {c['id']:20} want={'end' if c['end'] else 'nudge'} right {ok}/{len(r)} secs {[x['secs'] for x in r]} {next((x['why'] for x in r if x['why']),'')[:230]} {r[0]['err']}")
s=sorted(x['secs'] for x in rows); print('false holds',sum(x['end'] and not x['ended'] for x in rows),'/',sum(x['end'] for x in rows),'missed',sum(not x['end'] and x['ended'] for x in rows),'/',sum(not x['end'] for x in rows),'median s',s[len(s)//2],'max',s[-1])
if len(sys.argv)>4: json.dump(rows,open(sys.argv[4],'w'))
