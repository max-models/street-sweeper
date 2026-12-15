"""Time versus quality

The `iterations` setting trades time for quality: ALNS and ruin and recreate improve the greedy route round by round, and random walks improve by luck. The plot shows the new street length against the run time of the planner for a 4 km route on the real street map of central Munich, with greedy and nearest as the fast references. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import time

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route

graph = sample_streets()
start = graph.nearest_node((60, 40))
stop = graph.nearest_node((690, 720))


def run(method: str, iterations: int) -> tuple[float, float]:
    """Return the run time in seconds and the new street length in km."""
    t0 = time.perf_counter()
    route = plan_route(graph, start, stop, 4000.0, method=method, iterations=iterations)
    return time.perf_counter() - t0, route.gain / 1000


fig, ax = plt.subplots(figsize=(6.5, 4.5), constrained_layout=True)
for method, counts, marker in (
    ("alns", (0, 20, 100, 300, 1000), "o-"),
    ("ruin_recreate", (0, 20, 100, 300, 1000), "d-"),
    ("random", (10, 60, 200, 1000), "s-"),
):
    points = [run(method, n) for n in counts]
    ax.plot(*zip(*points, strict=True), marker, label=method)
    for n, (seconds, gain) in zip(counts, points, strict=True):
        ax.annotate(
            str(n), (seconds, gain), textcoords="offset points", xytext=(4, -10)
        )
        print(f"{method:14s} iterations {n:5d}: {gain:.2f} km in {seconds:.2f} s")
for method in ("greedy", "nearest"):
    seconds, gain = run(method, 0)
    ax.plot(seconds, gain, "^", ms=9, label=method)
    print(f"{method:14s}: {gain:.2f} km in {seconds:.2f} s")
ax.set(
    xscale="log",
    xlabel="planning time (s)",
    ylabel="new streets (km)",
    title="Numbers are the iterations setting",
)
ax.legend()
