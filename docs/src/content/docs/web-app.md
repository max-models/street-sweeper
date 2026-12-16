---
title: Web app
description: An interactive map that plans routes with street-sweeper.
---

The web app plans routes on a map. Click where to start and stop, choose a distance, and
it shows the route with the most new street length, which you can download as a GPX file
for a watch or a phone.

![The web app: a route in red from A to B over streets that are already run, in grey.](/street-sweeper/web-app.jpg)

*The page after planning a route from A to B. Streets already run are dark grey, the new
streets of the route have a wide red highlight. Map data © OpenStreetMap contributors, ODbL.*

## Start it

```bash
uv sync --extra web
uv run street-sweeper serve
```

Open <http://127.0.0.1:8000>. Use `--host` and `--port` to change the address. The app
plans on the bundled sample of central Munich; the planner runs on the server and the
page only draws.

## Use it

- **A to B** plans one route from the start to the stop. **Loops from home** plans up to
  five loops that start and end at the start and together cover the most new streets.
- Click the map to place the start, then the stop; drag a pin to move it. The streets that are new on a route get a wide highlight, and the streets you mark as run are remembered in the browser (with an undo). The distance slider sets the length of
  each route.
- **Options** choose the algorithm (see [Algorithms and settings](/street-sweeper/algorithms/)),
  the search effort and whether to avoid busy roads, which lowers the prize of primary,
  secondary and tertiary roads.
- **Load tracks** reads GPX or FIT files of your own runs (several at once). The server
  matches them to the streets with the [map matcher](/street-sweeper/map-matching/) and
  answers with street ids; the files are not stored, and the page keeps only the ids in your
  browser. Files that cannot be read are named in the message and skipped, and **Undo**
  takes back a load.
- Streets already run are drawn dark. **Mark as run** adds a planned route to them, so the
  next plan looks for other streets. **Add example history** fills the map with made-up
  runs to try it out.

## Your own runs

Load your GPX or FIT files and the streets they follow turn dark, with the coverage bar
showing how much of the map you have run. The planner then looks for the rest.

![The page after loading three files of public OpenStreetMap traces: the streets they follow are dark, and a planned route in red avoids them.](/street-sweeper/web-app-tracks.jpg)

*Three files of public GPS traces (150 tracks, 66 km) loaded, and a route planned from A to
B over the streets that are still new.*

## Figures

The settings are under **Options**: the algorithm, the search effort and whether to avoid
busy roads.

![The options panel open, with the algorithm, the search effort and the busy road switch.](/street-sweeper/web-app-options.jpg)

*Options open on the same plan.*

**Loops from home** plans several runs from one point. Each run has its own colour and
card; the new streets are credited to the first run that uses them.

![Three loops from home in red, orange and blue over the streets already run.](/street-sweeper/web-app-loops.jpg)

*Three loops of 4 km from home.*

On a phone the panel moves below the map and the buttons stay within reach of a thumb.

![The page on a phone: the map above, the settings and the result card below.](/street-sweeper/web-app-phone.jpg)

*The phone layout.*

The figures come from `scripts/web_screenshots.js` (Playwright, with
`street-sweeper serve --port 8766` running).

## Design

The server owns everything that needs the street graph; the page only draws and asks.

| Part | What it does |
| --- | --- |
| `street_sweeper.web.create_app` | FastAPI app: JSON API, the page and its static files. It takes any `StreetGraph` with a `projection`, so a network of your own city works too. |
| `GET /api/network` | The streets as GeoJSON with `id`, `kind` and `length`, the centre and the methods offered. |
| `POST /api/plan` | Snaps the clicks to the nearest junctions, plans with `plan_route` or `plan_loops` and returns coordinates, lengths, the street ids and a GPX string per route. Bad input is a 422, an impossible plan a 400. |
| `POST /api/tracks` | Matches an uploaded GPX or FIT file (the request body, at most 25 MB) with `street_sweeper.matching` and returns the street ids, the number of tracks and their length. Nothing is stored. |
| `POST /api/history` | The streets that made-up runs from a point cover. |
| `street_sweeper.gpx` | Route to GPX 1.1, following the curves of the streets. |
| `web/static` | One page, plain JavaScript and Leaflet (included, no build step). The streets already run are kept in the browser. |

## The API

The page uses a small JSON API that you can call yourself: `GET /api/network` returns the
streets as GeoJSON, `POST /api/plan` plans (a route or loops, with coordinates, lengths
and GPX), and `POST /api/tracks?name=run.gpx` takes the file as the request body and returns the streets it follows, and `POST /api/history` returns the streets that made-up runs cover. The
interactive documentation is at `/docs`.
