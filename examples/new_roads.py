"""New roads only

A history of earlier runs covers part of the map: random runs from home with GPS noise, made up for the example, and matched back to the streets with the map matcher. The planner then plans a route from A to B that adds as many new streets as it can, and may reuse old streets to reach them. Without the history the same distance would run mostly streets that are done. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.matching import Matcher
from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.plotting import attribution, draw_route, draw_streets, mark
from street_sweeper.synthetic import synthetic_history

graph = sample_streets()
home = graph.nearest_node((330, 250))
a, b = graph.nearest_node((60, 40)), graph.nearest_node((690, 720))
tracks = synthetic_history(graph, home, n_runs=8, steps=120, seed=3)
covered = Matcher(graph).covered(tracks)
route = plan_route(graph, a, b, 4000.0, covered, iterations=60)
blind = plan_route(graph, a, b, 4000.0, iterations=60)
print(
    f"{graph.length(covered) / 1000:.1f} of {graph.length(graph.edges) / 1000:.1f} km already run"
)
print(f"planned: {route.length:.0f} m, new {route.gain:.0f} m")
print(
    f"planned without the history: {blind.length:.0f} m, "
    f"new {graph.length(blind.segments - covered):.0f} m"
)

fig, axes = plt.subplots(2, 1, figsize=(6.5, 12), constrained_layout=True)
draw_streets(axes[0], graph, covered, title="History: dark streets are done")
for xy in tracks:
    axes[0].plot(xy[:, 0], xy[:, 1], lw=0.6, alpha=0.5, color="C0", zorder=2)
draw_streets(
    axes[1],
    graph,
    covered,
    title=f"Planned: {route.length / 1000:.1f} km, {route.gain / 1000:.2f} km new",
)
draw_route(axes[1], graph, route, "#d1495b", width=2.5)
for ax in axes:
    mark(ax, graph, a, "A")
    mark(ax, graph, b, "B", "s")
    mark(ax, graph, home, "home", "*")
    attribution(ax)
