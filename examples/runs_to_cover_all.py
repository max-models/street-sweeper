"""Runs to cover everything

Plan three loops of 3 km from home, run them, and plan again on what is left, until every street has been run. The plot shows the share of the network covered after each week. The made-up street network has no real location behind it.
"""

import matplotlib.pyplot as plt

from street_sweeper.planner import plan_loops
from street_sweeper.plotting import draw_route, draw_streets, mark
from street_sweeper.synthetic import street_network

graph = street_network(n=8, seed=2)
home = (0, 0)
total = graph.length(graph.edges)
covered: set = set()
weeks = []
share = [0.0]
while len(covered) < len(graph.edges) and len(weeks) < 8:
    runs = plan_loops(graph, home, 3, 3000.0, covered, rounds=1, iterations=60)
    if not any(r.gain for r in runs):
        break
    weeks.append(runs)
    covered |= set().union(*(r.segments for r in runs))
    share.append(100 * graph.length(covered & set(graph.edges)) / total)
    print(f"after week {len(weeks)}: {share[-1]:.0f}% of the streets run")

fig, axes = plt.subplots(3, 1, figsize=(6.5, 18), constrained_layout=True)
axes[0].plot(range(len(share)), share, "o-")
axes[0].set(xlabel="weeks", ylabel="streets run (%)", title="Progress, 3 runs a week")
seen: set = set()
for ax, k in zip(axes[1:], (0, len(weeks) - 1), strict=True):
    runs = weeks[k]
    draw_streets(
        ax,
        graph,
        set().union(*(r.segments for w in weeks[:k] for r in w)),
        title=f"Week {k + 1}",
    )
    for run, colour in zip(runs, ("#d1495b", "#2e86ab", "#edae49"), strict=True):
        draw_route(ax, graph, run, colour)
    mark(ax, graph, home, "home", "*")
