"""The web app: an interactive map that plans routes with the planner.

``create_app`` returns a FastAPI application with a JSON API and a one-page front end
(Leaflet, no build step). Run it with ``street-sweeper serve``. The maps, the matching and
the planning live on the server; the page draws, asks, and remembers which streets are run.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Literal

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from street_sweeper.gpx import route_lonlat, route_to_gpx
from street_sweeper.matching import Matcher
from street_sweeper.osm import (
    SAMPLES,
    bbox_around,
    fetch_streets,
    load_streets,
    map_title,
    sample_streets,
)
from street_sweeper.planner import (
    Node,
    Route,
    Segment,
    StreetGraph,
    plan_loops,
    plan_route,
    scaled_effort,
)
from street_sweeper.postman import cover_everything
from street_sweeper.streets import directions
from street_sweeper.synthetic import synthetic_history
from street_sweeper.tracks import Track, parse_tracks, split_tracks

STATIC = Path(__file__).parent / "web" / "static"

#: Methods the page offers; ``exact`` is left out because it can take minutes.
WEB_METHODS = ("alns", "ruin_recreate", "greedy", "nearest", "random")

#: Largest track file the page may upload, in bytes.
MAX_UPLOAD = 25_000_000

#: OpenStreetMap kinds counted as busy roads by the "avoid busy roads" setting.
BUSY = ("primary", "secondary", "tertiary")


class LatLon(BaseModel):
    """A position on the map."""

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class PlanRequest(BaseModel):
    """What to plan.

    ``mode`` ``route`` plans from ``start`` to ``stop``; ``loops`` plans ``runs`` loops
    from ``start``; ``everything`` plans as many loops from ``start`` as it takes to run
    every street. ``covered`` are the ids of the streets already run.
    """

    mode: Literal["route", "loops", "everything"] = "route"
    start: LatLon
    stop: LatLon | None = None
    runs: int = Field(3, ge=1, le=7)
    budget_m: float = Field(4000.0, ge=200.0, le=50000.0)
    method: Literal["alns", "ruin_recreate", "greedy", "nearest", "random"] = "alns"
    iterations: int = Field(150, ge=0, le=2000)
    avoid_busy: bool = False
    covered: list[int] = []


class HistoryRequest(BaseModel):
    """Made-up earlier runs from a home position, for trying the planner."""

    home: LatLon
    runs: int = Field(8, ge=1, le=30)
    seed: int = 0


class AreaRequest(BaseModel):
    """A new map to download: the square around a point."""

    center: LatLon
    radius_m: float = Field(700.0, ge=200.0, le=2000.0)
    title: str = Field("", max_length=60)
    footpaths: bool = False


class CityMap:
    """A street network with what the app needs around it, loaded when first used.

    Parameters
    ----------
    title : str
        Name of the map on the page.
    load : callable
        Returns the street network, with a ``projection``.
    runs : iterable of Track
        Recorded runs; the streets they follow start out as run.
    """

    def __init__(
        self, title: str, load: Callable[[], StreetGraph], runs: Iterable[Track] = ()
    ) -> None:
        """Remember how to load the network."""
        self.title = title
        self._load, self._runs = load, list(runs)
        self._lock = threading.RLock()
        self._ready = False

    def _prepare(self) -> None:
        self.graph = self._load()
        if self.graph.projection is None:
            raise ValueError(
                "the street network has no projection to latitude and longitude"
            )
        self.matcher = Matcher(self.graph)
        self._xy = np.array([self.graph.positions[n] for n in self.graph.nodes])
        self.run = self.match(self._runs)[0] if self._runs else set()
        self._ready = True

    def match(self, tracks: Iterable[Track]) -> tuple[set[Segment], float]:
        """Return the streets the tracks follow, and the metres of streets they touch."""
        low, high = self._xy.min(axis=0) - 200, self._xy.max(axis=0) + 200
        near = []
        for track in split_tracks(tracks):
            xy = track.to_xy(self.graph.projection)
            if ((xy >= low) & (xy <= high)).all(axis=1).any():
                near.append(xy)
        return self.matcher.covered_with_length(near)

    def snap(self, point: LatLon) -> Node:
        """Return the intersection closest to a position."""
        xy = self.graph.projection.forward(point.lat, point.lon)
        gaps = np.linalg.norm(self._xy - xy, axis=1)
        k = int(np.argmin(gaps))
        if gaps[k] > 1000:
            raise HTTPException(422, "this place is not on the map")
        return self.graph.nodes[k]

    def ids(self, segments: Iterable[Segment]) -> list[int]:
        """Return the ids of streets: their positions in ``graph.edges``."""
        index, edge_id = self.graph._index, self.graph.edge_id
        return sorted(edge_id[(index[a], index[b])] for a, b in segments)

    def streets(self, ids: Iterable[int]) -> set[Segment]:
        """Return the streets with the given ids."""
        out = set()
        for i in ids:
            if not 0 <= i < len(self.graph.edges):
                raise HTTPException(422, f"unknown street id {i}")
            out.add(self.graph.edges[i])
        return out

    def describe(self) -> dict:
        """Return the streets as GeoJSON, with the box and centre of the map."""
        graph = self.graph
        features = []
        for i, edge in enumerate(graph.edges):
            line = graph.projection.inverse(graph.curve(*edge))
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "id": i,
                        "kind": graph.kinds.get(edge, ""),
                        "name": graph.names.get(edge, ""),
                        "length": round(graph.lengths[edge], 1),
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": np.round(line[:, ::-1], 6).tolist(),
                    },
                }
            )
        low, high = self._xy.min(axis=0), self._xy.max(axis=0)
        home = graph.nearest_node((low + high) / 2)
        return {
            "type": "FeatureCollection",
            "features": features,
            "title": self.title,
            "bounds": graph.projection.inverse(np.array([low, high])).tolist(),
            "home": graph.projection.inverse(graph.positions[home]).tolist(),
            "total_m": graph.length(graph.edges),
            "run": self.ids(self.run),
        }

    def _route(self, route: Route, number: int) -> dict:
        name = f"{self.title}, run {number}: {route.length / 1000:.1f} km"
        steps = directions(self.graph, route.nodes)
        return {
            "coords": np.round(route_lonlat(self.graph, route), 6).tolist(),
            "length_m": route.length,
            "new_m": route.gain,
            "new_ids": self.ids(route.new),
            "used_ids": self.ids(route.segments),
            "directions": [
                {"text": s.text, "at_m": s.at, "length_m": s.length} for s in steps
            ],
            "gpx": route_to_gpx(self.graph, route, name, turns=True),
        }

    def plan(self, request: PlanRequest) -> dict:
        """Plan what a request asks for."""
        graph = self.graph
        start = self.snap(request.start)
        covered = self.streets(request.covered)
        weights = (
            graph.weights(**dict.fromkeys(BUSY, 0.1)) if request.avoid_busy else None
        )
        settings = {
            "iterations": scaled_effort(graph, request.iterations),
            "method": request.method,
            "weights": weights,
        }
        bound, far = None, 0.0
        if request.mode == "everything":
            tries = 20 if len(graph.edges) < 1000 else 5
            cover = cover_everything(graph, start, request.budget_m, covered, tries)
            routes, bound = cover.routes, cover.bound
            far = graph.length(cover.unreachable)
        elif request.mode == "loops":
            budgets = [request.budget_m] * request.runs
            routes = plan_loops(graph, start, budgets, covered, rounds=1, **settings)
            routes = [r for r in routes if r.gain > 0]
            if not routes:
                far = graph.length(set(graph.edges) - covered)
        else:
            if request.stop is None:
                raise HTTPException(422, "a route needs a stop")
            stop = self.snap(request.stop)
            routes = [
                plan_route(graph, start, stop, request.budget_m, covered, **settings)
            ]
        return {
            "routes": [self._route(r, k) for k, r in enumerate(routes, start=1)],
            "total_new_m": sum(r.gain for r in routes),
            "total_m": sum(r.length for r in routes),
            "fewest_runs": bound,
            "too_far_m": far,
        }

    def __enter__(self) -> CityMap:
        """Take the map for one request: the caches of a network are not thread-safe."""
        self._lock.acquire()
        try:
            if not self._ready:
                self._prepare()
        except BaseException:
            self._lock.release()
            raise
        return self

    def __exit__(self, *error: object) -> None:
        """Hand the map to the next request."""
        self._lock.release()


def sample_maps(runs: Sequence[Track] = ()) -> dict[str, CityMap]:
    """Return the maps that come with the package, by id."""

    def load(name: str) -> Callable[[], StreetGraph]:
        return lambda: sample_streets(name)

    return {name: CityMap(title, load(name), runs) for name, title in SAMPLES.items()}


def map_file(path: str | Path, runs: Sequence[Track] = ()) -> CityMap:
    """Return the map of a street file written by :func:`~street_sweeper.osm.fetch_streets`."""
    title = map_title(path) or Path(path).stem
    return CityMap(title, lambda: load_streets(path), runs)


async def _read(request: Request, name: str) -> bytes:
    """Return the body of an upload, and stop reading when it is too large."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_UPLOAD:
            raise HTTPException(413, f"{name} is larger than {MAX_UPLOAD // 10**6} MB")
    return bytes(body)


def create_app(
    maps: Mapping[str, CityMap] | None = None,
    folder: str | Path | None = None,
    runs: Sequence[Track] = (),
    fetch: Callable[..., Path] = fetch_streets,
) -> FastAPI:
    """Return the web application.

    Parameters
    ----------
    maps : mapping, optional
        The maps to offer by id, the first one shown at the start; the maps that come
        with the package when omitted.
    folder : str or pathlib.Path, optional
        Where maps downloaded from the page are kept, also for the next start. Without
        it the page cannot download maps.
    runs : sequence of Track
        Recorded runs, for the maps that are downloaded.
    fetch : callable
        Downloads the streets of a box into a file; for tests.
    """
    atlas = dict(maps if maps is not None else sample_maps(runs))
    app = FastAPI(title="street-sweeper")
    adding = threading.Lock()

    def find(map_id: str) -> CityMap:
        if map_id not in atlas:
            raise HTTPException(404, f"there is no map {map_id}")
        return atlas[map_id]

    @app.get("/api/maps")
    def list_maps() -> dict:
        """Return the maps, the planning methods and whether maps can be added."""
        return {
            "maps": [{"id": k, "title": m.title} for k, m in atlas.items()],
            "methods": list(WEB_METHODS),
            "can_add": folder is not None,
        }

    @app.post("/api/maps")
    def add_map(request: AreaRequest) -> dict:
        """Download the streets around a point from OpenStreetMap as a new map."""
        if folder is None:
            raise HTTPException(403, "this server does not download maps")
        with adding:
            taken = [int(k[5:]) for k in atlas if k[:5] == "area-" and k[5:].isdigit()]
            map_id = f"area-{max(taken, default=0) + 1}"
            title = request.title.strip() or f"Area {map_id[5:]}"
            path = Path(folder) / f"{map_id}.json"
            box = bbox_around(request.center.lat, request.center.lon, request.radius_m)
            try:
                fetch(box, path, title, request.footpaths)
                load_streets(path)
            except (ConnectionError, ValueError) as error:
                path.unlink(missing_ok=True)
                status = 502 if isinstance(error, ConnectionError) else 422
                raise HTTPException(status, str(error)) from error
            atlas[map_id] = map_file(path, runs)
        return {"id": map_id, "title": title}

    @app.get("/api/maps/{map_id}")
    def network(map_id: str) -> dict:
        """Return the streets of a map as GeoJSON, with those already run."""
        with find(map_id) as city:
            return city.describe()

    @app.post("/api/maps/{map_id}/history")
    def history(map_id: str, request: HistoryRequest) -> dict:
        """Return the ids of the streets that made-up runs from home follow."""
        with find(map_id) as city:
            tracks = synthetic_history(
                city.graph, city.snap(request.home), request.runs, seed=request.seed
            )
            return {"covered": city.ids(city.matcher.covered(tracks))}

    @app.post("/api/maps/{map_id}/tracks")
    async def tracks(map_id: str, request: Request, name: str) -> dict:
        """Match an uploaded GPX, TCX or FIT file and return the streets it follows.

        The file is the request body and ``name`` its file name, which says the
        format. Nothing is stored: the answer holds street ids only.
        """
        city = find(map_id)
        body = await _read(request, name)

        def work() -> dict:
            try:
                found = parse_tracks(name, body)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
            with city:
                run, metres = city.match(found)
                return {
                    "covered": city.ids(run),
                    "tracks": len(found),
                    "track_km": sum(t.length() for t in found) / 1000,
                    "matched_km": metres / 1000,
                }

        return await run_in_threadpool(work)

    @app.post("/api/maps/{map_id}/plan")
    def plan(map_id: str, request: PlanRequest) -> dict:
        """Plan runs and return them as coordinates, directions and GPX."""
        with find(map_id) as city:
            t0 = time.perf_counter()
            try:
                answer = city.plan(request)
            except ValueError as error:
                raise HTTPException(400, str(error)) from error
            return {**answer, "seconds": time.perf_counter() - t0}

    @app.get("/")
    def index() -> FileResponse:
        """Serve the page."""
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
