"""Scoped read-only live evidence adapter. Trusted controller owns Docker and Git."""
import copy, hashlib, json, math, re, subprocess, time, uuid
from pathlib import Path
from lab.evidence import canonical, EvidenceSeal
from standard.metric_scope import REQUIRED_METRICS, SCOPE, assess

AGENT_CALL_LIMIT=12
POLL_CALL_LIMIT=16

TOOLS={"query_metrics","query_logs","query_traces","resolve_release_commit","search_versioned_source"}
class StandardGateway:
    def __init__(self, root, manifest, out, start, end, trace_ids, metric, get, log_reader):
        self.root=Path(root); self.manifest=dict(manifest)
        self.raw=Path(out); self.raw.mkdir(parents=True,exist_ok=True)
        if not all(type(t) in (int,float) and math.isfinite(t) for t in (start,end)) or start>end:
            raise ValueError("invalid event time window")
        self.start=start; self.end=end; self.trace_ids=tuple(trace_ids)
        self.metric=metric; self.get=get; self.log_reader=log_reader
        self.incident="INC-"+uuid.uuid4().hex
        self.items={}; self.calls=[]; self.poll_calls=[]; self._seal=EvidenceSeal()
        self._attempts={"monitor_poll":0,"agent":0}
        self.metric_scope=SCOPE; self._metric_evaluation=None
        self._accepted_metric_id=None; self._accepted_samples=None
        self.sha=self.manifest["git_commit"]
        if not re.fullmatch(r"[0-9a-f]{40}",self.sha): raise ValueError("invalid SHA")
        if not all(re.fullmatch(r"[0-9a-f]{32}",tid) for tid in self.trace_ids): raise ValueError("invalid trace IDs")
    def collect(self, tool):
        """Agent-facing collection; only the trusted monitor can commit a snapshot."""
        return self._collect(tool, "agent")

    def poll_metric_snapshot(self, expected):
        """Probe until all business expectations hold, then commit exactly once."""
        if self._accepted_metric_id is not None:
            key=self._accepted_metric_id
            if not self.validate([key]):
                return None
            item=self.items[key]
            return item if {n:s["value"] for n,s in item["selected_samples"].items()}==expected else None
        if time.time()>self.end+self.metric_scope.post_event_grace:
            raise ValueError("monitor polling deadline exceeded")
        item=self._collect("query_metrics", "monitor_poll")
        key=item["evidence_id"]
        if not self._validate_record(key, allow_pending_poll=True):
            return None
        values={n:s["value"] for n,s in item["selected_samples"].items()}
        item["business_expected_values"]=copy.deepcopy(expected)
        if values!=expected:
            item.update(poll_acceptance="rejected",business_expectation_status="mismatch",
                        evidence_applicability="rejected",rejection_reasons=["business_expectation_not_met"])
            self._seal.seal(key,item,canonical(item["structured_payload"]))
            self.poll_calls[-1].update(poll_acceptance="rejected",business_expectation_status="mismatch")
            return None
        item.update(poll_acceptance="accepted",business_expectation_status="matched")
        self._seal.seal(key,item,canonical(item["structured_payload"]))
        self._metric_evaluation=item["query_evaluation_time"]
        self._accepted_metric_id=key
        self._accepted_samples=copy.deepcopy(item["selected_samples"])
        self.poll_calls[-1].update(poll_acceptance="accepted",business_expectation_status="matched")
        return item

    def _collect(self, tool, purpose):
        if tool not in TOOLS: raise PermissionError("denied")
        calls=self.poll_calls if purpose=="monitor_poll" else self.calls
        limit=POLL_CALL_LIMIT if purpose=="monitor_poll" else AGENT_CALL_LIMIT
        if self._attempts[purpose]>=limit: raise ValueError(f"{purpose} budget exhausted")
        self._attempts[purpose]+=1
        call={"tool":tool,"status":"started","purpose":purpose}
        calls.append(call)
        evaluation=None
        collected=None
        validation={}
        try:
            if tool=="query_metrics":
                evaluation=self._metric_evaluation
                if evaluation is None:
                    evaluation=time.time()
                payload={}
                for name in REQUIRED_METRICS:
                    try:
                        payload[name]=self.metric(name,evaluation)
                    except (OSError,ValueError,KeyError,TypeError) as exc:
                        payload[name]={"error_type":type(exc).__name__}
                collected=time.time()
                validation=assess(payload,self.metric_scope,self.start,self.end,evaluation,collected)
                if purpose=="monitor_poll" and collected>self.end+self.metric_scope.post_event_grace:
                    validation.update(evidence_applicability="rejected",rejection_reasons=[
                        *validation["rejection_reasons"],"monitor_collection_deadline_exceeded"])
                if (self._accepted_samples is not None and validation["evidence_applicability"]=="applicable"
                        and validation["selected_samples"]!=self._accepted_samples):
                    validation.update(evidence_applicability="rejected",rejection_reasons=["pinned_snapshot_changed"])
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

        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
            if tool!="query_metrics" or not isinstance(locals().get("payload"),dict) or str(exc)=="evidence too large":
                payload={"error_type":type(exc).__name__}
            status="failed"; raw=canonical(payload)
            validation={"scope_validation":"not_verified","freshness_validation":"not_verified",
                        "evidence_applicability":"rejected","rejection_reasons":[str(exc)]}
        key="E-"+uuid.uuid4().hex
        digest=hashlib.sha256(raw).hexdigest()
        (self.raw/(key+".json")).write_bytes(raw)
        item={"evidence_id":key,"incident_id":self.incident,"source":tool,"evidence_type":tool,"query_parameters":{"service":"payment"},"observed_at":self.end,"collected_at":collected if collected is not None else time.time(),"time_window":[self.start,self.end],"release_id":self.sha,"raw_artifact_uri":key+".json","content_hash":digest,"collection_status":status,"structured_payload":json.loads(raw),"provenance":"isolated compose live query","limitations":"single service; metrics cumulative within isolated deployment"}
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
        item["collection_purpose"]=purpose
        if purpose=="monitor_poll":
            item["poll_acceptance"]="pending" if item["evidence_applicability"]=="applicable" else "rejected"
            item["business_expectation_status"]="not_evaluated"
        self._seal.seal(key,item,raw)
        self.items[key]=item; call.update(status=status,evidence_id=key)
        if purpose=="monitor_poll":
            call.update(poll_acceptance=item["poll_acceptance"],business_expectation_status=item["business_expectation_status"])
        return item

    def _validate_record(self, key, allow_pending_poll=False):
        e=self.items.get(key)
        if not e: return False
        reason=self._seal.check(key,e,self.raw/(key+".json"))
        if reason:
            if isinstance(e,dict):
                e.update(integrity_status="failed",evidence_applicability="rejected",rejection_reasons=[reason])
            return False
        if e["incident_id"]!=self.incident or e["release_id"]!=self.sha: return False
        if e["collection_status"]!="ok" or e["evidence_applicability"]!="applicable": return False
        if e["collection_purpose"]=="monitor_poll":
            allowed=("accepted","pending") if allow_pending_poll else ("accepted",)
            if e["poll_acceptance"] not in allowed: return False
        if e["source"]=="query_metrics":
            checked=assess(e["structured_payload"],self.metric_scope,self.start,self.end,
                           e["query_evaluation_time"],e["collected_at"])
            if checked["evidence_applicability"]!="applicable" or checked["selected_samples"]!=e["selected_samples"]:
                return False
        return True

    def validate(self, ids):
        if not isinstance(ids,(list,tuple)) or not ids or not all(isinstance(i,str) for i in ids): return False
        return all(self._validate_record(key) for key in ids)
    def grade(self, report):
        ids=report.get("evidence_ids",[])
        valid=self.validate(ids)
        kinds={self.items[k]["source"] for k in ids} if valid else set()
        anchor_valid=self._accepted_metric_id is not None and self.validate([self._accepted_metric_id])
        metrics_at_anchor=valid and anchor_valid and all(
            self.items[k]["query_evaluation_time"]==self._metric_evaluation
            and self.items[k]["selected_samples"]==self._accepted_samples
            for k in ids if self.items[k]["source"]=="query_metrics")
        return {"agent_status":report.get("status"),"citations_valid":valid,
                "evidence_sources":sorted(kinds),"metric_anchor_valid":bool(anchor_valid),
                "coverage_gate":metrics_at_anchor and {"query_metrics","search_versioned_source","resolve_release_commit"}.issubset(kinds)
                and bool(kinds & {"query_logs","query_traces"}),
                "limitations":"citation coverage is not semantic RCA accuracy; expert review required"}
