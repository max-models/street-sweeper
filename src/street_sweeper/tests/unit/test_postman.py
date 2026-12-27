"""Running every street in as few runs as possible."""

import itertools

import numpy as np
import pytest

from street_sweeper.osm import SAMPLES, sample_streets
from street_sweeper.planner import StreetGraph, segment
from street_sweeper.postman import cover_everything, match_pairs
from street_sweeper.synthetic import grid_streets, street_network


def _check(graph, home, budget, cover, covered=()):
    """Every run is a loop within the budget, and all streets within reach are run."""
    run = set(covered)
    for route in cover.routes:
        assert route.nodes[0] == route.nodes[-1] == home
        assert route.length <= budget + 1e-6
        steps = [
            segment(a, b)
            for a, b in zip(route.nodes[:-1], route.nodes[1:], strict=True)
        ]
        assert route.length == pytest.approx(sum(graph.lengths[s] for s in steps))
        assert route.new == set(steps) - run
        run |= set(steps)
    assert run | cover.unreachable == set(graph.edges)
    assert len(cover.routes) >= cover.bound


@pytest.mark.parametrize("seed", range(12))
def test_pairs_are_the_best_possible(seed):
    points = np.random.default_rng(seed).random((8, 2))
    dist = np.linalg.norm(points[:, None] - points[None], axis=2)
    pairs, bound = match_pairs(dist, neighbours=2)
    assert sorted(x for p in pairs for x in p) == list(range(8))
    best = min(
        sum(dist[p[k], p[k + 1]] for k in range(0, 8, 2))
        for p in itertools.permutations(range(8))
        if p[0] < p[1] and p[0] < p[2] < p[4] < p[6]
    )
    assert sum(dist[a, b] for a, b in pairs) == pytest.approx(best)
    assert bound == pytest.approx(best)
    # with no time for the exact answer the bound stays below it
    pairs, bound = match_pairs(dist, neighbours=2, rounds=1)
    assert sorted(x for p in pairs for x in p) == list(range(8))
    assert bound <= best + 1e-9 <= sum(dist[a, b] for a, b in pairs) + 2e-9


def test_pairs_of_nothing_and_of_an_odd_number():
    assert match_pairs(np.zeros((0, 0))) == ([], 0.0)
    with pytest.raises(ValueError, match="odd number"):
        match_pairs(np.zeros((3, 3)))


def test_a_ring_is_one_run_without_repeats():
    ring = StreetGraph(
        {0: (0, 0), 1: (100, 0), 2: (100, 100), 3: (0, 100)},
        [(0, 1), (1, 2), (2, 3), (3, 0)],
    )
    cover = cover_everything(ring, 0, 400.0)
    _check(ring, 0, 400.0, cover)
    assert len(cover.routes) == cover.bound == 1
    assert cover.length == pytest.approx(400.0) == cover.gain


def test_a_dead_end_is_run_twice():
    line = StreetGraph({0: (0, 0), 1: (100, 0), 2: (250, 0)}, [(0, 1), (1, 2)])
    cover = cover_everything(line, 1, 1000.0)
    _check(line, 1, 1000.0, cover)
    assert cover.length == pytest.approx(500.0)


@pytest.mark.parametrize("budget", [1500.0, 3000.0, 1e6])
@pytest.mark.parametrize("seed", [0, 1])
def test_a_network_is_covered(budget, seed):
    graph = street_network(n=6, seed=seed)
    cover = cover_everything(graph, (0, 0), budget)
    _check(graph, (0, 0), budget, cover)
    if budget > 2000.0:
        assert not cover.unreachable
        assert len(cover.routes) <= cover.bound + 1


def test_a_grid_in_one_run_is_the_postman_optimum():
    edges = grid_streets(4)
    graph = StreetGraph({n: 100.0 * np.array(n) for e in edges for n in e}, edges)
    cover = cover_everything(graph, (0, 0), 1e5)
    # eight intersections on the rim have three streets: four pairs, 100 m each
    assert cover.length == pytest.approx(2400.0 + 400.0)


def test_streets_already_run_are_left_out():
    graph = street_network(n=6, seed=3)
    # the left and the right side are left, which are not joined
    done = {e for e in graph.edges if not (e[0][0] == e[1][0] in (0, 5))}
    cover = cover_everything(graph, (2, 2), 4000.0, done)
    _check(graph, (2, 2), 4000.0, cover, done)
    assert cover.gain == pytest.approx(graph.length(set(graph.edges) - done))
    assert cover_everything(graph, (0, 0), 4000.0, graph.edges).routes == []


def test_streets_out_of_reach():
    graph = street_network(n=6, seed=0)
    cover = cover_everything(graph, (0, 0), 700.0)
    _check(graph, (0, 0), 700.0, cover)
    assert cover.unreachable and cover.routes
    with pytest.raises(ValueError, match="positive"):
        cover_everything(graph, (0, 0), 0.0)


@pytest.mark.parametrize("name", [n for n in SAMPLES if n != "venice"])
def test_real_maps_need_at_most_one_run_more_than_the_bound(name):
    graph = sample_streets(name)
    home = graph.nearest_node((600.0, 600.0))
    cover = cover_everything(graph, home, 10_000.0, tries=5)
    _check(graph, home, 10_000.0, cover)
    assert len(cover.routes) <= cover.bound + 1
