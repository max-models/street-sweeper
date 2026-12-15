"""Synthetic streets and GPS tracks."""

import numpy as np
import pytest

from street_sweeper.synthetic import (
    gps_track,
    grid_streets,
    random_walk,
    street_network,
    synthetic_history,
    synthetic_runs,
)


def test_grid_streets_count():
    assert len(grid_streets(4)) == 2 * 4 * 3


def test_grid_streets_too_small():
    with pytest.raises(ValueError):
        grid_streets(1)


def test_random_walk_follows_streets():
    rng = np.random.default_rng(1)
    edges = grid_streets(4)
    allowed = {frozenset(e) for e in edges}
    path = random_walk(edges, (0, 0), 20, rng)
    assert len(path) == 21
    assert all(frozenset(p) in allowed for p in zip(path[:-1], path[1:], strict=True))


def test_gps_track_noise_is_small():
    xy = gps_track([(0, 0), (1, 0), (2, 0)], sample=10.0, noise=5.0)
    assert xy.shape == (21, 2)
    assert np.abs(xy[:, 1]).max() < 40.0


def test_synthetic_runs_is_reproducible():
    _, a = synthetic_runs(n_runs=3, seed=5)
    _, b = synthetic_runs(n_runs=3, seed=5)
    assert len(a) == 3
    assert all(np.array_equal(x, y) for x, y in zip(a, b, strict=True))


def test_street_network_is_connected_and_irregular():
    from street_sweeper.planner import StreetGraph

    graph = street_network(n=6, drop=0.3, seed=4)
    assert isinstance(graph, StreetGraph)
    assert len(graph.edges) < len(grid_streets(6))
    assert all(np.isfinite(graph.distance((0, 0), n)) for n in graph.nodes)
    assert len(set(np.round(list(graph.lengths.values())))) > 10


def test_synthetic_history_follows_the_network():
    graph = street_network(n=5, seed=1)
    a = synthetic_history(graph, (0, 0), n_runs=2, steps=5, seed=2)
    b = synthetic_history(graph, (0, 0), n_runs=2, steps=5, seed=2)
    assert len(a) == 2 and np.array_equal(a[0], b[0])
