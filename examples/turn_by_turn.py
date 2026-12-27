"""Turn by turn

A plan is only useful on the run. `directions` turns a route into a cue sheet with street names, and `route_to_gpx` writes it for a watch or a phone, with the turns as waypoints. The route leads through the alleys of Venice from the Frari church over the Grand Canal to San Moisè, near San Marco. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import tempfile
from pathlib import Path

import matplotlib.pyplot as plt

from street_sweeper.gpx import route_to_gpx
from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route
from street_sweeper.plotting import (
    ROUTE_COLOURS,
    attribution,
    draw_route,
    draw_streets,
    mark,
)
from street_sweeper.streets import directions
from street_sweeper.tracks import read_tracks

graph = sample_streets("venice")
start = graph.nearest_node((350, 800))
stop = graph.nearest_node((900, 350))
route = plan_route(graph, start, stop, 2000.0, iterations=100)

steps = directions(graph, route.nodes)
print(f"{route.length / 1000:.1f} km with {len(steps)} instructions")
for step in steps[:12]:
    print(f"{step.at / 1000:5.2f} km  {step.text}")
print("  ...")

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "venice.gpx"
    path.write_text(route_to_gpx(graph, route, "Venice", turns=True), encoding="utf-8")
    (track,) = read_tracks(path)
    print(f"{path.name}: {len(track)} points, {track.length() / 1000:.1f} km")

fig, ax = plt.subplots(figsize=(6.5, 6.5), constrained_layout=True)
draw_streets(ax, graph, title=f"{route.gain / 1000:.1f} km of alleys on the way")
draw_route(ax, graph, route, ROUTE_COLOURS[0], arrows=200.0)
turns = [graph.positions[step.node] for step in steps[1:-1]]
ax.plot(*zip(*turns, strict=True), ".", color="black", ms=5, zorder=3, label="a turn")
mark(ax, graph, start, "start")
mark(ax, graph, stop, "stop", "s")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.03), frameon=False)
attribution(ax)
