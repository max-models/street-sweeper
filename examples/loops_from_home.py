"""Loops from home

Three loops that start and end at home, planned together so that the second run avoids the streets of the first and the three cover as many different streets as possible within 2.5 km each, on the real street map of central Munich. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_loops
from street_sweeper.plotting import (
    ROUTE_COLOURS,
    attribution,
    draw_route,
    draw_streets,
    mark,
)

graph = sample_streets()
home = graph.nearest_node((330, 250))
runs = plan_loops(graph, home, runs=3, budget=2500.0, rounds=1, iterations=40)

union = frozenset().union(*(r.segments for r in runs))
for k, run in enumerate(runs, start=1):
    print(f"run {k}: {run.length:.0f} m, new streets {run.gain:.0f} m")
print(f"together: {graph.length(union):.0f} m of {graph.length(graph.edges):.0f} m")

fig, ax = plt.subplots(figsize=(7.5, 7.5), constrained_layout=True)
draw_streets(ax, graph, title=f"Three runs cover {graph.length(union) / 1000:.1f} km")
for k, run in enumerate(runs, start=1):
    draw_route(
        ax,
        graph,
        run,
        ROUTE_COLOURS[k - 1],
        width=7 - 2 * k,
        label=f"run {k}: {run.length / 1000:.1f} km",
    )
mark(ax, graph, home, "home", "*")
ax.legend(loc="upper left")
attribution(ax)
