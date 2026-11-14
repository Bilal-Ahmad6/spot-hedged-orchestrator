"""Prometheus and OpenCost adapters, tested against recorded response shapes."""

import json
import math
from pathlib import Path

import pytest

from spothedge.metrics import (
    cross_check_ledger,
    parse_allocation,
    parse_assets,
    parse_query_response,
    violation_minutes,
)
from spothedge.metrics.prometheus import QUERIES, per_minute_availability

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# ------------------------------------------------------------------- Prometheus


def test_vector_response_parses_labels_and_special_values():
    payload = {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [
                {"metric": {"pool": "spot-a"}, "value": [1700000000.0, "12.5"]},
                {"metric": {"pool": "spot-b"}, "value": [1700000000.0, "NaN"]},
                {"metric": {"pool": "on-demand"}, "value": [1700000000.0, "+Inf"]},
            ],
        },
    }
    series = parse_query_response(payload)
    assert [s.labels["pool"] for s in series] == ["spot-a", "spot-b", "on-demand"]
    assert series[0].last == 12.5
    assert math.isnan(series[1].last)
    assert series[2].last == math.inf


def test_matrix_response_keeps_every_sample_in_order():
    payload = {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [{"metric": {}, "values": [[1, "0.1"], [61, "0.2"], [121, "0.3"]]}],
        },
    }
    (series,) = parse_query_response(json.dumps(payload))
    assert [s.value for s in series.samples] == [0.1, 0.2, 0.3]
    assert [s.timestamp for s in series.samples] == [1.0, 61.0, 121.0]


def test_error_response_is_not_mistaken_for_no_data():
    with pytest.raises(ValueError, match="bad_data"):
        parse_query_response({"status": "error", "errorType": "bad_data", "error": "parse"})


def test_named_queries_format_with_a_selector():
    for name, template in QUERIES.items():
        promql = template.format(selector='app="checkout"')
        assert "{selector}" not in promql, name
        assert promql.count("(") == promql.count(")"), name


def test_violation_minutes_matches_the_simulator_rule():
    p95 = [40.0, 151.0, math.nan, math.inf, 90.0]
    availability = [1.0, 1.0, 1.0, 1.0, 0.998]
    # minute 2 (slow), minute 4 (no capacity), minute 5 (availability) violate.
    assert violation_minutes(p95, availability) == 3


def test_per_minute_availability_handles_idle_minutes():
    values = per_minute_availability([100, 0, 50], [1, 0, 0])
    assert values[0] == pytest.approx(0.99)
    assert math.isnan(values[1])
    assert values[2] == 1.0


# ---------------------------------------------------------------------- OpenCost


def test_allocation_rows_include_idle_and_tolerate_missing_fields():
    rows = {row.name: row for row in parse_allocation(load("opencost_allocation.json"))}
    assert set(rows) == {"__idle__", "default/svc-spot-7d9f-abcde", "default/svc-od-55c8-fghij"}
    assert rows["__idle__"].is_idle

    spot = rows["default/svc-spot-7d9f-abcde"]
    assert spot.node == "dataplane-worker2"
    assert spot.controller == "svc-spot"
    assert spot.labels["tier"] == "spot"
    assert spot.cpu_efficiency == pytest.approx(0.25)
    assert spot.total_cost == pytest.approx(0.0772)

    # No totalCost field: summed from components rather than reported as zero.
    od = rows["default/svc-od-55c8-fghij"]
    assert od.total_cost == pytest.approx(0.212)


def test_assets_keep_only_nodes_and_resolve_pools():
    nodes = {node.name: node for node in parse_assets(load("opencost_assets.json"))}
    assert set(nodes) == {"dataplane-worker", "dataplane-worker2", "dataplane-worker3"}
    assert nodes["dataplane-worker"].pool() == "on-demand"
    assert nodes["dataplane-worker2"].pool() == "spot-a"  # sanitised label
    assert nodes["dataplane-worker3"].pool() == "spot"  # preemptible fallback
    assert nodes["dataplane-worker3"].pool({"dataplane-worker3": "spot-b"}) == "spot-b"
    assert nodes["dataplane-worker3"].total_cost == pytest.approx(2.688)


def test_cross_check_passes_inside_tolerance_and_fails_outside():
    node_pools = {"dataplane-worker3": "spot-b"}
    ledger = {"on-demand": 7.68, "spot-a": 2.688, "spot-b": 2.688}
    check = cross_check_ledger(ledger, load("opencost_assets.json"), node_pools)
    assert check.ok
    assert check.total_relative_error == pytest.approx(0.0, abs=1e-9)

    wrong = cross_check_ledger(
        {**ledger, "on-demand": 5.0}, load("opencost_assets.json"), node_pools
    )
    assert not wrong.ok
    assert wrong.relative_error["on-demand"] == pytest.approx(7.68 / 5.0 - 1.0)


def test_opencost_error_code_raises():
    with pytest.raises(ValueError, match="500"):
        parse_assets({"code": 500, "message": "prometheus unreachable"})
