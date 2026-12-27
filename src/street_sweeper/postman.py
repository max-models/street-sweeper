"""Run every street, in as few runs as possible.

Covering a network once is the Chinese postman problem; with streets that are already done
it is the rural postman problem, and with a distance limit per run a capacitated one.
:func:`cover_everything` solves it route first, split second:

1. Join the parts of the streets to run, and pair up the intersections where an odd number
   of streets meet, with the least extra distance. The result is one closed tour.
2. Cut the tour into loops from home, each within the budget. A dynamic program finds the
   cut with the fewest runs, and among those the shortest.
3. Repeat with other tours of the same length, and keep the best plan.

The pairing is a minimum-weight perfect matching, so its length also gives a lower bound:
no plan can cover the streets with less distance, or in fewer runs than :attr:`Cover.bound`.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

import networkx as nx
import numpy as np
import scope_profiler as sp
from scipy.optimize import linprog
from scipy.sparse import csr_array
from scipy.sparse.csgraph import connected_components, minimum_spanning_tree

from street_sweeper import walks
from street_sweeper._profiling import PROFILE_TAGS
from street_sweeper.planner import (
    Node,
    Route,
    Segment,
    StreetGraph,
    _make,
)

_EPS = 1e-6


@dataclass(frozen=True)
class Cover:
    """A plan that runs every street within reach.

    Attributes:
        routes: The runs, in the order to run them.
        bound: No plan needs fewer runs than this.
        unreachable: Streets too far from home to run within the budget.
    """

    routes: list[Route]
    bound: int
    unreachable: frozenset[Segment]

    @property
    def length(self) -> float:
        """Distance of all runs together in metres."""
        return sum(r.length for r in self.routes)

    @property
    def gain(self) -> float:
        """Length of the new streets in metres."""
        return sum(r.gain for r in self.routes)


def _greedy_pairs(dist: np.ndarray) -> np.ndarray:
    """Pair up points, the closest two first; shape ``(n / 2, 2)``."""
    rows, cols = np.triu_indices(len(dist), 1)
    free = np.ones(len(dist), dtype=bool)
    pairs = []
    for k in np.argsort(dist[rows, cols], kind="stable").tolist():
        i, j = int(rows[k]), int(cols[k])
        if free[i] and free[j]:
            free[i] = free[j] = False
            pairs.append((i, j))
    return np.array(pairs)


def _odd_groups(pairs: np.ndarray, x: np.ndarray, n: int) -> list[np.ndarray]:
    """Return groups of an odd number of points that a fractional pairing keeps apart.

    In a real pairing at least one point of such a group has its partner outside.
    """
    found: dict[bytes, np.ndarray] = {}
    for least in (1e-6, 0.15, 0.3, 0.45, 0.55, 0.7, 0.85):
        linked = pairs[x > least]
        joined = csr_array((np.ones(len(linked)), linked.T), shape=(n, n))
        count, label = connected_components(joined, directed=False)
        for size, k in zip(np.bincount(label), range(count), strict=True):
            if size % 2 == 0 or size == 1:
                continue
            group = label == k
            leaving = group[pairs[:, 0]] != group[pairs[:, 1]]
            if x[leaving].sum() < 1 - 1e-6:
                found[group.tobytes()] = group
    return list(found.values())


def match_pairs(
    dist: np.ndarray, neighbours: int = 8, rounds: int = 30
) -> tuple[list[tuple[int, int]], float]:
    """Pair up an even number of points at the lowest total distance.

    Returns the pairs, and a distance that no pairing can be below. The two agree, so the
    pairing is the best one, unless there are many hundred points.

    The linear program over each point's nearest ``neighbours`` is made stronger step by
    step: a pair that its prices call too cheap to leave out is added, and so is the rule
    that an odd group of points cannot pair up among itself. This usually ends in a real
    pairing. If not after ``rounds`` steps, the blossom algorithm finds the best pairing of
    near points; the value of the linear program stays a valid bound.
    """
    n = len(dist)
    if n % 2:
        raise ValueError("an odd number of points cannot be paired up")
    if n == 0:
        return [], 0.0
    near = np.argsort(dist + np.diag(np.full(n, np.inf)), axis=1)
    use = np.zeros((n, n), dtype=bool)
    use[np.arange(n)[:, None], near[:, : min(neighbours, n - 1)]] = True
    first = _greedy_pairs(dist)
    use[first[:, 0], first[:, 1]] = True
    use = np.triu(use | use.T, 1)
    groups: list[np.ndarray] = []

    def program() -> tuple[np.ndarray, np.ndarray, csr_array, csr_array]:
        pairs = np.argwhere(use)
        m = len(pairs)
        once = csr_array(
            (np.ones(2 * m), (pairs.T.ravel(), np.tile(np.arange(m), 2))), shape=(n, m)
        )
        inside = np.array(groups, dtype=bool).reshape(-1, n)
        leaving = inside[:, pairs[:, 0]] != inside[:, pairs[:, 1]]
        return pairs, dist[pairs[:, 0], pairs[:, 1]], once, csr_array(leaving * 1.0)

    while True:
        pairs, cost, once, leaving = program()
        relaxed = linprog(
            cost,
            A_eq=once,
            b_eq=np.ones(n),
            A_ub=-leaving if groups else None,
            b_ub=-np.ones(len(groups)) if groups else None,
            method="highs",
        )
        rounds -= 1
        apart = _odd_groups(pairs, relaxed.x, n) if rounds > 0 else []
        if apart:
            groups += apart
            continue
        price = relaxed.eqlin.marginals
        excess = dist - price[:, None] - price[None, :]
        if groups:
            # a pair that leaves a group also earns the price of its rule
            inside = np.array(groups, dtype=float)
            value = relaxed.ineqlin.marginals
            one = value @ inside
            both = (inside * value[:, None]).T @ inside
            excess += one[:, None] + one[None, :] - 2 * both
        missing = np.triu(excess < -1e-7, 1) & ~use
        if not missing.any():
            break
        use |= missing
    chosen = relaxed.x > 0.5
    if np.abs(relaxed.x - chosen).max() < 1e-6:
        return [(int(a), int(b)) for a, b in pairs[chosen]], float(relaxed.fun)
    far = float(dist.max())
    linked = nx.Graph()
    linked.add_weighted_edges_from(
        (int(a), int(b), far - float(dist[a, b])) for a, b in pairs
    )
    found = nx.max_weight_matching(linked, maxcardinality=True)
    return sorted((min(p), max(p)) for p in found), float(relaxed.fun)


def _odd_nodes(graph: StreetGraph, count: Counter[int]) -> list[int]:
    """Return the nodes where the counted streets meet an odd number of times."""
    degree: Counter[int] = Counter()
    for k, n in count.items():
        for node in graph.ends[k].tolist():
            degree[node] += n
    return sorted(node for node, d in degree.items() if d % 2)


def _add_path(graph: StreetGraph, count: Counter[int], a: int, b: int) -> None:
    """Count the streets of the shortest path from ``a`` to ``b`` once more."""
    path = graph.path_index(a, b)
    for pair in zip(path[:-1], path[1:], strict=True):
        count[graph.edge_id[pair]] += 1


def _distances(graph: StreetGraph, nodes: list[int]) -> np.ndarray:
    """Return the shortest distances between the given nodes."""
    return np.array([graph.dist_row(i)[nodes] for i in nodes]).reshape(
        len(nodes), len(nodes)
    )


def _pair_odd(graph: StreetGraph, count: Counter[int]) -> float:
    """Repeat streets so that every node is met an even number of times.

    Returns a distance that no way of doing this can be below.
    """
    odd = _odd_nodes(graph, count)
    pairs, least = match_pairs(_distances(graph, odd))
    for i, j in pairs:
        _add_path(graph, count, odd[i], odd[j])
    return least


def _join_parts(graph: StreetGraph, count: Counter[int]) -> bool:
    """Add the shortest links between separate parts of the streets; say if any."""
    beside: dict[int, list[int]] = defaultdict(list)
    for k in count:
        a, b = graph.ends[k].tolist()
        beside[a].append(b)
        beside[b].append(a)
    part: dict[int, int] = {}
    parts = 0
    for root in beside:
        if root in part:
            continue
        part[root], stack = parts, [root]
        while stack:
            for nb in beside[stack.pop()]:
                if nb not in part:
                    part[nb] = parts
                    stack.append(nb)
        parts += 1
    if parts < 2:
        return False
    nodes = sorted(beside)
    label = np.array([part[n] for n in nodes])
    dist = _distances(graph, nodes)
    gap = np.zeros((parts, parts))
    link: dict[tuple[int, int], tuple[int, int]] = {}
    for p in range(parts):
        rows = np.flatnonzero(label == p)
        for q in range(p + 1, parts):
            cols = np.flatnonzero(label == q)
            block = dist[np.ix_(rows, cols)]
            i, j = np.unravel_index(np.argmin(block), block.shape)
            gap[p, q] = block[i, j]
            link[(p, q)] = (nodes[rows[i]], nodes[cols[j]])
    tree = minimum_spanning_tree(gap).tocoo()
    for p, q in zip(tree.row.tolist(), tree.col.tolist(), strict=True):
        _add_path(graph, count, *link[(min(p, q), max(p, q))])
    return True


def _split(
    tail: np.ndarray,
    head: np.ndarray,
    length: np.ndarray,
    needed: np.ndarray,
    home: np.ndarray,
    budget: float,
) -> tuple[tuple[int, float], list[tuple[int, int]]]:
    """Cut a tour into the fewest runs from home, and the shortest among those.

    ``tail``, ``head`` and ``length`` describe the arcs of the tour in order, ``needed``
    says which must be run and ``home`` holds the distance of every node from home.
    Returns the number of runs with their distance, and the arcs ``[i, j)`` of each run.
    """
    m = len(tail)
    along = np.concatenate([[0.0], np.cumsum(length)])
    runs = np.full(m + 1, m + 1)
    total = np.full(m + 1, np.inf)
    back = np.full(m + 1, -1)
    runs[0], total[0] = 0, 0.0
    ends = home[head] + along[1:]
    for i in range(m):
        if not np.isfinite(total[i]):
            continue
        if not needed[i]:
            # an arc that only links two streets can be skipped between two runs
            if (runs[i], total[i]) < (runs[i + 1], total[i + 1]):
                runs[i + 1], total[i + 1], back[i + 1] = runs[i], total[i], -1
            continue
        start = home[tail[i]] - along[i]
        # `along` grows, so no run from i goes on after the budget is spent on the way
        last = int(np.searchsorted(along, budget + _EPS - start))
        j = np.arange(i, min(last, m))
        cost = start + ends[j]
        fits = needed[j] & (cost <= budget + _EPS)
        j, cost = j[fits], cost[fits]
        better = (runs[i] + 1 < runs[j + 1]) | (
            (runs[i] + 1 == runs[j + 1]) & (total[i] + cost < total[j + 1])
        )
        j, cost = j[better], cost[better]
        runs[j + 1], total[j + 1], back[j + 1] = runs[i] + 1, total[i] + cost, i
    cuts, here = [], m
    while here > 0:
        if back[here] < 0:
            here -= 1
        else:
            cuts.append((int(back[here]), here))
            here = int(back[here])
    return (int(runs[m]), float(total[m])), cuts[::-1]


def _shorten(
    graph: StreetGraph, home: int, needed: list[int], walk: list[int]
) -> list[int]:
    """Return the shorter of a run and a fresh tour of the same new streets."""
    count = Counter(needed)
    keep = np.zeros(len(graph.edges), dtype=bool)
    keep[needed] = True
    ends = graph.ends[needed].ravel()
    near = int(ends[np.argmin(graph.dist_row(home)[ends])])
    _join_parts(graph, count)
    for _ in range(2):
        _add_path(graph, count, home, near)
    _pair_odd(graph, count)
    walks.drop_repeats(graph, count, keep, (home,))
    arcs = [
        tuple(graph.ends[k].tolist())
        for k, n in sorted(count.items())
        for _ in range(n)
    ]
    fresh = [home]
    for end in walks.order_arcs(graph, [(-1, home), (home, -1), *arcs])[1:-1]:
        a, b = arcs[end // 2 - 2]
        fresh.append(b if end % 2 == 0 else a)

    def length(nodes: list[int]) -> float:
        pairs = zip(nodes[:-1], nodes[1:], strict=True)
        return sum(float(graph.elen[graph.edge_id[p]]) for p in pairs)

    return min(fresh, walks.tidy(graph, walk, keep), key=length)


@sp.profile("street_sweeper.cover_everything", tags=PROFILE_TAGS)
def cover_everything(
    graph: StreetGraph,
    home: Node,
    budget: float,
    covered: Iterable[Segment] = (),
    tries: int = 20,
    seed: int = 0,
) -> Cover:
    """Plan loops from ``home`` that together run every street, in as few runs as possible.

    Parameters
    ----------
    graph : StreetGraph
        The street network.
    home : node
        Start and end intersection of every run.
    budget : float
        Largest distance of one run in metres.
    covered : iterable of tuple
        Segments already run: free to use, but not needed.
    tries : int
        Number of tours to cut into runs; more can save a run or some distance.
    seed : int
        Seed of the random generator that varies the tours.

    Raises:
        ValueError: If ``budget`` is not positive.
    """
    if budget <= 0:
        raise ValueError("the budget must be positive")
    done = set(covered)
    h = graph._index[home]
    dh = graph.dist_row(h)
    open_ = np.array([e not in done for e in graph.edges], dtype=bool)
    reach = dh[graph.ends].sum(axis=1) + graph.elen <= budget + _EPS
    streets = np.flatnonzero(open_ & reach)
    unreachable = frozenset(graph.edges[k] for k in np.flatnonzero(open_ & ~reach))
    if streets.size == 0:
        return Cover([], 0, unreachable)

    # no plan is shorter than the streets themselves plus the cheapest pairing
    count = Counter(streets.tolist())
    paired = count.copy()
    shortest = float(graph.elen[streets].sum()) + _pair_odd(graph, paired)
    bound = max(1, math.ceil((shortest - _EPS) / budget))

    needed = np.zeros(len(graph.edges), dtype=bool)
    needed[streets] = True
    if _join_parts(graph, count):
        _pair_odd(graph, count)
    else:
        count = paired
    walks.drop_repeats(graph, count, needed, (int(graph.ends[streets[0], 0]),))
    arcs = [
        tuple(graph.ends[k].tolist())
        for k, n in sorted(count.items())
        for _ in range(n)
    ]
    owner = np.array([k for k, n in sorted(count.items()) for _ in range(n)])

    rng = np.random.default_rng(seed)
    best = None
    for attempt in range(max(tries, 1)):
        order = np.array(
            walks.order_arcs(graph, arcs, rng, 0.0 if attempt == 0 else 2.0)
        )
        ends = np.array(arcs)[order // 2]
        back = order % 2 == 1
        tail = np.where(back, ends[:, 1], ends[:, 0])
        head = np.where(back, ends[:, 0], ends[:, 1])
        street = owner[order // 2]
        # the first time a street comes up is the one that counts
        first = np.zeros(len(street), dtype=bool)
        first[np.unique(street, return_index=True)[1]] = True
        # start the cutting at home if the tour passes it, else where it is nearest
        near = np.argsort(dh[tail], kind="stable")[:4]
        for shift in near.tolist():
            t, e, s = (np.roll(x, -shift) for x in (tail, head, street))
            must = np.roll(first & needed[street], -shift)
            score, cuts = _split(t, e, graph.elen[s], must, dh, budget)
            if best is None or score < best[0]:
                best = (score, cuts, t, e, s, must)
    assert best is not None  # every street within reach fits a run of its own
    _, cuts, tail, head, street, must = best

    routes = []
    taken = set(done)
    for i, j in cuts:
        walk = graph.path_index(h, int(tail[i]))
        walk += head[i:j].tolist()
        walk += graph.path_index(walk[-1], h)[1:]
        walk = _shorten(graph, h, street[i:j][must[i:j]].tolist(), walk)
        routes.append(_make(graph, [graph.nodes[n] for n in walk], taken, {}))
        taken |= routes[-1].segments
    return Cover(routes, bound, unreachable)
