# street-sweeper


<!-- README.md is generated from README.qmd: edit the .qmd and run `make readme`. -->

[![Tests](https://github.com/max-models/street-sweeper/actions/workflows/test_pytest.yml/badge.svg)](https://github.com/max-models/street-sweeper/actions/workflows/test_pytest.yml)
[![Static
analysis](https://github.com/max-models/street-sweeper/actions/workflows/static_analysis.yml/badge.svg)](https://github.com/max-models/street-sweeper/actions/workflows/static_analysis.yml)
[![Docs](https://github.com/max-models/street-sweeper/actions/workflows/docs.yml/badge.svg)](https://max-models.github.io/street-sweeper/)
[![codecov](https://codecov.io/gh/max-models/street-sweeper/branch/main/graph/badge.svg)](https://codecov.io/gh/max-models/street-sweeper)
[![PyPI](https://img.shields.io/pypi/v/street-sweeper.png)](https://pypi.org/project/street-sweeper/)
[![Python](https://img.shields.io/pypi/pyversions/street-sweeper.png)](https://pypi.org/project/street-sweeper/)

Plans runs that cover the streets you have not run yet. It imports your
runs from Strava, snaps them onto OpenStreetMap roads, and plans five
runs from home that cover as many new streets as possible, exported as
GPX files. Status: planning, see the
[design](https://max-models.github.io/street-sweeper/design/). The
repository holds only code: runs and routes are never committed.

Documentation: <https://max-models.github.io/street-sweeper/>

## Install

With [uv](https://docs.astral.sh/uv/):

``` bash
make install    # uv sync --extra dev, plus the pre-commit hooks
uv run street-sweeper serve
```

Install the code and requirements with uv:

``` bash
uv sync
```

Start the web app, an interactive map that plans routes (open <http://127.0.0.1:8000>):

``` bash
uv run --extra web street-sweeper serve
```

The `test`, `docs` and `dev` extras install the test runner, the
documentation tooling and the linters:

``` bash
uv sync --extra dev
```

## Development

Formatting and linting use [ruff](https://docs.astral.sh/ruff/), type
checking [pyright](https://microsoft.github.io/pyright/), run by
[pre-commit](https://pre-commit.com/) and in CI:

``` bash
make lint     # ruff check, ruff format --check, pyright
make test     # pytest with coverage
```

Commit messages follow [Conventional
Commits](https://www.conventionalcommits.org/); see
[CONTRIBUTING.md](CONTRIBUTING.md).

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
`pyproject.toml`, `src/street_sweeper/__init__.py` and `CITATION.cff`
(including its release date), and add the release notes to
`CHANGELOG.md`. The push to `main` creates a GitHub release with a
`vX.Y.Z` tag and publishes the package to PyPI with trusted publishing
(OIDC). The one-time PyPI and GitHub configuration is described in the
[publishing
tutorial](https://max-models.github.io/street-sweeper/development/publishing/).
