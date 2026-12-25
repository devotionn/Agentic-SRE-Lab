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
