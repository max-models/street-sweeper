"""Street networks from OpenStreetMap files."""

import json

import numpy as np
import pytest

from street_sweeper.osm import load_streets, sample_streets
from street_sweeper.planner import plan_route


def _write(tmp_path, ways, bbox=(0.0, 0.0, 0.001, 0.001)):
    path = tmp_path / "streets.json"
    path.write_text(json.dumps({"bbox": list(bbox), "ways": ways}))
    return path


def _way(nodes, points):
    return {
        "nodes": nodes,
        "lat": [p[0] for p in points],
        "lon": [p[1] for p in points],
    }


def test_ways_are_joined_at_junctions(tmp_path):
    # a T: the first way passes node 2, where the second way ends
    ways = [
        _way([1, 2, 3], [(0.0001, 0.0001), (0.0001, 0.0005), (0.0001, 0.0009)]),
        _way([2, 4], [(0.0001, 0.0005), (0.0008, 0.0005)]),
    ]
    graph = load_streets(_write(tmp_path, ways))
    assert sorted(graph.nodes) == [1, 2, 3, 4]
    assert len(graph.edges) == 3
    assert graph.length(graph.edges) == pytest.approx(44.5 + 44.5 + 78.0, rel=0.02)


def test_intermediate_nodes_are_merged_into_curves(tmp_path):
    points = [(0.0001, 0.0001 + 0.0001 * k) for k in range(5)]
    graph = load_streets(_write(tmp_path, [_way([1, 2, 3, 4, 5], points)]))
    assert graph.edges == [(1, 5)]
    assert len(graph.curve(1, 5)) == 5
    assert np.array_equal(graph.curve(5, 1), graph.curve(1, 5)[::-1])


def test_loops_and_parallel_streets_get_distinct_segments(tmp_path):
    ring = [(0.0001, 0.0001), (0.0001, 0.0004), (0.0004, 0.0004), (0.0001, 0.0001)]
    parallel = [(0.0001, 0.0001), (0.0003, 0.0006), (0.0001, 0.0004)]
    ways = [
        _way([1, 2, 3, 1], ring),
        _way([1, 5, 2], parallel),
    ]
    graph = load_streets(_write(tmp_path, ways))
    assert len(graph.edges) >= 4
    assert all(a != b for a, b in graph.edges)


def test_ways_are_cut_at_the_bounding_box_and_smallest_parts_dropped(tmp_path):
    ways = [
        _way([1, 2, 3], [(0.0001, 0.0001), (0.0001, 0.0005), (0.0001, 0.005)]),
        _way([7, 8], [(0.0008, 0.0008), (0.0009, 0.0009)]),
    ]
    graph = load_streets(_write(tmp_path, ways))
    assert sorted(graph.nodes) == [1, 2]


def test_a_way_with_a_single_node_inside_is_ignored(tmp_path):
    ways = [_way([1, 2], [(0.0001, 0.0001), (0.0001, 0.005)])]
    assert load_streets(_write(tmp_path, ways)).edges == []


def test_sample_streets_can_be_planned_on():
    graph = sample_streets()
    assert len(graph.edges) > 300
    assert 8000 < graph.length(graph.edges) < 20000
    a, b = graph.nearest_node((60, 40)), graph.nearest_node((690, 720))
    route = plan_route(graph, a, b, 2500.0, iterations=3)
    assert route.length <= 2500.0 + 1e-6 and route.gain > 1500.0
