"""A week of training

Runs need not have the same length. This week has an easy run of 4 km, a tempo run of 6 km and a long run of 10 km, all from the same door in Amsterdam, and all three are planned together so that they share as few streets as possible. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_loops
from street_sweeper.plotting import (
    ROUTE_COLOURS,
    attribution,
    draw_route,
    draw_streets,
    mark,
)

graph = sample_streets("amsterdam")
home = graph.nearest_node((600, 600))
week = {"easy": 4000.0, "tempo": 6000.0, "long": 10_000.0}
runs = plan_loops(graph, home, list(week.values()), rounds=1, iterations=150)

before = 0.0
total = graph.length(graph.edges)
for colour, name, run in zip(ROUTE_COLOURS, week, runs, strict=False):
    share = (before + run.gain) / total
    print(
        f"{name:5s} {run.length / 1000:4.1f} km, {run.gain / 1000:4.1f} km of new "
        f"streets, {share:.0%} of the map done"
    )
    fig, ax = plt.subplots(figsize=(6.5, 6.5), constrained_layout=True)
    draw_streets(
        ax,
        graph,
        title=f"The {name} run: {run.length / 1000:.1f} km, "
        f"{run.gain / 1000:.1f} km of new streets",
    )
    draw_route(ax, graph, run, colour)
    mark(ax, graph, home, "home", "*")
    attribution(ax)
    before += run.gain
