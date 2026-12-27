"""Street network, coverage matching and route planning.

The planner works on a street graph whose segments have a length in metres. A segment
is *new* until a run has covered it; :func:`plan_route` and :func:`plan_loops` maximise
the total length of the new segments within a distance budget, a prize-collecting arc
routing problem. The search is in :mod:`street_sweeper.search`; the order in which a route
runs its streets is chosen by :mod:`street_sweeper.walks`. To run every street, see
:mod:`street_sweeper.postman`.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import scope_profiler as sp
from scipy.sparse import csr_array
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import KDTree

from street_sweeper import search, walks
from street_sweeper._profiling import PROFILE_TAGS

#: An intersection of the street network: any hashable, sortable label, such as a grid
#: index ``(ix, iy)`` or an OpenStreetMap node id.
Node = Any
#: A street segment, as its two nodes in sorted order.
Segment = tuple[Node, Node]

_EPS = 1e-6

#: Rows of shortest distances kept per graph before the cache is dropped.
_MAX_ROWS = 4096


def segment(a: Node, b: Node) -> Segment:
    """Return the segment joining ``a`` and ``b``, with its nodes in sorted order."""
    return (a, b) if a <= b else (b, a)


class StreetGraph:
    """An undirected street network with metric segment lengths.

    Parameters
    ----------
    positions : dict
        Position ``(x, y)`` of each node in metres.
    edges : iterable
        The segments, each as a pair of nodes.
    geometry : dict, optional
        The curve of a segment as an array of shape ``(m, 2)`` in metres, from the
        first to the second node of the segment's sorted key; a straight line when
        a segment is missing. Segment lengths follow the curves.
    kinds : dict, optional
        The kind of each segment, e.g. the OpenStreetMap ``highway`` value.
    projection : object, optional
        Maps the metres of the network to latitude and longitude with an
        ``inverse(xy)`` method, as :class:`street_sweeper.osm.LocalProjection`; needed to
        draw the network on a map or write GPX.
    names : dict, optional
        The name of the street each segment belongs to.
    """

    def __init__(
        self,
        positions: dict[Node, np.ndarray],
        edges: Iterable[tuple[Node, Node]],
        geometry: dict[Segment, np.ndarray] | None = None,
        kinds: dict[Segment, str] | None = None,
        projection: Any = None,
        names: dict[Segment, str] | None = None,
    ) -> None:
        """Build the graph; shortest paths are computed when asked for."""
        self.positions = {n: np.asarray(p, dtype=float) for n, p in positions.items()}
        self.edges: list[Segment] = sorted({segment(a, b) for a, b in edges})
        edge_set = set(self.edges)
        self.nodes: list[Node] = sorted(self.positions)
        self.projection = projection
        self.kinds = {
            segment(*k): v for k, v in (kinds or {}).items() if segment(*k) in edge_set
        }
        self.names = {
            segment(*k): v
            for k, v in (names or {}).items()
            if v and segment(*k) in edge_set
        }
        self.geometry = {
            segment(*k): np.asarray(v) for k, v in (geometry or {}).items()
        }
        self.lengths: dict[Segment, float] = {
            e: float(np.linalg.norm(np.diff(self.curve(*e), axis=0), axis=1).sum())
            for e in self.edges
        }
        self.neighbours: dict[Node, list[Node]] = {n: [] for n in self.nodes}
        for a, b in self.edges:
            self.neighbours[a].append(b)
            self.neighbours[b].append(a)
        self._index = {n: i for i, n in enumerate(self.nodes)}
        self.ends = np.array(
            [[self._index[a], self._index[b]] for a, b in self.edges], dtype=int
        ).reshape(-1, 2)
        self.elen = np.array([self.lengths[e] for e in self.edges])
        self.edge_id: dict[tuple[int, int], int] = {}
        self.adj: list[list[tuple[int, int]]] = [[] for _ in self.nodes]
        for k, (i, j) in enumerate(self.ends):
            self.edge_id[(int(i), int(j))] = self.edge_id[(int(j), int(i))] = k
            self.adj[i].append((int(j), k))
            self.adj[j].append((int(i), k))
        n = len(self.nodes)
        weight = np.maximum(self.elen, 1e-9)
        self._csr = csr_array(
            (
                np.concatenate([weight, weight]),
                (
                    np.concatenate([self.ends[:, 0], self.ends[:, 1]]),
                    np.concatenate([self.ends[:, 1], self.ends[:, 0]]),
                ),
            ),
            shape=(n, n),
        )
        self._rows: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def curve(self, a: Node, b: Node) -> np.ndarray:
        """Return the points of the segment from ``a`` to ``b``, shape ``(m, 2)``."""
        key = segment(a, b)
        line = self.geometry.get(key)
        if line is None:
            line = np.array([self.positions[key[0]], self.positions[key[1]]])
        return line if a == key[0] else line[::-1]

    def walk(self, nodes: Sequence[Node]) -> np.ndarray:
        """Return the points along the streets from node to node, shape ``(m, 2)``."""
        parts = [
            self.curve(a, b)[:-1] for a, b in zip(nodes[:-1], nodes[1:], strict=True)
        ]
        return np.vstack([*parts, self.positions[nodes[-1]][None, :]])

    def dist_row(self, i: int) -> np.ndarray:
        """Return the distances in metres from node index ``i`` to all nodes.

        The rows are computed with Dijkstra's algorithm when first asked for and
        cached, so a plan touches only the rows of the intersections it uses.
        """
        if i not in self._rows:
            if len(self._rows) >= _MAX_ROWS:
                self._rows.clear()
            dist, pred = dijkstra(
                self._csr, directed=True, indices=i, return_predecessors=True
            )
            self._rows[i] = (dist, pred)
        return self._rows[i][0]

    def path_index(self, a: int, b: int) -> list[int]:
        """Return the node indices of the shortest path from index ``a`` to ``b``."""
        self.dist_row(b)
        pred = self._rows[b][1]
        path = [a]
        while path[-1] != b:
            path.append(int(pred[path[-1]]))
        return path

    def distance(self, a: Node, b: Node) -> float:
        """Return the length of the shortest path from ``a`` to ``b`` in metres."""
        return float(self.dist_row(self._index[b])[self._index[a]])

    def path(self, a: Node, b: Node) -> list[Node]:
        """Return the nodes of the shortest path from ``a`` to ``b``."""
        return [self.nodes[i] for i in self.path_index(self._index[a], self._index[b])]

    def edge_array(self, values: dict[Segment, float], default: float) -> np.ndarray:
        """Return a value per segment from a dict, ``default`` where it has none."""
        out = np.full(len(self.edges), default, dtype=float)
        for e, v in values.items():
            out[self.edge_id[(self._index[e[0]], self._index[e[1]])]] = v
        return out

    def weights(self, **by_kind: float) -> dict[Segment, float]:
        """Return street weights from the kind of each segment, for ``weights=`` of the planners.

        Parameters
        ----------
        **by_kind : float
            Weight per kind, e.g. ``primary=0.1``; kinds not named keep the weight 1.
        """
        return {e: by_kind[k] for e, k in self.kinds.items() if k in by_kind}

    def length(self, segments: Iterable[Segment]) -> float:
        """Return the total length of the given segments in metres."""
        return float(sum(self.lengths[e] for e in segments))

    def nearest_node(self, xy: Iterable[float]) -> Node:
        """Return the node closest to the position ``xy``."""
        xy = np.asarray(list(xy), dtype=float)
        return min(
            self.nodes, key=lambda n: float(np.linalg.norm(self.positions[n] - xy))
        )


@dataclass(frozen=True)
class Route:
    """A planned route.

    Attributes:
        nodes: The intersections visited in order, from start to end.
        length: Distance of the route in metres.
        segments: The segments the route uses, each once.
        new: The segments of ``segments`` that no earlier run had covered.
        gain: Total length of ``new`` in metres.
        value: Total prize of ``new``: its length times the street weights; equal to
            ``gain`` when all weights are 1.
    """

    nodes: list[Node]
    length: float
    segments: frozenset[Segment]
    new: frozenset[Segment]
    gain: float
    value: float


def _along(curve: np.ndarray, length: float, sample: float) -> np.ndarray:
    """Return points spread evenly along a curve, about ``sample`` metres apart."""
    steps = np.linalg.norm(np.diff(curve, axis=0), axis=1)
    dist = np.concatenate([[0.0], np.cumsum(steps)])
    count = max(int(length / sample), 2)
    t = (np.arange(count) + 0.5) / count * dist[-1]
    return np.column_stack([np.interp(t, dist, curve[:, k]) for k in range(2)])


def covered_segments(
    graph: StreetGraph,
    tracks: Iterable[np.ndarray],
    tol: float = 20.0,
    min_fraction: float = 0.8,
    sample: float = 10.0,
) -> set[Segment]:
    """Return the segments that GPS tracks follow, a simple stand-in for map matching.

    A segment counts as covered when at least ``min_fraction`` of the points along it
    lie within ``tol`` metres of a GPS fix, so a run that only crosses or clips a
    street does not cover it.

    Parameters
    ----------
    graph : StreetGraph
        The street network.
    tracks : iterable of numpy.ndarray
        GPS fixes of each run, shape ``(m, 2)`` in metres.
    tol : float
        Largest distance in metres between a point of a street and a fix.
    min_fraction : float
        Share of a street that must be close to the track.
    sample : float
        Spacing in metres of the points tested along each segment.
    """
    tracks = [t for t in tracks if len(t)]
    if not tracks:
        return set()
    tree = KDTree(np.vstack(tracks))
    covered: set[Segment] = set()
    for edge in graph.edges:
        points = _along(graph.curve(*edge), graph.lengths[edge], sample)
        gaps, _ = tree.query(points)
        if np.mean(gaps <= tol) >= min_fraction:
            covered.add(edge)
    return covered


def _used(nodes: list[Node]) -> set[Segment]:
    """Return the segments along a list of nodes."""
    return {segment(a, b) for a, b in zip(nodes[:-1], nodes[1:], strict=True)}


#: The planning methods of :func:`plan_route`.
METHODS = (
    "alns",
    "ruin_recreate",
    "greedy",
    "nearest",
    "random",
    "shortest",
    "exact",
)


def _make(
    graph: StreetGraph,
    nodes: list[Node],
    covered: set[Segment],
    weights: dict[Segment, float],
) -> Route:
    """Return the route along the given nodes, scored against the covered streets."""
    used = _used(nodes)
    new = frozenset(used - covered)
    length = sum(
        graph.lengths[segment(a, b)] for a, b in zip(nodes[:-1], nodes[1:], strict=True)
    )
    value = sum(graph.lengths[e] * weights.get(e, 1.0) for e in new)
    return Route(
        nodes, float(length), frozenset(used), new, graph.length(new), float(value)
    )


@sp.profile("street_sweeper.plan_route", tags=PROFILE_TAGS)
def plan_route(
    graph: StreetGraph,
    start: Node,
    end: Node,
    budget: float,
    covered: Iterable[Segment] = (),
    iterations: int = 200,
    seed: int = 0,
    method: str = "alns",
    weights: dict[Segment, float] | None = None,
) -> Route:
    """Plan the route from ``start`` to ``end`` that covers the most new street length.

    Streets in ``covered`` are free to use but earn nothing. The route is at most
    ``budget`` metres long. Use ``start == end`` for a loop.

    Parameters
    ----------
    graph : StreetGraph
        The street network.
    start, end : tuple
        First and last intersection of the route.
    budget : float
        Largest distance of the route in metres.
    covered : iterable of tuple
        Segments already run.
    iterations : int
        Rounds of improvement for ``"alns"`` and ``"ruin_recreate"`` and number of
        walks for ``"random"``; the other methods ignore it.
    seed : int
        Seed of the random generator.
    method : str
        How to plan, one of :data:`METHODS`:

        ``"alns"``
            Adaptive large neighbourhood search: greedy insertion, then remove part of
            the route in one of several ways and fill it again, over and over. The best
            choice for a plan you will run.
        ``"ruin_recreate"``
            The same with one way to remove streets, keeping only better routes.
        ``"greedy"``
            Greedy insertion alone: the street with the best prize per extra metre
            first.
        ``"nearest"``
            Always run to the nearest unrun street, while the way to ``end`` fits.
        ``"random"``
            The best of ``iterations`` random walks that prefer unrun streets.
        ``"shortest"``
            The shortest path, a baseline that ignores the budget beyond it.
        ``"exact"``
            A mixed-integer program, optimal but only for small networks; see
            :func:`street_sweeper.exact.plan_route_exact` for the solve time limit.
    weights : dict, optional
        Prize per metre of a segment, default 1: below 1 the planner avoids a street,
        above 1 it seeks it. A weight of 0 makes a street earn nothing.

    Raises:
        ValueError: If even the shortest path from ``start`` to ``end`` exceeds the
            budget, or ``method`` is unknown.
    """
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}, not {method!r}")
    done = set(covered)
    if graph.distance(start, end) > budget + _EPS:
        raise ValueError(
            f"the shortest path is {graph.distance(start, end):.0f} m, over the "
            f"budget of {budget:.0f} m"
        )
    w = dict(weights or {})
    if method == "shortest":
        return _make(graph, graph.path(start, end), done, w)
    if method == "exact":
        from street_sweeper.exact import plan_route_exact

        return plan_route_exact(graph, start, end, budget, done, w).route
    prizes = (
        graph.elen
        * graph.edge_array(w, 1.0)
        * (1.0 - graph.edge_array(dict.fromkeys(done, 1.0), 0.0))
    )
    s, t = graph._index[start], graph._index[end]
    problem = search.Problem(graph, s, t, budget, prizes)
    rng = np.random.default_rng(seed)

    def make(nodes: list[int]) -> Route:
        nodes = walks.tidy(graph, nodes, prizes > 0)
        return _make(graph, [graph.nodes[i] for i in nodes], done, w)

    if method == "nearest":
        return make(search.nearest(problem).nodes())
    if method == "random":
        best = make(graph.path_index(s, t))
        for _ in range(iterations):
            route = make(search.random_walk(problem, prizes, rng))
            if route.value > best.value:
                best = route
        return best
    if method == "greedy":
        state = search.State(problem)
        search.fill(state)
        return make(state.nodes())
    if method == "ruin_recreate":
        state = search.alns(problem, iterations, rng, ("random",), False, (0.3,))
    else:
        state = search.alns(problem, iterations, rng)
    return make(state.nodes())


@sp.profile("street_sweeper.plan_loops", tags=PROFILE_TAGS)
def scaled_effort(graph: StreetGraph, iterations: int) -> int:
    """Return fewer search iterations for a large map, to keep the waiting short.

    An iteration takes longer the more streets there are, and beyond about 60 the gain
    on a large map is small. Maps up to 800 segments keep their ``iterations``.
    """
    return min(iterations, round(iterations * 800 / max(1, len(graph.edges))))


def plan_loops(
    graph: StreetGraph,
    home: Node,
    budgets: Sequence[float],
    covered: Iterable[Segment] = (),
    rounds: int = 3,
    iterations: int = 100,
    seed: int = 0,
    method: str = "alns",
    weights: dict[Segment, float] | None = None,
) -> list[Route]:
    """Plan loops from ``home``, one per budget, that together cover the most new street length.

    The loops are planned one after the other, each on the streets the earlier ones
    left, then each is planned again against the others for ``rounds`` rounds, which
    never lowers the total. Each street counts for the first loop that uses it, so the
    ``gain`` of the loops adds up to the new street length of the plan.

    Parameters
    ----------
    graph : StreetGraph
        The street network.
    home : tuple
        Start and end intersection of every loop.
    budgets : sequence of float
        Largest distance of each loop in metres: ``[5000] * 3`` for three equal loops,
        ``[4000, 4000, 10000]`` for a week with a long run.
    covered : iterable of tuple
        Segments already run.
    rounds : int
        Rounds of replanning each loop against the others.
    iterations : int
        Improvement iterations per loop, see :func:`plan_route`.
    seed : int
        Seed of the random generator.
    method : str
        Planning method of each loop, see :func:`plan_route`.
    weights : dict, optional
        Prize per metre of a segment, see :func:`plan_route`.
    """
    done = set(covered)
    w = dict(weights or {})

    def value(segments) -> float:
        return float(sum(graph.lengths[e] * w.get(e, 1.0) for e in segments))

    def plan(k: int, taken: set[Segment], seed_: int) -> Route:
        return plan_route(
            graph, home, home, budgets[k], taken, iterations, seed_, method, weights
        )

    routes: list[Route] = []
    for k in range(len(budgets)):
        routes.append(plan(k, done.union(*(r.segments for r in routes)), seed + k))
    for r in range(rounds):
        for k in range(len(budgets)):
            others = done.union(*(x.segments for j, x in enumerate(routes) if j != k))
            better = plan(k, others, seed + 100 * (r + 1) + k)
            if better.value > value(routes[k].segments - others) + _EPS:
                routes[k] = better
    # credit each street to the first run that uses it, so the gains add up
    seen = set(done)
    credited = []
    for route in routes:
        new = frozenset(route.segments - seen)
        seen |= route.segments
        credited.append(
            replace(route, new=new, gain=graph.length(new), value=value(new))
        )
    return credited
