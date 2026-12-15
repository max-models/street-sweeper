"""Exact route planning with a mixed-integer program, for small networks and benchmarks.

The route is a walk from the start to the end, so each street is run in one or both
directions. Integer variables count how often each direction is run; the walk must be
balanced at every intersection, fit the budget and be connected to the start. The
connection is enforced lazily: solve, and for every detached loop of streets add a cut
that requires the loop to touch the rest of the walk, then solve again. Solving uses HiGHS
through :func:`scipy.optimize.milp`.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_array

from street_sweeper.planner import Node, Route, Segment, StreetGraph, _make

_EPS = 1e-6


@dataclass(frozen=True)
class ExactResult:
    """The outcome of an exact solve.

    Attributes:
        route: The best route found.
        optimal: Whether it is proven optimal; False when the time limit stopped the solve.
        bound: Upper bound on the new street length in metres from the solver (the
            weighted prize if weights are used).
        rounds: Number of solves, one more than the number of rounds of connection cuts.
    """

    route: Route
    optimal: bool
    bound: float
    rounds: int


def _inside(graph: StreetGraph, index: dict, i: int, part: set[int]) -> bool:
    a, b = graph.edges[i]
    return index[a] in part and index[b] in part


def _detached(
    graph: StreetGraph, index: dict, x: np.ndarray, start: Node
) -> list[set[int]]:
    """Return the node sets of the used streets that are not connected to the start."""
    adjacent: dict[int, set[int]] = defaultdict(set)
    for i, (a, b) in enumerate(graph.edges):
        if x[2 * i] or x[2 * i + 1]:
            adjacent[index[a]].add(index[b])
            adjacent[index[b]].add(index[a])
    seen: set[int] = set()
    parts: list[set[int]] = []
    roots = [index[start]] + [n for n in adjacent if n != index[start]]
    for root in roots:
        if root in seen or root not in adjacent and root != index[start]:
            continue
        part, stack = {root}, [root]
        while stack:
            for nb in adjacent[stack.pop()]:
                if nb not in part:
                    part.add(nb)
                    stack.append(nb)
        seen |= part
        if index[start] not in part:
            parts.append(part)
    return parts


def _walk(
    graph: StreetGraph,
    x: np.ndarray,
    start: Node,
    end: Node,
    tail: np.ndarray,
    head: np.ndarray,
) -> list[Node]:
    """Return an Eulerian walk from ``start`` to ``end`` through the counted arcs."""
    out: dict[int, list[int]] = defaultdict(list)
    for a in range(len(x)):
        out[int(tail[a])].extend([int(head[a])] * int(x[a]))
    index = {n: i for i, n in enumerate(graph.nodes)}
    stack, walk = [index[start]], []
    while stack:
        here = stack[-1]
        if out[here]:
            stack.append(out[here].pop())
        else:
            walk.append(stack.pop())
    walk.reverse()
    nodes = [graph.nodes[i] for i in walk]
    assert nodes[0] == start and nodes[-1] == end
    return nodes


def plan_route_exact(
    graph: StreetGraph,
    start: Node,
    end: Node,
    budget: float,
    covered: Iterable[Segment] = (),
    weights: dict[Segment, float] | None = None,
    time_limit: float = 60.0,
) -> ExactResult:
    """Plan the route of the most new street length within the budget, exactly.

    The parameters are those of :func:`street_sweeper.planner.plan_route`; ``time_limit``
    is the total time in seconds for all solves. Use it on networks of up to a few
    hundred segments: the problem is NP-hard.

    Raises:
        ValueError: If even the shortest path from ``start`` to ``end`` exceeds the budget.
    """
    if graph.distance(start, end) > budget + _EPS:
        raise ValueError(
            f"the shortest path is {graph.distance(start, end):.0f} m, over the "
            f"budget of {budget:.0f} m"
        )
    done = set(covered)
    w = dict(weights or {})
    index = {n: i for i, n in enumerate(graph.nodes)}
    n_nodes, n_edges = len(graph.nodes), len(graph.edges)
    # variables: x[2i] runs edge i from its first node to its second, x[2i+1] back,
    # then y[i] = 1 when edge i earns its prize
    n_x = 2 * n_edges
    n_var = n_x + n_edges
    tail = np.zeros(n_x, dtype=int)
    head = np.zeros(n_x, dtype=int)
    length = np.zeros(n_x)
    for i, (a, b) in enumerate(graph.edges):
        tail[2 * i], head[2 * i] = index[a], index[b]
        tail[2 * i + 1], head[2 * i + 1] = index[b], index[a]
        length[2 * i] = length[2 * i + 1] = graph.lengths[(a, b)]
    prize = np.array(
        [0.0 if e in done else graph.lengths[e] * w.get(e, 1.0) for e in graph.edges]
    )
    # maximise the prize, and prefer the shorter route among equals
    cost = np.concatenate([1e-5 * length, -prize])

    arcs = np.arange(n_x)
    balance = csr_array(
        (
            np.concatenate([np.ones(n_x), -np.ones(n_x)]),
            (np.concatenate([tail, head]), np.concatenate([arcs, arcs])),
        ),
        shape=(n_nodes, n_var),
    )
    rhs = np.zeros(n_nodes)
    if start != end:
        rhs[index[start]], rhs[index[end]] = 1.0, -1.0
    cover = csr_array(
        (
            np.concatenate([-np.ones(n_x), np.ones(n_edges)]),
            (
                np.concatenate([np.arange(n_edges).repeat(2), np.arange(n_edges)]),
                np.concatenate([arcs, n_x + np.arange(n_edges)]),
            ),
        ),
        shape=(n_edges, n_var),
    )
    budget_row = csr_array((length, (np.zeros(n_x, dtype=int), arcs)), shape=(1, n_var))
    constraints = [
        LinearConstraint(balance, rhs, rhs),  # pyright: ignore[reportArgumentType]
        LinearConstraint(cover, -np.inf, 0.0),
        LinearConstraint(budget_row, -np.inf, budget),
    ]
    upper = np.concatenate([np.full(n_x, 2.0), np.ones(n_edges)])
    bounds = Bounds(np.zeros(n_var), upper)  # pyright: ignore[reportArgumentType]
    integrality = np.ones(n_var)

    cuts: list[csr_array] = []
    rounds, remaining = 0, time_limit
    while True:
        rounds += 1
        t0 = time.perf_counter()
        result = milp(
            cost,
            constraints=constraints + [LinearConstraint(c, 0.0, np.inf) for c in cuts],
            bounds=bounds,
            integrality=integrality,
            options={"time_limit": max(remaining, 1.0)},
        )
        remaining -= time.perf_counter() - t0
        if result.x is None:
            raise RuntimeError(f"the solver found no route: {result.message}")
        x = np.rint(result.x[:n_x]).astype(int)
        y = result.x[n_x:] > 0.5
        parts = _detached(graph, index, x, start)
        if not parts or remaining <= 0:
            break
        for part in parts:
            inside = [i for i in range(n_edges) if _inside(graph, index, i, part)]
            crossing = [a for a in range(n_x) if (tail[a] in part) != (head[a] in part)]
            for i in inside:
                if not y[i]:
                    continue
                row = np.zeros(n_var)
                row[crossing] = 1.0
                row[n_x + i] = -1.0
                cuts.append(csr_array(row[None, :]))
    nodes = _walk(graph, x, start, end, tail, head)
    route = _make(graph, nodes, done, w)
    optimal = bool(result.status == 0) and not parts
    bound = (
        -float(result.mip_dual_bound)
        if hasattr(result, "mip_dual_bound")
        else float("nan")
    )
    return ExactResult(route, optimal, bound, rounds)
