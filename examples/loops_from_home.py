"""Loops from home

Three loops that start and end at home, 5 km each, planned together: every run looks for streets that the others leave out. The map is the Eixample of Barcelona, with its long straight blocks. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_loops
from street_sweeper.plotting import attribution, draw_routes, draw_streets, mark

graph = sample_streets("barcelona")
home = graph.nearest_node((700, 700))
runs = plan_loops(graph, home, [5000.0] * 3, iterations=150)

total = graph.length(graph.edges)
new = sum(run.gain for run in runs)
for k, run in enumerate(runs, start=1):
    print(f"run {k}: {run.length:.0f} m, {run.gain:.0f} m of new streets")
print(f"together: {new / 1000:.1f} of {total / 1000:.1f} km ({new / total:.0%})")

fig, ax = plt.subplots(figsize=(6.5, 7), constrained_layout=True)
draw_streets(ax, graph, title=f"Three runs cover {new / total:.0%} of the streets")
draw_routes(ax, graph, runs)
mark(ax, graph, home, "home", "*")
attribution(ax)
