"""Trusted single-target scrape contract for the isolated Compose profile.

An instant query of a range selector returns a matrix with original sample
timestamps. Unlike instant-vector value timestamps, these are not query steps.
"""
import math
from dataclasses import dataclass

REQUIRED_METRICS = ("payment_requests_total", "payment_errors_total",
                    "payment_pool_used", "payment_pool_capacity")

@dataclass(frozen=True)
class MetricScope:
    # Mirrors standard/prometheus.yml; never inferred from query results.
    job: str = "payment"
    instance: str = "payment:8080"
    scrape_interval: float = 2.0
    post_event_grace: float = 12.0
    max_sample_age: float = 6.0
    range_seconds: int = 15

SCOPE = MetricScope()

def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("not a number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("nonfinite number")
    return result

def assess(payload, scope, start, end, evaluation, collected):
    scope_errors, freshness_errors, data_errors = [], [], []
    selected = {}
    if not (all(math.isfinite(t) for t in (start,end,evaluation,collected))
            and start <= end <= evaluation <= end + scope.post_event_grace
            and evaluation <= collected):
        freshness_errors.append("evaluation_outside_event_window")
    for name in REQUIRED_METRICS:
        try:
            response = payload[name]
            if response["status"] != "success" or response["data"]["resultType"] != "matrix":
                raise ValueError("expected successful raw-sample matrix")
            if response.get("warnings"):
                raise ValueError("Prometheus returned warnings")
            rows = response["data"]["result"]
            if not isinstance(rows, list) or not rows:
                raise ValueError("missing required metric")
        except (KeyError, TypeError, ValueError) as exc:
            data_errors.append(f"{name}: {exc}")
            continue
        # Single-series fixture; reject contamination rather than silently filter.
        if len(rows) != 1:
            scope_errors.append(f"{name}: ambiguous or mixed series ({len(rows)})")
            continue
        expected = {"__name__":name,"job":scope.job,"instance":scope.instance}
        if not isinstance(rows[0], dict) or rows[0].get("metric") != expected:
            scope_errors.append(f"{name}: metric labels do not match trusted scope")
            continue
        try:
            samples = rows[0]["values"]
            if not isinstance(samples, list) or not samples:
                raise ValueError("missing raw samples")
            parsed = []
            for pair in samples:
                if not isinstance(pair, list) or len(pair) != 2:
                    raise ValueError("invalid raw sample pair")
                ts, value = map(number, pair)
                if value < 0:
                    raise ValueError("negative fixture metric")
                if parsed and ts <= parsed[-1][0]:
                    raise ValueError("duplicate or unordered sample timestamps")
                parsed.append((ts,value))
            ts, value = parsed[-1]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            data_errors.append(f"{name}: {exc}")
            continue
        # The cumulative snapshot must reflect completed requests, not merely
        # an earlier scrape within the event; allow bounded post-event delay.
        if ts < end or ts > evaluation or ts < evaluation-scope.max_sample_age:
            freshness_errors.append(f"{name}: sample outside post-event/freshness window")
            continue
        selected[name] = {"sample_time":ts,"value":value}
    reasons = scope_errors + freshness_errors + data_errors
    complete = len(selected) == len(REQUIRED_METRICS)
    return {
        "scope_validation":"failed" if scope_errors else ("not_verified" if data_errors else "passed"),
        "freshness_validation":"failed" if freshness_errors else ("not_verified" if scope_errors or data_errors else "passed"),
        "evidence_applicability":"applicable" if complete and not reasons else "rejected",
        "rejection_reasons":reasons,
        "selected_samples":selected,
    }
