"""Additional independent-review boundary tests: no Docker or model needed."""
import copy
import hashlib
import json
import pytest
from lab.evidence import Gateway, canonical
from lab.experiment import ROOT, RELEASES
from standard.experiment import metric_snapshot
from standard.gateway import StandardGateway
from standard.metric_scope import REQUIRED_METRICS

EXPECTED = dict(zip(REQUIRED_METRICS, [8, 4, 4, 4], strict=True))

def gateway_for(tmp_path, monkeypatch, *, lag=False):
    clock=[106.0]
    queries=[]
    monkeypatch.setattr("standard.gateway.time.time", lambda:clock[0])
    def read(name, at):
        queries.append((name,at))
        val=7 if lag and name==REQUIRED_METRICS[0] and at<108 else EXPECTED[name]
        return {"status":"success","data":{"resultType":"matrix","result":[
            {"metric":{"__name__":name,"job":"payment","instance":"payment:8080"},
             "values":[[at-1,str(val)]]}]}}
    g=StandardGateway(tmp_path,{"git_commit":"a"*40},tmp_path/"raw",100,102,[],read,None,None)
    return g,clock,queries

def test_monitor_polling_does_not_consume_agent_budget(tmp_path,monkeypatch):
    g,clock,_=gateway_for(tmp_path,monkeypatch,lag=True)
    for _ in range(12):
        assert metric_snapshot(g,EXPECTED) is None
    clock[0]=108
    accepted=metric_snapshot(g,EXPECTED)
    assert accepted is not None
    for _ in range(12):
        assert g.validate([g.collect("query_metrics")["evidence_id"]])
    with pytest.raises(ValueError,match="budget"):
        g.collect("query_metrics")

@pytest.mark.parametrize("field,value",[
    ("observed_at",1),("collected_at",1),("time_window",[0,1]),
    ("event_time_window",[0,1]),("query_evaluation_time",1),
    ("query_parameters",{"job":"other"}),("source","query_logs"),
    ("evidence_type","query_logs"),("raw_artifact_uri","unrelated.json"),
    ("integrity_status","failed"),("selected_samples",{}),
    ("evidence_id","E-invented"),
])
def test_standard_metadata_tampering_fails_closed(tmp_path,monkeypatch,field,value):
    g,_,_=gateway_for(tmp_path,monkeypatch)
    e=metric_snapshot(g,EXPECTED); key=e["evidence_id"]
    e[field]=value
    assert not g.validate([key])
    assert not g.validate([key])  # Rejection is sticky.

def test_business_mismatch_cannot_be_cited(tmp_path,monkeypatch):
    g,clock,_=gateway_for(tmp_path,monkeypatch,lag=True)
    assert metric_snapshot(g,EXPECTED) is None
    rejected=next(iter(g.items))
    assert not g.validate([rejected])
    clock[0]=108
    assert metric_snapshot(g,EXPECTED) is not None
    assert not g.validate([rejected])

def test_direct_agent_collection_does_not_pin_monitor_time(tmp_path,monkeypatch):
    g,clock,_=gateway_for(tmp_path,monkeypatch,lag=True)
    e=g.collect("query_metrics")
    assert g.validate([e["evidence_id"]])
    clock[0]=108
    assert metric_snapshot(g,EXPECTED) is not None

def test_poll_after_grace_does_not_query(tmp_path,monkeypatch):
    g,clock,queries=gateway_for(tmp_path,monkeypatch)
    clock[0]=115
    try:
        result=metric_snapshot(g,EXPECTED)
    except ValueError:
        result=None
    assert result is None and not queries

def test_sqlite_gateway_public_metadata_tampering(tmp_path):
    g=Gateway(ROOT,{"git_commit":RELEASES["v2"]},tmp_path/"raw",
              "http://127.0.0.1:1",tmp_path/"missing",0,2,"review")
    e=g.collect("search_versioned_source")
    assert g.validate([e["evidence_id"]])
    e["observed_at"]=999
    assert not g.validate([e["evidence_id"]])

def test_sqlite_gateway_raw_and_public_hash_tampering(tmp_path):
    g=Gateway(ROOT,{"git_commit":RELEASES["v2"]},tmp_path/"raw",
              "http://127.0.0.1:1",tmp_path/"missing",0,2,"review")
    e=g.collect("search_versioned_source")
    e["structured_payload"]="fabricated code"
    raw=canonical(e["structured_payload"])
    e["content_hash"]=hashlib.sha256(raw).hexdigest()
    (g.raw/e["raw_artifact_uri"]).write_bytes(raw)
    assert not g.validate([e["evidence_id"]])

def test_both_budgets_independently_enforced(tmp_path,monkeypatch):
    from standard.gateway import POLL_CALL_LIMIT, AGENT_CALL_LIMIT
    g,clock,queries=gateway_for(tmp_path,monkeypatch,lag=True)
    for _ in range(POLL_CALL_LIMIT):
        assert metric_snapshot(g,EXPECTED) is None
    before=len(queries)
    g.poll_calls.clear()  # Exported audit list is not a trusted counter.
    with pytest.raises(ValueError,match="monitor_poll budget"):
        metric_snapshot(g,EXPECTED)
    assert len(queries)==before
    for _ in range(AGENT_CALL_LIMIT):
        assert g.collect("query_metrics")["collection_status"]=="ok"
    g.calls.clear()
    with pytest.raises(ValueError,match="agent budget"):
        g.collect("query_metrics")

def test_agent_exhaustion_does_not_block_monitor(tmp_path,monkeypatch):
    from standard.gateway import AGENT_CALL_LIMIT
    g,clock,_=gateway_for(tmp_path,monkeypatch,lag=True)
    for _ in range(AGENT_CALL_LIMIT):
        g.collect("query_metrics")
    clock[0]=108
    assert metric_snapshot(g,EXPECTED) is not None

def test_pinned_snapshot_change_rejected(tmp_path,monkeypatch):
    g,clock,_=gateway_for(tmp_path,monkeypatch)
    normal=metric_snapshot(g,EXPECTED)
    clock[0]=300
    adapter=g.metric
    def changed(name,at):
        response=adapter(name,at)
        if name==REQUIRED_METRICS[0]:
            response["data"]["result"][0]["values"][0][1]="9"
        return response
    g.metric=changed
    e=g.collect("query_metrics")
    assert e["query_evaluation_time"]==106
    assert e["rejection_reasons"]==["pinned_snapshot_changed"]
    assert not g.validate([e["evidence_id"]])
    assert g.validate([normal["evidence_id"]])

def test_monitor_does_not_repin_after_acceptance(tmp_path,monkeypatch):
    g,clock,queries=gateway_for(tmp_path,monkeypatch)
    first=metric_snapshot(g,EXPECTED)
    before=len(queries); clock[0]=300
    assert metric_snapshot(g,EXPECTED)["evidence_id"]==first["evidence_id"]
    assert metric_snapshot(g,{**EXPECTED,REQUIRED_METRICS[0]:9}) is None
    assert len(queries)==before

def test_collection_finishing_after_deadline_cannot_pin(tmp_path,monkeypatch):
    g,clock,_=gateway_for(tmp_path,monkeypatch)
    clock[0]=113
    adapter=g.metric
    def slow(name,at):
        out=adapter(name,at)
        if name==REQUIRED_METRICS[-1]: clock[0]=115
        return out
    g.metric=slow
    assert metric_snapshot(g,EXPECTED) is None
    e=next(iter(g.items.values()))
    assert "monitor_collection_deadline_exceeded" in e["rejection_reasons"]
    assert not g.validate([e["evidence_id"]])

def test_failed_collection_consumes_only_matching_budget(tmp_path,monkeypatch):
    g,_,_=gateway_for(tmp_path,monkeypatch)
    def failed(*args):
        raise OSError("fixture disconnect")
    g.metric=failed
    assert metric_snapshot(g,EXPECTED) is None
    assert len(g.poll_calls)==1 and len(g.calls)==0
    assert g.poll_calls[0]["status"]=="failed"
    assert g.collect("query_metrics")["collection_status"]=="failed"
    assert len(g.poll_calls)==1 and len(g.calls)==1

def test_grade_requires_committed_snapshot_and_matching_metrics(tmp_path,monkeypatch):
    g,clock,_=gateway_for(tmp_path,monkeypatch)
    tid="b"*32; g.trace_ids=(tid,)
    g.log_reader=lambda:json.dumps({"git_commit":g.sha,"trace_id":tid,"observed_at":101})
    source=b"fixture"; g.manifest["source_sha256"]=hashlib.sha256(source).hexdigest()
    monkeypatch.setattr("standard.gateway.subprocess.check_output",lambda *a,**kw:source)
    earlier=g.collect("query_metrics")
    other=[g.collect(tool)["evidence_id"] for tool in
           ("query_logs","resolve_release_commit","search_versioned_source")]
    assert not g.grade({"status":"Probable","evidence_ids":other+[earlier["evidence_id"]]})["coverage_gate"]
    clock[0]=108
    accepted=metric_snapshot(g,EXPECTED)
    assert not g.grade({"status":"Probable","evidence_ids":other+[earlier["evidence_id"]]})["coverage_gate"]
    assert g.grade({"status":"Probable","evidence_ids":other+[accepted["evidence_id"]]})["coverage_gate"]
    live=g.collect("query_metrics")
    assert g.grade({"status":"Probable","evidence_ids":other+[live["evidence_id"]]})["coverage_gate"]

def test_non_metric_metadata_sealed(tmp_path,monkeypatch):
    g,_,_=gateway_for(tmp_path,monkeypatch)
    e=g.collect("resolve_release_commit")
    assert g.validate([e["evidence_id"]])
    e["time_window"]=[0,1]
    assert not g.validate([e["evidence_id"]])

def test_restoring_tampered_raw_does_not_restore_trust(tmp_path,monkeypatch):
    g,_,_=gateway_for(tmp_path,monkeypatch)
    e=metric_snapshot(g,EXPECTED); key=e["evidence_id"]
    path=g.raw/e["raw_artifact_uri"]; raw=path.read_bytes()
    original=copy.deepcopy(e)
    path.write_bytes(b"tampered")
    assert not g.validate([key])
    path.write_bytes(raw); g.items[key]=original
    assert not g.validate([key])
