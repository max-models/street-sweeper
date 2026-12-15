"""Distance versus coverage

How much new street does each extra kilometre buy? The same loop from home is planned for a range of distances, on a fresh network and on one where eight earlier runs already cover half the streets. With a history the gain per kilometre drops, because the new streets lie farther from home. The made-up street network and runs have no real location behind them.
"""

import matplotlib.pyplot as plt

from street_sweeper.planner import covered_segments, plan_route
from street_sweeper.plotting import draw_route, draw_streets, mark
from street_sweeper.synthetic import street_network, synthetic_history

graph = street_network(n=8, seed=2)
home = (0, 0)
covered = covered_segments(graph, synthetic_history(graph, home, seed=1))
budgets = [1000.0 * k for k in range(1, 11)]
fresh = [plan_route(graph, home, home, b, iterations=60) for b in budgets]
later = [plan_route(graph, home, home, b, covered, iterations=60) for b in budgets]

fig, (ax, ax2) = plt.subplots(2, 1, figsize=(6.5, 12), constrained_layout=True)
km = [b / 1000 for b in budgets]
ax.plot(km, [r.gain / 1000 for r in fresh], "o-", label="nothing run yet")
ax.plot(km, [r.gain / 1000 for r in later], "s-", label="after 8 runs")
ax.plot([0, 10], [0, 10], "k:", label="no repeated street")
ax.set(xlabel="distance of the loop (km)", ylabel="new streets (km)")
ax.set_title("New street per loop")
ax.legend()
for b, f, g in zip(budgets, fresh, later, strict=True):
    print(
        f"{b:.0f} m: new {f.gain:.0f} m on a fresh network, {g.gain:.0f} m after 8 runs"
    )

draw_streets(ax2, graph, covered, title="The 6 km loop after 8 runs")
draw_route(ax2, graph, later[5], "#d1495b")
mark(ax2, graph, home, "home", "*")
