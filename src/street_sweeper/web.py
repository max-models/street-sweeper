"""The web app: an interactive map that plans routes with the planner.

``create_app`` returns a FastAPI application with a JSON API and a one-page front end
(Leaflet, no build step). Run it with ``street-sweeper serve``. The network, the covered
streets and the planning all live on the server; the page only draws and asks.
"""

from __future__ import annotations

import time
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
from street_sweeper.osm import sample_streets
from street_sweeper.planner import (
    Route,
    Segment,
    StreetGraph,
    plan_loops,
    plan_route,
)
from street_sweeper.synthetic import synthetic_history
from street_sweeper.tracks import parse_fit, parse_gpx, split_tracks

STATIC = Path(__file__).parent / "web" / "static"

#: Methods the page offers; ``exact`` is left out because it can take minutes.
WEB_METHODS = ("alns", "ruin_recreate", "greedy", "nearest", "random")

#: Largest track file the page may upload, in bytes.
MAX_UPLOAD = 25_000_000

#: OpenStreetMap kinds counted as busy roads by the "avoid busy roads" setting.
BUSY = ("primary", "secondary", "tertiary")


class LatLon(BaseModel):
    """A position on the map."""

    lat: float
    lon: float


class PlanRequest(BaseModel):
    """What to plan.

    ``mode`` ``route`` plans from ``start`` to ``stop``; ``loops`` plans ``runs`` loops
    that start and end at ``start``. ``covered`` are the ids of the streets already run.
    """

    mode: Literal["route", "loops"] = "route"
    start: LatLon
    stop: LatLon | None = None
    runs: int = Field(3, ge=1, le=5)
    budget_m: float = Field(4000.0, ge=200.0, le=25000.0)
    method: Literal["alns", "ruin_recreate", "greedy", "nearest", "random"] = "alns"
    iterations: int = Field(150, ge=0, le=2000)
    avoid_busy: bool = False
    covered: list[int] = []


class HistoryRequest(BaseModel):
    """Made-up earlier runs from a home position, for trying the planner."""

    home: LatLon
    runs: int = Field(8, ge=1, le=30)
    seed: int = 0


def create_app(graph: StreetGraph | None = None) -> FastAPI:
    """Return the web application for a street network (the Munich sample by default)."""
    graph = graph or sample_streets()
    if graph.projection is None:
        raise ValueError(
            "the street network has no projection to latitude and longitude"
        )
    app = FastAPI(title="street-sweeper")

    node_xy = np.array([graph.positions[n] for n in graph.nodes])
    matcher = Matcher(graph)

    def snap(point: LatLon) -> int:
        xy = graph.projection.forward(point.lat, point.lon)
        return int(np.argmin(np.linalg.norm(node_xy - xy, axis=1)))

    def ids(segments) -> list[int]:
        return sorted(
            graph.edge_id[(graph._index[a], graph._index[b])] for a, b in segments
        )

    def segments_of(edge_ids: list[int]) -> set[Segment]:
        out = set()
        for i in edge_ids:
            if not 0 <= i < len(graph.edges):
                raise HTTPException(422, f"unknown street id {i}")
            out.add(graph.edges[i])
        return out

    def describe(route: Route) -> dict:
        coords = route_lonlat(graph, route)
        return {
            "coords": np.round(coords, 6).tolist(),
            "length_m": route.length,
            "new_m": route.gain,
            "new_ids": ids(route.new),
            "used_ids": ids(route.segments),
            "gpx": route_to_gpx(graph, route),
        }

    @app.get("/api/network")
    def network() -> dict:
        """Return the streets as GeoJSON with their id, kind and length."""
        features = []
        for i, edge in enumerate(graph.edges):
            line = graph.projection.inverse(graph.curve(*edge))
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "id": i,
                        "kind": graph.kinds.get(edge, ""),
                        "length": round(graph.lengths[edge], 1),
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": np.round(line[:, ::-1], 6).tolist(),
                    },
                }
            )
        lat, lon = graph.projection.inverse(
            np.mean([graph.positions[n] for n in graph.nodes], axis=0)
        )
        return {
            "type": "FeatureCollection",
            "features": features,
            "center": [float(lat), float(lon)],
            "total_m": graph.length(graph.edges),
            "methods": list(WEB_METHODS),
        }

    @app.post("/api/history")
    def history(request: HistoryRequest) -> dict:
        """Return the ids of the streets that made-up runs from home cover."""
        home = graph.nodes[snap(request.home)]
        tracks = synthetic_history(
            graph, home, request.runs, steps=120, seed=request.seed
        )
        return {"covered": ids(matcher.covered(tracks))}

    @app.post("/api/tracks")
    async def tracks(request: Request, name: str) -> dict:
        """Match an uploaded GPX or FIT file and return the streets it follows.

        The file is the request body and ``name`` its file name, which says the
        format. Nothing is stored: the answer holds street ids only.
        """
        suffix = Path(name).suffix.lower()
        if suffix not in (".gpx", ".fit"):
            raise HTTPException(422, f"{name}: only .gpx and .fit files can be loaded")
        body = await request.body()
        if len(body) > MAX_UPLOAD:
            raise HTTPException(413, f"{name} is larger than {MAX_UPLOAD // 10**6} MB")

        def work() -> dict:
            parse = parse_gpx if suffix == ".gpx" else parse_fit
            try:
                found = split_tracks(parse(body))
            except (ValueError, SyntaxError, IndexError, KeyError) as error:
                raise HTTPException(422, f"{name}: not a valid file") from error
            xy = [t.to_xy(graph.projection) for t in found]
            lengths = matcher.covered_length(xy)
            run = matcher.covered(xy)
            return {
                "covered": ids(run),
                "tracks": len(found),
                "track_km": sum(t.length() for t in found) / 1000,
                "matched_km": sum(lengths.values()) / 1000,
            }

        return await run_in_threadpool(work)

    @app.post("/api/plan")
    def plan(request: PlanRequest) -> dict:
        """Plan a route, or loops from home, and return them as coordinates and GPX."""
        start = graph.nodes[snap(request.start)]
        covered = segments_of(request.covered)
        weights = (
            graph.weights(**dict.fromkeys(BUSY, 0.1)) if request.avoid_busy else None
        )
        t0 = time.perf_counter()
        try:
            if request.mode == "loops":
                end = start
                routes = plan_loops(
                    graph,
                    start,
                    request.runs,
                    request.budget_m,
                    covered,
                    rounds=1,
                    iterations=request.iterations,
                    method=request.method,
                    weights=weights,
                )
            else:
                if request.stop is None:
                    raise HTTPException(422, "a route needs a stop")
                end = graph.nodes[snap(request.stop)]
                routes = [
                    plan_route(
                        graph,
                        start,
                        end,
                        request.budget_m,
                        covered,
                        iterations=request.iterations,
                        method=request.method,
                        weights=weights,
                    )
                ]
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        total_new = sum(r.gain for r in routes)
        return {
            "routes": [describe(r) for r in routes],
            "total_new_m": total_new,
            "seconds": time.perf_counter() - t0,
            "start": graph.projection.inverse(graph.positions[start]).tolist(),
            "stop": graph.projection.inverse(graph.positions[end]).tolist(),
        }

    @app.get("/")
    def index() -> FileResponse:
        """Serve the page."""
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
