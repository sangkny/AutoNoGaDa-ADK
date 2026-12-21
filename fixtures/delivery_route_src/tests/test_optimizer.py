"""T-004: 방문 순서 최적화 엔진 테스트 (AC-004, AC-005). 합성 행렬만 사용한다."""

from __future__ import annotations

import itertools
import json
import random
import time
from pathlib import Path

import pytest

from delivery_route.optimizer import nearest_neighbor, optimize_route, route_cost

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture(scope="module")
def matrix():
    data = json.loads((FIXTURES / "matrix.json").read_text(encoding="utf-8"))
    return data["ids"], data["seconds"]


def brute_force(ids, seconds, start, stops, end, round_trip):
    """전수 탐색 최적값. 편도형이면 end를 마지막에 고정."""
    middle = [s for s in stops if s != end] if end else list(stops)
    best = None
    for perm in itertools.permutations(middle):
        visit = [*perm, end] if end else list(perm)
        cost = route_cost(ids, seconds, start, visit, round_trip)
        if best is None or cost < best:
            best = cost
    return best


def _check_valid(result, stops, end, round_trip):
    assert sorted(result.visit_ids) == sorted(set(stops) | ({end} if end else set()))
    assert result.round_trip == round_trip
    if end:
        assert result.visit_ids[-1] == end


def test_ac004_round_trip_matches_brute_force(matrix):
    ids, seconds = matrix
    rng = random.Random(20260420)
    stop_pool = [i for i in ids if i != "DEPOT"]
    for _ in range(20):
        k = rng.randint(4, 8)
        subset = rng.sample(stop_pool, k)
        result = optimize_route(ids, seconds, "DEPOT", subset)
        _check_valid(result, subset, None, True)
        assert result.total_seconds == route_cost(ids, seconds, "DEPOT", result.visit_ids, True)
        assert result.total_seconds == brute_force(ids, seconds, "DEPOT", subset, None, True)


def test_ac004_one_way_matches_brute_force(matrix):
    ids, seconds = matrix
    rng = random.Random(20260421)
    stop_pool = [i for i in ids if i != "DEPOT"]
    for _ in range(20):
        k = rng.randint(4, 8)
        subset = rng.sample(stop_pool, k)
        end = rng.choice(subset)
        result = optimize_route(ids, seconds, "DEPOT", subset, end_id=end)
        _check_valid(result, subset, end, False)
        assert result.total_seconds == route_cost(ids, seconds, "DEPOT", result.visit_ids, False)
        assert result.total_seconds == brute_force(ids, seconds, "DEPOT", subset, end, False)


def test_ac005_forty_stops_round_trip_fast_and_not_worse_than_nn(matrix):
    ids, seconds = matrix
    stops = [i for i in ids if i != "DEPOT"]
    assert len(stops) == 40
    t0 = time.perf_counter()
    result = optimize_route(ids, seconds, "DEPOT", stops)
    elapsed = time.perf_counter() - t0
    assert elapsed <= 2.0, f"took {elapsed:.2f}s"
    _check_valid(result, stops, None, True)
    nn = nearest_neighbor(ids, seconds, "DEPOT", stops)
    assert result.total_seconds <= route_cost(ids, seconds, "DEPOT", nn, True)


def test_ac005_forty_stops_one_way_fast_and_not_worse_than_nn(matrix):
    ids, seconds = matrix
    stops = [i for i in ids if i != "DEPOT"]
    end = "S040"
    t0 = time.perf_counter()
    result = optimize_route(ids, seconds, "DEPOT", stops, end_id=end)
    elapsed = time.perf_counter() - t0
    assert elapsed <= 2.0, f"took {elapsed:.2f}s"
    _check_valid(result, stops, end, False)
    nn = nearest_neighbor(ids, seconds, "DEPOT", stops, end_id=end)
    assert result.total_seconds <= route_cost(ids, seconds, "DEPOT", nn, False)


def test_one_way_end_outside_stops(matrix):
    ids, seconds = matrix
    stops = ["S001", "S002", "S003", "S004"]
    result = optimize_route(ids, seconds, "DEPOT", stops, end_id="S010")
    assert result.visit_ids[-1] == "S010"
    assert sorted(result.visit_ids[:-1]) == sorted(stops)


def test_empty_and_invalid_inputs(matrix):
    ids, seconds = matrix
    assert optimize_route(ids, seconds, "DEPOT", []).visit_ids == []
    assert optimize_route(ids, seconds, "DEPOT", [], end_id="S001").visit_ids == ["S001"]
    with pytest.raises(ValueError):
        optimize_route(ids, seconds, "DEPOT", ["NOPE"])
