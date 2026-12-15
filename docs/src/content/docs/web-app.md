---
title: Web app
description: An interactive map that plans routes with street-sweeper.
---

The web app plans routes on a map. Click where to start and stop, choose a distance, and
it shows the route with the most new street length, which you can download as a GPX file
for a watch or a phone.

![The web app: a route in red from A to B over streets that are already run, in grey.](/street-sweeper/web-app.jpg)

Map data © OpenStreetMap contributors, ODbL.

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
- Streets already run are drawn dark. **Mark as run** adds a planned route to them, so the
  next plan looks for other streets. **Add example history** fills the map with made-up
  runs to try it out.

## The API

The page uses a small JSON API that you can call yourself: `GET /api/network` returns the
streets as GeoJSON, `POST /api/plan` plans (a route or loops, with coordinates, lengths
and GPX), and `POST /api/history` returns the streets that made-up runs cover. The
interactive documentation is at `/docs`.
