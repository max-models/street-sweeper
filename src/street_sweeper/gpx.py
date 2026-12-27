"""GPX files of planned routes and recorded tracks, for a watch or a phone."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from xml.sax.saxutils import escape

import numpy as np

from street_sweeper.planner import Route, StreetGraph
from street_sweeper.streets import directions
from street_sweeper.tracks import Track


def route_lonlat(graph: StreetGraph, route: Route) -> np.ndarray:
    """Return the points of a route as ``(lat, lon)`` in degrees, shape ``(m, 2)``.

    The points follow the curves of the streets. The network needs a ``projection``.
    """
    if graph.projection is None:
        raise ValueError(
            "the street network has no projection to latitude and longitude"
        )
    return graph.projection.inverse(graph.walk(route.nodes))


def _document(name: str, waypoints: Iterable[str], points: Iterable[str]) -> str:
    """Return a GPX 1.1 document with one track."""
    title = escape(name)
    return "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<gpx version="1.1" creator="street-sweeper" '
            'xmlns="http://www.topografix.com/GPX/1/1">',
            f"  <metadata><name>{title}</name></metadata>",
            *waypoints,
            f"  <trk>\n    <name>{title}</name>\n    <trkseg>",
            *points,
            "    </trkseg>\n  </trk>\n</gpx>\n",
        ]
    )


def route_to_gpx(
    graph: StreetGraph,
    route: Route,
    name: str = "street-sweeper route",
    turns: bool = False,
) -> str:
    """Return a route as a GPX 1.1 document with one track.

    Parameters
    ----------
    graph : StreetGraph
        The street network, with a ``projection``.
    route : Route
        The route to write.
    name : str
        Name of the track.
    turns : bool
        Also write the directions as waypoints, one per turn; many watches and apps
        show them on the way.
    """
    points = [
        f'      <trkpt lat="{lat:.7f}" lon="{lon:.7f}"></trkpt>'
        for lat, lon in route_lonlat(graph, route)
    ]
    waypoints = []
    if turns:
        for step in directions(graph, route.nodes):
            lat, lon = graph.projection.inverse(graph.positions[step.node])
            waypoints.append(
                f'  <wpt lat="{lat:.7f}" lon="{lon:.7f}">'
                f"<name>{escape(step.text)}</name></wpt>"
            )
    return _document(name, waypoints, points)


def track_to_gpx(track: Track, name: str = "run") -> str:
    """Return a recorded track as a GPX 1.1 document, with the times if it has them."""
    stamps = [""] * len(track)
    if track.time is not None:
        stamps = [
            "<time>"
            + datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            + "</time>"
            for t in track.time.tolist()
        ]
    points = [
        f'      <trkpt lat="{lat:.7f}" lon="{lon:.7f}">{stamp}</trkpt>'
        for lat, lon, stamp in zip(track.lat, track.lon, stamps, strict=True)
    ]
    return _document(name, [], points)
