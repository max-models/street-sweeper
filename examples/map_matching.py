"""Map matching

GPS tracks are matched to the streets of a real map of central Munich. The runs are planned on the map, so the streets each one follows are known, and noisy GPS fixes are made from them. Nearest-point matching marks a street as run when fixes lie near it, and also marks the parallel and side streets. The hidden Markov model joins the fixes by routes on the network and finds the streets the run really followed. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt
import numpy as np

from street_sweeper.matching import Matcher
from street_sweeper.osm import sample_streets
from street_sweeper.planner import covered_segments, plan_loops
from street_sweeper.plotting import attribution, draw_streets
from street_sweeper.synthetic import track_along

graph = sample_streets()
home = graph.nodes[len(graph.nodes) // 2]
runs = plan_loops(
    graph, home, 3, 4000.0, set(), rounds=1, iterations=30, method="greedy"
)
matcher = Matcher(graph)


def points(route):
    """Return the points of a route along the curves of its streets."""
    return np.vstack(
        [
            graph.curve(a, b)[:-1]
            for a, b in zip(route.nodes[:-1], route.nodes[1:], strict=True)
        ]
    )


def scores(found, truth):
    """Return the share of found streets that are right and the share of true ones found."""
    hit = graph.length(found & truth)
    return hit / graph.length(found), hit / graph.length(truth)


print("noise (m)   method     precision  recall")
for noise in (5.0, 10.0, 15.0):
    rng = np.random.default_rng(1)
    results = {"nearest": [], "hmm": []}
    for route in runs:
        track = track_along(points(route), 5.0, noise, rng)
        results["nearest"].append(
            scores(covered_segments(graph, [track]), route.segments)
        )
        results["hmm"].append(scores(matcher.covered([track]), route.segments))
    for method, values in results.items():
        precision, recall = np.mean(values, axis=0)
        print(f"{noise:9.0f}   {method:8s}   {precision:8.2f}  {recall:6.2f}")

route = runs[0]
track = track_along(points(route), 5.0, 12.0, np.random.default_rng(2))
found = {
    "nearest": covered_segments(graph, [track]),
    "hmm": matcher.covered([track]),
}
titles = {"nearest": "Nearest point", "hmm": "Hidden Markov model"}
fig, axes = plt.subplots(2, 1, figsize=(6.5, 12), constrained_layout=True)
for ax, method in zip(axes, found, strict=True):
    precision, recall = scores(found[method], route.segments)
    draw_streets(
        ax,
        graph,
        found[method] & route.segments,
        title=f"{titles[method]}: precision {precision:.2f}, recall {recall:.2f}",
    )
    for a, b in found[method] - route.segments:
        (x0, y0), (x1, y1) = graph.positions[a], graph.positions[b]
        ax.plot(
            [x0, x1], [y0, y1], color="#d1495b", lw=3, zorder=2, solid_capstyle="round"
        )
    ax.plot(track[:, 0], track[:, 1], ".", ms=2, color="C0", zorder=3)
    ax.set_xlabel(
        "x (m): dark streets are right, red ones are wrong, dots are GPS fixes"
    )
for ax in axes:
    attribution(ax)
plt.show()
