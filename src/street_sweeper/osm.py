"""Street networks from OpenStreetMap data.

:func:`load_streets` reads a file written by ``scripts/fetch_osm.py``, projects it to
metres and joins the ways into a :class:`~street_sweeper.planner.StreetGraph` whose
segments run between junctions and follow the curve of the street. The map data is
(c) OpenStreetMap contributors and available under the
`ODbL <https://www.openstreetmap.org/copyright>`_.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from street_sweeper.planner import Node, StreetGraph, segment

#: Where the streets bundled with the package are.
DATA = Path(__file__).parent / "data"

_EARTH_RADIUS = 6_371_000.0


def _largest_part(graph: StreetGraph) -> StreetGraph:
    """Return the graph restricted to its largest connected component."""
    seen: set = set()
    best: set = set()
    for root in graph.nodes:
        if root in seen:
            continue
        part, stack = {root}, [root]
        while stack:
            for nb in graph.neighbours[stack.pop()]:
                if nb not in part:
                    part.add(nb)
                    stack.append(nb)
        seen |= part
        if len(part) > len(best):
            best = part
    if len(best) == len(graph.nodes):
        return graph
    edges = [e for e in graph.edges if e[0] in best]
    return StreetGraph(
        {n: graph.positions[n] for n in best},
        edges,
        graph.geometry,
        graph.kinds,
        graph.projection,
    )


class LocalProjection:
    """Metres east and north of a reference point, and back to latitude and longitude.

    An equirectangular projection, accurate to well under a metre across a city.

    Parameters
    ----------
    lat, lon : float
        The point mapped to the origin, in degrees.
    """

    def __init__(self, lat: float, lon: float) -> None:
        """Set the reference point."""
        self.lat, self.lon = lat, lon
        self._scale = np.pi / 180 * _EARTH_RADIUS
        self._cos = float(np.cos(np.radians(lat)))

    def forward(self, lat: float, lon: float) -> np.ndarray:
        """Return the position ``(x, y)`` in metres of a latitude and longitude."""
        return np.array(
            [
                (lon - self.lon) * self._scale * self._cos,
                (lat - self.lat) * self._scale,
            ]
        )

    def inverse(self, xy: np.ndarray) -> np.ndarray:
        """Return ``(lat, lon)`` in degrees for positions of shape ``(..., 2)`` in metres."""
        xy = np.asarray(xy, dtype=float)
        return np.stack(
            [
                self.lat + xy[..., 1] / self._scale,
                self.lon + xy[..., 0] / (self._scale * self._cos),
            ],
            axis=-1,
        )


def load_streets(
    path: str | Path, origin: tuple[float, float] | None = None
) -> StreetGraph:
    """Read a street file and return the network, in metres from the south-west corner.

    Ways are cut at the bounding box, joined at shared nodes and merged into segments
    between junctions and dead ends. Only the largest connected part is kept.

    Parameters
    ----------
    path : str or pathlib.Path
        A file written by ``scripts/fetch_osm.py``.
    origin : tuple of float, optional
        ``(lat, lon)`` of the point mapped to the origin; the bounding box's
        south-west corner when omitted.
    """
    data = json.loads(Path(path).read_text())
    south, west, north, east = data["bbox"]
    lat0, lon0 = origin or (south, west)
    projection = LocalProjection(lat0, lon0)
    project = projection.forward

    # runs of consecutive nodes of the ways that lie inside the bounding box
    runs: list[list[tuple[int, np.ndarray]]] = []
    run_kind: list[str] = []
    for way in data["ways"]:
        current: list[tuple[int, np.ndarray]] = []
        for node, lat, lon in zip(way["nodes"], way["lat"], way["lon"], strict=True):
            if south <= lat <= north and west <= lon <= east:
                current.append((node, project(lat, lon)))
            else:
                runs.append(current)
                run_kind.append(way.get("highway", ""))
                current = []
        runs.append(current)
        run_kind.append(way.get("highway", ""))
    kept = [(r, k) for r, k in zip(runs, run_kind, strict=True) if len(r) > 1]
    runs = [r for r, _ in kept]
    run_kind = [k for _, k in kept]

    uses: dict[int, int] = defaultdict(int)
    for run in runs:
        for k, (node, _) in enumerate(run):
            uses[node] += 1 if k in (0, len(run) - 1) else 2
    junctions = {n for n, u in uses.items() if u != 2}

    positions: dict[Node, np.ndarray] = {}
    geometry: dict = {}
    kinds: dict = {}
    edges: list = []
    fresh = -1  # ids of the nodes added to split loops and parallel segments

    def add(a: int, b: int, curve: list[np.ndarray], kind: str) -> None:
        nonlocal fresh
        if a == b or segment(a, b) in geometry:
            # a loop or a second street between the same junctions: split it in two
            mid = len(curve) // 2
            if mid == 0 or len(curve) < 3:
                return
            node, fresh = fresh, fresh - 1
            positions[node] = curve[mid]
            add(a, node, curve[: mid + 1], kind)
            add(node, b, curve[mid:], kind)
            return
        key = segment(a, b)
        line = np.array(curve if a == key[0] else curve[::-1])
        geometry[key] = line
        kinds[key] = kind
        edges.append(key)

    for run, kind in zip(runs, run_kind, strict=True):
        start = 0
        for k in range(1, len(run)):
            if run[k][0] in junctions or k == len(run) - 1:
                a, b = run[start][0], run[k][0]
                positions[a], positions[b] = run[start][1], run[k][1]
                add(a, b, [p for _, p in run[start : k + 1]], kind)
                start = k

    graph = StreetGraph(positions, edges, geometry, kinds, projection)
    return _largest_part(graph)


def sample_streets(name: str = "maxvorstadt", **kwargs) -> StreetGraph:
    """Return the street network of a map bundled with the package.

    Parameters
    ----------
    name : str
        ``"maxvorstadt"``: about 750 m by 780 m of central Munich.
    **kwargs
        Passed on to :func:`load_streets`.
    """
    return load_streets(DATA / f"{name}.json", **kwargs)
