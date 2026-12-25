"""Independent regression tests for Agentic-SRE-Lab #2, d463327.
From repository root: python -m pytest -q /path/to/test_sre_review.py
Acceptance tests. Failures at reviewed HEAD are intentional findings.
"""
from standard.experiment import metric_snapshot
from standard.gateway import StandardGateway
from standard.metric_scope import REQUIRED_METRICS
import pytest

EXPECTED = dict(zip(REQUIRED_METRICS, [8, 4, 4, 4], strict=True))


def make_gateway(tmp_path, monkeypatch, mode="ok"):
    now = [106.0]
    monkeypatch.setattr("standard.gateway.time.time", lambda: now[0])

    def read(name, at):
        value = EXPECTED[name]
        if mode == "lag" and name == "payment_requests_total" and at < 108:
            value = 7
        labels = {"job": "payment", "instance": "payment:8080", "__name__": name}
        if mode == "wrong" and name == "payment_errors_total":
            labels["instance"] = "other:8080"
        stamp = 101 if mode == "stale" else at - 1
        rows = [{"metric": labels, "values": [[stamp, str(value)]]}]
        return {"status": "success", "data": {"resultType": "matrix", "result": rows}}

    g = StandardGateway(tmp_path, {"git_commit": "a"*40}, tmp_path / "raw",
                        100, 102, [], read, None, None)
    return g, now


@pytest.mark.parametrize("mode,ok", [("ok", True), ("stale", False), ("wrong", False)])
def test_controls(tmp_path, monkeypatch, mode, ok):
    gateway, _ = make_gateway(tmp_path, monkeypatch, mode)
    assert (metric_snapshot(gateway, EXPECTED) is not None) == ok


def test_retry_advances_until_expected_then_pins(tmp_path, monkeypatch):
    gateway, clock = make_gateway(tmp_path, monkeypatch, "lag")
    assert metric_snapshot(gateway, EXPECTED) is None
    clock[0] = 108
    accepted = metric_snapshot(gateway, EXPECTED)
    assert accepted is not None, "Retry must see the later 8-request snapshot"
    clock[0] = 300
    assert gateway.collect("query_metrics")["query_evaluation_time"] == 108


def test_inconsistent_time_metadata_not_accepted(tmp_path, monkeypatch):
    gateway, _ = make_gateway(tmp_path, monkeypatch)
    item = metric_snapshot(gateway, EXPECTED)
    key = item["evidence_id"]
    item["observed_at"] = 1
    item["event_time_window"] = [0, 1]
    item["query_evaluation_time"] = 1
    valid = gateway.validate([key])
    # Either reject the inconsistent record or return the authoritative metadata.
    saved = gateway.items[key]
    if valid:
        assert saved["observed_at"] == 105
        assert saved["event_time_window"] == [100, 102]
        assert saved["query_evaluation_time"] == 106
