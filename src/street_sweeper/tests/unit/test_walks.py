"""The order in which a route runs its streets."""

import math
from collections import Counter

import numpy as np
import pytest

from street_sweeper.planner import StreetGraph, plan_route
from street_sweeper.synthetic import grid_streets, street_network
from street_sweeper.walks import (
    U_TURN,
    _pair,
    count_turns,
    order_arcs,
    tidy,
    turn_cost,
)


@pytest.fixture(scope="module")
def grid():
    edges = grid_streets(4)
    return StreetGraph({n: 100.0 * np.array(n) for e in edges for n in e}, edges)


def _walk(graph, *nodes):
    return [graph._index[n] for n in nodes]


def _streets(graph, walk):
    pairs = zip(walk[:-1], walk[1:], strict=True)
    return Counter(graph.edge_id[p] for p in pairs)


def test_turn_cost():
    assert turn_cost(0.0, math.pi) == pytest.approx(0.0)
    assert turn_cost(0.0, math.pi / 2) == pytest.approx(1.0)
    assert turn_cost(0.0, -math.pi / 2) == pytest.approx(1.0)
    assert turn_cost(1.0, 1.0) == pytest.approx(U_TURN)


def test_a_crossing_goes_straight_on(grid):
    # a figure of eight that turns at the crossing (1, 1) in the wrong order
    eight = _walk(
        grid, (1, 1), (1, 0), (0, 0), (0, 1), (1, 1), (1, 2), (2, 2), (2, 1), (1, 1)
    )
    walk = tidy(grid, eight, np.ones(len(grid.edges), dtype=bool))
    assert walk[0] == walk[-1] == eight[0]
    assert _streets(grid, walk) == _streets(grid, eight)
    k = [i for i, n in enumerate(walk[1:-1], start=1) if n == eight[0]][0]
    a, b = (grid.positions[grid.nodes[walk[i]]] for i in (k - 1, k + 1))
    assert np.allclose((a + b) / 2, [100.0, 100.0])  # straight through


def test_repeats_that_earn_nothing_are_dropped(grid):
    keep = np.zeros(len(grid.edges), dtype=bool)
    out_and_back = _walk(grid, (0, 0), (1, 0), (2, 0), (1, 0), (0, 0), (0, 1))
    assert tidy(grid, out_and_back, keep) == _walk(grid, (0, 0), (0, 1))
    keep[grid.edge_id[tuple(_walk(grid, (1, 0), (2, 0)))]] = True
    assert len(tidy(grid, out_and_back, keep)) == len(out_and_back)
    # three times the same street is as good as once
    thrice = _walk(grid, (0, 0), (0, 1), (0, 0), (0, 1))
    assert tidy(grid, thrice, keep) == _walk(grid, (0, 0), (0, 1))
    home = _walk(grid, (0, 0), (0, 1), (0, 0))
    assert tidy(grid, home, np.zeros(len(grid.edges), dtype=bool)) == home[:1]


@pytest.mark.parametrize("seed", range(6))
def test_tidy_keeps_the_streets_and_never_adds_turns_around(seed):
    graph = street_network(n=6, seed=seed)
    rng = np.random.default_rng(seed)
    walk = [0]
    for _ in range(60):
        walk.append(rng.choice([n for n, _ in graph.adj[walk[-1]]]).item())
    keep = np.ones(len(graph.edges), dtype=bool)
    new = tidy(graph, walk, keep)
    assert (new[0], new[-1]) == (walk[0], walk[-1])
    assert set(_streets(graph, new)) == set(_streets(graph, walk))
    assert len(new) <= len(walk)
    assert count_turns(graph, new)[1] <= count_turns(graph, walk)[1]


def test_planned_routes_turn_around_at_dead_ends_only():
    graph = street_network(n=8, seed=2)
    route = plan_route(graph, (0, 0), (0, 0), 5000.0, iterations=30)
    walk = [graph._index[n] for n in route.nodes]
    for a, b, c in zip(walk[:-2], walk[1:-1], walk[2:], strict=True):
        if a == c:
            used = {graph.edge_id[(b, n)] for n, _ in graph.adj[b]}
            times = _streets(graph, walk)
            assert sum(times[k] > 0 for k in used) == 1


def test_many_ends_are_paired_greedily():
    pairs = _pair(list(range(10)), lambda a, b: abs(a - b))
    assert sorted(x for p in pairs for x in p) == list(range(10))
    assert all(b - a == 1 for a, b in pairs)


def test_streets_that_do_not_hang_together(grid):
    ring = [(0, 0), (0, 1), (1, 1), (1, 0), (0, 0)]
    far = [(2, 2), (2, 3), (3, 3), (3, 2), (2, 2)]
    arcs = [
        (grid._index[a], grid._index[b])
        for loop in (ring, far)
        for a, b in zip(loop[:-1], loop[1:], strict=True)
    ]
    with pytest.raises(ValueError, match="hang together"):
        order_arcs(grid, arcs)


def test_count_turns(grid):
    walk = _walk(grid, (0, 0), (1, 0), (2, 0), (2, 1), (2, 0))
    assert count_turns(grid, walk) == (2, 1)
