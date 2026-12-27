---
title: Your area
description: Download the streets of any place from OpenStreetMap and plan on them.
---

Five maps come with the package: `munich`, `barcelona`, `venice`, `manhattan` and
`amsterdam`, each a bit more than a square kilometre. Any other place takes one step.

## On the map

In the [web app](/street-sweeper/web-app/), press **New area**, move the map until your
neighbourhood is in the frame, choose the size and press **Download streets**. The area is
kept in `~/.street-sweeper/maps` and is there again the next time.

## Command line

```bash
uv run street-sweeper fetch home.json --around 48.150 11.569 --radius 800
uv run street-sweeper plan --map home.json --distance 5
```

`--box SOUTH WEST NORTH EAST` takes the corners instead. `--footpaths` counts paths and steps
as streets, for a park or an old town without cars. An area can be up to 25 km² large;
planning is quickest on a few square kilometres.

## In Python

```python
from street_sweeper.osm import bbox_around, fetch_streets, load_streets

path = fetch_streets(bbox_around(48.150, 11.569, 800), "home.json", title="Home")
graph = load_streets(path)
```

## What counts as a street

| Streets | Counted |
| --- | --- |
| Residential, living and pedestrian streets, and roads up to `primary` | yes |
| Footpaths, steps, tracks and cycleways | with `footpaths` |
| Motorways, road tunnels, private driveways, parking aisles | no |
| Dead ends shorter than 20 m | no (`min_stub`) |
| Parts that are not connected to the rest inside the area | no |

A street that crosses the edge of the area ends at the last junction or bend inside it.

The data comes from the public Overpass servers, which are sometimes busy: the download then
tries the next server, three rounds in all, and says so. If none answers, try again later. Map data © OpenStreetMap contributors, available
under the [Open Database License](https://www.openstreetmap.org/copyright): keep that line on
maps you publish.
