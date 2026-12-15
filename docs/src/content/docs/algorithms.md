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

| `method` | How it plans | Speed | Use it for |
| --- | --- | --- | --- |
| `ruin_recreate` (default) | Greedy insertion, then repeatedly removes part of the route and fills it again, keeping the better one. | slowest | the plan you will run |
| `greedy` | Adds the street with the best prize per extra metre, again and again, while the budget holds. | fast | quick previews |
| `nearest` | Runs to the nearest unrun street, while the way to the stop still fits. | fastest | a simple, predictable route |
| `random` | The best of `iterations` random walks that prefer unrun streets. | fast | a baseline, or when others get stuck |
| `shortest` | The shortest path from start to stop. | instant | a baseline: it ignores the rest of the distance |

On a small grid `random` can beat `greedy` and `nearest`; for the 4 km route on the real street map the order
above holds, but not for every plan (three loops: `nearest` ties `greedy`). Compare on your own area before trusting a ranking.

## Settings

| Setting | Effect |
| --- | --- |
| `budget` | The longest distance of one route in metres. A route at the shortest distance has no room for detours. |
| `covered` | Streets already run: free to use, but they earn nothing. See [new roads only](/street-sweeper/example-scripts/new-roads-only/). |
| `method` | The algorithm, from the table above. |
| `iterations` | Rounds of improvement for `ruin_recreate`, number of walks for `random`. More is better and slower, see [time versus quality](/street-sweeper/example-scripts/time-vs-quality/). |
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
