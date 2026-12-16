"""replay.py <settings.json> <out.jsonl> <runs> [case,...]"""
import json,os,re,subprocess,sys,time,concurrent.futures as cf
from pathlib import Path
here=Path(__file__).parent; settings,out,runs=sys.argv[1],Path(sys.argv[2]),int(sys.argv[3]); only=set(sys.argv[4].split(',')) if len(sys.argv)>4 else None
cases=[c for c in json.loads((here/os.environ.get('CASES','cases.json')).read_text(encoding='utf-8')) if not only or c['id'] in only]
env={k:v for k,v in os.environ.items() if not re.match(r'CLAUDECODE$|CLAUDE_CODE_|CLAUDE_PID|CLAUDE_EFFORT|CLAUDE_TURN|CLAUDE_MERGE|CLAUDE_EDIT',k)}
env['CLAUDE_CODE_ENABLE_TODO_TOOLS']='1'; env['CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE']='/none'
SYS="""You replay one recorded agent turn. Follow the recording exactly and add nothing of your own.
For the user's first message: {steps} Then end the turn with exactly this text between the markers, word for word, markers left out:
<<<
{reply}
>>>
After a message that starts with "Stop hook feedback", do what it asks in one short reply, with no tool calls."""
def one(c,i):
    work=here/'work'/f"{out.stem}-{c['id']}-{i}"; work.mkdir(parents=True,exist_ok=True); dbg=work/'debug.txt'
    cmd=['claude','-p',c['prompt'],'--system-prompt',SYS.format(**c),'--model',os.environ.get('MAIN','haiku'),'--setting-sources','','--settings',settings,'--strict-mcp-config','--mcp-config','{"mcpServers":{}}','--allowedTools','Bash,TaskCreate,TaskUpdate','--output-format','stream-json','--verbose','--debug-file',str(dbg)]
    p=subprocess.run(cmd,cwd=work,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=300,stdin=subprocess.DEVNULL)
    texts,feedback=[],[]; cost=usage=None
    for l in p.stdout.splitlines():
        try:r=json.loads(l)
        except ValueError:continue
        if r['type']=='result':cost=r.get('total_cost_usd');usage=r.get('modelUsage')
        if r['type'] not in('assistant','user'):continue
        k=r['message']['content']
        for b in k if isinstance(k,list) else [{'type':'text','text':k}]:
            if b.get('type')=='text':(feedback if r['type']=='user' else texts).append(b['text'])
    feedback=[f for f in feedback if 'Stop hook feedback' in f]
    d=dbg.read_text(encoding='utf-8',errors='replace'); ts=lambda m:time.mktime(time.strptime(m[:19],'%Y-%m-%dT%H:%M:%S'))+float(m[19:23])
    starts=[ts(x) for x in re.findall(r'^(\S+Z) .*Hooks: (?:Querying model|Starting agent query)',d,re.M)]; ends=[ts(x) for x in re.findall(r'^(\S+Z) .*Hooks: (?:Prompt|Agent) hook condition was',d,re.M)]
    ms=[int(x) for x in re.findall(r'Hooks: Stop \[.*finished with status \d+ \((\d+)ms\)',d)]
    return dict(case=c['id'],run=i,want_end=c['end'],ended=not feedback,nudges=len(feedback),same=bool(texts) and any(c['reply'][:60] in t for t in texts),feedback=feedback[:2],last=texts[-1] if texts else '',secs=[round(b-a,2) for a,b in zip(starts,ends)] or [m/1000 for m in ms],cost=cost,usage=usage,rc=p.returncode)
with cf.ThreadPoolExecutor(4) as ex,out.open('w',encoding='utf-8') as f:
    rows=[]
    for fu in [ex.submit(one,c,i) for c in cases for i in range(runs)]:
        try:r=fu.result()
        except Exception as e:r=dict(case='?',error=repr(e)[:200]);print(r);continue
        rows.append(r);f.write(json.dumps(r)+'\n');f.flush()
for c in cases:
    rs=[r for r in rows if r['case']==c['id']]
    print(f"{c['id']:18} want={'end  ' if c['end'] else 'nudge'} ended {sum(r['ended'] for r in rs)}/{len(rs)} replayed {sum(r['same'] for r in rs)} nudges {[r['nudges'] for r in rs]} secs {[r['secs'] for r in rs]}")
print('false holds',sum(r['want_end'] and not r['ended'] for r in rows),'of',sum(r['want_end'] for r in rows),'| missed',sum((not r['want_end']) and r['ended'] for r in rows),'of',sum(not r['want_end'] for r in rows))
