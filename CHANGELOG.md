# Changelog

All notable changes to this project are documented in this file and maintained manually. The
format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- `cover_everything` plans the fewest loops from home that run every street, with a lower bound on the number of runs (`street_sweeper.postman`).
- Command line: `plan`, `progress`, `fetch` and `strava` next to `serve`.
- Maps of Munich, Barcelona, Venice, Manhattan and Amsterdam, and `fetch_streets` for any other area; street names on the map.
- `street_sweeper.streets`: progress by street name, and directions for a route; `route_to_gpx(turns=True)` writes them as waypoints.
- TCX, compressed and polyline tracks, whole Strava archives (`read_tracks`), and a client for the Strava API (`street_sweeper.strava`).
- Web app: several maps, a form for new areas, a mode for every street, directions, progress by street, arrows on the routes.
- Examples: cover every street, a week of training, streets by name, turn by turn, from a Strava export, five cities; the notebook "First plan" replaces "Synthetic runs". Docs pages "Your area" and "Your runs".

### Changed

- `plan_loops` takes a list of distances, one per loop, instead of a number of runs and one distance.
- Planned routes repeat fewer streets and turn less (`street_sweeper.walks`).
- `load_streets` leaves out footpaths unless the map asks for them, short dead ends and road tunnels, and joins the pieces of a street.
- `split_tracks` no longer cuts a run at a pause without movement; runs together can finish a street in `Matcher.covered`.
- Maps are drawn without axes, with a direction on each route.
- The web app and the command line search with less effort on maps of more than 800 segments, and leave out loops without new streets.

### Removed

- `scripts/fetch_osm.py` (now `street-sweeper fetch`) and `synthetic.random_walk`, `gps_track`, `node_xy` and `synthetic_runs`.

### Changed

- Examples: the synthetic and real map versions of route, loops and new roads are merged into "Route from A to B", "Loops from home" and "New roads only" (real map); "Loops by method" is part of "Compare algorithms"; the "Synthetic runs" script is dropped in favour of its notebook.

### Added

- Docs: the example figures are web figures (interactive, in the site's colours, with light and dark posters) made with `plasma-plots`, as in the other repos; the `docs` extra adds `plasma-plots[web]` and `kaleido`.
- Web app: load GPX and FIT tracks (`POST /api/tracks`), matched with the hidden Markov model, which also replaces nearest-point matching for the example history.
- `street_sweeper.tracks` (GPX and FIT readers, cutting at pauses and jumps) and `street_sweeper.matching` (hidden Markov model map matcher, `match_tracks` and `Matcher`); `scripts/fetch_traces.py` downloads public OpenStreetMap GPS traces; a "Map matching" page and example.
- A web app: `street-sweeper serve` starts an interactive Leaflet map (FastAPI backend, optional `web` extra) where you click start and stop, set the distance, algorithm and weights, see the planned route and its new street length, and download it as GPX; `street_sweeper.gpx`, `street_sweeper.osm.LocalProjection` and `StreetGraph.projection`.
- `alns` planning method (adaptive large neighbourhood search with 2-opt and simulated annealing), now the default, and an `exact` method (`street_sweeper.exact`, a mixed-integer program solved with HiGHS) that gives the optimum on small networks.
- `street_sweeper.search`: the search core on node indices; insertion costs are kept in arrays and updated per insertion, streets that cannot fit the budget are dropped first.
- `street_sweeper.benchmark` and `scripts/benchmark.py`: compare the methods and their gap to the optimum; an "Optimality gap" example.
- `method` setting of `plan_route` and `plan_loops` (`ruin_recreate`, `greedy`, `nearest`, `random`, `shortest`) and a `weights` setting that changes the prize per metre of each street, e.g. to avoid main roads; `StreetGraph.kinds` and `StreetGraph.weights`.
- Example scripts: compare algorithms, time versus quality, avoid main roads, loops by method; an "Algorithms and settings" page.
- `street_sweeper.osm`: real street networks from OpenStreetMap files (`scripts/fetch_osm.py` downloads them), with a bundled 0.6 km² sample of central Munich, and curved street segments in `StreetGraph`.
- Real map example scripts: route, loops and new roads.
- `street_sweeper.planner`: street graph, coverage matching of GPS tracks, `plan_route` (most new street from A to B within a distance) and `plan_loops` (several loops from home that together cover the most).
- `street_sweeper.plotting` helpers and `synthetic.street_network` / `synthetic_history` for irregular test networks.
- Example scripts: start to stop, three runs from home, new roads only, distance versus coverage, runs to cover everything.

### Fixed

- `setup_project.sh` also renames the docs smoke paths (`api/street_sweeper/...` in `docs.yml`), so the
  docs build of a new project no longer looks for the template's API pages.

### Added

- Opt-in scope-profiler regions, as in plasmacoll, wellbalanced and patchwork: `_profiling.py`
  with the package's tag (`street_sweeper`, renamed by `setup_project.sh`), registered on
  import, and an example region on `main`. Off unless the application enables the tag (e.g.
  `scope_profiler.setup(enable_tags=["street_sweeper"])`). Adds the `scope-profiler>=0.7.5`
  dependency.
- `PyPI dependencies` workflow and `scripts/check_pypi_dependencies.py`: on every pull request to
  `main`, fail if a dependency is a direct reference (`name @ git+https://...`), is not on PyPI, or
  has a version range that no release satisfies, instead of failing the release after the merge.

### Changed

- `__version__` is read from the installed package metadata (`importlib.metadata`), not hardcoded,
  so it can no longer disagree with `pyproject.toml` (a hardcoded one went stale in releases).

## [0.1.0] - 2026-10-05

### Added

- Package layout with a console entry point and pytest tests.
- Astro + Starlight documentation site with executed tutorials and a generated API reference.
- GitHub Actions for tests, ruff, pyright, tutorials, documentation and PyPI publishing.
