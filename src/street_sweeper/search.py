"""The search core of the planner, on node indices and NumPy arrays.

A route is the start, then for each *target* street a shortest path to its first end, the
street itself, and finally a shortest path to the end. A :class:`Problem` keeps only the
streets that can be reached within the budget. A :class:`State` holds a route together
with the cost of inserting every candidate street into every slot of it, updated by two
new columns per insertion, so that greedy insertion is one NumPy pass per street added.
On top of it are greedy insertion, nearest-street, random walks, and an adaptive large
neighbourhood search (ALNS) that removes part of the route with one of several operators
and repairs it greedily.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
import scope_profiler as sp

from street_sweeper._profiling import PROFILE_TAGS

if TYPE_CHECKING:
    from street_sweeper.planner import StreetGraph

_EPS = 1e-6

#: A target street: first end, second end (node indices) and its index among candidates.
Target = tuple[int, int, int]

#: The destroy operators of :func:`alns`.
DESTROY = ("random", "segment", "worst", "related")


class Problem:
    """Streets worth running between a start and an end within a budget.

    Parameters
    ----------
    graph : StreetGraph
        The street network.
    start, end : int
        Node indices of the first and last intersection.
    budget : float
        Largest length of the route in metres.
    prizes : numpy.ndarray
        Prize of each segment of the graph; 0 for a street that earns nothing.
    """

    def __init__(
        self,
        graph: StreetGraph,
        start: int,
        end: int,
        budget: float,
        prizes: np.ndarray,
    ) -> None:
        """Keep the streets with a prize that a route within the budget can include."""
        self.graph, self.s, self.t, self.budget = graph, start, end, budget
        ds, dt = graph.dist_row(start), graph.dist_row(end)
        ends = graph.ends
        via0 = ds[ends[:, 0]] + graph.elen + dt[ends[:, 1]]
        via1 = ds[ends[:, 1]] + graph.elen + dt[ends[:, 0]]
        reach = np.minimum(via0, via1) <= budget + _EPS
        self.cand = np.flatnonzero(reach & (prizes > 0))
        self.ends = ends[self.cand]
        self.len = graph.elen[self.cand]
        self.prize = prizes[self.cand]
        self.local = np.full(len(ends), -1, dtype=int)
        self.local[self.cand] = np.arange(len(self.cand))


class State:
    """A route through target streets with the cost of every possible insertion.

    ``extra[flip][c, p]`` is the extra length when candidate ``c`` is inserted into slot
    ``p``, run from its first end (``flip`` 0) or its second end (``flip`` 1). Slot ``p``
    lies between the previous target (or the start) and the next one (or the end).
    """

    def _ratio(self, extra: np.ndarray) -> np.ndarray:
        """Return the prize per extra metre of inserting each candidate."""
        prize = self.p.prize[:, None] if extra.ndim == 2 else self.p.prize
        return prize / np.maximum(extra, _EPS)

    def _slot(self, slot: int) -> tuple[int, int]:
        before = self.p.s if slot == 0 else self.targets[slot - 1][1]
        after = self.targets[slot][0] if slot < len(self.targets) else self.p.t
        return before, after

    def _leg(self, a: int, b: int) -> np.ndarray:
        """Candidate indices of the streets on the shortest path from ``a`` to ``b``."""
        path = self.p.graph.path_index(a, b)
        edge_id = self.p.graph.edge_id
        ids = [edge_id[(x, y)] for x, y in zip(path[:-1], path[1:], strict=True)]
        local = self.p.local[ids] if ids else np.zeros(0, dtype=int)
        return local[local >= 0]

    def _columns(self, before: int, after: int) -> tuple[np.ndarray, np.ndarray]:
        """Insertion costs of all candidates into the slot from ``before`` to ``after``."""
        graph, p = self.p.graph, self.p
        rb, ra = graph.dist_row(before), graph.dist_row(after)
        direct = rb[after]
        c0 = rb[p.ends[:, 0]] + p.len + ra[p.ends[:, 1]] - direct
        c1 = rb[p.ends[:, 1]] + p.len + ra[p.ends[:, 0]] - direct
        return c0, c1

    @sp.profile("street_sweeper.search.build", tags=PROFILE_TAGS)
    def __init__(self, problem: Problem, targets: list[Target] | None = None) -> None:
        """Build the route through ``targets`` (none: the shortest path)."""
        self.p = problem
        graph = problem.graph
        self.targets: list[Target] = list(targets or [])
        self.use = np.zeros(len(problem.cand), dtype=int)
        self.legs: list[np.ndarray] = []
        self.length = 0.0
        cols0, cols1 = [], []
        for slot in range(len(self.targets) + 1):
            before, after = self._slot(slot)
            c0, c1 = self._columns(before, after)
            cols0.append(c0)
            cols1.append(c1)
            leg = self._leg(before, after)
            self.legs.append(leg)
            np.add.at(self.use, leg, 1)
            self.length += graph.dist_row(after)[before]
            if slot < len(self.targets):
                c = self.targets[slot][2]
                self.use[c] += 1
                self.length += problem.len[c]
        self.extra = [np.stack(cols0, axis=1), np.stack(cols1, axis=1)]
        self.ratio = [self._ratio(e) for e in self.extra]

    @sp.profile("street_sweeper.search.insert", tags=PROFILE_TAGS)
    def insert(self, pos: int, c: int, flip: int) -> None:
        """Insert candidate ``c`` into slot ``pos``, run from its end ``flip``."""
        p = self.p
        before, after = self._slot(pos)
        u, v = int(p.ends[c, flip]), int(p.ends[c, 1 - flip])
        self.length += float(self.extra[flip][c, pos])
        np.subtract.at(self.use, self.legs[pos], 1)
        first, second = self._leg(before, u), self._leg(v, after)
        np.add.at(self.use, first, 1)
        np.add.at(self.use, second, 1)
        self.use[c] += 1
        self.legs[pos] = first
        self.legs.insert(pos + 1, second)
        self.targets.insert(pos, (u, v, c))
        new = (self._columns(before, u), self._columns(v, after))
        for k in (0, 1):
            for table, columns in (
                (self.extra, (new[0][k], new[1][k])),
                (self.ratio, (self._ratio(new[0][k]), self._ratio(new[1][k]))),
            ):
                table[k] = np.concatenate(
                    [
                        table[k][:, :pos],
                        columns[0][:, None],
                        columns[1][:, None],
                        table[k][:, pos + 1 :],
                    ],
                    axis=1,
                )

    def value(self) -> float:
        """Return the total prize of the candidate streets the route uses."""
        return float(self.p.prize[self.use > 0].sum())

    def nodes(self) -> list[int]:
        """Return the node indices of the route."""
        graph = self.p.graph
        path, here = [self.p.s], self.p.s
        for u, v, _ in self.targets:
            path.extend(graph.path_index(here, u)[1:])
            path.append(v)
            here = v
        path.extend(graph.path_index(here, self.p.t)[1:])
        return path


@sp.profile("street_sweeper.search.fill", tags=PROFILE_TAGS)
def fill(
    state: State, rng: np.random.Generator | None = None, noise: float = 0.0
) -> None:
    """Insert streets, best prize per extra metre first, until none fits the budget."""
    p = state.p
    jitter = None
    if rng is not None and noise > 0:
        jitter = rng.uniform(1 - noise, 1 + noise, len(p.cand))
    while True:
        free = state.use == 0
        if not free.any():
            return
        slack = p.budget + _EPS - state.length
        best_score, best = 0.0, None
        for flip in (0, 1):
            score = np.where(
                (state.extra[flip] <= slack) & free[:, None], state.ratio[flip], 0.0
            )
            if jitter is not None:
                score *= jitter[:, None]
            row, pos = np.unravel_index(np.argmax(score), score.shape)
            if score[row, pos] > best_score:
                best_score, best = float(score[row, pos]), (int(pos), int(row), flip)
        if best is None:
            return
        state.insert(*best)


@sp.profile("street_sweeper.search.two_opt", tags=PROFILE_TAGS)
def two_opt(state: State) -> State:
    """Shorten the route by reversing runs of targets, which also flips their direction.

    Reversing the targets ``i..j`` changes only the two legs around them, so every move
    is scored in constant time from the distances between the targets' ends. Moves are
    applied, best first, until none shortens the route; the same streets are run, so the
    freed length can be filled again.
    """
    problem, graph = state.p, state.p.graph
    n = len(state.targets)
    if n < 2:
        return state
    # nodes[0] is the start, nodes[1] the end, then the two ends of target k at 2+2k, 3+2k
    nodes = [problem.s, problem.t] + [x for t in state.targets for x in (t[0], t[1])]
    d = np.array([graph.dist_row(a)[nodes] for a in nodes])
    first = 2 + 2 * np.arange(n)
    order = np.arange(n)  # target ids in route order
    flipped = np.zeros(n, dtype=bool)
    moved = False
    for _ in range(4 * n):
        u = np.where(flipped[order], first[order] + 1, first[order])
        v = np.where(flipped[order], first[order], first[order] + 1)
        a = np.concatenate([[0], v[:-1]])
        b = np.concatenate([u[1:], [1]])
        delta = (
            d[a[:, None], v[None, :]]
            + d[u[:, None], b[None, :]]
            - d[a, u][:, None]
            - d[v, b][None, :]
        )
        delta[np.tril_indices(n, -1)] = 0.0
        i, j = np.unravel_index(np.argmin(delta), delta.shape)
        if delta[i, j] > -_EPS:
            break
        order[i : j + 1] = order[i : j + 1][::-1].copy()
        flipped[order[i : j + 1]] ^= True
        moved = True
    if not moved:
        return state
    targets = [
        (state.targets[k][1], state.targets[k][0], state.targets[k][2])
        if flipped[k]
        else state.targets[k]
        for k in order
    ]
    return State(problem, targets)


def nearest(problem: Problem) -> State:
    """Run to the nearest unrun street again and again while the way to the end fits."""
    state = State(problem)
    graph, here = problem.graph, problem.s
    while True:
        slot = len(state.targets)
        free = np.flatnonzero(state.use == 0)
        if free.size == 0:
            return state
        reach_row = graph.dist_row(here)
        best_key, best = None, None
        for flip in (0, 1):
            extra = state.extra[flip][free, slot]
            fits = state.length + extra <= problem.budget + _EPS
            if not fits.any():
                continue
            reach = np.where(fits, reach_row[problem.ends[free, flip]], np.inf)
            j = int(np.argmin(reach))
            key = (float(reach[j]), -float(problem.prize[free[j]]))
            if best_key is None or key < best_key:
                best_key, best = key, (int(free[j]), flip)
        if best is None:
            return state
        state.insert(slot, *best)
        here = state.targets[-1][1]


def random_walk(
    problem: Problem, prizes: np.ndarray, rng: np.random.Generator
) -> list[int]:
    """Walk at random, preferring unrun streets, until only the way to the end fits."""
    graph = problem.graph
    dt = graph.dist_row(problem.t)
    nodes = [problem.s]
    used: set[int] = set()
    travelled = 0.0
    while True:
        options, weights = [], []
        for nb, eid in graph.adj[nodes[-1]]:
            if travelled + graph.elen[eid] + dt[nb] <= problem.budget + _EPS:
                fresh = eid not in used
                options.append((nb, eid))
                weights.append(1.0 + 9.0 * fresh * (prizes[eid] > 0))
        if not options:
            break
        w = np.array(weights)
        nb, eid = options[int(rng.choice(len(options), p=w / w.sum()))]
        used.add(eid)
        travelled += graph.elen[eid]
        nodes.append(nb)
    return nodes + graph.path_index(nodes[-1], problem.t)[1:]


@sp.profile("street_sweeper.search.destroy", tags=PROFILE_TAGS)
def _destroy(op: str, state: State, q: int, rng: np.random.Generator) -> list[Target]:
    """Return the targets that stay after removing ``q`` of them with operator ``op``."""
    targets = state.targets
    n = len(targets)
    if op == "random":
        gone = set(rng.choice(n, q, replace=False).tolist())
    elif op == "segment":
        first = int(rng.integers(n - q + 1))
        gone = set(range(first, first + q))
    elif op == "worst":
        graph = state.p.graph
        saving = np.zeros(n)
        for i, (u, v, c) in enumerate(targets):
            before, after = state._slot(i)
            saving[i] = (
                graph.dist_row(before)[u]
                + state.p.len[c]
                + graph.dist_row(v)[after]
                - graph.dist_row(before)[after]
            )
        ratio = np.array([state.p.prize[t[2]] for t in targets]) / np.maximum(
            saving, _EPS
        )
        order = np.argsort(ratio * rng.uniform(0.7, 1.3, n))
        gone = set(order[:q].tolist())
    else:  # related: the targets closest to a random one
        seed = targets[int(rng.integers(n))]
        near = state.p.graph.dist_row(seed[0])[[t[0] for t in targets]]
        gone = set(np.argsort(near)[:q].tolist())
    return [t for i, t in enumerate(targets) if i not in gone]


def alns(
    problem: Problem,
    iterations: int,
    rng: np.random.Generator,
    operators: tuple[str, ...] = DESTROY,
    anneal: bool = True,
    noises: tuple[float, ...] = (0.0, 0.3),
    local_search: bool = True,
    temperature: float = 0.01,
) -> State:
    """Improve the greedy route by adaptive large neighbourhood search.

    Each iteration removes some targets with a destroy operator chosen by its past
    success, repairs the route greedily, and accepts the result if it is better or, with
    a probability that falls with time, slightly worse (simulated annealing). Returns the
    best state seen.
    """
    current = State(problem)
    fill(current)
    best = current
    cur_val = best_val = current.value()
    weight = dict.fromkeys(operators, 1.0)
    score = dict.fromkeys(operators, 0.0)
    count = dict.fromkeys(operators, 0)
    period = max(10, iterations // 10)
    temp = temperature * max(best_val, 1.0) if anneal else 0.0
    cool = (1e-3 / temperature) ** (1.0 / max(iterations, 1))
    for it in range(iterations):
        n = len(current.targets)
        if n < 2:
            break
        w = np.array([weight[o] for o in operators])
        op = operators[int(rng.choice(len(operators), p=w / w.sum()))]
        q = int(rng.integers(1, max(2, math.ceil(0.35 * n)) + 1))
        q = min(q, n)
        trial = State(problem, _destroy(op, current, q, rng))
        fill(trial, rng, float(rng.choice(noises)))
        if local_search:
            for _ in range(3):
                shorter = two_opt(trial)
                if shorter.length > trial.length - _EPS:
                    break
                trial = shorter
                fill(trial)
        val = trial.value()
        count[op] += 1
        better = val > best_val + _EPS or (
            abs(val - best_val) <= _EPS and trial.length < best.length - _EPS
        )
        if better:
            best, best_val = trial, val
            score[op] += 33.0
        if val > cur_val + _EPS:
            score[op] += 9.0 if not better else 0.0
            current, cur_val = trial, val
        elif temp > 0 and rng.random() < math.exp((val - cur_val) / temp):
            score[op] += 3.0
            current, cur_val = trial, val
        elif (
            temp == 0 and abs(val - cur_val) <= _EPS and trial.length <= current.length
        ):
            current = trial
        temp *= cool
        if (it + 1) % period == 0:
            for o in operators:
                if count[o]:
                    weight[o] = 0.7 * weight[o] + 0.3 * score[o] / count[o]
                weight[o] = max(weight[o], 0.05)
                score[o], count[o] = 0.0, 0
    return best
