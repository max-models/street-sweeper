from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from street_sweeper.gpx import route_lonlat, route_to_gpx
from street_sweeper.osm import LocalProjection, sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.web import create_app


@pytest.fixture(scope="module")
def graph():
    return sample_streets()


@pytest.fixture(scope="module")
def client(graph):
    return TestClient(create_app(graph))


@pytest.fixture(scope="module")
def corners(client):
    center = client.get("/api/network").json()["center"]
    return (
        {"lat": center[0] - 0.002, "lon": center[1] - 0.003},
        {"lat": center[0] + 0.002, "lon": center[1] + 0.003},
    )


def test_projection_round_trip():
    projection = LocalProjection(48.15, 11.57)
    xy = projection.forward(48.152, 11.575)
    assert np.allclose(projection.inverse(xy), [48.152, 11.575])
    assert np.allclose(projection.forward(48.15, 11.57), 0)


def test_gpx(graph):
    nodes = graph.nodes
    route = plan_route(graph, nodes[0], nodes[-1], 8000, set(), iterations=0)
    points = route_lonlat(graph, route)
    assert points.shape[1] == 2 and len(points) >= len(route.nodes)
    gpx = route_to_gpx(graph, route, name="a & b")
    assert gpx.startswith("<?xml") and "a &amp; b" in gpx
    assert gpx.count("<trkpt") == len(points)


def test_gpx_needs_projection(graph):
    from street_sweeper.planner import StreetGraph

    bare = StreetGraph({0: (0, 0), 1: (1, 0)}, [(0, 1)])
    route = plan_route(bare, 0, 1, 10, set(), iterations=0)
    with pytest.raises(ValueError, match="projection"):
        route_lonlat(bare, route)
    with pytest.raises(ValueError, match="projection"):
        create_app(bare)


def test_single_node_route(graph):
    route = SimpleNamespace(nodes=[graph.nodes[0]])
    assert route_lonlat(graph, route).shape == (1, 2)


def test_network(client):
    data = client.get("/api/network").json()
    assert data["features"] and data["total_m"] > 1000
    assert "alns" in data["methods"] and "exact" not in data["methods"]
    props = data["features"][0]["properties"]
    assert {"id", "kind", "length"} <= props.keys()


def test_page(client):
    assert "street-sweeper" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200


def test_plan_route(client, corners):
    start, stop = corners
    body = {"start": start, "stop": stop, "budget_m": 4000, "iterations": 20}
    data = client.post("/api/plan", json=body).json()
    (route,) = data["routes"]
    assert route["length_m"] <= 4000 + 1e-6
    assert route["new_m"] > 0 and route["gpx"].startswith("<?xml")
    assert set(route["new_ids"]) <= set(route["used_ids"])
    # Already run streets are not new.
    again = client.post("/api/plan", json={**body, "covered": route["used_ids"]}).json()
    assert again["routes"][0]["new_m"] < route["new_m"]


def test_plan_loops_and_options(client, corners):
    start, _ = corners
    body = {
        "mode": "loops",
        "start": start,
        "runs": 2,
        "budget_m": 3000,
        "iterations": 10,
        "avoid_busy": True,
        "method": "greedy",
    }
    data = client.post("/api/plan", json=body).json()
    assert len(data["routes"]) == 2
    assert data["total_new_m"] == pytest.approx(sum(r["new_m"] for r in data["routes"]))


def test_plan_errors(client, corners):
    start, _ = corners
    assert client.post("/api/plan", json={"start": start}).status_code == 422
    bad = {"start": start, "stop": start, "covered": [10**9]}
    assert client.post("/api/plan", json=bad).status_code == 422
    assert (
        client.post("/api/plan", json={"start": start, "budget_m": 1}).status_code
        == 422
    )


def test_plan_value_error(client, corners, monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError("no route")

    monkeypatch.setattr("street_sweeper.web.plan_route", fail)
    body = {"start": corners[0], "stop": corners[1]}
    response = client.post("/api/plan", json=body)
    assert response.status_code == 400 and "no route" in response.text


def test_history(client, corners):
    data = client.post("/api/history", json={"home": corners[0], "runs": 4}).json()
    assert data["covered"] and data["covered"] == sorted(data["covered"])


def _upload(client, name, body):
    return client.post("/api/tracks", params={"name": name}, content=body)


def test_upload_gpx(client, graph):
    nodes = graph.nodes
    route = plan_route(graph, nodes[0], nodes[-1], 5000, set(), iterations=0)
    response = _upload(client, "run.gpx", route_to_gpx(graph, route))
    data = response.json()
    assert response.status_code == 200 and data["tracks"] == 1
    ids = {graph.edge_id[(graph._index[a], graph._index[b])] for a, b in route.segments}
    found = set(data["covered"])
    assert len(found & ids) >= 0.8 * len(ids) and len(found - ids) <= 0.2 * len(ids)
    assert data["track_km"] == pytest.approx(route.length / 1000, rel=0.05)


def test_upload_fit(client, graph):
    from street_sweeper.tests.unit.test_tracks import _fit, _semi

    lat, lon = graph.projection.inverse(graph.positions[graph.nodes[0]])
    fixes = [(_semi(lat + k * 5e-5), _semi(lon), 1_000_000_000 + k) for k in range(30)]
    data = _upload(client, "Run.FIT", _fit(fixes)).json()
    assert data["tracks"] == 1


def test_upload_errors(client, monkeypatch):
    assert _upload(client, "run.tcx", b"<x/>").status_code == 422
    assert _upload(client, "run.gpx", b"not xml").status_code == 422
    assert _upload(client, "run.fit", b"not a fit file at all").status_code == 422
    monkeypatch.setattr("street_sweeper.web.MAX_UPLOAD", 5)
    assert _upload(client, "run.gpx", b"<gpx>too big</gpx>").status_code == 413
