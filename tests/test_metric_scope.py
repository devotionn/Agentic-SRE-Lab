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
