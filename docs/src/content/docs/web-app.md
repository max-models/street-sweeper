---
title: Web app
description: Plan runs on an interactive map in the browser.
---

![Three loops from home in red, blue and orange over the streets already run, in dark grey.](/street-sweeper/web-app-loops.jpg)

*Three loops of 5 km from home. Dark streets are already run. Map data © OpenStreetMap
contributors, ODbL.*

## Start it

```bash
uv sync --extra web
uv run street-sweeper serve
```

Open <http://127.0.0.1:8000>. With `--tracks my_runs/` your runs are loaded from the start,
with `--map home.json` your own map is there too, and `--port` changes the address.

## Plan

Click the map to set your home, or drag the pin, and choose what to plan:

- **Loops** start and end at home, up to seven at once, and share as few streets as possible.
- **A to B** goes from the start to the stop with the most new streets on the way.
- **Every street** plans as many loops as it takes to run everything that is left. It says when
  fewer runs are not possible.

The slider sets the longest distance of a run. **Options** has the algorithm (see
[Algorithms and settings](/street-sweeper/algorithms/)), the search effort, and a switch to
avoid busy roads. Maps with more than 800 segments are searched with less effort, to keep the
waiting short.

![Every street of the West Village in New York in four coloured runs.](/street-sweeper/web-app-everything.jpg)

*Every street of the West Village in four runs of at most 8 km.*

## Go running

Click a run to see it alone. **Directions** lists the turns, and pointing at one shows it on the
map. **GPX** saves the run for a watch or a phone. When you are back, **Mark as run** turns its
streets dark, and the next plan looks elsewhere.

![One run alone on the map, with its directions beside it.](/street-sweeper/web-app-directions.jpg)

*One run with its directions.*

## Your own runs

**Load tracks** takes GPX, TCX and FIT files, several at once. The
[map matcher](/street-sweeper/map-matching/) finds the streets they followed. The files are not
stored: the page remembers only which streets are done, for each map. **Undo** takes back the
last step. **All streets** lists the progress by street name.

![The streets followed by public traces are dark, and a list shows how much of each street is done.](/street-sweeper/web-app-tracks.jpg)

*51 public traces from OpenStreetMap, and the streets they followed.*

## Your own area

**New area** downloads the streets of any place, see [Your area](/street-sweeper/your-area/).

## On a phone

The panel moves below the map.

![The page on a phone: the map above, the settings and the runs below.](/street-sweeper/web-app-phone.jpg)

To open the page on a phone in the same network, start it with `--host 0.0.0.0` and use the
address of your computer. There is no login, so do this only in a network you trust.

## The API

The page uses a small JSON API, described at `/docs` of the running app:

| Request | Answer |
| --- | --- |
| `GET /api/maps` | the maps, and the algorithms on offer |
| `POST /api/maps` | downloads the streets around a point as a new map |
| `GET /api/maps/{id}` | the streets as GeoJSON with `id`, `name`, `kind` and `length` |
| `POST /api/maps/{id}/plan` | routes with coordinates, lengths, street ids, directions and GPX |
| `POST /api/maps/{id}/tracks?name=run.gpx` | the streets that the uploaded file followed |
| `POST /api/maps/{id}/history` | the streets of a few made-up runs, to try things out |

The page itself is plain JavaScript with Leaflet, without a build step. The figures here come
from `scripts/web_screenshots.js`.
