---
title: Quickstart
description: Plan your first run on the map, from the command line or in Python.
---

First [install](/street-sweeper/getting-started/installation/) street-sweeper. There are three
ways to use it, and they give the same plans.

## On the map

```bash
uv run street-sweeper serve
```

Open <http://127.0.0.1:8000>, click your start and press **Plan**. Each run has a button for
its GPX file. More in [Web app](/street-sweeper/web-app/).

## Command line

Three loops of 5 km from a corner in Munich, written as GPX files into `routes/`:

```bash
uv run street-sweeper plan --map munich --home 48.150 11.569 --distance 5 --runs 3 -o routes
```

With the runs you have done, the plan goes for the streets that are left:

```bash
uv run street-sweeper plan --map munich --home 48.150 11.569 --distance 5 --tracks my_runs/
```

| Option | Effect |
| --- | --- |
| `--distance 4 6 10` | several distances: one loop for each |
| `--stop LAT LON` | one run that ends somewhere else |
| `--everything` | as many loops as it takes to run every street |
| `--tracks PATH` | a track file, a folder of them, or a Strava archive |
| `--avoid-busy` | prefer quiet streets |
| `--directions` | print the turns with street names |

`street-sweeper progress my_runs/ --map munich` lists how much of each street is done. For a
map of your own area, see [Your area](/street-sweeper/your-area/).

## In Python

```python
from street_sweeper.gpx import route_to_gpx
from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_loops

graph = sample_streets("munich")
home = graph.nearest_node((700, 600))  # metres from the lower left corner
for k, run in enumerate(plan_loops(graph, home, [5000.0, 5000.0]), start=1):
    print(f"{run.length:.0f} m, {run.gain:.0f} m of new streets")
    with open(f"run-{k}.gpx", "w", encoding="utf-8") as file:
        file.write(route_to_gpx(graph, run))
```

The [first plan](/street-sweeper/examples/first-plan/) notebook goes on from here, and the
[examples](/street-sweeper/examples/) answer one question each.
