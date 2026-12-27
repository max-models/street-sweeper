"""Five cities

The same plan, a loop of 8 km with as many new streets as possible, in five very different street networks that come with the package: a planned grid in Barcelona and Manhattan, canals in Amsterdam, a university quarter in Munich and the alleys of Venice. A grid lets a run go on without repeating anything; dead ends at the water have to be run twice. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import matplotlib.pyplot as plt
import numpy as np

from street_sweeper.osm import SAMPLES, sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.plotting import (
    ROUTE_COLOURS,
    attribution,
    draw_route,
    draw_streets,
    mark,
)

print("city         streets  segments   run    new")
for name, colour in zip(SAMPLES, ROUTE_COLOURS, strict=False):
    graph = sample_streets(name)
    middle = np.mean([graph.positions[n] for n in graph.nodes], axis=0)
    home = graph.nearest_node(middle)
    route = plan_route(graph, home, home, 8000.0, iterations=60)
    print(
        f"{name:11s} {graph.length(graph.edges) / 1000:5.1f} km  {len(graph.edges):8d} "
        f"{route.length / 1000:4.1f} km {route.gain / 1000:4.1f} km"
    )
    fig, ax = plt.subplots(figsize=(6.5, 6.5), constrained_layout=True)
    draw_streets(
        ax,
        graph,
        title=f"{name.capitalize()}: {route.gain / 1000:.1f} km new "
        f"in {route.length / 1000:.1f} km",
    )
    draw_route(ax, graph, route, colour)
    mark(ax, graph, home, "home", "*")
    attribution(ax)
