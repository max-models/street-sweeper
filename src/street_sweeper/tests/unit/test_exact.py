"""The exact solver and the benchmark against it."""

import numpy as np
import pytest

from street_sweeper.benchmark import Instance, grid_instances, run_benchmark
from street_sweeper.exact import plan_route_exact
from street_sweeper.planner import StreetGraph, plan_route
from street_sweeper.synthetic import street_network


def test_exact_is_optimal_and_beats_every_heuristic():
    graph = street_network(n=5, seed=2)
    exact = plan_route_exact(graph, (0, 0), (4, 4), 1500.0)
    assert exact.optimal
    assert exact.route.length <= 1500.0 + 1e-6
    assert exact.route.nodes[0] == (0, 0) and exact.route.nodes[-1] == (4, 4)
    assert exact.bound == pytest.approx(exact.route.gain, rel=1e-4)
    for method in ("alns", "ruin_recreate", "greedy", "nearest", "random"):
        heuristic = plan_route(
            graph, (0, 0), (4, 4), 1500.0, method=method, iterations=50
        )
        assert heuristic.gain <= exact.route.gain + 1e-6


def test_exact_loop_and_covered_streets():
    graph = street_network(n=4, seed=1)
    done = set(graph.edges[:10])
    result = plan_route_exact(graph, (0, 0), (0, 0), 1500.0, done)
    assert result.route.nodes[0] == result.route.nodes[-1] == (0, 0)
    assert result.route.new.isdisjoint(done)


def test_exact_connects_the_route_with_cuts():
    # two streets far apart: one a loop away from the start cannot be collected alone
    positions = {
        k: np.array(v)
        for k, v in {1: (0, 0), 2: (100, 0), 3: (200, 0), 4: (300, 0)}.items()
    }
    graph = StreetGraph(positions, [(1, 2), (2, 3), (3, 4)])
    result = plan_route_exact(graph, 1, 1, 400.0)
    assert result.route.gain == pytest.approx(200.0)
    assert result.rounds >= 1


def test_exact_over_budget():
    graph = street_network(n=4, seed=1)
    with pytest.raises(ValueError, match="over the budget"):
        plan_route_exact(graph, (0, 0), (3, 3), 100.0)


def test_benchmark_reports_gap_to_the_optimum():
    insts = grid_instances(sizes=(4,), seeds=(0,), tightness=2.0)
    assert isinstance(insts[0], Instance)
    lines = []
    results = run_benchmark(
        insts, methods=("greedy", "alns", "exact"), iterations=30, progress=lines.append
    )
    by = {r.method: r for r in results}
    assert len(lines) == 3 and by["exact"].optimal
    assert by["exact"].gap == pytest.approx(0.0, abs=1e-9)
    assert 0.0 <= by["alns"].gap <= by["greedy"].gap + 0.5
    assert by["exact"].reference == pytest.approx(by["exact"].gain)
