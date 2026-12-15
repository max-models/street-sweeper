"""Three runs from home

Three loops that start and end at home. They are planned together, so the second run avoids the streets of the first and the three cover as many different streets as possible within 2 km each. The made-up street network has no real location behind it.
"""

import matplotlib.pyplot as plt

from street_sweeper.planner import plan_loops
from street_sweeper.plotting import ROUTE_COLOURS, draw_route, draw_streets, mark
from street_sweeper.synthetic import street_network

graph = street_network(n=8, seed=2)
home = (0, 0)
runs = plan_loops(graph, home, runs=3, budget=2000.0)

union = frozenset().union(*(r.segments for r in runs))
total = graph.length(union)
for k, run in enumerate(runs, start=1):
    print(f"run {k}: {run.length:.0f} m, new streets {run.gain:.0f} m")
assert abs(sum(r.gain for r in runs) - total) < 1e-6
print(f"together: {total:.0f} m of {graph.length(graph.edges):.0f} m")

fig, axes = plt.subplots(4, 1, figsize=(6.5, 24), constrained_layout=True)
draw_streets(axes[0], graph, union, title=f"All three: {total / 1000:.1f} km covered")
for k, (ax, run) in enumerate(zip(axes[1:], runs, strict=True), start=1):
    draw_streets(axes[0], graph, union)
    draw_streets(ax, graph, title=f"Run {k}: {run.length / 1000:.2f} km")
    draw_route(ax, graph, run, ROUTE_COLOURS[k - 1])
    draw_route(axes[0], graph, run, ROUTE_COLOURS[k - 1], width=7 - 2 * k)
    mark(ax, graph, home, "home", "*")
mark(axes[0], graph, home, "home", "*")
