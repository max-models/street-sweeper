"""Avoid main roads

The `weights` setting changes what a street is worth per metre. Here the secondary and tertiary roads of the real street map of central Munich get a weight of 0.1, so the planner seeks out quiet streets and footpaths first and uses the busy roads only to get around. The route below is planned with and without the weights. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt

from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.plotting import attribution, draw_route, draw_streets, mark

graph = sample_streets()
start = graph.nearest_node((60, 40))
stop = graph.nearest_node((690, 720))
busy = {e for e, kind in graph.kinds.items() if kind in ("secondary", "tertiary")}
weights = graph.weights(secondary=0.1, tertiary=0.1)

for title, w in (("Without weights", None), ("Busy roads weigh 0.1", weights)):
    route = plan_route(graph, start, stop, 4000.0, iterations=60, weights=w)
    on_busy = graph.length(route.segments & busy)
    print(
        f"{title}: {route.length:.0f} m run, {route.gain:.0f} m new, "
        f"{on_busy:.0f} m on busy roads"
    )
    fig, ax = plt.subplots(figsize=(6, 6), constrained_layout=True)
    draw_streets(ax, graph, busy, title=f"{title}: {on_busy:.0f} m on busy roads")
    draw_route(ax, graph, route, "#d1495b", width=2.5)
    mark(ax, graph, start, "start")
    mark(ax, graph, stop, "stop", "s")
    attribution(ax)
