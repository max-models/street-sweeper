"""Optimality gap

How far from the best possible route is each method? On small street networks an exact solver, a mixed-integer program solved with HiGHS, proves the optimum. The bars show the average shortfall of each method on six networks (5 by 5 and 6 by 6 intersections), and the lines show how the shortfall of ALNS shrinks as it is given more iterations. The networks are made up; the budget is 2.5 times the shortest path from corner to corner.
"""

import matplotlib.pyplot as plt
import numpy as np

from street_sweeper.exact import plan_route_exact
from street_sweeper.planner import plan_route
from street_sweeper.synthetic import street_network

instances = []
for n in (5, 6):
    for seed in (0, 1, 2):
        graph = street_network(n=n, seed=seed)
        start, stop = (0, 0), (n - 1, n - 1)
        budget = 2.5 * graph.distance(start, stop)
        solved = plan_route_exact(graph, start, stop, budget, time_limit=60.0)
        assert solved.optimal
        instances.append((graph, start, stop, budget, solved.route.gain))
        print(f"grid {n} seed {seed}: optimum {solved.route.gain:.0f} m")


def gap(method: str, iterations: int) -> np.ndarray:
    """Return the shortfall to the optimum on every instance, in per cent."""
    return np.array(
        [
            100
            * (
                1
                - plan_route(g, a, b, c, method=method, iterations=iterations).gain
                / best
            )
            for g, a, b, c, best in instances
        ]
    )


methods = ["alns", "ruin_recreate", "random", "nearest", "greedy"]
mean = {m: gap(m, 300).mean() for m in methods}
for m, v in mean.items():
    print(f"{m:14s} mean gap {v:.1f}% with 300 iterations")

fig, ax = plt.subplots(figsize=(6.5, 4), constrained_layout=True)
ax.barh(methods, list(mean.values()), color="#2e86ab")
ax.invert_yaxis()
ax.set(xlabel="shortfall to the optimum (%)", title="Mean gap, 300 iterations")

counts = (0, 25, 50, 100, 200, 500, 1000)
fig, ax = plt.subplots(figsize=(6.5, 4.5), constrained_layout=True)
curves = np.array([gap("alns", n) for n in counts])
ax.plot(range(len(counts)), curves, color="0.8", marker=".")
ax.plot(range(len(counts)), curves.mean(axis=1), "o-", lw=2.5, label="mean of six")
ax.set_xticks(range(len(counts)), [str(n) for n in counts])
ax.set(xlabel="ALNS iterations", ylabel="shortfall to the optimum (%)")
ax.legend()
for n, row in zip(counts, curves, strict=True):
    print(f"alns {n:5d} iterations: mean gap {row.mean():.2f}%, worst {row.max():.2f}%")
