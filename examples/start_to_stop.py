"""Start to stop

Pick a start, a stop and a distance, and the planner finds the route that covers the most street length. The whole network is new here, so the only limit is the distance. The made-up street network has no real location behind it.
"""

import matplotlib.pyplot as plt

from street_sweeper.planner import plan_route
from street_sweeper.plotting import draw_route, draw_streets, mark
from street_sweeper.synthetic import street_network

graph = street_network(n=8, seed=2)
start, stop = (0, 0), (7, 7)

fig, axes = plt.subplots(2, 1, figsize=(6.5, 12), constrained_layout=True)
for ax, budget in zip(axes, (1800.0, 3500.0), strict=True):
    route = plan_route(graph, start, stop, budget)
    draw_streets(
        ax,
        graph,
        title=f"{budget / 1000:.1f} km allowed: {route.length / 1000:.2f} km run, "
        f"{route.gain / 1000:.2f} km of streets",
    )
    draw_route(ax, graph, route, "#d1495b")
    mark(ax, graph, start, "start")
    mark(ax, graph, stop, "stop", "s")
    print(f"budget {budget:.0f} m: route {route.length:.0f} m, new {route.gain:.0f} m")
