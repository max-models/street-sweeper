"""New roads only

Twelve earlier runs from home already cover the usual streets. They are made up for this example, with GPS noise, and matched back to the streets like real recordings. The planner then finds the loop of 6 km that adds the most new streets, and uses the old ones only to get there. The same loop planned without the history repeats what is done. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.matching import match_tracks
from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.plotting import (
    ROUTE_COLOURS,
    attribution,
    draw_route,
    draw_streets,
    draw_track,
    mark,
)
from street_sweeper.synthetic import synthetic_history

graph = sample_streets("munich")
home = graph.nearest_node((700, 600))
tracks = synthetic_history(graph, home, n_runs=12, distance=4000.0, seed=3)
covered = match_tracks(graph, tracks)
route = plan_route(graph, home, home, 6000.0, covered)
blind = plan_route(graph, home, home, 6000.0)

total = graph.length(graph.edges)
print(f"{graph.length(covered) / 1000:.1f} of {total / 1000:.1f} km already run")
print(f"planned with the history: {route.gain:.0f} m new in {route.length:.0f} m")
print(
    f"planned without it: {graph.length(blind.segments - covered):.0f} m new "
    f"in {blind.length:.0f} m"
)

fig, ax = plt.subplots(figsize=(6.5, 6.2), constrained_layout=True)
draw_streets(
    ax, graph, covered, title=f"Twelve runs did {graph.length(covered) / total:.0%}"
)
for track in tracks:
    draw_track(ax, track)
mark(ax, graph, home, "home", "*")
attribution(ax)

fig, ax = plt.subplots(figsize=(6.5, 6.2), constrained_layout=True)
draw_streets(
    ax,
    graph,
    covered,
    title=f"The next run adds {route.gain / 1000:.1f} km",
    labels=("still to run", "already run"),
)
draw_route(ax, graph, route, ROUTE_COLOURS[0], label="planned")
mark(ax, graph, home, "home", "*")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.03), ncols=3, frameon=False)
attribution(ax)
