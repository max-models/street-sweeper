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

On the maps of the package `alns` finds 11 to 24% more new street than `greedy`, and it is
ahead of `ruin_recreate` by one or two per cent. See
[compare algorithms](/street-sweeper/example-scripts/compare-methods/) and
[time versus quality](/street-sweeper/example-scripts/time-vs-quality/).

## Every street

"Which run adds the most?" and "how do I run everything in the fewest runs?" are different
questions. `cover_everything` answers the second one, route first and split second:

1. Every street has to be run, and every junction where an odd number of streets meet has to
   be left once more than the streets allow. Pairing up these junctions along the shortest ways
   gives the least distance that must be run twice (the Chinese postman problem; a
   minimum-weight perfect matching).
2. The result is one long tour. Where it has a choice, it goes straight on and avoids turning
   around.
3. The tour is cut into loops from home, each within the distance: a dynamic program finds the
   cut with the fewest runs, and among those the shortest. Twenty different tours are tried.

The first step also gives a bound: no plan can be shorter than the streets plus the least
repetition, so `bound` runs are needed in any case. From the middle of each map:

| Map | Streets | 5 km per run | 10 km per run | Planning time |
| --- | --- | --- | --- | --- |
| Munich | 21.9 km | 7 runs (at least 6) | 3 runs (at least 3) | 1 s |
| Barcelona | 27.3 km | 8 (7) | 4 (4) | 2 s |
| Manhattan | 25.4 km | 7 (7) | 4 (4) | 1 s |
| Amsterdam | 28.2 km | 9 (8) | 4 (4) | 2 s |
| Venice, with footpaths | 44.8 km | 19 (13) | 8 (7) | 16 s |

Where the two numbers agree, the plan is proven to have the fewest runs. The bound does not
count the way from home to the streets, so with short runs the truth lies somewhere between.
See [Cover every street](/street-sweeper/example-scripts/cover-everything/).

## How good and how fast

The [optimality gap](/street-sweeper/example-scripts/optimality-gap/) example compares the
heuristics with the exact optimum on five small networks. The shortfall of `alns` falls with
the number of iterations:

| `iterations` | 0 (greedy) | 25 | 100 | 500 |
| --- | --- | --- | --- | --- |
| mean shortfall to the optimum | 18% | 8% | 4% | 1.6% |

On networks this small, the best of 300 random walks is as close (1%); on a real map, random
walks need several times longer than `alns` for the same result.

Shortest paths are computed one source at a time when they are needed, so memory does not grow
with the square of the network, and streets that cannot fit the budget are dropped before the
search starts. The time grows with the number of streets within reach and with the distance
(a loop of 5 km, 150 iterations, on one core):

| Map | Segments | `greedy` | `alns` |
| --- | --- | --- | --- |
| Munich | 223 | 0.01 s | 0.5 s |
| Amsterdam | 381 | 0.01 s | 0.8 s |
| Venice, with footpaths | 2,001 | 0.4 s | 13 s |

On maps with more than 800 segments the web app and the command line therefore do fewer
iterations, in proportion to the size. In Venice, 60 instead of 150 take less than half the time
and find 1% less new street.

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
| `covered` | Streets already run: free to use, but they earn nothing. See [new roads only](/street-sweeper/example-scripts/new-roads/). |
| `method` | The algorithm, from the table above. |
| `iterations` | Rounds of improvement for `alns` and `ruin_recreate`, number of walks for `random`. More is better and slower, see [time versus quality](/street-sweeper/example-scripts/time-vs-quality/); 100 to 300 is a good choice on a neighbourhood. |
| `weights` | A prize per metre for each street, default 1. `graph.weights(secondary=0.1)` makes the planner avoid secondary roads, see [avoid main roads](/street-sweeper/example-scripts/avoid-main-roads/). |
| `seed` | Seed of the random generator, so a plan can be repeated. |
| `budgets`, `rounds` | For `plan_loops`: the distance of each loop from home, and how often each is replanned against the others. |

```python
from street_sweeper.osm import sample_streets
from street_sweeper.planner import plan_route

graph = sample_streets()
start, stop = graph.nearest_node((1150, 1000)), graph.nearest_node((200, 200))
route = plan_route(
    graph,
    start,
    stop,
    budget=4000.0,
    method="greedy",
    weights=graph.weights(secondary=0.1, tertiary=0.1),
)
```
