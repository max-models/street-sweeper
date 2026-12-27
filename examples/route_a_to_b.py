"""Route from A to B

Pick a start, a stop and a distance, and the planner finds the route with the most new streets. The shortest way across the Maxvorstadt in Munich is 1.6 km. With 3 km or 6 km to spend, the detour goes through one street after the other, and hardly any metre is run twice. The map data is (c) OpenStreetMap contributors, available under the ODbL.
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
start = graph.nearest_node((1150, 1000))
stop = graph.nearest_node((200, 200))
print(f"{len(graph.edges)} street segments, {graph.length(graph.edges) / 1000:.1f} km")
print(f"shortest way: {graph.distance(start, stop):.0f} m")

for km in (3, 6):
    route = plan_route(graph, start, stop, 1000.0 * km)
    print(
        f"{km} km allowed: {route.length:.0f} m run, {route.gain:.0f} m of new streets "
        f"({route.gain / route.length:.0%})"
    )
    fig, ax = plt.subplots(figsize=(6.5, 6.2), constrained_layout=True)
    draw_streets(
        ax,
        graph,
        title=f"{route.length / 1000:.1f} km, {route.gain / 1000:.1f} km of new streets",
    )
    draw_route(ax, graph, route, ROUTE_COLOURS[0])
    mark(ax, graph, start, "start")
    mark(ax, graph, stop, "stop", "s")
    attribution(ax)
