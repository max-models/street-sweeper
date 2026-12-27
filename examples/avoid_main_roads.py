"""Avoid main roads

The `weights` setting changes what a street is worth per metre. With a weight of 0.1 for primary, secondary and tertiary roads, the planner looks for quiet streets first and uses the busy ones only to get around. The loop of 5 km in Munich is planned with and without the weights. The map data is (c) OpenStreetMap contributors, available under the ODbL.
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

graph = sample_streets("munich")
home = graph.nearest_node((700, 600))
kinds = ("primary", "secondary", "tertiary")
busy = {e for e, kind in graph.kinds.items() if kind in kinds}
weights = graph.weights(**dict.fromkeys(kinds, 0.1))

for title, w in (
    ("All streets count the same", None),
    ("Quiet streets first", weights),
):
    route = plan_route(graph, home, home, 5000.0, weights=w)
    on_busy = sum(
        graph.length([e])
        for a, b in zip(route.nodes[:-1], route.nodes[1:], strict=True)
        if (e := (a, b) if (a, b) in busy else (b, a)) in busy
    )
    print(
        f"{title}: {route.length:.0f} m, {route.gain:.0f} m new, "
        f"{on_busy:.0f} m on busy roads"
    )
    fig, ax = plt.subplots(figsize=(6.5, 6.2), constrained_layout=True)
    draw_streets(
        ax,
        graph,
        busy,
        title=f"{title}: {on_busy / 1000:.1f} km on busy roads",
        labels=("quiet", "busy"),
    )
    draw_route(ax, graph, route, ROUTE_COLOURS[0])
    mark(ax, graph, home, "home", "*")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.03), ncols=2, frameon=False)
    attribution(ax)
