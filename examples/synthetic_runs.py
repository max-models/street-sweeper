"""Synthetic GPS runs.

Eight made-up runs from a home corner on a square street grid, with GPS noise. The data is
synthetic: no real location or Strava data is used. The finished figure appears below the
complete Python source in the documentation.
"""

import matplotlib.pyplot as plt

from street_sweeper.synthetic import node_xy, synthetic_runs

edges, tracks = synthetic_runs(n_runs=8, seed=3)

fig, ax = plt.subplots(figsize=(6, 6))
for a, b in edges:
    (x0, y0), (x1, y1) = node_xy(a), node_xy(b)
    ax.plot([x0, x1], [y0, y1], color="0.8", lw=3, zorder=1)
for xy in tracks:
    ax.plot(xy[:, 0], xy[:, 1], lw=1, alpha=0.7, zorder=2)
ax.plot(0, 0, "k*", ms=14, zorder=3, label="home")
ax.set(xlabel="x (m)", ylabel="y (m)", title="Synthetic runs on a street grid")
ax.set_aspect("equal")
ax.legend()
