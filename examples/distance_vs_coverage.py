"""Distance versus coverage

How much new street does each extra kilometre buy? The loop from home in Munich is planned for distances from 2 to 20 km, on a map where nothing is run yet and on one where twelve earlier runs did the streets near home. At first nearly every metre is new, and even 20 km still finds 17 km of new streets. After the twelve runs, a loop of 16 km already takes in almost all that is left. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.matching import match_tracks
from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.synthetic import synthetic_history

graph = sample_streets("munich")
home = graph.nearest_node((700, 600))
covered = match_tracks(graph, synthetic_history(graph, home, n_runs=12, seed=3))
distances = range(2, 21, 2)


def gains(done) -> list[float]:
    """Return the new streets in km of the best loop for every distance."""
    return [
        plan_route(graph, home, home, 1000.0 * km, done, iterations=50).gain / 1000
        for km in distances
    ]


fresh, later = gains(set()), gains(covered)
for km, a, b in zip(distances, fresh, later, strict=True):
    print(f"{km:2d} km: {a:4.1f} km new at first, {b:4.1f} km after twelve runs")

fig, ax = plt.subplots(figsize=(6.5, 4.5), constrained_layout=True)
ax.plot(distances, fresh, "o-", label="nothing run yet")
ax.plot(distances, later, "s-", label="after twelve runs")
ax.plot([0, 20], [0, 20], "k:", label="every metre is new")
ax.set(xlabel="distance of the loop (km)", ylabel="new streets (km)")
ax.set_title("New streets per loop")
ax.legend()
