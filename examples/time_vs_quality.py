"""Time versus quality

The `iterations` setting trades time for quality. ALNS and ruin and recreate start from the greedy route and improve it round by round; random walks improve by luck. The plot shows the new streets of a 6 km loop in Amsterdam against the planning time, as the mean of three random seeds. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import time

import matplotlib.pyplot as plt
import numpy as np

from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route

graph = sample_streets("amsterdam")
home = graph.nearest_node((600, 600))


def run(method: str, iterations: int) -> tuple[float, float]:
    """Return the mean planning time in seconds and the mean new streets in km."""
    t0 = time.perf_counter()
    routes = [
        plan_route(
            graph, home, home, 6000.0, method=method, iterations=iterations, seed=seed
        )
        for seed in range(3)
    ]
    return (time.perf_counter() - t0) / 3, float(
        np.mean([r.gain for r in routes])
    ) / 1e3


run("greedy", 0)  # the first plan also computes the shortest paths
fig, ax = plt.subplots(figsize=(6.5, 4.5), constrained_layout=True)
for method, counts, marker in (
    ("alns", (10, 30, 100, 300), "o-"),
    ("ruin_recreate", (10, 30, 100, 300), "d-"),
    ("random", (10, 100, 500), "s-"),
):
    points = [run(method, n) for n in counts]
    ax.plot(*zip(*points, strict=True), marker, label=method)
    for n, (seconds, gain) in zip(counts, points, strict=True):
        print(f"{method:14s} {n:5d} iterations: {gain:.2f} km in {seconds:.2f} s")
for method in ("greedy", "nearest"):
    seconds, gain = run(method, 0)
    ax.plot([seconds], [gain], "^", ms=9, label=method)
    print(f"{method:14s}                 : {gain:.2f} km in {seconds:.2f} s")
ax.set(
    xscale="log",
    xlabel="planning time (s)",
    ylabel="new streets (km)",
    title="More time, more new streets",
)
ax.legend(loc="lower right")
