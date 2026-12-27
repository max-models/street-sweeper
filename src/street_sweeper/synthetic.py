"""Made-up streets and GPS runs, for the docs, examples and tests.

:func:`street_network` makes an irregular street grid in metres, and
:func:`synthetic_history` runs loops with GPS noise on any network, also on a real map.
No recorded runs are involved.
"""

from __future__ import annotations

import numpy as np

from street_sweeper.planner import Node, StreetGraph

#: A street segment, as the two grid nodes ``(ix, iy)`` it joins.
Edge = tuple[tuple[int, int], tuple[int, int]]


def grid_streets(n: int = 6) -> list[Edge]:
    """Return the segments of an ``n`` by ``n`` street grid.

    Parameters
    ----------
    n : int
        Number of intersections along each side (at least 2).
    """
    if n < 2:
        raise ValueError("n must be at least 2")
    edges: list[Edge] = []
    for ix in range(n):
        for iy in range(n):
            if ix + 1 < n:
                edges.append(((ix, iy), (ix + 1, iy)))
            if iy + 1 < n:
                edges.append(((ix, iy), (ix, iy + 1)))
    return edges


def track_along(
    points: np.ndarray,
    sample: float = 10.0,
    noise: float = 5.0,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """Return noisy GPS fixes every ``sample`` metres along a polyline of ``points``."""
    rng = rng or np.random.default_rng(0)
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    dist = np.concatenate([[0.0], np.cumsum(seg)])
    t = np.arange(0.0, dist[-1] + 1e-9, sample)
    xy = np.column_stack([np.interp(t, dist, points[:, k]) for k in range(2)])
    return xy + rng.normal(0.0, noise, xy.shape)


def _connected(positions: dict, edges: set) -> bool:
    """Return whether the segments join all nodes into one network."""
    neighbours: dict = {p: [] for p in positions}
    for a, b in edges:
        neighbours[a].append(b)
        neighbours[b].append(a)
    start = next(iter(positions))
    seen, stack = {start}, [start]
    while stack:
        for nb in neighbours[stack.pop()]:
            if nb not in seen:
                seen.add(nb)
                stack.append(nb)
    return len(seen) == len(positions)


def street_network(
    n: int = 8, drop: float = 0.12, jitter: float = 15.0, seed: int = 0
) -> StreetGraph:
    """Return an irregular street network: a grid with moved nodes and missing segments.

    Parameters
    ----------
    n : int
        Number of intersections along each side (at least 2).
    drop : float
        Fraction of the segments to remove; a segment whose removal would disconnect
        the network is kept.
    jitter : float
        Standard deviation of the random shift of each intersection in metres, which
        gives the segments different lengths.
    seed : int
        Seed of the random generator.
    """
    rng = np.random.default_rng(seed)
    edges = grid_streets(n)
    positions = {
        (ix, iy): 100.0 * np.array([ix, iy]) + rng.normal(0.0, jitter, 2)
        for ix in range(n)
        for iy in range(n)
    }
    kept = set(edges)
    for k in rng.permutation(len(edges))[: int(drop * len(edges))]:
        trial = kept - {edges[k]}
        if _connected(positions, trial):
            kept = trial
    return StreetGraph(positions, [e for e in edges if e in kept])


def loop_runs(
    graph: StreetGraph,
    home: Node,
    n_runs: int = 8,
    distance: float = 4000.0,
    seed: int = 0,
) -> list[list[Node]]:
    """Return the intersections of ``n_runs`` loops from ``home``, as people run them.

    Each loop goes by the shortest way from one random place to the next, and home before
    ``distance`` metres are over. Nothing is planned: the loops repeat streets, above all
    those near home, as real runs do.
    """
    rng = np.random.default_rng(seed)
    h = graph._index[home]
    dh = graph.dist_row(h)
    runs = []
    for _ in range(n_runs):
        walk, left, misses = [h], distance, 0
        while misses < 10:
            there = int(rng.integers(len(graph.nodes)))
            step = float(graph.dist_row(walk[-1])[there])
            if there == walk[-1] or step + dh[there] > left:
                misses += 1
                continue
            walk += graph.path_index(walk[-1], there)[1:]
            left -= step
        walk += graph.path_index(walk[-1], h)[1:]
        runs.append([graph.nodes[i] for i in walk])
    return runs


def synthetic_history(
    graph: StreetGraph,
    home: Node,
    n_runs: int = 8,
    distance: float = 4000.0,
    noise: float = 5.0,
    seed: int = 0,
) -> list[np.ndarray]:
    """Return noisy GPS tracks of the runs of :func:`loop_runs`, in metres."""
    rng = np.random.default_rng(seed)
    return [
        track_along(graph.walk(nodes), noise=noise, rng=rng)
        for nodes in loop_runs(graph, home, n_runs, distance, seed)
    ]
