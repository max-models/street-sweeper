"""Street networks from OpenStreetMap files."""

import json

import numpy as np
import pytest

from street_sweeper.osm import (
    SAMPLES,
    LocalProjection,
    bbox_around,
    fetch_streets,
    load_streets,
    map_title,
    sample_streets,
)
from street_sweeper.planner import plan_route


def _write(tmp_path, ways, bbox=(0.0, 0.0, 0.001, 0.001), **more):
    path = tmp_path / "streets.json"
    path.write_text(json.dumps({"bbox": list(bbox), "ways": ways, **more}))
    return path


def _way(nodes, points, highway="residential", name=""):
    return {
        "nodes": nodes,
        "lat": [p[0] for p in points],
        "lon": [p[1] for p in points],
        "highway": highway,
        "name": name,
    }


def test_ways_are_joined_at_junctions(tmp_path):
    # a T: the first way passes node 2, where the second way ends
    ways = [
        _way([1, 2, 3], [(0.0001, 0.0001), (0.0001, 0.0005), (0.0001, 0.0009)]),
        _way([2, 4], [(0.0001, 0.0005), (0.0008, 0.0005)], name="Side Street"),
    ]
    graph = load_streets(_write(tmp_path, ways))
    assert sorted(graph.nodes) == [1, 2, 3, 4]
    assert len(graph.edges) == 3
    assert graph.length(graph.edges) == pytest.approx(44.5 + 44.5 + 78.0, rel=0.02)
    assert graph.names == {(2, 4): "Side Street"}
    assert graph.kinds[(2, 4)] == "residential"


def test_intermediate_nodes_are_merged_into_curves(tmp_path):
    points = [(0.0001, 0.0001 + 0.0001 * k) for k in range(5)]
    graph = load_streets(_write(tmp_path, [_way([1, 2, 3, 4, 5], points)]))
    assert graph.edges == [(1, 5)]
    assert len(graph.curve(1, 5)) == 5
    assert np.array_equal(graph.curve(5, 1), graph.curve(1, 5)[::-1])


def test_a_street_goes_on_in_the_next_way(tmp_path):
    first = [(0.0001, 0.0001), (0.0001, 0.0004)]
    second = [(0.0001, 0.0008), (0.0001, 0.0004)]  # drawn the other way round
    same = [_way([1, 2], first, name="A"), _way([3, 2], second, name="A")]
    graph = load_streets(_write(tmp_path, same))
    assert graph.edges == [(1, 3)] and graph.names[(1, 3)] == "A"
    assert np.all(np.diff(graph.curve(1, 3)[:, 0]) > 0)
    other = [_way([1, 2], first, name="A"), _way([3, 2], second, name="B")]
    assert len(load_streets(_write(tmp_path, other)).edges) == 2
    # a short scrap joins the street it continues
    graph = load_streets(_write(tmp_path, other), min_stub=40.0)
    assert list(graph.names.values()) == ["B"]


def test_short_dead_ends_are_left_out(tmp_path):
    ways = [
        _way([1, 2, 3], [(0.0001, 0.0001), (0.0001, 0.0005), (0.0001, 0.0009)]),
        _way([2, 4], [(0.0001, 0.0005), (0.0002, 0.0005)]),
    ]
    path = _write(tmp_path, ways)
    assert load_streets(path).edges == [(1, 3)]
    assert len(load_streets(path, min_stub=0.0).edges) == 3
    # a map of nothing but stubs keeps one street
    assert len(load_streets(path, min_stub=500.0).edges) == 1


def test_loops_and_parallel_streets_get_distinct_segments(tmp_path):
    ring = [(0.0001, 0.0001), (0.0001, 0.0004), (0.0004, 0.0004), (0.0001, 0.0001)]
    parallel = [(0.0001, 0.0001), (0.0003, 0.0006), (0.0001, 0.0004)]
    graph = load_streets(
        _write(tmp_path, [_way([1, 2, 3, 1], ring), _way([1, 5, 2], parallel)])
    )
    direct = 33.4 + 33.4 + 47.2
    around = 2 * 22.2 + np.hypot(22.2, 55.6) + np.hypot(22.2, 22.2) - 2 * 22.2
    assert graph.length(graph.edges) == pytest.approx(direct + around, rel=0.03)
    assert all(a != b for a, b in graph.edges)


def test_a_roundabout_alone(tmp_path):
    ring = [(0.0001, 0.0001), (0.0001, 0.0004), (0.0004, 0.0004), (0.0001, 0.0001)]
    graph = load_streets(_write(tmp_path, [_way([1, 2, 3, 1], ring)]))
    assert len(graph.edges) == 3
    assert graph.length(graph.edges) == pytest.approx(33.4 + 33.4 + 47.2, rel=0.02)


def test_ways_are_cut_at_the_bounding_box_and_smallest_parts_dropped(tmp_path):
    ways = [
        _way([1, 2, 3], [(0.0001, 0.0001), (0.0001, 0.0005), (0.0001, 0.005)]),
        _way([7, 8], [(0.0008, 0.0008), (0.0009, 0.0009)]),
    ]
    graph = load_streets(_write(tmp_path, ways))
    assert sorted(graph.nodes) == [1, 2]


def test_no_streets(tmp_path):
    outside = [_way([1, 2], [(0.0001, 0.0001), (0.0001, 0.005)])]
    with pytest.raises(ValueError, match="no streets inside"):
        load_streets(_write(tmp_path, outside))
    path = [_way([1, 2], [(0.0001, 0.0001), (0.0001, 0.0009)], "footway")]
    with pytest.raises(ValueError, match="footpaths=True"):
        load_streets(_write(tmp_path, path))
    assert len(load_streets(_write(tmp_path, path), footpaths=True).edges) == 1
    assert len(load_streets(_write(tmp_path, path, footpaths=True)).edges) == 1


@pytest.mark.parametrize("name", SAMPLES)
def test_sample_streets_can_be_planned_on(name):
    graph = sample_streets(name)
    assert 20_000 < graph.length(graph.edges) < 50_000
    assert len(set(graph.names.values())) > 40
    a, b = graph.nearest_node((300, 300)), graph.nearest_node((700, 720))
    route = plan_route(graph, a, b, 2500.0, iterations=3)
    assert route.length <= 2500.0 + 1e-6 and route.gain > 1500.0


def test_unknown_sample():
    with pytest.raises(ValueError, match="munich"):
        sample_streets("atlantis")


def test_bbox_around():
    south, west, north, east = bbox_around(60.0, 10.0, 500.0)
    width, height = LocalProjection(60.0, 10.0).forward(north, east) * 2
    assert width == pytest.approx(1000.0) and height == pytest.approx(1000.0)
    assert south + north == pytest.approx(120.0) and west + east == pytest.approx(20.0)


ANSWER = {
    "elements": [
        {"type": "node"},
        {
            "type": "way",
            "tags": {"highway": "residential", "name": "Straße"},
            "nodes": [1, 2],
            "geometry": [
                {"lat": 48.1001, "lon": 11.5001},
                {"lat": 48.105, "lon": 11.5},
            ],
        },
    ]
}
BOX = (48.1, 11.5, 48.11, 11.51)


def test_fetch(tmp_path):
    asked = []

    def post(url, query):
        asked.append((url, query))
        return json.dumps(ANSWER).encode()

    path = fetch_streets(BOX, tmp_path / "new" / "my-town.json", post=post)
    assert len(asked) == 1 and "48.100000,11.500000,48.110000,11.510000" in asked[0][1]
    graph = load_streets(path, origin=(48.1, 11.5))
    assert list(graph.names.values()) == ["Straße"]
    assert map_title(path) == "My town"
    fetch_streets(BOX, path, "Home", True, post=post)
    assert map_title(path) == "Home" and json.loads(path.read_text())["footpaths"]


def test_fetch_tries_other_servers(tmp_path):
    answers = iter(
        [
            OSError("busy"),
            b"<html>not json</html>",
            json.dumps({"remark": "timed out", "elements": []}).encode(),
            json.dumps(ANSWER).encode(),
        ]
    )
    asked = []

    def post(url, query):
        asked.append(url)
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    settings = {"servers": ("a", "b"), "pause": 0.0, "post": post}
    lines = []
    fetch_streets(BOX, tmp_path / "x.json", progress=lines.append, **settings)
    assert asked == ["a", "b", "a", "b"]
    assert lines[:2] == ["asking a", "a did not answer: busy"]
    assert lines[-1] == "asking b"


def test_fetch_errors(tmp_path):
    path = tmp_path / "x.json"

    def busy(url, query):
        raise OSError("busy")

    with pytest.raises(ConnectionError, match="busy"):
        fetch_streets(BOX, path, attempts=2, pause=0.0, post=busy)
    with pytest.raises(ValueError, match="south, west, north, east"):
        fetch_streets((48.2, 11.5, 48.1, 11.6), path, post=busy)
    with pytest.raises(ValueError, match="limit of 25"):
        fetch_streets((48.0, 11.0, 49.0, 12.0), path, post=busy)
    with pytest.raises(ValueError, match="no streets"):
        fetch_streets(BOX, path, post=lambda u, q: b'{"elements": []}')
    assert not path.exists()


def test_road_tunnels_are_left_out(tmp_path):
    street = ANSWER["elements"][1]
    kinds = {"secondary": False, "pedestrian": True, "footway": True}
    ways = [
        {**street, "tags": {"highway": kind, "tunnel": "yes", "name": kind}}
        for kind in kinds
    ]
    passage = {"highway": "residential", "tunnel": "building_passage", "name": "gate"}
    ways.append({**street, "tags": passage})
    answer = json.dumps({"elements": ways}).encode()
    path = fetch_streets(BOX, tmp_path / "x.json", post=lambda url, query: answer)
    names = [way["name"] for way in json.loads(path.read_text())["ways"]]
    assert names == ["pedestrian", "footway", "gate"]


def test_post(monkeypatch):
    import io
    import urllib.request

    from street_sweeper.osm import _post

    asked = []

    def urlopen(request, timeout):
        asked.append(request)
        return io.BytesIO(b"{}")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert _post("https://x.org", "way;") == b"{}"
    assert asked[0].data == b"data=way%3B"
