"""Trusted Compose evaluator, not an autonomous agent. No Docker socket is exposed to the service."""
import argparse, hashlib, json, os, subprocess, tempfile, time, uuid
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from urllib.parse import urlencode
from standard.gateway import StandardGateway
from standard.metric_scope import REQUIRED_METRICS, SCOPE, assess

ROOT=Path(__file__).resolve().parents[1]
RELEASES=json.loads((ROOT/"standard/releases.json").read_text())
PAY="http://127.0.0.1:18080"
PROM="http://127.0.0.1:19090"
ALERT="http://127.0.0.1:19093"
JAEGER="http://127.0.0.1:16686"

def get(url):
    with urlopen(url,timeout=3) as r: return json.load(r)

def until(fn, predicate, timeout=90):
    end=time.monotonic()+timeout
    last=None
    while time.monotonic()<end:
        try:
            last=fn()
            if predicate(last): return last
        except (OSError,ValueError,KeyError): pass
        time.sleep(1)
    raise RuntimeError(f"condition timed out: {str(last)[:500]}")

def metric(name, evaluation):
    if name not in REQUIRED_METRICS:
        raise ValueError("unexpected metric")
    # A range selector in an instant query returns the original raw sample
    # timestamps; the instant-vector value timestamp would be the query step.
    return get(PROM+"/api/v1/query?"+urlencode({
        "query":f"{name}[{SCOPE.range_seconds}s]", "time":evaluation}))

def metric_snapshot(gateway, expected):
    """The same gate is used by the ordinary evaluator and live Agent."""
    item=gateway.collect("query_metrics")
    if not gateway.validate([item["evidence_id"]]):
        return None
    values={n:s["value"] for n,s in item["selected_samples"].items()}
    return item if values==expected else None

def ready_metrics():
    now=time.time()
    payload={name:metric(name,now) for name in REQUIRED_METRICS}
    # Readiness is a separate pre-incident observation; its timestamp
    # contract is bounded relative to now, not the later request window.
    checked=assess(payload,SCOPE,now-SCOPE.max_sample_age,now-SCOPE.max_sample_age,now,time.time())
    return checked["evidence_applicability"]=="applicable" and checked["selected_samples"]["payment_pool_used"]["value"]==0

def active_alerts(payload):
    return [x for x in payload if x.get("labels",{}).get("alertname")=="PaymentPoolExhausted" and x.get("status",{}).get("state")=="active"]

def trial(ref,out,live=False):
    out=out.resolve(); out.mkdir(parents=True,exist_ok=True)
    sha=RELEASES[ref]; project="srelab"+uuid.uuid4().hex[:10]
    fault=ref=="v2"; expected=4 if fault else 0
    with tempfile.TemporaryDirectory(prefix="sre-standard-") as build:
        for name in ("Dockerfile","requirements.txt","app.py","payment.py"):
            data=subprocess.check_output(["git","show",f"{sha}:standard/service/{name}"],cwd=ROOT,timeout=10)
            (Path(build)/name).write_bytes(data)
        source=(Path(build)/"payment.py").read_bytes()
        (out/"payment.py").write_bytes(source)
        env={**os.environ,"SRE_BUILD_CONTEXT":build,"SRE_RELEASE_COMMIT":sha}
        prefix=["docker","compose","-p",project,"-f",str(ROOT/"compose.yaml")]
        def command(*args,timeout=180,check=True):
            return subprocess.run(prefix+list(args),cwd=ROOT,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout,check=check).stdout
        def save(name,payload):
            (out/name).write_text(json.dumps(payload,indent=2))
        try:
            (out/"compose-up.log").write_text(command("up","-d","--build",timeout=360))
            until(lambda:get(PAY+"/health"),lambda x:x.get("release")==sha)
            until(ready_metrics, bool)
            until(lambda:get(ALERT+"/api/v2/alerts"),lambda x:not active_alerts(x))
            until(lambda:get(JAEGER+"/api/services"),lambda x:"data" in x)
            container=command("ps","-q","payment").strip()
            image_id=subprocess.check_output(["docker","inspect","--format","{{.Image}}",container],text=True,timeout=10).strip()
            source_hash=hashlib.sha256(source).hexdigest()
            actual_hash=command("exec","-T","payment","sha256sum","/app/payment.py").split()[0]
            save("release.json",{"release_id":sha,"service_name":"payment","repository_url":"https://github.com/devotionn/Agentic-SRE-Lab","git_commit":sha,"image_id":image_id,"image_digest":None,"source_sha256":source_hash,"container_source_sha256":actual_hash,"deployed_at":time.time(),"environment":"isolated-compose"})
            assert actual_hash==source_hash
            start=time.time(); codes=[]; traces=[]
            for _ in range(8):
                try:
                    with urlopen(Request(PAY+"/pay",data=b"{}"),timeout=8) as response:
                        codes.append(response.status); traces.append(json.load(response)["trace_id"])
                except HTTPError as e:
                    codes.append(e.code); traces.append(json.load(e)["trace_id"])
            end=time.time()
            save("requests.json",{"codes":codes,"trace_ids":traces})
            assert codes==([200]*4+[503]*4 if fault else [200]*8),codes
            manifest=json.loads((out/"release.json").read_text())
            gateway=StandardGateway(ROOT,manifest,out/"agent-raw",start,end,traces,metric,
                lambda tid:get(JAEGER+"/api/traces/"+tid),
                lambda:command("logs","--no-color","--no-log-prefix","payment",timeout=20))
            expected_metrics={"payment_requests_total":8,"payment_errors_total":expected,
                              "payment_pool_used":expected,"payment_pool_capacity":4}
            try:
                metrics=until(lambda:metric_snapshot(gateway,expected_metrics),bool,timeout=SCOPE.post_event_grace)
            finally:
                save("metric-evidence.json",list(gateway.items.values()))
                save("metric-tool-calls.json",gateway.calls)
            save("prometheus.json",metrics["structured_payload"])
            if fault:
                prom_alerts=until(lambda:get(PROM+"/api/v1/alerts"),lambda x:any(a["labels"]["alertname"]=="PaymentPoolExhausted" and a["state"]=="firing" for a in x["data"]["alerts"]))
                am_alerts=until(lambda:get(ALERT+"/api/v2/alerts"),lambda x:bool(active_alerts(x)))
            else:
                time.sleep(6)
                prom_alerts=get(PROM+"/api/v1/alerts"); am_alerts=get(ALERT+"/api/v2/alerts")
                assert not any(a["labels"]["alertname"]=="PaymentPoolExhausted" for a in prom_alerts["data"]["alerts"])
                assert not active_alerts(am_alerts)
            save("prometheus-alerts.json",prom_alerts); save("alertmanager.json",am_alerts)
            trace_data=[]
            for tid in traces:
                payload=until(lambda:get(JAEGER+"/api/traces/"+tid),lambda x:bool(x.get("data")),timeout=30)
                spans=payload["data"][0]["spans"]
                assert any(s["traceID"]==tid and s["operationName"]=="POST /pay" and any(t["key"]=="git.commit" and t["value"]==sha for t in s["tags"]) for s in spans)
                trace_data.append(payload)
            save("traces.json",trace_data)
            result={"release":sha,"codes":codes,"pool_used":expected,"alert_firing":fault,"trace_count":len(trace_data),"source_exact":True,"metric_evidence_id":metrics["evidence_id"],"metric_scope_freshness_passed":True,"passed":True}
            if live:
                from lab.agent import investigate
                agent=investigate(gateway)
                save("agent-rca.json",agent)
                save("agent-evidence.json",list(gateway.items.values()))
                save("agent-tool-calls.json",gateway.calls)
                grade=gateway.grade(agent)
                save("agent-grade.json",grade)
                result["agent_grade"]=grade
            save("result.json",result); return result
        except Exception as exc:
            save("failure.json",{"error":type(exc).__name__,"message":str(exc)[:2000]})
            if isinstance(exc,subprocess.CalledProcessError): (out/"command-error.log").write_text(exc.stdout or "")
            raise
        finally:
            try: (out/"compose.log").write_text(command("logs","--no-color",check=False,timeout=30))
            finally: (out/"cleanup.log").write_text(command("down","-v","--remove-orphans",timeout=90))

def run(out,rounds,live=False):
    out=Path(out); out.mkdir(parents=True,exist_ok=True); results=[]
    for index in range(rounds):
        runs={ref:trial(ref,out/f"round-{index+1}"/ref,live=live and index==0 and ref=="v2") for ref in ("v1","v2","v3")}
        results.append(runs)
    report={"case":"INC-0001","rounds":results,"passed":True,"limitations":["pre-authored control","public fixture","single-service real OTel spans, not a multi-service distributed trace","no live model or dynamic Agent repair","local image ID, not registry digest"]}
    (out/"summary.json").write_text(json.dumps(report,indent=2))
    print(json.dumps({"passed":True,"rounds":len(results)}))
    if live:
        grade=results[0]["v2"]["agent_grade"]
        if grade["agent_status"]!="Probable" or not grade["coverage_gate"]: raise SystemExit("Live evaluation BLOCKED or evidence gate not satisfied")

if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("--out",default=".run/standard"); p.add_argument("--rounds",type=int,choices=(1,3),default=3); p.add_argument("--live",action="store_true"); a=p.parse_args()
    run(a.out,a.rounds,a.live)
