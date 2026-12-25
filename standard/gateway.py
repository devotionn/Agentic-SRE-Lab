"""Scoped read-only live evidence adapter. Trusted controller owns Docker and Git."""
import hashlib, json, re, subprocess, time, uuid
from pathlib import Path
from lab.evidence import canonical
from standard.metric_scope import REQUIRED_METRICS, SCOPE, assess

TOOLS={"query_metrics","query_logs","query_traces","resolve_release_commit","search_versioned_source"}
class StandardGateway:
    def __init__(self, root, manifest, out, start, end, trace_ids, metric, get, log_reader):
        self.root=Path(root); self.manifest=dict(manifest)
        self.raw=Path(out); self.raw.mkdir(parents=True,exist_ok=True)
        self.start=start; self.end=end; self.trace_ids=tuple(trace_ids)
        self.metric=metric; self.get=get; self.log_reader=log_reader
        self.incident="INC-"+uuid.uuid4().hex
        self.items={}; self.calls=[]; self._digests={}; self._metric_checks={}
        self.metric_scope=SCOPE; self._metric_evaluation=None
        self.sha=self.manifest["git_commit"]
        if not re.fullmatch(r"[0-9a-f]{40}",self.sha): raise ValueError("invalid SHA")
        if not all(re.fullmatch(r"[0-9a-f]{32}",tid) for tid in self.trace_ids): raise ValueError("invalid trace IDs")
    def collect(self, tool):
        if tool not in TOOLS: raise PermissionError("denied")
        if len(self.calls)>=12: raise ValueError("budget exhausted")
        evaluation=None
        validation={}
        try:
            if tool=="query_metrics":
                evaluation=self._metric_evaluation
                if evaluation is None:
                    evaluation=min(time.time(),self.end+self.metric_scope.post_event_grace)
                payload={}
                for name in REQUIRED_METRICS:
                    try:
                        payload[name]=self.metric(name,evaluation)
                    except (OSError,ValueError,KeyError,TypeError) as exc:
                        payload[name]={"error_type":type(exc).__name__}
                validation=assess(payload,self.metric_scope,self.start,self.end,evaluation,time.time())
                if not any(isinstance(x,dict) and x.get("status")=="success" for x in payload.values()):
                    raise ValueError("metric collection failed")
            elif tool=="query_logs":
                payload=[]
                for line in self.log_reader().splitlines():
                    try: row=json.loads(line)
                    except ValueError: continue
                    if isinstance(row,dict) and row.get("git_commit")==self.sha and row.get("trace_id") in self.trace_ids and self.start<=row.get("observed_at",0)<=self.end:
                        payload.append({k:row.get(k) for k in ("trace_id","span_id","service_name","git_commit","observed_at","duration_ms","status","error")})
                if not payload: raise ValueError("no correlated logs")
            elif tool=="query_traces":
                payload=[]
                for tid in self.trace_ids[:8]:
                    trace=self.get(tid)
                    for item in trace.get("data",[]):
                        for span in item.get("spans",[]):
                            if span.get("traceID")==tid and any(t.get("key")=="git.commit" and t.get("value")==self.sha for t in span.get("tags",[])):
                                payload.append({k:span.get(k) for k in ("traceID","spanID","operationName","startTime","duration","tags")})
                if not payload: raise ValueError("no correlated traces")
            elif tool=="resolve_release_commit":
                payload={k:self.manifest.get(k) for k in ("release_id","service_name","git_commit","image_id","source_sha256","deployed_at","environment")}
            else:
                source=subprocess.check_output(["git","show",self.sha+":standard/service/payment.py"],cwd=self.root,timeout=5)
                if hashlib.sha256(source).hexdigest()!=self.manifest["source_sha256"]: raise ValueError("source hash mismatch")
                payload=source.decode()
            raw=canonical(payload)
            if len(raw)>60000: raise ValueError("evidence too large")
            status="ok"
            if tool=="query_metrics":
                if not all(isinstance(x,dict) and x.get("status")=="success" for x in payload.values()):
                    status="partial"
                if status=="ok" and validation["evidence_applicability"]=="applicable":
                    self._metric_evaluation=evaluation
        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
            if tool!="query_metrics" or not isinstance(locals().get("payload"),dict) or str(exc)=="evidence too large":
                payload={"error_type":type(exc).__name__}
            status="failed"; raw=canonical(payload)
            validation={"scope_validation":"not_verified","freshness_validation":"not_verified",
                        "evidence_applicability":"rejected","rejection_reasons":[str(exc)]}
        key="E-"+uuid.uuid4().hex
        digest=hashlib.sha256(raw).hexdigest()
        (self.raw/(key+".json")).write_bytes(raw)
        item={"evidence_id":key,"incident_id":self.incident,"source":tool,"evidence_type":tool,"query_parameters":{"service":"payment"},"observed_at":self.end,"collected_at":time.time(),"time_window":[self.start,self.end],"release_id":self.sha,"raw_artifact_uri":key+".json","content_hash":digest,"collection_status":status,"structured_payload":payload,"provenance":"isolated compose live query","limitations":"single service; metrics cumulative within isolated deployment"}
        item.update({"integrity_status":"verified","scope_validation":"not_evaluated",
                     "freshness_validation":"not_evaluated","evidence_applicability":"applicable" if status=="ok" else "rejected",
                     "rejection_reasons":[] if status=="ok" else ["collection_failed"]})
        item.update(validation)
        if tool=="query_metrics":
            item["query_parameters"].update({"job":self.metric_scope.job,"instance":self.metric_scope.instance,
                "range_seconds":self.metric_scope.range_seconds,"query_evaluation_time":evaluation})
            item["event_time_window"]=[self.start,self.end]
            item["query_evaluation_time"]=evaluation
            item["observed_at"]=max((s["sample_time"] for s in item.get("selected_samples",{}).values()),default=None)
            item["limitations"]="isolated single-target cumulative post-event sample; not causal proof"
        self._digests[key]=digest
        if tool=="query_metrics":
            self._metric_checks[key]=(evaluation,item["collected_at"])
        self.items[key]=item; self.calls.append({"tool":tool,"status":status,"evidence_id":key})
        return item
    def validate(self, ids):
        if not ids or not all(isinstance(i,str) for i in ids): return False
        for key in ids:
            e=self.items.get(key)
            if not e or e["incident_id"]!=self.incident or e["release_id"]!=self.sha: return False
            try: raw=(self.raw/(key+".json")).read_bytes()
            except OSError:
                e.update(integrity_status="failed",evidence_applicability="rejected",rejection_reasons=["raw_artifact_missing"])
                return False
            if hashlib.sha256(raw).hexdigest()!=self._digests.get(key) or raw!=canonical(e["structured_payload"]) or e["content_hash"]!=self._digests.get(key):
                e.update(integrity_status="failed",evidence_applicability="rejected",rejection_reasons=["raw_artifact_tampered"])
                return False
            if e["collection_status"]!="ok" or e["evidence_applicability"]!="applicable": return False
            if e["source"]=="query_metrics":
                checked=assess(e["structured_payload"],self.metric_scope,self.start,self.end,
                               *self._metric_checks[key])
                if checked["evidence_applicability"]!="applicable":
                    e.update(checked)
                    return False
                e.update(checked)
        return True
    def grade(self, report):
        ids=report.get("evidence_ids",[])
        valid=self.validate(ids)
        kinds={self.items[k]["source"] for k in ids} if valid else set()
        return {"agent_status":report.get("status"),"citations_valid":valid,"evidence_sources":sorted(kinds),"coverage_gate":valid and {"query_metrics","search_versioned_source","resolve_release_commit"}.issubset(kinds) and bool(kinds & {"query_logs","query_traces"}),"limitations":"citation coverage is not semantic RCA accuracy; expert review required"}
