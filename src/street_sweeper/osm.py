"""Street networks from OpenStreetMap data.

:func:`fetch_streets` downloads the streets of an area into a file, and
:func:`load_streets` reads such a file, projects it to metres and joins the ways into a
:class:`~street_sweeper.planner.StreetGraph` whose segments run between junctions and
follow the curve of the street. :func:`sample_streets` loads one of the maps that come
with the package. The map data is (c) OpenStreetMap contributors and available under the
`ODbL <https://www.openstreetmap.org/copyright>`_.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from street_sweeper.planner import Node, StreetGraph, segment

#: Where the streets bundled with the package are.
DATA = Path(__file__).parent / "data"

#: The maps in :data:`DATA`: name and what it shows.
SAMPLES = {
    "munich": "Munich, Maxvorstadt",
    "barcelona": "Barcelona, Eixample",
    "venice": "Venice, San Polo and San Marco",
    "manhattan": "New York, West Village",
    "amsterdam": "Amsterdam, Jordaan",
}

#: Kinds of ways that are not streets: left out by ``load_streets(footpaths=False)``.
FOOTPATHS = ("footway", "path", "cycleway", "track", "steps")

#: Kinds of ways that :func:`fetch_streets` downloads.
HIGHWAYS = (
    "primary",
    "secondary",
    "tertiary",
    "unclassified",
    "residential",
    "living_street",
    "pedestrian",
    *FOOTPATHS,
)

#: Public Overpass servers, tried in turn.
OVERPASS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)

#: Largest area to download in square kilometres.
MAX_AREA = 25.0

_EARTH_RADIUS = 6_371_000.0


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

    def forward(self, lat, lon) -> np.ndarray:
        """Return ``(x, y)`` in metres of latitudes and longitudes, ``x`` and ``y`` first."""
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


@dataclass
class _Piece:
    """A stretch of street between two nodes, while the network is put together."""

    a: Node
    b: Node
    curve: np.ndarray
    kind: str
    name: str

    @property
    def length(self) -> float:
        return float(np.linalg.norm(np.diff(self.curve, axis=0), axis=1).sum())

    def away_from(self, node: Node) -> np.ndarray:
        """Return the curve so that it starts at ``node``."""
        return self.curve if self.a == node else self.curve[::-1]


class _Pieces:
    """The pieces of a network with the pieces at each node, as a multigraph."""

    def __init__(self) -> None:
        self.pieces: dict[int, _Piece] = {}
        self.at: dict[Node, list[int]] = defaultdict(list)
        self._next = 0

    def add(self, piece: _Piece) -> None:
        self.pieces[self._next] = piece
        self.at[piece.a].append(self._next)
        self.at[piece.b].append(self._next)
        self._next += 1

    def remove(self, key: int) -> _Piece:
        piece = self.pieces.pop(key)
        self.at[piece.a].remove(key)
        self.at[piece.b].remove(key)
        return piece

    def keep_largest_part(self) -> None:
        """Drop everything that is not joined to the largest part, by length."""
        seen: set[Node] = set()
        best: tuple[float, set[Node]] = (0.0, set())
        for root in list(self.at):
            if root in seen:
                continue
            part, stack = {root}, [root]
            while stack:
                here = stack.pop()
                for key in self.at[here]:
                    piece = self.pieces[key]
                    for node in (piece.a, piece.b):
                        if node not in part:
                            part.add(node)
                            stack.append(node)
            seen |= part
            length = sum(self.pieces[k].length for n in part for k in self.at[n])
            if length > best[0]:
                best = (length, part)
        for key in [k for k, p in self.pieces.items() if p.a not in best[1]]:
            self.remove(key)

    def prune(self, min_stub: float) -> bool:
        """Remove dead ends shorter than ``min_stub`` metres; say if there were any."""
        gone = [
            key
            for key, p in self.pieces.items()
            if p.length < min_stub and 1 in (len(self.at[p.a]), len(self.at[p.b]))
        ]
        for key in gone:
            if len(self.pieces) > 1:
                self.remove(key)
        return bool(gone) and len(self.pieces) > 1

    def join(self, scrap: float) -> None:
        """Merge the two pieces at a node where one street simply goes on.

        Where the kind or name changes the pieces stay apart, unless one is a scrap
        shorter than ``scrap`` metres: then it becomes part of the longer one.
        """
        for node in list(self.at):
            keys = self.at[node]
            if len(keys) != 2 or keys[0] == keys[1]:
                continue
            p, q = (self.pieces[k] for k in keys)
            if (p.kind, p.name) != (q.kind, q.name) and min(
                p.length, q.length
            ) >= scrap:
                continue
            main = max(p, q, key=lambda x: x.length)
            for key in list(keys):
                self.remove(key)
            curve = np.vstack([p.away_from(node)[::-1], q.away_from(node)[1:]])
            ends = [x.b if x.a == node else x.a for x in (p, q)]
            self.add(_Piece(ends[0], ends[1], curve, main.kind, main.name))


def _split_at(curve: np.ndarray, metres: float) -> tuple[np.ndarray, np.ndarray]:
    """Cut a curve in two, ``metres`` from its first point."""
    dist = np.concatenate(
        [[0.0], np.cumsum(np.linalg.norm(np.diff(curve, axis=0), axis=1))]
    )
    point = np.array([np.interp(metres, dist, curve[:, k]) for k in range(2)])
    k = int(np.searchsorted(dist, metres))
    return np.vstack([curve[:k], point]), np.vstack([point, curve[k:]])


def _build(pieces: _Pieces, projection: LocalProjection) -> StreetGraph:
    """Return the street graph of the pieces.

    The graph holds one segment per pair of nodes, so a loop is cut in three and a
    second street between the same two junctions in two, at new nodes with ids below 0.
    """
    positions: dict[Node, np.ndarray] = {}
    geometry: dict = {}
    kinds: dict = {}
    names: dict = {}
    fresh = -1
    todo = [pieces.pieces[k] for k in sorted(pieces.pieces)][::-1]
    while todo:
        p = todo.pop()
        key = segment(p.a, p.b)
        if p.a == p.b or key in geometry:
            share = 3 if p.a == p.b else 2
            first, rest = _split_at(p.curve, p.length / share)
            todo.append(_Piece(fresh, p.b, rest, p.kind, p.name))
            todo.append(_Piece(p.a, fresh, first, p.kind, p.name))
            fresh -= 1
            continue
        geometry[key] = p.away_from(key[0])
        positions[p.a], positions[p.b] = p.curve[0], p.curve[-1]
        kinds[key], names[key] = p.kind, p.name
    return StreetGraph(positions, geometry, geometry, kinds, projection, names)


def bbox_around(
    lat: float, lon: float, radius: float
) -> tuple[float, float, float, float]:
    """Return ``(south, west, north, east)`` of the square ``radius`` metres around a point."""
    projection = LocalProjection(lat, lon)
    south, west = projection.inverse(np.array([-radius, -radius]))
    north, east = projection.inverse(np.array([radius, radius]))
    return float(south), float(west), float(north), float(east)


def _overpass_query(bbox: Sequence[float]) -> str:
    """Return the Overpass query for the ways one can run on in a bounding box."""
    area = ",".join(f"{x:.6f}" for x in bbox)
    return (
        "[out:json][timeout:40];"
        f'way["highway"~"^({"|".join(HIGHWAYS)})$"]'
        '["footway"!~"^(sidewalk|crossing|traffic_island)$"]'
        f'["access"!~"^(private|no)$"]({area});out geom;'
    )


def _road_tunnel(tags: dict[str, str]) -> bool:
    """Whether a way is a road tunnel, where nobody should run."""
    walking = (*FOOTPATHS, "pedestrian", "living_street")
    return tags.get("tunnel") == "yes" and tags["highway"] not in walking


def _post(url: str, query: str) -> bytes:
    """Send a query to an Overpass server and return the answer."""
    request = urllib.request.Request(
        url,
        urllib.parse.urlencode({"data": query}).encode(),
        headers={"User-Agent": "street-sweeper"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        return response.read()


def fetch_streets(
    bbox: Sequence[float],
    path: str | Path,
    title: str = "",
    footpaths: bool = False,
    servers: Sequence[str] = OVERPASS,
    attempts: int = 3,
    pause: float = 5.0,
    post: Callable[[str, str], bytes] = _post,
    progress: Callable[[str], Any] = lambda text: None,
) -> Path:
    """Download the streets of a bounding box from OpenStreetMap into a file.

    The public Overpass servers are often busy, so every server is tried up to
    ``attempts`` times. The file keeps the ways with their kind, name, node ids and
    coordinates, and nothing else.

    Parameters
    ----------
    bbox : sequence of float
        ``(south, west, north, east)`` in degrees, see :func:`bbox_around`.
    path : str or pathlib.Path
        The JSON file to write, for :func:`load_streets`.
    title : str
        Name of the map; the file name when omitted.
    footpaths : bool
        Whether paths and steps count as streets on this map, see :func:`load_streets`.
        The file holds them either way.
    servers : sequence of str
        Addresses of the Overpass servers.
    attempts : int
        Rounds through the servers before giving up.
    pause : float
        Seconds to wait between the rounds.
    post : callable
        Sends a query to a server and returns the answer; for tests.
    progress : callable
        Called with a line of text when a server is asked, and when it fails.

    Raises:
        ValueError: If the box is empty, turned around, larger than :data:`MAX_AREA`,
            or has no streets.
        ConnectionError: If no server answers.
    """
    south, west, north, east = (float(x) for x in bbox)
    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
        raise ValueError("the box must be south, west, north, east in degrees")
    width, height = LocalProjection(south, west).forward(north, east) / 1000
    if width * height > MAX_AREA:
        raise ValueError(
            f"the area is {width * height:.0f} km², over the limit of {MAX_AREA:.0f} km²"
        )
    query = _overpass_query((south, west, north, east))
    answer, problem = None, ""
    for attempt in range(attempts):
        if attempt:
            time.sleep(pause)
        for server in servers:
            host = urllib.parse.urlsplit(server).netloc or server
            progress(f"asking {host}")
            try:
                answer = json.loads(post(server, query))
                # an overloaded server answers 200 with a remark and part of the data
                if "remark" not in answer:
                    break
                problem, answer = str(answer["remark"]), None
            except (OSError, ValueError) as error:
                problem, answer = str(error), None
            progress(f"{host} did not answer: {problem}")
        if answer is not None:
            break
    if answer is None:
        raise ConnectionError(f"no Overpass server answered, try later: {problem}")
    ways = [
        {
            "highway": way["tags"]["highway"],
            "name": way["tags"].get("name", ""),
            "nodes": way["nodes"],
            "lat": [round(p["lat"], 6) for p in way["geometry"]],
            "lon": [round(p["lon"], 6) for p in way["geometry"]],
        }
        for way in answer["elements"]
        if way["type"] == "way" and not _road_tunnel(way["tags"])
    ]
    if not ways:
        raise ValueError("there are no streets in this area")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = {
        "title": title or path.stem.replace("-", " ").replace("_", " ").capitalize(),
        "footpaths": footpaths,
        "bbox": [south, west, north, east],
        "attribution": "(c) OpenStreetMap contributors, ODbL",
        "ways": ways,
    }
    path.write_text(
        json.dumps(out, separators=(",", ":"), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def load_streets(
    path: str | Path,
    origin: tuple[float, float] | None = None,
    footpaths: bool | None = None,
    min_stub: float = 20.0,
) -> StreetGraph:
    """Read a street file and return the network, in metres from the south-west corner.

    Ways are cut at the bounding box and joined at shared nodes into segments that run
    from junction to junction. Only the largest connected part is kept.

    Parameters
    ----------
    path : str or pathlib.Path
        A file written by :func:`fetch_streets` or ``street-sweeper fetch``.
    origin : tuple of float, optional
        ``(lat, lon)`` of the point mapped to the origin; the bounding box's
        south-west corner when omitted.
    footpaths : bool
        Whether to keep the kinds in :data:`FOOTPATHS`. Without them only streets are
        left, which is what "every street" usually means. The file says it when omitted.
    min_stub : float
        Dead ends shorter than this many metres are left out: building entrances and
        the ends of streets cut off at the bounding box, not worth a detour. Pieces
        shorter than this also join the street they continue, whatever their name.

    Raises:
        ValueError: If no streets are left.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if footpaths is None:
        footpaths = bool(data.get("footpaths", False))
    south, west, north, east = data["bbox"]
    projection = LocalProjection(*(origin or (south, west)))

    # runs of consecutive nodes of the ways that lie inside the bounding box
    runs: list[tuple[list[tuple[int, np.ndarray]], str, str]] = []
    for way in data["ways"]:
        kind, name = way.get("highway", ""), way.get("name", "")
        if not footpaths and kind in FOOTPATHS:
            continue
        current: list[tuple[int, np.ndarray]] = []
        for node, lat, lon in zip(way["nodes"], way["lat"], way["lon"], strict=True):
            if south <= lat <= north and west <= lon <= east:
                current.append((node, projection.forward(lat, lon)))
            else:
                runs.append((current, kind, name))
                current = []
        runs.append((current, kind, name))
    runs = [r for r in runs if len(r[0]) > 1]

    uses: dict[int, int] = defaultdict(int)
    for run, _, _ in runs:
        for k, (node, _) in enumerate(run):
            uses[node] += 1 if k in (0, len(run) - 1) else 2

    pieces = _Pieces()
    for run, kind, name in runs:
        start = 0
        for k in range(1, len(run)):
            if uses[run[k][0]] != 2 or k == len(run) - 1:
                curve = np.array([p for _, p in run[start : k + 1]])
                pieces.add(_Piece(run[start][0], run[k][0], curve, kind, name))
                start = k
    if not pieces.pieces:
        raise ValueError(
            f"{Path(path).name}: no streets inside the bounding box"
            + ("" if footpaths else "; footpaths=True also keeps paths and steps")
        )
    pieces.keep_largest_part()
    pieces.join(min_stub)
    while min_stub > 0 and pieces.prune(min_stub):
        pieces.join(min_stub)
    return _build(pieces, projection)


def map_title(path: str | Path) -> str:
    """Return the title of a street file."""
    return json.loads(Path(path).read_text(encoding="utf-8")).get("title", "")


def sample_streets(name: str = "munich", **kwargs) -> StreetGraph:
    """Return the street network of a map that comes with the package.

    Parameters
    ----------
    name : str
        One of :data:`SAMPLES`, each about a square kilometre.
    **kwargs
        Passed on to :func:`load_streets`, e.g. ``footpaths=True``. Footpaths are left
        out by default except in Venice, where they are the streets.
    """
    if name not in SAMPLES:
        raise ValueError(f"name must be one of {tuple(SAMPLES)}, not {name!r}")
    return load_streets(DATA / f"{name}.json", **kwargs)
