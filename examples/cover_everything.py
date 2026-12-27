"""Cover every street

How many runs does it take to run every street of a neighbourhood, and can anybody do it in fewer? `cover_everything` makes one tour of all streets and cuts it into loops from home. Its lower bound is the length of the streets plus the shortest detours that no tour can avoid: in the West Village of New York, four runs of 8 km are enough, and three are proven to be too few. Always planning the run with the most new streets does better at first, but leaves scraps all over the map and needs a fifth run. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.plotting import (
    ROUTE_COLOURS,
    attribution,
    draw_route,
    draw_streets,
    mark,
)
from street_sweeper.postman import cover_everything

graph = sample_streets("manhattan")
home = graph.nearest_node((700, 700))
total = graph.length(graph.edges)
budget = 8000.0

cover = cover_everything(graph, home, budget)
print(
    f"{total / 1000:.1f} km of streets in {len(cover.routes)} runs with "
    f"{cover.length / 1000:.1f} km; at least {cover.bound} runs are needed"
)

# the other way: always plan the run with the most new streets
covered: set = set()
greedy = []
while len(covered) < len(graph.edges) and len(greedy) < 15:
    run = plan_route(graph, home, home, budget, covered, iterations=100)
    greedy.append(run)
    covered |= run.segments
print(
    f"best next run, again and again: {len(greedy)} runs with "
    f"{sum(r.length for r in greedy) / 1000:.1f} km"
)

fig, ax = plt.subplots(figsize=(6.5, 4.5), constrained_layout=True)
for runs, label, style in (
    (cover.routes, "all runs planned at once", "o-"),
    (greedy, "best next run, again and again", "s--"),
):
    km, share = [0.0], [0.0]
    for run in runs:
        km.append(km[-1] + run.length / 1000)
        share.append(share[-1] + 100 * run.gain / total)
    ax.plot(km, share, style, label=label)
ax.set(
    xlabel="distance run (km)",
    ylabel="streets done (%)",
    title="The last streets are the expensive ones",
)
ax.legend(loc="lower right")

done: set = set()
for k, run in enumerate(cover.routes, start=1):
    fig, ax = plt.subplots(figsize=(6.5, 6.5), constrained_layout=True)
    title = f"Run {k} of {len(cover.routes)}: {run.length / 1000:.1f} km"
    draw_streets(ax, graph, done, title=title)
    draw_route(ax, graph, run, ROUTE_COLOURS[k - 1])
    mark(ax, graph, home, "home", "*")
    attribution(ax)
    done |= run.segments
