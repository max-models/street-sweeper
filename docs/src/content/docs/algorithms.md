---
title: Algorithms and settings
description: The planning methods of street-sweeper and the settings that change what a plan looks like.
---

Planning a route that covers as many new streets as possible within a distance is a
prize-collecting arc routing problem. It is hard to solve exactly, so `plan_route` and
`plan_loops` offer several heuristics, chosen with the `method` setting. None of them is
best everywhere: the [comparison](/street-sweeper/example-scripts/compare-methods/) shows
the trade-off on a real street map.

## Methods

| `method` | How it plans | Use it for |
| --- | --- | --- |
| `alns` (default) | Adaptive large neighbourhood search: greedy insertion, then repeatedly removes part of the route with one of four operators (random, a contiguous stretch, the least profitable, the targets near one another), repairs it greedily, shortens it with 2-opt and accepts by simulated annealing. Operators that succeed are chosen more often. | the plan you will run |
| `ruin_recreate` | The same loop with one operator and no annealing or 2-opt. | a simple reference for `alns`; as good on some networks |
| `greedy` | Adds the street with the best prize per extra metre, again and again, while the budget holds. | quick previews |
| `nearest` | Runs to the nearest unrun street, while the way to the stop still fits. | a simple, predictable route |
| `random` | The best of `iterations` random walks that prefer unrun streets. | a baseline, and tiny networks |
| `shortest` | The shortest path from start to stop. | a baseline: it ignores the rest of the distance |
| `exact` | A mixed-integer program, solved with HiGHS, with connectivity cuts added as needed. Optimal, but it takes seconds on 50 streets and minutes on 500. | benchmarks, and small networks |

No heuristic is best everywhere. With few iterations on small grids, random walks are hard
to beat; with 500 or more iterations `alns` is the closest to the optimum there. On the real
street map of central Munich `alns` and `ruin_recreate` are about equal, and both give 7 to
11% more new street than `greedy`. See
[compare algorithms](/street-sweeper/example-scripts/compare-methods/) and
[time versus quality](/street-sweeper/example-scripts/time-vs-quality/).

## How good and how fast

The [optimality gap](/street-sweeper/example-scripts/optimality-gap/) example compares the
heuristics with the exact optimum on six small networks. The shortfall of `alns` falls with
the number of iterations:

| `iterations` | 0 (greedy) | 25 | 100 | 500 | 1000 |
| --- | --- | --- | --- | --- | --- |
| mean shortfall to the optimum | 17% | 8% | 2.5% | 0.3% | 0.3% |

Larger networks only need more iterations. Shortest paths are computed one source at a time
when they are needed, so memory does not grow with the square of the network, and streets that
cannot fit the budget are dropped before the search starts. Planning on synthetic networks
(ALNS, 100 iterations, a budget of 1.6 times the shortest path; the time to build the network
is not included):

| intersections | streets | greedy | ALNS, 100 iterations |
| --- | --- | --- | --- |
| 900 | 1,500 | 0.01 s | 0.1 s |
| 3,600 | 6,200 | 0.03 s | 0.6 s |
| 10,000 | 17,000 | 0.16 s | 3 s |

On the real street map of central Munich (480 streets, a 4 km route) `greedy` takes 0.02 s
and `alns` with 300 iterations about 2.5 s, which gives 7 to 11% more new street than `greedy`.

## Benchmarking

`scripts/benchmark.py` plans a set of instances with every method and prints the new street
length, the time and the gap to the best known value, which is the proven optimum where the
exact solver finishes:

```bash
uv run python scripts/benchmark.py
```

The same is available as `street_sweeper.benchmark.run_benchmark`. The planner's coarse
operations are [scope-profiler](https://github.com/max-models/scope-profiler) regions: enable
the tag `street_sweeper` to see where the time goes.

## Settings

| Setting | Effect |
| --- | --- |
| `budget` | The longest distance of one route in metres. A route at the shortest distance has no room for detours. |
| `covered` | Streets already run: free to use, but they earn nothing. See [new roads only](/street-sweeper/example-scripts/new-roads-only/). |
| `method` | The algorithm, from the table above. |
| `iterations` | Rounds of improvement for `alns` and `ruin_recreate`, number of walks for `random`. More is better and slower, see [time versus quality](/street-sweeper/example-scripts/time-vs-quality/); 500 to 1000 is a good choice for a plan you will run. |
| `weights` | A prize per metre for each street, default 1. `graph.weights(secondary=0.1)` makes the planner avoid secondary roads, see [avoid main roads](/street-sweeper/example-scripts/avoid-main-roads/). |
| `seed` | Seed of the random generator, so a plan can be repeated. |
| `runs`, `rounds` | For `plan_loops`: the number of loops from home, and how often each is replanned against the others. |

```python
from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route

graph = sample_streets()
start, stop = graph.nearest_node((60, 40)), graph.nearest_node((690, 720))
route = plan_route(
    graph,
    start,
    stop,
    budget=4000.0,
    method="greedy",
    weights=graph.weights(secondary=0.1, tertiary=0.1),
)
```
