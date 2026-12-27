---
title: Installation
description: Install street-sweeper with uv.
---

street-sweeper needs Python 3.10 or newer and [uv](https://docs.astral.sh/uv/). Clone the
repository and install it with the web app:

```bash
git clone https://github.com/max-models/street-sweeper
cd street-sweeper
uv sync --extra web
```

Check that it works:

```bash
uv run street-sweeper --help
```

## Optional extras

| Extra | Installs |
| --- | --- |
| `web` | FastAPI and uvicorn for the [web app](/street-sweeper/web-app/) |
| `test` | pytest, coverage, and what the tests need |
| `docs` | Matplotlib, the notebook runner and griffe, for the examples and this site |
| `dev` | linters and type checker, plus all of the above |

The planner, the map matcher and the command line need no extra.
