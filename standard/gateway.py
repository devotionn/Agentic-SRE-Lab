"""Scoped read-only live evidence adapter. Trusted controller owns Docker and Git."""
import hashlib, json, re, subprocess, time, uuid
from pathlib import Path
from lab.evidence import canonical

TOOLS={"query_metrics","query_logs","query_traces","resolve_release_commit","search_versioned_source"}
class StandardGateway:
    def __init__(self, root, manifest, out, start, end, trace_ids, metric, get, log_reader):
        self.root=Path(root); self.manifest=dict(manifest)
        self.raw=Path(out); self.raw.mkdir(parents=True,exist_ok=True)
        self.start=start; self.end=end; self.trace_ids=tuple(trace_ids)
        self.metric=metric; self.get=get; self.log_reader=log_reader
        self.incident="INC-"+uuid.uuid4().hex
        self.items={}; self.calls=[]
        self.sha=self.manifest["git_commit"]
        if not re.fullmatch(r"[0-9a-f]{40}",self.sha): raise ValueError("invalid SHA")
        if not all(re.fullmatch(r"[0-9a-f]{32}",tid) for tid in self.trace_ids): raise ValueError("invalid trace IDs")
    def collect(self, tool):
        if tool not in TOOLS: raise PermissionError("denied")
        if len(self.calls)>=12: raise ValueError("budget exhausted")
        try:
            if tool=="query_metrics":
                payload={n:self.metric(n) for n in ("payment_requests_total","payment_errors_total","payment_pool_used","payment_pool_capacity")}
                if not all(x.get("status")=="success" and x["data"]["result"] for x in payload.values()): raise ValueError("missing metric sample")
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
        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
            payload={"error_type":type(exc).__name__}; status="failed"; raw=canonical(payload)
        key="E-"+uuid.uuid4().hex
        digest=hashlib.sha256(raw).hexdigest()
        (self.raw/(key+".json")).write_bytes(raw)
        item={"evidence_id":key,"incident_id":self.incident,"source":tool,"evidence_type":tool,"query_parameters":{"service":"payment"},"observed_at":self.end,"collected_at":time.time(),"time_window":[self.start,self.end],"release_id":self.sha,"raw_artifact_uri":key+".json","content_hash":digest,"collection_status":status,"structured_payload":payload,"provenance":"isolated compose live query","limitations":"single service; metrics cumulative within isolated deployment"}
        self.items[key]=item; self.calls.append({"tool":tool,"status":status,"evidence_id":key})
        return item
    def validate(self, ids):
        if not ids or not all(isinstance(i,str) for i in ids): return False
        for key in ids:
            e=self.items.get(key)
            if not e or e["incident_id"]!=self.incident or e["release_id"]!=self.sha or e["collection_status"]!="ok": return False
            try: raw=(self.raw/(key+".json")).read_bytes()
            except OSError: return False
            if hashlib.sha256(raw).hexdigest()!=e["content_hash"] or raw!=canonical(e["structured_payload"]): return False
        return True
    def grade(self, report):
        ids=report.get("evidence_ids",[])
        valid=self.validate(ids)
        kinds={self.items[k]["source"] for k in ids} if valid else set()
        return {"agent_status":report.get("status"),"citations_valid":valid,"evidence_sources":sorted(kinds),"coverage_gate":valid and {"query_metrics","search_versioned_source","resolve_release_commit"}.issubset(kinds) and bool(kinds & {"query_logs","query_traces"}),"limitations":"citation coverage is not semantic RCA accuracy; expert review required"}
