# street-sweeper


<!-- README.md is generated from README.qmd: edit the .qmd and run `make readme`. -->

[![Tests](https://github.com/max-models/street-sweeper/actions/workflows/test_pytest.yml/badge.svg)](https://github.com/max-models/street-sweeper/actions/workflows/test_pytest.yml)
[![Static
analysis](https://github.com/max-models/street-sweeper/actions/workflows/static_analysis.yml/badge.svg)](https://github.com/max-models/street-sweeper/actions/workflows/static_analysis.yml)
[![Docs](https://github.com/max-models/street-sweeper/actions/workflows/docs.yml/badge.svg)](https://max-models.github.io/street-sweeper/)
[![codecov](https://codecov.io/gh/max-models/street-sweeper/branch/main/graph/badge.svg)](https://codecov.io/gh/max-models/street-sweeper)
[![PyPI](https://img.shields.io/pypi/v/street-sweeper.png)](https://pypi.org/project/street-sweeper/)
[![Python](https://img.shields.io/pypi/pyversions/street-sweeper.png)](https://pypi.org/project/street-sweeper/)

Run every street. street-sweeper plans runs that cover the streets you
have not run yet: load the runs you have done, and get the next ones as
GPX files, with as many new streets as the distance allows. It works for
any place on OpenStreetMap, on your own computer.

![Three planned loops from home over the streets already
run](docs/public/web-app-loops.jpg)

*Three loops of 5 km from one front door, on the streets that earlier
runs left out. Map data © OpenStreetMap contributors, ODbL.*

- **Plan** a route from A to B, several loops from home, or the fewest
  runs for every street of a neighbourhood, with a proven lower bound.
- **Load your runs** from GPX, TCX and FIT files, a Strava archive or a
  Strava account. A map matcher finds the streets that a noisy track
  followed.
- **Go** with a GPX file per run and the turns by street name, and see
  the progress by street.

Documentation: <https://max-models.github.io/street-sweeper/>, with
[examples](https://max-models.github.io/street-sweeper/examples/) from
Munich, Barcelona, Venice, New York and Amsterdam. The repository holds
only code and maps: runs and routes are never committed.

## Use it

With [uv](https://docs.astral.sh/uv/), start the web app and open
<http://127.0.0.1:8000>:

``` bash
uv run --extra web street-sweeper serve
```

Or plan three loops of 5 km from the command line:

``` bash
uv run street-sweeper plan --map munich --home 48.150 11.569 --distance 5 --runs 3 -o routes
```

Or in Python:

``` python
from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_loops

graph = sample_streets("munich")
home = graph.nearest_node((700, 600))
for run in plan_loops(graph, home, [5000.0, 5000.0, 5000.0]):
    print(f"{run.length:.0f} m, {run.gain:.0f} m of new streets")
```

## Development

``` bash
make install  # uv sync --extra dev, and the pre-commit hooks
```

Formatting and linting use [ruff](https://docs.astral.sh/ruff/), type
checking [pyright](https://microsoft.github.io/pyright/), run by
[pre-commit](https://pre-commit.com/) and in CI:

``` bash
make lint     # ruff check, ruff format --check, pyright
make test     # pytest with coverage
```

## Build docs

The documentation in `docs/` is an Astro + Starlight site: hand-written
pages, the notebooks in `tutorials/` executed and published as pages,
complete Python scripts in `examples/` published with their plots, and
the API reference generated from the docstrings with
[starlight-pydocs](https://ewels.github.io/starlight-pydocs/). It needs
Node 22 or newer.

``` bash
make docs-install     # npm packages and the Python docs extra
make docs-notebooks   # execute tutorials/*.ipynb and convert them to pages
make docs-examples    # run examples/*.py and publish their plots
make docs-dev         # live preview at http://localhost:4321/street-sweeper/
make docs-build       # the static site in docs/dist
```

## Build the README

`README.md` is rendered from `README.qmd` with
[Quarto](https://quarto.org/):

``` bash
make readme
```

## Releases

Before merging a release to `main`, update the version in
`pyproject.toml` and add the release notes to `CHANGELOG.md`. The push
to `main` creates a GitHub release with a `vX.Y.Z` tag and publishes the
package to PyPI with trusted publishing (OIDC). The one-time PyPI and
GitHub configuration is described in the [publishing
tutorial](https://max-models.github.io/street-sweeper/development/publishing/).
