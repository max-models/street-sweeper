"""The search core: insertion costs, local search and the ALNS operators."""

import numpy as np
import pytest

from street_sweeper import search
from street_sweeper.planner import plan_route
from street_sweeper.synthetic import street_network


def _problem(n=6, seed=2, budget=2200.0, covered=()):
    graph = street_network(n=n, seed=seed)
    prizes = graph.elen.copy()
    for e in covered:
        prizes[graph.edge_id[(graph._index[e[0]], graph._index[e[1]])]] = 0.0
    return graph, search.Problem(graph, 0, len(graph.nodes) - 1, budget, prizes)


def test_problem_drops_streets_out_of_reach():
    graph = street_network(n=8, seed=2)
    near = search.Problem(
        graph, 0, 1, graph.distance((0, 0), (0, 1)) + 50.0, graph.elen.copy()
    )
    assert 0 < len(near.cand) < len(graph.edges)


def test_insertion_costs_match_the_real_length():
    graph, problem = _problem()
    state = search.State(problem)
    rng = np.random.default_rng(0)
    for _ in range(6):
        free = np.flatnonzero(state.use == 0)
        c, flip, pos = (
            int(rng.choice(free)),
            int(rng.integers(2)),
            int(rng.integers(len(state.targets) + 1)),
        )
        state.insert(pos, c, flip)
        rebuilt = search.State(problem, state.targets)
        assert state.length == pytest.approx(rebuilt.length)
        assert np.array_equal(state.use, rebuilt.use)
        assert np.allclose(state.extra[0], rebuilt.extra[0])
        assert np.allclose(state.ratio[1], rebuilt.ratio[1])
    nodes = state.nodes()
    length = sum(
        graph.elen[graph.edge_id[(a, b)]]
        for a, b in zip(nodes[:-1], nodes[1:], strict=True)
    )
    assert length == pytest.approx(state.length)


def test_fill_respects_the_budget_and_noise_is_allowed():
    _, problem = _problem()
    state = search.State(problem)
    search.fill(state, np.random.default_rng(1), 0.3)
    assert state.length <= problem.budget + 1e-6 and state.targets


def test_two_opt_shortens_a_zigzag_and_keeps_the_streets():
    graph, problem = _problem(n=6, budget=5000.0)
    good = search.State(problem)
    search.fill(good)
    targets = list(good.targets)
    scrambled = search.State(problem, targets[::2] + targets[1::2][::-1])
    shorter = search.two_opt(scrambled)
    assert shorter.length <= scrambled.length + 1e-6
    assert sorted(t[2] for t in shorter.targets) == sorted(
        t[2] for t in scrambled.targets
    )
    assert search.two_opt(shorter) is shorter  # a local optimum stays
    assert search.two_opt(search.State(problem)).targets == []


@pytest.mark.parametrize("op", search.DESTROY)
def test_destroy_operators_remove_q_targets(op):
    _, problem = _problem(n=7, budget=4000.0)
    state = search.State(problem)
    search.fill(state)
    keep = search._destroy(op, state, 3, np.random.default_rng(2))
    assert len(keep) == len(state.targets) - 3


def test_alns_is_not_worse_than_greedy_and_deterministic():
    _, problem = _problem(n=7, budget=3500.0)
    greedy = search.State(problem)
    search.fill(greedy)
    a = search.alns(problem, 60, np.random.default_rng(3))
    b = search.alns(problem, 60, np.random.default_rng(3))
    assert a.value() >= greedy.value() - 1e-6
    assert a.targets == b.targets
    assert a.length <= problem.budget + 1e-6


def test_nearest_and_random_walk_fit_the_budget():
    graph, problem = _problem(n=7, budget=3000.0)
    state = search.nearest(problem)
    assert state.length <= problem.budget + 1e-6 and state.targets
    walk = search.random_walk(
        problem, problem.prize.copy() * 0 + 1, np.random.default_rng(0)
    )
    assert walk[0] == problem.s and walk[-1] == problem.t
    # prizes are indexed by segment in the walk
    walk = search.random_walk(problem, graph.elen.copy(), np.random.default_rng(0))
    assert len(walk) > 5


def test_distance_rows_are_cached_and_the_cache_is_bounded(monkeypatch):
    graph = street_network(n=5, seed=1)
    monkeypatch.setattr("street_sweeper.planner._MAX_ROWS", 3)
    for i in range(6):
        graph.dist_row(i)
    assert len(graph._rows) <= 3
    assert graph.distance((0, 0), (4, 4)) == pytest.approx(
        graph.distance((4, 4), (0, 0))
    )
    assert (
        plan_route(graph, (0, 0), (4, 4), 1500.0, iterations=5).length <= 1500.0 + 1e-6
    )
