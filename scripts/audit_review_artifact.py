"""Independent, offline audit of a standard-infrastructure artifact ZIP.

Uses only Python stdlib, intentionally does not import the gateway/assessor.
Checks archived raw evidence + metadata + business expectations + poll ledger;
not a signature of the ZIP itself. Run on a trusted CI artifact download.
"""
import argparse
import hashlib
import json
import xml.etree.ElementTree as ET
from zipfile import ZipFile


def audit(path, expected_tests=62):
    with ZipFile(path) as archive:
        names = archive.namelist()
        suites = [suite for name in names if name.endswith("standard-gateway-junit.xml")
                  for suite in ET.fromstring(archive.read(name)).iter("testsuite")]
        assert suites and sum(int(s.attrib["tests"]) for s in suites) == expected_tests
        assert all(s.attrib["failures"] == s.attrib["errors"] == s.attrib["skipped"] == "0" for s in suites)
        summary = [n for n in names if n.endswith("summary.json") and "standard" in n]
        assert len(summary) == 1
        report = json.loads(archive.read(summary[0]))
        assert report["passed"] and len(report["rounds"]) == 3
        results = [n for n in names if n.endswith("/result.json") and "round-" in n]
        assert len(results) == 9
        samples = polls = rejected = 0
        for name in sorted(results):
            prefix = name.rsplit("/", 1)[0]
            read = lambda filename: json.loads(archive.read(prefix + "/" + filename))
            result = read("result.json")
            fault = prefix.endswith("/v2")
            assert result["passed"] and result["metric_scope_freshness_passed"]
            assert result["codes"] == ([200]*4+[503]*4 if fault else [200]*8)
            assert result["pool_used"] == (4 if fault else 0)
            assert result["alert_firing"] == fault and result["trace_count"] == 8 and result["source_exact"]
            items = read("metric-evidence.json")
            calls = read("metric-tool-calls.json")
            assert len(items) == len(calls) <= 16
            assert all(call["purpose"] == "monitor_poll" for call in calls)
            assert [e["evidence_id"] for e in items] == [c["evidence_id"] for c in calls]
            accepted = [e for e in items if e["poll_acceptance"] == "accepted"]
            assert len(accepted) == 1 and accepted[0] is items[-1]
            for item, call in zip(items, calls, strict=True):
                raw = archive.read(prefix + "/agent-raw/" + item["raw_artifact_uri"])
                assert hashlib.sha256(raw).hexdigest() == item["content_hash"]
                assert json.loads(raw) == item["structured_payload"]
                assert item["collection_purpose"] == "monitor_poll"
                assert call["poll_acceptance"] == item["poll_acceptance"]
                assert call["business_expectation_status"] == item["business_expectation_status"]
                assert item["time_window"] == item["event_time_window"]
                assert item["query_parameters"]["query_evaluation_time"] == item["query_evaluation_time"]
                if item["poll_acceptance"] != "accepted":
                    assert item["poll_acceptance"] == "rejected" and item["evidence_applicability"] == "rejected"
                    assert item["rejection_reasons"]
                    rejected += 1
            e = accepted[0]
            assert e["evidence_id"] == result["metric_evidence_id"]
            assert e["collection_status"] == "ok" and e["integrity_status"] == "verified"
            assert e["scope_validation"] == e["freshness_validation"] == "passed"
            assert e["evidence_applicability"] == "applicable" and not e["rejection_reasons"]
            assert e["business_expectation_status"] == "matched"
            expected = {"payment_requests_total":8, "payment_errors_total":4 if fault else 0,
                        "payment_pool_used":4 if fault else 0, "payment_pool_capacity":4}
            assert e["business_expected_values"] == expected
            payload = e["structured_payload"]
            assert set(payload) == set(expected)
            start, end = e["event_time_window"]
            evaluation = e["query_evaluation_time"]
            assert start <= end <= evaluation <= e["collected_at"] <= end+12
            latest = []
            for metric, expected_value in expected.items():
                data = payload[metric]["data"]
                assert data["resultType"] == "matrix" and len(data["result"]) == 1
                row = data["result"][0]
                assert row["metric"] == {"__name__":metric,"job":"payment","instance":"payment:8080"}
                ts, value = row["values"][-1]
                assert end <= ts <= evaluation and evaluation-ts <= 6
                assert float(value) == expected_value
                assert e["selected_samples"][metric] == {"sample_time":ts,"value":float(value)}
                latest.append(ts)
                samples += 1
            assert e["observed_at"] == max(latest)
            polls += len(calls)
            print(prefix, "PASS", "polls", len(calls), "rejected", len(calls)-1)
        print(f"PASS: {len(results)} trials, {samples} accepted metric samples, "
              f"{polls} polls, {rejected} rejected polls, {expected_tests} JUnit tests")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_zip")
    parser.add_argument("--expected-tests", type=int, default=62)
    args = parser.parse_args()
    audit(args.artifact_zip, args.expected_tests)
