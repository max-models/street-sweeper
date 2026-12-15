"""Synthetic streets and GPS runs, for the docs, examples and tests.

The data is made up: a square street grid in metres around a home point, and random
walks along it with GPS noise. No real location or Strava data is involved.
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


def node_xy(node: tuple[int, int], spacing: float = 100.0) -> np.ndarray:
    """Return the position of a grid node in metres."""
    return np.asarray(node, dtype=float) * spacing


def random_walk(
    edges: list[Edge], start: tuple[int, int], steps: int, rng: np.random.Generator
) -> list[tuple[int, int]]:
    """Walk ``steps`` segments along the streets, never turning straight back."""
    neighbours: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for a, b in edges:
        neighbours.setdefault(a, []).append(b)
        neighbours.setdefault(b, []).append(a)
    path = [start]
    for _ in range(steps):
        options = neighbours[path[-1]]
        if len(path) > 1 and len(options) > 1:
            options = [o for o in options if o != path[-2]]
        path.append(options[rng.integers(len(options))])
    return path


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


def gps_track(
    path: list[tuple[int, int]],
    spacing: float = 100.0,
    sample: float = 10.0,
    noise: float = 5.0,
    rng: np.random.Generator | None = None,
    positions: dict[tuple[int, int], np.ndarray] | None = None,
) -> np.ndarray:
    """Return noisy GPS fixes along a path, as an array of shape ``(m, 2)`` in metres.

    Parameters
    ----------
    path : list of tuple
        Grid nodes visited in order.
    spacing : float
        Distance between neighbouring intersections in metres.
    sample : float
        Distance between fixes in metres.
    noise : float
        Standard deviation of the position error in metres.
    rng : numpy.random.Generator, optional
        Random generator; a fixed seed is used when omitted.
    positions : dict, optional
        Position of each node in metres; the regular grid of ``spacing`` when omitted.
    """
    rng = rng or np.random.default_rng(0)
    if positions is None:
        points = np.array([node_xy(p, spacing) for p in path])
    else:
        points = np.array([positions[p] for p in path])
    return track_along(points, sample, noise, rng)


def synthetic_runs(
    n_runs: int = 8, n: int = 6, steps: int = 14, seed: int = 0
) -> tuple[list[Edge], list[np.ndarray]]:
    """Return a street grid and ``n_runs`` noisy GPS tracks starting at its corner.

    Every run starts at the home node ``(0, 0)`` and walks ``steps`` segments.
    """
    rng = np.random.default_rng(seed)
    edges = grid_streets(n)
    tracks = [
        gps_track(random_walk(edges, (0, 0), steps, rng), rng=rng)
        for _ in range(n_runs)
    ]
    return edges, tracks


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
        (ix, iy): node_xy((ix, iy)) + rng.normal(0.0, jitter, 2)
        for ix in range(n)
        for iy in range(n)
    }
    kept = set(edges)
    for k in rng.permutation(len(edges))[: int(drop * len(edges))]:
        trial = kept - {edges[k]}
        if _connected(positions, trial):
            kept = trial
    return StreetGraph(positions, [e for e in edges if e in kept])


def synthetic_history(
    graph: StreetGraph,
    home: Node,
    n_runs: int = 8,
    steps: int = 14,
    seed: int = 0,
) -> list[np.ndarray]:
    """Return ``n_runs`` noisy GPS tracks of random runs of ``steps`` segments from ``home``."""
    rng = np.random.default_rng(seed)
    tracks = []
    for _ in range(n_runs):
        path = random_walk(graph.edges, home, steps, rng)
        points = np.vstack(
            [graph.curve(a, b) for a, b in zip(path[:-1], path[1:], strict=True)]
        )
        tracks.append(track_along(points, rng=rng))
    return tracks
