---
title: Quickstart
description: Run the command line entry point of street-sweeper.
---

First, ensure that `street-sweeper` is [installed](/street-sweeper/getting-started/installation/).

## Basic usage

After installation, you can run the application with:

```bash
street-sweeper
```

which calls `street_sweeper.main.main` and prints a greeting.

## Use the package from Python

```python
from street_sweeper.main import main

main()
```

See the [API reference](/street-sweeper/api/street_sweeper/) for every module and function.

## Plan a route

Plan the route from one intersection to another that covers the most new street length within a
distance, on a made-up street network:

```python
from street_sweeper.planner import covered_segments, plan_route
from street_sweeper.synthetic import street_network, synthetic_history

graph = street_network(n=8, seed=2)
covered = covered_segments(graph, synthetic_history(graph, (0, 0), seed=1))
route = plan_route(graph, (0, 0), (7, 4), budget=3000.0, covered=covered)
print(f"{route.length:.0f} m, {route.gain:.0f} m of new streets")
```

`plan_loops` plans several loops from home that together cover the most. The
[example scripts](/street-sweeper/example-scripts/) show both with plots.

## Profiling

street-sweeper's coarse operations are [scope-profiler](https://github.com/max-models/scope-profiler)
regions (`street_sweeper.main` here), tagged with the opt-in tag `street_sweeper`: they are
off by default and cost a fraction of a microsecond per call. A code that profiles itself with
scope-profiler turns them on with the tag:

```python
import scope_profiler as sp

sp.setup(enable_tags=["street_sweeper"])
```

or without editing the code, with `SCOPE_PROFILER_ENABLE_TAGS=street_sweeper`,
`scope-profiler run --enable-tag street_sweeper` or `enable_tags = ["street_sweeper"]` in the
TOML configuration. New regions use `@sp.profile("street_sweeper.<name>", tags=PROFILE_TAGS)`
with `PROFILE_TAGS` from the package's `_profiling` module.
