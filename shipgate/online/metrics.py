"""Prometheus metrics for the decision service.

Names follow Prometheus conventions (base units, _total for counters). The
alert and recording rules in deploy/prometheus/ are written against these.
"""
from prometheus_client import Counter, Gauge, Histogram

DECISIONS = Counter("shipgate_decisions_total", "decisions emitted",
                    ["decision", "threshold_source"])
RULES_FIRED = Counter("shipgate_rules_fired_total", "policy rules fired", ["rule"])
UNGROUNDED = Counter("shipgate_ungrounded_decisions_total",
                     "decisions whose citations failed the grounding check")
REPLAYS = Counter("shipgate_idempotent_replays_total",
                  "redelivered actions answered from the stored decision")
DLQ = Counter("shipgate_dlq_total", "messages sent to the dead-letter topic", ["reason"])
DECISION_LATENCY = Histogram(
    "shipgate_decision_latency_seconds", "agent decision time per action",
    buckets=(.002, .004, .006, .008, .01, .015, .02, .03, .05, .1, .25, .5, 1))
FEATURE_LATENCY = Histogram(
    "shipgate_feature_latency_seconds", "Redis online feature fetch/update per action",
    buckets=(.0002, .0005, .001, .002, .005, .01, .025, .05))
CONSUMER_LAG = Gauge("shipgate_consumer_lag_messages",
                     "messages behind the end of privileged-actions", ["partition"])
HOLD_RATE = Gauge("shipgate_hold_rate_ratio", "share of decisions that were HOLD, process lifetime")
ASSIGNED = Gauge("shipgate_decider_assigned_partitions",
                 "partitions of privileged-actions this consumer owns; 0 means not ready")
