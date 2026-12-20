"""방문 순서 최적화 엔진 (R-003).

출발지·배달지 목록·이동시간 행렬을 받아 총 이동시간이 최소인 방문 순서를 OR-Tools
라우팅 솔버로 계산한다. 외부 API는 호출하지 않는다 (행렬은 호출자가 넘긴다).

- 복귀형: ``end_id=None``. 출발지에서 시작해 모든 배달지를 돌고 출발지로 돌아온다.
- 편도형: ``end_id`` 지정. 출발지에서 시작해 모든 배달지를 돌고 ``end_id``에서 끝낸다.
  ``end_id``가 배달지 목록에 없으면 마지막에 추가로 도착하는 지점으로 취급한다.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Sequence

try:  # OR-Tools가 설치돼 있으면 항상 그것을 쓴다.
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2

    HAS_ORTOOLS = True
except ImportError:  # pragma: no cover - 환경에 따라 다름
    pywrapcp = routing_enums_pb2 = None  # type: ignore[assignment]
    HAS_ORTOOLS = False

# 노드 수가 이 값 이하이면 짧은 시간 제한으로 충분하다.
_SMALL_NODE_LIMIT = 12
_SMALL_TIME_LIMIT_S = 0.3
_LARGE_TIME_LIMIT_S = 1.0
# OR-Tools가 없을 때 쓰는 대체 풀이: 배달지가 이 값 이하이면 Held-Karp 정확 해법.
_EXACT_STOP_LIMIT = 12


@dataclass(frozen=True)
class RouteResult:
    """최적화 결과.

    visit_ids: 출발지를 뺀 방문 순서. 편도형이면 마지막 원소가 end_id.
    total_seconds: 이동시간 합. 복귀형이면 출발지 복귀 구간을 포함한다.
    round_trip: 복귀형 여부.
    """

    visit_ids: list[str]
    total_seconds: int
    round_trip: bool


def route_cost(
    ids: Sequence[str],
    seconds: Sequence[Sequence[float]],
    start_id: str,
    visit_ids: Sequence[str],
    round_trip: bool,
) -> int:
    """주어진 방문 순서의 총 이동시간."""
    pos = {node_id: i for i, node_id in enumerate(ids)}
    path = [start_id, *visit_ids]
    if round_trip:
        path.append(start_id)
    total = 0
    for a, b in zip(path, path[1:]):
        total += seconds[pos[a]][pos[b]]
    return int(total)


def nearest_neighbor(
    ids: Sequence[str],
    seconds: Sequence[Sequence[float]],
    start_id: str,
    stop_ids: Sequence[str],
    end_id: str | None = None,
) -> list[str]:
    """최근접 이웃 방문 순서 (기준선·초기해용). 편도형이면 end_id를 마지막에 둔다."""
    pos = {node_id: i for i, node_id in enumerate(ids)}
    remaining = [s for s in dict.fromkeys(stop_ids) if s != start_id and s != end_id]
    order: list[str] = []
    cur = start_id
    while remaining:
        nxt = min(remaining, key=lambda s: (seconds[pos[cur]][pos[s]], pos[s]))
        remaining.remove(nxt)
        order.append(nxt)
        cur = nxt
    if end_id is not None and end_id != start_id:
        order.append(end_id)
    return order


def _held_karp(cost: list[list[int]], one_way: bool) -> list[int]:
    """정확 해법(비트마스크 DP). 노드 0=출발지, 1..k=배달지, 편도형이면 마지막=도착지.

    반환: 출발지·도착지를 뺀 배달지 노드 방문 순서.
    """
    n = len(cost)
    k = n - 2 if one_way else n - 1
    end = n - 1 if one_way else 0
    full = 1 << k
    inf = float("inf")
    dp = [[inf] * k for _ in range(full)]
    parent = [[-1] * k for _ in range(full)]
    for j in range(k):
        dp[1 << j][j] = cost[0][j + 1]
    for mask in range(1, full):
        row = dp[mask]
        for j in range(k):
            cur = row[j]
            if cur == inf or not (mask >> j) & 1:
                continue
            for t in range(k):
                if (mask >> t) & 1:
                    continue
                nmask = mask | (1 << t)
                cand = cur + cost[j + 1][t + 1]
                if cand < dp[nmask][t]:
                    dp[nmask][t] = cand
                    parent[nmask][t] = j
    last = min(range(k), key=lambda j: dp[full - 1][j] + cost[j + 1][end])
    order: list[int] = []
    mask = full - 1
    while last != -1:
        order.append(last + 1)
        prev = parent[mask][last]
        mask ^= 1 << last
        last = prev
    order.reverse()
    return order


def _local_search(
    cost: list[list[int]], init: list[int], one_way: bool, time_limit_s: float
) -> list[int]:
    """2-opt + Or-opt 지역 탐색. 초기해보다 나빠지지 않는다."""
    n = len(cost)
    tail = [n - 1] if one_way else [0]
    deadline = time.perf_counter() + time_limit_s

    def total(mid: list[int]) -> int:
        path = [0, *mid, *tail]
        return sum(cost[a][b] for a, b in zip(path, path[1:]))

    best = list(init)
    best_cost = total(best)
    m = len(best)
    improved = True
    while improved and time.perf_counter() < deadline:
        improved = False
        for i in range(m - 1):
            for j in range(i + 1, m):  # 2-opt: 구간 뒤집기
                cand = best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                c = total(cand)
                if c < best_cost:
                    best, best_cost, improved = cand, c, True
            if time.perf_counter() >= deadline:
                break
        for seg in (1, 2, 3):  # Or-opt: 구간 이동
            for i in range(m - seg + 1):
                if time.perf_counter() >= deadline:
                    break
                piece = best[i : i + seg]
                rest = best[:i] + best[i + seg :]
                for pos in range(len(rest) + 1):
                    if pos == i:
                        continue
                    for p in (piece, piece[::-1]):
                        cand = rest[:pos] + p + rest[pos:]
                        c = total(cand)
                        if c < best_cost:
                            best, best_cost, improved = cand, c, True
                            break
    return best


def _solve_fallback(
    cost: list[list[int]], inner_init: list[int], one_way: bool, time_limit_s: float
) -> list[int]:
    """OR-Tools 미설치 시 대체 풀이. 소규모는 정확 해법, 그 외는 지역 탐색."""
    k = len(inner_init)
    if k <= _EXACT_STOP_LIMIT:
        return _held_karp(cost, one_way)
    return _local_search(cost, inner_init, one_way, time_limit_s)


def _solve_ortools(
    cost: list[list[int]],
    nodes: list[str],
    inner: list[int],
    one_way: bool,
    time_limit_s: float,
) -> list[str] | None:
    """OR-Tools 라우팅 솔버. 도착지(편도형)를 뺀 방문 순서를 돌려준다."""
    n = len(nodes)
    end_node = n - 1 if one_way else 0
    manager = pywrapcp.RoutingIndexManager(n, 1, [0], [end_node])
    routing = pywrapcp.RoutingModel(manager)

    def transit(from_index: int, to_index: int) -> int:
        return cost[manager.IndexToNode(from_index)][manager.IndexToNode(to_index)]

    transit_index = routing.RegisterTransitCallback(transit)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_index)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromMilliseconds(max(1, int(time_limit_s * 1000)))
    routing.CloseModelWithParameters(params)

    # 최근접 이웃 순서를 초기해로 주면 결과가 그보다 나빠지지 않는다.
    initial = routing.ReadAssignmentFromRoutes([inner], True)
    if initial is not None:
        solution = routing.SolveFromAssignmentWithParameters(initial, params)
    else:
        solution = routing.SolveWithParameters(params)
    if solution is None:
        return None
    visit: list[str] = []
    index = routing.Start(0)
    while not routing.IsEnd(index):
        index = solution.Value(routing.NextVar(index))
        if routing.IsEnd(index):
            break
        node = manager.IndexToNode(index)
        if one_way and node == n - 1:
            break
        visit.append(nodes[node])
    return visit


def _validate(
    ids: Sequence[str],
    seconds: Sequence[Sequence[float]],
    start_id: str,
    stop_ids: Sequence[str],
    end_id: str | None,
) -> None:
    n = len(ids)
    if len(set(ids)) != n:
        raise ValueError("ids contains duplicates")
    if len(seconds) != n or any(len(row) != n for row in seconds):
        raise ValueError("seconds must be an n x n matrix matching ids")
    known = set(ids)
    wanted = [start_id, *stop_ids] + ([end_id] if end_id is not None else [])
    missing = [w for w in wanted if w not in known]
    if missing:
        raise ValueError(f"unknown ids: {missing}")
    for row in seconds:
        for v in row:
            if v < 0:
                raise ValueError("travel times must be non-negative")


def optimize_route(
    ids: Sequence[str],
    seconds: Sequence[Sequence[float]],
    start_id: str,
    stop_ids: Sequence[str],
    end_id: str | None = None,
    time_limit_s: float | None = None,
) -> RouteResult:
    """총 이동시간이 최소인 방문 순서를 계산한다.

    ids/seconds: 이동시간 행렬(초). seconds[i][j]는 ids[i] -> ids[j].
    start_id: 출발지.  stop_ids: 방문할 배달지 (출발지 제외, 중복은 한 번으로 본다).
    end_id: None이면 복귀형, 지정하면 그 지점에서 끝나는 편도형.
    time_limit_s: 솔버 시간 제한(초). None이면 규모에 따라 자동.
    """
    _validate(ids, seconds, start_id, stop_ids, end_id)
    pos = {node_id: i for i, node_id in enumerate(ids)}

    stops = [s for s in dict.fromkeys(stop_ids) if s != start_id and s != end_id]
    one_way = end_id is not None and end_id != start_id
    round_trip = not one_way

    # 솔버 노드: 0 = 출발지, 1..k = 중간 배달지, (편도형이면) 마지막 = 도착지
    nodes = [start_id, *stops] + ([end_id] if one_way else [])
    n = len(nodes)

    if len(stops) == 0:
        visit = [end_id] if one_way else []
        return RouteResult(visit, route_cost(ids, seconds, start_id, visit, round_trip), round_trip)

    # 정수 비용(초). 소수는 반올림한다.
    cost = [[int(round(seconds[pos[a]][pos[b]])) for b in nodes] for a in nodes]

    baseline = nearest_neighbor(ids, seconds, start_id, stops, end_id if one_way else None)
    baseline_cost = route_cost(ids, seconds, start_id, baseline, round_trip)

    node_of = {node_id: i for i, node_id in enumerate(nodes)}
    inner = [node_of[s] for s in baseline[: len(stops)]]
    if time_limit_s is None:
        time_limit_s = _SMALL_TIME_LIMIT_S if n <= _SMALL_NODE_LIMIT else _LARGE_TIME_LIMIT_S

    visit: list[str] | None = None
    if HAS_ORTOOLS:
        visit = _solve_ortools(cost, nodes, inner, one_way, time_limit_s)
    else:
        order = _solve_fallback(cost, inner, one_way, time_limit_s)
        visit = [nodes[i] for i in order]
    if visit is not None and one_way:
        visit.append(end_id)  # type: ignore[arg-type]

    if visit is None or len(visit) != len(baseline):
        visit = baseline
    total = route_cost(ids, seconds, start_id, visit, round_trip)
    if total > baseline_cost:  # 방어: 반올림 등으로 기준선보다 나빠지면 기준선 사용
        visit, total = baseline, baseline_cost
    return RouteResult(list(visit), total, round_trip)


def timed_optimize(*args, **kwargs) -> tuple[RouteResult, float]:
    """optimize_route 실행과 경과 시간(초)을 함께 돌려준다."""
    t0 = time.perf_counter()
    result = optimize_route(*args, **kwargs)
    return result, time.perf_counter() - t0
