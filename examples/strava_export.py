"""From a Strava export

Strava sends you all your activities as one zip archive. `read_tracks` opens it, keeps the runs, and the map matcher finds the streets they followed; from there the planner knows what is new. The archive in this example is made up and written on the spot, with ten runs and a bicycle ride that does not count. Use the path of your own archive instead. The map data is (c) OpenStreetMap contributors, available under the ODbL.
"""

import gzip
import tempfile
import zipfile
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from street_sweeper.gpx import track_to_gpx
from street_sweeper.matching import match_tracks
from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_loops
from street_sweeper.plotting import attribution, draw_routes, draw_streets, mark
from street_sweeper.streets import street_progress
from street_sweeper.synthetic import synthetic_history
from street_sweeper.tracks import Track, read_tracks, split_tracks

graph = sample_streets("amsterdam")
home = graph.nearest_node((600, 600))


def write_export(path: Path) -> None:
    """Write an archive like the one Strava sends, with made-up activities."""
    table = ["Activity ID,Activity Type,Filename"]
    made_up = synthetic_history(graph, home, n_runs=11, distance=5000.0, seed=4)
    with zipfile.ZipFile(path, "w") as archive:
        for k, xy in enumerate(made_up):
            lat, lon = graph.projection.inverse(xy).T
            track = Track(lat, lon, 1.8e9 + 86_400 * k + 3.6 * np.arange(len(lat)))
            name = f"activities/{k}.gpx.gz"
            archive.writestr(name, gzip.compress(track_to_gpx(track).encode()))
            table.append(f"{k},{'Ride' if k == 10 else 'Run'},{name}")
        archive.writestr("activities.csv", "\n".join(table))


with tempfile.TemporaryDirectory() as folder:
    export = Path(folder) / "export.zip"
    write_export(export)
    tracks = split_tracks(read_tracks(export))

covered = match_tracks(graph, [t.to_xy(graph.projection) for t in tracks])
total = graph.length(graph.edges)
streets = street_progress(graph, covered)
print(f"{len(tracks)} runs, {sum(t.length() for t in tracks) / 1000:.0f} km")
print(
    f"{graph.length(covered) / total:.0%} of the map and "
    f"{sum(s.done for s in streets)} of {len(streets)} streets done"
)

runs = plan_loops(graph, home, [6000.0] * 2, covered, iterations=100)
after = (graph.length(covered) + sum(r.gain for r in runs)) / total
print(f"two more runs of 6 km: {after:.0%}")

fig, ax = plt.subplots(figsize=(6.5, 7), constrained_layout=True)
draw_streets(ax, graph, covered, title=f"Two more runs, and {after:.0%} are done")
draw_routes(ax, graph, runs)
mark(ax, graph, home, "home", "*")
attribution(ax)
