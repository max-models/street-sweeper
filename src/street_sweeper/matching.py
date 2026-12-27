"""Map matching: which streets did a GPS track follow?

:func:`covered_segments <street_sweeper.planner.covered_segments>` marks a street as run
when GPS fixes lie close to it. That fails where streets run side by side, and it counts
a run that only passes a junction. A hidden Markov model does better: each fix may belong
to any street nearby (emission: the closer, the likelier) and consecutive fixes must be
joined by a route on the network whose length matches the distance between the fixes
(transition: the more alike, the likelier). The Viterbi algorithm picks the most likely
street for every fix (Newson and Krumm, 2009).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.spatial import KDTree

from street_sweeper.planner import Segment, StreetGraph


@dataclass(frozen=True)
class State:
    """A position on a street: street index and metres from its first node."""

    edge: int
    offset: float
    distance: float


class Matcher:
    """Match GPS tracks, in metres, to the streets of a graph.

    Parameters
    ----------
    graph : StreetGraph
        The street network.
    sigma : float
        Standard deviation of the GPS error in metres.
    radius : float
        Streets farther than this from a fix are not candidates.
    beta : float
        Scale in metres of the difference between the distance of two fixes and the
        route between their streets; smaller values trust the fixes more.
    max_candidates : int
        Number of nearest streets kept per fix.
    min_step : float
        Fixes closer than this to the previous kept fix are skipped; it removes the
        jitter of a standing runner and saves time.
    max_detour : float
        A route between two fixes this much longer than their distance is impossible.
    """

    def __init__(
        self,
        graph: StreetGraph,
        sigma: float = 10.0,
        radius: float = 50.0,
        beta: float = 10.0,
        max_candidates: int = 6,
        min_step: float = 5.0,
        max_detour: float = 300.0,
    ) -> None:
        """Index the streets for nearest-street queries."""
        self.graph = graph
        self.sigma, self.radius, self.beta = sigma, radius, beta
        self.max_candidates, self.min_step = max_candidates, min_step
        self.max_detour = max_detour
        self._step = 5.0
        self._curves = [graph.curve(*e) for e in graph.edges]
        self._cum = [
            np.concatenate(
                [[0.0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
            )
            for c in self._curves
        ]
        points, owner = [], []
        for k, (curve, cum) in enumerate(zip(self._curves, self._cum, strict=True)):
            count = max(int(cum[-1] / self._step) + 1, 2)
            t = np.linspace(0.0, cum[-1], count)
            points.append(
                np.column_stack([np.interp(t, cum, curve[:, d]) for d in range(2)])
            )
            owner.append(np.full(count, k))
        self._tree = KDTree(np.vstack(points))
        self._owner = np.concatenate(owner)

    def candidates(self, xy: np.ndarray) -> list[State]:
        """Return the nearest streets to a fix, with the position of the closest point."""
        hits = self._tree.query_ball_point(xy, self.radius + self._step)
        found = []
        for k in {int(self._owner[h]) for h in hits}:
            curve, cum = self._curves[k], self._cum[k]
            a, b = curve[:-1], curve[1:]
            ab = b - a
            span = np.maximum((ab**2).sum(axis=1), 1e-12)
            t = np.clip(((xy - a) * ab).sum(axis=1) / span, 0.0, 1.0)
            d = np.linalg.norm(a + t[:, None] * ab - xy, axis=1)
            i = int(np.argmin(d))
            if d[i] <= self.radius:
                offset = cum[i] + t[i] * np.sqrt(span[i])
                found.append(State(k, float(offset), float(d[i])))
        found.sort(key=lambda s: s.distance)
        return found[: self.max_candidates]

    def _ends(self, states: list[State]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return the end nodes, the distances to them and the lengths of the streets."""
        edge = np.array([s.edge for s in states])
        off = np.array([s.offset for s in states])
        length = self.graph.elen[edge]
        nodes = self.graph.ends[edge]
        reach = np.column_stack([off, np.maximum(length - off, 0.0)])
        return nodes, reach, edge

    def route_lengths(self, a: list[State], b: list[State]) -> np.ndarray:
        """Return the shortest route lengths between two lists of positions, ``(len(a), len(b))``."""
        na, ra, ea = self._ends(a)
        nb, rb, eb = self._ends(b)
        out = np.full((len(a), len(b)), np.inf)
        for i in range(len(a)):
            for x in range(2):
                row = self.graph.dist_row(int(na[i, x]))
                via = ra[i, x] + row[nb] + rb  # (len(b), 2)
                out[i] = np.minimum(out[i], via.min(axis=1))
        same = ea[:, None] == eb[None, :]
        direct = np.abs(
            np.array([s.offset for s in a])[:, None]
            - np.array([s.offset for s in b])[None, :]
        )
        return np.where(same, direct, out)

    def match(self, xy: np.ndarray) -> list[list[tuple[int, State]]]:
        """Return the most likely streets of a track, as chains of ``(fix index, state)``.

        A chain breaks where no street is near a fix or no route links two fixes, so a
        track that leaves the mapped area gives several chains.
        """
        xy = np.asarray(xy, dtype=float)
        keep, last = [], None
        for i, p in enumerate(xy):
            if last is None or np.linalg.norm(p - last) >= self.min_step:
                keep.append(i)
                last = p
        chains: list[list[tuple[int, State]]] = []
        cur: list[tuple[int, list[State], np.ndarray, np.ndarray | None]] = []

        def close() -> None:
            if not cur:
                return
            k = int(np.argmax(cur[-1][2]))
            chain = []
            for idx, states, _score, back in reversed(cur):
                chain.append((idx, states[k]))
                if back is not None:
                    k = int(back[k])
            chains.append(chain[::-1])
            cur.clear()

        previous = None
        for i in keep:
            states = self.candidates(xy[i])
            if not states:
                close()
                previous = None
                continue
            emission = -0.5 * (np.array([s.distance for s in states]) / self.sigma) ** 2
            if previous is not None:
                gap = float(np.linalg.norm(xy[i] - xy[previous[0]]))
                route = self.route_lengths(previous[1], states)
                trans = -np.abs(route - gap) / self.beta
                trans[route - gap > self.max_detour] = -np.inf
                total = cur[-1][2][:, None] + trans + emission[None, :]
                back = np.argmax(total, axis=0)
                score = total[back, np.arange(len(states))]
                if not np.isfinite(score).any():
                    close()
                    cur.append((i, states, emission, None))
                else:
                    cur.append((i, states, score, back))
            else:
                cur.append((i, states, emission, None))
            previous = (i, states)
        close()
        return chains

    def intervals(
        self, chains: Iterable[list[tuple[int, State]]]
    ) -> dict[int, list[tuple[float, float]]]:
        """Return the stretches ``(from, to)`` in metres of each street that chains cover."""
        graph = self.graph
        out: dict[int, list[tuple[float, float]]] = {}

        def add(edge: int, a: float, b: float) -> None:
            out.setdefault(edge, []).append((min(a, b), max(a, b)))

        for chain in chains:
            for (_, s1), (_, s2) in zip(chain[:-1], chain[1:], strict=True):
                if s1.edge == s2.edge:
                    add(s1.edge, s1.offset, s2.offset)
                    continue
                n1, r1, _ = self._ends([s1])
                n2, r2, _ = self._ends([s2])
                best = min(
                    (
                        r1[0, x] + graph.dist_row(int(n1[0, x]))[n2[0, y]] + r2[0, y],
                        x,
                        y,
                    )
                    for x in range(2)
                    for y in range(2)
                )
                _, x, y = best
                add(s1.edge, s1.offset, 0.0 if x == 0 else graph.elen[s1.edge])
                path = graph.path_index(int(n1[0, x]), int(n2[0, y]))
                for u, v in zip(path[:-1], path[1:], strict=True):
                    k = graph.edge_id[(u, v)]
                    add(k, 0.0, graph.elen[k])
                add(s2.edge, s2.offset, 0.0 if y == 0 else graph.elen[s2.edge])
        return out

    def covered_with_length(
        self, tracks: Iterable[np.ndarray], min_fraction: float = 0.8
    ) -> tuple[set[Segment], float]:
        """Return the streets that tracks follow, and the metres they run on any street.

        A street counts when the tracks together follow at least ``min_fraction`` of its
        length, so two runs that each do one half finish it.
        """
        lengths = self.covered_length(tracks)
        graph = self.graph
        found = {
            graph.edges[k]
            for k, metres in lengths.items()
            if metres >= min_fraction * graph.elen[k] - 1e-9
        }
        return found, sum(lengths.values())

    def covered(
        self, tracks: Iterable[np.ndarray], min_fraction: float = 0.8
    ) -> set[Segment]:
        """Return the streets that tracks follow along at least ``min_fraction``."""
        return self.covered_with_length(tracks, min_fraction)[0]

    def covered_length(self, tracks: Iterable[np.ndarray]) -> dict[int, float]:
        """Return the metres of each street covered by the tracks together."""
        spans: dict[int, list[tuple[float, float]]] = {}
        for track in tracks:
            for edge, items in self.intervals(self.match(track)).items():
                spans.setdefault(edge, []).extend(items)
        out = {}
        for edge, items in spans.items():
            items.sort()
            total, end = 0.0, -np.inf
            for a, b in items:
                total += max(b - max(a, end), 0.0)
                end = max(end, b)
            out[edge] = total
        return out


def match_tracks(
    graph: StreetGraph,
    tracks: Iterable[np.ndarray],
    min_fraction: float = 0.8,
    **settings: Any,
) -> set[Segment]:
    """Return the streets that GPS tracks follow, found with a hidden Markov model.

    Parameters
    ----------
    graph : StreetGraph
        The street network.
    tracks : iterable of numpy.ndarray
        GPS fixes of each run in the metres of the network, shape ``(m, 2)``; see
        :meth:`street_sweeper.tracks.Track.to_xy`.
    min_fraction : float
        Share of a street that the runs together must follow for it to count as run.
    **settings
        Settings of :class:`Matcher`: ``sigma``, ``radius``, ``beta`` and so on.
    """
    return Matcher(graph, **settings).covered(tracks, min_fraction)
