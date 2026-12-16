"""Compare algorithms

The planner has several methods, chosen with the `method` setting. They plan the same 4 km route, and three loops of 2.5 km from home, on the real street map of central Munich: the shortest path as a baseline, random walks, always running to the nearest unrun street, greedy insertion of the best street per extra metre, greedy insertion improved by ruin and recreate, and adaptive large neighbourhood search (ALNS). The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import time

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import METHODS, plan_loops, plan_route
from street_sweeper.plotting import attribution, draw_route, draw_streets, mark

# the exact solver takes minutes on a network this size: see the optimality gap example
METHODS = [m for m in METHODS if m != "exact"]

graph = sample_streets()
start = graph.nearest_node((60, 40))
stop = graph.nearest_node((690, 720))
budget = 4000.0

results = {}
for method in METHODS:
    t0 = time.perf_counter()
    route = plan_route(graph, start, stop, budget, method=method, iterations=60)
    results[method] = (route, time.perf_counter() - t0)
    print(
        f"{method:14s} {route.length:5.0f} m run, {route.gain:5.0f} m new, "
        f"{results[method][1]:.2f} s"
    )

# a loop on the shortest path runs nothing new
home = graph.nearest_node((330, 250))
loops = {}
for method in [m for m in METHODS if m != "shortest"]:
    runs = plan_loops(graph, home, 3, 2500.0, rounds=1, iterations=30, method=method)
    loops[method] = sum(r.gain for r in runs) / 1000
    print(f"{method:14s} {loops[method]:.2f} km new in three loops")

fig, axes = plt.subplots(2, 1, figsize=(6.5, 7), constrained_layout=True)
for ax, values, title in (
    (axes[0], [r.gain / 1000 for r, _ in results.values()], "One route of 4 km"),
    (axes[1], list(loops.values()), "Three loops of 2.5 km"),
):
    names = list(results) if ax is axes[0] else list(loops)
    ax.barh(names, values, color="#2e86ab")
    ax.invert_yaxis()
    ax.set(xlabel="new streets (km)", title=title)

# the routes of the fastest, a middle and the best method
fig, axes = plt.subplots(3, 1, figsize=(6.5, 18), constrained_layout=True)
for ax, method in zip(axes, ("nearest", "greedy", "alns"), strict=True):
    route, seconds = results[method]
    draw_streets(
        ax,
        graph,
        title=f"{method}: {route.gain / 1000:.2f} km new in {seconds:.2f} s",
    )
    draw_route(ax, graph, route, "#d1495b", width=2.5)
    mark(ax, graph, start, "start")
    mark(ax, graph, stop, "stop", "s")
    attribution(ax)
