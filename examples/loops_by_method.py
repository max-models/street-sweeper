"""Loops by method

The `method` setting also applies to several loops. Three loops of 2.5 km from home on the real street map of central Munich are planned with each method; the bars show how much new street the three cover together. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import METHODS, plan_loops

graph = sample_streets()
home = graph.nearest_node((330, 250))

totals = {}
# a loop on the shortest path runs nothing new, and the exact solver is for small networks
for method in [m for m in METHODS if m not in ("shortest", "exact")]:
    runs = plan_loops(
        graph, home, runs=3, budget=2500.0, rounds=1, iterations=30, method=method
    )
    totals[method] = sum(r.gain for r in runs) / 1000
    print(f"{method:14s} {totals[method]:.2f} km new in three runs")

fig, ax = plt.subplots(figsize=(6, 3.5), constrained_layout=True)
ax.barh(list(totals), list(totals.values()), color="#2e86ab")
ax.invert_yaxis()
ax.set(xlabel="new streets (km)", title="Three loops of 2.5 km")
