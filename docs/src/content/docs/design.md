---
title: Design
description: What street-sweeper is made of, and why.
---

street-sweeper answers one question: which run next, so that in the end every street is done?
It is a Python package with a command line and a web page that runs on your own computer.

## Data flow

```text
OpenStreetMap ──> osm ──────> street graph ──────────┐
                                                     ├──> planner, postman ──> routes ──> GPX, map, directions
GPX, TCX, FIT, ──> tracks ──> matching ──> streets ──┘
Strava                                     already run
```

| Module | What it does |
| --- | --- |
| `osm` | Downloads the streets of an area and turns them into a graph of junctions and street segments |
| `tracks`, `strava` | Read recorded runs from files, archives and the Strava API |
| `matching` | Finds the streets that a noisy track followed |
| `planner`, `search`, `exact` | Plan the runs with the most new streets within a distance |
| `postman`, `walks` | Plan the fewest runs that cover everything, and make routes pleasant to run |
| `streets` | Progress by street name, and directions |
| `gpx`, `plotting` | Write routes for a watch, and draw maps |
| `web`, `main` | The page and the command line |

## Decisions

- **A web page, not a phone app.** The hard parts are data and routing. A page looks the same on
  every phone, and a watch takes GPX files anyway.
- **It runs on your computer.** GPS tracks show where you live. There is no server that collects
  them, no account and no database: files are read, matched and forgotten.
- **OpenStreetMap through Overpass.** The street names, kinds and shapes come in one request
  without a key, for any place. The answer is a small file, so planning works offline.
- **Matching without a routing server.** The matcher only needs the graph of the area, so no
  Valhalla or OSRM has to be installed.
- **Two planners.** The best next run and the fewest runs for everything are different problems,
  see [Algorithms and settings](/street-sweeper/algorithms/).

## Strava

The [Strava archive](/street-sweeper/your-runs/) needs no registration and is the simplest way
in. The API needs an application that each user registers, because Strava lets a new application
serve only its owner. It allows 100 read requests every 15 minutes and 1,000 a day
([rate limits](https://developers.strava.com/docs/rate-limits/), read on 2026-12-15), so runs
outside the map are skipped without a request, and finished downloads are kept.

## Out of scope

- Guidance during the run: that is the job of the watch.
- A public website with accounts. The page has no login, so do not open it to the internet.
