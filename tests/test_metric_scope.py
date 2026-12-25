"""Regression contract: raw Prometheus matrix samples, never evaluation timestamps."""
import copy
import pytest
from standard.gateway import StandardGateway

NAMES = ("payment_requests_total", "payment_errors_total", "payment_pool_used", "payment_pool_capacity")
START, END, EVAL = 100.0, 102.0, 106.0

def response(name, *, job="payment", instance="payment:8080", sample=104.0, value="4"):
    return {"status":"success", "data":{"resultType":"matrix", "result":[
        {"metric":{"__name__":name,"job":job,"instance":instance},"values":[[sample,value]]}
    ]}}

def evidence(tmp_path, monkeypatch, mutate=None):
    monkeypatch.setattr("standard.gateway.time.time", lambda: EVAL)
    payload = {name:response(name) for name in NAMES}
    if mutate: mutate(payload)
    g = StandardGateway(tmp_path, {"git_commit":"a"*40}, tmp_path/"raw", START, END, [],
                        lambda name,*args: copy.deepcopy(payload[name]), None, None)
    return g, g.collect("query_metrics")

def row(p):
    return p[NAMES[0]]["data"]["result"][0]

@pytest.mark.parametrize("case,mutate,accepted", [
    ("correct", None, True),
    ("wrong_instance", lambda p: row(p)["metric"].update(instance="other:8080"), False),
    ("wrong_job", lambda p: row(p)["metric"].update(job="other"), False),
    ("wrong_name", lambda p: row(p)["metric"].update(__name__="wrong"), False),
    ("empty", lambda p: p[NAMES[0]]["data"].update(result=[]), False),
    ("stale", lambda p: row(p).update(values=[[EVAL-3600,"4"]]), False),
    ("future", lambda p: row(p).update(values=[[EVAL+1,"4"]]), False),
    ("boundary_end", lambda p: row(p).update(values=[[END,"4"]]), True),
    ("boundary_before_end", lambda p: row(p).update(values=[[END-0.001,"4"]]), False),
    ("boundary_eval", lambda p: row(p).update(values=[[EVAL,"4"]]), True),
    ("missing_label", lambda p: row(p)["metric"].pop("job"), False),
    ("mixed", lambda p: p[NAMES[0]]["data"]["result"].append(response(NAMES[0],instance="other")["data"]["result"][0]), False),
    ("duplicate", lambda p: p[NAMES[0]]["data"]["result"].append(copy.deepcopy(row(p))), False),
    ("missing_required", lambda p: p[NAMES[-1]]["data"].update(result=[]), False),
    ("nan", lambda p: row(p).update(values=[[104,"NaN"]]), False),
    ("infinity", lambda p: row(p).update(values=[[104,"+Inf"]]), False),
    ("evaluation_not_sample", lambda p: p[NAMES[0]]["data"].update(resultType="vector",result=[{"metric":row(p)["metric"],"value":[EVAL,"4"]}]), False),
    ("historical_samples", lambda p: row(p).update(values=[[99,"1"],[104,"4"]]), True),
    ("duplicate_sample_time", lambda p: row(p).update(values=[[104,"1"],[104,"4"]]), False),
])
def test_metric_contract(tmp_path, monkeypatch, case, mutate, accepted):
    g,e = evidence(tmp_path, monkeypatch, mutate)
    assert g.validate([e["evidence_id"]]) is accepted

def test_tamper(tmp_path, monkeypatch):
    g,e = evidence(tmp_path, monkeypatch)
    assert g.validate([e["evidence_id"]])
    (g.raw/e["raw_artifact_uri"]).write_text("tampered")
    assert not g.validate([e["evidence_id"]])

def test_rejected_payload_retained(tmp_path, monkeypatch):
    g,e=evidence(tmp_path,monkeypatch,lambda p:row(p)["metric"].update(instance="wrong"))
    assert e["collection_status"]=="ok"
    assert e["integrity_status"]=="verified"
    assert e["scope_validation"]=="failed"
    assert e["evidence_applicability"]=="rejected"
    assert e["rejection_reasons"]
    assert (g.raw/e["raw_artifact_uri"]).exists()
    assert not g.validate([e["evidence_id"]])

def test_pinned_query_time_and_no_model_path(tmp_path, monkeypatch):
    from standard.experiment import metric_snapshot
    clock=[EVAL]
    queries=[]
    monkeypatch.setattr("standard.gateway.time.time",lambda:clock[0])
    def query(name,at):
        queries.append(at)
        return response(name)
    g=StandardGateway(tmp_path,{"git_commit":"a"*40},tmp_path/"raw",START,END,[],query,None,None)
    normal=metric_snapshot(g,{n:4 for n in NAMES})
    assert normal and normal["query_parameters"]["query_evaluation_time"]==EVAL
    clock[0]+=120
    live=g.collect("query_metrics")
    assert g.validate([normal["evidence_id"],live["evidence_id"]])
    assert queries==[EVAL]*8

def test_no_model_integration_rejects_wrong_scope(tmp_path,monkeypatch):
    from standard.experiment import metric_snapshot
    g,e=evidence(tmp_path,monkeypatch,lambda p:row(p)["metric"].update(instance="other"))
    assert metric_snapshot(g,{n:4 for n in NAMES}) is None
    assert not g.grade({"status":"Probable","evidence_ids":[e["evidence_id"]]})["coverage_gate"]

def test_model_protocol_cannot_pass_insufficient_coverage(tmp_path,monkeypatch):
    import io,json
    from lab.agent import investigate
    g,e=evidence(tmp_path,monkeypatch)
    # Exercise real Agent decision validation without network or paid model.
    for name,value in {"SRE_MODEL_API_KEY":"fake","SRE_MODEL_URL":"https://invalid.example","SRE_MODEL_ID":"stub"}.items():
        monkeypatch.setenv(name,value)
    answer={"status":"Probable","evidence_ids":[e["evidence_id"]]}
    monkeypatch.setattr("lab.agent.urlopen",lambda *a,**kw:io.BytesIO(json.dumps({
        "choices":[{"message":{"content":json.dumps(answer)}}]}).encode()))
    assert investigate(g)["status"]=="Unknown"

def test_query_uses_raw_range_selector_and_explicit_time(monkeypatch):
    from standard import experiment
    from urllib.parse import parse_qs,urlparse
    seen=[]
    monkeypatch.setattr(experiment,"get",lambda url:seen.append(parse_qs(urlparse(url).query)) or {})
    experiment.metric(NAMES[0],EVAL)
    assert seen==[{"query":[NAMES[0]+"[15s]"],"time":[str(EVAL)]}]

def test_digest_cannot_be_replaced_with_raw_payload(tmp_path,monkeypatch):
    import hashlib
    from lab.evidence import canonical
    g,e=evidence(tmp_path,monkeypatch)
    e["structured_payload"][NAMES[0]]["data"]["result"][0]["values"][0][1]="999"
    raw=canonical(e["structured_payload"])
    e["content_hash"]=hashlib.sha256(raw).hexdigest()
    (g.raw/e["raw_artifact_uri"]).write_bytes(raw)
    assert not g.validate([e["evidence_id"]])
    assert e["integrity_status"]=="failed"

def test_scope_configuration_matches_prometheus():
    from pathlib import Path
    from standard.metric_scope import SCOPE
    config=(Path(__file__).resolve().parents[1]/"standard/prometheus.yml").read_text()
    assert f"scrape_interval: {SCOPE.scrape_interval:g}s" in config
    assert f"job_name: {SCOPE.job}" in config
    assert f'targets: ["{SCOPE.instance}"]' in config

def test_sample_times_not_query_time(tmp_path,monkeypatch):
    g,e=evidence(tmp_path,monkeypatch)
    assert e["event_time_window"]==[START,END]
    assert e["query_evaluation_time"]==EVAL
    assert e["collected_at"]==EVAL
    assert e["observed_at"]==104
    assert all(s["sample_time"]==104 for s in e["selected_samples"].values())
