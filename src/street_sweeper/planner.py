"""Street network, coverage matching and route planning.

The planner works on a street graph whose segments have a length in metres. A segment
is *new* until a run has covered it; every planner maximises the total length of the
new segments on a route, within a distance budget. Covering all new streets with
limited distance is a prize-collecting arc routing problem, so the planner is a
heuristic: greedy insertion of the best segment per extra metre, followed by
ruin-and-recreate improvement.
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import scope_profiler as sp

from street_sweeper._profiling import PROFILE_TAGS

#: An intersection of the street network: any hashable, sortable label, such as a grid
#: index ``(ix, iy)`` or an OpenStreetMap node id.
Node = Any
#: A street segment, as its two nodes in sorted order.
Segment = tuple[Node, Node]

_EPS = 1e-6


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
    """

    def _all_pairs(self) -> tuple[np.ndarray, np.ndarray]:
        """Shortest distances and next hops between all node pairs (Dijkstra)."""
        n = len(self.nodes)
        dist = np.full((n, n), np.inf)
        nxt = np.full((n, n), -1, dtype=int)
        for src in self.nodes:
            s = self._index[src]
            dist[s, s] = 0.0
            queue = [(0.0, src)]
            while queue:
                d, node = heapq.heappop(queue)
                if d > dist[s, self._index[node]]:
                    continue
                for nb in self.neighbours[node]:
                    nd = d + self.lengths[segment(node, nb)]
                    if nd < dist[s, self._index[nb]] - _EPS:
                        dist[s, self._index[nb]] = nd
                        # the next hop from nb towards src is node
                        nxt[s, self._index[nb]] = self._index[node]
                        heapq.heappush(queue, (nd, nb))
        return dist, nxt

    def __init__(
        self,
        positions: dict[Node, np.ndarray],
        edges: Iterable[tuple[Node, Node]],
        geometry: dict[Segment, np.ndarray] | None = None,
        kinds: dict[Segment, str] | None = None,
    ) -> None:
        """Build the graph and its shortest paths."""
        self.positions = {n: np.asarray(p, dtype=float) for n, p in positions.items()}
        self.edges: list[Segment] = sorted({segment(a, b) for a, b in edges})
        edge_set = set(self.edges)
        self.nodes: list[Node] = sorted(self.positions)
        self.kinds = {
            segment(*k): v for k, v in (kinds or {}).items() if segment(*k) in edge_set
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
        self._dist, self._next = self._all_pairs()

    def curve(self, a: Node, b: Node) -> np.ndarray:
        """Return the points of the segment from ``a`` to ``b``, shape ``(m, 2)``."""
        key = segment(a, b)
        line = self.geometry.get(key)
        if line is None:
            line = np.array([self.positions[key[0]], self.positions[key[1]]])
        return line if a == key[0] else line[::-1]

    def distance(self, a: Node, b: Node) -> float:
        """Return the length of the shortest path from ``a`` to ``b`` in metres."""
        return float(self._dist[self._index[a], self._index[b]])

    def path(self, a: Node, b: Node) -> list[Node]:
        """Return the nodes of the shortest path from ``a`` to ``b``."""
        nodes = [a]
        while nodes[-1] != b:
            hop = self._next[self._index[b], self._index[nodes[-1]]]
            nodes.append(self.nodes[hop])
        return nodes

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
    fixes = np.vstack(list(tracks))
    covered: set[Segment] = set()
    for edge in graph.edges:
        points = _along(graph.curve(*edge), graph.lengths[edge], sample)
        gaps = np.linalg.norm(points[:, None, :] - fixes[None, :, :], axis=2).min(
            axis=1
        )
        if np.mean(gaps <= tol) >= min_fraction:
            covered.add(edge)
    return covered


def _expand(
    graph: StreetGraph, start: Node, end: Node, targets: list[tuple[Node, Node]]
) -> list[Node]:
    """Return the nodes of the route: shortest paths between the targets, each target street driven."""
    nodes = [start]
    here = start
    for u, v in targets:
        nodes.extend(graph.path(here, u)[1:])
        nodes.append(v)
        here = v
    nodes.extend(graph.path(here, end)[1:])
    return nodes


def _used(nodes: list[Node]) -> set[Segment]:
    """Return the segments along a list of nodes."""
    return {segment(a, b) for a, b in zip(nodes[:-1], nodes[1:], strict=True)}


def _cost(
    graph: StreetGraph, start: Node, end: Node, targets: list[tuple[Node, Node]]
) -> float:
    """Return the length of the route through the targets in metres."""
    here, total = start, 0.0
    for u, v in targets:
        total += graph.distance(here, u) + graph.lengths[segment(u, v)]
        here = v
    return total + graph.distance(here, end)


#: The planning methods of :func:`plan_route`.
METHODS = ("ruin_recreate", "greedy", "nearest", "random", "shortest")


def _edge_arrays(graph: StreetGraph, prize: dict[Segment, float]):
    """Return the end indices, lengths and prizes of all segments, and a segment lookup."""
    index = graph._index
    ends = np.array([[index[a], index[b]] for a, b in graph.edges])
    lengths = np.array([graph.lengths[e] for e in graph.edges])
    prizes = np.array([prize.get(e, 0.0) for e in graph.edges])
    return ends, lengths, prizes, {e: i for i, e in enumerate(graph.edges)}


def _fill(
    graph: StreetGraph,
    start: Node,
    end: Node,
    targets: list[tuple[Node, Node]],
    prize: dict[Segment, float],
    budget: float,
    rng: np.random.Generator | None,
) -> list[tuple[Node, Node]]:
    """Insert target segments, best prize per extra metre first, while the budget holds."""
    targets = list(targets)
    index = graph._index
    dist = graph._dist
    ends, lengths, prizes, edge_id = _edge_arrays(graph, prize)
    while True:
        length = _cost(graph, start, end, targets)
        free = prizes > 0
        for e in _used(_expand(graph, start, end, targets)):
            free[edge_id[e]] = False
        cand = np.flatnonzero(free)
        if cand.size == 0:
            return targets
        before = np.array([index[start]] + [index[t[1]] for t in targets])
        after = np.array([index[t[0]] for t in targets] + [index[end]])
        direct = dist[before, after]
        best_score, best = 0.0, None
        for flip in (0, 1):
            u, v = ends[cand, flip], ends[cand, 1 - flip]
            extra = (
                dist[before[None, :], u[:, None]]
                + lengths[cand][:, None]
                + dist[v[:, None], after[None, :]]
                - direct[None, :]
            )
            score = prizes[cand][:, None] / np.maximum(extra, _EPS)
            if rng is not None:
                score = score * rng.uniform(0.7, 1.3, score.shape)
            score[length + extra > budget + _EPS] = 0.0
            row, pos = np.unravel_index(np.argmax(score), score.shape)
            if score[row, pos] > best_score:
                e = graph.edges[cand[row]]
                best_score = score[row, pos]
                best = (int(pos), (e[flip], e[1 - flip]))
        if best is None:
            return targets
        targets.insert(best[0], best[1])


def _nearest(
    graph: StreetGraph,
    start: Node,
    end: Node,
    prize: dict[Segment, float],
    budget: float,
) -> list[tuple[Node, Node]]:
    """Walk to the nearest unrun street again and again while the way home still fits."""
    index = graph._index
    dist = graph._dist
    ends, lengths, prizes, edge_id = _edge_arrays(graph, prize)
    targets: list[tuple[Node, Node]] = []
    here, travelled = start, 0.0
    while True:
        free = prizes > 0
        for e in _used(_expand(graph, start, end, targets)):
            free[edge_id[e]] = False
        cand = np.flatnonzero(free)
        if cand.size == 0:
            return targets
        h = index[here]
        best_key, best = None, None
        for flip in (0, 1):
            u, v = ends[cand, flip], ends[cand, 1 - flip]
            reach = dist[h, u]
            total = travelled + reach + lengths[cand] + dist[v, index[end]]
            for row in np.flatnonzero(total <= budget + _EPS):
                key = (reach[row], -prizes[cand[row]])
                if best_key is None or key < best_key:
                    e = graph.edges[cand[row]]
                    best_key, best = key, (e[flip], e[1 - flip])
        if best is None:
            return targets
        targets.append(best)
        travelled += graph.distance(here, best[0]) + graph.lengths[segment(*best)]
        here = best[1]


def _random_walk(
    graph: StreetGraph,
    start: Node,
    end: Node,
    prize: dict[Segment, float],
    budget: float,
    rng: np.random.Generator,
) -> list[Node]:
    """Walk at random, preferring unrun streets, until the way home is all that fits."""
    nodes = [start]
    used: set[Segment] = set()
    travelled = 0.0
    while True:
        here = nodes[-1]
        options, weights = [], []
        for nb in graph.neighbours[here]:
            e = segment(here, nb)
            if travelled + graph.lengths[e] + graph.distance(nb, end) <= budget + _EPS:
                options.append(nb)
                weights.append(
                    1.0
                    + 9.0
                    * prize.get(e, 0.0)
                    * (e not in used)
                    / max(graph.lengths[e], _EPS)
                )
        if not options:
            break
        w = np.array(weights)
        nb = options[int(rng.choice(len(options), p=w / w.sum()))]
        used.add(segment(here, nb))
        travelled += graph.lengths[segment(here, nb)]
        nodes.append(nb)
    return nodes + graph.path(nodes[-1], end)[1:]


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
    method: str = "ruin_recreate",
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
        Rounds of improvement for ``"ruin_recreate"`` and number of walks for
        ``"random"``; the other methods ignore it.
    seed : int
        Seed of the random generator.
    method : str
        How to plan, one of :data:`METHODS`:

        ``"ruin_recreate"``
            Greedy insertion, then repeatedly remove part of the route and fill it
            again, keeping the better one. The best quality, and the slowest.
        ``"greedy"``
            Greedy insertion alone: the street with the best prize per extra metre
            first.
        ``"nearest"``
            Always run to the nearest unrun street, while the way to ``end`` fits.
        ``"random"``
            The best of ``iterations`` random walks that prefer unrun streets.
        ``"shortest"``
            The shortest path, a baseline that ignores the budget beyond it.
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
    prize = {e: graph.lengths[e] * w.get(e, 1.0) for e in graph.edges if e not in done}
    rng = np.random.default_rng(seed)

    def make(targets: list[tuple[Node, Node]]) -> Route:
        return _make(graph, _expand(graph, start, end, targets), done, w)

    if method == "shortest":
        return make([])
    if method == "nearest":
        return make(_nearest(graph, start, end, prize, budget))
    if method == "random":
        best = make([])
        for _ in range(iterations):
            route = _make(
                graph, _random_walk(graph, start, end, prize, budget, rng), done, w
            )
            if route.value > best.value:
                best = route
        return best
    best_targets = _fill(graph, start, end, [], prize, budget, None)
    best = make(best_targets)
    for _ in range(iterations if method == "ruin_recreate" else 0):
        if not best_targets:
            break
        keep = [t for t in best_targets if rng.random() > 0.3]
        if len(keep) == len(best_targets):
            keep.pop(int(rng.integers(len(keep))))
        targets = _fill(graph, start, end, keep, prize, budget, rng)
        route = make(targets)
        if (route.value, -route.length) > (best.value, -best.length) + (_EPS, 0.0):
            best, best_targets = route, targets
    return best


@sp.profile("street_sweeper.plan_loops", tags=PROFILE_TAGS)
def plan_loops(
    graph: StreetGraph,
    home: Node,
    runs: int,
    budget: float,
    covered: Iterable[Segment] = (),
    rounds: int = 3,
    iterations: int = 100,
    seed: int = 0,
    method: str = "ruin_recreate",
    weights: dict[Segment, float] | None = None,
) -> list[Route]:
    """Plan ``runs`` loops from ``home`` that together cover the most new street length.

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
    runs : int
        Number of loops.
    budget : float
        Largest distance of one loop in metres.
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

    def plan(taken: set[Segment], k: int) -> Route:
        return plan_route(
            graph, home, home, budget, taken, iterations, k, method, weights
        )

    routes: list[Route] = []
    for k in range(runs):
        routes.append(plan(done.union(*(r.segments for r in routes)), seed + k))
    for r in range(rounds):
        for k in range(runs):
            others = done.union(*(x.segments for j, x in enumerate(routes) if j != k))
            better = plan(others, seed + 100 * (r + 1) + k)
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
