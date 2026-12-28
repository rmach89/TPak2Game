import importlib,json,os,subprocess,sys
from pathlib import Path
import pytest
from test_pak import WORKER,t,ST,RED
HARNESS='''import {createServer} from "http"; import {pathToFileURL} from "url"; import {copyFileSync,appendFileSync} from "fs";
copyFileSync(process.argv[2],process.argv[3]+"/w.mjs"); const kv=new Map(); let ok=true;
globalThis.fetch=async(u,o)=>{appendFileSync(process.argv[3]+"/sent",JSON.stringify({u,b:JSON.parse(o.body),a:o.headers.Authorization})+"\\n"); return new Response(JSON.stringify({number:7,html_url:"https://github.com/x/issues/7"}),{status:process.env.REFUSE?403:201})};
const w=(await import(pathToFileURL(process.argv[3]+"/w.mjs"))).default; const env={GITHUB_TOKEN:"tok",REPOSITORY:"rmach89/ps5bato",LIMITS:{get:async k=>kv.get(k),put:async(k,v)=>kv.set(k,v)}};
const s=createServer(async(q,r)=>{let b=[];for await(const c of q)b.push(c); const a=await w.fetch(new Request("http://x"+q.url,{method:q.method,headers:q.headers,body:q.method=="POST"?Buffer.concat(b):undefined}),env,{waitUntil(){}}); r.writeHead(a.status); r.end(await a.text())}); s.listen(0,"127.0.0.1",()=>console.log(s.address().port));'''
@pytest.fixture
def rep(t,tmp_path):
    import report; importlib.reload(report); report.tmp=tmp_path; report.t=t; return report
def fill(t):
    L=t.U/'system/logs'; L.mkdir(parents=True,exist_ok=True); t.insert(t.U/ST,t.U/RED,'gb')
    with open(t.CONF,'ab') as f: f.write(b'global.retroachievements.username=RickRetro\nglobal.retroachievements.password=pa55word\nwifi.ssid=HomeNet99\nsystem.hostname=BATOCERA\n')
    (L/'es_launch_stdout.log').write_text('n64 RickRetro pa55word 192.168.1.20 127.0.0.1 a@b.com aa:bb:cc:dd:ee:ff on HomeNet99 BATOCERA\n"cheevos_token": "abc", x\n~~~~\nout\n'+'z\n'*20000); (L/'es_launch_stderr.log').write_text('snes game')
def test_collect(rep):
    t=rep.t; fill(t); f=rep.collect(); text=rep.preview('P','',f); logs={l['name']:l['text'] for l in f['logs']}
    assert set(logs)=={'tpak2game.log','es_launch_stdout.log'} and len(logs['es_launch_stdout.log'])<14100 and '[lines left out]' in logs['es_launch_stdout.log'] and logs['es_launch_stdout.log'].startswith('n64 [hidden]')
    assert 'player 1: Pokemon - Red Version (USA, Europe).gb' in f['system'] and 'TPak2Game '+t.version() in f['system'] and 'RickRetro' not in text
    out=rep.hide_private((t.U/'system/logs/es_launch_stdout.log').read_text(),rep.private_values())[:300]
    for bad in ('RickRetro','pa55word','192.168','a@b.com','aa:bb','HomeNet99','abc'): assert bad not in out
    assert '127.0.0.1' in out and 'BATOCERA' in out
def test_nothing_there(rep):
    f=rep.collect(); assert 'No cartridges' in f['system'] and f['logs']==[]
def test_offline_keeps_a_copy(rep):
    rep.RELAY='http://127.0.0.1:9/'
    with pytest.raises(rep.PakError,match='online'): rep.send('P','words',rep.collect())
    assert 'words' in rep.COPY.read_text()
@pytest.mark.skipif(not WORKER or 'TPAK_REPOSITORY' not in Path(WORKER).read_text(),reason='set TPAK_WORKER to the relay code to run this')
def test_becomes_an_issue(rep,monkeypatch):
    t=rep.t; d=rep.tmp/'w'; d.mkdir(); (d/'h.mjs').write_text(HARNESS); fill(t); p=subprocess.Popen(['node',str(d/'h.mjs'),WORKER,str(d)],stdout=subprocess.PIPE,text=True)
    try:
        rep.RELAY=f'http://127.0.0.1:{p.stdout.readline().strip()}/'; found=rep.collect()
        assert rep.send('The controller','top @button by RickRetro\nsecond',found)==(7,'https://github.com/x/issues/7')
        s=json.loads((d/'sent').read_text().splitlines()[0]); b=s['b']['body']
        assert s['u']=='https://api.github.com/repos/rmach89/TPak2Game/issues' and s['b']['title'].startswith('[Log] The controller: top') and len(b)<65000
        assert 'RickRetro' not in b and '@button' not in b and b.count('<details>')==2 and 'Sent from TPak2Game' in b and 'second' in b
        for _ in range(4): rep.send('x','',found)
        with pytest.raises(rep.PakError,match='5 logs a day'): rep.send('x','',found)
    finally: p.kill()
