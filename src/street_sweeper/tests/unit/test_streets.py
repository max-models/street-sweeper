"""Streets by name and directions."""

import numpy as np
import pytest

from street_sweeper.osm import sample_streets
from street_sweeper.planner import StreetGraph, plan_route
from street_sweeper.streets import directions, street_progress


@pytest.fixture(scope="module")
def town():
    r"""A main street 1-2-3-4 along x, a side street north at 2 and 3, a bend at 4."""
    positions = {
        1: (0, 0),
        2: (100, 0),
        3: (200, 0),
        4: (300, 0),
        5: (100, 100),
        6: (200, -100),
        7: (400, 60),
        8: (208, 0),
    }
    names = {
        (1, 2): "Main Street",
        (2, 3): "Main Street",
        (4, 8): "Main Street",
        (2, 5): "North Lane",
        (3, 6): "South Lane",
        (4, 7): "East Road",
    }
    edges = [*names, (3, 8)]
    return StreetGraph(positions, edges, names=names)


def _texts(town, nodes):
    return [s.text for s in directions(town, nodes)]


def test_progress(town):
    streets = {s.name: s for s in street_progress(town, {(1, 2), (2, 3), (2, 5)})}
    assert list(streets) == ["East Road", "Main Street", "North Lane", "South Lane"]
    main = streets["Main Street"]
    assert main.length == pytest.approx(292.0) and main.run == pytest.approx(200.0)
    assert not main.done and main.share == pytest.approx(200 / 292)
    assert streets["North Lane"].done and not streets["East Road"].run


def test_left_and_right(town):
    assert _texts(town, [1, 2, 5]) == [
        "Start on Main Street",
        "Turn left onto North Lane",
    ]
    assert _texts(town, [1, 2, 3, 6])[-1] == "Turn right onto South Lane"
    assert _texts(town, [6, 3, 2])[-1] == "Turn left onto Main Street"
    assert _texts(town, [8, 4, 7])[-1] == "Bear left onto East Road"


def test_the_junction_between_is_not_a_step(town):
    # 3-8 has no name and is 8 m long
    assert _texts(town, [1, 2, 3, 8, 4]) == ["Start on Main Street"]


def test_turning_around(town):
    steps = directions(town, [2, 5, 2, 3])
    assert [s.text for s in steps] == [
        "Start on North Lane",
        "Turn around on North Lane",
        "Turn left onto Main Street",
    ]
    assert [s.at for s in steps] == [0.0, 100.0, 200.0]
    assert steps[1].node == 5


def test_turn_on_the_same_street_and_sharp_turn():
    graph = StreetGraph(
        {1: (0, 0), 2: (100, 0), 3: (100, 100), 4: (0, 110)},
        [(1, 2), (2, 3), (3, 4)],
        names={(1, 2): "Ring", (2, 3): "Ring"},
    )
    assert _texts(graph, [1, 2, 3, 4]) == [
        "Start on Ring",
        "Turn left to stay on Ring",
        "Turn left onto the path",
    ]
    sharp = StreetGraph(
        {1: (0, 0), 2: (100, 0), 3: (0, 40)}, [(1, 2), (2, 3)], names={(2, 3): "Back"}
    )
    assert _texts(sharp, [1, 2, 3])[-1] == "Turn sharp left onto Back"


def test_no_route():
    graph = StreetGraph({1: (0, 0), 2: (1, 0)}, [(1, 2)])
    assert directions(graph, [1]) == []


def test_a_real_route_adds_up():
    graph = sample_streets()
    home = graph.nearest_node((700.0, 600.0))
    route = plan_route(graph, home, home, 5000.0, iterations=20)
    steps = directions(graph, route.nodes)
    assert sum(s.length for s in steps) == pytest.approx(route.length)
    assert np.all(np.diff([s.at for s in steps]) > 0)
    assert all(s.node in route.nodes for s in steps)
