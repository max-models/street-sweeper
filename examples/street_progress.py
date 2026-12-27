"""Streets by name

Which streets are done? `street_progress` adds up the segments of each named street and counts it as done when at least 90% of it is run. The runs are made up and start in the Eixample of Barcelona. The next plan then goes for the street that is closest to being finished. The map data is (c) OpenStreetMap contributors, available under the ODbL.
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
    mark,
)
from street_sweeper.streets import street_progress
from street_sweeper.synthetic import synthetic_history

graph = sample_streets("barcelona")
home = graph.nearest_node((700, 700))
covered = match_tracks(graph, synthetic_history(graph, home, n_runs=8, seed=1))
streets = [s for s in street_progress(graph, covered) if s.name and s.length > 500]
streets.sort(key=lambda s: -s.share)
print(f"{sum(s.done for s in streets)} of {len(streets)} streets done")

shown = [s for s in streets if s.run][:16]
fig, ax = plt.subplots(figsize=(6.5, 6), constrained_layout=True)
rows = range(len(shown))
ax.barh(rows, [s.length / 1000 for s in shown], color="#c9ced6", label="still to run")
ax.barh(rows, [s.run / 1000 for s in shown], color="#2e86ab", label="run")
for row, s in zip(rows, shown, strict=True):
    ax.text(s.length / 1000 + 0.04, row, s.name, va="center")
ax.set_yticks([])
ax.invert_yaxis()
ax.set(xlabel="length (km)", title="Progress by street", xlim=(0, 3.8))
ax.legend(loc="lower right")

# finish the street with the least left: only its open segments earn anything
goal = min((s for s in streets if s.run and not s.done), key=lambda s: s.length - s.run)
open_ = {e for e in graph.edges if graph.names.get(e) == goal.name} - covered
route = plan_route(
    graph,
    home,
    home,
    5000.0,
    covered,
    weights={e: 1.0 if e in open_ else 0.05 for e in graph.edges},
)
after = {s.name: s for s in street_progress(graph, covered | route.segments)}
print(
    f"{goal.name}: {goal.share:.0%} before and {after[goal.name].share:.0%} after "
    f"a run of {route.length / 1000:.1f} km"
)

fig, ax = plt.subplots(figsize=(6.5, 7), constrained_layout=True)
draw_streets(
    ax,
    graph,
    covered,
    title=f"The run that finishes {goal.name}",
    labels=("still to run", "already run"),
)
draw_route(ax, graph, route, ROUTE_COLOURS[0], label="planned")
mark(ax, graph, home, "home", "*")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.03), ncols=3, frameon=False)
attribution(ax)
