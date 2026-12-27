"""Street graph, coverage matching and route planning."""

import numpy as np
import pytest

from street_sweeper.planner import (
    METHODS,
    StreetGraph,
    covered_segments,
    plan_loops,
    plan_route,
    scaled_effort,
    segment,
)
from street_sweeper.synthetic import (
    grid_streets,
    street_network,
    synthetic_history,
)


@pytest.fixture(scope="module")
def grid() -> StreetGraph:
    edges = grid_streets(4)
    return StreetGraph({n: 100.0 * np.array(n) for e in edges for n in e}, edges)


def test_distance_and_path(grid):
    assert grid.distance((0, 0), (3, 3)) == pytest.approx(600.0)
    path = grid.path((0, 0), (3, 3))
    assert path[0] == (0, 0) and path[-1] == (3, 3) and len(path) == 7
    assert grid.path((1, 1), (1, 1)) == [(1, 1)]
    assert grid.nearest_node((290.0, 10.0)) == (3, 0)


def test_segment_is_sorted():
    assert segment((1, 0), (0, 0)) == ((0, 0), (1, 0))


def test_route_within_budget_and_connected(grid):
    route = plan_route(grid, (0, 0), (3, 3), 800.0, iterations=20)
    assert route.nodes[0] == (0, 0) and route.nodes[-1] == (3, 3)
    assert route.length <= 800.0 + 1e-6
    for a, b in zip(route.nodes[:-1], route.nodes[1:], strict=True):
        assert segment(a, b) in grid.lengths
    assert route.gain == pytest.approx(grid.length(route.new))


def test_route_at_shortest_distance_has_no_detour(grid):
    route = plan_route(grid, (0, 0), (3, 3), 600.0, iterations=0)
    assert route.length == pytest.approx(600.0)


def test_budget_too_small(grid):
    with pytest.raises(ValueError, match="over the budget"):
        plan_route(grid, (0, 0), (3, 3), 500.0)


def test_covered_streets_earn_nothing(grid):
    done = set(grid.edges)
    route = plan_route(grid, (0, 0), (3, 3), 1000.0, done)
    assert route.gain == 0.0 and route.new == frozenset()


def test_history_changes_the_route():
    graph = street_network(n=6, seed=1)
    covered = covered_segments(
        graph, synthetic_history(graph, (0, 0), distance=1500.0, seed=1)
    )
    aware = plan_route(graph, (0, 0), (5, 5), 2500.0, covered, iterations=30)
    blind = plan_route(graph, (0, 0), (5, 5), 2500.0, iterations=30)
    assert aware.gain > graph.length(blind.segments - covered)


def test_improvement_never_lowers_gain():
    graph = street_network(n=6, seed=3)
    greedy = plan_route(graph, (0, 0), (0, 0), 2500.0, iterations=0)
    improved = plan_route(graph, (0, 0), (0, 0), 2500.0, iterations=40)
    assert improved.gain >= greedy.gain


def test_loops_start_at_home_and_gains_add_up():
    graph = street_network(n=6, seed=2)
    runs = plan_loops(graph, (0, 0), [1500.0] * 3, rounds=1, iterations=20)
    assert len(runs) == 3
    for run in runs:
        assert run.nodes[0] == run.nodes[-1] == (0, 0)
        assert run.length <= 1500.0 + 1e-6
    union = frozenset().union(*(r.segments for r in runs))
    assert sum(r.gain for r in runs) == pytest.approx(graph.length(union))


def test_loops_beat_one_repeated_loop():
    graph = street_network(n=6, seed=2)
    runs = plan_loops(graph, (0, 0), [1500.0] * 3, rounds=1, iterations=20)
    single = plan_route(graph, (0, 0), (0, 0), 1500.0, iterations=20)
    assert sum(r.gain for r in runs) > single.gain


def test_covered_segments_needs_the_whole_street(grid):
    track = np.array([[100.0 * x, 0.0] for x in range(4)])
    dense = np.vstack([np.linspace(track[0], track[-1], 61)])
    assert covered_segments(grid, [dense]) == {
        ((0, 0), (1, 0)),
        ((1, 0), (2, 0)),
        ((2, 0), (3, 0)),
    }
    crossing = np.linspace([-50.0, 50.0], [350.0, 50.0], 81)
    assert covered_segments(grid, [crossing]) == set()
    assert covered_segments(grid, []) == set()


def test_replanning_rounds_do_not_lower_the_total():
    graph = street_network(n=8, seed=2)
    kwargs = {"iterations": 30}
    plain = plan_loops(graph, (0, 0), [2000.0] * 3, rounds=0, **kwargs)
    polished = plan_loops(graph, (0, 0), [2000.0] * 3, rounds=2, **kwargs)
    assert sum(r.gain for r in polished) >= sum(r.gain for r in plain)


def test_a_street_longer_than_the_detour_is_still_driven():
    # the curved street A-B is 300 m, but A-C-B is only 102 m
    positions = {"A": (0.0, 0.0), "B": (100.0, 0.0), "C": (50.0, 10.0)}
    curve = np.array([[0.0, 0.0], [50.0, 148.0], [100.0, 0.0]])
    graph = StreetGraph(
        {k: np.array(v) for k, v in positions.items()},
        [("A", "B"), ("A", "C"), ("C", "B")],
        {("A", "B"): curve},
    )
    assert graph.lengths[("A", "B")] > 290.0
    route = plan_route(graph, "A", "A", 450.0, iterations=3)
    assert ("A", "B") in route.segments
    assert route.length <= 450.0 + 1e-6
    # without the budget for the long street the route cannot cheat
    short = plan_route(graph, "A", "A", 250.0, iterations=3)
    assert ("A", "B") not in short.segments
    assert short.length <= 250.0 + 1e-6


@pytest.mark.parametrize("method", METHODS)
def test_every_method_respects_the_budget(method):
    graph = street_network(n=5, seed=2)
    route = plan_route(graph, (0, 0), (4, 4), 1800.0, method=method, iterations=10)
    assert route.nodes[0] == (0, 0) and route.nodes[-1] == (4, 4)
    assert route.length <= 1800.0 + 1e-6
    assert route.gain == pytest.approx(graph.length(route.new))


def test_improvement_beats_greedy_and_the_baseline_is_worst():
    graph = street_network(n=8, seed=2)
    gain = {
        m: plan_route(graph, (0, 0), (7, 7), 3500.0, method=m, iterations=30).gain
        for m in METHODS
        if m != "exact"
    }
    assert gain["ruin_recreate"] >= gain["greedy"]
    assert gain["shortest"] == min(gain.values())


def test_unknown_method():
    graph = street_network(n=4, seed=1)
    with pytest.raises(ValueError, match="method must be one of"):
        plan_route(graph, (0, 0), (3, 3), 1000.0, method="magic")


def test_weights_steer_the_route_away_from_streets():
    graph = street_network(n=6, seed=2)
    plain = plan_route(graph, (0, 0), (5, 5), 2000.0, iterations=10)
    avoided = set(plain.segments)
    weights = {e: 0.0 for e in avoided}
    steered = plan_route(graph, (0, 0), (5, 5), 2000.0, iterations=10, weights=weights)
    assert graph.length(steered.segments & avoided) < graph.length(avoided) * 0.5
    assert steered.value == pytest.approx(graph.length(steered.new - avoided))
    assert steered.gain >= steered.value


def test_weights_from_kinds():
    positions = {1: (0.0, 0.0), 2: (100.0, 0.0), 3: (200.0, 0.0)}
    graph = StreetGraph(
        {k: np.array(v) for k, v in positions.items()},
        [(1, 2), (2, 3)],
        kinds={(1, 2): "primary", (2, 3): "path"},
    )
    assert graph.weights(primary=0.1) == {(1, 2): 0.1}
    loops = plan_loops(graph, 1, [400.0] * 2, rounds=1, iterations=3, method="greedy")
    assert len(loops) == 2


def test_loops_of_different_distances():
    graph = street_network(n=7, seed=1)
    budgets = [1000.0, 1000.0, 3000.0]
    runs = plan_loops(graph, (3, 3), budgets, rounds=1, iterations=10)
    for run, budget in zip(runs, budgets, strict=True):
        assert run.length <= budget + 1e-6
    assert runs[2].length > 2000.0


def test_names_and_walk():
    graph = StreetGraph(
        {1: (0, 0), 2: (100, 0), 3: (200, 0)},
        [(1, 2), (2, 3)],
        names={(2, 1): "Long Street", (2, 3): "", (7, 8): "Elsewhere"},
    )
    assert graph.names == {(1, 2): "Long Street"}
    assert graph.walk([3, 2, 1]).tolist() == [[200, 0], [100, 0], [0, 0]]
    assert graph.walk([2]).tolist() == [[100, 0]]


def test_scaled_effort_is_lower_on_a_large_map():
    small = street_network(3, seed=0)
    large = street_network(30, seed=0)
    assert scaled_effort(small, 150) == 150
    assert scaled_effort(large, 150) == round(150 * 800 / len(large.edges)) < 150
