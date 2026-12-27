"""Compare algorithms

The planner has several methods, chosen with the `method` setting. They all plan the same loop of 6 km in Amsterdam: random walks, always running to the nearest new street, adding the street with the best gain per extra metre (greedy), and greedy improved by removing and adding parts again (ruin and recreate, and the default, adaptive large neighbourhood search or ALNS). The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import time

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.plotting import (
    ROUTE_COLOURS,
    attribution,
    draw_route,
    draw_streets,
    mark,
)

graph = sample_streets("amsterdam")
home = graph.nearest_node((600, 600))
budget = 6000.0

results = {}
for method in ("random", "nearest", "greedy", "ruin_recreate", "alns"):
    t0 = time.perf_counter()
    route = plan_route(graph, home, home, budget, method=method, iterations=200)
    results[method] = route
    print(
        f"{method:14s} {route.length:5.0f} m run, {route.gain:5.0f} m new, "
        f"{time.perf_counter() - t0:.2f} s"
    )

fig, ax = plt.subplots(figsize=(6.5, 3.6), constrained_layout=True)
ax.barh(range(len(results)), [r.gain / 1000 for r in results.values()], color="#2e86ab")
ax.axvline(budget / 1000, color="0.4", ls=":")
for row, name in enumerate(results):
    ax.text(0.1, row, name, va="center", color="white", weight="bold")
ax.set_yticks([])
ax.invert_yaxis()
ax.set(xlabel="new streets in a loop of 6 km (km)", title="New streets by method")

for method, colour in zip(("nearest", "greedy", "alns"), ROUTE_COLOURS, strict=False):
    route = results[method]
    fig, ax = plt.subplots(figsize=(6.5, 6.5), constrained_layout=True)
    draw_streets(ax, graph, title=f"{method}: {route.gain / 1000:.2f} km new")
    draw_route(ax, graph, route, colour)
    mark(ax, graph, home, "home", "*")
    attribution(ax)
