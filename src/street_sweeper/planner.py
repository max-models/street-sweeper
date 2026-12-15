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

import numpy as np
import scope_profiler as sp

from street_sweeper._profiling import PROFILE_TAGS

#: An intersection of the street network.
Node = tuple[int, int]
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
        self, positions: dict[Node, np.ndarray], edges: Iterable[tuple[Node, Node]]
    ) -> None:
        """Build the graph and its shortest paths."""
        self.positions = {n: np.asarray(p, dtype=float) for n, p in positions.items()}
        self.edges: list[Segment] = sorted({segment(a, b) for a, b in edges})
        self.nodes: list[Node] = sorted(self.positions)
        self.lengths: dict[Segment, float] = {
            e: float(np.linalg.norm(self.positions[e[0]] - self.positions[e[1]]))
            for e in self.edges
        }
        self.neighbours: dict[Node, list[Node]] = {n: [] for n in self.nodes}
        for a, b in self.edges:
            self.neighbours[a].append(b)
            self.neighbours[b].append(a)
        self._index = {n: i for i, n in enumerate(self.nodes)}
        self._dist, self._next = self._all_pairs()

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
    """

    nodes: list[Node]
    length: float
    segments: frozenset[Segment]
    new: frozenset[Segment]
    gain: float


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
        p, q = graph.positions[edge[0]], graph.positions[edge[1]]
        count = max(int(graph.lengths[edge] / sample), 2)
        t = (np.arange(count) + 0.5) / count
        points = p + t[:, None] * (q - p)
        gaps = np.linalg.norm(points[:, None, :] - fixes[None, :, :], axis=2).min(
            axis=1
        )
        if np.mean(gaps <= tol) >= min_fraction:
            covered.add(edge)
    return covered


def _expand(graph: StreetGraph, waypoints: list[Node]) -> list[Node]:
    """Join the waypoints by shortest paths into one list of nodes."""
    nodes = [waypoints[0]]
    for a, b in zip(waypoints[:-1], waypoints[1:], strict=True):
        nodes.extend(graph.path(a, b)[1:])
    return nodes


def _used(nodes: list[Node]) -> set[Segment]:
    """Return the segments along a list of nodes."""
    return {segment(a, b) for a, b in zip(nodes[:-1], nodes[1:], strict=True)}


def _waypoints(start: Node, end: Node, targets: list[tuple[Node, Node]]) -> list[Node]:
    return [start] + [n for t in targets for n in t] + [end]


def _fill(
    graph: StreetGraph,
    start: Node,
    end: Node,
    targets: list[tuple[Node, Node]],
    new: set[Segment],
    budget: float,
    rng: np.random.Generator | None,
) -> list[tuple[Node, Node]]:
    """Insert target segments, best gain per extra metre first, while the budget holds."""
    targets = list(targets)
    while True:
        waypoints = _waypoints(start, end, targets)
        length = sum(
            graph.distance(a, b)
            for a, b in zip(waypoints[:-1], waypoints[1:], strict=True)
        )
        used = _used(_expand(graph, waypoints))
        best_score, best = 0.0, None
        for e in new - used:
            for pos in range(len(targets) + 1):
                before = start if pos == 0 else targets[pos - 1][1]
                after = end if pos == len(targets) else targets[pos][0]
                for u, v in ((e[0], e[1]), (e[1], e[0])):
                    extra = (
                        graph.distance(before, u)
                        + graph.lengths[e]
                        + graph.distance(v, after)
                        - graph.distance(before, after)
                    )
                    if length + extra > budget + _EPS:
                        continue
                    score = graph.lengths[e] / max(extra, _EPS)
                    if rng is not None:
                        score *= rng.uniform(0.7, 1.3)
                    if score > best_score:
                        best_score, best = score, (pos, (u, v))
        if best is None:
            return targets
        targets.insert(best[0], best[1])


def _route(
    graph: StreetGraph,
    start: Node,
    end: Node,
    targets: list[tuple[Node, Node]],
    covered: set[Segment],
) -> Route:
    nodes = _expand(graph, _waypoints(start, end, targets))
    used = _used(nodes)
    new = frozenset(used - covered)
    length = sum(
        graph.lengths[segment(a, b)] for a, b in zip(nodes[:-1], nodes[1:], strict=True)
    )
    return Route(nodes, float(length), frozenset(used), new, graph.length(new))


@sp.profile("street_sweeper.plan_route", tags=PROFILE_TAGS)
def plan_route(
    graph: StreetGraph,
    start: Node,
    end: Node,
    budget: float,
    covered: Iterable[Segment] = (),
    iterations: int = 200,
    seed: int = 0,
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
        Rounds of ruin-and-recreate improvement after the greedy route.
    seed : int
        Seed of the random generator of the improvement.

    Raises:
        ValueError: If even the shortest path from ``start`` to ``end`` exceeds the budget.
    """
    done = set(covered)
    if graph.distance(start, end) > budget + _EPS:
        raise ValueError(
            f"the shortest path is {graph.distance(start, end):.0f} m, over the "
            f"budget of {budget:.0f} m"
        )
    new = set(graph.edges) - done
    rng = np.random.default_rng(seed)
    best_targets = _fill(graph, start, end, [], new, budget, None)
    best = _route(graph, start, end, best_targets, done)
    for _ in range(iterations):
        if not best_targets:
            break
        keep = [t for t in best_targets if rng.random() > 0.3]
        if len(keep) == len(best_targets):
            keep.pop(int(rng.integers(len(keep))))
        targets = _fill(graph, start, end, keep, new, budget, rng)
        route = _route(graph, start, end, targets, done)
        if (route.gain, -route.length) > (best.gain, -best.length) + (_EPS, 0.0):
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
    """
    done = set(covered)
    routes: list[Route] = []
    for k in range(runs):
        taken = done.union(*(r.segments for r in routes))
        routes.append(
            plan_route(graph, home, home, budget, taken, iterations, seed + k)
        )
    for r in range(rounds):
        for k in range(runs):
            others = done.union(*(x.segments for j, x in enumerate(routes) if j != k))
            better = plan_route(
                graph, home, home, budget, others, iterations, seed + 100 * (r + 1) + k
            )
            current = graph.length(routes[k].segments - others)
            if better.gain > current + _EPS:
                routes[k] = better
    # credit each street to the first run that uses it, so the gains add up
    seen = set(done)
    credited = []
    for route in routes:
        new = frozenset(route.segments - seen)
        seen |= route.segments
        credited.append(replace(route, new=new, gain=graph.length(new)))
    return credited
