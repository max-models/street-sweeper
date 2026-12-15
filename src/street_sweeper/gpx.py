"""GPX files of planned routes, for a watch or a phone."""

from __future__ import annotations

from xml.sax.saxutils import escape

import numpy as np

from street_sweeper.planner import Route, StreetGraph


def route_lonlat(graph: StreetGraph, route: Route) -> np.ndarray:
    """Return the points of a route as ``(lat, lon)`` in degrees, shape ``(m, 2)``.

    The points follow the curves of the streets. The network needs a ``projection``.
    """
    if graph.projection is None:
        raise ValueError(
            "the street network has no projection to latitude and longitude"
        )
    if len(route.nodes) < 2:
        xy = graph.positions[route.nodes[0]][None, :]
    else:
        parts = [
            graph.curve(a, b)[:-1]
            for a, b in zip(route.nodes[:-1], route.nodes[1:], strict=True)
        ]
        parts.append(graph.positions[route.nodes[-1]][None, :])
        xy = np.vstack(parts)
    return graph.projection.inverse(xy)


def route_to_gpx(
    graph: StreetGraph, route: Route, name: str = "street-sweeper route"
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
    """
    points = "\n".join(
        f'      <trkpt lat="{lat:.7f}" lon="{lon:.7f}"></trkpt>'
        for lat, lon in route_lonlat(graph, route)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<gpx version="1.1" creator="street-sweeper" xmlns="http://www.topografix.com/GPX/1/1">\n'
        f"  <metadata><name>{escape(name)}</name></metadata>\n"
        f"  <trk>\n    <name>{escape(name)}</name>\n    <trkseg>\n{points}\n    </trkseg>\n  </trk>\n"
        "</gpx>\n"
    )
