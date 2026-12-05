"""Trusted evaluator; public benchmark, not holdout."""
import argparse, json, os, socket, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from lab.evidence import Gateway, git
from lab.agent import investigate
ROOT=Path(__file__).resolve().parents[1]
RELEASES=json.loads((ROOT/'lab/releases.json').read_text())

def trial(ref, out, run_id, live=False):
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=True)
    sha=git(ROOT,'rev-parse',RELEASES[ref]+'^{commit}')
    with tempfile.TemporaryDirectory(prefix='sre-lab-') as temp:
        tmp=Path(temp); (tmp/'lab').mkdir()
        for name in ('__init__.py','payment.py','server.py'):
            (tmp/'lab'/name).write_text(git(ROOT,'show',sha+':lab/'+name)+'\n')
        with socket.socket() as s: s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
        endpoint=f'http://127.0.0.1:{port}'; telemetry=out/'telemetry.jsonl'; telemetry.write_text('')
        manifest={'release_id':sha,'service_name':'payment','repository_url':'https://github.com/devotionn/Agentic-SRE-Lab','git_commit':sha,'image_digest':None,'dependency_versions':{'python':sys.version.split()[0]},'deployed_at':time.time(),'environment':'local-sandbox'}
        (out/'release.json').write_text(json.dumps(manifest,indent=2))
        with (out/'server.log').open('w') as log:
            proc=subprocess.Popen([sys.executable,'-m','lab.server','--port',str(port),'--db',str(tmp/'db.sqlite'),'--telemetry',str(telemetry),'--commit',sha],cwd=tmp,stdout=log,stderr=log,env={**os.environ,'PYTHONPATH':str(tmp)})
            try:
                for _ in range(50):
                    try:
                        with urlopen(endpoint+'/health',timeout=.2) as r: assert json.load(r)['release']==sha
                        break
                    except OSError: time.sleep(.05)
                else: raise RuntimeError('service failed to start')
                start=time.time(); codes=[]
                for _ in range(8):
                    try:
                        with urlopen(Request(endpoint+'/pay',data=b'{}'),timeout=2) as r: codes.append(r.status)
                    except HTTPError as e: codes.append(e.code)
                end=time.time(); g=Gateway(ROOT,manifest,out/'raw',endpoint,telemetry,start,end,run_id)
                model_result=investigate(g) if live else {'status':'NOT_RUN'}
                probes={t:g.collect(t) for t in ('query_metrics','query_logs','query_traces','resolve_release_commit','search_versioned_source')}
                (out/'evidence.json').write_text(json.dumps(list(g.items.values()),indent=2)); (out/'tool-calls.json').write_text(json.dumps(g.calls,indent=2))
                metrics=dict(line.split() for line in probes['query_metrics']['structured_payload'].splitlines())
                result={'run_id':run_id,'commit':sha,'codes':codes,'errors':codes.count(503),'pool_used':int(metrics['payment_pool_used']),'local_alert':int(metrics['payment_pool_used'])==4 and int(metrics['payment_errors_total'])>0,'evidence_valid':g.validate([e['evidence_id'] for e in probes.values()]),'source_exact':probes['search_versioned_source']['structured_payload']==git(ROOT,'show',sha+':lab/payment.py'),'trace_count':len(probes['query_traces']['structured_payload']),'agent':model_result}
                (out/'result.json').write_text(json.dumps(result,indent=2)); return result
            finally:
                proc.terminate()
                try: proc.wait(timeout=3)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()

def run(out, live=False):
    out=Path(out); out.mkdir(parents=True,exist_ok=True); rounds=[]
    for i in range(1,4):
        healthy=trial('v1',out/f'round-{i}/healthy',f'INC-0001-{i}-healthy')
        faulty=trial('v2',out/f'round-{i}/faulty',f'INC-0001-{i}-faulty',live=live and i==1)
        fixed=trial('v3',out/f'round-{i}/fixed',f'INC-0001-{i}-fixed')
        checks={'healthy':healthy['codes']==[200]*8 and healthy['pool_used']==0,'fault':faulty['codes']==[200]*4+[503]*4 and faulty['local_alert'],'fixed':fixed['codes']==[200]*8 and fixed['pool_used']==0,'release':faulty['commit']!=fixed['commit'] and faulty['source_exact'],'evidence':all(x['evidence_valid'] and x['trace_count']==8 for x in (healthy,faulty,fixed))}
        rounds.append({'round':i,'checks':checks,'healthy':healthy,'faulty':faulty,'fixed':fixed})
    report={'case':'INC-0001','mode':'real local HTTP + SQLite','rounds':rounds,'passed':all(all(x['checks'].values()) for x in rounds),'limitations':['pre-authored control, not Agent repair','local threshold not Alertmanager','not independent OTel traces','public benchmark']}
    (out/'summary.json').write_text(json.dumps(report,indent=2)); return report

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--out',default='.run/inc-0001'); p.add_argument('--live',action='store_true'); a=p.parse_args(); report=run(a.out,a.live); print(json.dumps({'passed':report['passed'],'rounds':[r['checks'] for r in report['rounds']]},indent=2))
    sys.exit(not report['passed'] or (a.live and report['rounds'][0]['faulty']['agent']['status'] not in ('Probable','Unknown')))
