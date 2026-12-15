"""Real map route

The same start-to-stop planning as in the synthetic example, on real streets: about 0.6 square kilometres of central Munich from OpenStreetMap, with the footpaths of a university campus and dual carriageways. The planner covers as much street length as it can between the two points. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.plotting import attribution, draw_route, draw_streets, mark

graph = sample_streets()
start = graph.nearest_node((60, 40))
stop = graph.nearest_node((690, 720))
print(f"{len(graph.edges)} street segments, {graph.length(graph.edges) / 1000:.1f} km")

fig, axes = plt.subplots(2, 1, figsize=(6.5, 12), constrained_layout=True)
for ax, budget in zip(axes, (2500.0, 5000.0), strict=True):
    route = plan_route(graph, start, stop, budget, iterations=60)
    draw_streets(
        ax,
        graph,
        title=f"{budget / 1000:.1f} km allowed: {route.gain / 1000:.2f} km of new streets",
    )
    draw_route(ax, graph, route, "#d1495b", width=2.5)
    mark(ax, graph, start, "start")
    mark(ax, graph, stop, "stop", "s")
    attribution(ax)
    print(f"budget {budget:.0f} m: route {route.length:.0f} m, new {route.gain:.0f} m")
