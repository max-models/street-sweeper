"""Map matching

A GPS track is a line of noisy points beside the street. Marking every street near a point also marks parallel and side streets that were only passed. The hidden Markov model looks for the way through the network that explains the whole track. Here the runs are planned on the map, so the true streets are known, and noise is added to them. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt
import numpy as np

from street_sweeper.matching import Matcher
from street_sweeper.osm import sample_streets
from street_sweeper.planner import covered_segments, plan_loops
from street_sweeper.plotting import attribution, draw_streets
from street_sweeper.synthetic import track_along

graph = sample_streets("munich")
home = graph.nearest_node((700, 600))
runs = plan_loops(graph, home, [4000.0] * 3, rounds=1, iterations=30)
matcher = Matcher(graph)
methods = {
    "nearest point": lambda track: covered_segments(graph, [track]),
    "hidden Markov model": lambda track: matcher.covered([track]),
}


def scores(found, truth):
    """Return the share of found streets that are right and the share of true ones found."""
    hit = graph.length(found & truth)
    return hit / graph.length(found), hit / graph.length(truth)


noises = (3.0, 6.0, 9.0, 12.0, 15.0)
right = {method: [] for method in methods}
print("noise  method               right  found")
for noise in noises:
    rng = np.random.default_rng(1)
    tracks = [track_along(graph.walk(r.nodes), 5.0, noise, rng) for r in runs]
    for method, match in methods.items():
        pairs = [
            scores(match(track), run.segments)
            for track, run in zip(tracks, runs, strict=True)
        ]
        precision, recall = np.mean(pairs, axis=0)
        right[method].append(100 * precision)
        print(f"{noise:3.0f} m  {method:20s} {precision:4.0%}  {recall:5.0%}")

fig, ax = plt.subplots(figsize=(6.5, 4.2), constrained_layout=True)
for (method, values), style in zip(right.items(), ("s--", "o-"), strict=True):
    ax.plot(noises, values, style, label=method)
ax.set(
    xlabel="GPS noise (m)",
    ylabel="streets marked that were run (%)",
    title="How many of the marked streets are right",
    ylim=(80, 101),
)
ax.legend(loc="lower left")

run = runs[0]
track = track_along(graph.walk(run.nodes), 5.0, 9.0, np.random.default_rng(2))
for method, match in methods.items():
    found = match(track)
    wrong = found - run.segments
    fig, ax = plt.subplots(figsize=(6.5, 6.5), constrained_layout=True)
    draw_streets(
        ax,
        graph,
        found & run.segments,
        title=f"With the {method}, {graph.length(wrong):.0f} m are wrong",
        labels=("", "marked, and run"),
    )
    for k, edge in enumerate(sorted(wrong)):
        label = "marked, but not run" if k == 0 else None
        ax.plot(*graph.curve(*edge).T, color="#d1495b", lw=3.5, zorder=2, label=label)
    ax.plot(*track.T, ".", ms=2, color="#2e86ab", zorder=3, label="GPS")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.03), ncols=3, frameon=False)
    attribution(ax)
