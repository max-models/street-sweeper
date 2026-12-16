"""Compare algorithms

The planner has several methods, chosen with the `method` setting. They plan the same 4 km route on the real street map of central Munich: the shortest path as a baseline, random walks, always running to the nearest unrun street, greedy insertion of the best street per extra metre, greedy insertion improved by ruin and recreate, and adaptive large neighbourhood search (ALNS). The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import time

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import METHODS, plan_route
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

fig, ax = plt.subplots(figsize=(6, 3.5), constrained_layout=True)
ax.barh(list(METHODS), [r.gain / 1000 for r, _ in results.values()], color="#2e86ab")
ax.invert_yaxis()
ax.set(xlabel="new streets (km)", title="New street length of a 4 km route")

for method, (route, seconds) in results.items():
    fig, ax = plt.subplots(figsize=(6, 6), constrained_layout=True)
    draw_streets(
        ax,
        graph,
        title=f"{method}: {route.gain / 1000:.2f} km new in {seconds:.2f} s",
    )
    draw_route(ax, graph, route, "#d1495b", width=2.5)
    mark(ax, graph, start, "start")
    mark(ax, graph, stop, "stop", "s")
    attribution(ax)
