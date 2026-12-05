import hashlib, json
from pathlib import Path
import pytest
from standard.gateway import StandardGateway

def test_standard_gateway_scoping_and_tamper(tmp_path):
    sha="a"*40; tid="b"*32
    log=json.dumps({"git_commit":sha,"trace_id":tid,"observed_at":1,"status":503,"error":"pool_acquire_timeout","secret":"not exposed"})
    outside=json.dumps({"git_commit":sha,"trace_id":tid,"observed_at":10,"status":500})
    gateway=StandardGateway(tmp_path,{"git_commit":sha},tmp_path/"raw",0,2,[tid],lambda n:{},lambda tid:{},lambda:log+"\n"+outside)
    evidence=gateway.collect("query_logs")
    assert evidence["collection_status"]=="ok"
    assert len(evidence["structured_payload"])==1
    assert "secret" not in evidence["structured_payload"][0]
    assert gateway.validate([evidence["evidence_id"]])
    assert not gateway.validate(["invented"])
    assert not gateway.grade({"status":"Probable","evidence_ids":[evidence["evidence_id"]]})["coverage_gate"]
    with pytest.raises(PermissionError): gateway.collect("execute_shell")
    (gateway.raw/evidence["raw_artifact_uri"]).write_text("tampered")
    assert not gateway.validate([evidence["evidence_id"]])

def test_failed_query_not_empty_success(tmp_path):
    gateway=StandardGateway(tmp_path,{"git_commit":"a"*40},tmp_path/"raw",0,2,[],lambda n:{},lambda tid:{},lambda:"")
    evidence=gateway.collect("query_metrics")
    assert evidence["collection_status"]=="failed"
    assert not gateway.validate([evidence["evidence_id"]])
