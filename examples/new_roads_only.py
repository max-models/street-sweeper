"""New roads only

A run history already covers part of the network. Coverage is found by matching the GPS tracks to the streets. The planner then plans a route from A to B of a given length that adds as many new streets as possible, and may reuse old streets to reach new ones. The made-up street network and runs have no real location behind them.
"""

import matplotlib.pyplot as plt

from street_sweeper.planner import covered_segments, plan_route
from street_sweeper.plotting import draw_route, draw_streets, mark
from street_sweeper.synthetic import street_network, synthetic_history

graph = street_network(n=8, seed=2)
home = (0, 0)
tracks = synthetic_history(graph, home, n_runs=8, steps=14, seed=1)
covered = covered_segments(graph, tracks)
a, b = (0, 0), (7, 4)
budget = 3000.0

direct = plan_route(graph, a, b, graph.distance(a, b), covered, iterations=0)
route = plan_route(graph, a, b, budget, covered)
naive = plan_route(graph, a, b, budget)  # ignores the history
naive_new = graph.length(naive.segments - covered)
print(f"{len(covered)} of {len(graph.edges)} streets already run")
print(f"shortest way A to B: {direct.length:.0f} m, new {direct.gain:.0f} m")
print(f"planned: {route.length:.0f} m, new {route.gain:.0f} m")
print(f"planned without the history: {naive.length:.0f} m, new {naive_new:.0f} m")

fig, axes = plt.subplots(1, 2, figsize=(11, 5.5), constrained_layout=True)
draw_streets(axes[0], graph, covered, title="History: dark streets are done")
for xy in tracks:
    axes[0].plot(xy[:, 0], xy[:, 1], lw=0.8, alpha=0.5, color="C0", zorder=2)
draw_streets(
    axes[1],
    graph,
    covered,
    title=f"Planned: {route.length / 1000:.2f} km, {route.gain / 1000:.2f} km new",
)
draw_route(axes[1], graph, route, "#d1495b")
for ax in axes:
    mark(ax, graph, a, "A")
    mark(ax, graph, b, "B", "s")
