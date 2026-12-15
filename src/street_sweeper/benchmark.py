"""Benchmark the planning methods against each other and against the exact optimum.

An instance is a network with a start, an end and a budget. :func:`run_benchmark` plans
every instance with every method and reports the new street length, the time and the gap
to the best known value, which is the proven optimum when the exact solver finishes.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from street_sweeper.exact import plan_route_exact
from street_sweeper.planner import METHODS, Node, StreetGraph, plan_route
from street_sweeper.synthetic import street_network


@dataclass(frozen=True)
class Instance:
    """A planning problem: a network, two intersections and a distance."""

    name: str
    graph: StreetGraph
    start: Node
    end: Node
    budget: float


@dataclass(frozen=True)
class Result:
    """The outcome of one method on one instance.

    Attributes:
        instance: Name of the instance.
        method: Planning method.
        gain: New street length of the route in metres.
        seconds: Planning time.
        reference: Best known gain on the instance: the optimum if ``optimal``.
        optimal: Whether ``reference`` is a proven optimum.
    """

    instance: str
    method: str
    gain: float
    seconds: float
    reference: float
    optimal: bool

    @property
    def gap(self) -> float:
        """Shortfall to the reference as a fraction of it."""
        return 1.0 - self.gain / self.reference if self.reference else 0.0


def grid_instances(
    sizes: Sequence[int] = (5, 6, 8),
    seeds: Sequence[int] = (0, 1),
    tightness: float = 1.6,
) -> list[Instance]:
    """Return corner-to-corner instances on irregular grids.

    The budget is ``tightness`` times the shortest path from corner to corner.
    """
    out = []
    for n in sizes:
        for seed in seeds:
            graph = street_network(n=n, seed=seed)
            start, end = (0, 0), (n - 1, n - 1)
            budget = tightness * graph.distance(start, end)
            out.append(Instance(f"grid{n}-s{seed}", graph, start, end, budget))
    return out


def run_benchmark(
    instances: Sequence[Instance],
    methods: Sequence[str] = METHODS,
    iterations: int = 100,
    exact_time_limit: float = 60.0,
    progress: Callable[[str], None] | None = None,
) -> list[Result]:
    """Plan every instance with every method.

    Parameters
    ----------
    instances : sequence of Instance
        The problems.
    methods : sequence of str
        Methods of :data:`street_sweeper.planner.METHODS`; ``"exact"`` also sets the
        reference.
    iterations : int
        The ``iterations`` setting of the heuristics.
    exact_time_limit : float
        Time limit of the exact solver in seconds.
    progress : callable, optional
        Called with a line of text per result.
    """
    results = []
    for inst in instances:
        rows: list[tuple[str, float, float]] = []
        reference, optimal = 0.0, False
        for method in methods:
            t0 = time.perf_counter()
            if method == "exact":
                solved = plan_route_exact(
                    inst.graph,
                    inst.start,
                    inst.end,
                    inst.budget,
                    time_limit=exact_time_limit,
                )
                gain = solved.route.gain
                optimal = solved.optimal
            else:
                route = plan_route(
                    inst.graph,
                    inst.start,
                    inst.end,
                    inst.budget,
                    method=method,
                    iterations=iterations,
                )
                gain = route.gain
            rows.append((method, gain, time.perf_counter() - t0))
        reference = max(g for _, g, _ in rows)
        for method, gain, seconds in rows:
            result = Result(inst.name, method, gain, seconds, reference, optimal)
            results.append(result)
            if progress:
                progress(
                    f"{inst.name:12s} {method:14s} {gain:8.0f} m {seconds:7.2f} s "
                    f"gap {100 * result.gap:5.1f}%"
                )
    return results
