"""Synthetic streets and GPS tracks."""

import numpy as np
import pytest

from street_sweeper.planner import segment
from street_sweeper.synthetic import (
    grid_streets,
    loop_runs,
    street_network,
    synthetic_history,
    track_along,
)


def test_grid_streets_count():
    assert len(grid_streets(4)) == 2 * 4 * 3


def test_grid_streets_too_small():
    with pytest.raises(ValueError):
        grid_streets(1)


def test_track_noise_is_small():
    xy = track_along(np.array([[0.0, 0.0], [200.0, 0.0]]), sample=10.0, noise=5.0)
    assert xy.shape == (21, 2)
    assert np.abs(xy[:, 1]).max() < 40.0


def test_street_network_is_connected_and_irregular():
    graph = street_network(n=6, drop=0.3, seed=4)
    assert len(graph.edges) < len(grid_streets(6))
    assert all(np.isfinite(graph.distance((0, 0), n)) for n in graph.nodes)
    assert len(set(np.round(list(graph.lengths.values())))) > 10


def test_a_network_that_would_fall_apart_keeps_its_streets():
    graph = street_network(n=3, drop=1.0, seed=0)
    assert len(graph.edges) == len(graph.nodes) - 1  # a tree: nothing left to drop


def test_loop_runs_come_home_after_the_distance():
    graph = street_network(n=8, seed=1)
    runs = loop_runs(graph, (4, 4), n_runs=5, distance=2000.0, seed=2)
    assert len(runs) == 5
    for nodes in runs:
        assert nodes[0] == nodes[-1] == (4, 4)
        steps = [segment(a, b) for a, b in zip(nodes[:-1], nodes[1:], strict=True)]
        assert 1400 < sum(graph.lengths[s] for s in steps) < 2600


def test_synthetic_history_is_reproducible():
    graph = street_network(n=5, seed=1)
    a = synthetic_history(graph, (0, 0), n_runs=2, distance=800.0, seed=2)
    b = synthetic_history(graph, (0, 0), n_runs=2, distance=800.0, seed=2)
    assert len(a) == 2 and np.array_equal(a[0], b[0])
