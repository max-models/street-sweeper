"""The web app and GPX files."""

import pytest
from fastapi.testclient import TestClient

from street_sweeper.gpx import route_lonlat, route_to_gpx
from street_sweeper.osm import DATA, sample_streets
from street_sweeper.planner import StreetGraph, plan_route
from street_sweeper.tracks import parse_gpx
from street_sweeper.web import CityMap, create_app, sample_maps

START = {"lat": 48.1480, "lon": 11.5650}
STOP = {"lat": 48.1530, "lon": 11.5720}


@pytest.fixture(scope="module")
def graph():
    return sample_streets()


@pytest.fixture(scope="module")
def client(graph):
    return TestClient(create_app({"munich": CityMap("Munich", lambda: graph)}))


def _plan(client, **body):
    settings = {"start": START, "iterations": 10, **body}
    return client.post("/api/maps/munich/plan", json=settings)


def test_gpx(graph):
    a, b = graph.nearest_node((300, 300)), graph.nearest_node((900, 700))
    route = plan_route(graph, a, b, 4000, iterations=0)
    points = route_lonlat(graph, route)
    text = route_to_gpx(graph, route, name="a & b", turns=True)
    (track,) = parse_gpx(text)
    assert len(track) == len(points) >= len(route.nodes)
    assert track.length() == pytest.approx(route.length, rel=1e-3)
    assert "a &amp; b" in text and "<wpt" in text and "<name>Start on" in text
    assert "<wpt" not in route_to_gpx(graph, route)
    home = plan_route(graph, a, a, 0.0)
    assert route_lonlat(graph, home).shape == (1, 2)


def test_a_projection_is_needed():
    bare = StreetGraph({0: (0, 0), 1: (1, 0)}, [(0, 1)])
    route = plan_route(bare, 0, 1, 10, iterations=0)
    with pytest.raises(ValueError, match="projection"):
        route_lonlat(bare, route)
    city = CityMap("Bare", lambda: bare)
    for _ in range(2):  # a map that fails to load does not stay locked
        with pytest.raises(ValueError, match="projection"):
            with city:
                pass


def test_page_and_maps(client):
    assert "street-sweeper" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200
    data = client.get("/api/maps").json()
    assert data["maps"] == [{"id": "munich", "title": "Munich"}]
    assert "alns" in data["methods"] and "exact" not in data["methods"]
    assert not data["can_add"]
    assert client.get("/api/maps/atlantis").status_code == 404


def test_the_maps_of_the_package():
    maps = sample_maps()
    assert list(maps)[0] == "munich"
    with maps["amsterdam"] as city:
        assert city.describe()["title"].startswith("Amsterdam")


def test_network(client, graph):
    data = client.get("/api/maps/munich").json()
    assert len(data["features"]) == len(graph.edges)
    assert data["total_m"] == pytest.approx(graph.length(graph.edges))
    assert {"id", "kind", "length", "name"} <= data["features"][0]["properties"].keys()
    (south, west), (north, east) = data["bounds"]
    assert south < data["home"][0] < north and west < data["home"][1] < east
    assert data["run"] == []


def test_plan_route(client):
    data = _plan(client, stop=STOP, budget_m=4000).json()
    (route,) = data["routes"]
    assert route["length_m"] <= 4000 + 1e-6
    assert route["new_m"] > 0 and route["gpx"].startswith("<?xml")
    assert set(route["new_ids"]) <= set(route["used_ids"])
    assert route["directions"][0]["text"].startswith("Start on")
    assert data["fewest_runs"] is None
    # streets already run are not new
    again = _plan(client, stop=STOP, budget_m=4000, covered=route["used_ids"]).json()
    assert not set(again["routes"][0]["new_ids"]) & set(route["used_ids"])


def test_plan_loops_and_options(client):
    data = _plan(
        client, mode="loops", runs=2, budget_m=3000, avoid_busy=True, method="greedy"
    ).json()
    assert len(data["routes"]) == 2
    assert data["total_new_m"] == pytest.approx(sum(r["new_m"] for r in data["routes"]))


def test_no_empty_loops(client, graph):
    everything = list(range(len(graph.edges)))
    done = _plan(client, mode="loops", runs=2, covered=everything).json()
    assert done["routes"] == [] and done["too_far_m"] == 0
    first, *rest = everything
    more = _plan(client, mode="loops", runs=2, budget_m=9000, covered=rest).json()
    assert len(more["routes"]) == 1 and more["routes"][0]["new_ids"] == [first]
    near = _plan(client, mode="loops", budget_m=500, covered=everything[:-1]).json()
    left = graph.length([graph.edges[-1]])
    assert near["routes"] or near["too_far_m"] == pytest.approx(left)


def test_plan_everything(client, graph):
    data = _plan(client, mode="everything", budget_m=10_000).json()
    assert len(data["routes"]) >= data["fewest_runs"] >= 3
    assert data["total_new_m"] == pytest.approx(graph.length(graph.edges))
    assert data["too_far_m"] == 0
    everything = list(range(len(graph.edges)))
    done = _plan(client, mode="everything", covered=everything).json()
    assert done["routes"] == [] and done["total_m"] == 0


@pytest.mark.parametrize(
    ("body", "status", "text"),
    [
        ({}, 422, "needs a stop"),
        ({"stop": STOP, "covered": [10**9]}, 422, "unknown street"),
        ({"stop": STOP, "budget_m": 1}, 422, "greater than"),
        ({"stop": {"lat": 0, "lon": 0}}, 422, "not on the map"),
        ({"stop": STOP, "budget_m": 200}, 400, "over the budget"),
    ],
)
def test_plan_errors(client, body, status, text):
    response = _plan(client, **body)
    assert response.status_code == status and text in response.text


def test_history(client):
    url = "/api/maps/munich/history"
    data = client.post(url, json={"home": START, "runs": 4}).json()
    assert data["covered"] and data["covered"] == sorted(data["covered"])


def _upload(client, name, body):
    return client.post("/api/maps/munich/tracks", params={"name": name}, content=body)


@pytest.fixture(scope="module")
def recorded(graph):
    a, b = graph.nearest_node((300, 300)), graph.nearest_node((900, 700))
    return plan_route(graph, a, b, 5000, iterations=0)


def test_upload(client, graph, recorded):
    response = _upload(client, "run.gpx", route_to_gpx(graph, recorded))
    data = response.json()
    assert response.status_code == 200 and data["tracks"] == 1
    assert data["track_km"] == pytest.approx(recorded.length / 1000, rel=0.01)
    ids = {graph.edges.index(e) for e in recorded.segments}
    found = set(data["covered"])
    assert len(found & ids) >= 0.95 * len(ids) and len(found - ids) <= 0.05 * len(ids)


def test_a_run_elsewhere_covers_nothing(client):
    far = '<gpx><trk><trkseg><trkpt lat="1" lon="1"/><trkpt lat="1.001" lon="1"/></trkseg></trk></gpx>'
    data = _upload(client, "run.gpx", far).json()
    assert data["tracks"] == 1 and data["covered"] == [] and data["matched_km"] == 0


def test_upload_errors(client, monkeypatch):
    assert _upload(client, "run.kml", b"<x/>").status_code == 422
    assert _upload(client, "run.gpx", b"not xml").status_code == 422
    assert _upload(client, "run.fit", b"not a fit file at all").status_code == 422
    monkeypatch.setattr("street_sweeper.web.MAX_UPLOAD", 5)
    assert _upload(client, "run.gpx", b"<gpx>too big</gpx>").status_code == 413


def test_recorded_runs_are_there_at_the_start(graph, recorded):
    runs = parse_gpx(route_to_gpx(graph, recorded))
    app = create_app({"munich": CityMap("Munich", lambda: graph, runs)})
    data = TestClient(app).get("/api/maps/munich").json()
    run = sum(data["features"][i]["properties"]["length"] for i in data["run"])
    assert run == pytest.approx(recorded.gain, rel=0.05)


def test_add_an_area(tmp_path, graph):
    asked = []

    def fetch(box, path, title, footpaths):
        asked.append((title, footpaths))
        if title == "offline":
            raise ConnectionError("no server")
        path.write_text(
            "{}" if title == "empty" else (DATA / "amsterdam.json").read_text()
        )
        if title == "empty":
            raise ValueError("there are no streets in this area")
        return path

    maps = {"munich": CityMap("Munich", lambda: graph)}
    client = TestClient(create_app(maps, tmp_path, fetch=fetch))
    assert client.get("/api/maps").json()["can_add"]
    area = {"center": START, "title": " My streets ", "footpaths": True}
    assert client.post("/api/maps", json=area).json() == {
        "id": "area-1",
        "title": "My streets",
    }
    assert asked == [("My streets", True)]
    assert client.get("/api/maps/area-1").json()["features"]
    second = client.post("/api/maps", json={"center": START}).json()
    assert second == {"id": "area-2", "title": "Area 2"}
    for title, status in (("offline", 502), ("empty", 422)):
        answer = client.post("/api/maps", json={"center": START, "title": title})
        assert answer.status_code == status
    assert sorted(p.name for p in tmp_path.iterdir()) == ["area-1.json", "area-2.json"]


def test_a_server_without_a_folder_adds_nothing(client):
    assert client.post("/api/maps", json={"center": START}).status_code == 403
